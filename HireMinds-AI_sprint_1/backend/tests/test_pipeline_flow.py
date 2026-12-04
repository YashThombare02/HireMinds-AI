"""
Y5: the real contracts (C5, C6, C7), shortlist invites, recruiter override/decision and
rescreen. Lane L's real assessment code is used where the contract crosses lanes;
the ATS engine and the LLM are faked, so no network, model or MySQL is needed.
"""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.models.interview import InterviewEvaluation, InterviewSession
from app.models.job import ApplicationEvent, ApplicationStatus as S
from app.models.notification import Notification
from app.models.user import UserRole
from app.services import assessment_service, ats_service, pipeline_service as ps
from tests.test_assessment_pipeline import _published
from tests.test_assessments import _answer, _setup_entities, _user, api_context, db_session  # noqa: F401


@pytest.fixture()
def world(db_session):
    entities = _setup_entities(db_session)
    app = entities.application
    app.status = S.APPLIED
    db_session.commit()
    return SimpleNamespace(db=db_session, e=entities, app=app, recruiter=entities.recruiter,
                           other_recruiter=entities.other_recruiter, candidate=entities.candidate,
                           job=entities.job, admin=entities.admin)


def events(w):
    return w.db.query(ApplicationEvent).filter(ApplicationEvent.application_id == w.app.id).order_by(
        ApplicationEvent.id).all()


def types(w, user):
    return [n.type for n in w.db.query(Notification).filter(Notification.user_id == user.id).order_by(Notification.id)]


def set_status(w, status, stage_failed=None):
    w.app.status = status
    w.app.stage_failed = stage_failed
    w.db.commit()


def fake_ats(monkeypatch, score):
    def compute_and_store(db, resume, job, use_semantic=True):
        return SimpleNamespace(id=1), {"ats_score": score, "status": "scored", "confidence": "high",
                                       "scoring_version": "v", "breakdown": {"component_scores": {}}}

    monkeypatch.setattr(ats_service, "compute_and_store", compute_and_store)
    monkeypatch.setattr(ats_service, "compute_ats_score",
                        lambda resume, job, use_semantic=True, semantic_score=None: {
                            "ats_score": score, "status": "scored", "confidence": "high",
                            "breakdown": {"component_scores": {"skills": score}}})


# ---- shortlist invite ------------------------------------------------------------
def test_shortlisted_candidate_is_invited_to_the_published_assessment(world, monkeypatch):
    fake_ats(monkeypatch, 90)
    assessment = _published(world.db, world.e)
    result = ps.screen_application(world.db, world.app)
    assert result.status == S.ASSESSMENT_PENDING
    assert [(e.from_status, e.to_status) for e in events(world)] == [
        ("applied", "shortlisted"), ("shortlisted", "assessment_pending")]
    assert events(world)[1].details == {"assessment_id": assessment.id}
    assert types(world, world.candidate) == [ps.ASSESSMENT_INVITED]


def test_no_published_assessment_goes_straight_to_the_interview(world, monkeypatch):
    fake_ats(monkeypatch, 90)
    assert ps.screen_application(world.db, world.app).status == S.INTERVIEW_PENDING


def test_unpublished_assessment_is_not_used_for_the_invite(world, monkeypatch):
    fake_ats(monkeypatch, 90)
    from tests.test_assessments import _create_assessment

    _create_assessment(world.db, world.e)  # draft only
    assert ps.screen_application(world.db, world.app).status == S.INTERVIEW_PENDING


def test_missing_c3_falls_back_to_the_interview(world, monkeypatch):
    fake_ats(monkeypatch, 90)
    monkeypatch.delattr(assessment_service, "get_published_assessment_for_job")
    assert ps.screen_application(world.db, world.app).status == S.INTERVIEW_PENDING


def test_assessment_lookup_fault_keeps_the_candidate_shortlisted_and_flags_it(world, monkeypatch):
    fake_ats(monkeypatch, 90)
    monkeypatch.setattr(assessment_service, "get_published_assessment_for_job",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db hiccup")))
    result = ps.screen_application(world.db, world.app)
    assert result.status == S.SHORTLISTED and "manual" in result.pipeline_flag
    assert types(world, world.candidate) == [ps.APPLICATION_SHORTLISTED]


def test_failed_screening_records_the_failed_stage(world, monkeypatch):
    fake_ats(monkeypatch, 10)
    assert ps.screen_application(world.db, world.app).stage_failed == "screening"


# ---- C5: assessment evaluated ------------------------------------------------------
def _attempt(world, answers_correct):
    assessment = _published(world.db, world.e, mcq_count=2)
    set_status(world, S.ASSESSMENT_PENDING)
    attempt = assessment_service.start_attempt(world.db, assessment, world.candidate)
    answers = [_answer(q, q.correct_answer) for q in assessment.questions] if answers_correct else []
    return assessment, attempt, answers


def test_passing_the_assessment_moves_to_interview_pending(world):
    _, attempt, answers = _attempt(world, True)
    graded = assessment_service.submit_attempt(world.db, attempt, answers)  # real C5 hook runs inside
    world.db.refresh(world.app)
    assert graded.score == 100 and world.app.status == S.INTERVIEW_PENDING
    (event,) = events(world)
    assert (event.from_status, event.to_status, event.actor_type) == ("assessment_pending", "interview_pending", "system")
    assert event.details["passed"] is True and event.details["attempt_id"] == attempt.id
    assert types(world, world.candidate) == [ps.INTERVIEW_INVITED]


def test_failing_the_assessment_is_not_progressed_not_rejected(world):
    _, attempt, answers = _attempt(world, False)
    assessment_service.submit_attempt(world.db, attempt, answers)
    world.db.refresh(world.app)
    assert world.app.status == S.NOT_PROGRESSED and world.app.stage_failed == "assessment"
    assert events(world)[0].details["passed"] is False
    assert types(world, world.candidate) == [ps.APPLICATION_NOT_PROGRESSED]


def test_unscored_attempt_changes_nothing(world):
    _, attempt, _ = _attempt(world, True)
    ps.on_assessment_evaluated(world.db, attempt)  # still in progress: C4 returns None
    world.db.refresh(world.app)
    assert world.app.status == S.ASSESSMENT_PENDING and events(world) == []


def test_on_assessment_evaluated_is_idempotent(world):
    _, attempt, answers = _attempt(world, True)
    graded = assessment_service.submit_attempt(world.db, attempt, answers)
    ps.on_assessment_evaluated(world.db, graded)
    ps.on_assessment_evaluated(world.db, graded)
    assert len(events(world)) == 1 and types(world, world.candidate) == [ps.INTERVIEW_INVITED]


def test_attempt_without_a_waiting_application_is_ignored(world):
    assessment = _published(world.db, world.e, mcq_count=2)
    set_status(world, S.ASSESSMENT_PENDING)
    attempt = assessment_service.start_attempt(world.db, assessment, world.candidate)
    set_status(world, S.NOT_PROGRESSED, "screening")  # moved on before grading
    graded = assessment_service.submit_attempt(world.db, attempt, [_answer(q, q.correct_answer) for q in assessment.questions])
    world.db.refresh(world.app)
    assert graded.score == 100 and world.app.status == S.NOT_PROGRESSED and events(world) == []


# ---- C6: interview evaluated ---------------------------------------------------------
def _interview(world, score, application_id="app", with_eval=True, candidate_id=None):
    session = InterviewSession(
        job_id=world.job.id, candidate_id=candidate_id or world.candidate.id,
        application_id=world.app.id if application_id == "app" else application_id, title="Interview")
    world.db.add(session)
    world.db.commit()
    if with_eval:
        world.db.add(InterviewEvaluation(
            session_id=session.id, overall_score=score, technical_correctness=score, relevance=score,
            clarity=score, reasoning=score, overall_summary="s", disclaimer="d", rubric_version="v1"))
        world.db.commit()
        world.db.refresh(session)
    return session


def test_passing_interview_recommends_and_tells_the_recruiter(world):
    set_status(world, S.INTERVIEW_PENDING)
    ps.on_interview_evaluated(world.db, _interview(world, 75))
    world.db.refresh(world.app)
    assert world.app.status == S.RECOMMENDED
    (event,) = events(world)
    assert event.details["passed"] is True and "75" in event.reason
    assert types(world, world.recruiter) == [ps.CANDIDATE_RECOMMENDED]
    assert types(world, world.candidate) == [ps.INTERVIEW_COMPLETED]


def test_interview_pass_mark_is_per_job_and_inclusive(world):
    world.job.interview_pass_score = 80.0
    set_status(world, S.INTERVIEW_PENDING)
    ps.on_interview_evaluated(world.db, _interview(world, 79.9))
    world.db.refresh(world.app)
    assert world.app.status == S.NOT_PROGRESSED and world.app.stage_failed == "interview"
    assert types(world, world.recruiter) == []  # the recruiter is only told about candidates who cleared everything


def test_interview_exactly_at_the_mark_passes(world):
    world.job.interview_pass_score = 80.0
    set_status(world, S.INTERVIEW_PENDING)
    ps.on_interview_evaluated(world.db, _interview(world, 80.0))
    world.db.refresh(world.app)
    assert world.app.status == S.RECOMMENDED


def test_practice_interview_never_affects_the_pipeline(world):
    set_status(world, S.INTERVIEW_PENDING)
    ps.on_interview_evaluated(world.db, _interview(world, 99, application_id=None))
    world.db.refresh(world.app)
    assert world.app.status == S.INTERVIEW_PENDING and events(world) == []


def test_interview_without_evaluation_or_for_someone_else_changes_nothing(world):
    set_status(world, S.INTERVIEW_PENDING)
    ps.on_interview_evaluated(world.db, _interview(world, 0, with_eval=False))
    other = _user("x@example.com", UserRole.CANDIDATE, "X")
    world.db.add(other)
    world.db.commit()
    ps.on_interview_evaluated(world.db, _interview(world, 99, candidate_id=other.id))
    world.db.refresh(world.app)
    assert world.app.status == S.INTERVIEW_PENDING and events(world) == []


def test_on_interview_evaluated_is_idempotent(world):
    set_status(world, S.INTERVIEW_PENDING)
    session = _interview(world, 90)
    ps.on_interview_evaluated(world.db, session)
    ps.on_interview_evaluated(world.db, session)
    assert len(events(world)) == 1 and types(world, world.recruiter) == [ps.CANDIDATE_RECOMMENDED]


def test_interview_before_the_assessment_cannot_skip_the_stage(world):
    set_status(world, S.ASSESSMENT_PENDING)
    ps.on_interview_evaluated(world.db, _interview(world, 99))
    world.db.refresh(world.app)
    assert world.app.status == S.ASSESSMENT_PENDING


# ---- override ----------------------------------------------------------------------------
def test_override_out_of_not_progressed_needs_and_stores_a_reason(world):
    set_status(world, S.NOT_PROGRESSED, "screening")
    app = ps.recruiter_override(world.db, world.app.id, world.recruiter, S.INTERVIEW_PENDING,
                                "Referred by the CTO, strong portfolio")
    assert app.status == S.INTERVIEW_PENDING and app.stage_failed is None
    (event,) = events(world)
    assert (event.actor_type, event.actor_id) == ("recruiter", world.recruiter.id)
    assert event.reason == "Referred by the CTO, strong portfolio"
    assert event.details["override"] is True and event.details["stage_failed"] == "screening"
    assert types(world, world.candidate) == [ps.APPLICATION_MOVED]


@pytest.mark.parametrize("reason", [None, "", "   ", "ok"])
def test_override_without_a_real_reason_is_refused_and_changes_nothing(world, reason):
    set_status(world, S.NOT_PROGRESSED, "assessment")
    with pytest.raises(HTTPException) as err:
        ps.recruiter_override(world.db, world.app.id, world.recruiter, S.INTERVIEW_PENDING, reason)
    assert err.value.status_code == 422
    world.db.refresh(world.app)
    assert world.app.status == S.NOT_PROGRESSED and events(world) == []


def test_override_into_the_assessment_needs_a_published_one(world):
    set_status(world, S.NOT_PROGRESSED, "screening")
    with pytest.raises(HTTPException) as err:
        ps.recruiter_override(world.db, world.app.id, world.recruiter, S.ASSESSMENT_PENDING, "give a test")
    assert err.value.status_code == 409
    _published(world.db, world.e)
    assert ps.recruiter_override(world.db, world.app.id, world.recruiter, S.ASSESSMENT_PENDING,
                                 "give a test").status == S.ASSESSMENT_PENDING


def test_override_cannot_go_backwards_or_touch_final_statuses_and_same_status_is_a_noop(world):
    set_status(world, S.INTERVIEW_PENDING)
    for target in (S.SHORTLISTED, S.APPLIED):
        with pytest.raises(HTTPException) as err:
            ps.recruiter_override(world.db, world.app.id, world.recruiter, target, "going backwards")
        assert err.value.status_code == 409
    assert ps.recruiter_override(world.db, world.app.id, world.recruiter, S.INTERVIEW_PENDING,
                                 "already there").status == S.INTERVIEW_PENDING
    assert events(world) == []
    set_status(world, S.ACCEPTED)
    with pytest.raises(HTTPException) as err:
        ps.recruiter_override(world.db, world.app.id, world.recruiter, S.RECOMMENDED, "undo the decision")
    assert err.value.status_code == 409


def test_only_the_jobs_recruiter_or_an_admin_can_override(world):
    set_status(world, S.NOT_PROGRESSED, "screening")
    with pytest.raises(HTTPException) as err:
        ps.recruiter_override(world.db, world.app.id, world.other_recruiter, S.INTERVIEW_PENDING, "not my job")
    assert err.value.status_code == 404
    with pytest.raises(HTTPException) as err:
        ps.recruiter_override(world.db, 9999, world.recruiter, S.INTERVIEW_PENDING, "no such application")
    assert err.value.status_code == 404
    assert ps.recruiter_override(world.db, world.app.id, world.admin, S.INTERVIEW_PENDING,
                                 "admin intervention").status == S.INTERVIEW_PENDING


def test_override_can_skip_forward_to_recommended(world):
    set_status(world, S.NOT_PROGRESSED, "interview")
    assert ps.recruiter_override(world.db, world.app.id, world.recruiter, S.RECOMMENDED,
                                 "Interviewed in person, impressive").status == S.RECOMMENDED


def test_pipeline_flag_is_cleared_by_an_override(world):
    world.app.pipeline_flag = "Screening could not run"
    set_status(world, S.APPLIED)
    ps.recruiter_override(world.db, world.app.id, world.recruiter, S.SHORTLISTED, "Reviewed manually")
    world.db.refresh(world.app)
    assert world.app.pipeline_flag is None


# ---- decisions ---------------------------------------------------------------------------
def test_accept_and_reject_are_recruiter_decisions_with_an_optional_reason(world):
    set_status(world, S.RECOMMENDED)
    assert ps.recruiter_decide(world.db, world.app.id, world.recruiter, S.ACCEPTED).status == S.ACCEPTED
    (event,) = events(world)
    assert event.actor_type == "recruiter" and event.reason is None
    with pytest.raises(HTTPException) as err:
        ps.recruiter_decide(world.db, world.app.id, world.recruiter, S.REJECTED, "changed my mind")
    assert err.value.status_code == 409


def test_a_recruiter_can_reject_an_application_that_was_not_progressed(world):
    set_status(world, S.NOT_PROGRESSED, "screening")
    assert ps.recruiter_decide(world.db, world.app.id, world.recruiter, S.REJECTED, "Not a fit").status == S.REJECTED


def test_decision_must_be_final_and_owner_scoped(world):
    with pytest.raises(HTTPException) as err:
        ps.recruiter_decide(world.db, world.app.id, world.recruiter, S.SHORTLISTED)
    assert err.value.status_code == 422
    with pytest.raises(HTTPException) as err:
        ps.recruiter_decide(world.db, world.app.id, world.other_recruiter, S.ACCEPTED)
    assert err.value.status_code == 404


def test_nothing_the_system_does_ever_accepts_or_rejects(world, monkeypatch):
    fake_ats(monkeypatch, 1)
    ps.screen_application(world.db, world.app)
    world.db.refresh(world.app)
    assert world.app.status not in (S.ACCEPTED, S.REJECTED)
    assert all(e.to_status not in ("accepted", "rejected") for e in events(world))


# ---- rescreen ----------------------------------------------------------------------------
def test_preview_changes_nothing_and_says_what_would_happen(world, monkeypatch):
    set_status(world, S.NOT_PROGRESSED, "screening")
    world.app.screening_score = 40.0
    world.db.commit()
    fake_ats(monkeypatch, 80)
    preview = ps.rescreen_preview(world.db, world.app.id, world.recruiter)
    assert preview["current_score"] == 40.0 and preview["proposed_score"] == 80
    assert preview["eligible"] and preview["would_change_status"] is True
    world.db.refresh(world.app)
    assert world.app.status == S.NOT_PROGRESSED and world.app.screening_score == 40.0 and events(world) == []


def test_preview_for_a_candidate_stopped_at_the_assessment_is_not_eligible(world, monkeypatch):
    set_status(world, S.NOT_PROGRESSED, "assessment")
    fake_ats(monkeypatch, 99)
    preview = ps.rescreen_preview(world.db, world.app.id, world.recruiter)
    assert preview["eligible"] is False and preview["would_change_status"] is False


def test_confirm_shortlists_and_invites_when_the_new_score_passes(world, monkeypatch):
    set_status(world, S.NOT_PROGRESSED, "screening")
    fake_ats(monkeypatch, 77)
    result = ps.rescreen_confirm(world.db, world.app.id, world.recruiter)
    assert result.status == S.INTERVIEW_PENDING and result.stage_failed is None and result.screening_score == 77
    first, second = events(world)
    assert (first.actor_type, first.to_status) == ("recruiter", "shortlisted")
    assert second.to_status == "interview_pending" and second.actor_type == "recruiter"
    assert "77" in first.reason


def test_confirm_that_still_fails_only_updates_the_score(world, monkeypatch):
    set_status(world, S.NOT_PROGRESSED, "screening")
    fake_ats(monkeypatch, 30)
    result = ps.rescreen_confirm(world.db, world.app.id, world.recruiter)
    assert result.status == S.NOT_PROGRESSED and result.screening_score == 30 and events(world) == []


def test_confirm_refuses_stages_other_than_screening(world, monkeypatch):
    fake_ats(monkeypatch, 99)
    for status, failed in ((S.NOT_PROGRESSED, "interview"), (S.INTERVIEW_PENDING, None), (S.ACCEPTED, None)):
        set_status(world, status, failed)
        with pytest.raises(HTTPException) as err:
            ps.rescreen_confirm(world.db, world.app.id, world.recruiter)
        assert err.value.status_code == 409


def test_confirm_on_an_unscreened_flagged_application_screens_it(world, monkeypatch):
    world.app.pipeline_flag = "Screening could not run"
    set_status(world, S.APPLIED)
    fake_ats(monkeypatch, 88)
    assert ps.rescreen_confirm(world.db, world.app.id, world.recruiter).status == S.INTERVIEW_PENDING


def test_rescreen_is_owner_scoped(world, monkeypatch):
    set_status(world, S.NOT_PROGRESSED, "screening")
    fake_ats(monkeypatch, 99)
    for fn in (ps.rescreen_preview, ps.rescreen_confirm):
        with pytest.raises(HTTPException) as err:
            fn(world.db, world.app.id, world.other_recruiter)
        assert err.value.status_code == 404


# ---- C7 stays intact ---------------------------------------------------------------------
def test_stage_gate_still_404s_and_409s(world):
    with pytest.raises(HTTPException) as err:
        ps.require_application_status(world.db, world.app.id, world.e.other_candidate.id, {S.APPLIED})
    assert err.value.status_code == 404
    with pytest.raises(HTTPException) as err:
        ps.require_application_status(world.db, world.app.id, world.candidate.id, {S.SHORTLISTED})
    assert err.value.status_code == 409
    assert ps.require_application_status(world.db, world.app.id, world.candidate.id, {S.APPLIED}).id == world.app.id


# ---- HTTP endpoints ----------------------------------------------------------------------
def api_world(api_context):
    client, db, set_user = api_context
    entities = _setup_entities(db)
    entities.application.status = S.NOT_PROGRESSED
    entities.application.stage_failed = "screening"
    db.commit()
    return client, db, set_user, entities


def test_override_endpoint_requires_a_reason_and_returns_the_application(api_context):
    client, db, set_user, e = api_world(api_context)
    url = f"/api/v1/jobs/applications/{e.application.id}/override"
    set_user(e.recruiter)
    assert client.post(url, json={"to_status": "interview_pending"}).status_code == 422
    assert client.post(url, json={"to_status": "interview_pending", "reason": "no"}).status_code == 422
    ok = client.post(url, json={"to_status": "interview_pending", "reason": "Strong referral from the team"})
    assert ok.status_code == 200 and ok.json()["status"] == "interview_pending"
    set_user(e.other_recruiter)
    assert client.post(url, json={"to_status": "recommended", "reason": "not mine to move"}).status_code == 404
    set_user(e.candidate)
    assert client.post(url, json={"to_status": "recommended", "reason": "let me in please"}).status_code == 403


def test_decision_endpoint(api_context):
    client, db, set_user = api_context
    entities = _setup_entities(db)
    entities.application.status = S.RECOMMENDED
    db.commit()
    set_user(entities.recruiter)
    url = f"/api/v1/jobs/applications/{entities.application.id}/decision"
    assert client.post(url, json={"decision": "shortlisted"}).status_code == 422
    ok = client.post(url, json={"decision": "accepted", "reason": "Great interview"})
    assert ok.status_code == 200 and ok.json()["status"] == "accepted"


def test_rescreen_endpoints(api_context, monkeypatch):
    client, db, set_user, e = api_world(api_context)
    fake_ats(monkeypatch, 85)
    set_user(e.recruiter)
    preview = client.get(f"/api/v1/jobs/applications/{e.application.id}/rescreen-preview")
    assert preview.status_code == 200 and preview.json()["would_change_status"] is True
    done = client.post(f"/api/v1/jobs/applications/{e.application.id}/rescreen", json={})
    assert done.status_code == 200 and done.json()["status"] == "interview_pending"


def test_legacy_status_endpoint_is_audited_and_enforces_the_reason_rule(api_context):
    client, db, set_user, e = api_world(api_context)
    set_user(e.recruiter)
    url = f"/api/v1/jobs/applications/{e.application.id}/status"
    assert client.patch(url, json={"status": "shortlisted"}).status_code == 422          # override needs a reason
    assert client.patch(url, json={"status": "not_progressed"}).status_code == 422       # never set by hand
    ok = client.patch(url, json={"status": "shortlisted", "recruiter_notes": "Manually reviewed the resume"})
    assert ok.status_code == 200 and ok.json()["status"] == "shortlisted"
    assert ok.json()["recruiter_notes"] == "Manually reviewed the resume"
    legacy = client.patch(url, json={"status": "under_review"})
    assert legacy.status_code == 200 and legacy.json()["status"] == "under_review"
    rejected = client.patch(url, json={"status": "rejected", "recruiter_notes": "Position filled"})
    assert rejected.json()["status"] == "rejected"
    rows = db.query(ApplicationEvent).filter(ApplicationEvent.application_id == e.application.id).all()
    assert [r.to_status for r in rows] == ["shortlisted", "under_review", "rejected"]
    assert all(r.actor_type == "recruiter" for r in rows)


# ---- the whole journey ------------------------------------------------------------------------
def test_full_journey_apply_to_recommended(world, monkeypatch):
    fake_ats(monkeypatch, 85)
    _published(world.db, world.e, mcq_count=2)
    ps.screen_application(world.db, world.app)
    world.db.refresh(world.app)
    assert world.app.status == S.ASSESSMENT_PENDING

    assessment = assessment_service.get_published_assessment_for_job(world.db, world.job.id)
    attempt = assessment_service.start_attempt(world.db, assessment, world.candidate)
    assessment_service.submit_attempt(world.db, attempt, [_answer(q, q.correct_answer) for q in assessment.questions])
    world.db.refresh(world.app)
    assert world.app.status == S.INTERVIEW_PENDING

    ps.on_interview_evaluated(world.db, _interview(world, 90))
    world.db.refresh(world.app)
    assert world.app.status == S.RECOMMENDED
    assert [e.to_status for e in events(world)] == [
        "shortlisted", "assessment_pending", "interview_pending", "recommended"]
    assert types(world, world.recruiter) == [ps.NEW_APPLICATION, ps.CANDIDATE_RECOMMENDED]
