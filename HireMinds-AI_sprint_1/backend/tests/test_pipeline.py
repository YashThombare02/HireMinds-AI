"""Pipeline: transition table and screening on apply (Y4). The ATS engine is faked where control is needed."""
from types import SimpleNamespace

import pytest

from app.models.job import ApplicationEvent, ApplicationStatus as S, Job, JobApplication
from app.models.notification import Notification
from app.models.resume import Resume
from app.models.user import UserRole
from app.services import ats_service, pipeline_service as ps
from tests.test_assessments import _user, api_context, db_session  # noqa: F401 - fixtures by name


@pytest.fixture()
def world(db_session):
    db = db_session
    recruiter = _user("rec@example.com", UserRole.RECRUITER, "Rita Recruiter")
    candidate = _user("cand@example.com", UserRole.CANDIDATE, "Cara Candidate")
    db.add_all([recruiter, candidate])
    db.commit()
    job = Job(recruiter_id=recruiter.id, title="Backend Engineer", company_name="Acme",
              description="Build APIs with Python.", required_skills=["Python", "FastAPI"],
              preferred_skills=[], min_experience_years=1, required_education="Bachelor's Degree",
              shortlist_threshold=60.0)
    resume = Resume(user_id=candidate.id, filename="cv.pdf", file_path="/tmp/cv.pdf", file_size=1,
                    content_hash="h", raw_text="Python and FastAPI developer building APIs.",
                    extracted_skills=["Python", "FastAPI"], extracted_education=[],
                    extracted_experience={}, extracted_projects=[])
    db.add_all([job, resume])
    db.commit()
    application = JobApplication(job_id=job.id, candidate_id=candidate.id, resume_id=resume.id,
                                 status=S.APPLIED)
    db.add(application)
    db.commit()
    return SimpleNamespace(db=db, recruiter=recruiter, candidate=candidate, job=job, resume=resume,
                           application=application)


def fake_ats(monkeypatch, score, status="scored"):
    calls = []

    def fake(db, resume, job, use_semantic=True):
        calls.append(use_semantic)
        return SimpleNamespace(id=7), {
            "ats_score": score, "status": status, "confidence": "high", "scoring_version": "ats-v1.0",
            "breakdown": {"component_scores": {"skills": score}},
        }

    monkeypatch.setattr(ats_service, "compute_and_store", fake)
    return calls


def events(db, application):
    return db.query(ApplicationEvent).filter(ApplicationEvent.application_id == application.id).all()


def notes(db, user, type_=None):
    q = db.query(Notification).filter(Notification.user_id == user.id)
    return q.filter(Notification.type == type_).all() if type_ else q.all()


# ---- transition table ----------------------------------------------------------
def test_table_matches_the_playbook():
    assert ps.TRANSITIONS[(S.APPLIED, ps.SCREEN_PASS)] == S.SHORTLISTED
    assert ps.TRANSITIONS[(S.APPLIED, ps.SCREEN_FAIL)] == S.NOT_PROGRESSED
    assert ps.TRANSITIONS[(S.SHORTLISTED, ps.INVITE_ASSESSMENT)] == S.ASSESSMENT_PENDING
    assert ps.TRANSITIONS[(S.SHORTLISTED, ps.INVITE_INTERVIEW)] == S.INTERVIEW_PENDING
    assert ps.TRANSITIONS[(S.ASSESSMENT_PENDING, ps.ASSESSMENT_PASS)] == S.INTERVIEW_PENDING
    assert ps.TRANSITIONS[(S.ASSESSMENT_PENDING, ps.ASSESSMENT_FAIL)] == S.NOT_PROGRESSED
    assert ps.TRANSITIONS[(S.INTERVIEW_PENDING, ps.INTERVIEW_PASS)] == S.RECOMMENDED
    assert ps.TRANSITIONS[(S.INTERVIEW_PENDING, ps.INTERVIEW_FAIL)] == S.NOT_PROGRESSED
    assert ps.TRANSITIONS[(S.RECOMMENDED, ps.ACCEPT)] == S.ACCEPTED
    assert ps.TRANSITIONS[(S.RECOMMENDED, ps.REJECT)] == S.REJECTED


def test_final_and_stopped_statuses_have_no_automatic_exit():
    automatic = {src for src, event in ps.TRANSITIONS if ":" not in event}
    assert not ({S.NOT_PROGRESSED, S.ACCEPTED, S.REJECTED} & automatic)


def test_final_statuses_have_no_exit_at_all():
    assert not ({S.ACCEPTED, S.REJECTED} & {src for src, _ in ps.TRANSITIONS})


@pytest.mark.parametrize("edge", sorted(ps.TRANSITIONS, key=lambda e: (e[0].value, e[1])))
def test_every_edge_moves_the_status_and_writes_one_audit_row(world, edge):
    source, event = edge
    world.application.status = source
    world.db.commit()
    record = ps.transition(world.db, world.application, event, actor_type="recruiter",
                           actor_id=world.recruiter.id, reason="because", details={"k": 1})
    world.db.commit()
    assert world.application.status == ps.TRANSITIONS[edge]
    rows = events(world.db, world.application)
    assert len(rows) == 1 and rows[0].id == record.id
    assert (rows[0].from_status, rows[0].to_status) == (source.value, ps.TRANSITIONS[edge].value)
    assert (rows[0].actor_type, rows[0].actor_id, rows[0].reason, rows[0].details) == \
        ("recruiter", world.recruiter.id, "because", {"k": 1})


def test_event_not_allowed_from_the_current_status_is_refused_and_changes_nothing(world):
    with pytest.raises(ps.InvalidTransition):
        ps.transition(world.db, world.application, ps.INTERVIEW_PASS)  # cannot skip stages
    assert world.application.status == S.APPLIED and events(world.db, world.application) == []


# ---- screening ------------------------------------------------------------------
def test_high_score_shortlists_and_records_everything(world, monkeypatch):
    fake_ats(monkeypatch, 82.5)
    result = ps.screen_application(world.db, world.application)
    # Shortlisted, then invited on: no published assessment, so the AI interview is next.
    assert result.status == S.INTERVIEW_PENDING
    assert result.screening_score == 82.5 and result.pipeline_flag is None
    assert result.screening_details["threshold"] == 60.0 and result.screening_details["passed"] is True
    assert result.screening_details["component_scores"] == {"skills": 82.5}
    event, invite = events(world.db, world.application)
    assert (event.from_status, event.to_status, event.actor_type) == ("applied", "shortlisted", "system")
    assert (invite.from_status, invite.to_status) == ("shortlisted", "interview_pending")
    assert "82.5" in event.reason and event.details["match_result_id"] == 7
    assert len(notes(world.db, world.recruiter, ps.NEW_APPLICATION)) == 1
    assert len(notes(world.db, world.candidate, ps.INTERVIEW_INVITED)) == 1


def test_low_score_is_not_progressed_not_rejected(world, monkeypatch):
    fake_ats(monkeypatch, 41.0)
    result = ps.screen_application(world.db, world.application)
    assert result.status == S.NOT_PROGRESSED and result.status != S.REJECTED
    assert result.screening_details["passed"] is False
    (event,) = events(world.db, world.application)
    assert event.to_status == "not_progressed" and "below" in event.reason
    assert len(notes(world.db, world.candidate, ps.APPLICATION_NOT_PROGRESSED)) == 1


def test_threshold_is_inclusive_and_per_job(world, monkeypatch):
    fake_ats(monkeypatch, 60.0)
    assert ps.screen_application(world.db, world.application).status == S.INTERVIEW_PENDING
    world.application.status = S.APPLIED
    world.job.shortlist_threshold = 75.0
    world.db.commit()
    fake_ats(monkeypatch, 74.9)
    assert ps.screen_application(world.db, world.application).status == S.NOT_PROGRESSED


def test_running_twice_does_not_duplicate_events_or_notifications(world, monkeypatch):
    calls = fake_ats(monkeypatch, 90)
    ps.screen_application(world.db, world.application)
    again = ps.screen_application(world.db, world.application)
    assert again.status == S.INTERVIEW_PENDING
    assert len(events(world.db, world.application)) == 2
    assert len(notes(world.db, world.recruiter)) == 1 and len(notes(world.db, world.candidate)) == 1
    assert len(calls) == 1  # the second run did not even re-score


def test_a_repeat_after_a_crash_between_notify_and_screen_does_not_double_notify(world, monkeypatch):
    # First run: scoring blows up (recruiter was already told). Second run succeeds.
    def boom(*a, **k):
        raise RuntimeError("matcher down")

    monkeypatch.setattr(ats_service, "compute_and_store", boom)
    ps.screen_application(world.db, world.application)
    fake_ats(monkeypatch, 90)
    ps.screen_application(world.db, world.application)
    assert len(notes(world.db, world.recruiter, ps.NEW_APPLICATION)) == 1
    assert world.application.status == S.INTERVIEW_PENDING and world.application.pipeline_flag is None


def test_fault_leaves_status_unchanged_and_flags_it(world, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("matcher down")

    monkeypatch.setattr(ats_service, "compute_and_store", boom)
    result = ps.screen_application(world.db, world.application)
    assert result.status == S.APPLIED
    assert "RuntimeError" in result.pipeline_flag and "manual" in result.pipeline_flag
    assert events(world.db, world.application) == []
    assert notes(world.db, world.candidate) == []          # the candidate hears nothing negative
    assert len(notes(world.db, world.recruiter, ps.NEW_APPLICATION)) == 1


def test_no_score_is_inconclusive_not_a_failure(world, monkeypatch):
    fake_ats(monkeypatch, None, status="insufficient_data")
    result = ps.screen_application(world.db, world.application)
    assert result.status == S.APPLIED and result.screening_score is None
    assert "inconclusive" in result.pipeline_flag and result.screening_details["ats_score"] is None
    assert events(world.db, world.application) == []


def test_pipeline_disabled_job_stays_applied_but_recruiter_is_told(world, monkeypatch):
    calls = fake_ats(monkeypatch, 99)
    world.job.pipeline_enabled = False
    world.db.commit()
    result = ps.screen_application(world.db, world.application)
    assert result.status == S.APPLIED and calls == [] and events(world.db, world.application) == []
    assert len(notes(world.db, world.recruiter, ps.NEW_APPLICATION)) == 1


def test_only_applied_applications_are_screened(world, monkeypatch):
    calls = fake_ats(monkeypatch, 10)
    world.application.status = S.RECOMMENDED
    world.db.commit()
    assert ps.screen_application(world.db, world.application).status == S.RECOMMENDED
    assert calls == [] and events(world.db, world.application) == []


def test_semantic_setting_is_passed_through(world, monkeypatch):
    calls = fake_ats(monkeypatch, 90)
    monkeypatch.setattr(ps.settings, "PIPELINE_SCREENING_USE_SEMANTIC", False)
    ps.screen_application(world.db, world.application)
    assert calls == [False]


def test_real_ats_engine_end_to_end(world, monkeypatch):
    monkeypatch.setattr(ps.settings, "PIPELINE_SCREENING_USE_SEMANTIC", False)
    result = ps.screen_application(world.db, world.application)
    assert result.screening_score is not None
    assert result.status in {S.INTERVIEW_PENDING, S.NOT_PROGRESSED}
    assert len(events(world.db, world.application)) in {1, 2}


# ---- apply endpoint ---------------------------------------------------------------
def test_apply_endpoint_screens_and_keeps_its_response_shape(api_context, monkeypatch):
    client, db, set_user = api_context
    recruiter = _user("rec@example.com", UserRole.RECRUITER, "Rita")
    candidate = _user("cand@example.com", UserRole.CANDIDATE, "Cara")
    db.add_all([recruiter, candidate])
    db.commit()
    job = Job(recruiter_id=recruiter.id, title="Dev", company_name="Acme", description="d",
              required_skills=["Python"], preferred_skills=[], min_experience_years=0,
              required_education="Bachelor's Degree")
    resume = Resume(user_id=candidate.id, filename="c.pdf", file_path="/tmp/c.pdf", file_size=1,
                    content_hash="x", raw_text="Python", extracted_skills=["Python"],
                    extracted_education=[], extracted_experience={}, extracted_projects=[])
    db.add_all([job, resume])
    db.commit()
    fake_ats(monkeypatch, 88)
    set_user(candidate)
    response = client.post(f"/api/v1/jobs/{job.id}/apply", json={"resume_id": resume.id})
    assert response.status_code == 201
    body = response.json()
    assert {"id", "job_id", "candidate_id", "resume_id", "status", "job_title", "company_name",
            "candidate_name", "candidate_email", "created_at", "updated_at"} <= set(body)
    assert body["status"] == "interview_pending"
    assert client.post(f"/api/v1/jobs/{job.id}/apply", json={"resume_id": resume.id}).status_code == 409
    db.expire_all()
    assert db.query(ApplicationEvent).count() == 2


def test_apply_endpoint_survives_a_screening_fault(api_context, monkeypatch):
    client, db, set_user = api_context
    recruiter = _user("rec@example.com", UserRole.RECRUITER, "Rita")
    candidate = _user("cand@example.com", UserRole.CANDIDATE, "Cara")
    db.add_all([recruiter, candidate])
    db.commit()
    job = Job(recruiter_id=recruiter.id, title="Dev", company_name="Acme", description="d",
              required_skills=["Python"], preferred_skills=[], min_experience_years=0,
              required_education="Bachelor's Degree")
    resume = Resume(user_id=candidate.id, filename="c.pdf", file_path="/tmp/c.pdf", file_size=1,
                    content_hash="x", raw_text="Python", extracted_skills=["Python"],
                    extracted_education=[], extracted_experience={}, extracted_projects=[])
    db.add_all([job, resume])
    db.commit()
    monkeypatch.setattr(ats_service, "compute_and_store",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    set_user(candidate)
    response = client.post(f"/api/v1/jobs/{job.id}/apply", json={"resume_id": resume.id})
    assert response.status_code == 201 and response.json()["status"] == "applied"
