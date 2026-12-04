"""Contracts C1, C5, C6, C7 must exist with the agreed signatures and be safe."""
import inspect

import pytest
from fastapi import HTTPException

from app.models.job import ApplicationStatus
from app.services import notification_service, pipeline_service


def test_notify_signature_is_frozen():
    # The first eight parameters are the agreed contract; later ones are optional additions.
    params = inspect.signature(notification_service.notify).parameters
    assert list(params)[:8] == [
        "db", "user_id", "type", "title", "message", "link", "application_id", "email",
    ]
    assert all(p.default is not inspect.Parameter.empty for p in list(params.values())[5:])


def test_pipeline_hook_signatures_are_frozen():
    assert list(inspect.signature(pipeline_service.on_assessment_evaluated).parameters) == ["db", "attempt"]
    assert list(inspect.signature(pipeline_service.on_interview_evaluated).parameters) == ["db", "session"]
    assert list(inspect.signature(pipeline_service.require_application_status).parameters) == [
        "db", "application_id", "candidate_id", "allowed",
    ]


def test_practice_interview_never_touches_the_pipeline():
    # No application_id: returns before using the database at all.
    session = type("S", (), {"application_id": None})()
    assert pipeline_service.on_interview_evaluated(None, session) is None


class _FakeQuery:
    def __init__(self, row):
        self._row = row

    def filter(self, *_args):
        return self

    def first(self):
        return self._row


class _FakeDb:
    def __init__(self, row):
        self._row = row

    def query(self, _model):
        return _FakeQuery(self._row)


class _Row:
    def __init__(self, status):
        self.status = status


def test_gate_returns_application_when_status_allowed():
    row = _Row(ApplicationStatus.SHORTLISTED)
    got = pipeline_service.require_application_status(
        _FakeDb(row), 1, 2, {ApplicationStatus.SHORTLISTED}
    )
    assert got is row


def test_gate_404_when_not_the_candidates_application():
    with pytest.raises(HTTPException) as exc:
        pipeline_service.require_application_status(
            _FakeDb(None), 1, 2, {ApplicationStatus.SHORTLISTED}
        )
    assert exc.value.status_code == 404


def test_gate_409_when_status_not_allowed():
    with pytest.raises(HTTPException) as exc:
        pipeline_service.require_application_status(
            _FakeDb(_Row(ApplicationStatus.APPLIED)), 1, 2, {ApplicationStatus.SHORTLISTED}
        )
    assert exc.value.status_code == 409
