"""Notification service (contract C1), email delivery and /notifications endpoints. SQLite, no network."""
from unittest.mock import MagicMock, patch

import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401 - registers every model on Base.metadata
from app.api.deps import get_current_user
from app.core.database import Base, get_db
from app.main import app
from app.models.notification import Notification
from app.models.user import User, UserRole
from app.services import email_service, notification_service

API = "/api/v1/notifications"


@pytest.fixture()
def env():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    setup = Session()
    alice = User(email="alice@example.com", hashed_password="x", full_name="Alice", role=UserRole.CANDIDATE)
    bob = User(email="bob@example.com", hashed_password="x", full_name="Bob", role=UserRole.RECRUITER)
    setup.add_all([alice, bob])
    setup.commit()
    current = {"user": alice}

    def override_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    client = TestClient(app)
    try:
        yield client, setup, alice, bob, current
    finally:
        app.dependency_overrides.clear()
        setup.close()
        engine.dispose()


@pytest.fixture()
def smtp_on(monkeypatch):
    monkeypatch.setattr(email_service.settings, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(email_service.settings, "SMTP_FROM", "noreply@test")


# --- service ---------------------------------------------------------------
def test_notify_writes_in_app_row_and_returns_it(env):
    _, db, alice, *_ = env
    n = notification_service.notify(db, alice.id, "t", "Title", "Body", link="/x")
    assert isinstance(n, Notification) and n.id is not None
    assert db.query(Notification).filter_by(user_id=alice.id, is_read=False).count() == 1


def test_notify_without_commit_only_flushes(env):
    _, db, alice, *_ = env
    n = notification_service.notify(db, alice.id, "t", "T", "m", commit=False)
    assert n.id is not None
    db.rollback()
    assert db.query(Notification).count() == 0


def test_no_email_unless_asked_and_configured(env, smtp_on):
    _, db, alice, *_ = env
    bt = BackgroundTasks()
    notification_service.notify(db, alice.id, "t", "T", "m", background_tasks=bt)
    assert bt.tasks == []  # email=False
    notification_service.notify(db, alice.id, "t", "T", "m", email=True, background_tasks=bt)
    assert len(bt.tasks) == 1


def test_email_skipped_when_smtp_not_configured(env, monkeypatch):
    _, db, alice, *_ = env
    monkeypatch.setattr(email_service.settings, "SMTP_HOST", "")
    bt = BackgroundTasks()
    notification_service.notify(db, alice.id, "t", "T", "m", email=True, background_tasks=bt)
    assert bt.tasks == []
    assert db.query(Notification).count() == 1  # in-app still written


def test_email_respects_preferences(env, smtp_on):
    _, db, alice, *_ = env
    notification_service.update_preferences(db, alice.id, True, ["muted_type"])
    bt = BackgroundTasks()
    notification_service.notify(db, alice.id, "muted_type", "T", "m", email=True, background_tasks=bt)
    assert bt.tasks == []
    notification_service.update_preferences(db, alice.id, False, [])
    notification_service.notify(db, alice.id, "other", "T", "m", email=True, background_tasks=bt)
    assert bt.tasks == []


def test_background_task_sends_and_marks_email_sent(env, smtp_on):
    _, db, alice, *_ = env
    bt = BackgroundTasks()
    n = notification_service.notify(db, alice.id, "t", "Subject", "Body", link="/l", email=True, background_tasks=bt)
    with patch.object(email_service, "send_email", return_value=True) as send:
        for task in bt.tasks:
            task.func(*task.args, **task.kwargs)
    to, subject, body = send.call_args[0]
    assert to == "alice@example.com" and subject == "Subject" and "Body" in body and "/l" in body
    db.expire_all()
    assert db.get(Notification, n.id).email_sent is True


def test_failed_send_leaves_email_sent_false(env, smtp_on):
    _, db, alice, *_ = env
    bt = BackgroundTasks()
    n = notification_service.notify(db, alice.id, "t", "S", "B", email=True, background_tasks=bt)
    with patch.object(email_service, "send_email", return_value=False):
        for task in bt.tasks:
            task.func(*task.args, **task.kwargs)
    db.expire_all()
    assert db.get(Notification, n.id).email_sent is False


def test_send_email_never_raises_and_has_timeout(smtp_on):
    with patch("app.services.email_service.smtplib.SMTP", side_effect=OSError("down")):
        assert email_service.send_email("a@b.c", "s", "b") is False
    server = MagicMock()
    smtp = MagicMock()
    smtp.return_value.__enter__.return_value = server
    with patch("app.services.email_service.smtplib.SMTP", smtp):
        assert email_service.send_email("a@b.c", "s", "b") is True
    assert smtp.call_args.kwargs["timeout"] == email_service.settings.SMTP_TIMEOUT_SECONDS
    server.send_message.assert_called_once()


def test_send_email_false_when_not_configured(monkeypatch):
    monkeypatch.setattr(email_service.settings, "SMTP_HOST", "")
    assert email_service.send_email("a@b.c", "s", "b") is False


# --- endpoints -------------------------------------------------------------
def _seed(db, user, n=3):
    return [notification_service.notify(db, user.id, "t", f"T{i}", "m") for i in range(n)]


def test_list_is_scoped_ordered_and_counts_unread(env):
    client, db, alice, bob, _ = env
    _seed(db, alice, 3)
    _seed(db, bob, 2)
    body = client.get(API).json()
    assert body["total"] == 3 and body["unread_count"] == 3
    assert [i["title"] for i in body["items"]] == ["T2", "T1", "T0"]
    assert "user_id" not in body["items"][0]


def test_list_unread_only_and_pagination(env):
    client, db, alice, *_ = env
    ns = _seed(db, alice, 3)
    client.post(f"{API}/{ns[0].id}/read")
    assert client.get(API, params={"unread_only": True}).json()["total"] == 2
    page = client.get(API, params={"limit": 1, "offset": 1}).json()
    assert len(page["items"]) == 1 and page["total"] == 3
    assert client.get(API, params={"limit": 0}).status_code == 422


def test_mark_read_and_idempotent(env):
    client, db, alice, *_ = env
    n = _seed(db, alice, 1)[0]
    r = client.post(f"{API}/{n.id}/read")
    assert r.status_code == 200 and r.json()["is_read"] is True
    assert client.post(f"{API}/{n.id}/read").status_code == 200


def test_mark_read_other_users_notification_is_404_and_untouched(env):
    client, db, alice, bob, _ = env
    theirs = _seed(db, bob, 1)[0]
    assert client.post(f"{API}/{theirs.id}/read").status_code == 404
    assert client.post(f"{API}/99999/read").status_code == 404
    db.expire_all()
    assert db.get(Notification, theirs.id).is_read is False


def test_read_all_only_touches_my_rows(env):
    client, db, alice, bob, _ = env
    _seed(db, alice, 2)
    theirs = _seed(db, bob, 1)[0]
    assert client.post(f"{API}/read-all").json() == {"updated": 2}
    assert client.get(API).json()["unread_count"] == 0
    db.expire_all()
    assert db.get(Notification, theirs.id).is_read is False


def test_preferences_defaults_update_and_isolation(env, smtp_on):
    client, db, alice, bob, current = env
    assert client.get(f"{API}/preferences").json() == {
        "email_enabled": True, "muted_email_types": [], "email_available": True,
    }
    r = client.put(f"{API}/preferences", json={"email_enabled": False, "muted_email_types": ["a", "a", "b"]})
    assert r.status_code == 200 and r.json()["muted_email_types"] == ["a", "b"]
    assert client.get(f"{API}/preferences").json()["email_enabled"] is False
    current["user"] = bob
    assert client.get(f"{API}/preferences").json()["email_enabled"] is True


def test_preferences_validation(env):
    client, *_ = env
    assert client.put(f"{API}/preferences", json={}).status_code == 422
    too_many = {"email_enabled": True, "muted_email_types": [str(i) for i in range(51)]}
    assert client.put(f"{API}/preferences", json=too_many).status_code == 422


def test_endpoints_require_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)
    assert client.get(API).status_code == 401
    assert client.post(f"{API}/read-all").status_code == 401
    assert client.get(f"{API}/preferences").status_code == 401
