"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.logging_config import setup_logging
from app.database.database import init_db
from app.services.monitoring_service import MonitoringService
from app.api.routes import router

# ---------------------------------------------------------------------------
# Set up logging
# ---------------------------------------------------------------------------
setup_logging()
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Global monitoring service (single instance)
# ---------------------------------------------------------------------------
monitoring_service = MonitoringService()

# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown logic."""
    logger.info("Starting %s …", settings.APP_NAME)

    # Initialise DB
    init_db()
    logger.info("Database initialised.")

    # Load ML model
    loaded = monitoring_service.inference_engine.load_model(settings.MODEL_PATH)
    if loaded:
        logger.info("ML model loaded successfully.")
    else:
        logger.warning("ML model NOT loaded – system runs in degraded mode.")

    # Connect Arduino (optional)
    if settings.SERIAL_PORT:
        connected = monitoring_service.serial_manager.connect(
            settings.SERIAL_PORT, settings.SERIAL_BAUD
        )
        if connected:
            logger.info("Arduino connected on %s.", settings.SERIAL_PORT)
        else:
            logger.warning("Arduino NOT connected on %s.", settings.SERIAL_PORT)

    yield  # ← application runs here

    # Shutdown
    logger.info("Shutting down …")
    if monitoring_service.is_monitoring:
        await monitoring_service.stop_monitoring()
    monitoring_service.serial_manager.disconnect()
    logger.info("Shutdown complete.")

# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="AI + IoT Driver Drowsiness Detection and Safety Monitoring System",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routes
app.include_router(router)
