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

# Recruiter actions are edges of the same table. They are not "events" the
# system can raise: only ``recruiter_override`` / ``recruiter_decide`` use them.
#
# Forward order of the automated stages. A recruiter may move an application to
# any later stage (this is how a not_progressed candidate gets a second chance).
STAGE_ORDER = [S.APPLIED, S.SHORTLISTED, S.ASSESSMENT_PENDING, S.INTERVIEW_PENDING, S.RECOMMENDED]
FINAL = {S.ACCEPTED, S.REJECTED}
# Legacy manual statuses that existing clients still send.
LEGACY_MANUAL = {S.UNDER_REVIEW, S.INTERVIEW_SCHEDULED}


def override_event(target: ApplicationStatus) -> str:
    return f"override:{target.value}"


def decision_event(target: ApplicationStatus) -> str:
    return f"decide:{target.value}"


def manual_event(target: ApplicationStatus) -> str:
    return f"manual:{target.value}"


for _i, _src in enumerate(STAGE_ORDER):
    for _dst in STAGE_ORDER[_i + 1:]:
        TRANSITIONS[(_src, override_event(_dst))] = _dst
for _dst in STAGE_ORDER[1:]:  # second chance after an automatic stop
    TRANSITIONS[(S.NOT_PROGRESSED, override_event(_dst))] = _dst
_NON_FINAL = set(STAGE_ORDER) | LEGACY_MANUAL | {S.NOT_PROGRESSED}
for _src in _NON_FINAL:
    for _dst in FINAL:
        TRANSITIONS[(_src, decision_event(_dst))] = _dst
    for _dst in LEGACY_MANUAL:
        if _src != _dst:
            TRANSITIONS[(_src, manual_event(_dst))] = _dst
# Legacy rows can also be moved forward by a recruiter.
for _src in LEGACY_MANUAL:
    for _dst in STAGE_ORDER[1:]:
        TRANSITIONS[(_src, override_event(_dst))] = _dst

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
    if not passed:
        application.stage_failed = "screening"
    if passed:
        note = invite_shortlisted(db, application)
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
# Y5: invites, the real contracts, recruiter override and rescreen             #
# =========================================================================== #
ASSESSMENT_INVITED = "assessment_invited"
INTERVIEW_INVITED = "interview_invited"
CANDIDATE_RECOMMENDED = "candidate_recommended"
APPLICATION_MOVED = "application_moved"
INTERVIEW_COMPLETED = "interview_completed"

MIN_REASON_LENGTH = 5


def _published_assessment(db: Session, job_id: int):
    """Contract C3, imported defensively so the pipeline works before lane L's side is on develop."""
    try:
        from app.services.assessment_service import get_published_assessment_for_job
    except ImportError:
        return None
    return get_published_assessment_for_job(db, job_id)


def _attempt_passed(attempt: Any) -> Optional[bool]:
    """Contract C4, imported defensively; ``None`` means "do not decide"."""
    try:
        from app.services.assessment_service import attempt_passed
    except ImportError:
        return None
    return attempt_passed(attempt)


def invite_shortlisted(
    db: Session, application: JobApplication, actor_type: str = "system", actor_id: Optional[int] = None
) -> Optional[Notification]:
    """
    Invite a shortlisted candidate to the next stage: the job's published
    assessment when there is one (C3), otherwise straight to the AI interview.

    Flush-only, in the caller's transaction. Returns the candidate notification to
    email after commit. If the assessment lookup itself fails the application
    stays ``shortlisted`` and is flagged: a fault must not skip a stage or stop
    the candidate.
    """
    job = application.job
    try:
        assessment = _published_assessment(db, job.id)
    except Exception:  # noqa: BLE001 - lookup fault: keep the candidate where they are
        logger.exception("Assessment lookup failed for application %s", application.id)
        application.pipeline_flag = "Could not check for a published assessment; invite pending. Needs a manual look."
        return _notify_once(
            db, application.candidate_id, APPLICATION_SHORTLISTED, "You have been shortlisted",
            f"Your application for {job.title} at {job.company_name} passed the resume screening. "
            "Your next step will be sent shortly.",
            "/candidate/applications", application,
        )
    if assessment is not None:
        transition(db, application, INVITE_ASSESSMENT, actor_type=actor_type, actor_id=actor_id,
                   reason="Shortlisted; the job has a published assessment.",
                   details={"assessment_id": assessment.id})
        return _notify_once(
            db, application.candidate_id, ASSESSMENT_INVITED, "You have been shortlisted: take the assessment",
            f"Your application for {job.title} at {job.company_name} passed the resume screening. "
            "Complete the online assessment to continue.",
            "/candidate/assessments", application,
        )
    transition(db, application, INVITE_INTERVIEW, actor_type=actor_type, actor_id=actor_id,
               reason="Shortlisted; the job has no published assessment, so the AI interview is next.")
    return _notify_once(
        db, application.candidate_id, INTERVIEW_INVITED, "You have been shortlisted: AI interview",
        f"Your application for {job.title} at {job.company_name} passed the resume screening. "
        "Start your AI interview to continue.",
        "/candidate/interviews", application,
    )


def _commit_and_email(db: Session, notes, background_tasks: Optional[BackgroundTasks] = None) -> None:
    db.commit()
    _send_emails(db, [n for n in notes if n is not None], background_tasks)


def on_assessment_evaluated(db: Session, attempt: Any) -> None:
    """
    Contract C5: an assessment attempt has been graded.

    Finds the candidate's application for the assessment's job that is waiting for
    this test. Practice or legacy attempts (no such application) are ignored.
    Pass -> interview_pending, fail -> not_progressed. When the attempt cannot be
    judged yet (C4 returns ``None``) nothing changes. Idempotent: only an
    ``assessment_pending`` application moves.
    """
    passed = _attempt_passed(attempt)
    if passed is None:
        return None
    application = (
        db.query(JobApplication)
        .filter(
            JobApplication.job_id == attempt.assessment.job_id,
            JobApplication.candidate_id == attempt.candidate_id,
            JobApplication.status == S.ASSESSMENT_PENDING,
        )
        .first()
    )
    if application is None:
        return None
    job = application.job
    details = {"attempt_id": attempt.id, "assessment_id": attempt.assessment_id, "score": attempt.score,
               "passing_score": attempt.assessment.passing_score, "passed": passed}
    if passed:
        transition(db, application, ASSESSMENT_PASS,
                   reason=f"Assessment score {attempt.score:.1f} reached the pass mark of "
                          f"{attempt.assessment.passing_score:g}.", details=details)
        application.stage_failed = None
        note = _notify_once(
            db, application.candidate_id, INTERVIEW_INVITED, "Assessment passed: AI interview next",
            f"You passed the assessment for {job.title} at {job.company_name}. Start your AI interview to continue.",
            "/candidate/interviews", application,
        )
    else:
        transition(db, application, ASSESSMENT_FAIL,
                   reason=f"Assessment score {attempt.score:.1f} is below the pass mark of "
                          f"{attempt.assessment.passing_score:g}.", details=details)
        application.stage_failed = "assessment"
        note = _notify_once(
            db, application.candidate_id, APPLICATION_NOT_PROGRESSED, "Application update",
            f"Your assessment score for {job.title} at {job.company_name} was below the pass mark. "
            "A recruiter can still review your application.",
            "/candidate/applications", application,
        )
    _commit_and_email(db, [note])
    return None


def on_interview_evaluated(db: Session, session: Any) -> None:
    """
    Contract C6: an official interview has been finalized.

    Practice interviews (no ``application_id``) never touch the pipeline. Score at
    or above ``job.interview_pass_score`` -> recommended and the recruiter is
    notified that the candidate cleared every stage; below -> not_progressed. A
    session with no evaluation yet changes nothing. Idempotent.
    """
    if getattr(session, "application_id", None) is None:
        return None
    application = (
        db.query(JobApplication)
        .filter(
            JobApplication.id == session.application_id,
            JobApplication.candidate_id == session.candidate_id,
            JobApplication.status == S.INTERVIEW_PENDING,
        )
        .first()
    )
    evaluation = getattr(session, "evaluation", None)
    if application is None or evaluation is None or evaluation.overall_score is None:
        return None
    job = application.job
    score = float(evaluation.overall_score)
    passed = score >= job.interview_pass_score
    details = {"session_id": session.id, "score": score, "pass_score": job.interview_pass_score, "passed": passed}
    notes = []
    if passed:
        transition(db, application, INTERVIEW_PASS,
                   reason=f"Interview score {score:.1f} reached the pass mark of {job.interview_pass_score:g}.",
                   details=details)
        application.stage_failed = None
        notes.append(_notify_once(
            db, job.recruiter_id, CANDIDATE_RECOMMENDED, "Candidate cleared every stage",
            f"{application.candidate.full_name} passed screening, assessment and interview for {job.title}. "
            "Your decision is needed.",
            f"/recruiter/jobs/{job.id}/applicants", application,
        ))
        notes.append(_notify_once(
            db, application.candidate_id, INTERVIEW_COMPLETED, "Interview complete",
            f"You completed every stage for {job.title} at {job.company_name}. "
            "The recruiter will make the final decision.",
            "/candidate/applications", application,
        ))
    else:
        transition(db, application, INTERVIEW_FAIL,
                   reason=f"Interview score {score:.1f} is below the pass mark of {job.interview_pass_score:g}.",
                   details=details)
        application.stage_failed = "interview"
        notes.append(_notify_once(
            db, application.candidate_id, APPLICATION_NOT_PROGRESSED, "Application update",
            f"Your interview score for {job.title} at {job.company_name} was below the pass mark. "
            "A recruiter can still review your application.",
            "/candidate/applications", application,
        ))
    _commit_and_email(db, notes)
    return None


# --------------------------------------------------------------------------- #
# Recruiter actions                                                            #
# --------------------------------------------------------------------------- #
def _owned_application(db: Session, application_id: int, recruiter) -> JobApplication:
    """The application, if it belongs to one of the recruiter's jobs (admins may act on any); else 404."""
    application = db.get(JobApplication, application_id)
    is_admin = getattr(getattr(recruiter, "role", None), "value", None) == "admin"
    if application is None or (not is_admin and application.job.recruiter_id != recruiter.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job application not found.")
    return application


def _require_reason(reason: Optional[str]) -> str:
    text = (reason or "").strip()
    if len(text) < MIN_REASON_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"A reason of at least {MIN_REASON_LENGTH} characters is required to override the pipeline.",
        )
    return text


def recruiter_override(
    db: Session,
    application_id: int,
    recruiter,
    to_status: ApplicationStatus,
    reason: Optional[str],
    background_tasks: Optional[BackgroundTasks] = None,
) -> JobApplication:
    """
    Move an application to a later stage by hand, with a mandatory reason.

    Works from ``not_progressed`` (the second chance after an automatic stop) and
    from any live stage. Cannot go backwards and cannot touch accepted/rejected.
    Moving into ``assessment_pending`` needs a published assessment, because
    otherwise the candidate would be waiting for a test that does not exist.
    """
    reason = _require_reason(reason)
    application = _owned_application(db, application_id, recruiter)
    if application.status == to_status:
        return application
    event = override_event(to_status)
    if (application.status, event) not in TRANSITIONS:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot move an application from '{application.status.value}' to '{to_status.value}'.",
        )
    job = application.job
    if to_status == S.ASSESSMENT_PENDING and _published_assessment(db, job.id) is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This job has no published assessment to invite the candidate to.",
        )
    previous = application.status
    transition(
        db, application, event, actor_type="recruiter", actor_id=recruiter.id, reason=reason,
        details={"override": True, "stage_failed": application.stage_failed,
                 "screening_score": application.screening_score},
    )
    application.stage_failed = None
    application.pipeline_flag = None
    note = _notify_once_per_event(
        db, application, APPLICATION_MOVED, "Application update",
        f"A recruiter moved your application for {job.title} at {job.company_name} forward"
        f" (from {previous.value.replace('_', ' ')} to {to_status.value.replace('_', ' ')}).",
        "/candidate/applications",
    )
    _commit_and_email(db, [note], background_tasks)
    return application


def _notify_once_per_event(db, application, type_, title, message, link) -> Notification:
    """Unlike ``_notify_once`` an application can be moved several times, so every move notifies."""
    return notification_service.notify(
        db, application.candidate_id, type_, title, message, link=link, application_id=application.id,
        email=True, commit=False,
    )


def recruiter_decide(
    db: Session,
    application_id: int,
    recruiter,
    decision: ApplicationStatus,
    reason: Optional[str] = None,
    background_tasks: Optional[BackgroundTasks] = None,
) -> JobApplication:
    """Accept or reject. Only a recruiter (or admin) ever does this; the reason is optional."""
    if decision not in FINAL:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="Decision must be 'accepted' or 'rejected'.")
    application = _owned_application(db, application_id, recruiter)
    if application.status == decision:
        return application
    if (application.status, decision_event(decision)) not in TRANSITIONS:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="This application already has a final decision.")
    job = application.job
    transition(db, application, decision_event(decision), actor_type="recruiter", actor_id=recruiter.id,
               reason=(reason or "").strip() or None, details={"decision": decision.value})
    verb = "accepted" if decision == S.ACCEPTED else "not taken forward"
    note = _notify_once_per_event(
        db, application, APPLICATION_MOVED, "Application decision",
        f"Your application for {job.title} at {job.company_name} was {verb}.", "/candidate/applications",
    )
    _commit_and_email(db, [note], background_tasks)
    return application


def recruiter_set_manual_status(
    db: Session, application_id: int, recruiter, to_status: ApplicationStatus
) -> JobApplication:
    """Legacy manual statuses (under_review, interview_scheduled); audited like everything else."""
    application = _owned_application(db, application_id, recruiter)
    if application.status == to_status:
        return application
    event = manual_event(to_status)
    if (application.status, event) not in TRANSITIONS:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"Cannot move an application from '{application.status.value}' to '{to_status.value}'.")
    transition(db, application, event, actor_type="recruiter", actor_id=recruiter.id, reason="Manual status change.")
    db.commit()
    return application


def rescreen_preview(db: Session, application_id: int, recruiter, use_semantic: Optional[bool] = None) -> Dict[str, Any]:
    """
    What re-screening would do, without changing anything: re-score the resume
    against the job as it is now and say whether the status would move.
    """
    from app.services import ats_service

    application = _owned_application(db, application_id, recruiter)
    job = application.job
    semantic = settings.PIPELINE_SCREENING_USE_SEMANTIC if use_semantic is None else use_semantic
    result = ats_service.compute_ats_score(application.resume, job, use_semantic=semantic)
    score = result.get("ats_score")
    eligible = _rescreen_eligible(application)
    passes = score is not None and score >= job.shortlist_threshold
    return {
        "application_id": application.id,
        "current_status": application.status.value,
        "current_score": application.screening_score,
        "proposed_score": score,
        "proposed_ats_status": result.get("status"),
        "confidence": result.get("confidence"),
        "threshold": job.shortlist_threshold,
        "component_scores": (result.get("breakdown") or {}).get("component_scores"),
        "eligible": eligible,
        "would_change_status": bool(eligible and passes and application.status == S.NOT_PROGRESSED),
        "would_screen": bool(eligible and application.status == S.APPLIED),
    }


def _rescreen_eligible(application: JobApplication) -> bool:
    """Only an unscreened application or one stopped by the *screening* stage can be re-screened."""
    return application.status == S.APPLIED or (
        application.status == S.NOT_PROGRESSED and application.stage_failed == "screening"
    )


def rescreen_confirm(
    db: Session,
    application_id: int,
    recruiter,
    reason: Optional[str] = None,
    background_tasks: Optional[BackgroundTasks] = None,
) -> JobApplication:
    """
    Re-run screening and apply the outcome.

    * ``applied`` (screening never completed): the normal screening path.
    * ``not_progressed`` at screening: re-score; if it now meets the job's mark the
      application is shortlisted and invited, recorded as a recruiter action. If
      it still does not, only the stored score and details are updated.
    """
    from app.services import ats_service

    application = _owned_application(db, application_id, recruiter)
    if not _rescreen_eligible(application):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Only an unscreened application or one stopped at screening can be re-screened.")
    if application.status == S.APPLIED:
        return screen_application(db, application, background_tasks)
    job = application.job
    match, ats = ats_service.compute_and_store(
        db, application.resume, job, use_semantic=settings.PIPELINE_SCREENING_USE_SEMANTIC
    )
    application = db.get(JobApplication, application_id)
    score = ats.get("ats_score")
    if score is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="The resume still does not contain enough data to be scored.")
    application.screening_score = float(score)
    details = {**(application.screening_details or {}), "ats_score": score, "threshold": job.shortlist_threshold,
               "rescreened_by": recruiter.id, "match_result_id": match.id,
               "passed": score >= job.shortlist_threshold}
    application.screening_details = details
    notes = []
    if score >= job.shortlist_threshold:
        text = (reason or "").strip() or f"Re-screened: ATS score {score:.1f} now meets the shortlist mark."
        transition(db, application, override_event(S.SHORTLISTED), actor_type="recruiter", actor_id=recruiter.id,
                   reason=text, details=details)
        application.stage_failed = None
        application.pipeline_flag = None
        notes.append(invite_shortlisted(db, application, actor_type="recruiter", actor_id=recruiter.id))
    _commit_and_email(db, notes, background_tasks)
    return application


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
