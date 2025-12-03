import logging
import os
from dotenv import load_dotenv
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Import the singleton instance 'mongodb', not just the class
from app.database.mongo import mongodb
from app.api.v1.api import api_router

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")),
    format=os.getenv("LOG_FORMAT", "%(asctime)s - %(name)s - %(levelname)s - %(message)s")
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):

    logger.info("Starting PPT/PDF/XLSX INFO Extractor API")

    try:
        logger.info("Initializing services...")
        
        # Use the singleton instance to connect
        mongodb.connect_to_mongodb()
        
        logger.info("Initialization complete")
    except Exception as e:
        logger.error(f"Startup initialization failed: {e}")
        # It's often safer to let the app crash here so orchestration (Docker/K8s) can restart it
        raise e

    yield

    try:
        logger.info("Shutting down PPT INFO Extractor API")
        
        # Close the singleton connection
        mongodb.close_mongodb_connection()
        
        logger.info("Shutdown completed")
    except Exception as e:
        logger.error(f"Error during application shutdown: {e}")


def create_application() -> FastAPI:
    app = FastAPI(
        title="PPT/PDF/XLSX INFO Extractor API",
        description="A FastAPI backend for processing PPT/PDF/XLSX using LLM workflows.",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )


    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],     # Update this in production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


    app.include_router(api_router, prefix="/api/v1")


    @app.get("/")
    async def root():
        return {
            "message": "Welcome to PPT/PDF/XLSX Info Extractor API",
            "version": "1.0.0",
            "docs": "/docs",
            "health": "/api/v1/system/health"
        }


    @app.exception_handler(HTTPException)
    async def http_exception_handler(request, exc):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
        )

    @app.exception_handler(500)
    async def internal_server_error_handler(request, exc):
        logger.error(f"Internal server error: {exc}")
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error occurred"},
        )

    return app


app = create_application()