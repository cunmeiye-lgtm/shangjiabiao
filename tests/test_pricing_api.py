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


def manual_reply(body):
    r = reply(body)
    return {
        **r,
        "items": [
            {
                **row,
                "quantity": int(it["sku"].split("*")[-1]) if "*" in it["sku"] else 1,
                "price": int(it.get("override", 30000)),
                "source": "override" if "override" in it else "formula",
                "profit_cny": "0.610000",
            }
            for row, it in zip(r["items"], body["items"])
        ],
    }


def test_custom_tiers_mixed_and_linear(api):
    items = [dict(sku="K1" if n == 1 else f"K1*{n}", quantity=n) for n in [1, 2, 4, 6]]
    data = {**batch(api), "items": items}

    def run(rule):
        with patch.object(api, "_post", side_effect=manual_reply) as send:
            rows = api.quote({**data, "manual": rule})["items"]
            req = send.call_args.args[0]
            assert "manual" not in req
            assert all(
                "override" not in row or type(row["override"]) is str
                for row in req["items"]
            )
            return [i["price"] for i in rows]

    assert run({"by_quantity": {"1": 48000, "2": 68000, "4": 108000, "6": 148000}}) == [
        48000,
        68000,
        108000,
        148000,
    ]
    assert run({"by_sku": {"K1": 51000}}) == [51000, 30000, 30000, 30000]
    assert run(
        {
            "linear": {"first": 48000, "step": 20000},
            "by_quantity": {"2": 67000},
            "by_sku": {"K1*2": 69999},
        }
    ) == [48000, 69999, 108000, 148000]
    assert all("override" not in row for row in items)
    with patch.object(api, "_post", side_effect=manual_reply):
        assert api.quote(data)["items"][0]["price"] == 30000


@pytest.mark.parametrize(
    "rule",
    [
        {},
        {"other": 1},
        {"by_sku": {"missing": 60000}},
        {"by_quantity": {"1": 48000}},
        {"by_quantity": {"2": 0}},
        {"by_quantity": {"2": 1.1}},
        {"by_quantity": {"2": True}},
        {"linear": {"first": 50000}},
        {"linear": {"first": 100, "step": -5}},
        {"linear": {"first": 999999999999, "step": 1}},
        {"by_sku": {"K1+K2": None}},
        {"by_sku": {"K1+K2": 50000}, "confirmations": {"K1": "a" * 64}},
        {"by_quantity": {"2": 48000}, "confirmations": {"K1+K2": True}},
        {"confirmations": {"K1+K2": "a" * 64}},
    ],
)
def test_invalid_manual_never_falls_back(api, rule):
    with patch.object(api, "_post") as send, pytest.raises(ValueError):
        api.quote({**batch(api), "manual": rule})
    send.assert_not_called()


def test_service_must_honor_custom_price(api):
    data = {**batch(api), "manual": {"by_quantity": {"2": 48000}}}
    with patch.object(api, "_post", side_effect=reply), pytest.raises(ValueError):
        api.quote(data)
    if api.PLATFORM == "shopee_id":
        with patch.object(api, "_post", side_effect=manual_reply):
            result = api.quote(
                dict(data, sizes={}, items=[{"sku": "K1*2", "quantity": 2}])
            )
            assert result["items"][0]["price"] == 48000
        return
    token = "c" * 64
    pending = {
        **reply(data),
        "ready": False,
        "items": [
            dict(
                sku="K1+K2",
                quantity=2,
                currency="IDR",
                reason="below_profit_target",
                profit_cny="-0.120000",
                preview_price=48000,
                confirmation=token,
            )
        ],
    }
    with (
        patch.object(
            api, "_post", side_effect=lambda req: {**pending, "store": req["store"]}
        ) as send,
        pytest.raises(ValueError) as err,
    ):
        api.quote_all([data, {**data, "store": "店二"}])
    assert send.call_count == 2
    for word in ["店一", "店二", "48000", "-0.120000", "K1+K2", token, "v1"]:
        assert word in str(err.value)
    confirmed = {
        **data,
        "manual": {**data["manual"], "confirmations": {"K1+K2": token}},
    }
    with patch.object(
        api, "_post", side_effect=lambda req: {**pending, "store": req["store"]}
    ):
        with pytest.raises(ValueError):
            api.quote(confirmed)
    with patch.object(api, "_post") as send:
        send.return_value = {
            **reply(data),
            "items": [
                dict(
                    sku="K1+K2",
                    quantity=2,
                    currency="IDR",
                    price=48000,
                    source="override",
                    warning="below_profit_target",
                    profit_cny="-0.120000",
                )
            ],
        }
        assert api.quote(confirmed)["items"][0]["price"] == 48000
        assert send.call_args.args[0]["items"][0]["confirmation"] == token
        with pytest.raises(ValueError):
            api.quote(data)
