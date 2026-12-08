from fastapi.testclient import TestClient

from argus_app.web import create_app


def test_scaffold_health_and_local_dashboard() -> None:
    with TestClient(create_app(), base_url="http://localhost") as web:
        assert web.get("/api/health").json() == {"status": "ok"}
        page = web.get("/")
        assert page.status_code == 200
        assert "default-src 'none'" in page.headers["Content-Security-Policy"]
        assert "/static/app.css" in page.text
        assert web.get("/static/app.css").status_code == 200


def test_rejects_untrusted_host() -> None:
    with TestClient(create_app(), base_url="http://outside.invalid") as web:
        assert web.get("/api/health").status_code == 400
