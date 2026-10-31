from fastapi import APIRouter
from app.api.v1.imports import router as imports_router
from app.api.v1.reconciliation import router as reconciliation_router
from app.api.v1.orders import router as orders_router
from app.api.v1.exceptions import router as exceptions_router

api_router = APIRouter()
api_router.include_router(imports_router)
api_router.include_router(reconciliation_router)
api_router.include_router(orders_router)
api_router.include_router(exceptions_router)
