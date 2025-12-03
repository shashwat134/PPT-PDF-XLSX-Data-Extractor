from fastapi import APIRouter, File, UploadFile, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from datetime import datetime
import uuid
import os
import logging
import hashlib
from typing import Dict

from app.schemas.schemas import ApiResponse
from app.services.Ingestion_services import JobProcessor 

logger = logging.getLogger(__name__)

router = APIRouter()
job_status: Dict[str, dict] = {}
DATA_FOLDER_PATH = "/app/storage" 

async def validate_file(file: UploadFile) -> None:
    if not file.filename:
        raise HTTPException(status_code=400, detail="File has no filename")

    # Updated: Added .pdf and .xlsx to allowed extensions
    allowed_extensions = {".ppt", ".pptx", ".pdf", ".xlsx"}
    ext = "." + file.filename.lower().split(".")[-1]

    if ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported format '{file.filename}'. Allowed: {allowed_extensions}"
        )


async def process_job_wrapper(job_id: str, file_data: tuple, file_hash: str) -> None:
    """
    Wrapper to handle background processing.
    Now accepts file_hash to pass to the processor.
    """
    try:
        logger.info(f"[{job_id}] Starting background job. Hash: {file_hash}")

        job_status[job_id]["status"] = "processing"
        job_status[job_id]["started_at"] = datetime.utcnow().isoformat()

        # Pass data and hash to the processor
        # NOTE: You will need to update JobProcessor.process_job to accept the file_hash argument
        await JobProcessor.process_job(file_data, job_id, file_hash)

        job_status[job_id]["status"] = "completed"
        job_status[job_id]["completed_at"] = datetime.utcnow().isoformat()

        logger.info(f"[{job_id}] Background job completed")

    except Exception as e:
        logger.error(f"[{job_id}] Error during processing: {e}")
        job_status[job_id]["status"] = "failed"
        job_status[job_id]["error"] = str(e)
        job_status[job_id]["failed_at"] = datetime.utcnow().isoformat()


@router.post("/process")
async def process_file(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    try:

        await validate_file(file)

        await file.seek(0)
        file_content = await file.read()
        file_size = len(file_content)

        job_id = str(uuid.uuid4())
        created_at = datetime.utcnow().isoformat()

        # Generate Hash (Filename + Size + CreatedAt)
        # Using created_at because we don't have original system modification time for uploads
        hash_input = f"{file.filename}{file_size}{created_at}"
        file_hash = hashlib.sha256(hash_input.encode()).hexdigest()
        print(file.filename, file_hash)

        job_status[job_id] = {
            "status": "pending",
            "filename": file.filename,
            "file_size_mb": round(file_size / (1024 * 1024), 2),
            "created_at": created_at,
            "file_hash": file_hash
        }

        background_tasks.add_task(
            process_job_wrapper,
            job_id,
            (file_content, file.filename),
            file_hash 
        )

        return JSONResponse(
            status_code=202,
            content=ApiResponse(
                status_code=202,
                message="File uploaded. Processing started.",
                data={
                    "job_id": job_id,
                    "filename": file.filename,
                    "file_size_mb": round(file_size / (1024 * 1024), 2),
                    "file_hash": file_hash, 
                    "processing_started": True
                }
            ).model_dump()
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/process/data_folder")
async def process_file_from_data_folder(background_tasks: BackgroundTasks, filename: str):
    """
    Triggers processing for a file that already exists in the mounted ./Data folder.
    Captures the file's last modification time and generates a unique hash.
    """
    # Construct the full path inside the container
    file_path = os.path.join(DATA_FOLDER_PATH, filename)
    
    # 2. Verify the file exists
    if not os.path.exists(file_path):
        logger.warning(f"File not found: {file_path}")
        raise HTTPException(
            status_code=404, 
            detail=f"File '{filename}' not found in volume. Is it in the './Data' folder?"
        )

    try:
        # --- Get File Statistics (Modification Time) ---
        file_stats = os.stat(file_path)
        file_size = file_stats.st_size
        
        # Get modification time and convert to ISO format
        mod_timestamp = file_stats.st_mtime
        modification_date = datetime.fromtimestamp(mod_timestamp).isoformat()
        
        hash_input = f"{filename}{file_size}{modification_date}"
        file_hash = hashlib.sha256(hash_input.encode()).hexdigest()

        with open(file_path, "rb") as f:
            file_content = f.read()


        # 5. Create Job ID and Status
        job_id = str(uuid.uuid4())
        job_status[job_id] = {
            "status": "pending",
            "filename": filename,
            "file_size_mb": round(file_size / (1024 * 1024), 2),
            "created_at": datetime.utcnow().isoformat(),
            "file_last_modified": modification_date,
            "file_hash": file_hash, 
            "source": "local_volume"
        }

        # 6. Launch Background Task
        background_tasks.add_task(
            process_job_wrapper,
            job_id,
            (file_content, filename),
            file_hash 
        )

        return JSONResponse(
            status_code=202,
            content=ApiResponse(
                status_code=202,
                message=f"File found. Last modified: {modification_date}",
                data={
                    "job_id": job_id,
                    "filename": filename,
                    "file_last_modified": modification_date,
                    "file_hash": file_hash, 
                    "processing_started": True
                }
            ).model_dump()
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error accessing volume file: {e}")
        raise HTTPException(status_code=500, detail=f"Volume Error: {e}")