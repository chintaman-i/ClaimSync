"""
FastAPI application entry point for ClaimSync.

Run locally from the Backend folder:
    uvicorn main:app --reload
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from routes.admin import router as admin_router
from routes.auth import router as auth_router
from routes.claims import router as claims_router
from routes.customers import router as customers_router
from routes.documents import router as documents_router
from routes.nominees import router as nominees_router
from routes.policies import router as policies_router
from routes.verification import router as verification_router
from schemas import HealthResponse
from services.firebase_auth import is_firebase_configured

BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(dotenv_path=BACKEND_DIR / ".env")


def get_cors_origins() -> list[str]:
    """Read comma-separated allowed frontend origins from CORS_ORIGINS in Backend/.env."""
    raw = os.getenv("CORS_ORIGINS", "").strip()
    if not raw:
        return ["http://localhost:5173", "http://127.0.0.1:5173"]
    return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]


def create_app() -> FastAPI:
    """Build and configure the FastAPI application with all ClaimSync routers."""
    app_name = os.getenv("APP_NAME", "ClaimSync API").strip() or "ClaimSync API"
    app_env = os.getenv("APP_ENV", "development").strip() or "development"

    application = FastAPI(
        title=app_name,
        version="1.0.0",
        description=(
            "AI-Powered Life Insurance Claims Management & Document Verification System. "
            "AI checks are decision-support only; final claim decisions remain human-led."
        ),
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    # Register all API routers
    application.include_router(auth_router)
    application.include_router(customers_router)
    application.include_router(policies_router)
    application.include_router(nominees_router)
    application.include_router(claims_router)
    application.include_router(documents_router)
    application.include_router(verification_router)
    application.include_router(admin_router)

    @application.get("/", tags=["System"])
    def root() -> dict[str, str]:
        return {
            "service": app_name,
            "status": "running",
            "docs": "/docs",
        }

    @application.get("/api/health", response_model=HealthResponse, tags=["System"])
    def health_check() -> HealthResponse:
        firebase_ready = is_firebase_configured()
        database_ready = bool(os.getenv("DATABASE_URL", "").strip())

        notes: list[str] = []
        if not firebase_ready:
            notes.append(
                "Firebase Admin credentials are not configured yet; real token verification is unavailable."
            )
        if not database_ready:
            notes.append("DATABASE_URL is not configured yet in Backend/.env.")

        return HealthResponse(
            status="ok",
            app_name=app_name,
            environment=app_env,
            firebase_configured=firebase_ready,
            database_configured=database_ready,
            note=" ".join(notes) if notes else None,
        )

    return application


app = create_app()
