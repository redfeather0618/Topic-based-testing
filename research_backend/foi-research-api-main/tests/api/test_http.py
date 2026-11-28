"""對外HTTP契約與安全邊界，以假來源隔離網路。"""
from datetime import datetime, timedelta, timezone
from threading import Event
import pytest
from fastapi.testclient import TestClient
from foi_api.app import create_app
from foi_api.config import Settings
from test_catalog import record, write
from test_jobs import completed

AUTH = {"Authorization": "Bearer test-secret"}


def test_unexpected_error_keeps_cors_for_allowed_origin_only(tmp_path, monkeypatch):
    from foi_api.catalog import Catalog
    def fail(*args):
        raise RuntimeError("不得外洩的內部路徑")
    monkeypatch.setattr(Catalog, "list_documents", fail)
    with TestClient(create_app(Settings(data_root=tmp_path, token="test-secret")),
                    raise_server_exceptions=False) as client:
        for origin in ("http://localhost:5173", "http://untrusted.invalid"):
            result = client.get("/api/v1/documents", headers={**AUTH, "Origin": origin})
            assert result.status_code == 500
            assert result.json()["error"]["code"] == "internal_error"
            assert "不得外洩" not in result.text
            assert result.headers.get("access-control-allow-origin") == (
                origin if origin == "http://localhost:5173" else None)


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Settings(data_root=tmp_path, token="test-secret"),
                               runner=lambda *args: completed())) as client:
        yield client


def test_health_auth_and_openapi(client):
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/documents").status_code == 401
    assert client.get("/api/v1/documents", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/v1/documents", headers=AUTH).json()["total"] == 0
    schema = client.get("/openapi.json").json()
    assert "/api/v1/crawl-jobs" in schema["paths"]
    assert schema["paths"]["/api/v1/crawl-jobs"]["post"]["security"]
    assert client.get("/docs").status_code == 200


def test_settings_requires_token_and_root_stable(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        Settings(data_root=tmp_path, token=" ")
    monkeypatch.delenv("FOI_API_TOKEN", raising=False)
    with pytest.raises(ValueError):
        Settings.from_env()
    with pytest.raises(ValueError):
        Settings(data_root=tmp_path, token="ok", allowed_origins=["*"])
    monkeypatch.setenv("FOI_API_TOKEN", "ok")
    first = Settings.from_env().data_root
    monkeypatch.chdir(tmp_path)
    assert Settings.from_env().data_root == first


def test_cors_and_error_shapes(client):
    allowed = client.options("/api/v1/crawl-jobs", headers={"Origin": "http://localhost:5173",
                             "Access-Control-Request-Method": "POST",
                             "Access-Control-Request-Headers": "authorization,idempotency-key,content-type"})
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    denied = client.options("/api/v1/crawl-jobs", headers={"Origin": "http://untrusted.invalid",
                            "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in denied.headers
    for path in ("/api/v1/documents/missing", "/api/v1/crawl-jobs/missing", "/api/v1/unknown"):
        res = client.get(path, headers=AUTH)
        assert res.status_code == 404 and "error" in res.json()
    assert client.get("/api/v1/documents?page_size=101", headers=AUTH).status_code == 422
    assert client.get("/api/v1/documents?path=C:/secret", headers=AUTH).status_code == 422


@pytest.mark.parametrize("payload", [
    {"roc_year": 99}, {"roc_year": True}, {"roc_year": "115"},
    {"roc_year": 115, "start_date": "2026-01-01"},
    {"roc_year": 115, "start_date": "2026-02-29", "end_date": "2026-03-01"},
    {"roc_year": 115, "start_date": "2025-12-31", "end_date": "2026-01-01"},
    {"roc_year": 115, "start_date": "2026-02-02", "end_date": "2026-01-01"},
    {"roc_year": 115, "output": "C:/secret"}, {"roc_year": 115, "document_types": "other"},
    {"roc_year": 115, "start_date": 1767225600, "end_date": 1767225600},
])
def test_invalid_request_rejected_without_echoing_input(client, payload):
    res = client.post("/api/v1/crawl-jobs", headers=AUTH, json=payload)
    assert res.status_code == 422
    assert "C:/secret" not in res.text


def test_future_year_and_bad_json(client):
    current = datetime.now(timezone(timedelta(hours=8))).year - 1911
    assert client.post("/api/v1/crawl-jobs", headers=AUTH, json={"roc_year": current + 1}).status_code == 422
    res = client.post("/api/v1/crawl-jobs", headers=AUTH, content="{", params={},
                      )
    assert res.status_code in {400, 422}
    assert "error" in res.json()
    assert client.post("/api/v1/crawl-jobs", headers={**AUTH, "Idempotency-Key": "x" * 129}, json={"roc_year": 115}).status_code == 422


def test_create_returns_before_runner_done_and_conflict(tmp_path):
    entered, release = Event(), Event()
    def runner(*args):
        entered.set()
        assert release.wait(5)
        return completed()
    with TestClient(create_app(Settings(data_root=tmp_path, token="test-secret"), runner=runner)) as client:
        try:
            res = client.post("/api/v1/crawl-jobs", headers={**AUTH, "Idempotency-Key": "one"},
                              json={"roc_year": 113, "start_date": "2024-02-29", "end_date": "2024-03-01"})
            assert res.status_code == 202 and entered.wait(2)
            location = res.headers["location"]
            assert location == res.json()["status_url"]
            assert client.get(location, headers=AUTH).json()["status"] == "running"
            conflict = client.post("/api/v1/crawl-jobs", headers=AUTH, json={"roc_year": 114})
            assert conflict.status_code == 409 and conflict.json()["error"]["details"]["active_job_id"]
        finally:
            release.set()


def test_document_query_and_bad_catalog(tmp_path):
    root = tmp_path / "metadata"
    root.mkdir()
    write(root / "a.json", [record("1")])
    with TestClient(create_app(Settings(data_root=tmp_path, token="test-secret"))) as client:
        assert client.get("/api/v1/documents?roc_year=115", headers=AUTH).json()["total"] == 1
        detail = client.get("/api/v1/documents/1", headers=AUTH)
        assert detail.status_code == 200 and "local_files" not in detail.json()
    (root / "a.json").write_text("bad")
    with TestClient(create_app(Settings(data_root=tmp_path, token="test-secret"))) as client:
        res = client.get("/api/v1/documents", headers=AUTH)
        assert res.status_code == 503 and str(tmp_path) not in res.text
