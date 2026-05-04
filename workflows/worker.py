"""
workflows/worker.py
-------------------
Temporal Worker – registers the workflow and all activities,
then polls the task queue indefinitely.

Run separately from the API server:
    python -m workflows.worker
"""

from __future__ import annotations

import asyncio
import logging

from temporalio.client import Client
from temporalio.worker import Worker

from config.settings import settings
from db.models import init_db
from workflows.activities import (
    analyze_logs_activity,
    fetch_logs_activity,
    identify_root_cause_activity,
    save_results_activity,
    suggest_resolution_activity,
    update_incident_status_activity,
)
from workflows.incident_workflow import IncidentResolutionWorkflow

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main() -> None:
    logger.info("🔧 Initialising database tables...")
    await init_db()

    logger.info(f"⏳ Connecting to Temporal at {settings.TEMPORAL_HOST}...")
    client = await Client.connect(
        settings.TEMPORAL_HOST,
        namespace=settings.TEMPORAL_NAMESPACE,
    )

    logger.info(f"🚀 Starting worker on task queue: {settings.TEMPORAL_TASK_QUEUE}")
    worker = Worker(
        client,
        task_queue=settings.TEMPORAL_TASK_QUEUE,
        workflows=[IncidentResolutionWorkflow],
        activities=[
            fetch_logs_activity,
            analyze_logs_activity,
            identify_root_cause_activity,
            suggest_resolution_activity,
            save_results_activity,
            update_incident_status_activity,
        ],
    )

    logger.info("✅ Worker started. Listening for tasks…")
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
