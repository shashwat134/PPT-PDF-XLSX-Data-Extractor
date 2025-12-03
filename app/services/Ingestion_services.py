import logging
from datetime import datetime
from typing import Tuple
from pathlib import Path
import os

from app.workflow.workflow import PPTWorkflow
from llama_index.core.workflow import StartEvent

logger = logging.getLogger(__name__)


class JobProcessor:
    """Orchestrates document processing jobs (PPT, PDF, XLSX)"""
    
    @staticmethod
    async def process_job(file_data: Tuple[bytes, str], job_id: str, file_hash: str) -> None:
        """
        Process a document job (PPT, PDF, or XLSX)
        
        Args:
            file_data: Tuple of (file_content, filename)
            job_id: Unique job identifier
            file_hash: SHA-256 hash of (filename + filesize + modification_date/created_at)
        """
        try:
            logger.info(f"[Job {job_id}] Starting job processing. Hash: {file_hash}")
            
            # Get storage path from environment
            storage_base = os.getenv("STORAGE_BASE_PATH", "../storage")
            
            # Create job directory structure
            job_dir = Path(storage_base) / job_id
            file_dir = job_dir / "files"
            file_dir.mkdir(parents=True, exist_ok=True)
            
            # Save file
            file_content, filename = file_data
            file_path = file_dir / filename
            with open(file_path, 'wb') as f:
                f.write(file_content)
            
            # Determine file type for logging
            file_ext = Path(filename).suffix.lower()
            if file_ext in {'.ppt', '.pptx'}:
                file_type = "PPT"
            elif file_ext == '.pdf':
                file_type = "PDF"
            elif file_ext in {'.xlsx', '.xls'}:
                file_type = "XLSX"
            else:
                file_type = "Unknown"

            
            logger.info(f"[Job {job_id}] {file_type} file saved to {file_path}")
            
            # Validate file type
            if file_type == "Unknown":
                raise ValueError(f"Unsupported file type: {file_ext}")
            
            # Initialize workflow
            workflow = PPTWorkflow(max_workers=10, timeout=5600)
            
            # Create start event with file_path (supports all formats)
            start_event = StartEvent(
                job_id=job_id,
                file_path=str(file_path),
                ppt_path=str(file_path), # Backward compatibility
                file_hash=file_hash,      # Passing the file hash
                filename=filename         # <--- Passing the filename explicitly
            )

            start_time = datetime.now()
            
            logger.info(f"[Job {job_id}] Running workflow for {file_type}...")
            result = await workflow.run(start_event=start_event)
            
            processing_time = (datetime.now() - start_time).total_seconds()
            
            # Log result details
            if result:
                status = result.get("status", "unknown")
                total_pages = result.get("total_slides", 0)
                pages_with_info = result.get("slides_with_info", 0)
                
                logger.info(
                    f"[Job {job_id}] Workflow completed in {processing_time:.2f}s - "
                    f"Status: {status}, Pages: {total_pages}, "
                    f"With Content: {pages_with_info}"
                )
            else:
                logger.info(f"[Job {job_id}] Workflow completed in {processing_time:.2f}s")
            
            logger.info(f"[Job {job_id}] Job completed successfully")
            
        except Exception as e:
            logger.error(f"[Job {job_id}] Job failed: {str(e)}", exc_info=True)