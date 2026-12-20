import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.clinical import router as clinical_router
from app.api.interview import router as interview_router
from app.api.session import router as session_router

from app.api.translation import router as translation_router
from app.api.patient_record import router as patient_record_router
from app.api.auth import router as auth_router
from app.api.history_access import router as history_access_router
from app.api.doctors import router as doctors_router
from app.api.admin import router as admin_router, account_requests_router
from app.api.opd import router as opd_router

from app.database import initialize_database

logging.basicConfig(level=os.getenv("MEDIKIOSK_LOG_LEVEL", "INFO"))
logger = logging.getLogger("medikiosk")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="MediKiosk API",
    description="AI-powered clinical intake platform",
    version="0.3.0",
    lifespan=lifespan,
)

# Allow the React frontend to communicate with FastAPI.
# Override with MEDIKIOSK_CORS_ORIGINS="https://a.example,https://b.example".
_default_origins = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174"
_allowed_origins = [
    origin.strip()
    for origin in os.getenv("MEDIKIOSK_CORS_ORIGINS", _default_origins).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Log the real error server-side; never return exception text to clients."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


@app.get("/")
def root():
    return {
        "name": "MediKiosk",
        "status": "online",
        "message": "MediKiosk backend is running",
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }


app.include_router(clinical_router)
app.include_router(interview_router)
app.include_router(session_router)
app.include_router(translation_router)
app.include_router(patient_record_router)
app.include_router(auth_router)
app.include_router(history_access_router)
app.include_router(doctors_router)
app.include_router(admin_router)
app.include_router(account_requests_router)
app.include_router(opd_router)
