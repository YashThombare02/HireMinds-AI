"""Follow-ups after Round 9: education fallback, option labels, auto-submit loop."""
import asyncio

from app import main as app_main
from app.core.config import settings
from app.models.assessment import AssessmentAttempt, AttemptStatus
from app.services import assessment_service, section_extractor
from tests.test_assessments import _create_assessment, _setup_entities, api_context, db_session  # noqa: F401


def test_education_fallback_credits_school_of_technology():
    text = "Priya Nair\nSkills\nPython\nNorthvale School of Technology, 2019\n"
    records = section_extractor.extract_education(text)
    assert records and "School of Technology" in records[0]["institution_context"]


def test_plain_school_word_alone_is_still_not_education():
    assert section_extractor.extract_education("I teach at a driving school every week.") == []


def test_shuffled_options_get_display_letters_in_order(db_session):  # noqa: F811
    e = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, e, mcq_count=3, coding_count=0)
    question = next((q for q in assessment.questions if q.options), None)
    assert question is not None
    attempt = AssessmentAttempt(assessment_id=assessment.id, candidate_id=e.candidate.id,
                                status=AttemptStatus.IN_PROGRESS)
    db_session.add(attempt)
    db_session.commit()
    data = assessment_service._serialize_for_attempt(attempt, question, 1)
    assert [o["label"] for o in data["options"]] == list("ABCDEF")[: len(data["options"])]
    assert {o["key"] for o in data["options"]} == {o["key"] for o in question.options}


def test_auto_submit_loop_is_off_by_default():
    assert settings.ASSESSMENT_AUTO_SUBMIT_INTERVAL_SECONDS == 0


def test_auto_submit_loop_survives_a_failed_sweep(monkeypatch):
    calls = []

    def sweep():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("db hiccup")
        return 0

    monkeypatch.setattr(app_main, "_sweep_expired_attempts", sweep)

    async def run():
        task = asyncio.create_task(app_main._auto_submit_loop(0.01))
        await asyncio.sleep(0.3)
        task.cancel()

    asyncio.run(run())
    assert len(calls) >= 2


def test_applicant_list_carries_the_official_interview_id():
    """Wired in jobs.list_job_applicants; the full flow is asserted in the end-to-end test."""
    from app.schemas.job import JobApplicationResponse
    assert "interview_session_id" in JobApplicationResponse.model_fields


def test_start_response_carries_display_labels_over_http(api_context):  # noqa: F811
    """The schema once dropped `label`, so the page showed shuffled keys (A, B, D, C)."""
    client, db, set_user = api_context
    e = _setup_entities(db)
    assessment, _ = _create_assessment(db, e, mcq_count=3, coding_count=0)
    set_user(e.candidate)
    started = client.post(f"/api/v1/assessments/{assessment.id}/start")
    assert started.status_code == 200
    for question in started.json()["questions"]:
        labels = [o["label"] for o in question["options"]]
        assert labels == list("ABCDEF")[: len(labels)]


def test_ranking_rows_carry_the_application_stage():
    """The ranking table used to guess the stage (and showed 'Applied' for everyone)."""
    from types import SimpleNamespace

    from app.models.job import ApplicationStatus
    from app.schemas.ats import RankedCandidate
    from app.services import ats_service

    application = SimpleNamespace(id=7, candidate_id=3, resume_id=5, job_id=1, candidate=None,
                                  status=ApplicationStatus.INTERVIEW_PENDING)
    scored = ats_service.build_ranking_item(
        application, SimpleNamespace(ats_breakdown={}, ats_score=80.0, ats_status="scored", ats_confidence="medium"))
    unscored = ats_service.build_unscored_ranking_item(application, "no resume text")
    for row in (scored, unscored):
        assert RankedCandidate(**row).application_status == "interview_pending"
