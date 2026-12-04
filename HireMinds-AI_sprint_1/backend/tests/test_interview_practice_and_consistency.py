"""
Step L7: practice mode stays separate from the pipeline, and scoring is consistent.
The LLM is mocked everywhere.
"""
import itertools
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.models.interview import InterviewSession, InterviewStatus
from app.models.job import ApplicationEvent, ApplicationStatus as S
from app.models.notification import Notification
from app.schemas.interview import InterviewStartRequest
from app.services import interview_service, official_interview_service as official, pipeline_service
from app.services.llm_client import BaseLLMClient
from tests.test_assessments import _setup_entities, api_context, db_session  # noqa: F401
from tests.test_interviews import MockInterviewLLM


@pytest.fixture()
def world(db_session):
    e = _setup_entities(db_session)
    e.application.status = S.INTERVIEW_PENDING
    db_session.commit()
    return SimpleNamespace(db=db_session, e=e, app=e.application, candidate=e.candidate, job=e.job)


def run_practice(w, llm, questions=3):
    session, first, resumed = interview_service.start_or_resume_interview_session(
        w.db, w.candidate, InterviewStartRequest(job_id=w.job.id, target_question_count=questions), llm)
    assert resumed is False
    for _ in range(questions):
        question = interview_service.get_current_unanswered_question(session)
        interview_service.submit_interview_answer(
            w.db, session, question, "I would use async workers because pool limits matter.", w.candidate, llm)
        w.db.refresh(session)
    return session


# ---- practice stays separate ------------------------------------------------------------
def test_practice_interview_still_works_without_an_application(world):
    session = run_practice(world, MockInterviewLLM())
    assert session.application_id is None
    assert session.deadline_at is None
    assert session.status == InterviewStatus.COMPLETED
    assert session.evaluation is not None and session.evaluation.overall_score > 0


def test_practice_interview_never_changes_an_application_or_calls_the_pipeline(world):
    before = (world.app.status, world.app.pipeline_flag, world.app.stage_failed)
    events_before = world.db.query(ApplicationEvent).count()
    notes_before = world.db.query(Notification).count()
    with patch.object(pipeline_service, "on_interview_evaluated") as hook, \
            patch.object(pipeline_service, "transition") as transition:
        session = run_practice(world, MockInterviewLLM())
    assert session.status == InterviewStatus.COMPLETED
    hook.assert_not_called()
    transition.assert_not_called()
    world.db.refresh(world.app)
    assert (world.app.status, world.app.pipeline_flag, world.app.stage_failed) == before
    assert world.app.status == S.INTERVIEW_PENDING
    assert world.db.query(ApplicationEvent).count() == events_before
    assert world.db.query(Notification).count() == notes_before


def test_practice_via_api_leaves_the_application_alone(api_context):  # noqa: F811
    client, db, set_user = api_context
    e = _setup_entities(db)
    e.application.status = S.INTERVIEW_PENDING
    db.commit()
    set_user(e.candidate)
    with patch("app.services.interview_service.get_llm_client", return_value=MockInterviewLLM()), \
            patch.object(pipeline_service, "on_interview_evaluated") as hook:
        started = client.post("/api/v1/interviews/start", json={"job_id": e.job.id, "target_question_count": 3})
        assert started.status_code == 201 and started.json()["application_id"] is None
        sid = started.json()["id"]
        done = client.post(f"/api/v1/interviews/{sid}/complete")
        assert done.status_code == 200 and done.json()["status"] == "completed"
    hook.assert_not_called()
    db.refresh(e.application)
    assert e.application.status == S.INTERVIEW_PENDING


def test_practice_and_official_sessions_coexist_for_the_same_job(world):
    class FirstOnly(BaseLLMClient):
        model = "m"

        def generate_json(self, prompt):
            return {"prompt": "Explain async request handling in FastAPI in detail.", "skill_tag": "FastAPI",
                    "difficulty": "medium", "rationale": "r"}

    official_session, _ = official.start_official_interview(world.db, world.candidate, world.app.id, FirstOnly())
    practice, _, resumed = interview_service.start_or_resume_interview_session(
        world.db, world.candidate, InterviewStartRequest(job_id=world.job.id), MockInterviewLLM())
    assert resumed is False and practice.id != official_session.id
    assert practice.application_id is None and official_session.application_id == world.app.id
    # Answering the practice session does not touch the official one.
    assert world.db.query(InterviewSession).filter(InterviewSession.application_id.is_(None)).count() == 1
    assert official_session.status == InterviewStatus.IN_PROGRESS


def test_practice_answers_keep_the_original_rubric_path(world):
    """Practice does not use the official fallback: a model failure is still an error there."""
    class Down(BaseLLMClient):
        model = "m"

        def generate_json(self, prompt):
            raise RuntimeError("down")

    session, _, _ = interview_service.start_or_resume_interview_session(
        world.db, world.candidate, InterviewStartRequest(job_id=world.job.id), MockInterviewLLM())
    question = interview_service.get_current_unanswered_question(session)
    with pytest.raises(RuntimeError):
        interview_service.submit_interview_answer(world.db, session, question, "an answer", world.candidate, Down())


# ---- scoring consistency ----------------------------------------------------------------
ANSWERS = [
    "Short answer.",
    "FastAPI resolves dependencies per request because the Depends graph is built from type hints, "
    "however I would avoid it in hot loops since call overhead adds up.",
    "I use connection pooling instead of opening a connection per request, which means fewer handshakes.",
]


class ByLength(BaseLLMClient):
    """Mock model whose score depends only on the answer text, like a perfectly consistent judge."""

    model = "mock"

    def generate_json(self, prompt):
        if "scoring one answer" in prompt:
            answer = prompt.split("<<<")[1].split(">>>")[0].strip()
            score = 2.0 + (len(answer) % 7) / 2.0          # 2.0 .. 5.0
            return {"rubric": [{"criterion": c, "score": score, "justification": f"{c} for {len(answer)} chars"}
                               for c in official.RUBRIC_ORDER], "feedback": "ok"}
        if "post-interview evaluation report" in prompt:
            return {"overall_summary": "s", "strengths": ["a"], "weaknesses": ["b"],
                    "improvement_suggestions": ["c"], "recommended_topics": ["d"]}
        return {"prompt": "Explain async request handling in FastAPI in detail.", "skill_tag": "FastAPI",
                "difficulty": "medium", "rationale": "r", "is_follow_up": False}


def official_run(world, answers, llm):
    """Fresh official session over a fresh application state; returns the stored evaluation."""
    world.app.status = S.INTERVIEW_PENDING
    for old in world.db.query(InterviewSession).all():
        world.db.delete(old)
    world.app.pipeline_flag = None
    world.db.commit()
    world.db.expire_all()
    session, _ = official.start_official_interview(world.db, world.candidate, world.app.id, llm)
    session.target_question_count = len(answers)
    world.db.commit()
    for text in answers:
        question = interview_service.get_current_unanswered_question(session)
        official.submit_official_answer(world.db, session, question, text, world.candidate, llm)
        world.db.refresh(session)
    return session.evaluation


def test_repeated_scoring_with_the_same_answers_is_stable(world):
    results = [official_run(world, ANSWERS, ByLength()) for _ in range(4)]
    scores = {(r.overall_score, r.technical_correctness, r.relevance, r.clarity, r.reasoning) for r in results}
    assert len(scores) == 1


def test_answer_order_does_not_change_the_aggregate(world):
    aggregates = set()
    for order in itertools.permutations(ANSWERS):
        evaluation = official_run(world, list(order), ByLength())
        aggregates.add((evaluation.overall_score, evaluation.technical_correctness, evaluation.relevance,
                        evaluation.clarity, evaluation.reasoning))
    assert len(aggregates) == 1


def test_deterministic_fallback_is_order_independent_and_repeatable(world):
    question = SimpleNamespace(prompt="Explain async request handling in FastAPI", skill_tag="FastAPI")
    per_answer = {a: official.deterministic_rubric(question, a) for a in ANSWERS}
    for _ in range(3):
        for text in ANSWERS:
            assert official.deterministic_rubric(question, text) == per_answer[text]
    means = set()
    for order in itertools.permutations(ANSWERS):
        total = sum(sum(per_answer[a]["scores"].values()) for a in order)
        means.add(round(total, 6))
    assert len(means) == 1


def test_fallback_aggregate_matches_between_runs_through_the_service(world):
    class Down(ByLength):
        def generate_json(self, prompt):
            if "scoring one answer" in prompt:
                raise RuntimeError("model down")
            return super().generate_json(prompt)

    first = official_run(world, ANSWERS, Down())
    second = official_run(world, list(reversed(ANSWERS)), Down())
    assert (first.overall_score, first.reasoning) == (second.overall_score, second.reasoning)
    world.db.refresh(world.app)
    assert world.app.status == S.INTERVIEW_PENDING and world.app.pipeline_flag  # flagged, not failed
