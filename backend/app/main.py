from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.v1.router import api_router
from app.config import settings

app = FastAPI(
    title="CourierPay API",
    version="0.1.0",
    description="Deterministic COD Reconciliation and Dispute-Assistance Engine API",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS middleware for web frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Root / health endpoints
app.include_router(health_router)

# Versioned API endpoints
app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/", tags=["Root"])
def root_info() -> dict:
    return {
        "service": "CourierPay Reconciliation API",
        "version": "0.1.0",
        "docs": "/docs",
        "health": "/health",
        "api_v1": settings.api_v1_prefix,
    }
