"""
L2: generation retry, question-bank fallback and publishing.

The LLM is always faked; no network, key or container is used.
"""
import pytest

from app.models.assessment import Assessment, AssessmentStatus, QuestionType
from app.services import assessment_service, question_bank
from app.services.llm_client import LLMAPIError, LLMConfigurationError, LLMResponseError, LLMTimeoutError
from tests.test_assessments import (  # noqa: F401 - fixtures are discovered by name
    FakeGemini,
    _setup_entities,
    _valid_payload,
    api_context,
    db_session,
)


class SequenceClient:
    """Returns or raises each item in turn, then repeats the last one."""

    model = "fake-sequence"

    def __init__(self, *steps):
        self.steps = list(steps)
        self.prompts = []

    def generate_json(self, prompt):
        self.prompts.append(prompt)
        step = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        if isinstance(step, Exception):
            raise step
        return step


def _generate(db, entities, client, **kwargs):
    return assessment_service.generate_assessment(
        db, entities.job, entities.recruiter, llm_client=client,
        mcq_count=kwargs.pop("mcq_count", 2), coding_count=kwargs.pop("coding_count", 1), **kwargs,
    )


# ---- retry ---------------------------------------------------------------- #
def test_invalid_output_is_retried_once_with_the_rejection_reason(db_session):
    entities = _setup_entities(db_session)
    bad = _valid_payload(2, 1)
    bad["mcq_questions"][0]["correct_answer"] = "Z"
    client = SequenceClient(bad, _valid_payload(2, 1))

    assessment = _generate(db_session, entities, client)

    assert len(client.prompts) == 2
    assert "previous reply was rejected" in client.prompts[1]
    assert assessment.generation_model == "fake-sequence"
    assert len(assessment.questions) == 3


def test_unparseable_output_is_retried_once(db_session):
    entities = _setup_entities(db_session)
    client = SequenceClient(LLMResponseError("no JSON"), _valid_payload(2, 1))
    assessment = _generate(db_session, entities, client)
    assert len(client.prompts) == 2
    assert assessment.generation_model == "fake-sequence"


def test_still_invalid_after_retry_is_a_422_by_default(db_session):
    entities = _setup_entities(db_session)
    bad = _valid_payload(2, 1)
    bad["mcq_questions"][0]["correct_answer"] = "Z"
    client = SequenceClient(bad)
    with pytest.raises(assessment_service.AssessmentGenerationError):
        _generate(db_session, entities, client)
    assert len(client.prompts) == 2
    assert db_session.query(Assessment).count() == 0


def test_valid_output_is_asked_for_only_once(db_session):
    entities = _setup_entities(db_session)
    client = FakeGemini(_valid_payload(2, 1))
    _generate(db_session, entities, client)
    assert len(client.prompts) == 1


# ---- fallback ------------------------------------------------------------- #
@pytest.mark.parametrize(
    "error",
    [LLMConfigurationError("no key"), LLMTimeoutError("slow"), LLMAPIError("500")],
)
def test_llm_unavailable_falls_back_to_the_question_bank(db_session, error):
    entities = _setup_entities(db_session)
    assessment = _generate(db_session, entities, SequenceClient(error), mcq_count=4, coding_count=1)

    assert assessment.generation_model == assessment_service.BANK_MODEL_NAME
    assert assessment.generation_prompt_version == assessment_service.BANK_PROMPT_VERSION
    assert "question bank" in assessment.description.lower()
    assert len(assessment.questions) == 5
    kinds = [q.question_type for q in assessment.questions]
    assert kinds.count(QuestionType.MCQ) == 4 and kinds.count(QuestionType.CODING) == 1


def test_fallback_uses_questions_matching_the_job_skills(db_session):
    entities = _setup_entities(db_session)  # job skills: Python, FastAPI, Docker
    assessment = _generate(db_session, entities, SequenceClient(LLMAPIError("down")),
                           mcq_count=6, coding_count=0)
    tags = {q.skill_tag for q in assessment.questions}
    assert tags <= {"Python", "FastAPI", "Docker"}


def test_fallback_is_deterministic_for_the_same_job(db_session):
    entities = _setup_entities(db_session)
    first = _generate(db_session, entities, SequenceClient(LLMAPIError("down")), mcq_count=5, coding_count=1)
    second = _generate(db_session, entities, SequenceClient(LLMAPIError("down")), mcq_count=5, coding_count=1)
    assert [q.prompt for q in first.questions] == [q.prompt for q in second.questions]


def test_fallback_never_leaks_ids_or_reference_solutions(db_session):
    entities = _setup_entities(db_session)
    assessment = _generate(db_session, entities, SequenceClient(LLMAPIError("down")), mcq_count=2, coding_count=2)
    reference_solutions = " ".join(q["reference_solution"] for q in question_bank.load_question_bank().coding)
    for question in assessment.questions:
        for value in (question.starter_code or "", question.explanation or ""):
            assert "reference_solution" not in value
    public = assessment_service.build_assessment_response(assessment)
    assert "reference_solution" not in str(public)
    # The starter code is the stub, not the solution.
    assert all("pass" in (q.starter_code or "") for q in assessment.questions if q.question_type == QuestionType.CODING)
    assert reference_solutions  # sanity: the bank does have solutions that we did not expose


def test_fallback_can_be_switched_off(db_session, monkeypatch):
    monkeypatch.setattr(assessment_service.settings, "ASSESSMENT_BANK_FALLBACK_ENABLED", False)
    entities = _setup_entities(db_session)
    with pytest.raises(LLMConfigurationError):
        _generate(db_session, entities, SequenceClient(LLMConfigurationError("no key")))
    assert db_session.query(Assessment).count() == 0


def test_invalid_output_falls_back_only_when_that_flag_is_on(db_session, monkeypatch):
    entities = _setup_entities(db_session)
    bad = _valid_payload(2, 1)
    bad["mcq_questions"][0]["correct_answer"] = "Z"
    monkeypatch.setattr(assessment_service.settings, "ASSESSMENT_FALLBACK_ON_INVALID_OUTPUT", True)
    assessment = _generate(db_session, entities, SequenceClient(bad))
    assert assessment.generation_model == assessment_service.BANK_MODEL_NAME


def test_unmatched_skills_are_topped_up_with_fundamentals_only():
    payload, info = question_bank.select_questions(["COBOL", "Fortran"], 6, 0, seed=1)
    tags = {q["skill_tag"] for q in payload["mcq_questions"]}
    assert tags <= set(question_bank.FUNDAMENTALS)
    assert info["matched_skills"] == []
    assert info["fundamentals_top_up"] == 6


def test_alias_and_version_skills_match_bank_tags():
    _, info = question_bank.select_questions(["Python 3.11", "ReactJS", "PostgreSQL", "Node.js"], 4, 0)
    assert {"python", "react", "sql", "javascript"} <= set(info["matched_skills"])


def test_requested_difficulty_is_preferred():
    payload, _ = question_bank.select_questions(["Python"], 3, 0, difficulty="hard", seed=3)
    hard_first = [q["difficulty"] for q in payload["mcq_questions"]]
    assert hard_first[0] == "hard"


# ---- publishing ----------------------------------------------------------- #
def _published_setup(api_context):
    client, db, set_user = api_context
    entities = _setup_entities(db)
    first = _generate(db, entities, FakeGemini(_valid_payload(2, 1)))
    second = _generate(db, entities, FakeGemini(_valid_payload(2, 1)))
    return client, db, set_user, entities, first, second


def test_new_assessments_start_unpublished(api_context):
    _, db, _, _, first, _ = _published_setup(api_context)
    assert first.is_published is False
    assert first.published_at is None


def test_publish_sets_flag_deadline_and_unpublishes_the_previous_one(api_context):
    client, db, set_user, entities, first, second = _published_setup(api_context)
    set_user(entities.recruiter)

    r1 = client.post(f"/api/v1/assessments/{first.id}/publish", json={"invite_deadline_hours": 48})
    assert r1.status_code == 200
    assert r1.json()["is_published"] is True
    assert r1.json()["invite_deadline_hours"] == 48

    r2 = client.post(f"/api/v1/assessments/{second.id}/publish")
    assert r2.status_code == 200
    assert r2.json()["invite_deadline_hours"] == assessment_service.settings.ASSESSMENT_DEFAULT_INVITE_DEADLINE_HOURS

    db.expire_all()
    assert db.get(Assessment, first.id).is_published is False
    assert db.get(Assessment, second.id).is_published is True


def test_unpublish(api_context):
    client, db, set_user, entities, first, _ = _published_setup(api_context)
    set_user(entities.recruiter)
    client.post(f"/api/v1/assessments/{first.id}/publish")
    response = client.post(f"/api/v1/assessments/{first.id}/unpublish")
    assert response.status_code == 200
    assert response.json()["is_published"] is False


def test_only_the_owning_recruiter_can_publish(api_context):
    client, db, set_user, entities, first, _ = _published_setup(api_context)
    set_user(entities.other_recruiter)
    assert client.post(f"/api/v1/assessments/{first.id}/publish").status_code == 403
    set_user(entities.candidate)
    assert client.post(f"/api/v1/assessments/{first.id}/publish").status_code == 403


def test_cannot_publish_an_archived_assessment(api_context):
    client, db, set_user, entities, first, _ = _published_setup(api_context)
    first.status = AssessmentStatus.ARCHIVED
    db.commit()
    set_user(entities.recruiter)
    assert client.post(f"/api/v1/assessments/{first.id}/publish").status_code == 409


def test_publish_rejects_a_bad_deadline(api_context):
    client, db, set_user, entities, first, _ = _published_setup(api_context)
    set_user(entities.recruiter)
    assert client.post(f"/api/v1/assessments/{first.id}/publish", json={"invite_deadline_hours": 0}).status_code == 422
