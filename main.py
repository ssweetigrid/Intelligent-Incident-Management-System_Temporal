"""
main.py
-------
FastAPI application entry point.

Start the API:
    uvicorn main:app --reload --port 8000

Start the Temporal worker (separate terminal):
    python -m workflows.worker
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import router
from config.settings import settings
from db.models import init_db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Intelligent Incident Management System",
    description=(
        "AI-powered incident management: ingest logs, trigger incidents, "
        "and let multi-agent AI (via Temporal workflows) analyze, diagnose, and resolve them."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Startup ───────────────────────────────────────────────────────────────────

@app.on_event("startup")
async def startup():
    logger.info("🚀 Starting Incident Management API...")
    await init_db()
    logger.info("✅ Database tables verified/created.")


# ── Routes ────────────────────────────────────────────────────────────────────

app.include_router(router)


# ── Root ──────────────────────────────────────────────────────────────────────

@app.get("/", tags=["Root"])
async def root():
    return {
        "service": "Intelligent Incident Management System",
        "version": "1.0.0",
        "docs": "/docs",
        "endpoints": {
            "ingest_logs": "POST /ingest_logs",
            "trigger_incident": "POST /trigger_incident",
            "incident_status": "GET /incident_status/{incident_id}",
            "list_incidents": "GET /incidents",
            "health": "GET /health",
        },
    }
