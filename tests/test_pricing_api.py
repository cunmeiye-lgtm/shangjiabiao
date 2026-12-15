import importlib.util
import json
from pathlib import Path
import secrets
from unittest.mock import patch, MagicMock

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = (
    sorted(ROOT.glob("skills/*-listing-prep/scripts/pricing_api.py"))
    if (ROOT / "skills/tiktok-listing-prep").exists()
    else [ROOT / "scripts/pricing_api.py"]
)
assert len(SCRIPTS) == (2 if (ROOT / "skills/tiktok-listing-prep").exists() else 1)


@pytest.fixture(params=SCRIPTS)
def api(request):
    spec = importlib.util.spec_from_file_location("pricing_test_module", request.param)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.PLATFORM == (
        "shopee_id"
        if request.param.parents[1].name.startswith("shopee")
        else "tiktok_id"
    )
    return mod


def batch(api):
    discount = {"discount_percent": 0} if api.PLATFORM == "tiktok_id" else {}
    return dict(
        platform=api.PLATFORM,
        store="店一",
        sizes={"K1": "O", "K2": "O"},
        items=[dict(sku="K1+K2", quantity=2)],
        **discount,
    )


def reply(body, price=30000):
    return dict(
        **{
            k: v
            for k, v in body.items()
            if k in ("store", "platform", "discount_percent")
        },
        version="v1",
        ready=True,
        items=[
            dict(
                sku=i["sku"],
                quantity=2,
                price=price,
                currency="IDR",
                activity_idr=15000,
            )
            for i in body["items"]
        ],
    )


def test_request(api):
    data = batch(api)
    with patch.object(api, "_post", side_effect=reply) as post:
        assert api.quote(data)["items"][0]["price"] == 30000
        assert post.call_args.args[0]["items"] == [{"sku": "K1+K2"}]
    assert data["items"][0]["quantity"] == 2


@pytest.mark.parametrize(
    "change",
    [
        {
            "ready": False,
            "items": [{"sku": "K1+K2", "reason": "platform_unconfigured"}],
        },
        {"version": ""},
        {"platform": "pdd"},
        {"store": "店二"},
        {"items": []},
        {"ready": 1},
        {"discount_percent": 70},
        {"row": {"quantity": 1}},
        {"row": {"sku": "Z"}},
        {"row": {"currency": "CNY"}},
        {"row": {"price": True}},
        {"row": {"price": 0}},
        {"row": {"price": 1.5}},
        {"row": {"price": None}},
        {"row": {"reason": "preview_only"}},
    ],
)
def test_fail_closed(api, change):
    data = batch(api)
    response = reply(data)
    if "row" in change:
        response["items"][0].update(change["row"])
    else:
        response.update(change)
    with patch.object(api, "_post", return_value=response), pytest.raises(ValueError):
        api.quote(data)


def test_errors_before_network(api):
    data = batch(api)
    with patch.object(api, "_post") as post:
        for bad in [
            {"platform": "pdd"},
            {"store": ""},
            {"items": []},
            {"token": "secret"},
            {"items": [{"sku": "K1", "quantity": True}]},
            {"sizes": {"K1": "Q"}},
            {"discount_percent": None if api.PLATFORM == "tiktok_id" else 50},
        ]:
            with pytest.raises(ValueError):
                api.quote({**data, **bad})
        post.assert_not_called()


def test_version_and_quantity_table(api):
    data = batch(api)
    many = {**data, "items": data["items"] * 1001}
    with patch.object(api, "_post", side_effect=reply) as post:
        assert len(api.quote(many)["items"]) == 1001
        assert post.call_args.args[0]["version"] == "v1"
    with patch.object(api, "_post", side_effect=reply), pytest.raises(ValueError):
        api.quote({**data, "version": "old"})
    if api.PLATFORM == "tiktok_id":
        table = {**data, "quantity_table": True}
        second = {**table, "store": "店二"}
        with patch.object(api, "_post", side_effect=reply):
            out = api.quote_all([table, second])
            assert out["quantity_prices"] == [{"quantity": 2, "price": 30000}]
        with (
            patch.object(
                api, "_post", side_effect=[reply(table), reply(second, 50000)]
            ),
            pytest.raises(ValueError),
        ):
            api.quote_all([table, second])


def test_https_and_cli(api, tmp_path, monkeypatch, capsys):
    key = secrets.token_urlsafe(48)
    monkeypatch.setenv("PRICING_TOKEN", key)
    monkeypatch.setenv("PRICING_CERT", str(tmp_path / "public.crt"))
    data = batch(api)
    path = tmp_path / "in.json"
    path.write_text(json.dumps(data), encoding="utf8")
    conn = MagicMock()
    response = conn.getresponse.return_value
    response.status = 200
    response.read.return_value = json.dumps(reply(data)).encode()
    with (
        patch.object(api.ssl, "create_default_context") as context,
        patch.object(api, "HTTPSConnection", return_value=conn),
    ):
        assert api.main([str(path)]) == 0
        out = capsys.readouterr()
        assert key not in out.out and json.loads(out.out)["ready"]
        assert context.call_args.kwargs["cafile"] == str(tmp_path / "public.crt")
        assert conn.request.call_args.args[:2] == ("POST", "/v1/quotes")
        assert (
            conn.request.call_args.kwargs["headers"]["Authorization"] == "Bearer " + key
        )
        response.status = 401
        assert api.main([str(path)]) != 0
        err = capsys.readouterr()
        assert "401" in err.err and key not in err.err and not err.out
        conn.request.side_effect = OSError(key)
        assert api.main([str(path)]) != 0
        assert key not in capsys.readouterr().err
