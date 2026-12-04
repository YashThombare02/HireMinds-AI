"""Y7: auth hardening. SQLite via StaticPool, real token checks (get_current_user is NOT overridden)."""
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (registers tables)
from app.core.config import Settings, settings
from app.core.database import Base, get_db
from app.core.rate_limit import SlidingWindowLimiter, login_limiter, reset_limiter
from app.core.security import (
    create_access_token,
    create_password_reset_token,
    create_refresh_token,
    decode_access_token,
    get_password_hash,
)
from app.main import app
from app.models.notification import Notification, NotificationPreference
from app.models.user import User, UserRole
from app.services import notification_service

API = settings.API_V1_STR
PASSWORD = "CorrectHorse9!"


@pytest.fixture()
def ctx():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    login_limiter.clear()
    reset_limiter.clear()
    db = Session()
    user = User(email="cara@example.com", hashed_password=get_password_hash(PASSWORD),
                full_name="Cara Candidate", role=UserRole.CANDIDATE, is_active=True, is_verified=False)
    db.add(user)
    db.commit()
    try:
        yield TestClient(app), db, user
    finally:
        app.dependency_overrides.clear()
        login_limiter.clear()
        reset_limiter.clear()
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def login(client, password=PASSWORD, email="cara@example.com"):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


# ---- startup checks -------------------------------------------------------------------
def test_production_refuses_the_default_secret_key():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(ENVIRONMENT="production")


def test_production_refuses_a_short_secret_key():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(ENVIRONMENT="production", SECRET_KEY="short")


def test_production_accepts_a_real_secret_key():
    assert Settings(ENVIRONMENT="production", SECRET_KEY="x" * 40).ENVIRONMENT == "production"


@pytest.mark.parametrize("env", ["development", "local", "test", "Development"])
def test_development_environments_keep_the_default(env):
    Settings(ENVIRONMENT=env)


def test_wildcard_cors_origin_is_refused():
    with pytest.raises(ValidationError, match="explicit origins"):
        Settings(BACKEND_CORS_ORIGINS=["*"])


# ---- CORS -----------------------------------------------------------------------------
def preflight(client, origin):
    return client.options(f"{API}/auth/login", headers={
        "Origin": origin, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type"})


def test_cors_allows_configured_origin_and_rejects_others(ctx):
    client, _, _ = ctx
    ok = preflight(client, "http://localhost:5173")
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert ok.headers.get("access-control-allow-credentials") == "true"
    evil = preflight(client, "https://evil.example.com")
    assert "access-control-allow-origin" not in evil.headers


# ---- login and tokens -----------------------------------------------------------------
def test_login_keeps_its_shape_and_adds_a_refresh_token(ctx):
    client, _, user = ctx
    res = login(client)
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer" and body["expires_in"] == settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    assert body["user"]["email"] == "cara@example.com" and body["access_token"]
    assert body["refresh_token"] and body["refresh_expires_in"] == settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200


def test_register_still_returns_the_same_shape(ctx):
    client, _, _ = ctx
    res = client.post(f"{API}/auth/register", json={"email": "new@example.com", "password": PASSWORD,
                                                     "full_name": "New Person", "role": "candidate"})
    assert res.status_code == 201 and "hashed_password" not in res.json()


def test_refresh_and_reset_tokens_are_not_access_tokens(ctx):
    client, _, user = ctx
    for token in (create_refresh_token(user), create_password_reset_token(user)):
        assert decode_access_token(token) is None
        assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_tokens_issued_before_the_type_claim_still_work(ctx):
    client, _, user = ctx
    assert decode_access_token(create_access_token(user.email, "candidate", user.id))["user_id"] == user.id


def test_refresh_issues_new_tokens(ctx):
    client, _, user = ctx
    refresh = login(client).json()["refresh_token"]
    res = client.post(f"{API}/auth/refresh", json={"refresh_token": refresh})
    assert res.status_code == 200
    body = res.json()
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"}).status_code == 200
    assert body["refresh_token"]


def test_refresh_rejects_access_tokens_garbage_and_inactive_users(ctx):
    client, db, user = ctx
    access = login(client).json()["access_token"]
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": access}).status_code == 401
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": "not-a-token-at-all"}).status_code == 401
    refresh = create_refresh_token(user)
    user.is_active = False
    db.commit()
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": refresh}).status_code == 403


# ---- rate limit -----------------------------------------------------------------------
def test_five_failures_lock_that_client_and_email(ctx):
    client, _, _ = ctx
    for _ in range(settings.LOGIN_RATE_LIMIT_ATTEMPTS):
        assert login(client, "wrong-password").status_code == 401
    blocked = login(client, "wrong-password")
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0
    assert login(client).status_code == 429  # even the right password waits


def test_other_emails_are_not_locked_by_one_email(ctx):
    client, _, _ = ctx
    for _ in range(settings.LOGIN_RATE_LIMIT_ATTEMPTS):
        login(client, "wrong-password")
    assert login(client, "x", email="someone.else@example.com").status_code == 401


def test_unknown_emails_count_so_accounts_are_not_revealed(ctx):
    client, _, _ = ctx
    for _ in range(settings.LOGIN_RATE_LIMIT_ATTEMPTS):
        assert login(client, "x", email="ghost@example.com").status_code == 401
    assert login(client, "x", email="ghost@example.com").status_code == 429


def test_success_clears_the_failure_count(ctx):
    client, _, _ = ctx
    for _ in range(settings.LOGIN_RATE_LIMIT_ATTEMPTS - 1):
        login(client, "wrong-password")
    assert login(client).status_code == 200
    for _ in range(settings.LOGIN_RATE_LIMIT_ATTEMPTS):
        assert login(client, "wrong-password").status_code == 401


def test_one_ip_spraying_many_emails_is_stopped(ctx):
    client, _, _ = ctx
    cap = settings.LOGIN_RATE_LIMIT_ATTEMPTS * 4
    for i in range(cap):
        assert login(client, "x", email=f"user{i}@example.com").status_code == 401
    assert login(client, "x", email="fresh@example.com").status_code == 429


def test_limiter_window_expires():
    now = [0.0]
    limiter = SlidingWindowLimiter(clock=lambda: now[0])
    for _ in range(3):
        limiter.record("k", 60)
    assert limiter.retry_after("k", 3, 60) > 0
    now[0] = 61
    assert limiter.retry_after("k", 3, 60) == 0


# ---- password reset -------------------------------------------------------------------
def test_reset_request_answers_identically_for_known_and_unknown_emails(ctx):
    client, db, user = ctx
    known = client.post(f"{API}/auth/password-reset/request", json={"email": "cara@example.com"})
    unknown = client.post(f"{API}/auth/password-reset/request", json={"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    rows = db.query(Notification).filter(Notification.type == "password_reset").all()
    assert len(rows) == 1 and rows[0].user_id == user.id
    assert rows[0].link.startswith("/reset-password?token=")


def test_reset_flow_changes_the_password_once(ctx):
    client, db, user = ctx
    old_refresh = login(client).json()["refresh_token"]
    token = create_password_reset_token(user)
    done = client.post(f"{API}/auth/password-reset/confirm", json={"token": token, "new_password": "BrandNewPass1!"})
    assert done.status_code == 200
    login_limiter.clear()
    assert login(client).status_code == 401                      # old password is gone
    assert login(client, "BrandNewPass1!").status_code == 200    # new one works
    again = client.post(f"{API}/auth/password-reset/confirm", json={"token": token, "new_password": "AnotherPass22!"})
    assert again.status_code == 400                              # single use
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401  # revoked


def test_reset_confirm_rejects_bad_tokens_and_weak_passwords(ctx):
    client, _, user = ctx
    url = f"{API}/auth/password-reset/confirm"
    assert client.post(url, json={"token": "garbage-token-value", "new_password": "BrandNewPass1!"}).status_code == 400
    assert client.post(url, json={"token": login(client).json()["access_token"],
                                  "new_password": "BrandNewPass1!"}).status_code == 400
    assert client.post(url, json={"token": create_password_reset_token(user), "new_password": "short"}).status_code == 422


def test_reset_requests_are_rate_limited(ctx):
    client, _, _ = ctx
    for _ in range(settings.PASSWORD_RESET_RATE_LIMIT_ATTEMPTS):
        assert client.post(f"{API}/auth/password-reset/request", json={"email": "cara@example.com"}).status_code == 200
    assert client.post(f"{API}/auth/password-reset/request", json={"email": "cara@example.com"}).status_code == 429


def test_muted_email_preference_cannot_block_a_reset_email(ctx):
    _, db, user = ctx
    db.add(NotificationPreference(user_id=user.id, email_enabled=False, muted_email_types=["password_reset"]))
    db.commit()
    assert notification_service._wants_email(db, user.id, "password_reset") is True
    assert notification_service._wants_email(db, user.id, "application_moved") is False
