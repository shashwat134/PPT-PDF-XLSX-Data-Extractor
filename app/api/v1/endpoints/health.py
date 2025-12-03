from fastapi import APIRouter
from datetime import datetime
import os
from app.schemas.schemas import ApiResponse

router = APIRouter()


@router.get("/health")
async def health_check():
    return ApiResponse(
        status_code=200,
        message="Service is healthy",
        data={
            "service": "ppt-processing",
            "timestamp": datetime.utcnow().isoformat(),
            "allowed_formats": [".ppt", ".pptx"]
        }
    ).model_dump()


@router.get("/server-check")
async def server_check():
    return ApiResponse(
        status_code=200,
        message="Server is running",
        data={
            "status": "ok",
            "service": "ppt-processing-backend",
            "version": "1.0.0",
            "checked_at": datetime.utcnow().isoformat(),
        }
    ).model_dump()
 
@router.get("/volume-check")
async def list_files():
    """
    Helper endpoint to verify your mount is working.
    """
    MOUNT_PATH ="/mnt/gcs"
    if os.path.exists(MOUNT_PATH):
        return {"files": os.listdir(MOUNT_PATH)}
    else:
        return {"error": f"Mount path {MOUNT_PATH} does not exist"}