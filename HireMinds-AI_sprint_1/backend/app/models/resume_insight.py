"""
Cached per-resume insights (V6): improvement suggestions and recommended jobs.

Both are derived data. Rows are keyed by fingerprints of their inputs, so a stale
row is detected by comparison and recomputed, never trusted.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ResumeSuggestion(Base):
    """Suggestions for one resume; ``scope_key`` is "general" or "job:<id>"."""
    __tablename__ = "resume_suggestions"
    __table_args__ = (UniqueConstraint("resume_id", "scope_key", name="uq_resume_suggestions_scope"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    resume_id: Mapped[int] = mapped_column(
        ForeignKey("resumes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(40), nullable=False, default="general")
    resume_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    # For a job scope, the job's own fingerprint (so editing the job refreshes it).
    context_fingerprint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ResumeJobRecommendation(Base):
    """Ranked recommended jobs for one resume."""
    __tablename__ = "resume_job_recommendations"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    resume_id: Mapped[int] = mapped_column(
        ForeignKey("resumes.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    resume_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    # Changes whenever an active job is added, edited or deactivated.
    jobs_fingerprint: Mapped[str] = mapped_column(String(80), nullable=False)
    job_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payload: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
