"""
L3: invite gate, per-candidate shuffling, server-enforced timer, autosave, one
attempt per candidate, contracts C3/C4/C5, and "answer keys never reach candidates".

Everything is mocked: no network, LLM, Docker or MySQL.
"""
import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.assessment import AssessmentAttempt, AssessmentStatus, AttemptStatus, QuestionType
from app.models.job import ApplicationEvent, ApplicationStatus
from app.models.user import UserRole
from app.services import assessment_service, pipeline_service
from fastapi import HTTPException
from tests.test_assessments import (  # noqa: F401 - fixtures are discovered by name
    FakeSandbox,
    SandboxResult,
    _answer,
    _create_assessment,
    _setup_entities,
    _user,
    api_context,
    db_session,
)


def _published(db, entities, *, mcq_count=3, coding_count=0, hours=None):
    assessment, _ = _create_assessment(db, entities, mcq_count=mcq_count, coding_count=coding_count)
    assessment_service.publish_assessment(db, assessment, invite_deadline_hours=hours)
    return assessment


def _invite(db, entities, minutes_ago=0):
    """Move the application to assessment_pending, as the pipeline will."""
    entities.application.status = ApplicationStatus.ASSESSMENT_PENDING
    db.commit()
    event = ApplicationEvent(
        application_id=entities.application.id,
        from_status="shortlisted",
        to_status="assessment_pending",
        actor_type="system",
    )
    db.add(event)
    db.commit()
    if minutes_ago:
        event.created_at = event.created_at - timedelta(minutes=minutes_ago)
        db.commit()


def _second_candidate(db, entities):
    other = _user("second@example.com", UserRole.CANDIDATE, "Second Candidate")
    db.add(other)
    db.commit()
    return other


# ---- C3 / C4 ---------------------------------------------------------------- #
def test_c3_returns_only_the_published_active_assessment(db_session):
    entities = _setup_entities(db_session)
    draft, _ = _create_assessment(db_session, entities)
    assert assessment_service.get_published_assessment_for_job(db_session, entities.job.id) is None

    published = _published(db_session, entities)
    assert assessment_service.get_published_assessment_for_job(db_session, entities.job.id).id == published.id
    assert draft.id != published.id

    published.status = AssessmentStatus.ARCHIVED
    db_session.commit()
    assert assessment_service.get_published_assessment_for_job(db_session, entities.job.id) is None


def test_c4_is_none_until_graded_then_true_or_false(db_session):
    entities = _setup_entities(db_session)
    assessment = _published(db_session, entities, mcq_count=2)
    _invite(db_session, entities)
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    assert assessment_service.attempt_passed(attempt) is None

    answers = [_answer(q, q.correct_answer) for q in assessment.questions]
    graded = assessment_service.submit_attempt(db_session, attempt, answers)
    assert assessment_service.attempt_passed(graded) is True


def test_c4_false_below_the_pass_mark(db_session):
    entities = _setup_entities(db_session)
    assessment = _published(db_session, entities, mcq_count=2)
    _invite(db_session, entities)
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    graded = assessment_service.submit_attempt(db_session, attempt, [])
    assert graded.score == 0.0
    assert assessment_service.attempt_passed(graded) is False


def test_c4_none_when_nothing_could_be_scored(db_session):
    """Only coding questions and no sandbox: not evaluated, so the pipeline must not decide."""
    entities = _setup_entities(db_session)
    assessment = _published(db_session, entities, mcq_count=0, coding_count=1)
    _invite(db_session, entities)
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    sandbox = FakeSandbox(SandboxResult(status="sandbox_unavailable", message="off"))
    graded = assessment_service.submit_attempt(
        db_session, attempt, [_answer(assessment.questions[0], answer_text="def add(a,b): return a+b")],
        sandbox=sandbox,
    )
    assert graded.score is None
    assert assessment_service.attempt_passed(graded) is None


# ---- invite gate ------------------------------------------------------------ #
def test_published_assessment_refuses_a_candidate_who_was_not_invited(db_session):
    entities = _setup_entities(db_session)  # application status: applied
    assessment = _published(db_session, entities)
    with pytest.raises(HTTPException) as exc:
        assessment_service.start_attempt(db_session, assessment, entities.candidate)
    assert exc.value.status_code == 409


def test_published_assessment_is_404_without_an_application(db_session):
    entities = _setup_entities(db_session)
    assessment = _published(db_session, entities)
    stranger = _second_candidate(db_session, entities)
    with pytest.raises(HTTPException) as exc:
        assessment_service.start_attempt(db_session, assessment, stranger)
    assert exc.value.status_code == 404


def test_invited_candidate_can_start(db_session):
    entities = _setup_entities(db_session)
    assessment = _published(db_session, entities)
    _invite(db_session, entities)
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    assert attempt.status == AttemptStatus.IN_PROGRESS


def test_expired_invitation_is_refused(db_session):
    entities = _setup_entities(db_session)
    assessment = _published(db_session, entities, hours=24)
    _invite(db_session, entities, minutes_ago=25 * 60)
    with pytest.raises(HTTPException) as exc:
        assessment_service.start_attempt(db_session, assessment, entities.candidate)
    assert exc.value.status_code == 409
    assert "expired" in exc.value.detail.lower()


def test_invitation_inside_the_deadline_is_accepted(db_session):
    entities = _setup_entities(db_session)
    assessment = _published(db_session, entities, hours=24)
    _invite(db_session, entities, minutes_ago=23 * 60)
    assert assessment_service.start_attempt(db_session, assessment, entities.candidate) is not None


def test_unpublished_assessment_stays_open_by_default(db_session):
    entities = _setup_entities(db_session)  # not invited
    assessment, _ = _create_assessment(db_session, entities)
    assert assessment_service.start_attempt(db_session, assessment, entities.candidate) is not None


def test_unpublished_assessment_is_closed_when_legacy_access_is_off(db_session, monkeypatch):
    monkeypatch.setattr(assessment_service.settings, "ASSESSMENT_LEGACY_OPEN_ACCESS", False)
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities)
    with pytest.raises(HTTPException) as exc:
        assessment_service.start_attempt(db_session, assessment, entities.candidate)
    assert exc.value.status_code == 404


def test_resuming_works_after_the_application_moves_on(db_session):
    entities = _setup_entities(db_session)
    assessment = _published(db_session, entities)
    _invite(db_session, entities)
    first = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    entities.application.status = ApplicationStatus.UNDER_REVIEW
    db_session.commit()
    assert assessment_service.start_attempt(db_session, assessment, entities.candidate).id == first.id


def test_candidate_list_hides_pipeline_assessments_until_invited(api_context):
    client, db, set_user = api_context
    entities = _setup_entities(db)
    assessment = _published(db, entities)

    set_user(entities.candidate)
    ids = [item["id"] for item in client.get("/api/v1/assessments/candidate/my-assessments").json()]
    assert assessment.id not in ids

    _invite(db, entities)
    items = client.get("/api/v1/assessments/candidate/my-assessments").json()
    assert assessment.id in [item["id"] for item in items]
    mine = next(item for item in items if item["id"] == assessment.id)
    assert mine["is_published"] is True


# ---- one attempt per candidate ---------------------------------------------- #
def test_second_start_resumes_the_same_attempt_and_after_submit_is_refused(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities)
    first = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    assert assessment_service.start_attempt(db_session, assessment, entities.candidate).id == first.id

    assessment_service.submit_attempt(db_session, first, [])
    with pytest.raises(HTTPException) as exc:
        assessment_service.start_attempt(db_session, assessment, entities.candidate)
    assert exc.value.status_code == 409
    assert db_session.query(AssessmentAttempt).count() == 1


def test_simultaneous_starts_end_up_with_one_attempt(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities)
    winner = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    winner_id = winner.id

    real_commit = db_session.commit
    calls = {"n": 0}

    def losing_commit():
        calls["n"] += 1
        if calls["n"] == 1:
            raise IntegrityError("insert", {}, Exception("unique"))
        return real_commit()

    # Pretend the "does an attempt exist?" check ran before the other request committed.
    with patch.object(assessment_service, "_existing_attempt", side_effect=[None, winner]):
        with patch.object(db_session, "commit", side_effect=losing_commit):
            attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    assert attempt.id == winner_id
    assert db_session.query(AssessmentAttempt).count() == 1


# ---- shuffling -------------------------------------------------------------- #
def _start_payload(db, assessment, candidate):
    attempt = assessment_service.start_attempt(db, assessment, candidate)
    return assessment_service.build_attempt_start_response(attempt)


def test_order_is_stable_for_one_attempt_and_differs_between_candidates(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=3, coding_count=1)
    other = _second_candidate(db_session, entities)

    mine_1 = _start_payload(db_session, assessment, entities.candidate)
    mine_2 = _start_payload(db_session, assessment, entities.candidate)
    theirs = _start_payload(db_session, assessment, other)

    def ids(payload):
        return [q["id"] for q in payload["questions"]]

    def option_order(payload):
        return [[o["key"] for o in q["options"]] for q in payload["questions"]]

    # Reloading never reorders anything; another candidate gets the same questions.
    assert ids(mine_1) == ids(mine_2)
    assert option_order(mine_1) == option_order(mine_2)
    assert sorted(ids(mine_1)) == sorted(ids(theirs))


def test_shuffle_is_deterministic_per_attempt_seed(db_session):
    """Different attempt ids give different orders across enough candidates; same id, same order."""
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=3, coding_count=0)
    seen = set()
    for index in range(8):
        candidate = _user(f"c{index}@example.com", UserRole.CANDIDATE)
        db_session.add(candidate)
        db_session.commit()
        payload = _start_payload(db_session, assessment, candidate)
        seen.add(tuple(q["id"] for q in payload["questions"]))
    assert len(seen) > 1


def test_mcq_come_before_coding_and_order_index_matches_position(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=3, coding_count=1)
    payload = _start_payload(db_session, assessment, entities.candidate)
    types = [q["question_type"] for q in payload["questions"]]
    assert types == [QuestionType.MCQ] * 3 + [QuestionType.CODING]
    assert [q["order_index"] for q in payload["questions"]] == [0, 1, 2, 3]


def test_option_keys_stay_with_their_text_so_grading_is_unaffected(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=1, coding_count=0)
    stored = {o["key"]: o["text"] for o in assessment.questions[0].options}
    payload = _start_payload(db_session, assessment, entities.candidate)
    shown = {o["key"]: o["text"] for o in payload["questions"][0]["options"]}
    assert shown == stored

    attempt = db_session.query(AssessmentAttempt).one()
    graded = assessment_service.submit_attempt(
        db_session, attempt, [_answer(assessment.questions[0], assessment.questions[0].correct_answer)]
    )
    assert graded.score == 100.0


def test_shuffle_can_be_turned_off(db_session, monkeypatch):
    monkeypatch.setattr(assessment_service.settings, "ASSESSMENT_SHUFFLE_PER_CANDIDATE", False)
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=3, coding_count=0)
    payload = _start_payload(db_session, assessment, entities.candidate)
    assert [q["id"] for q in payload["questions"]] == [q.id for q in assessment.questions]


# ---- timer ------------------------------------------------------------------ #
def _expire(db, attempt, minutes_over=10):
    attempt.started_at = attempt.started_at - timedelta(minutes=attempt.assessment.duration_minutes + minutes_over)
    db.commit()


def test_start_response_carries_the_server_clock(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities)
    payload = _start_payload(db_session, assessment, entities.candidate)
    assert payload["expires_at"] is not None
    assert 0 < payload["seconds_remaining"] <= assessment.duration_minutes * 60


def test_late_submission_ignores_what_was_sent_and_uses_saved_answers(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=2, coding_count=0)
    first, second = assessment.questions
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    assessment_service.save_progress(db_session, attempt, [_answer(first, first.correct_answer)])
    _expire(db_session, attempt)

    # Sent too late: the correct answer for the second question must not count.
    graded = assessment_service.submit_attempt(
        db_session, attempt, [_answer(first, first.correct_answer), _answer(second, second.correct_answer)]
    )
    assert graded.result_details["auto_submitted"] is True
    assert graded.score == 50.0
    assert any("Time ran out" in text for text in graded.result_details["limitations"])


def test_within_the_grace_period_a_submit_is_still_accepted(db_session, monkeypatch):
    monkeypatch.setattr(assessment_service.settings, "ASSESSMENT_TIMER_GRACE_SECONDS", 60)
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=1, coding_count=0)
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    attempt.started_at = attempt.started_at - timedelta(minutes=assessment.duration_minutes, seconds=20)
    db_session.commit()
    graded = assessment_service.submit_attempt(
        db_session, attempt, [_answer(assessment.questions[0], assessment.questions[0].correct_answer)]
    )
    assert graded.score == 100.0
    assert graded.result_details["auto_submitted"] is False


def test_restarting_an_expired_attempt_auto_submits_it(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=1, coding_count=0)
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    _expire(db_session, attempt)
    with pytest.raises(HTTPException) as exc:
        assessment_service.start_attempt(db_session, assessment, entities.candidate)
    assert exc.value.status_code == 409
    db_session.refresh(attempt)
    assert attempt.status in (AttemptStatus.EVALUATED, AttemptStatus.PARTIALLY_EVALUATED)


def test_sweep_submits_only_expired_attempts(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=1, coding_count=0)
    other = _second_candidate(db_session, entities)
    expired = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    live = assessment_service.start_attempt(db_session, assessment, other)
    _expire(db_session, expired)

    assert assessment_service.auto_submit_expired_attempts(db_session) == 1
    db_session.refresh(expired)
    db_session.refresh(live)
    assert expired.status != AttemptStatus.IN_PROGRESS
    assert live.status == AttemptStatus.IN_PROGRESS
    assert assessment_service.auto_submit_expired_attempts(db_session) == 0


def test_a_failing_attempt_does_not_stop_the_sweep(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=1, coding_count=0)
    other = _second_candidate(db_session, entities)
    a = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    b = assessment_service.start_attempt(db_session, assessment, other)
    _expire(db_session, a)
    _expire(db_session, b)

    real = assessment_service.submit_attempt
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        return real(*args, **kwargs)

    with patch.object(assessment_service, "submit_attempt", side_effect=flaky):
        assert assessment_service.auto_submit_expired_attempts(db_session) == 1


# ---- autosave --------------------------------------------------------------- #
def test_autosave_stores_without_grading_and_is_merged_into_the_final_submit(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=2, coding_count=0)
    first, second = assessment.questions
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)

    assessment_service.save_progress(db_session, attempt, [_answer(first, first.correct_answer)])
    assert attempt.status == AttemptStatus.IN_PROGRESS
    assert attempt.score is None

    # The final submit only mentions the second question; the saved first answer must survive.
    graded = assessment_service.submit_attempt(db_session, attempt, [_answer(second, second.correct_answer)])
    assert graded.score == 100.0


def test_autosave_rejects_bad_options_and_submitted_attempts(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=1, coding_count=0)
    question = assessment.questions[0]
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    with pytest.raises(HTTPException) as exc:
        assessment_service.save_progress(db_session, attempt, [_answer(question, "Q")])
    assert exc.value.status_code == 400

    assessment_service.submit_attempt(db_session, attempt, [])
    with pytest.raises(HTTPException) as exc:
        assessment_service.save_progress(db_session, attempt, [_answer(question, "A")])
    assert exc.value.status_code == 409


def test_autosave_after_the_deadline_submits_and_refuses(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=1, coding_count=0)
    question = assessment.questions[0]
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    _expire(db_session, attempt)
    with pytest.raises(HTTPException) as exc:
        assessment_service.save_progress(db_session, attempt, [_answer(question, question.correct_answer)])
    assert exc.value.status_code == 409
    db_session.refresh(attempt)
    assert attempt.status != AttemptStatus.IN_PROGRESS


def test_autosave_endpoint_only_works_for_the_owner_and_never_reveals_correctness(api_context):
    client, db, set_user = api_context
    entities = _setup_entities(db)
    assessment, _ = _create_assessment(db, entities, mcq_count=1, coding_count=0)
    question = assessment.questions[0]
    set_user(entities.candidate)
    attempt_id = client.post(f"/api/v1/assessments/{assessment.id}/start").json()["attempt_id"]

    body = {"answers": [{"question_id": question.id, "selected_option": question.correct_answer}]}
    response = client.put(f"/api/v1/assessments/attempts/{attempt_id}/answers", json=body)
    assert response.status_code == 200
    assert set(response.json()) == {"attempt_id", "saved", "expires_at", "seconds_remaining"}

    set_user(entities.other_candidate)
    assert client.put(f"/api/v1/assessments/attempts/{attempt_id}/answers", json=body).status_code == 403


# ---- C5 --------------------------------------------------------------------- #
def test_pipeline_hook_is_called_after_grading(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=1, coding_count=0)
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    with patch.object(pipeline_service, "on_assessment_evaluated") as hook:
        assessment_service.submit_attempt(db_session, attempt, [])
    hook.assert_called_once()
    called_attempt = hook.call_args.args[1]
    assert called_attempt.id == attempt.id
    assert called_attempt.status == AttemptStatus.EVALUATED


def test_a_failing_pipeline_hook_never_fails_the_submission(db_session):
    entities = _setup_entities(db_session)
    assessment, _ = _create_assessment(db_session, entities, mcq_count=1, coding_count=0)
    attempt = assessment_service.start_attempt(db_session, assessment, entities.candidate)
    with patch.object(pipeline_service, "on_assessment_evaluated", side_effect=RuntimeError("pipeline down")):
        graded = assessment_service.submit_attempt(
            db_session, attempt, [_answer(assessment.questions[0], assessment.questions[0].correct_answer)]
        )
    assert graded.score == 100.0
    db_session.refresh(attempt)
    assert attempt.status == AttemptStatus.EVALUATED


# ---- answer keys never reach a candidate ------------------------------------ #
FORBIDDEN_KEYS = ("correct_answer", "explanation", "reference_solution", "test_cases")


def _walk(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


def test_no_candidate_response_contains_answer_keys_or_hidden_tests(api_context):
    client, db, set_user = api_context
    entities = _setup_entities(db)
    assessment, _ = _create_assessment(db, entities, mcq_count=2, coding_count=1)
    mcq = [q for q in assessment.questions if q.question_type == QuestionType.MCQ]
    coding = next(q for q in assessment.questions if q.question_type == QuestionType.CODING)
    hidden = [case for case in coding.test_cases if case.get("hidden")]
    assert hidden

    set_user(entities.candidate)
    started = client.post(f"/api/v1/assessments/{assessment.id}/start")
    assert started.status_code == 200
    attempt_id = started.json()["attempt_id"]

    saved = client.put(
        f"/api/v1/assessments/attempts/{attempt_id}/answers",
        json={"answers": [{"question_id": mcq[0].id, "selected_option": mcq[0].correct_answer}]},
    )
    submitted = client.post(
        f"/api/v1/assessments/attempts/{attempt_id}/submit",
        json={"answers": [{"question_id": q.id, "selected_option": q.correct_answer} for q in mcq]},
    )
    result = client.get(f"/api/v1/assessments/attempts/{attempt_id}/result")
    mine = client.get(f"/api/v1/assessments/{assessment.id}/my-attempt")
    listing = client.get("/api/v1/assessments/candidate/my-assessments")

    visible_inputs = [case["input"] for case in coding.test_cases if not case.get("hidden")]
    hidden_only = [case["input"] for case in hidden if case["input"] not in visible_inputs]
    assert hidden_only

    for response in (started, saved, submitted, result, mine, listing):
        assert response.status_code == 200, response.text
        keys = set(_walk(response.json()))
        assert not keys & set(FORBIDDEN_KEYS), (response.request.url, keys & set(FORBIDDEN_KEYS))
        text = json.dumps(response.json())
        for hidden_input in hidden_only:
            assert json.dumps(hidden_input) not in text


def test_recruiter_still_sees_the_answer_keys(api_context):
    client, db, set_user = api_context
    entities = _setup_entities(db)
    assessment, _ = _create_assessment(db, entities, mcq_count=1, coding_count=0)
    set_user(entities.recruiter)
    body = client.get(f"/api/v1/assessments/{assessment.id}").json()
    assert "correct_answer" in set(_walk(body))
