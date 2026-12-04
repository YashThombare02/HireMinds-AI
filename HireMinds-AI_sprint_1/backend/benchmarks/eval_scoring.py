"""
Ranking quality of the v2 scorer on the 423 human-labelled (resume, job) pairs.

    venv/Scripts/python.exe benchmarks/eval_scoring.py [--gold] [--no-semantic] [--dump out.json]

--gold scores from the hand-authored structure instead of the parser, to separate scorer error from parser error.
Metrics are per job, then averaged: Spearman against strong=2/partial=1/poor=0, NDCG@10, and whether a
"strong" candidate appears in the top three. Baselines from docs/ACCURACY_REPORT.md: hybrid v1 Spearman 0.645,
NDCG@10 0.918; skills-only 0.777.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402

from app.resume_ai import parse  # noqa: E402
from app.resume_ai import scoring  # noqa: E402
from run_benchmark import evaluate_ranking  # noqa: E402

DATA = Path(__file__).parent / "data"
GAIN = {"strong": 2, "partial": 1, "poor": 0}


def encoder():
    from app.services.semantic_matcher import _get_model

    model = _get_model()
    if model is None:
        return None
    return lambda texts: model.encode(list(texts), normalize_embeddings=True)


def job_obj(j):
    return SimpleNamespace(title=j["title"], description=j["description"], required_skills=j["required_skills"],
                           preferred_skills=j.get("preferred_skills", []), min_experience_years=j.get("min_experience_years", 0),
                           required_education=j.get("required_education"))


def run(use_semantic=True, today=None):
    jobs = {j["id"]: j for j in json.loads((DATA / "jobs.json").read_text(encoding="utf-8"))}
    resumes = {r["id"]: r for r in json.loads((DATA / "resumes.json").read_text(encoding="utf-8"))}
    labels = json.loads((DATA / "labels.json").read_text(encoding="utf-8"))
    enc = encoder() if use_semantic else None
    parsed = {rid: parse(r["text"], today or date.today()) for rid, r in resumes.items()}
    rows = []
    for lab in labels:
        res = scoring.score(parsed[lab["resume_id"]], job_obj(jobs[lab["job_id"]]), resume_text=resumes[lab["resume_id"]]["text"],
                            encoder=enc, use_semantic=use_semantic)
        comps = {c["key"]: c["score"] for c in res["breakdown"]["components"]}
        rows.append({"resume": lab["resume_id"], "job": lab["job_id"], "gain": GAIN[lab["label"]], "comps": comps,
                     "gate": res["breakdown"]["skills_gate"], "ats": res["ats_score"],
                     "coverage": next((c["details"].get("required_coverage") for c in res["breakdown"]["components"] if c["key"] == "skills"), None)})
    return rows


def metrics(rows, key):
    per_job, gains = {}, {}
    for r in rows:
        v = key(r)
        per_job.setdefault(r["job"], {})[r["resume"]] = 0.0 if v is None else v
        gains.setdefault(r["job"], {})[r["resume"]] = r["gain"]
    return evaluate_ranking(per_job, gains)


def pass_mark(rows, threshold):
    tp = sum(1 for r in rows if r["gain"] == 2 and (r["ats"] or 0) >= threshold)
    fp = sum(1 for r in rows if r["gain"] == 0 and (r["ats"] or 0) >= threshold)
    strong = sum(1 for r in rows if r["gain"] == 2)
    poor = sum(1 for r in rows if r["gain"] == 0)
    return round(tp / strong, 3), round(fp / poor, 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-semantic", action="store_true")
    ap.add_argument("--dump")
    args = ap.parse_args()
    rows = run(use_semantic=not args.no_semantic)
    print("final ATS     ", metrics(rows, lambda r: r["ats"]))
    for k in ("skills", "experience", "education", "projects", "semantic"):
        print(f"{k:14}", metrics(rows, lambda r, k=k: r["comps"].get(k)))
    for t in (40, 50, 60, 70):
        print(f"pass>={t}: strong recall / poor leak", pass_mark(rows, t))
    means = {g: round(float(np.mean([r["ats"] for r in rows if r["gain"] == g])), 1) for g in (0, 1, 2)}
    print("mean ATS by label (poor, partial, strong):", means)
    if args.dump:
        Path(args.dump).write_text(json.dumps(rows), encoding="utf-8")


if __name__ == "__main__":
    main()
