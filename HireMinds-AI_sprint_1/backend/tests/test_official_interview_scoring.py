"""Step L6: official interview part 2 (rubric, fallback, finalize, C6, failure paths). LLM mocked."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.models.interview import InterviewAnswer, InterviewQuestion, InterviewStatus
from app.models.job import ApplicationEvent, ApplicationStatus as S
from app.services import interview_service, official_interview_service as official, pipeline_service
from app.services.llm_client import BaseLLMClient, LLMTimeoutError
from tests.test_assessments import _setup_entities, api_context, db_session  # noqa: F401

GOOD_ANSWER = (
    "FastAPI resolves dependencies per request because the Depends graph is built from type hints. "
    "However, I would avoid it for hot loops since the call overhead adds up; instead I pass plain arguments."
)


def rubric_payload(score=4.0):
    return {
        "rubric": [
            {"criterion": c, "score": score, "justification": f"{c} reason"}
            for c in official.RUBRIC_ORDER
        ],
        "feedback": "Solid answer.",
        "strengths": ["Clear"],
        "improvements": ["Add an example"],
    }


_UNSET = object()


class Script(BaseLLMClient):
    """Returns the right JSON for each kind of prompt; ``fail_on`` names kinds that raise."""

    model = "mock"

    def __init__(self, score=4.0, fail_on=(), rubric=_UNSET):
        self.score, self.fail_on, self.rubric = score, set(fail_on), rubric
        self.kinds = []

    def generate_json(self, prompt):
        if "OFFICIAL screening interview" in prompt:
            kind = "first"
        elif "scoring one answer" in prompt:
            kind = "rubric"
        elif "post-interview evaluation report" in prompt:
            kind = "summary"
        else:
            kind = "next"
        self.kinds.append(kind)
        if kind in self.fail_on:
            raise LLMTimeoutError("model down")
        if kind == "first" or kind == "next":
            return {"prompt": "Explain async request handling in FastAPI in detail.", "skill_tag": "FastAPI",
                    "difficulty": "medium", "rationale": "r", "is_follow_up": False}
        if kind == "rubric":
            return rubric_payload(self.score) if self.rubric is _UNSET else self.rubric
        return {"overall_summary": "Good.", "strengths": ["a"], "weaknesses": ["b"],
                "improvement_suggestions": ["c"], "recommended_topics": ["d"]}


@pytest.fixture()
def world(db_session):
    e = _setup_entities(db_session)
    e.application.status = S.INTERVIEW_PENDING
    e.job.interview_pass_score = 60.0
    db_session.commit()
    return SimpleNamespace(db=db_session, e=e, app=e.application, candidate=e.candidate, job=e.job)


def run_interview(w, llm, answers=3, answer_text=GOOD_ANSWER):
    session, _ = official.start_official_interview(w.db, w.candidate, w.app.id, llm)
    session.target_question_count = answers
    w.db.commit()
    for _ in range(answers):
        question = interview_service.get_current_unanswered_question(session)
        official.submit_official_answer(w.db, session, question, answer_text, w.candidate, llm)
        w.db.refresh(session)
    return session


# ---- rubric --------------------------------------------------------------------
def test_rubric_is_scored_in_fixed_order_with_a_justification_each(world):
    session = run_interview(world, Script(score=4.0), answers=1)
    answer = session.answers[0]
    rubric = answer.evaluation_details["rubric"]
    assert [r["criterion"] for r in rubric] == ["correctness", "relevance", "clarity", "reasoning"]
    assert all(r["justification"] for r in rubric)
    assert answer.evaluation_details["scoring_method"] == official.SCORING_LLM
    assert answer.overall_score == 80.0


def test_rubric_order_is_enforced_even_if_the_model_reorders(world):
    shuffled = rubric_payload(3.0)
    shuffled["rubric"].reverse()
    session = run_interview(world, Script(rubric=shuffled), answers=1)
    assert [r["criterion"] for r in session.answers[0].evaluation_details["rubric"]] == list(official.RUBRIC_ORDER)


def test_missing_justification_is_generated_not_blank(world):
    payload = rubric_payload(4.0)
    del payload["rubric"][2]["justification"]
    rubric = run_interview(world, Script(rubric=payload), answers=1).answers[0].evaluation_details["rubric"]
    assert rubric[2]["justification"] and rubric[2]["justification_source"] == "generated"


def test_deterministic_fallback_is_stable_and_bounded():
    question = SimpleNamespace(prompt="Explain async request handling in FastAPI", skill_tag="FastAPI")
    first = official.deterministic_rubric(question, GOOD_ANSWER)
    assert first == official.deterministic_rubric(question, GOOD_ANSWER)
    assert all(1.0 <= v <= 5.0 for v in first["scores"].values())
    empty = official.deterministic_rubric(question, "")
    assert all(v == 1.0 for k, v in empty["scores"].items() if k != "clarity") or empty["scores"]["relevance"] == 1.0


@pytest.mark.parametrize("bad", [None, "text", [], {"rubric": []}, {"rubric": [{"criterion": "correctness", "score": "x"}]}])
def test_unusable_rubric_falls_back_instead_of_raising(world, bad):
    llm = Script(rubric=bad)
    session = run_interview(world, llm, answers=1)
    assert session.answers[0].evaluation_details["scoring_method"] == official.SCORING_FALLBACK


# ---- finalize + C6 -------------------------------------------------------------
def test_finalize_passes_the_candidate_through_c6(world):
    session = run_interview(world, Script(score=4.0), answers=3)
    assert session.status == InterviewStatus.COMPLETED
    assert session.evaluation.overall_score == 80.0
    world.db.refresh(world.app)
    assert world.app.status == S.RECOMMENDED
    assert world.app.pipeline_flag is None


def test_low_interview_score_is_not_progressed(world):
    run_interview(world, Script(score=1.5), answers=2)
    world.db.refresh(world.app)
    assert world.app.status == S.NOT_PROGRESSED


def test_practice_session_never_calls_the_pipeline(world, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline_service, "on_interview_evaluated", lambda *a, **k: calls.append(a))
    from app.schemas.interview import InterviewStartRequest

    llm = Script()
    # practice first question uses the practice prompt; reuse Script by matching "next"
    session, _, _ = interview_service.start_or_resume_interview_session(
        world.db, world.candidate, InterviewStartRequest(job_id=world.job.id, target_question_count=3), llm
    )
    interview_service.finalize_interview_session(world.db, session, llm)
    assert calls == [] and session.application_id is None


# ---- failure paths: never fail the candidate ------------------------------------
def test_model_down_for_every_answer_leaves_status_and_flags(world):
    llm = Script(fail_on={"rubric", "next", "summary"})
    # the first question needs the model too, so start with a working one
    session, _ = official.start_official_interview(world.db, world.candidate, world.app.id, Script())
    session.target_question_count = 3
    world.db.commit()
    for _ in range(3):
        question = interview_service.get_current_unanswered_question(session)
        official.submit_official_answer(world.db, session, question, GOOD_ANSWER, world.candidate, llm)
        world.db.refresh(session)
    assert session.status == InterviewStatus.COMPLETED
    assert all(a.evaluation_details["scoring_method"] == official.SCORING_FALLBACK for a in session.answers)
    assert session.evaluation.generation_status == "fallback"
    world.db.refresh(world.app)
    assert world.app.status == S.INTERVIEW_PENDING          # unchanged, NOT not_progressed
    assert "needs review" in world.app.pipeline_flag.lower()
    assert world.db.query(ApplicationEvent).filter(ApplicationEvent.to_status == "not_progressed").count() == 0


def test_fallback_questions_keep_the_interview_going(world):
    llm = Script(fail_on={"next"})
    session, _ = official.start_official_interview(world.db, world.candidate, world.app.id, Script())
    question = interview_service.get_current_unanswered_question(session)
    result = official.submit_official_answer(world.db, session, question, GOOD_ANSWER, world.candidate, llm)
    assert result["has_next_question"] is True
    assert "trade-off" in result["next_question"].prompt


def test_expiry_with_no_answers_is_flagged_not_failed(world):
    session, _ = official.start_official_interview(world.db, world.candidate, world.app.id, Script())
    session.deadline_at = session.deadline_at - timedelta(hours=3)
    world.db.commit()
    with pytest.raises(HTTPException) as err:
        official.submit_official_answer(
            world.db, session, session.questions[0], GOOD_ANSWER, world.candidate, Script()
        )
    assert err.value.status_code == 409
    world.db.refresh(world.app)
    assert world.app.status == S.INTERVIEW_PENDING
    assert "no answers" in world.app.pipeline_flag


def test_pipeline_hook_exception_is_swallowed_and_flagged(world, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("pipeline down")

    monkeypatch.setattr(pipeline_service, "on_interview_evaluated", boom)
    session = run_interview(world, Script(score=4.0), answers=1)
    assert session.status == InterviewStatus.COMPLETED
    world.db.refresh(world.app)
    assert world.app.status == S.INTERVIEW_PENDING
    assert "could not be applied" in world.app.pipeline_flag


def test_finalize_fault_is_swallowed_and_flagged(world, monkeypatch):
    session, _ = official.start_official_interview(world.db, world.candidate, world.app.id, Script())

    def boom(*a, **k):
        raise RuntimeError("db hiccup")

    monkeypatch.setattr(interview_service, "_finalize_core", boom)
    assert interview_service.finalize_interview_session(world.db, session) is None
    world.db.refresh(world.app)
    assert world.app.status == S.INTERVIEW_PENDING and world.app.pipeline_flag


# ---- report --------------------------------------------------------------------
def test_report_endpoint_lists_the_transcript_in_rubric_order(api_context, monkeypatch):  # noqa: F811
    client, db, set_user = api_context
    e = _setup_entities(db)
    e.application.status = S.INTERVIEW_PENDING
    db.commit()
    llm = Script(score=4.0)
    monkeypatch.setattr(official, "get_llm_client", lambda: llm)
    monkeypatch.setattr(interview_service, "get_llm_client", lambda: llm)
    set_user(e.candidate)
    started = client.post("/api/v1/interviews/official/start", json={"application_id": e.application.id}).json()
    sid = started["id"]
    from app.models.interview import InterviewSession
    session = db.get(InterviewSession, sid)
    session.target_question_count = 1
    db.commit()
    qid = started["current_question"]["id"]
    done = client.post(f"/api/v1/interviews/{sid}/questions/{qid}/answer", json={"answer_text": GOOD_ANSWER})
    assert done.status_code == 200 and done.json()["is_completed"] is True

    report = client.get(f"/api/v1/interviews/{sid}/report")
    assert report.status_code == 200
    body = report.json()
    assert body["rubric_order"] == ["correctness", "relevance", "clarity", "reasoning"]
    assert [r["criterion"] for r in body["transcript"][0]["rubric"]] == body["rubric_order"]
    assert body["needs_review"] is False and body["overall_score"] == 80.0

    set_user(e.other_candidate)
    assert client.get(f"/api/v1/interviews/{sid}/report").status_code == 403
    set_user(e.recruiter)
    assert client.get(f"/api/v1/interviews/{sid}/report").status_code == 200
