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


# ---- readiness ------------------------------------------------------------------------------------------------
from app.resume_ai import readiness  # noqa: E402


def _fitz_pdf(draw):
    import fitz

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    draw(page)
    return doc.tobytes()


def _lines(n=40):
    return [f"Line {i} of resume text" for i in range(n)]


def test_readiness_clean_text_resume_scores_high_and_is_serialisable():
    rep = readiness.assess(RESUME, parse(RESUME, TODAY))
    assert rep["score"] >= 80 and rep["layout_checked"] is False
    json.dumps(rep)


def test_readiness_flags_missing_basics_with_ranked_fixes():
    text = "Some Person\n\nI like computers and have used them for many years in various places.\n" * 6
    rep = readiness.assess(text, parse(text, TODAY))
    ids = {c["id"] for c in rep["checks"] if c["status"] != "pass"}
    assert {"contact_email", "section_headings"} <= ids
    ranks = [readiness.IMPACT_RANK[s["impact"]] for s in rep["suggestions"]]
    assert ranks == sorted(ranks, reverse=True) and len(rep["quick_wins"]) <= 3


def test_readiness_mixed_date_formats_warn():
    text = RESUME.replace("Mar 2022 - Present", "03/2022 - Present")
    c = next(c for c in readiness.assess(text, parse(text, TODAY))["checks"] if c["id"] == "date_consistency")
    assert c["status"] in ("warn", "fail")


def test_readiness_two_column_pdf_is_flagged_and_single_is_not():
    import fitz

    def two(page):
        page.insert_textbox(fitz.Rect(30, 40, 200, 800), "\n".join(_lines()), fontsize=8)
        page.insert_textbox(fitz.Rect(230, 40, 565, 800), "\n".join(_lines()), fontsize=8)

    def one(page):
        page.insert_textbox(fitz.Rect(40, 40, 555, 800), "\n".join(_lines()), fontsize=8)

    assert any(p["two_column"] for p in readiness.inspect_pdf(_fitz_pdf(two))["pages"])
    assert not any(p["two_column"] for p in readiness.inspect_pdf(_fitz_pdf(one))["pages"])


def test_readiness_contact_in_page_header_is_flagged():
    def draw(page):
        page.insert_text((40, 20), "jane@example.com | +91 90000 10137", fontsize=8)
        page.insert_textbox(__import__("fitz").Rect(40, 60, 555, 800), "\n".join(_lines()), fontsize=8)

    layout = readiness.inspect_pdf(_fitz_pdf(draw))
    rep = readiness.assess(RESUME, parse(RESUME, TODAY), layout)
    assert next(c for c in rep["checks"] if c["id"] == "header_footer")["status"] == "fail"


def test_readiness_scanned_pdf_is_flagged():
    import fitz

    def draw(page):
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 200, 200), False)
        pix.set_rect(pix.irect, (200, 200, 200))
        page.insert_image(page.rect, pixmap=pix)

    layout = readiness.inspect_pdf(_fitz_pdf(draw))
    rep = readiness.assess("", parse("", TODAY), layout)
    assert any(c["id"] in ("text_layer", "scanned_pages") and c["status"] == "fail" for c in rep["checks"])


def test_v2_breakdown_satisfies_the_api_response_schema(monkeypatch):
    """The endpoint validates the breakdown against AtsBreakdown; a v2 result missing a required field is a 500."""
    from app.schemas.ats import AtsBreakdown
    from app.services import ats_service

    resume = SimpleNamespace(raw_text=RESUME, parsed_resume=None, parser_version=None, is_reviewed_by_candidate=False,
                             extracted_skills=[], extracted_education=[], extracted_experience={}, extracted_projects=[])
    result = ats_service._compute_v2(resume, job(), use_semantic=False)
    AtsBreakdown(**result["breakdown"])
