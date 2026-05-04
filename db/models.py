"""
db/models.py
------------
SQLAlchemy async models + engine/session factory.
All database interaction lives here.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Column, DateTime, Enum, ForeignKey, Integer, String, Text, func
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, relationship

from config.settings import settings


# ── Engine & Session ──────────────────────────────────────────────────────────

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)


async def get_db() -> AsyncSession:
    """FastAPI dependency that yields an async DB session."""
    async with AsyncSessionLocal() as session:
        yield session


# ── Base ──────────────────────────────────────────────────────────────────────

class Base(DeclarativeBase):
    pass


# ── Enums ─────────────────────────────────────────────────────────────────────

class Severity(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class IncidentStatus(str, enum.Enum):
    OPEN = "OPEN"
    ANALYZING = "ANALYZING"
    RESOLVED = "RESOLVED"
    FAILED = "FAILED"


class LogLevel(str, enum.Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


# ── Tables ────────────────────────────────────────────────────────────────────

class LogEntry(Base):
    """Raw log lines ingested via /ingest_logs."""

    __tablename__ = "log_entries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    service_name = Column(String(120), nullable=False, index=True)
    level = Column(Enum(LogLevel), nullable=False, default=LogLevel.INFO)
    message = Column(Text, nullable=False)
    raw_payload = Column(Text, nullable=True)          # full JSON if sent
    timestamp = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # back-ref from incidents
    incidents = relationship("Incident", back_populates="log_entry")


class Incident(Base):
    """An incident triggered against one or more log entries."""

    __tablename__ = "incidents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title = Column(String(255), nullable=False)
    severity = Column(Enum(Severity), nullable=False, default=Severity.MEDIUM)
    status = Column(Enum(IncidentStatus), nullable=False, default=IncidentStatus.OPEN, index=True)
    service_name = Column(String(120), nullable=False, index=True)

    # Temporal
    workflow_id = Column(String(255), nullable=True, unique=True)

    # FK to the triggering log (optional – can be NULL for manual incidents)
    log_entry_id = Column(UUID(as_uuid=True), ForeignKey("log_entries.id"), nullable=True)
    log_entry = relationship("LogEntry", back_populates="incidents")

    # AI outputs
    log_analysis = Column(Text, nullable=True)
    root_cause = Column(Text, nullable=True)
    resolution = Column(Text, nullable=True)
    resolution_status = Column(String(80), nullable=True)   # e.g. "AUTO_RESOLVED" / "MANUAL_REQUIRED"

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    def to_dict(self) -> dict:
        return {
            "incident_id": str(self.id),
            "title": self.title,
            "severity": self.severity,
            "status": self.status,
            "service_name": self.service_name,
            "workflow_id": self.workflow_id,
            "log_analysis": self.log_analysis,
            "root_cause": self.root_cause,
            "resolution": self.resolution,
            "resolution_status": self.resolution_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


# ── DB Init ───────────────────────────────────────────────────────────────────

async def init_db() -> None:
    """Create all tables (dev-only; use Alembic in production)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
