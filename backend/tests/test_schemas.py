import pytest
from pydantic import ValidationError

from app.schemas.health import HealthResponse
from app.core.config import Settings


def test_health_response_rejects_unexpected_fields() -> None:
    with pytest.raises(ValidationError):
        HealthResponse(
            status="ok",
            service="api",
            version="1.0.0",
            database="ok",
            leaked_secret="must not be accepted",
        )


def test_production_settings_reject_sqlite_database() -> None:
    with pytest.raises(ValidationError, match="Production requires a PostgreSQL"):
        Settings(app_env="production", database_url="sqlite:///./local.db")
