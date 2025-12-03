from fastapi import APIRouter, HTTPException
from datetime import datetime
from pathlib import Path
import os
import json

from app.schemas.schemas import ApiResponse
from app.api.v1.endpoints.process import job_status

router = APIRouter()


@router.get("/status/{job_id}")
async def get_status(job_id: str):

    if job_id not in job_status:
        raise HTTPException(404, detail=f"Job {job_id} not found")

    data = job_status[job_id].copy()

    if data.get("status") == "completed":
        storage_base = os.getenv("STORAGE_BASE_PATH", "../storage")
        results_path = Path(storage_base) / job_id / "results.json"

        if results_path.exists():
            with open(results_path, "r") as f:
                result_json = json.load(f)

            data.update({
                "results_available": True,
                "total_slides": result_json.get("total_slides", 0),
                "slides_with_info": result_json.get("slides_with_info", 0),
                "processing_time_seconds": result_json.get("processing_time_seconds", 0),
            })

    return ApiResponse(
        status_code=200,
        message="Status retrieved successfully",
        data=data
    ).model_dump()
