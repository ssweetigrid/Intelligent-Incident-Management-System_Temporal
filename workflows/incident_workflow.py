"""
workflows/incident_workflow.py
-------------------------------
Temporal Workflow – orchestrates the full incident lifecycle.

Flow:
  OPEN → ANALYZING → RESOLVED  (happy path)
             └──────────────→ FAILED   (any unrecoverable error)

The workflow is:
  • Resumable   – survives worker crashes; Temporal replays history
  • Fault-tolerant – each activity has retry policies
  • Auditable   – every step is logged in Temporal's event history
"""

from __future__ import annotations

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from config.settings import settings
    from workflows.activities import (
        analyze_logs_activity,
        fetch_logs_activity,
        identify_root_cause_activity,
        save_results_activity,
        suggest_resolution_activity,
        update_incident_status_activity,
    )


# ── Retry Policy ──────────────────────────────────────────────────────────────

DEFAULT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=5),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=2),
    maximum_attempts=settings.DEFAULT_ACTIVITY_MAX_ATTEMPTS,
)

AI_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=10),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=5),
    maximum_attempts=settings.AI_ACTIVITY_MAX_ATTEMPTS,
)


# ── Workflow Input ────────────────────────────────────────────────────────────

from dataclasses import dataclass


@dataclass
class IncidentWorkflowInput:
    incident_id: str
    incident_title: str
    service_name: str
    severity: str


# ── Workflow Definition ───────────────────────────────────────────────────────

@workflow.defn(name="IncidentResolutionWorkflow")
class IncidentResolutionWorkflow:
    """
    End-to-end incident resolution workflow.

    Steps
    -----
    1. Mark incident as ANALYZING
    2. Fetch relevant logs from Postgres
    3. Analyze logs with LogAnalyzerAgent
    4. Identify root cause with RootCauseAnalyzerAgent
    5. Suggest resolution with ResolutionSuggesterAgent
    6. Persist all results & mark RESOLVED
    """

    @workflow.run
    async def run(self, input: IncidentWorkflowInput) -> dict:
        workflow.logger.info(
            f"[Workflow] Starting incident resolution | id={input.incident_id} | "
            f"service={input.service_name} | severity={input.severity}"
        )

        try:
            # ── Step 1: Mark as ANALYZING ────────────────────────────────────
            await workflow.execute_activity(
                update_incident_status_activity,
                args=[input.incident_id, "ANALYZING"],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=DEFAULT_RETRY,
            )

            # ── Step 2: Fetch Logs ────────────────────────────────────────────
            workflow.logger.info("[Workflow] Fetching logs from database...")
            log_entries: list[dict] = await workflow.execute_activity(
                fetch_logs_activity,
                args=[input.service_name],
                start_to_close_timeout=timedelta(seconds=60),
                retry_policy=DEFAULT_RETRY,
            )
            workflow.logger.info(f"[Workflow] Fetched {len(log_entries)} log entries.")

            # ── Step 3: Analyze Logs ──────────────────────────────────────────
            workflow.logger.info("[Workflow] Running LogAnalyzerAgent...")
            log_analysis: str = await workflow.execute_activity(
                analyze_logs_activity,
                args=[input.service_name, log_entries],
                start_to_close_timeout=timedelta(minutes=3),
                retry_policy=AI_RETRY,
            )

            # ── Step 4: Root Cause Analysis ───────────────────────────────────
            workflow.logger.info("[Workflow] Running RootCauseAnalyzerAgent...")
            root_cause: str = await workflow.execute_activity(
                identify_root_cause_activity,
                args=[input.incident_title, input.service_name, log_analysis],
                start_to_close_timeout=timedelta(minutes=3),
                retry_policy=AI_RETRY,
            )

            # ── Step 5: Resolution ────────────────────────────────────────────
            workflow.logger.info("[Workflow] Running ResolutionSuggesterAgent...")
            resolution_result: dict = await workflow.execute_activity(
                suggest_resolution_activity,
                args=[input.incident_title, input.service_name, log_analysis, root_cause],
                start_to_close_timeout=timedelta(minutes=3),
                retry_policy=AI_RETRY,
            )

            # ── Step 6: Persist results ───────────────────────────────────────
            workflow.logger.info("[Workflow] Saving results to database...")
            await workflow.execute_activity(
                save_results_activity,
                args=[
                    input.incident_id,
                    log_analysis,
                    root_cause,
                    resolution_result["resolution"],
                    resolution_result["resolution_status"],
                ],
                start_to_close_timeout=timedelta(seconds=60),
                retry_policy=DEFAULT_RETRY,
            )

            workflow.logger.info(
                f"[Workflow] ✅ Incident {input.incident_id} resolved successfully. "
                f"Resolution type: {resolution_result['resolution_status']}"
            )

            return {
                "incident_id": input.incident_id,
                "status": "RESOLVED",
                "resolution_status": resolution_result["resolution_status"],
                "log_entries_analyzed": len(log_entries),
            }

        except ActivityError as exc:
            workflow.logger.error(
                f"[Workflow] ❌ Activity failed for incident {input.incident_id}: {exc}"
            )
            # Best-effort: mark the incident as FAILED
            try:
                await workflow.execute_activity(
                    update_incident_status_activity,
                    args=[input.incident_id, "FAILED"],
                    start_to_close_timeout=timedelta(seconds=30),
                    retry_policy=RetryPolicy(maximum_attempts=2),
                )
            except Exception:
                pass

            raise   # re-raise so Temporal records the workflow as failed
