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
from app.services.llm_client import BaseLLMClient, LLMConfigurationError, LLMResponseError, get_llm_client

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


class _UnavailableClient(BaseLLMClient):
    """Stands in when no model is configured; every call fails so each caller's own fallback runs."""

    model = "unavailable"

    def __init__(self, reason: str):
        self.reason = reason

    def generate_json(self, prompt: str) -> Any:
        raise LLMConfigurationError(self.reason)


def resolve_client(llm_client: Optional[BaseLLMClient] = None) -> BaseLLMClient:
    """
    The configured model, or a client that always fails when none is configured.

    An official interview must still be runnable without a model key: the first question
    comes from a template, answers get the deterministic rubric, and the result is flagged
    for a recruiter (``needs_review_reasons``) instead of moving the pipeline by itself.
    """
    if llm_client is not None:
        return llm_client
    try:
        return get_llm_client()
    except LLMConfigurationError as exc:
        logger.warning("No LLM configured for the official interview; using templates: %s", exc)
        return _UnavailableClient(str(exc))


def fallback_first_question(job: Any, candidate_skills: List[str], weak_areas: List[str]) -> Dict[str, Any]:
    """First question without the model: a weak test area, else a required skill on the resume, else the first one."""
    required = list(job.required_skills or [])
    on_resume = {skill.lower() for skill in candidate_skills}
    if weak_areas:
        skill, why = weak_areas[0], "a topic that was weaker in their technical test"
    else:
        skill = next((r for r in required if r.lower() in on_resume), required[0] if required else "your main technical skill")
        why = "a required skill for the role"
    return {
        "prompt": (f"Walk me through how you approach {skill} in real work. "
                   "What problem did you solve with it, which trade-off did you face, and why did you decide as you did?"),
        "skill_tag": skill[:120],
        "difficulty": "medium",
        "rationale": f"Standard question about {why}, used because the AI model was unavailable.",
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
    client = resolve_client(llm_client)

    try:
        first = _first_question(job, candidate_skills, weak_areas, client)
        model_used = getattr(client, "model", "unknown")
    except Exception as exc:  # noqa: BLE001 - the interview must start; a fault only changes where the question comes from
        logger.warning("Official first question fell back to a template: %s", exc)
        first = fallback_first_question(job, candidate_skills, weak_areas)
        model_used = "template-fallback"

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
        generation_model=model_used,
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
    llm_client = resolve_client(llm_client)
    if expire_if_needed(db, session, llm_client):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The interview time is up. Your answers so far were submitted.",
        )
    return interview_service.submit_interview_answer(
        db=db, session=session, question=question, answer_text=answer_text,
        candidate=candidate, llm_client=llm_client,
    )


# =========================================================================== #
# L6: rubric scoring, deterministic fallback, finalize                         #
# =========================================================================== #
# Fixed order, always: reports and the UI list the criteria in this order.
RUBRIC_ORDER = ("correctness", "relevance", "clarity", "reasoning")
_RUBRIC_FIELD = {
    "correctness": "technical_correctness",
    "relevance": "relevance",
    "clarity": "clarity",
    "reasoning": "reasoning",
}

SCORING_LLM = "llm"
SCORING_FALLBACK = "deterministic_fallback"

_STOPWORDS = frozenset(
    "the and for with that this from your you how what when why would could should about into have has are was were "
    "can will not use used using which their they them then than also any all one two out our but its".split()
)
_REASONING_MARKERS = (
    "because", "therefore", "trade-off", "tradeoff", "however", "since", "instead", "otherwise",
    "for example", "for instance", "so that", "which means", "depends", "alternatively",
)


def _words(text: str) -> List[str]:
    import re

    return re.findall(r"[a-z0-9][a-z0-9+#.\-]{2,}", (text or "").lower())


def deterministic_rubric(question: InterviewQuestion, answer_text: str) -> Dict[str, Any]:
    """
    Model-free scoring used only when the LLM fails. It measures things a program
    can see (topic overlap with the question, length, sentence shape, reasoning
    words), never whether the content is true, so correctness is derived and says
    so. Scores are 1.0-5.0, rounded to 2 places, and identical for identical input.
    """
    words = _words(answer_text)
    keywords = {w for w in _words(f"{question.prompt} {question.skill_tag or ''}") if w not in _STOPWORDS}
    overlap = len(keywords & set(words))
    relevance = 1.0 + 4.0 * min(1.0, overlap / 4.0)

    sentences = [s for s in (answer_text or "").replace("?", ".").replace("!", ".").split(".") if s.strip()]
    avg_len = (len(words) / len(sentences)) if sentences else 0.0
    shape = 1.0 if 6 <= avg_len <= 30 else 0.4
    clarity = 1.0 + 4.0 * (0.5 * min(1.0, len(words) / 60.0) + 0.5 * shape)

    lowered = (answer_text or "").lower()
    markers = sum(1 for marker in _REASONING_MARKERS if marker in lowered)
    reasoning = 1.0 + 4.0 * min(1.0, markers / 3.0)

    correctness = (relevance + reasoning) / 2.0
    scores = {
        "correctness": correctness, "relevance": relevance, "clarity": clarity, "reasoning": reasoning,
    }
    scores = {k: round(max(1.0, min(5.0, v)), 2) for k, v in scores.items()}
    justifications = {
        "correctness": "Factual accuracy could not be checked because the AI model was unavailable; "
                       "estimated from topic overlap and reasoning words. Needs a human look.",
        "relevance": f"The answer uses {overlap} of the question's key terms.",
        "clarity": f"{len(words)} words in {len(sentences)} sentence(s), about {avg_len:.0f} words per sentence.",
        "reasoning": f"{markers} reasoning marker(s) such as 'because' or 'trade-off' found.",
    }
    return {"scores": scores, "justifications": justifications}


def _rubric_item(raw: Dict[str, Any], criterion: str) -> Optional[Dict[str, Any]]:
    for item in raw.get("rubric") or []:
        if isinstance(item, dict) and str(item.get("criterion", "")).lower() in (
            criterion, _RUBRIC_FIELD[criterion]
        ):
            return item
    return None


def _score_of(raw: Dict[str, Any], criterion: str) -> Optional[float]:
    """Pull one criterion's score from either {'rubric': [...]} or flat keys; None if unusable."""
    item = _rubric_item(raw, criterion)
    candidates = [item.get("score") if item else None, raw.get(_RUBRIC_FIELD[criterion]), raw.get(criterion)]
    for value in candidates:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number == number:  # not NaN
            return round(max(1.0, min(5.0, number)), 2)
    return None


def _justification_of(raw: Dict[str, Any], criterion: str, score: float) -> tuple[str, str]:
    item = _rubric_item(raw, criterion)
    text = interview_service._as_text(item.get("justification")) if item else ""
    if not text:
        text = interview_service._as_text(raw.get(f"{criterion}_justification"))
    if text:
        return text, "model"
    return f"Rated {score:g}/5 for {criterion}; the model gave no written reason.", "generated"


def build_rubric_prompt(question: InterviewQuestion, answer_text: str, job: Any) -> str:
    return f"""You are an expert technical interviewer scoring one answer in an OFFICIAL interview.

Role: {job.title}
Question: {question.prompt}
Topic: {question.skill_tag or 'Technical'}

Candidate's answer:
<<<
{answer_text}
>>>

Score each criterion from 1.0 to 5.0 and give a one or two sentence written justification for each,
citing what the answer did or missed. Use exactly this order: correctness, relevance, clarity, reasoning.
Return strictly a JSON object:
{{
  "rubric": [
    {{"criterion": "correctness", "score": 4.0, "justification": "..."}},
    {{"criterion": "relevance", "score": 4.0, "justification": "..."}},
    {{"criterion": "clarity", "score": 4.0, "justification": "..."}},
    {{"criterion": "reasoning", "score": 4.0, "justification": "..."}}
  ],
  "feedback": "2-3 sentence overall feedback",
  "strengths": ["..."],
  "improvements": ["..."]
}}
"""


def evaluate_answer(
    question: InterviewQuestion, answer_text: str, job: Any, llm_client: BaseLLMClient
) -> Dict[str, Any]:
    """
    Rubric-score one official answer. Same return shape as
    ``interview_service.evaluate_answer_with_rubric`` plus ``rubric`` (fixed order,
    each with a justification) and ``scoring_method`` inside ``evaluation_details``.
    Any model or parsing failure falls back to ``deterministic_rubric``; it never raises.
    """
    raw: Any = None
    method = SCORING_LLM
    try:
        raw = llm_client.generate_json(build_rubric_prompt(question, answer_text, job))
        if not isinstance(raw, dict):
            raise LLMResponseError("Rubric response is not a JSON object.")
        scores = {c: _score_of(raw, c) for c in RUBRIC_ORDER}
        if any(value is None for value in scores.values()):
            raise LLMResponseError("Rubric response is missing a criterion score.")
        rubric = []
        for criterion in RUBRIC_ORDER:
            text, source = _justification_of(raw, criterion, scores[criterion])
            rubric.append({"criterion": criterion, "score": scores[criterion],
                           "justification": text, "justification_source": source})
        feedback = interview_service._as_text(raw.get("feedback"))
    except Exception as exc:  # noqa: BLE001 - any model/parse fault must degrade, never fail the candidate
        logger.warning("Official rubric scoring fell back to deterministic scoring: %s", exc)
        method = SCORING_FALLBACK
        fallback = deterministic_rubric(question, answer_text)
        scores = fallback["scores"]
        rubric = [
            {"criterion": c, "score": scores[c], "justification": fallback["justifications"][c],
             "justification_source": "deterministic"}
            for c in RUBRIC_ORDER
        ]
        feedback = "Scored automatically because the AI model was unavailable; a recruiter will review this."
        raw = {}

    overall = round(sum(scores.values()) / 20.0 * 100.0, 2)
    return {
        "technical_correctness": scores["correctness"],
        "relevance": scores["relevance"],
        "clarity": scores["clarity"],
        "reasoning": scores["reasoning"],
        "overall_score": overall,
        "feedback": feedback or "Answer scored against the four-criterion rubric.",
        "evaluation_details": {
            "scoring_method": method,
            "rubric": rubric,
            "strengths": raw.get("strengths") if isinstance(raw.get("strengths"), list) else [],
            "improvements": raw.get("improvements") if isinstance(raw.get("improvements"), list) else [],
        },
    }


def fallback_next_question(session: InterviewSession) -> Dict[str, Any]:
    """Next question without the model: the first job skill not yet covered, else the first skill."""
    skills = interview_service._job_skills(session.job) or ["your main technical skill"]
    covered = {(q.skill_tag or "").lower() for q in session.questions}
    skill = next((s for s in skills if s.lower() not in covered), skills[0])
    return {
        "is_follow_up": False,
        "prompt": f"Describe a real situation where you used {skill}. What trade-off did you face and why did you decide as you did?",
        "skill_tag": skill[:120],
        "difficulty": "medium",
        "rationale": "Standard question used because the AI model was unavailable.",
    }


def next_question(
    session: InterviewSession, previous: InterviewQuestion, answer_text: str,
    can_follow_up: bool, llm_client: BaseLLMClient,
) -> Dict[str, Any]:
    """Adaptive next question or follow-up; a fixed template when the model fails."""
    try:
        return interview_service.generate_next_or_follow_up_question(
            session=session, previous_question=previous, previous_answer_text=answer_text,
            can_follow_up=can_follow_up, llm_client=llm_client,
        )
    except Exception as exc:  # noqa: BLE001 - the interview must continue
        logger.warning("Official next-question generation failed; using template: %s", exc)
        return fallback_next_question(session)


def needs_review_reasons(session: InterviewSession) -> List[str]:
    """Why a finished official interview must NOT drive the pipeline automatically."""
    reasons: List[str] = []
    if not session.answers:
        reasons.append("no answers were submitted")
    if any((a.evaluation_details or {}).get("scoring_method") == SCORING_FALLBACK for a in session.answers):
        reasons.append("some answers were scored without the AI model")
    return reasons


def finalize_official(
    db: Session, session: InterviewSession, llm_client: Optional[BaseLLMClient] = None
) -> Optional[Any]:
    """
    Finalize an official session and, when the result is trustworthy, tell the
    pipeline (contract C6). A fault anywhere leaves the application status alone and
    sets ``pipeline_flag``; the candidate is never failed by a system problem.
    """
    llm_client = resolve_client(llm_client)
    try:
        evaluation = interview_service._finalize_core(db, session, llm_client)
    except Exception:  # noqa: BLE001 - see docstring
        db.rollback()
        logger.exception("Official interview %s could not be finalized", session.id)
        flag_application(db, session.application_id,
                         "The interview could not be finalized (system error). Needs a recruiter look.")
        return None

    reasons = needs_review_reasons(session)
    if reasons:
        flag_application(db, session.application_id,
                         ("Interview needs review: " + "; ".join(reasons) + ". Status unchanged.")[:200])
        return evaluation
    try:
        pipeline_service.on_interview_evaluated(db, session)
    except Exception:  # noqa: BLE001 - never fail the candidate for a pipeline fault
        db.rollback()
        logger.exception("Pipeline hook failed for interview %s", session.id)
        flag_application(db, session.application_id,
                         "The interview result could not be applied to the pipeline. Needs a recruiter look.")
    return evaluation


def build_report(session: InterviewSession) -> Dict[str, Any]:
    """Transcript and report for one session; criteria always in ``RUBRIC_ORDER``."""
    answers = {a.question_id: a for a in session.answers}
    transcript = []
    for question in sorted(session.questions, key=lambda q: q.order_index):
        answer = answers.get(question.id)
        entry: Dict[str, Any] = {
            "order": question.order_index,
            "is_follow_up": question.is_follow_up,
            "skill_tag": question.skill_tag,
            "question": question.prompt,
            "answer": answer.answer_text if answer else None,
            "overall_score": answer.overall_score if answer else None,
            "feedback": answer.feedback if answer else None,
            "scoring_method": None,
            "rubric": [],
        }
        if answer is not None:
            details = answer.evaluation_details or {}
            entry["scoring_method"] = details.get("scoring_method", SCORING_LLM)
            rubric = details.get("rubric")
            if not rubric:  # practice-era rows have scores but no written justification
                rubric = [
                    {"criterion": c, "score": getattr(answer, _RUBRIC_FIELD[c]),
                     "justification": "", "justification_source": "none"}
                    for c in RUBRIC_ORDER
                ]
            entry["rubric"] = rubric
        transcript.append(entry)
    evaluation = session.evaluation
    completed = session.status == InterviewStatus.COMPLETED
    reasons = needs_review_reasons(session) if completed else []
    return {
        "session_id": session.id,
        "application_id": session.application_id,
        "status": session.status,
        "started_at": session.started_at,
        "completed_at": session.completed_at,
        "needs_review": bool(reasons),
        "needs_review_reasons": reasons,
        "rubric_order": list(RUBRIC_ORDER),
        "transcript": transcript,
        "overall_score": evaluation.overall_score if evaluation else None,
        "criteria": (
            [{"criterion": c, "average": getattr(evaluation, _RUBRIC_FIELD[c])} for c in RUBRIC_ORDER]
            if evaluation else []
        ),
        "summary": evaluation.overall_summary if evaluation else None,
        "strengths": evaluation.strengths if evaluation else [],
        "weaknesses": evaluation.weaknesses if evaluation else [],
        "disclaimer": evaluation.disclaimer if evaluation else None,
    }
