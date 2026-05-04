"""
api/schemas.py
--------------
Pydantic v2 request/response models used by all API endpoints.
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


# ── /ingest_logs ──────────────────────────────────────────────────────────────

class LogEntryIn(BaseModel):
    service_name: str = Field(..., example="payment-service")
    level: str = Field(default="INFO", example="ERROR")
    message: str = Field(..., example="Database connection timeout after 30s")
    timestamp: Optional[datetime] = None
    raw_payload: Optional[str] = None


class IngestLogsRequest(BaseModel):
    logs: List[LogEntryIn] = Field(..., min_length=1)


class IngestLogsResponse(BaseModel):
    ingested: int
    log_ids: List[str]


# ── /trigger_incident ─────────────────────────────────────────────────────────

class TriggerIncidentRequest(BaseModel):
    title: str = Field(..., example="Payment service database connection pool exhausted")
    service_name: str = Field(..., example="payment-service")
    severity: str = Field(default="HIGH", example="CRITICAL")
    log_entry_id: Optional[str] = Field(
        default=None,
        description="UUID of a specific log entry that triggered this incident",
    )


class TriggerIncidentResponse(BaseModel):
    incident_id: str
    workflow_id: str
    status: str
    message: str


# ── /incident_status ──────────────────────────────────────────────────────────

class IncidentStatusResponse(BaseModel):
    incident_id: str
    title: str
    severity: str
    status: str
    service_name: str
    workflow_id: Optional[str]

    # AI outputs (populated after RESOLVED)
    log_analysis: Optional[str]
    root_cause: Optional[str]
    resolution: Optional[str]
    resolution_status: Optional[str]

    created_at: Optional[str]
    updated_at: Optional[str]


# ── /incidents (list all) ─────────────────────────────────────────────────────

class IncidentListResponse(BaseModel):
    total: int
    incidents: List[IncidentStatusResponse]
