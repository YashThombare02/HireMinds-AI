"""
Official (recruiter-gated) AI interview.

Differences from the practice interview in ``interview_service``:

* It can only be started for an application in ``interview_pending`` (contract C7).
* The session carries ``application_id`` and a time box (``deadline_at``).
* The first question is grounded in the job description, the candidate's resume
  skills and the topics they got wrong in the assessment.
* It is resumable: starting again returns the same in-progress session.
* A model or system fault never fails the candidate. The application keeps its
  status and ``pipeline_flag`` is set so a recruiter can look at it.

Practice interviews (no ``application_id``) never reach this module's pipeline
hooks and never change a status.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.assessment import AssessmentAttempt, AssessmentQuestion
from app.models.interview import InterviewQuestion, InterviewSession, InterviewStatus
from app.models.job import ApplicationStatus, JobApplication
from app.models.resume import Resume
from app.models.user import User
from app.services import interview_service, pipeline_service
from app.services.llm_client import BaseLLMClient, LLMResponseError, get_llm_client

logger = logging.getLogger(__name__)

_MAX_WEAK_AREAS = 5


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    """SQLite hands back naive datetimes; treat them as UTC."""
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def flag_application(db: Session, application_id: Optional[int], text: str) -> None:
    """Record a system fault on the application without touching its status."""
    if application_id is None:
        return
    application = db.get(JobApplication, application_id)
    if application is not None:
        application.pipeline_flag = text[:200]
        db.commit()


# --------------------------------------------------------------------------- #
# Grounding                                                                    #
# --------------------------------------------------------------------------- #
def weak_areas_from_test(db: Session, application: JobApplication) -> List[str]:
    """
    Skill tags of the questions the candidate got wrong in the assessment for this
    job, most frequent first. Empty when there was no assessment or nothing is known.
    Questions that were not evaluated (sandbox unavailable) are never counted as weak.
    """
    attempt = (
        db.query(AssessmentAttempt)
        .join(AssessmentAttempt.assessment)
        .filter(
            AssessmentAttempt.candidate_id == application.candidate_id,
            AssessmentAttempt.assessment.has(job_id=application.job_id),
        )
        .order_by(AssessmentAttempt.id.desc())
        .first()
    )
    if attempt is None:
        return []
    wrong_ids = [
        item.get("question_id")
        for item in (attempt.result_details or {}).get("answers", [])
        if item.get("is_correct") is False
    ]
    if not wrong_ids:
        return []
    counts: Dict[str, int] = {}
    for question in db.query(AssessmentQuestion).filter(AssessmentQuestion.id.in_(wrong_ids)).all():
        tag = (question.skill_tag or "").strip()
        if tag:
            counts[tag] = counts.get(tag, 0) + 1
    ordered = sorted(counts, key=lambda tag: (-counts[tag], tag.lower()))
    return ordered[:_MAX_WEAK_AREAS]


def build_first_question_prompt(
    job: Any, candidate_skills: List[str], weak_areas: List[str]
) -> str:
    required = ", ".join(job.required_skills or []) or "General Software Engineering"
    return f"""You are an expert technical interviewer running the OFFICIAL screening interview for this role.
Ask the FIRST question only. One question at a time; later questions adapt to the answers.

Position: {job.title}
Job Description: {job.description or 'N/A'}
Required Skills: {required}
Candidate's Resume Skills: {', '.join(candidate_skills) or 'Not specified'}
Weak Areas From Their Technical Test: {', '.join(weak_areas) or 'None recorded'}

Instructions:
1. Ask one open-ended technical question that matters for this job.
2. Prefer a required skill that appears on the resume. If weak areas are listed, probe one of them fairly:
   ask for reasoning, not trivia.
3. 1-3 sentences, professional and direct. Return strictly a JSON object:
{{
  "prompt": "Question text",
  "skill_tag": "Skill or concept tested",
  "difficulty": "easy|medium|hard",
  "rationale": "Why this question suits this candidate and role"
}}
"""


def _first_question(
    job: Any, candidate_skills: List[str], weak_areas: List[str], client: BaseLLMClient
) -> Dict[str, Any]:
    raw = client.generate_json(build_first_question_prompt(job, candidate_skills, weak_areas))
    if not isinstance(raw, dict):
        raise LLMResponseError("LLM response for the first official question is not a JSON object.")
    prompt = interview_service._as_text(raw.get("prompt"))
    if len(prompt) < 10:
        raise LLMResponseError("LLM returned an empty or invalid question prompt.")
    difficulty = interview_service._as_text(raw.get("difficulty")).lower()
    if difficulty not in interview_service._ALLOWED_DIFFICULTIES:
        difficulty = "medium"
    skill = interview_service._as_text(raw.get("skill_tag")) or (
        (job.required_skills or ["General"])[0]
    )
    return {
        "prompt": prompt,
        "skill_tag": skill[:120],
        "difficulty": difficulty,
        "rationale": interview_service._as_text(raw.get("rationale"))
        or "Grounded in the job description and the candidate's profile.",
    }


# --------------------------------------------------------------------------- #
# Time box                                                                     #
# --------------------------------------------------------------------------- #
def is_expired(session: InterviewSession, now: Optional[datetime] = None) -> bool:
    """True once the deadline plus the grace period has passed. Practice sessions never expire."""
    deadline = _aware(session.deadline_at)
    if deadline is None:
        return False
    limit = deadline + timedelta(seconds=settings.OFFICIAL_INTERVIEW_GRACE_SECONDS)
    return (now or _now()) > limit


def expire_if_needed(
    db: Session, session: InterviewSession, llm_client: Optional[BaseLLMClient] = None
) -> bool:
    """
    Finalize an in-progress official session whose time is up. Returns True when it
    was expired. Finalizing is safe: it scores what was answered and never fails
    the candidate for a fault (see ``finalize_official``).
    """
    if session.status != InterviewStatus.IN_PROGRESS or not is_expired(session):
        return False
    interview_service.finalize_interview_session(db, session, llm_client)
    return True


# --------------------------------------------------------------------------- #
# Start / resume                                                               #
# --------------------------------------------------------------------------- #
def start_official_interview(
    db: Session,
    candidate: User,
    application_id: int,
    llm_client: Optional[BaseLLMClient] = None,
) -> tuple[InterviewSession, bool]:
    """
    Start the official interview, or resume it. Returns ``(session, resumed)``.

    404 when the application is not the candidate's, 409 when it is not in
    ``interview_pending`` or the interview was already completed. A model failure
    while preparing the first question raises the usual LLM error (mapped to 5xx by
    the endpoint), leaves the status alone and flags the application.
    """
    application = pipeline_service.require_application_status(
        db, application_id, candidate.id, {ApplicationStatus.INTERVIEW_PENDING}
    )

    existing = (
        db.query(InterviewSession)
        .filter(InterviewSession.application_id == application.id)
        .order_by(InterviewSession.id.desc())
        .first()
    )
    if existing is not None:
        if existing.status == InterviewStatus.COMPLETED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This interview is already completed and is waiting for the recruiter.",
            )
        if expire_if_needed(db, existing, llm_client):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The interview time is up. Your answers so far were submitted.",
            )
        return existing, True

    job = application.job
    resume = db.get(Resume, application.resume_id)
    candidate_skills = interview_service._candidate_skills(resume)
    weak_areas = weak_areas_from_test(db, application)
    client = llm_client or get_llm_client()

    try:
        first = _first_question(job, candidate_skills, weak_areas, client)
    except Exception:
        flag_application(
            db, application.id,
            "The interview could not start (AI service problem). The candidate was not penalised; try again later.",
        )
        raise

    started = _now()
    session = InterviewSession(
        job_id=job.id,
        candidate_id=candidate.id,
        resume_id=application.resume_id,
        application_id=application.id,
        status=InterviewStatus.IN_PROGRESS,
        title=f"{job.title} Interview",
        description=f"Official interview for {job.title} at {job.company_name}.",
        difficulty="mixed",
        focus_areas=weak_areas,
        target_question_count=max(
            settings.INTERVIEW_MIN_QUESTION_COUNT,
            min(settings.OFFICIAL_INTERVIEW_QUESTION_COUNT, settings.INTERVIEW_MAX_QUESTION_COUNT),
        ),
        max_follow_ups=settings.INTERVIEW_MAX_FOLLOW_UPS,
        generation_model=getattr(client, "model", "unknown"),
        generation_prompt_version=settings.INTERVIEW_PROMPT_VERSION,
        started_at=started,
        deadline_at=started + timedelta(minutes=settings.OFFICIAL_INTERVIEW_DURATION_MINUTES),
    )
    db.add(session)
    db.flush()
    db.add(
        InterviewQuestion(
            session_id=session.id,
            order_index=1,
            is_follow_up=False,
            prompt=first["prompt"],
            skill_tag=first["skill_tag"],
            difficulty=first["difficulty"],
            rationale=first["rationale"],
        )
    )
    application.pipeline_flag = None
    db.commit()
    db.refresh(session)
    return session, False


def submit_official_answer(
    db: Session,
    session: InterviewSession,
    question: InterviewQuestion,
    answer_text: str,
    candidate: User,
    llm_client: Optional[BaseLLMClient] = None,
) -> Dict[str, Any]:
    """Time-boxed wrapper over the shared answer flow for official sessions."""
    if expire_if_needed(db, session, llm_client):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The interview time is up. Your answers so far were submitted.",
        )
    return interview_service.submit_interview_answer(
        db=db, session=session, question=question, answer_text=answer_text,
        candidate=candidate, llm_client=llm_client,
    )
