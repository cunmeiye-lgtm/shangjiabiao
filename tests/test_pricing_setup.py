"""Offline installation checks with no access to the live NAS or API."""

import hashlib
import importlib.util
import json
from pathlib import Path
import secrets
import sys
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]
PATHS = (
    [ROOT / "scripts/pricing_api.py"]
    if (ROOT / "SKILL.md").is_file()
    else sorted(ROOT.glob("skills/*/scripts/pricing_api.py"))
)
assert PATHS


@pytest.fixture(params=PATHS)
def module(request):
    spec = importlib.util.spec_from_file_location("local_pricing", request.param)
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    return api


@pytest.fixture
def setup(module, monkeypatch, tmp_path):
    api = module
    for var in ("PRICING_TOKEN", "PRICING_CERT"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(api, "SECURE", tmp_path / "empty")
    monkeypatch.setattr(api, "NAS", tmp_path)
    api.PIN = hashlib.sha256(b"fixture").hexdigest()
    key = secrets.token_urlsafe(48)
    (tmp_path / "api.key").write_text(key, encoding="ascii")
    (tmp_path / "server.crt").write_text(
        api.ssl.DER_cert_to_PEM_cert(b"fixture"), encoding="ascii"
    )
    cache = []
    monkeypatch.setattr(api, "_load", lambda: cache[-1] if cache else None)
    monkeypatch.setattr(api, "_save", cache.append)
    monkeypatch.setattr(api.ssl, "create_default_context", MagicMock())
    connection = MagicMock()
    monkeypatch.setattr(api, "HTTPSConnection", MagicMock(return_value=connection))
    resp = connection.getresponse.return_value
    resp.status = 200
    resp.read.return_value = json.dumps(
        dict(
            platform="shopee_id",
            version="rule",
            ready=True,
            items=[
                dict(
                    sku="PRICING-CHECK",
                    source="override",
                    currency="IDR",
                    price=10000,
                    quantity=1,
                )
            ],
        )
    ).encode()
    return api, key, cache, connection


def test_setup_verify_and_reuse(setup, capsys, tmp_path):
    api, key, cache, conn = setup
    assert api.main(["--setup"]) == 0
    assert len(cache) == 1 and key in str(cache)
    assert conn.request.call_args.kwargs["headers"]["Authorization"] == "Bearer " + key
    assert conn.request.call_args.args[:2] == ("POST", "/v1/quotes")
    assert api.ssl.create_default_context.call_args.kwargs[
        "cadata"
    ] == api.ssl.DER_cert_to_PEM_cert(b"fixture")
    (tmp_path / "api.key").unlink()
    assert (
        api.main(["--setup"]) == 0 and conn.request.call_count == 2 and len(cache) == 1
    )
    output = capsys.readouterr()
    assert "验证通过" in output.out and key not in output.out + output.err


@pytest.mark.parametrize(
    "error", ["key", "pin", "missing", "invalid", "401", "offline", "unwritable"]
)
def test_setup_fails_safely(setup, tmp_path, capsys, error, monkeypatch):
    api, key, cache, conn = setup
    if error == "key":
        (tmp_path / "api.key").write_text(key + "\nBAD")
    if error == "pin":
        api.PIN = "0" * 64
    if error == "missing":
        (tmp_path / "api.key").unlink()
    if error == "invalid":
        conn.getresponse.return_value.read.return_value = b'{"ready": true}'
    if error == "401":
        conn.getresponse.return_value.status = 401
    if error == "offline":
        conn.request.side_effect = OSError(key)
    if error == "unwritable":
        monkeypatch.setattr(api, "_save", MagicMock(side_effect=OSError(key)))
    assert api.main(["--setup"]) == 2
    output = capsys.readouterr()
    assert output.err and not output.out and key not in output.err
    assert not cache
    if error in ("key", "pin", "missing"):
        conn.request.assert_not_called()


def test_first_use_and_rotated_token(setup, tmp_path):
    api, key, cache, conn = setup
    api._post({"platform": api.PLATFORM})
    assert conn.request.call_count == 2 and len(cache) == 1
    new = secrets.token_urlsafe(48)
    (tmp_path / "api.key").write_text(new)
    success = conn.getresponse.return_value
    conn.getresponse.side_effect = [MagicMock(status=401), success, success]
    api._post({"platform": api.PLATFORM})
    assert len(cache) == 2 and new in str(cache[-1])
    assert conn.request.call_count == 5
    conn.getresponse.side_effect = [MagicMock(status=401), MagicMock(status=401)]
    with pytest.raises(ValueError, match="401"):
        api._post({"platform": api.PLATFORM})
    assert len(cache) == 2


def test_manual_settings_take_precedence(setup, monkeypatch):
    api, key, cache, conn = setup
    monkeypatch.setenv("PRICING_TOKEN", key)
    monkeypatch.setenv("PRICING_CERT", "other.crt")
    conn.getresponse.return_value.status = 401
    assert api.main(["--setup"]) == 2
    assert conn.request.call_count == 1 and not cache


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Credential Manager")
def test_windows_cache_roundtrip(module, monkeypatch):
    api = module
    monkeypatch.setattr(api, "TARGET", "JingzhiPricing/Test/" + uuid4().hex)
    assert api._load() is None
    pair = (secrets.token_urlsafe(48), b"public certificate")
    try:
        api._save(pair)
        assert api._load() == pair
    finally:
        import ctypes

        ctypes.WinDLL("Advapi32.dll").CredDeleteW(api.TARGET, 1, 0)
    assert api._load() is None
