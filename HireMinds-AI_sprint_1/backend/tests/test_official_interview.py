"""Step L5: official interview, part 1 (start, grounding, time box, resume). LLM is mocked."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.models.assessment import AssessmentAttempt, AttemptStatus
from app.models.interview import InterviewSession, InterviewStatus
from app.models.job import ApplicationStatus as S
from app.services import official_interview_service as official
from app.services.llm_client import BaseLLMClient, LLMTimeoutError
from tests.test_assessment_pipeline import _published
from tests.test_assessments import _setup_entities, api_context, db_session  # noqa: F401


class ScriptedLLM(BaseLLMClient):
    def __init__(self, fail=False):
        self.model = "mock"
        self.fail = fail
        self.prompts = []

    def generate_json(self, prompt):
        self.prompts.append(prompt)
        if self.fail:
            raise LLMTimeoutError("model timed out")
        return {
            "prompt": "Explain how FastAPI dependency injection works and when you would avoid it.",
            "skill_tag": "FastAPI", "difficulty": "medium", "rationale": "Core to the role.",
        }


@pytest.fixture()
def world(db_session):
    e = _setup_entities(db_session)
    e.application.status = S.INTERVIEW_PENDING
    db_session.commit()
    return SimpleNamespace(db=db_session, e=e, app=e.application, candidate=e.candidate)


def test_start_requires_interview_pending(world):
    world.app.status = S.APPLIED
    world.db.commit()
    with pytest.raises(HTTPException) as err:
        official.start_official_interview(world.db, world.candidate, world.app.id, ScriptedLLM())
    assert err.value.status_code == 409


def test_start_hides_other_candidates_applications(world):
    with pytest.raises(HTTPException) as err:
        official.start_official_interview(world.db, world.e.other_candidate, world.app.id, ScriptedLLM())
    assert err.value.status_code == 404


def test_start_creates_a_time_boxed_session_with_application_id(world):
    session, resumed = official.start_official_interview(world.db, world.candidate, world.app.id, ScriptedLLM())
    assert resumed is False
    assert session.application_id == world.app.id
    assert session.status == InterviewStatus.IN_PROGRESS
    assert session.deadline_at is not None
    assert len(session.questions) == 1


def test_prompt_is_grounded_in_job_resume_and_weak_areas(world):
    assessment = _published(world.db, world.e, mcq_count=3)
    questions = list(assessment.questions)
    for q in questions:
        q.skill_tag = "Docker"
    world.db.commit()
    attempt = AssessmentAttempt(
        assessment_id=assessment.id, candidate_id=world.candidate.id,
        status=AttemptStatus.EVALUATED, score=40.0,
        result_details={"answers": [
            {"question_id": questions[0].id, "is_correct": False},
            {"question_id": questions[1].id, "is_correct": None},  # not evaluated: never "weak"
            {"question_id": questions[2].id, "is_correct": True},
        ]},
    )
    world.db.add(attempt)
    world.db.commit()
    llm = ScriptedLLM()
    session, _ = official.start_official_interview(world.db, world.candidate, world.app.id, llm)
    prompt = llm.prompts[0]
    assert "Build FastAPI services with Python and MySQL." in prompt  # job description
    assert "Python, FastAPI" in prompt                                  # resume skills
    assert "Weak Areas From Their Technical Test: Docker" in prompt
    assert session.focus_areas == ["Docker"]


def test_starting_again_resumes_the_same_session(world):
    first, _ = official.start_official_interview(world.db, world.candidate, world.app.id, ScriptedLLM())
    again, resumed = official.start_official_interview(world.db, world.candidate, world.app.id, ScriptedLLM())
    assert resumed is True and again.id == first.id
    assert world.db.query(InterviewSession).count() == 1


def test_model_failure_starts_the_interview_with_a_template_question(world):
    """Used to raise and flag; an outage must not block the candidate (see resolve_client)."""
    session, resumed = official.start_official_interview(
        world.db, world.candidate, world.app.id, ScriptedLLM(fail=True))
    assert resumed is False
    assert session.generation_model == "template-fallback"
    first = session.questions[0]
    assert "Walk me through how you approach" in first.prompt
    assert "unavailable" in first.rationale
    world.db.refresh(world.app)
    assert world.app.status == S.INTERVIEW_PENDING and world.app.pipeline_flag is None


def test_template_question_prefers_a_weak_test_area_then_a_resume_skill():
    job = SimpleNamespace(required_skills=["Docker", "Python", "SQL"])
    assert "Kubernetes" in official.fallback_first_question(job, ["Python"], ["Kubernetes"])["prompt"]
    assert official.fallback_first_question(job, ["python"], [])["skill_tag"] == "Python"
    assert official.fallback_first_question(job, [], [])["skill_tag"] == "Docker"
    empty = SimpleNamespace(required_skills=[])
    assert "main technical skill" in official.fallback_first_question(empty, [], [])["prompt"]


def test_no_configured_model_still_starts_and_the_result_goes_to_review(world, monkeypatch):
    from app.services.llm_client import LLMConfigurationError

    def no_key():
        raise LLMConfigurationError("GEMINI_API_KEY is not configured.")

    monkeypatch.setattr(official, "get_llm_client", no_key)
    session, _ = official.start_official_interview(world.db, world.candidate, world.app.id)
    session.target_question_count = 2
    world.db.commit()
    for _ in range(2):
        question = official.interview_service.get_current_unanswered_question(session)
        official.submit_official_answer(
            world.db, session, question,
            "I use connection pooling because opening a connection per request is slow, however it needs limits.",
            world.candidate)
        world.db.refresh(session)
    assert session.status == InterviewStatus.COMPLETED
    world.db.refresh(world.app)
    # Template scoring never moves the pipeline by itself; a recruiter decides.
    assert world.app.status == S.INTERVIEW_PENDING
    assert "without the AI model" in world.app.pipeline_flag


def test_expired_session_is_finalized_not_resumed(world):
    session, _ = official.start_official_interview(world.db, world.candidate, world.app.id, ScriptedLLM())
    session.deadline_at = session.deadline_at - timedelta(hours=2)
    world.db.commit()
    with pytest.raises(HTTPException) as err:
        official.start_official_interview(world.db, world.candidate, world.app.id, ScriptedLLM())
    assert err.value.status_code == 409
    world.db.refresh(session)
    assert session.status == InterviewStatus.COMPLETED


def test_deadline_grace_period_accepts_an_in_flight_answer(world):
    session, _ = official.start_official_interview(world.db, world.candidate, world.app.id, ScriptedLLM())
    session.deadline_at = session.deadline_at - timedelta(minutes=45) + timedelta(seconds=-5)
    world.db.commit()
    assert official.is_expired(session) is False


def test_practice_start_never_resumes_an_official_session(world):
    from app.schemas.interview import InterviewStartRequest
    from app.services import interview_service

    official.start_official_interview(world.db, world.candidate, world.app.id, ScriptedLLM())
    session, _, resumed = interview_service.start_or_resume_interview_session(
        world.db, world.candidate, InterviewStartRequest(job_id=world.app.job_id), ScriptedLLM()
    )
    assert resumed is False and session.application_id is None


def test_official_start_endpoint(api_context, monkeypatch):  # noqa: F811
    client, db, set_user = api_context
    e = _setup_entities(db)
    e.application.status = S.INTERVIEW_PENDING
    db.commit()
    monkeypatch.setattr(official, "get_llm_client", lambda: ScriptedLLM())
    set_user(e.candidate)
    created = client.post("/api/v1/interviews/official/start", json={"application_id": e.application.id})
    assert created.status_code == 201
    body = created.json()
    assert body["application_id"] == e.application.id and body["deadline_at"]
    resumed = client.post("/api/v1/interviews/official/start", json={"application_id": e.application.id})
    assert resumed.status_code == 200 and resumed.json()["id"] == body["id"]
    set_user(e.other_candidate)
    assert client.post("/api/v1/interviews/official/start", json={"application_id": e.application.id}).status_code == 404
