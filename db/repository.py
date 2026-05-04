"""
db/repository.py
----------------
All database CRUD operations, grouped cleanly.
Agents and workflows call ONLY these functions – never raw SQL.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Incident, IncidentStatus, LogEntry, LogLevel, Severity


# ── Log Repository ────────────────────────────────────────────────────────────

class LogRepository:

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self,
        service_name: str,
        level: str,
        message: str,
        raw_payload: Optional[str] = None,
        timestamp: Optional[datetime] = None,
    ) -> LogEntry:
        entry = LogEntry(
            service_name=service_name,
            level=LogLevel(level.upper()),
            message=message,
            raw_payload=raw_payload,
            timestamp=timestamp or datetime.utcnow(),
        )
        self.session.add(entry)
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def get_recent_by_service(
        self,
        service_name: str,
        minutes: int = 30,
        limit: int = 100,
    ) -> list[LogEntry]:
        cutoff = datetime.utcnow() - timedelta(minutes=minutes)
        result = await self.session.execute(
            select(LogEntry)
            .where(LogEntry.service_name == service_name)
            .where(LogEntry.timestamp >= cutoff)
            .order_by(LogEntry.timestamp.desc())
            .limit(limit)
        )
        return result.scalars().all()

    async def get_errors_by_service(
        self,
        service_name: str,
        minutes: int = 60,
    ) -> list[LogEntry]:
        cutoff = datetime.utcnow() - timedelta(minutes=minutes)
        result = await self.session.execute(
            select(LogEntry)
            .where(LogEntry.service_name == service_name)
            .where(LogEntry.level.in_([LogLevel.ERROR, LogLevel.CRITICAL]))
            .where(LogEntry.timestamp >= cutoff)
            .order_by(LogEntry.timestamp.desc())
        )
        return result.scalars().all()


# ── Incident Repository ───────────────────────────────────────────────────────

class IncidentRepository:

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self,
        title: str,
        service_name: str,
        severity: str,
        workflow_id: str,
        log_entry_id: Optional[str] = None,
    ) -> Incident:
        incident = Incident(
            title=title,
            service_name=service_name,
            severity=Severity(severity.upper()),
            workflow_id=workflow_id,
            log_entry_id=uuid.UUID(log_entry_id) if log_entry_id else None,
            status=IncidentStatus.OPEN,
        )
        self.session.add(incident)
        await self.session.commit()
        await self.session.refresh(incident)
        return incident

    async def get_by_id(self, incident_id: str) -> Optional[Incident]:
        result = await self.session.execute(
            select(Incident).where(Incident.id == uuid.UUID(incident_id))
        )
        return result.scalar_one_or_none()

    async def get_by_workflow_id(self, workflow_id: str) -> Optional[Incident]:
        result = await self.session.execute(
            select(Incident).where(Incident.workflow_id == workflow_id)
        )
        return result.scalar_one_or_none()

    async def update_status(self, incident_id: str, status: IncidentStatus) -> None:
        await self.session.execute(
            update(Incident)
            .where(Incident.id == uuid.UUID(incident_id))
            .values(status=status)
        )
        await self.session.commit()

    async def save_analysis_results(
        self,
        incident_id: str,
        log_analysis: str,
        root_cause: str,
        resolution: str,
        resolution_status: str,
        status: IncidentStatus,
    ) -> None:
        await self.session.execute(
            update(Incident)
            .where(Incident.id == uuid.UUID(incident_id))
            .values(
                log_analysis=log_analysis,
                root_cause=root_cause,
                resolution=resolution,
                resolution_status=resolution_status,
                status=status,
            )
        )
        await self.session.commit()

    async def list_all(self, limit: int = 50) -> list[Incident]:
        result = await self.session.execute(
            select(Incident).order_by(Incident.created_at.desc()).limit(limit)
        )
        return result.scalars().all()
