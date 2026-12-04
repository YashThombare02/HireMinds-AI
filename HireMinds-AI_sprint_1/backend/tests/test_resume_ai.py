"""Parser and scorer in app/resume_ai. No database and no model: the encoder is injected or omitted."""
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.resume_ai import legacy_fields, parse, scoring
from app.resume_ai.dates import find_range

TODAY = date(2026, 6, 1)
DATA = Path(__file__).resolve().parent.parent / "benchmarks" / "data"

RESUME = """JANE ROE
jane@example.com | Pune

SUMMARY
Backend developer.

SKILLS
Python, FastAPI, PostgreSQL, Docker

EXPERIENCE
Backend Developer, Acme Technologies (Mar 2022 - Present)
- Built REST APIs with FastAPI and PostgreSQL.

Python Developer, Kestrel Payments (Jul 2020 - Feb 2022)
- Wrote Celery workers.

PROJECTS
Ledger Sync - reconciliation. Tech stack: FastAPI, PostgreSQL, Docker.

EDUCATION
B.Tech in Computer Science, Northvale Institute of Technology, 2016 - 2020
"""


def job(**kw):
    base = dict(title="Backend Python Developer", description="Build services.", required_skills=["Python", "FastAPI", "PostgreSQL", "Docker"],
                preferred_skills=[], min_experience_years=3, required_education=None)
    base.update(kw)
    return SimpleNamespace(**base)


def test_date_range_cases():
    assert find_range("Jan 2020 - Dec 2020", TODAY).months == 12
    assert find_range("2019 - 2021", TODAY).months == 24
    assert find_range("From June 2016 to February 2019", TODAY).is_current is False
    assert find_range("Since Jan 2025", TODAY).is_current is True
    assert find_range("Jan 2026 - Dec 2030", TODAY).end == (2026, 6)


def test_parse_reads_jobs_education_projects():
    p = parse(RESUME, TODAY)
    assert [e["company"] for e in p["experience"]] == ["Acme Technologies", "Kestrel Payments"]
    assert 70 <= p["total_experience_months"] <= 74
    assert p["education"][0]["level"] == "bachelor"
    assert p["projects"][0]["title"].startswith("Ledger Sync")
    assert "FastAPI" in p["skill_names"]
    json.dumps(p)  # must be storable in the JSON column


def test_legacy_fields_shape():
    f = legacy_fields(parse(RESUME, TODAY))
    assert set(f) == {"extracted_skills", "extracted_education", "extracted_experience", "extracted_projects"}
    assert f["extracted_experience"]["estimated_years"] > 4


def test_false_positive_degrees_are_not_read():
    p = parse("Skills\nMS Office, Excel\n\nExperience\nI will be moving to Boston MA in March.\n", TODAY)
    assert p["education"] == []


def test_score_strong_beats_weak_and_is_explainable():
    strong = scoring.score(parse(RESUME, TODAY), job(), resume_text=RESUME, use_semantic=False)
    weak_text = "JOHN DOE\n\nSKILLS\nPhotoshop, Illustrator\n\nEXPERIENCE\nDesigner, Studio Ltd (Jan 2024 - Present)\n- Made logos.\n"
    weak = scoring.score(parse(weak_text, TODAY), job(), resume_text=weak_text, use_semantic=False)
    assert strong["ats_score"] > 80 > 40 > weak["ats_score"]
    b = strong["breakdown"]
    assert b["scoring_version"] == scoring.SCORING_VERSION
    assert {c["key"] for c in b["components"]} == set(scoring.COMPONENT_ORDER)
    assert b["requirement_matches"]["summary"]["missing"] == 0
    assert weak["breakdown"]["requirement_matches"]["summary"]["missing"] == 4


def test_missing_components_are_excluded_not_zero():
    r = scoring.score(parse(RESUME, TODAY), job(min_experience_years=0), resume_text=RESUME, use_semantic=False)
    comps = {c["key"]: c for c in r["breakdown"]["components"]}
    assert comps["experience"]["score"] is None and comps["experience"]["effective_weight"] == 0.0
    assert comps["education"]["score"] is None
    assert r["renormalized"] is True


def test_related_skill_gets_partial_credit():
    text = RESUME.replace("PostgreSQL", "MySQL")
    r = scoring.score(parse(text, TODAY), job(), resume_text=text, use_semantic=False)
    item = next(i for i in r["breakdown"]["requirement_matches"]["items"] if i["requirement"] == "PostgreSQL")
    assert item["status"] == "partial" and 0 < item["score"] < 0.5


def test_skills_gate_is_monotonic():
    gates = [scoring.skills_gate(c / 10) for c in range(11)]
    assert gates == sorted(gates) and gates[-1] == 1.0 and gates[0] == scoring.GATE_FLOOR
    assert scoring.skills_gate(None) == 1.0


def test_encoder_failure_excludes_semantic():
    def boom(_):
        raise RuntimeError("no model")

    r = scoring.score(parse(RESUME, TODAY), job(), resume_text=RESUME, encoder=boom)
    sem = next(c for c in r["breakdown"]["components"] if c["key"] == "semantic")
    assert sem["score"] is None and r["ats_score"] is not None


def test_title_similarity():
    assert scoring.title_similarity("Senior Backend Developer", "Backend Engineer") >= 0.5
    assert scoring.title_similarity("Graphic Designer", "Backend Engineer") == 0.0


@pytest.mark.skipif(not (DATA / "labels.json").exists(), reason="benchmark data absent")
def test_ranking_quality_floor_on_labelled_pairs():
    """Regression guard, offline (no semantic): the labelled pairs must keep ranking well."""
    from benchmarks.eval_scoring import metrics, run

    rows = run(use_semantic=False, today=None)
    m = metrics(rows, lambda r: r["ats"])
    assert m["spearman"] >= 0.70 and m["ndcg10"] >= 0.97 and m["top3_hit"] == 1.0


def test_keyword_stuffed_resume_scores_well_below_genuine():
    stuffed = ("MALLORY STUFF\nm@x.com\n\nSKILLS\nPython, FastAPI, PostgreSQL, Docker, Redis, Kubernetes, Java, React, Node.js, MongoDB\n\n"
               "EXPERIENCE\nSales Associate, Corner Store Ltd (Jan 2023 - Present)\n- Handled the till and stock.\n")
    genuine = scoring.score(parse(RESUME, TODAY), job(), resume_text=RESUME, use_semantic=False)["ats_score"]
    fake = scoring.score(parse(stuffed, TODAY), job(), resume_text=stuffed, use_semantic=False)["ats_score"]
    assert genuine - fake >= 25
