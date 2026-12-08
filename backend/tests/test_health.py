from fastapi.testclient import TestClient


def test_health_reports_service_and_database(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "SmartHome Projects API",
        "version": "1.0.0",
        "database": "ok",
    }
    assert response.headers.get("x-request-id")


def test_health_is_only_available_under_versioned_prefix(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["status"] == 404


def test_api_docs_are_available(client: TestClient) -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/api/v1/health" in response.json()["paths"]


def test_cors_allows_configured_frontend_origin(client: TestClient) -> None:
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_health_returns_safe_problem_when_database_is_unavailable(
    client: TestClient,
) -> None:
    from app.db.session import get_db
    from app.main import app

    class BrokenSession:
        def execute(self, _statement: object) -> None:
            raise RuntimeError("private database connection details")

    def override_database():
        yield BrokenSession()

    app.dependency_overrides[get_db] = override_database
    response = client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "private database connection details" not in response.text
