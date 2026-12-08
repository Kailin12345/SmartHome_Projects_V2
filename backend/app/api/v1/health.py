import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.health import HealthResponse


logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="API health check")
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Return service and database readiness without exposing connection details."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.exception("Health check database probe failed")
        raise HTTPException(status_code=503, detail="Database is unavailable") from exc

    settings = get_settings()
    return HealthResponse(
        status="ok", service=settings.app_name, version=settings.api_version, database="ok"
    )
