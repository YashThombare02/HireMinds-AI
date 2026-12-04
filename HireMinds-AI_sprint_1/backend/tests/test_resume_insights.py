"""V6: suggestions (C9) and recommended jobs (C8): content, caching, ownership, migration."""
import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

from app.models.job import ApplicationStatus, Job, JobApplication
from app.models.resume import Resume
from app.models.resume_insight import ResumeJobRecommendation, ResumeSuggestion
from app.models.user import UserRole
from app.services import job_recommendation_service as recs
from app.services import resume_suggestion_service as sugg
from tests.test_assessments import _user, api_context, db_session  # noqa: F401 - fixtures by name

GOOD_TEXT = """Asha Verma

SUMMARY
Backend engineer.

SKILLS
Python, FastAPI, Docker, PostgreSQL, AWS, Git, Linux, REST API

EXPERIENCE
Software Engineer, Nimbus Labs
Jun 2021 - Mar 2023
- Built FastAPI services handling 2M requests a day
- Cut deployment time by 40% with Docker

EDUCATION
B.Tech in Computer Science, Fictional Institute of Technology, 2017 - 2021
""" + "Detail about projects and responsibilities. " * 30

THIN_TEXT = "Responsible for things. Worked on stuff."


def make_resume(db, user, text=GOOD_TEXT, skills=None, content_hash="h1"):
    resume = Resume(
        user_id=user.id, filename="cv.pdf", file_path="/tmp/cv.pdf", file_size=10, content_hash=content_hash,
        raw_text=text,
        extracted_skills=skills if skills is not None else
        ["Python", "FastAPI", "Docker", "PostgreSQL", "Amazon Web Services (AWS)", "Git", "Linux", "REST API"],
        extracted_education=[{"degree": "B.Tech", "institution_context": "X", "year": "2021"}],
        extracted_experience={}, extracted_projects=[],
    )
    db.add(resume)
    db.commit()
    return resume


def make_job(db, recruiter, title="Backend Engineer", required=("Python", "FastAPI"), preferred=("Docker",),
             min_years=1, description="Build payment APIs. Experience with Python is required."):
    job = Job(recruiter_id=recruiter.id, title=title, company_name="Acme", description=description,
              required_skills=list(required), preferred_skills=list(preferred),
              min_experience_years=min_years, required_education="Bachelor's Degree")
    db.add(job)
    db.commit()
    return job


@pytest.fixture()
def world(db_session):
    recruiter = _user("rec@example.com", UserRole.RECRUITER, "Rita")
    candidate = _user("cand@example.com", UserRole.CANDIDATE, "Cara")
    other = _user("other@example.com", UserRole.CANDIDATE, "Oscar")
    db_session.add_all([recruiter, candidate, other])
    db_session.commit()
    return db_session, recruiter, candidate, other


# ---- suggestions: content ---------------------------------------------------------
def test_good_resume_gets_few_suggestions(world):
    db, _, candidate, _ = world
    out = sugg.build_suggestions(make_resume(db, candidate))
    ids = {s["id"] for s in out["suggestions"]}
    assert "too-short" not in ids and "add-skills-section" not in ids and "add-dates" not in ids
    assert out["summary"]["total"] == len(out["suggestions"])


def test_thin_resume_gets_structural_advice_sorted_by_severity(world):
    db, _, candidate, _ = world
    out = sugg.build_suggestions(make_resume(db, candidate, text=THIN_TEXT, skills=["Python"]))
    ids = [s["id"] for s in out["suggestions"]]
    assert {"too-short", "few-skills", "add-skills-section", "add-education"} <= set(ids)
    severities = [s["severity"] for s in out["suggestions"]]
    assert severities == sorted(severities, key=lambda s: {"high": 0, "medium": 1, "low": 2}[s])


def test_unquantified_bullets_and_weak_verbs_are_flagged_with_examples(world):
    db, _, candidate, _ = world
    text = GOOD_TEXT.replace(
        "- Built FastAPI services handling 2M requests a day\n- Cut deployment time by 40% with Docker",
        "- Responsible for backend services\n- Worked on deployments\n- Maintained the API")
    out = {s["id"]: s for s in sugg.build_suggestions(make_resume(db, candidate, text=text))["suggestions"]}
    assert out["quantify-impact"]["examples"]
    assert out["stronger-verbs"]["examples"][0].startswith("Responsible for")


def test_employment_gap_is_reported():
    entries = [{"start": "2019-01", "end": "2019-12"}, {"start": "2021-03", "end": "2022-01"}]
    gaps = sugg._gap_months(entries)
    assert gaps == [{"after": "2019-12", "before": "2021-03", "months": 14}]


def test_job_scope_names_missing_required_skills_without_inventing_facts(world):
    db, recruiter, candidate, _ = world
    job = make_job(db, recruiter, required=("Python", "Kubernetes"), preferred=("Terraform",))
    out = sugg.build_suggestions(make_resume(db, candidate), job)
    by_id = {s["id"]: s for s in out["suggestions"]}
    assert by_id["job-missing-kubernetes"]["severity"] == "high"
    assert by_id["job-missing-terraform"]["severity"] == "low"
    assert "If you have used it" in by_id["job-missing-kubernetes"]["detail"]
    assert "job-missing-python" not in by_id and out["scope"] == f"job:{job.id}"


# ---- suggestions: caching ------------------------------------------------------------
def test_suggestions_are_cached_until_the_resume_changes(world):
    db, _, candidate, _ = world
    resume = make_resume(db, candidate)
    first = sugg.get_suggestions(db, resume)
    assert first["cached"] is False
    assert sugg.get_suggestions(db, resume)["cached"] is True
    assert db.query(ResumeSuggestion).count() == 1
    resume.extracted_skills = ["Python"]
    db.commit()
    assert sugg.get_suggestions(db, resume)["cached"] is False
    assert db.query(ResumeSuggestion).count() == 1  # updated in place


def test_refresh_flag_recomputes_and_job_scopes_are_separate(world):
    db, recruiter, candidate, _ = world
    resume, job = make_resume(db, candidate), make_job(db, recruiter)
    sugg.get_suggestions(db, resume)
    assert sugg.get_suggestions(db, resume, refresh=True)["cached"] is False
    assert sugg.get_suggestions(db, resume, job=job)["cached"] is False
    assert sugg.get_suggestions(db, resume, job=job)["cached"] is True
    assert db.query(ResumeSuggestion).count() == 2
    job.required_skills = ["Python", "Go"]
    db.commit()
    assert sugg.get_suggestions(db, resume, job=job)["cached"] is False


# ---- recommendations ------------------------------------------------------------------
def test_recommendations_rank_by_fit_and_explain(world):
    db, recruiter, candidate, _ = world
    strong = make_job(db, recruiter, "Python Backend", ("Python", "FastAPI"), (), 1)
    partial = make_job(db, recruiter, "Platform Engineer", ("Python", "Kubernetes", "Terraform"), (), 1)
    unrelated = make_job(db, recruiter, "Designer", ("Figma", "Sketch"), (), 1, "Design interfaces.")
    out = recs.get_recommendations(db, make_resume(db, candidate))
    ids = [j["job_id"] for j in out["jobs"]]
    assert ids[:2] == [strong.id, partial.id] and unrelated.id not in ids
    top = out["jobs"][0]
    assert top["match_score"] > out["jobs"][1]["match_score"]
    assert top["matched_skills"] == ["Python", "FastAPI"] and top["missing_skills"] == []
    assert any("2 of 2 required" in r for r in top["reasons"])
    assert out["jobs"][1]["missing_skills"] == ["Kubernetes", "Terraform"]


def test_inactive_jobs_are_never_recommended(world):
    db, recruiter, candidate, _ = world
    job = make_job(db, recruiter)
    job.is_active = False
    db.commit()
    assert recs.get_recommendations(db, make_resume(db, candidate))["jobs"] == []


def test_recommendations_cache_and_refresh_when_jobs_or_resume_change(world):
    db, recruiter, candidate, _ = world
    resume = make_resume(db, candidate)
    make_job(db, recruiter)
    assert recs.get_recommendations(db, resume)["cached"] is False
    assert recs.get_recommendations(db, resume)["cached"] is True
    make_job(db, recruiter, "Another Python Role")
    after_new_job = recs.get_recommendations(db, resume)
    assert after_new_job["cached"] is False and after_new_job["total_candidates"] == 2
    assert recs.get_recommendations(db, resume)["cached"] is True
    resume.extracted_skills = ["Go"]
    db.commit()
    assert recs.get_recommendations(db, resume)["cached"] is False
    assert db.query(ResumeJobRecommendation).count() == 1


def test_already_applied_is_live_not_cached(world):
    db, recruiter, candidate, _ = world
    resume, job = make_resume(db, candidate), make_job(db, recruiter)
    assert recs.get_recommendations(db, resume)["jobs"][0]["already_applied"] is False
    db.add(JobApplication(job_id=job.id, candidate_id=candidate.id, resume_id=resume.id,
                          status=ApplicationStatus.APPLIED))
    db.commit()
    out = recs.get_recommendations(db, resume)
    assert out["cached"] is True and out["jobs"][0]["already_applied"] is True


def test_limit_is_applied_after_ranking(world):
    db, recruiter, candidate, _ = world
    for i in range(4):
        make_job(db, recruiter, f"Python Role {i}")
    out = recs.get_recommendations(db, make_resume(db, candidate), limit=2)
    assert len(out["jobs"]) == 2 and out["total_candidates"] == 4


def test_scoring_does_not_write_match_results(world):
    from app.models.match import MatchResult

    db, recruiter, candidate, _ = world
    make_job(db, recruiter)
    recs.get_recommendations(db, make_resume(db, candidate))
    assert db.query(MatchResult).count() == 0


# ---- endpoints: ownership --------------------------------------------------------------
def _api_world(api_context):
    client, db, set_user = api_context
    recruiter = _user("rec@example.com", UserRole.RECRUITER, "Rita")
    candidate = _user("cand@example.com", UserRole.CANDIDATE, "Cara")
    other = _user("other@example.com", UserRole.CANDIDATE, "Oscar")
    db.add_all([recruiter, candidate, other])
    db.commit()
    resume = make_resume(db, candidate)
    job = make_job(db, recruiter)
    return client, db, set_user, recruiter, candidate, other, resume, job


def test_owner_gets_suggestions_and_recommendations_in_the_contract_shape(api_context):
    client, db, set_user, _, candidate, _, resume, job = _api_world(api_context)
    set_user(candidate)
    s = client.get(f"/api/v1/resumes/{resume.id}/suggestions")
    assert s.status_code == 200 and isinstance(s.json(), list) and s.headers["X-Cache"] == "MISS"
    assert all({"id", "category", "severity", "title", "detail", "evidence"} <= set(x) for x in s.json())
    assert client.get(f"/api/v1/resumes/{resume.id}/suggestions").headers["X-Cache"] == "HIT"
    sj = client.get(f"/api/v1/resumes/{resume.id}/suggestions", params={"job_id": job.id})
    assert sj.status_code == 200 and isinstance(sj.json(), list)
    r = client.get(f"/api/v1/resumes/{resume.id}/recommended-jobs", params={"limit": 5})
    assert r.status_code == 200
    first = r.json()[0]
    assert {"job_id", "title", "company_name", "match_percent", "matched_skills", "missing_skills",
            "reason"} <= set(first)
    assert first["job_id"] == job.id and isinstance(first["match_percent"], int) and first["reason"]


def test_other_users_get_404_not_403_or_data(api_context):
    client, db, set_user, recruiter, _, other, resume, _ = _api_world(api_context)
    for user in (other, recruiter):
        set_user(user)
        assert client.get(f"/api/v1/resumes/{resume.id}/suggestions").status_code == 404
        assert client.get(f"/api/v1/resumes/{resume.id}/recommended-jobs").status_code == 404
    assert db.query(ResumeSuggestion).count() == 0 and db.query(ResumeJobRecommendation).count() == 0


def test_missing_resume_unknown_job_and_bad_limit(api_context):
    client, db, set_user, _, candidate, _, resume, _ = _api_world(api_context)
    set_user(candidate)
    assert client.get("/api/v1/resumes/9999/suggestions").status_code == 404
    assert client.get(f"/api/v1/resumes/{resume.id}/suggestions", params={"job_id": 9999}).status_code == 404
    assert client.get(f"/api/v1/resumes/{resume.id}/recommended-jobs", params={"limit": 0}).status_code == 422


# ---- migration -----------------------------------------------------------------------------
def _load_migration():
    path = next((Path(__file__).resolve().parents[1] / "alembic" / "versions").glob("f6d1b4c83e25_*.py"))
    spec = importlib.util.spec_from_file_location("lane_v_insights_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_creates_and_drops_only_its_tables():
    engine = sa.create_engine("sqlite://", poolclass=sa.pool.StaticPool)
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE resumes (id INTEGER PRIMARY KEY)")
    migration = _load_migration()
    assert migration.down_revision == "e5c9a3b72d14"
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        migration.upgrade()
    assert {"resume_suggestions", "resume_job_recommendations"} <= set(sa.inspect(engine).get_table_names())
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
    assert set(sa.inspect(engine).get_table_names()) == {"resumes"}
