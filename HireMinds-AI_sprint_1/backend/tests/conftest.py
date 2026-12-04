"""Test-wide defaults."""
import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def _v3_flag_off_unless_a_test_turns_it_on(monkeypatch):
    # The ats-v1 tests assert v1 version strings and weights. A developer's .env may switch the v3 pipeline
    # on for manual testing; that must not change what the suite checks. Tests of v3 call the scorer directly
    # or set the flag themselves with monkeypatch.
    monkeypatch.setattr(settings, "RESUME_AI_V3_ENABLED", False)
