from fastapi import APIRouter
from app.api.v1.endpoints import process, status, health

api_router = APIRouter()

api_router.include_router(process.router, prefix="/ppt", tags=["ppt-processing"])
api_router.include_router(status.router, prefix="/ppt", tags=["ppt-status"])
api_router.include_router(health.router, prefix="/system", tags=["system-health"])
