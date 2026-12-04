"""Lane Y pipeline models: statuses, job settings, audit events, notifications (SQLite)."""
import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401 - registers every model on Base.metadata
from app.core.database import Base
from app.models import (
    ApplicationEvent,
    ApplicationStatus,
    InterviewSession,
    Job,
    JobApplication,
    Notification,
    NotificationPreference,
    Resume,
    User,
    UserRole,
)


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture()
def world(db):
    rec = User(email="r@x.com", hashed_password="h", full_name="Rec", role=UserRole.RECRUITER)
    cand = User(email="c@x.com", hashed_password="h", full_name="Cand", role=UserRole.CANDIDATE)
    db.add_all([rec, cand])
    db.flush()
    job = Job(recruiter_id=rec.id, title="Dev", company_name="Co", description="d")
    resume = Resume(user_id=cand.id, filename="a.pdf", file_path="a.pdf", file_size=1, content_hash="h", raw_text="t")
    db.add_all([job, resume])
    db.flush()
    app_ = JobApplication(job_id=job.id, candidate_id=cand.id, resume_id=resume.id)
    db.add(app_)
    db.commit()
    return rec, cand, job, resume, app_


def test_new_statuses_exist_and_old_ones_are_kept():
    values = {s.value for s in ApplicationStatus}
    assert {"interview_pending", "recommended", "not_progressed"} <= values
    # Existing values must never be renamed or removed.
    assert {"applied", "under_review", "shortlisted", "assessment_pending",
            "interview_scheduled", "accepted", "rejected"} <= values


def test_new_status_values_fit_the_varchar_column():
    assert max(len(s.value) for s in ApplicationStatus) <= 30


def test_job_pipeline_defaults(db, world):
    _, _, job, _, _ = world
    assert job.pipeline_enabled is True
    assert job.shortlist_threshold == 60.0
    assert job.interview_pass_score == 60.0


def test_application_defaults_and_new_statuses_round_trip(db, world):
    *_, app_ = world
    assert app_.status == ApplicationStatus.APPLIED
    assert app_.screening_score is None and app_.screening_details is None
    assert app_.stage_failed is None and app_.pipeline_flag is None
    app_.status = ApplicationStatus.NOT_PROGRESSED
    app_.screening_score = 41.5
    app_.screening_details = {"breakdown": {"skills": 10}}
    app_.stage_failed = "screening"
    db.commit()
    db.refresh(app_)
    assert app_.status == ApplicationStatus.NOT_PROGRESSED
    assert app_.screening_details == {"breakdown": {"skills": 10}}


def test_events_are_ordered_and_cascade_with_application(db, world):
    _, cand, _, _, app_ = world
    db.add(ApplicationEvent(application_id=app_.id, from_status=None, to_status="applied"))
    db.add(ApplicationEvent(application_id=app_.id, from_status="applied", to_status="shortlisted",
                            actor_type="recruiter", actor_id=cand.id, reason="r", details={"a": 1}))
    db.commit()
    db.refresh(app_)
    assert [e.to_status for e in app_.events] == ["applied", "shortlisted"]
    assert app_.events[0].actor_type == "system"
    db.delete(app_)
    db.commit()
    assert db.query(ApplicationEvent).count() == 0


def test_notification_defaults(db, world):
    _, cand, _, _, app_ = world
    n = Notification(user_id=cand.id, type="t", title="T", message="m", application_id=app_.id)
    db.add(n)
    db.commit()
    assert n.is_read is False and n.email_sent is False and n.created_at is not None


def test_notification_preference_is_one_row_per_user(db, world):
    _, cand, *_ = world
    db.add(NotificationPreference(user_id=cand.id))
    db.commit()
    pref = db.get(NotificationPreference, cand.id)
    assert pref.email_enabled is True and pref.muted_email_types == []


def test_interview_session_application_id_is_optional(db, world):
    _, cand, _, _, app_ = world
    cols = {c["name"]: c for c in inspect(db.get_bind()).get_columns("interview_sessions")}
    assert cols["application_id"]["nullable"] is True
    assert InterviewSession.application_id.property.columns[0].nullable is True


def test_new_tables_exist(db):
    names = set(inspect(db.get_bind()).get_table_names())
    assert {"application_events", "notifications", "notification_preferences"} <= names
