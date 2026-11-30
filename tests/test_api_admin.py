import pytest
from fastapi.testclient import TestClient

from app.admin import AdminAuth, LOCK_SECONDS


def test_lockout_after_five_failures():
    a = AdminAuth("admin", "secret", "k" * 32)
    for _ in range(4):
        assert a.login("admin", "nope", now=100) == "bad"
    assert a.login("admin", "nope", now=100) == "locked"
    assert a.login("admin", "secret", now=101) == "locked"  # even the right password
    assert a.login("admin", "secret", now=100 + LOCK_SECONDS + 1) == "ok"


def test_token_roundtrip_and_tamper():
    a = AdminAuth("admin", "secret", "k" * 32)
    tok = a.make_token()
    assert a.valid(tok)
    assert not a.valid(tok + "x")
    assert not AdminAuth("admin", "secret", "other" * 8).valid(tok)
    assert not a.valid(None)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("WORK_ROOT", str(tmp_path / "work"))
    monkeypatch.setenv("AUTO_UPDATE", "0")
    monkeypatch.setenv("ADMIN_PASSWORD", "pw")
    from app.main import app
    with TestClient(app) as c:
        yield c


def test_health_config_and_pages(client):
    assert client.get("/healthz").json() == {"ok": True}
    cfg = client.get("/api/config").json()
    assert cfg["default_language"] == "en" and cfg["version"]
    assert "Download: Video" in client.get("/").text
    assert client.get("/static/i18n/es.json").json()["btn_video"] == "Descargar: Video"


def test_invalid_link_rejected_immediately(client):
    r = client.post("/api/jobs", json={"url": "https://vimeo.com/123", "kind": "video", "lang": "es"})
    assert r.status_code == 400 and r.json() == {"error_key": "err_invalid_link"}
    assert client.get("/api/recent").json()["items"] == []


def test_admin_flow(client):
    assert client.get("/api/admin/debug").status_code == 401
    assert client.post("/api/admin/login", json={"user": "admin", "password": "x"}).status_code == 401
    r = client.post("/api/admin/login", json={"user": "admin", "password": "pw"})
    assert r.status_code == 200 and "lan_admin" in r.cookies
    d = client.get("/api/admin/debug").json()
    assert d["errors"] == [] and d["jobs"] == [] and "ffmpeg_version" in d


def test_secret_persists(tmp_path):
    from app.config import session_secret
    s1 = session_secret(tmp_path)
    assert s1 == session_secret(tmp_path) and len(s1) == 64


def test_favicons_are_served(client):
    ico = client.get("/favicon.ico")
    assert ico.status_code == 200 and ico.content[:4] == b"\x00\x00\x01\x00"
    assert "svg" in client.get("/static/favicon.svg").headers["content-type"]
    assert client.get("/static/apple-touch-icon.png").content[:4] == b"\x89PNG"
