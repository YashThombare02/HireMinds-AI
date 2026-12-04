"""
Hiring pipeline service (Lane Y).

STUBS for contracts C5, C6 and C7 from TEAM_PLAYBOOK.md Section 3. The real
state machine (screening, transitions, audit events, override) lands in steps
Y4 and Y5. Until then the two ``on_*`` hooks are safe no-ops, so the assessment
and interview lanes can wire them in now without changing any application
status. ``require_application_status`` is already functional because it only
reads data.

Signatures are frozen: new optional arguments are fine, changes are not.
"""
from typing import Any, Set

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.job import ApplicationStatus, JobApplication


def on_assessment_evaluated(db: Session, attempt: Any) -> None:
    """Contract C5: an assessment attempt has been graded. Stub: does nothing."""
    return None


def on_interview_evaluated(db: Session, session: Any) -> None:
    """Contract C6: an official interview has been finalized. Stub: does nothing."""
    return None


def require_application_status(
    db: Session,
    application_id: int,
    candidate_id: int,
    allowed: Set[ApplicationStatus],
) -> JobApplication:
    """
    Contract C7: stage gate.

    Returns the application when it belongs to ``candidate_id`` and its status is
    in ``allowed``. Raises 404 when the application does not exist or is not the
    candidate's (never 403, so an id's existence is not leaked) and 409 when the
    status is wrong. Read-only: never changes a status.
    """
    application = (
        db.query(JobApplication)
        .filter(
            JobApplication.id == application_id,
            JobApplication.candidate_id == candidate_id,
        )
        .first()
    )
    if application is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Application not found",
        )
    if application.status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Application is not in a stage that allows this action",
        )
    return application
