from fastapi import APIRouter, HTTPException, status
from app.schemas.common import HealthResponse, ReadyResponse
from app.db.session import check_db_connection

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness Probe")
def health() -> HealthResponse:
    return HealthResponse(status="ok", version="0.1.0")


@router.get("/health/ready", response_model=ReadyResponse, summary="Readiness Probe")
def ready() -> ReadyResponse:
    if not check_db_connection():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not_ready", "database": "disconnected"},
        )
    return ReadyResponse(status="ready", database="connected")
