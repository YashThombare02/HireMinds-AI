"""
V9/L9: the cross-lane contracts exactly as the pipeline calls them, plus the Y9 report fix.
The HTTP end-to-end flow lives in test_end_to_end_scenario.py; this pins the call shapes.
"""
import inspect
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.models.interview import InterviewEvaluation, InterviewSession, InterviewStatus
from app.models.job import ApplicationStatus as S
from app.services import (
    assessment_service,
    ats_service,
    pipeline_service,
    report_service,
    skill_matcher,
)
from tests.test_assessments import _setup_entities, db_session  # noqa: F401


def params(fn):
    return list(inspect.signature(fn).parameters)


# ---- V lane: C2, C10 ---------------------------------------------------------------------
def test_c2_compute_and_store_takes_what_the_pipeline_passes():
    assert params(ats_service.compute_and_store)[:3] == ["db", "resume", "job"]
    assert "use_semantic" in params(ats_service.compute_and_store)


def test_c10_skill_match_shape_used_by_the_applicant_filter():
    result = skill_matcher.compute_skill_match(["Python", "Docker"], ["Python", "Go"], ["Docker"])
    for key in ("matched_required", "missing_required"):
        assert key in result
    assert "Python" in result["matched_required"] and "Go" in result["missing_required"]


# ---- L lane: C3, C4, C7 --------------------------------------------------------------------
def test_c3_returns_none_without_a_published_assessment(db_session):  # noqa: F811
    e = _setup_entities(db_session)
    assert assessment_service.get_published_assessment_for_job(db_session, e.job.id + 999) is None


def test_c4_attempt_passed_is_none_until_evaluated():
    attempt = SimpleNamespace(status=SimpleNamespace(value="in_progress"), score=None, passed=None,
                              assessment=SimpleNamespace(passing_score=60))
    assert assessment_service.attempt_passed(attempt) in (None, False)


@pytest.mark.parametrize("status,ok", [(S.INTERVIEW_PENDING, True), (S.NOT_PROGRESSED, False),
                                       (S.ASSESSMENT_PENDING, False)])
def test_c7_gate_allows_only_the_named_status(db_session, status, ok):  # noqa: F811
    e = _setup_entities(db_session)
    e.application.status = status
    db_session.commit()
    args = (db_session, e.application.id, e.candidate.id, {S.INTERVIEW_PENDING})
    if ok:
        assert pipeline_service.require_application_status(*args).id == e.application.id
    else:
        with pytest.raises(HTTPException) as err:
            pipeline_service.require_application_status(*args)
        assert err.value.status_code == 409


def test_c7_other_candidates_and_unknown_ids_get_404(db_session):  # noqa: F811
    e = _setup_entities(db_session)
    for application_id, candidate_id in ((e.application.id, e.candidate.id + 999), (999999, e.candidate.id)):
        with pytest.raises(HTTPException) as err:
            pipeline_service.require_application_status(db_session, application_id, candidate_id, {S.APPLIED})
        assert err.value.status_code == 404


# ---- Y9: report keeps practice and official interviews apart -------------------------------
def test_mock_interview_report_ignores_official_sessions(db_session):  # noqa: F811
    e = _setup_entities(db_session)
    official = InterviewSession(job_id=e.job.id, candidate_id=e.candidate.id, application_id=e.application.id,
                                title="Official interview", status=InterviewStatus.COMPLETED)
    db_session.add(official)
    db_session.flush()
    db_session.add(InterviewEvaluation(session_id=official.id, overall_score=4.0, technical_correctness=4.0,
                                       relevance=4.0, clarity=4.0, reasoning=4.0, overall_summary="s",
                                       disclaimer="d", rubric_version="v1"))
    db_session.commit()
    section = report_service.build_mock_interview_section(db_session, e.job.id, e.candidate.id)
    assert section.has_interview is False
