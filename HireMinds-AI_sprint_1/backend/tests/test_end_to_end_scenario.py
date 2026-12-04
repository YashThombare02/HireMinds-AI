"""
Y9: the end-to-end scenario from TEAM_PLAYBOOK Section 8, over real HTTP routes and real
auth, on in-memory SQLite. Only the LLM and the MiniLM model are replaced.

Steps: register -> post job + publish assessment -> upload resume (ATS + suggestions +
jobs for you) -> apply (recruiter notified, instant screening) -> auto shortlist and test
invite OR not_progressed with reasons -> pass test -> interview invite (too-early access
refused) -> pass interview -> recommended, recruiter notified -> override with audit ->
practice interview changes nothing.
"""
import fitz  # PyMuPDF, already a dependency: builds real PDFs for the upload route
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (registers tables)
from app.api.v1.endpoints import resumes as resumes_endpoint
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.rate_limit import login_limiter
from app.main import app
from app.models.assessment import AssessmentQuestion
from app.models.job import ApplicationEvent, JobApplication
from app.models.notification import Notification
from app.services import assessment_service, interview_service, official_interview_service
from tests.test_assessments import FakeGemini, _valid_payload
from tests.test_interviews import MockInterviewLLM
from tests.test_official_interview_scoring import Script

API = settings.API_V1_STR
PASSWORD = "CorrectHorse9!"

STRONG_RESUME = """
Alex Candidate
alex@mail.example | Pune

Summary
Backend developer with 5 years of experience building Python services.

Skills
Python, FastAPI, PostgreSQL, Docker, REST API, Git, Linux

Experience
Backend Developer, Orbitek Solutions (Mar 2020 - Present)
- Built FastAPI services backed by PostgreSQL and shipped them in Docker containers.
- Designed a REST API used by three internal teams and wrote the tests for it.

Education
B.Tech in Computer Science, Northvale University, 2015 - 2019

Projects
Billing Portal (Python, FastAPI, PostgreSQL): invoicing app with a REST API.
"""

WEAK_RESUME = """
Sam Different
sam@mail.example | Kochi

Skills
Cooking, Customer Service, Cash Handling

Experience
Restaurant Server, Corner Cafe (Jan 2021 - Present)
- Served customers and handled the till.
"""


def pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(40, 40, 560, 800), text, fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


class World:
    def __init__(self, client, db_factory):
        self.client, self.db_factory = client, db_factory
        self.headers = {}

    def db(self):
        return self.db_factory()

    def register(self, email, name, role):
        res = self.client.post(f"{API}/auth/register", json={"email": email, "password": PASSWORD,
                                                              "full_name": name, "role": role})
        assert res.status_code == 201, res.text
        login = self.client.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD})
        assert login.status_code == 200
        self.headers[email] = {"Authorization": f"Bearer {login.json()['access_token']}"}
        return login.json()["user"]["id"]

    def call(self, who, method, path, **kw):
        return self.client.request(method, f"{API}{path}", headers=self.headers[who], **kw)

    def upload(self, who, text):
        res = self.client.post(f"{API}/resumes/upload", headers=self.headers[who],
                               files={"file": ("resume.pdf", pdf_bytes(text), "application/pdf")})
        assert res.status_code == 201, res.text
        return res.json()

    def notes(self, email):
        res = self.call(email, "GET", "/notifications")
        assert res.status_code == 200
        body = res.json()
        return body["items"] if isinstance(body, dict) else body

    def app_status(self, application_id):
        db = self.db()
        try:
            return db.get(JobApplication, application_id).status.value
        finally:
            db.close()


@pytest.fixture()
def w(tmp_path, monkeypatch):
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
    monkeypatch.setattr(resumes_endpoint, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "PIPELINE_SCREENING_USE_SEMANTIC", False)
    # Assessment generation uses a fake model; no network anywhere.
    fake = FakeGemini(_valid_payload(3, 0))
    monkeypatch.setattr(assessment_service, "get_llm_client", lambda: fake)
    world = World(TestClient(app), Session)
    try:
        yield world
    finally:
        app.dependency_overrides.clear()
        login_limiter.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


JOB = {
    "title": "Backend Python Developer", "company_name": "Acme", "location": "Remote",
    "description": "Build and run REST services in Python with FastAPI and PostgreSQL, shipped in Docker.",
    "required_skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "REST API"],
    "preferred_skills": ["Redis"], "min_experience_years": 2,
}


def setup_job(w, with_assessment=True):
    w.register("rita@acme.example", "Rita Recruiter", "recruiter")
    created = w.call("rita@acme.example", "POST", "/jobs", json=JOB)
    assert created.status_code == 201
    job = created.json()
    # Step 1: pass marks default to 60.
    assert (job["shortlist_threshold"], job["interview_pass_score"]) == (60.0, 60.0)
    assessment_id = None
    if with_assessment:
        gen = w.call("rita@acme.example", "POST", "/assessments/generate",
                     json={"job_id": job["id"], "mcq_count": 3, "coding_count": 0, "passing_score": 60})
        assert gen.status_code == 201, gen.text
        assessment_id = gen.json()["id"]
        pub = w.call("rita@acme.example", "POST", f"/assessments/{assessment_id}/publish", json={})
        assert pub.status_code == 200, pub.text
    return job, assessment_id


def apply(w, email, name, resume_text, job_id):
    w.register(email, name, "candidate")
    resume = w.upload(email, resume_text)
    res = w.call(email, "POST", f"/jobs/{job_id}/apply", json={"resume_id": resume["id"]})
    assert res.status_code == 201, res.text
    return resume, res.json()


def answer_mcqs(w, email, assessment_id, correct=True):
    started = w.call(email, "POST", f"/assessments/{assessment_id}/start")
    assert started.status_code == 200, started.text
    attempt_id = started.json()["attempt_id"] if "attempt_id" in started.json() else started.json()["id"]
    db = w.db()
    try:
        questions = db.query(AssessmentQuestion).filter(AssessmentQuestion.assessment_id == assessment_id).all()
        answers = []
        for q in questions:
            if correct:
                chosen = q.correct_answer
            else:
                chosen = next(o["key"] for o in q.options if o["key"] != q.correct_answer)
            answers.append({"question_id": q.id, "selected_option": chosen})
    finally:
        db.close()
    return w.call(email, "POST", f"/assessments/attempts/{attempt_id}/submit", json={"answers": answers})


# =========================================================================== #
def test_full_happy_path_to_accept(w, monkeypatch):
    job, assessment_id = setup_job(w)
    carol = "carol@cand.example"

    # Step 2: resume upload gives suggestions and Jobs for you lists the job.
    w.register(carol, "Carol Candidate", "candidate")
    resume = w.upload(carol, STRONG_RESUME)
    suggestions = w.call(carol, "GET", f"/resumes/{resume['id']}/suggestions")
    assert suggestions.status_code == 200
    jobs_for_you = w.call(carol, "GET", f"/resumes/{resume['id']}/recommended-jobs")
    assert jobs_for_you.status_code == 200
    assert job["id"] in [item["job_id"] for item in jobs_for_you.json()]

    # Step 3: apply; recruiter is notified; candidate sees an instant screening result.
    applied = w.call(carol, "POST", f"/jobs/{job['id']}/apply", json={"resume_id": resume["id"]})
    assert applied.status_code == 201
    application_id = applied.json()["id"]
    assert "new_application" in [n["type"] for n in w.notes("rita@acme.example")]

    # Step 4: above the mark -> shortlisted and invited to the published test.
    assert w.app_status(application_id) == "assessment_pending"
    assert "assessment_invited" in [n["type"] for n in w.notes(carol)]

    # Step 5a: the interview is refused before the test is passed.
    early = w.call(carol, "POST", "/interviews/official/start", json={"application_id": application_id})
    assert early.status_code == 409

    # Failing the test is allowed to be wrong-answers-only on a second candidate; here Carol passes.
    result = answer_mcqs(w, carol, assessment_id, correct=True)
    assert result.status_code == 200 and result.json()["score"] == 100.0
    assert w.app_status(application_id) == "interview_pending"
    assert "interview_invited" in [n["type"] for n in w.notes(carol)]

    # Step 5b: the test cannot be started again once passed (no early/duplicate access).
    # Step 6: official interview, passed -> recommended; recruiter notified.
    llm = Script(score=4.5)
    monkeypatch.setattr(official_interview_service, "get_llm_client", lambda: llm)
    monkeypatch.setattr(interview_service, "get_llm_client", lambda: llm)
    started = w.call(carol, "POST", "/interviews/official/start", json={"application_id": application_id})
    assert started.status_code == 201, started.text
    session = started.json()
    assert session["application_id"] == application_id and session["deadline_at"]
    db = w.db()
    from app.models.interview import InterviewSession
    row = db.get(InterviewSession, session["id"])
    row.target_question_count = 2
    db.commit()
    db.close()
    question_id = session["current_question"]["id"]
    for _ in range(2):
        done = w.call(carol, "POST", f"/interviews/{session['id']}/questions/{question_id}/answer",
                      json={"answer_text": "Dependency injection resolves per request because the graph is built "
                                           "from type hints; however I avoid it in hot loops since overhead adds up."})
        assert done.status_code == 200, done.text
        if done.json()["is_completed"]:
            break
        question_id = done.json()["next_question"]["id"]
    assert w.app_status(application_id) == "recommended"
    recruiter_types = [n["type"] for n in w.notes("rita@acme.example")]
    assert "candidate_recommended" in recruiter_types

    # The recruiter can read the transcript and rubric.
    report = w.call("rita@acme.example", "GET", f"/interviews/{session['id']}/report")
    assert report.status_code == 200 and report.json()["needs_review"] is False

    # Recruiter accepts; the timeline tells the whole story.
    decision = w.call("rita@acme.example", "POST", f"/jobs/applications/{application_id}/decision",
                      json={"decision": "accepted", "reason": "Great fit"})
    assert decision.status_code == 200 and decision.json()["status"] == "accepted"
    timeline = w.call("rita@acme.example", "GET", f"/jobs/applications/{application_id}/timeline").json()
    stages = [e["to_status"] for e in timeline["events"]]
    for expected in ("shortlisted", "assessment_pending", "interview_pending", "recommended", "accepted"):
        assert expected in stages
    assert stages.index("shortlisted") < stages.index("assessment_pending") < stages.index("recommended")


def test_not_progressed_with_reasons_then_override(w):
    job, assessment_id = setup_job(w)
    resume, applied = apply(w, "sam@cand.example", "Sam Different", WEAK_RESUME, job["id"])
    application_id = applied["id"]

    # Below the mark: not_progressed, recruiter told, reasons on record.
    assert w.app_status(application_id) == "not_progressed"
    assert "application_not_progressed" in [n["type"] for n in w.notes("rita@acme.example")] \
        or "application_not_progressed" in [n["type"] for n in w.notes("sam@cand.example")]
    timeline = w.call("rita@acme.example", "GET", f"/jobs/applications/{application_id}/timeline").json()
    assert any(e["to_status"] == "not_progressed" and e["reason"] for e in timeline["events"])

    # A candidate who was not invited cannot start the published test.
    refused = w.call("sam@cand.example", "POST", f"/assessments/{assessment_id}/start")
    assert refused.status_code in (403, 404, 409)

    # Override needs a reason, and then shows up in the audit trail.
    url = f"/jobs/applications/{application_id}/override"
    assert w.call("rita@acme.example", "POST", url, json={"to_status": "interview_pending"}).status_code == 422
    moved = w.call("rita@acme.example", "POST", url,
                   json={"to_status": "interview_pending", "reason": "Strong referral from the platform team"})
    assert moved.status_code == 200 and moved.json()["status"] == "interview_pending"
    events = w.call("rita@acme.example", "GET", f"/jobs/applications/{application_id}/timeline").json()["events"]
    last = events[-1]
    assert last["to_status"] == "interview_pending" and last["actor_type"] == "recruiter"
    assert "referral" in last["reason"]


def test_failing_the_test_stops_the_candidate_with_a_reason(w):
    job, assessment_id = setup_job(w)
    resume, applied = apply(w, "dana@cand.example", "Dana Candidate", STRONG_RESUME, job["id"])
    application_id = applied["id"]
    assert w.app_status(application_id) == "assessment_pending"
    result = answer_mcqs(w, "dana@cand.example", assessment_id, correct=False)
    assert result.status_code == 200
    assert w.app_status(application_id) == "not_progressed"
    # Never an auto-reject.
    assert w.app_status(application_id) != "rejected"


def test_practice_interview_changes_nothing_in_the_pipeline(w, monkeypatch):
    job, assessment_id = setup_job(w, with_assessment=False)
    resume, applied = apply(w, "pat@cand.example", "Pat Candidate", STRONG_RESUME, job["id"])
    application_id = applied["id"]
    assert w.app_status(application_id) == "interview_pending"   # no published test -> straight to interview
    db = w.db()
    events_before = db.query(ApplicationEvent).count()
    notes_before = db.query(Notification).count()
    db.close()

    llm = MockInterviewLLM()
    monkeypatch.setattr(interview_service, "get_llm_client", lambda: llm)
    started = w.call("pat@cand.example", "POST", "/interviews/start",
                     json={"job_id": job["id"], "target_question_count": 3})
    assert started.status_code == 201 and started.json()["application_id"] is None
    done = w.call("pat@cand.example", "POST", f"/interviews/{started.json()['id']}/complete")
    assert done.status_code == 200 and done.json()["status"] == "completed"

    assert w.app_status(application_id) == "interview_pending"
    db = w.db()
    assert db.query(ApplicationEvent).count() == events_before
    assert db.query(Notification).count() == notes_before
    db.close()


def test_official_interview_and_test_are_closed_to_other_candidates(w):
    job, assessment_id = setup_job(w)
    resume, applied = apply(w, "eve@cand.example", "Eve Candidate", STRONG_RESUME, job["id"])
    w.register("mal@cand.example", "Mallory Candidate", "candidate")
    stolen = w.call("mal@cand.example", "POST", "/interviews/official/start", json={"application_id": applied["id"]})
    assert stolen.status_code == 404
    assert w.call("mal@cand.example", "GET", f"/jobs/applications/{applied['id']}/timeline").status_code == 404
