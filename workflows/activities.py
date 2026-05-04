"""
workflows/activities.py
------------------------
Temporal Activities – the smallest units of work.
Each activity is independently retried by Temporal on failure.

Activities:
  1. fetch_logs_activity       – pull relevant logs from PostgreSQL
  2. analyze_logs_activity     – call LogAnalyzerAgent
  3. identify_root_cause_activity – call RootCauseAnalyzerAgent
  4. suggest_resolution_activity  – call ResolutionSuggesterAgent
  5. save_results_activity     – persist all AI outputs back to DB
  6. update_incident_status_activity – lightweight status update
"""

from __future__ import annotations

from temporalio import activity
from temporalio.exceptions import ApplicationError

from agents import LogAnalyzerAgent, ResolutionSuggesterAgent, RootCauseAnalyzerAgent
from config.ai_client import get_model_candidates
from db.models import AsyncSessionLocal, IncidentStatus
from db.repository import IncidentRepository, LogRepository


def _raise_if_permanent_ai_error(exc: Exception) -> None:
    """Convert permanent provider failures into non-retryable Temporal errors."""
    message = str(exc)
    short_message = " ".join(message.split())[:500]
    lowered = message.lower()
    permanent_markers = [
        "quota exceeded",
        "resourceexhausted",
        "invalid api key",
        "permission denied",
        "api key not valid",
        "authentication",
        "requested entity was not found",
        "model not found",
        "unsupported model",
        "not supported for generatecontent",
    ]
    if any(marker in lowered for marker in permanent_markers):
        model_hint = ""
        if "model" in lowered or "not found" in lowered:
            model_hint = (
                f" Try one of GEMINI_MODEL/GEMINI_FALLBACK_MODELS candidates: "
                f"{', '.join(get_model_candidates())}."
            )
        raise ApplicationError(
            f"Permanent AI provider error ({exc.__class__.__name__}): {short_message}.{model_hint}",
            non_retryable=True,
        )


# ── Activity 1: Fetch Logs ────────────────────────────────────────────────────

@activity.defn
async def fetch_logs_activity(service_name: str) -> list[dict]:
    """
    Fetch recent ERROR/CRITICAL logs for a service from PostgreSQL.
    Returns a plain list[dict] (Temporal payloads must be serialisable).
    """
    async with AsyncSessionLocal() as session:
        repo = LogRepository(session)
        entries = await repo.get_recent_by_service(service_name, minutes=60, limit=100)
        return [
            {
                "id": str(e.id),
                "level": e.level.value,
                "message": e.message,
                "timestamp": e.timestamp.isoformat(),
            }
            for e in entries
        ]


# ── Activity 2: Analyze Logs ──────────────────────────────────────────────────

@activity.defn
async def analyze_logs_activity(service_name: str, log_entries: list[dict]) -> str:
    """Call LogAnalyzerAgent and return the markdown analysis string."""
    try:
        agent = LogAnalyzerAgent()
        return await agent.analyze(service_name, log_entries)
    except Exception as exc:
        _raise_if_permanent_ai_error(exc)
        raise


# ── Activity 3: Identify Root Cause ──────────────────────────────────────────

@activity.defn
async def identify_root_cause_activity(
    incident_title: str,
    service_name: str,
    log_analysis: str,
) -> str:
    """Call RootCauseAnalyzerAgent and return the root cause string."""
    try:
        agent = RootCauseAnalyzerAgent()
        return await agent.identify(incident_title, service_name, log_analysis)
    except Exception as exc:
        _raise_if_permanent_ai_error(exc)
        raise


# ── Activity 4: Suggest Resolution ───────────────────────────────────────────

@activity.defn
async def suggest_resolution_activity(
    incident_title: str,
    service_name: str,
    log_analysis: str,
    root_cause: str,
) -> dict:
    """
    Call ResolutionSuggesterAgent.
    Returns {"resolution": str, "resolution_status": str}
    """
    try:
        agent = ResolutionSuggesterAgent()
        resolution, resolution_status = await agent.suggest(
            incident_title, service_name, log_analysis, root_cause
        )
        return {"resolution": resolution, "resolution_status": resolution_status}
    except Exception as exc:
        _raise_if_permanent_ai_error(exc)
        raise


# ── Activity 5: Save Results ──────────────────────────────────────────────────

@activity.defn
async def save_results_activity(
    incident_id: str,
    log_analysis: str,
    root_cause: str,
    resolution: str,
    resolution_status: str,
) -> None:
    """Persist all AI analysis outputs to the incidents table."""
    async with AsyncSessionLocal() as session:
        repo = IncidentRepository(session)
        await repo.save_analysis_results(
            incident_id=incident_id,
            log_analysis=log_analysis,
            root_cause=root_cause,
            resolution=resolution,
            resolution_status=resolution_status,
            status=IncidentStatus.RESOLVED,
        )


# ── Activity 6: Update Incident Status ───────────────────────────────────────

@activity.defn
async def update_incident_status_activity(
    incident_id: str,
    status: str,
) -> None:
    """Simple status-only update (used at workflow start/error)."""
    async with AsyncSessionLocal() as session:
        repo = IncidentRepository(session)
        await repo.update_status(incident_id, IncidentStatus(status))
