"""
Hiring pipeline service (Lane Y).

Contracts C5, C6 and C7 from TEAM_PLAYBOOK.md Section 3, plus the state machine
behind them. Every status change the pipeline makes goes through ``transition``
and the ``TRANSITIONS`` table, and writes an ``application_events`` audit row.
Only this service and recruiter actions change an application's status.

Signatures of the contract functions are frozen: new optional arguments are fine,
changes are not.
"""
import logging
from typing import Any, Dict, Optional, Set, Tuple

from fastapi import BackgroundTasks, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.job import ApplicationEvent, ApplicationStatus, JobApplication
from app.models.notification import Notification
from app.services import notification_service

logger = logging.getLogger(__name__)

S = ApplicationStatus

# Events. Plain strings so they can be stored in audit rows and logged.
SCREEN_PASS, SCREEN_FAIL = "screen_pass", "screen_fail"
INVITE_ASSESSMENT, INVITE_INTERVIEW = "invite_assessment", "invite_interview"
ASSESSMENT_PASS, ASSESSMENT_FAIL = "assessment_pass", "assessment_fail"
INTERVIEW_PASS, INTERVIEW_FAIL = "interview_pass", "interview_fail"
ACCEPT, REJECT = "accept", "reject"

# The whole pipeline in one place (TEAM_PLAYBOOK.md Section 1).
TRANSITIONS: Dict[Tuple[ApplicationStatus, str], ApplicationStatus] = {
    (S.APPLIED, SCREEN_PASS): S.SHORTLISTED,
    (S.APPLIED, SCREEN_FAIL): S.NOT_PROGRESSED,
    (S.SHORTLISTED, INVITE_ASSESSMENT): S.ASSESSMENT_PENDING,
    (S.SHORTLISTED, INVITE_INTERVIEW): S.INTERVIEW_PENDING,
    (S.ASSESSMENT_PENDING, ASSESSMENT_PASS): S.INTERVIEW_PENDING,
    (S.ASSESSMENT_PENDING, ASSESSMENT_FAIL): S.NOT_PROGRESSED,
    (S.INTERVIEW_PENDING, INTERVIEW_PASS): S.RECOMMENDED,
    (S.INTERVIEW_PENDING, INTERVIEW_FAIL): S.NOT_PROGRESSED,
    (S.RECOMMENDED, ACCEPT): S.ACCEPTED,
    (S.RECOMMENDED, REJECT): S.REJECTED,
}

# Notification types written by the pipeline.
NEW_APPLICATION = "new_application"
APPLICATION_SHORTLISTED = "application_shortlisted"
APPLICATION_NOT_PROGRESSED = "application_not_progressed"


class InvalidTransition(Exception):
    """The event is not allowed from the application's current status."""


def transition(
    db: Session,
    application: JobApplication,
    event: str,
    *,
    actor_type: str = "system",
    actor_id: Optional[int] = None,
    reason: Optional[str] = None,
    details: Optional[dict] = None,
) -> ApplicationEvent:
    """
    Apply ``event`` to ``application`` and write the audit row, in the caller's
    transaction (flush only, never commit). Raises ``InvalidTransition`` when the
    table has no such edge, so a stale or duplicate call cannot skip a stage.
    """
    target = TRANSITIONS.get((application.status, event))
    if target is None:
        current = getattr(application.status, "value", application.status)
        raise InvalidTransition(f"'{event}' is not allowed from '{current}'")
    record = ApplicationEvent(
        application_id=application.id,
        from_status=application.status.value,
        to_status=target.value,
        actor_type=actor_type,
        actor_id=actor_id,
        reason=reason,
        details=details,
    )
    application.status = target
    db.add(record)
    db.flush()
    return record


def _notify_once(
    db: Session,
    user_id: int,
    type_: str,
    title: str,
    message: str,
    link: Optional[str],
    application: JobApplication,
    email: bool = True,
) -> Optional[Notification]:
    """Notification for an application event, written at most once per (user, type, application)."""
    already = (
        db.query(Notification.id)
        .filter(
            Notification.user_id == user_id,
            Notification.type == type_,
            Notification.application_id == application.id,
        )
        .first()
    )
    if already:
        return None
    return notification_service.notify(
        db, user_id, type_, title, message, link=link, application_id=application.id, email=email, commit=False
    )


def _send_emails(db: Session, notifications, background_tasks: Optional[BackgroundTasks]) -> None:
    """Queue email only after the transaction that wrote the notifications has committed."""
    for note in notifications:
        try:
            db.refresh(note)
            notification_service.send_pending_email(db, note, background_tasks)
        except Exception:  # noqa: BLE001 - email is best effort
            logger.warning("Could not queue email for notification %s", getattr(note, "id", "?"))


def _flag(db: Session, application_id: int, text: str) -> None:
    """Record a system fault on the application without touching its status."""
    application = db.get(JobApplication, application_id)
    if application is not None:
        application.pipeline_flag = text[:200]
        db.commit()


# =========================================================================== #
# Y4: screening on apply                                                       #
# =========================================================================== #
def screen_application(
    db: Session,
    application: JobApplication,
    background_tasks: Optional[BackgroundTasks] = None,
    use_semantic: Optional[bool] = None,
) -> JobApplication:
    """
    Screen a new application against its job (contract C2) and move it.

    * Always tells the recruiter about the new application (once).
    * ATS >= job.shortlist_threshold -> shortlisted, otherwise not_progressed.
      Not progressed is not a rejection: a recruiter can override it.
    * Idempotent: an application that is no longer ``applied`` is left alone and
      no second event or notification is written.
    * A fault, or an ATS result with no score (not enough data to judge), leaves
      the status unchanged and sets ``pipeline_flag``. A candidate is never
      stopped because of our error or because their resume could not be read.
    """
    application_id = application.id
    pending_email = []
    try:
        job = application.job
        recruiter_note = _notify_once(
            db, job.recruiter_id, NEW_APPLICATION, "New application",
            f"{application.candidate.full_name} applied for {job.title}.",
            f"/recruiter/jobs/{job.id}/applicants", application,
        )
        if recruiter_note is not None:
            pending_email.append(recruiter_note)
        db.commit()
    except Exception:  # noqa: BLE001 - a notification problem must not block screening
        logger.exception("New-application notification failed for application %s", application_id)
        db.rollback()
        pending_email = []

    application = db.get(JobApplication, application_id)
    job = application.job
    if application.status != S.APPLIED or not job.pipeline_enabled:
        _send_emails(db, pending_email, background_tasks)
        return application

    try:
        from app.services import ats_service

        semantic = settings.PIPELINE_SCREENING_USE_SEMANTIC if use_semantic is None else use_semantic
        match, ats = ats_service.compute_and_store(db, application.resume, job, use_semantic=semantic)
        score = ats.get("ats_score")
    except Exception as exc:  # noqa: BLE001 - never fail a candidate for our fault
        logger.exception("Screening failed for application %s", application_id)
        db.rollback()
        _flag(db, application_id, f"Screening could not run ({type(exc).__name__}); needs a manual look.")
        _send_emails(db, pending_email, background_tasks)
        return db.get(JobApplication, application_id)

    application = db.get(JobApplication, application_id)
    breakdown = ats.get("breakdown") or {}
    details = {
        "ats_score": score,
        "threshold": job.shortlist_threshold,
        "ats_status": ats.get("status"),
        "confidence": ats.get("confidence"),
        "component_scores": breakdown.get("component_scores"),
        "scoring_version": ats.get("scoring_version"),
        "match_result_id": match.id,
    }
    application.screening_details = details

    if score is None:
        application.pipeline_flag = (
            f"Screening inconclusive: not enough resume data to score ({ats.get('status')}). Needs a manual look."
        )[:200]
        db.commit()
        _send_emails(db, pending_email, background_tasks)
        return application

    application.screening_score = float(score)
    application.pipeline_flag = None
    passed = score >= job.shortlist_threshold
    details["passed"] = passed
    reason = (
        f"ATS score {score:.1f} {'meets' if passed else 'is below'} the job's shortlist mark of "
        f"{job.shortlist_threshold:g}."
    )
    transition(db, application, SCREEN_PASS if passed else SCREEN_FAIL, reason=reason, details=details)
    if passed:
        note = _notify_once(
            db, application.candidate_id, APPLICATION_SHORTLISTED, "You have been shortlisted",
            f"Your application for {job.title} at {job.company_name} passed the resume screening.",
            "/candidate/applications", application,
        )
    else:
        note = _notify_once(
            db, application.candidate_id, APPLICATION_NOT_PROGRESSED, "Application update",
            f"Your application for {job.title} at {job.company_name} did not pass the automatic resume "
            "screening. A recruiter can still review it.",
            "/candidate/applications", application,
        )
    if note is not None:
        pending_email.append(note)
    db.commit()
    _send_emails(db, pending_email, background_tasks)
    return application


# =========================================================================== #
# Contract stubs (replaced by the real implementations in Y5)                  #
# =========================================================================== #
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
