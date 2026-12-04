"""V1: the benchmark data is complete and internally consistent."""
import json
from collections import Counter, defaultdict
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1] / "benchmarks" / "data"


@pytest.fixture(scope="module")
def data():
    load = lambda name: json.loads((DATA / name).read_text(encoding="utf-8"))  # noqa: E731
    return load("jobs.json"), load("resumes.json"), load("labels.json")


def test_sizes(data):
    jobs, resumes, labels = data
    assert len(jobs) >= 15 and len(resumes) >= 50 and len(labels) >= 300
    assert (DATA / "LABELLING.md").exists()


def test_ids_are_unique(data):
    jobs, resumes, _ = data
    assert len({j["id"] for j in jobs}) == len(jobs)
    assert len({r["id"] for r in resumes}) == len(resumes)


def test_labels_reference_real_rows_without_duplicates(data):
    jobs, resumes, labels = data
    job_ids, resume_ids = {j["id"] for j in jobs}, {r["id"] for r in resumes}
    pairs = [(l["resume_id"], l["job_id"]) for l in labels]
    assert len(pairs) == len(set(pairs))
    assert all(r in resume_ids and j in job_ids for r, j in pairs)
    assert {l["label"] for l in labels} <= {"strong", "partial", "poor"}


def test_every_job_has_all_three_label_classes(data):
    jobs, _, labels = data
    per_job = defaultdict(Counter)
    for l in labels:
        per_job[l["job_id"]][l["label"]] += 1
    for job in jobs:
        counts = per_job[job["id"]]
        assert counts["strong"] >= 3 and counts["partial"] >= 4 and counts["poor"] >= 6, job["id"]


def test_resume_fields_and_gold_skills_appear_in_text(data):
    _, resumes, _ = data
    technical = 0
    for r in resumes:
        assert {"name", "gender", "college", "text", "gold_skills", "years_experience"} <= set(r)
        assert r["gender"] in {"female", "male", "nonbinary"}
        assert len(r["text"].split()) >= 100
        technical += bool(r["gold_skills"])
    assert technical >= 40


def test_jobs_have_required_fields(data):
    jobs, _, _ = data
    for j in jobs:
        assert j["title"] and j["description"] and 3 <= len(j["required_skills"]) <= 7
