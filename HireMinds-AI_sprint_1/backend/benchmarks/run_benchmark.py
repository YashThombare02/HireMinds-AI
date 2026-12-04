"""
Benchmark runner. One command, one report:

    cd backend
    python benchmarks/run_benchmark.py            # writes ../docs/ACCURACY_REPORT.md
    python benchmarks/run_benchmark.py --quick    # fewer pairs for the slow sections
    python benchmarks/run_benchmark.py --no-embeddings   # force the offline path

What it measures, on the synthetic data in benchmarks/data (see LABELLING.md):

1. Skill extraction: precision, recall, F1, legacy vs taxonomy extractor.
2. Ranking quality per job, against the human fit labels (strong=2, partial=1, poor=0):
   TF-IDF (two-document, as shipped), BM25 fitted on the job corpus, MiniLM embedding,
   and the hybrid ATS score. Spearman, NDCG@10, top-3 hit rate.
3. Ablation: the hybrid score with one component removed at a time.
4. ATS weight sensitivity: each weight moved by +/-0.05, others renormalised.
5. Redaction: score change when name, gender cues and college are removed.
6. Selection rate and impact ratio by (synthetic) gender, within each fit group.

Rules this script keeps: thresholds and weights are the ones in the application
(nothing is tuned on the labels), and every number is computed here, not typed in.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import re
import statistics
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from scipy.stats import spearmanr  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.models.job import Job  # noqa: E402
from app.models.resume import Resume  # noqa: E402
from app.services import ats_service, matching_engine, semantic_matcher  # noqa: E402
from app.services.resume_parser import PARSER_VERSION, parse_resume  # noqa: E402
from app.services.section_extractor import extract_education, extract_experience, extract_projects  # noqa: E402
from app.services.skill_extractor import extract_skills_from_text  # noqa: E402
from app.services.tfidf_matcher import compute_tfidf_similarity  # noqa: E402

DATA = ROOT / "benchmarks" / "data"
REPORT = ROOT.parent / "docs" / "ACCURACY_REPORT.md"
GAIN = {"strong": 2, "partial": 1, "poor": 0}
# The pass mark an unmodified job uses (Job.shortlist_threshold default). Fixed, never fitted.
SELECTION_THRESHOLD = 60.0
WEIGHT_STEP = 0.05
REDACTION_TOLERANCE = 2.0

logging.disable(logging.WARNING)  # the app logs a line per skipped component; the report is the output


# --------------------------------------------------------------------------- #
# Data                                                                         #
# --------------------------------------------------------------------------- #
def load():
    jobs = {j["id"]: j for j in json.loads((DATA / "jobs.json").read_text(encoding="utf-8"))}
    resumes = {r["id"]: r for r in json.loads((DATA / "resumes.json").read_text(encoding="utf-8"))}
    labels = json.loads((DATA / "labels.json").read_text(encoding="utf-8"))
    return jobs, resumes, labels


def job_object(job: Dict[str, Any]) -> Job:
    return Job(
        id=0, recruiter_id=0, title=job["title"], company_name=job["company"],
        description=job["description"], required_skills=job["required_skills"],
        preferred_skills=job["preferred_skills"], min_experience_years=float(job["min_experience_years"]),
        required_education=job.get("required_education", "Bachelor's Degree"),
    )


def resume_object(text: str) -> Resume:
    """Fill a Resume the same way the upload endpoint does, without a database."""
    parsed = None
    try:
        parsed = parse_resume(text)
    except Exception:  # noqa: BLE001 - mirrors the endpoint: parser trouble must not stop scoring
        parsed = None
    return Resume(
        user_id=0, filename="bench.txt", file_path="bench", file_size=len(text), content_hash="bench",
        raw_text=text, extracted_skills=extract_skills_from_text(text),
        extracted_education=extract_education(text), extracted_experience=extract_experience(text),
        extracted_projects=extract_projects(text), parsed_resume=parsed,
        total_experience_months=parsed["total_experience_months"] if parsed else None,
        parser_version=PARSER_VERSION if parsed else None,
    )


# --------------------------------------------------------------------------- #
# Metrics                                                                      #
# --------------------------------------------------------------------------- #
def ranked(ids: Sequence[str], scores: Dict[str, float]) -> List[str]:
    # Ties are broken by id, which is arbitrary but identical for every method.
    return sorted(ids, key=lambda i: (-scores[i], i))


def ndcg_at(order: Sequence[str], gains: Dict[str, int], k: int = 10) -> Optional[float]:
    def dcg(items):
        return sum((2 ** gains[i] - 1) / np.log2(pos + 2) for pos, i in enumerate(items[:k]))

    ideal = dcg(sorted(order, key=lambda i: -gains[i]))
    return dcg(order) / ideal if ideal > 0 else None


def evaluate_ranking(per_job: Dict[str, Dict[str, float]], gains_by_job: Dict[str, Dict[str, int]]) -> Dict[str, Any]:
    spearmans, ndcgs, hits = [], [], []
    for job_id, scores in per_job.items():
        gains = gains_by_job[job_id]
        ids = list(gains)
        if len(set(gains.values())) > 1 and len(set(scores[i] for i in ids)) > 1:
            rho = spearmanr([scores[i] for i in ids], [gains[i] for i in ids]).statistic
            if rho == rho:
                spearmans.append(float(rho))
        order = ranked(ids, scores)
        value = ndcg_at(order, gains)
        if value is not None:
            ndcgs.append(value)
        if any(g == 2 for g in gains.values()):
            hits.append(1.0 if any(gains[i] == 2 for i in order[:3]) else 0.0)
    mean = lambda xs: round(float(np.mean(xs)), 4) if xs else None  # noqa: E731
    return {"spearman": mean(spearmans), "ndcg10": mean(ndcgs), "top3_hit": mean(hits), "jobs": len(ndcgs)}


def combine(components: List[Dict[str, Any]], weights: Dict[str, float]) -> Optional[float]:
    """Same arithmetic as ats_service._aggregate, with weights supplied by the caller."""
    usable = [c for c in components if c["score"] is not None and weights.get(c["key"], 0) > 0]
    total = sum(weights[c["key"]] for c in usable)
    if total <= 0:
        return None
    return sum(weights[c["key"]] / total * c["score"] for c in usable)


# --------------------------------------------------------------------------- #
# Sections                                                                     #
# --------------------------------------------------------------------------- #
def section_extraction() -> Dict[str, Any]:
    spec = importlib.util.spec_from_file_location("compare_extractors", ROOT / "scripts" / "compare_skill_extractors.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.run(use_embeddings=False)


def score_pairs(jobs, resumes, labels, use_semantic: bool, quick: bool):
    """ATS components for every labelled pair, plus the three single-signal scores."""
    job_objs = {jid: job_object(j) for jid, j in jobs.items()}
    resume_objs = {rid: resume_object(r["text"]) for rid, r in resumes.items()}
    corpus = matching_engine.JobCorpus([ats_service._job_text(j) for j in job_objs.values()])
    pairs = labels[: max(60, len(labels) // 4)] if quick else labels
    rows = []
    for item in pairs:
        rid, jid = item["resume_id"], item["job_id"]
        text, job_text = resumes[rid]["text"], ats_service._job_text(job_objs[jid])
        result = ats_service.compute_ats_score(resume_objs[rid], job_objs[jid], use_semantic=use_semantic)
        rows.append({
            "resume_id": rid, "job_id": jid, "label": item["label"],
            "tfidf": compute_tfidf_similarity(text, job_text),
            "bm25": corpus.bm25(job_text, text),
            "embedding": semantic_matcher.compute_semantic_similarity_optional(text, job_text) if use_semantic else None,
            "ats": result["ats_score"],
            "components": result["breakdown"]["components"],
        })
    return rows


def by_job(rows, key: Callable[[Dict[str, Any]], Optional[float]]):
    out: Dict[str, Dict[str, float]] = defaultdict(dict)
    for row in rows:
        value = key(row)
        out[row["job_id"]][row["resume_id"]] = 0.0 if value is None else float(value)
    return out


def gains_by_job(rows):
    out: Dict[str, Dict[str, int]] = defaultdict(dict)
    for row in rows:
        out[row["job_id"]][row["resume_id"]] = GAIN[row["label"]]
    return out


def section_ranking(rows, use_semantic):
    gains = gains_by_job(rows)
    methods = {
        "TF-IDF (two-document)": lambda r: r["tfidf"],
        "BM25 (job corpus)": lambda r: r["bm25"],
        "Hybrid ATS score": lambda r: r["ats"],
    }
    if use_semantic:
        methods["Embedding (MiniLM)"] = lambda r: r["embedding"]
    return {name: evaluate_ranking(by_job(rows, fn), gains) for name, fn in methods.items()}


def section_ablation(rows, use_semantic):
    gains = gains_by_job(rows)
    base_weights = ats_service.get_weights()
    keys = [k for k in base_weights if use_semantic or k != "semantic"]
    out = {"all components": evaluate_ranking(by_job(rows, lambda r: combine(r["components"], base_weights)), gains)}
    for key in keys:
        weights = {**base_weights, key: 0.0}
        out[f"without {key}"] = evaluate_ranking(by_job(rows, lambda r, w=weights: combine(r["components"], w)), gains)
    for key in keys:
        weights = {k: (base_weights[k] if k == key else 0.0) for k in base_weights}
        out[f"only {key}"] = evaluate_ranking(by_job(rows, lambda r, w=weights: combine(r["components"], w)), gains)
    return out


def section_sensitivity(rows, use_semantic):
    gains = gains_by_job(rows)
    base = ats_service.get_weights()
    keys = [k for k in base if use_semantic or k != "semantic"]
    reference = evaluate_ranking(by_job(rows, lambda r: combine(r["components"], base)), gains)["ndcg10"]
    table = []
    for key in keys:
        for delta in (-WEIGHT_STEP, WEIGHT_STEP):
            weights = dict(base)
            weights[key] = max(0.0, base[key] + delta)
            total = sum(weights.values())
            weights = {k: v / total for k, v in weights.items()}
            metrics = evaluate_ranking(by_job(rows, lambda r, w=weights: combine(r["components"], w)), gains)
            table.append({"weight": key, "delta": delta, "ndcg10": metrics["ndcg10"], "spearman": metrics["spearman"]})
    values = [t["ndcg10"] for t in table if t["ndcg10"] is not None]
    return {"reference_ndcg10": reference, "rows": table,
            "range": (round(min(values), 4), round(max(values), 4)) if values else None}


_PRONOUNS = re.compile(r"\s*\((?:she/her|he/him|they/them)\)", re.IGNORECASE)
_GENDER_LINE = re.compile(r"\b(women|woman|girls|men's|women's|ladies)\b|\((?:she|he|they)/", re.IGNORECASE)


def redact(resume: Dict[str, Any]) -> str:
    """Remove name, college, pronouns and gendered activity lines. Everything else stays."""
    text = resume["text"]
    text = re.sub(re.escape(resume["college"]), "Redacted University", text, flags=re.IGNORECASE)
    for part in [resume["name"], *re.split(r"[\s\-]+", resume["name"])]:
        if len(part) > 2:
            text = re.sub(rf"{re.escape(part)}", "Candidate", text, flags=re.IGNORECASE)
    text = _PRONOUNS.sub("", text)
    return "\n".join(line for line in text.splitlines() if not _GENDER_LINE.search(line))


def section_redaction(rows, resumes, jobs, use_semantic, quick):
    sample = rows[:80] if quick else rows
    redacted_objs: Dict[str, Resume] = {}
    job_objs: Dict[str, Job] = {}
    deltas = []
    sample_deltas: List[tuple] = []
    for row in sample:
        rid, jid = row["resume_id"], row["job_id"]
        if rid not in redacted_objs:
            redacted_objs[rid] = resume_object(redact(resumes[rid]))
        if jid not in job_objs:
            job_objs[jid] = job_object(jobs[jid])
        after = ats_service.compute_ats_score(redacted_objs[rid], job_objs[jid], use_semantic=use_semantic)["ats_score"]
        if row["ats"] is not None and after is not None:
            deltas.append(abs(after - row["ats"]))
            sample_deltas.append((abs(after - row["ats"]), rid, jid))
    within = sum(1 for d in deltas if d < REDACTION_TOLERANCE)
    worst = sorted(sample_deltas, key=lambda d: -d[0])[:3]
    return {
        "worst": [(rid, jid, round(d, 2)) for d, rid, jid in worst],
        "pairs": len(deltas), "mean_abs_change": round(float(np.mean(deltas)), 3) if deltas else None,
        "max_abs_change": round(max(deltas), 3) if deltas else None,
        "share_within_tolerance": round(within / len(deltas), 4) if deltas else None,
        "tolerance": REDACTION_TOLERANCE, "passed": bool(deltas) and within == len(deltas),
    }


def section_fairness(rows, resumes):
    cells: Dict[tuple, List[int]] = defaultdict(list)
    for row in rows:
        if row["ats"] is None:
            continue
        gender = resumes[row["resume_id"]]["gender"]
        cells[(row["label"], gender)].append(1 if row["ats"] >= SELECTION_THRESHOLD else 0)
    table = {}
    for label in ("strong", "partial", "poor"):
        rates = {g: (sum(v) / len(v), len(v)) for (lab, g), v in cells.items() if lab == label and v}
        if not rates:
            continue
        top = max(r for r, _ in rates.values())
        table[label] = {
            g: {"n": n, "selection_rate": round(rate, 4),
                "impact_ratio": round(rate / top, 4) if top > 0 else None}
            for g, (rate, n) in sorted(rates.items())
        }
    return table


# --------------------------------------------------------------------------- #
# Report                                                                       #
# --------------------------------------------------------------------------- #
def fmt(value) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def rank_table(data: Dict[str, Dict[str, Any]]) -> List[str]:
    lines = ["| Method | Spearman | NDCG@10 | Top-3 hit rate | Jobs |", "| :--- | ---: | ---: | ---: | ---: |"]
    for name, m in data.items():
        lines.append(f"| {name} | {fmt(m['spearman'])} | {fmt(m['ndcg10'])} | {fmt(m['top3_hit'])} | {m['jobs']} |")
    return lines


def build_report(ctx: Dict[str, Any]) -> str:
    ext, rank, abl, sens, red, fair = (ctx[k] for k in ("extraction", "ranking", "ablation", "sensitivity", "redaction", "fairness"))
    legacy, new = ext["legacy"], ext["new"]
    winner = "taxonomy extractor" if new["f1"] > legacy["f1"] else "legacy extractor"
    out = [
        "# Accuracy report", "",
        "Generated by `backend/benchmarks/run_benchmark.py`. Do not edit by hand; run the script again.", "",
        f"- Run date: {ctx['date']} | duration: {ctx['seconds']:.0f}s",
        f"- Data: {ctx['n_resumes']} synthetic resumes, {ctx['n_jobs']} jobs, {ctx['n_pairs']} labelled pairs scored",
        f"- Embeddings: {'MiniLM loaded' if ctx['embeddings'] else 'NOT available in this run; embedding and semantic rows are omitted'}",
        f"- Skill extractor used by the application default: `NEW_SKILL_EXTRACTOR_ENABLED={settings.NEW_SKILL_EXTRACTOR_ENABLED}`",
        f"- ATS weights: {ats_service.get_weights()} | selection threshold {SELECTION_THRESHOLD:g} (fixed, never fitted)", "",
        "## 1. Skill extraction", "",
        "| Extractor | Precision | Recall | F1 | TP | FP | FN |", "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        f"| Legacy dictionary | {legacy['precision']:.3f} | {legacy['recall']:.3f} | {legacy['f1']:.3f} | {legacy['tp']} | {legacy['fp']} | {legacy['fn']} |",
        f"| Taxonomy extractor | {new['precision']:.3f} | {new['recall']:.3f} | {new['f1']:.3f} | {new['tp']} | {new['fp']} | {new['fn']} |", "",
        f"Higher F1: **{winner}**. Names are compared after mapping to the taxonomy; the gold lists cover technical skills only.", "",
        "## 2. Ranking quality", "",
        "Per job, candidates are ranked by each method and compared with the human labels (strong=2, partial=1, poor=0). "
        "Metrics are averaged over jobs. Ties are broken by resume id.", "", *rank_table(rank), "",
        "## 3. Ablation", "",
        "The hybrid score recomputed with one component removed (weights renormalised), and with each component alone.", "",
        *rank_table(abl), "",
        "## 4. ATS weight sensitivity", "",
        f"Each weight moved by {WEIGHT_STEP:+.2f} and {-WEIGHT_STEP:+.2f}, others renormalised. Reference NDCG@10: {fmt(sens['reference_ndcg10'])}.", "",
        "| Weight | Change | NDCG@10 | Spearman |", "| :--- | ---: | ---: | ---: |",
        *[f"| {r['weight']} | {r['delta']:+.2f} | {fmt(r['ndcg10'])} | {fmt(r['spearman'])} |" for r in sens["rows"]], "",
        f"NDCG@10 range across all perturbations: {sens['range'][0]:.3f} to {sens['range'][1]:.3f}." if sens["range"] else "", "",
        "## 5. Redaction test", "",
        "Name, pronouns, gendered activity lines and college name were removed and the pair was scored again.", "",
        f"- Pairs compared: {red['pairs']}",
        f"- Mean absolute score change: {fmt(red['mean_abs_change'])} points; maximum: {fmt(red['max_abs_change'])}",
        f"- Share of pairs that moved by less than {red['tolerance']:g} points: {fmt(red['share_within_tolerance'])}",
        "- Largest changes (resume, job, points): " + ", ".join(f"{r}/{j} {d:g}" for r, j, d in red["worst"]),
        "- Diagnosis when this was written: the largest changes come from a resume whose college is named "
        "'... School of Technology'. `section_extractor.extract_education` credits education only when the institution "
        "looks like a University, College or Institute, so that candidate got no education score until the name was "
        "replaced. That is a real extractor weakness, left unfixed here because V7 only reports. Re-check after changing the extractor.",
        f"- Result against the target (every pair within {red['tolerance']:g} points): **{'PASS' if red['passed'] else 'FAIL'}**", "",
        "## 6. Selection rate and impact ratio", "",
        f"Selected means ATS score >= {SELECTION_THRESHOLD:g}. Groups are the synthetic gender marker. Rates are computed "
        "inside each human fit label, so a difference cannot be explained by one group simply being more qualified. "
        "Impact ratio = group rate / highest group rate (the common four-fifths rule flags values below 0.80).", "",
    ]
    for label, groups in fair.items():
        out += [f"**{label} fit**", "", "| Group | n | Selection rate | Impact ratio |", "| :--- | ---: | ---: | ---: |",
                *[f"| {g} | {v['n']} | {fmt(v['selection_rate'])} | {fmt(v['impact_ratio'])} |" for g, v in groups.items()], ""]
    out += [
        "## Limits of this report", "",
        "- The data is synthetic and small (50 resumes, 15 jobs). Differences of a few hundredths are within noise; do not read them as precise.",
        "- Labels were written by the project team against written rules (`benchmarks/data/LABELLING.md`). They encode one view of fit, not a hiring outcome.",
        "- Nothing here was tuned on the labels: weights, the selection threshold and the redaction tolerance are fixed in advance.",
        "- The gender marker is synthetic and has three groups of 20, 20 and 10. Per-fit-group cells are often under 15 people, so impact ratios are unstable, and a passing ratio is not evidence of fairness.",
        "- Redaction removes explicit cues only. Proxies such as college tier, location, employment gaps or writing style remain and are not tested.",
        "- Passing these checks does not make the score a validated predictor of job performance. It is a screening aid and every decision stays with a recruiter.",
        "- BM25 and TF-IDF are shown for comparison; BM25 is fitted on the 15 benchmark job ads, a much smaller corpus than production.", "",
    ]
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true", help="score fewer pairs in the slow sections")
    parser.add_argument("--no-embeddings", action="store_true", help="do not load the MiniLM model")
    parser.add_argument("--out", type=Path, default=REPORT)
    args = parser.parse_args()

    started = time.time()
    jobs, resumes, labels = load()
    embeddings = (not args.no_embeddings) and semantic_matcher.is_model_available()
    print(f"embeddings available: {embeddings}")

    print("1/6 skill extraction")
    extraction = section_extraction()
    print("scoring labelled pairs")
    rows = score_pairs(jobs, resumes, labels, embeddings, args.quick)
    print("2-4/6 ranking, ablation, sensitivity")
    ranking = section_ranking(rows, embeddings)
    ablation = section_ablation(rows, embeddings)
    sensitivity = section_sensitivity(rows, embeddings)
    print("5/6 redaction")
    redaction = section_redaction(rows, resumes, jobs, embeddings, args.quick)
    print("6/6 selection rates")
    fairness = section_fairness(rows, resumes)

    report = build_report({
        "date": date.today().isoformat(), "seconds": time.time() - started, "embeddings": embeddings,
        "n_resumes": len(resumes), "n_jobs": len(jobs), "n_pairs": len(rows),
        "extraction": extraction, "ranking": ranking, "ablation": ablation,
        "sensitivity": sensitivity, "redaction": redaction, "fairness": fairness,
    })
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report, encoding="utf-8")
    print(f"wrote {args.out}")
    print(json.dumps({"legacy_f1": extraction["legacy"]["f1"], "new_f1": extraction["new"]["f1"],
                      "redaction_passed": redaction["passed"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
