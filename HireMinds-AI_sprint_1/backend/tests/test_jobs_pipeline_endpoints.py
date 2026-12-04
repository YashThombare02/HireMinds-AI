"""Y6: pipeline settings on jobs, applicant skill filters, timeline, 404 owner scoping (SQLite, no MySQL)."""
from app.models.job import ApplicationEvent, ApplicationStatus as S, Job, JobApplication
from app.models.resume import Resume
from app.models.user import UserRole
from app.services import applicant_filter_service as svc
from tests.test_assessments import _setup_entities, _user, api_context, db_session  # noqa: F401

JOB = {
    "title": "Platform Engineer", "company_name": "Acme", "description": "Build the platform services.",
    "required_skills": ["Python"], "preferred_skills": [],
}


def add_applicant(db, job, email, skills, reviewed=None):
    user = _user(email, UserRole.CANDIDATE, email.split("@")[0])
    db.add(user)
    db.commit()
    resume = Resume(user_id=user.id, filename="r.pdf", file_path="/tmp/r.pdf", file_size=1,
                    content_hash=email, raw_text="x", extracted_skills=skills, extracted_education=[],
                    extracted_experience={}, extracted_projects=[])
    if reviewed is not None:
        resume.is_reviewed_by_candidate = True
        resume.candidate_corrected_data = {"skills": reviewed}
    db.add(resume)
    db.commit()
    application = JobApplication(job_id=job.id, candidate_id=user.id, resume_id=resume.id)
    db.add(application)
    db.commit()
    return application


# ---- pipeline settings --------------------------------------------------------------
def test_create_job_accepts_and_returns_pipeline_settings(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    set_user(e.recruiter)
    default = client.post("/api/v1/jobs", json=JOB).json()
    assert (default["pipeline_enabled"], default["shortlist_threshold"], default["interview_pass_score"]) == (True, 60.0, 60.0)
    custom = client.post("/api/v1/jobs", json={**JOB, "pipeline_enabled": False, "shortlist_threshold": 75,
                                               "interview_pass_score": 55.5})
    assert custom.status_code == 201
    body = custom.json()
    assert (body["pipeline_enabled"], body["shortlist_threshold"], body["interview_pass_score"]) == (False, 75.0, 55.5)


def test_thresholds_are_validated_0_to_100(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    set_user(e.recruiter)
    for field in ("shortlist_threshold", "interview_pass_score"):
        for bad in (-1, 100.5):
            assert client.post("/api/v1/jobs", json={**JOB, field: bad}).status_code == 422
            assert client.put(f"/api/v1/jobs/{e.job.id}", json={field: bad}).status_code == 422
    for ok in (0, 100):
        assert client.put(f"/api/v1/jobs/{e.job.id}", json={"shortlist_threshold": ok}).status_code == 200


def test_edit_changes_only_the_given_pipeline_fields(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    set_user(e.recruiter)
    body = client.put(f"/api/v1/jobs/{e.job.id}", json={"interview_pass_score": 70}).json()
    assert body["interview_pass_score"] == 70.0 and body["shortlist_threshold"] == 60.0


def test_other_recruiter_gets_404_on_edit_and_delete(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    set_user(e.other_recruiter)
    assert client.put(f"/api/v1/jobs/{e.job.id}", json={"title": "Hijacked"}).status_code == 404
    assert client.delete(f"/api/v1/jobs/{e.job.id}").status_code == 404
    assert db.get(Job, e.job.id).title != "Hijacked"
    set_user(e.admin)
    assert client.put(f"/api/v1/jobs/{e.job.id}", json={"title": "Admin edit ok"}).status_code == 200


# ---- applicants list + skill filters ---------------------------------------------------
def test_applicants_unfiltered_keeps_shape_and_adds_recruiter_fields(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    e.application.screening_score = 82.5
    e.application.pipeline_flag = "needs a look"
    db.commit()
    set_user(e.recruiter)
    body = client.get(f"/api/v1/jobs/{e.job.id}/applications").json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["candidate_name"] and item["status"]
    assert item["screening_score"] == 82.5 and item["pipeline_flag"] == "needs a look"
    assert item["skill_match"] is None


def test_must_have_requires_every_skill_including_aliases(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    add_applicant(db, e.job, "a@x.com", ["Python", "Docker", "AWS"])
    add_applicant(db, e.job, "b@x.com", ["Python", "Docker"])
    set_user(e.recruiter)
    url = f"/api/v1/jobs/{e.job.id}/applications"
    both = client.get(url, params={"must_have": ["python", "aws"]}).json()
    assert both["total"] == 1 and both["items"][0]["candidate_email"] == "a@x.com"
    assert both["items"][0]["skill_match"]["missing_must_have"] == []
    comma = client.get(url, params={"must_have": "Python,Docker"}).json()
    assert comma["total"] == 2  # the seeded candidate has Python + FastAPI only, so excluded


def test_nice_to_have_needs_one_and_sorts_best_first(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    add_applicant(db, e.job, "one@x.com", ["Python", "Docker"])
    add_applicant(db, e.job, "two@x.com", ["Python", "Docker", "AWS"])
    add_applicant(db, e.job, "none@x.com", ["Python"])
    set_user(e.recruiter)
    body = client.get(f"/api/v1/jobs/{e.job.id}/applications",
                      params={"must_have": "Python", "nice_to_have": ["Docker", "AWS"]}).json()
    assert [i["candidate_email"] for i in body["items"]] == ["two@x.com", "one@x.com"]
    assert body["items"][0]["skill_match"]["matched_nice_to_have"] == ["Docker", "AWS"]


def test_filter_uses_candidate_corrected_skills_and_paginates(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    add_applicant(db, e.job, "fixed@x.com", ["Excel"], reviewed=["Kubernetes"])
    for i in range(3):
        add_applicant(db, e.job, f"k{i}@x.com", ["Kubernetes"])
    set_user(e.recruiter)
    url = f"/api/v1/jobs/{e.job.id}/applications"
    page1 = client.get(url, params={"must_have": "Kubernetes", "page_size": 2}).json()
    assert page1["total"] == 4 and len(page1["items"]) == 2 and page1["total_pages"] == 2
    assert client.get(url, params={"must_have": "Excel"}).json()["total"] == 0


def test_applicants_of_another_recruiters_job_is_404(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    set_user(e.other_recruiter)
    assert client.get(f"/api/v1/jobs/{e.job.id}/applications").status_code == 404
    assert client.get("/api/v1/jobs/9999/applications").status_code == 404


def test_clean_terms():
    assert svc.clean_terms(["Python, SQL", "python", " ", None or "Go"]) == ["Python", "SQL", "Go"]
    assert svc.clean_terms(None) == []


# ---- timeline -----------------------------------------------------------------------
def seed_events(db, application):
    db.add_all([
        ApplicationEvent(application_id=application.id, from_status=None, to_status="applied", actor_type="candidate"),
        ApplicationEvent(application_id=application.id, from_status="applied", to_status="shortlisted",
                         actor_type="system", reason="ATS 80 >= 60", details={"score": 80}),
    ])
    db.commit()


def test_timeline_recruiter_sees_reasons_oldest_first(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    seed_events(db, e.application)
    set_user(e.recruiter)
    body = client.get(f"/api/v1/jobs/applications/{e.application.id}/timeline").json()
    assert [ev["to_status"] for ev in body["events"]] == ["applied", "shortlisted"]
    assert body["events"][1]["reason"] == "ATS 80 >= 60" and body["events"][1]["details"] == {"score": 80}


def test_timeline_candidate_sees_stages_without_internal_detail(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    seed_events(db, e.application)
    set_user(e.candidate)
    body = client.get(f"/api/v1/jobs/applications/{e.application.id}/timeline").json()
    assert len(body["events"]) == 2
    assert all("reason" not in ev and "details" not in ev and "actor_id" not in ev for ev in body["events"])


def test_timeline_is_404_for_everyone_else(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    url = f"/api/v1/jobs/applications/{e.application.id}/timeline"
    for stranger in (e.other_recruiter, e.other_candidate):
        set_user(stranger)
        assert client.get(url).status_code == 404
    set_user(e.recruiter)
    assert client.get("/api/v1/jobs/applications/9999/timeline").status_code == 404
    set_user(e.admin)
    assert client.get(url).status_code == 200


def test_override_and_rescreen_stay_owner_scoped(api_context):
    client, db, set_user = api_context
    e = _setup_entities(db)
    e.application.status = S.NOT_PROGRESSED
    db.commit()
    set_user(e.other_recruiter)
    base = f"/api/v1/jobs/applications/{e.application.id}"
    assert client.post(f"{base}/override", json={"to_status": "interview_pending", "reason": "not mine"}).status_code == 404
    assert client.get(f"{base}/rescreen-preview").status_code == 404
    assert client.post(f"{base}/rescreen", json={}).status_code == 404
