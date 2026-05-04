"""
api/routes.py
-------------
FastAPI router that exposes the three required endpoints plus helpers.

Endpoints
---------
POST  /ingest_logs          – bulk-ingest log lines into PostgreSQL
POST  /trigger_incident     – start an incident + launch Temporal workflow
GET   /incident_status/{id} – poll status & results of an incident
GET   /incidents            – list all incidents (convenience)
GET   /health               – liveness probe
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from temporalio.client import Client

from api.schemas import (
    IngestLogsRequest,
    IngestLogsResponse,
    IncidentListResponse,
    IncidentStatusResponse,
    TriggerIncidentRequest,
    TriggerIncidentResponse,
)
from config.settings import settings
from db.models import get_db
from db.repository import IncidentRepository, LogRepository
from workflows.incident_workflow import IncidentResolutionWorkflow, IncidentWorkflowInput

router = APIRouter()


# ── Helper: Temporal client ───────────────────────────────────────────────────

async def get_temporal_client() -> Client:
    return await Client.connect(
        settings.TEMPORAL_HOST,
        namespace=settings.TEMPORAL_NAMESPACE,
    )


# ── Health ────────────────────────────────────────────────────────────────────

@router.get("/health", tags=["Health"])
async def health():
    return {"status": "ok", "service": "incident-management-api"}


# ── 1. Ingest Logs ────────────────────────────────────────────────────────────

@router.post(
    "/ingest_logs",
    response_model=IngestLogsResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Logs"],
    summary="Ingest one or many log entries into the database",
)
async def ingest_logs(
    body: IngestLogsRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Accept a batch of log lines and persist them to PostgreSQL.
    These logs are later fetched by the Temporal workflow during incident analysis.
    """
    repo = LogRepository(db)
    log_ids: list[str] = []

    for log in body.logs:
        entry = await repo.create(
            service_name=log.service_name,
            level=log.level,
            message=log.message,
            raw_payload=log.raw_payload,
            timestamp=log.timestamp,
        )
        log_ids.append(str(entry.id))

    return IngestLogsResponse(ingested=len(log_ids), log_ids=log_ids)


# ── 2. Trigger Incident ───────────────────────────────────────────────────────

@router.post(
    "/trigger_incident",
    response_model=TriggerIncidentResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["Incidents"],
    summary="Trigger a new incident and start the AI analysis workflow",
)
async def trigger_incident(
    body: TriggerIncidentRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Creates an incident record in PostgreSQL and starts a Temporal workflow
    that will automatically:
      1. Fetch related logs
      2. Analyze them with AI agents
      3. Identify root cause
      4. Suggest / execute resolution
      5. Persist all results
    """
    # Generate unique IDs
    incident_id = str(uuid.uuid4())
    workflow_id = f"incident-{incident_id}"

    # Persist the incident record FIRST (workflow will update it)
    repo = IncidentRepository(db)
    incident = await repo.create(
        title=body.title,
        service_name=body.service_name,
        severity=body.severity,
        workflow_id=workflow_id,
        log_entry_id=body.log_entry_id,
    )

    # Start the Temporal workflow asynchronously
    try:
        client = await get_temporal_client()
        await client.start_workflow(
            IncidentResolutionWorkflow.run,
            IncidentWorkflowInput(
                incident_id=str(incident.id),
                incident_title=body.title,
                service_name=body.service_name,
                severity=body.severity,
            ),
            id=workflow_id,
            task_queue=settings.TEMPORAL_TASK_QUEUE,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Could not start Temporal workflow: {exc}",
        )

    return TriggerIncidentResponse(
        incident_id=str(incident.id),
        workflow_id=workflow_id,
        status="OPEN",
        message="Incident created. AI analysis workflow started asynchronously.",
    )


# ── 3. Incident Status ────────────────────────────────────────────────────────

@router.get(
    "/incident_status/{incident_id}",
    response_model=IncidentStatusResponse,
    tags=["Incidents"],
    summary="Poll the status and AI results of an incident",
)
async def incident_status(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
):
    """
    Returns the current status and all AI-generated analysis for an incident.
    Poll this endpoint until status == 'RESOLVED' or 'FAILED'.
    """
    repo = IncidentRepository(db)
    incident = await repo.get_by_id(incident_id)

    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id} not found.",
        )

    return IncidentStatusResponse(**incident.to_dict())


# ── 4. List Incidents (bonus) ─────────────────────────────────────────────────

@router.get(
    "/incidents",
    response_model=IncidentListResponse,
    tags=["Incidents"],
    summary="List all incidents (most recent first)",
)
async def list_incidents(db: AsyncSession = Depends(get_db)):
    repo = IncidentRepository(db)
    incidents = await repo.list_all(limit=50)
    return IncidentListResponse(
        total=len(incidents),
        incidents=[IncidentStatusResponse(**i.to_dict()) for i in incidents],
    )
