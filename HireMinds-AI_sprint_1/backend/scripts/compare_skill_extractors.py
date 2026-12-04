"""
Compare the legacy and the taxonomy-driven skill extractors on the V1 benchmark.

    python scripts/compare_skill_extractors.py [--embeddings] [--json]

Gold skills come from benchmarks/data/resumes.json. Names are compared after
mapping both sides through the taxonomy, so "k8s" in the gold list and
"Kubernetes" in an extractor result count as the same skill.
Offline by default; --embeddings also loads the MiniLM model.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services import skill_extractor, skill_extractor_v2  # noqa: E402
from app.services.skill_taxonomy import load_taxonomy  # noqa: E402

DATA = ROOT / "benchmarks" / "data" / "resumes.json"


def _canon(names, taxonomy):
    return {taxonomy.canonical(n) or n for n in names}


def score(extractor, resumes, taxonomy):
    tp = fp = fn = 0
    for resume in resumes:
        gold = _canon(resume["gold_skills"], taxonomy)
        # The benchmark gold lists technical skills only (see LABELLING.md), so
        # soft skills the new extractor also finds are not counted against it.
        found = {s for s in _canon(extractor(resume["text"]), taxonomy)
                 if taxonomy.category_of(s) != "Professional Skills"}
        tp += len(gold & found)
        fp += len(found - gold)
        fn += len(gold - found)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
            "tp": tp, "fp": fp, "fn": fn}


def run(use_embeddings: bool = False, data_path: Path = DATA) -> dict:
    resumes = json.loads(data_path.read_text(encoding="utf-8"))
    taxonomy = load_taxonomy()
    new = lambda text: skill_extractor_v2.extract_skills(text, use_embeddings=use_embeddings)  # noqa: E731
    return {
        "resumes": len(resumes),
        "legacy": score(skill_extractor.extract_skills_legacy, resumes, taxonomy),
        "new": score(new, resumes, taxonomy),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embeddings", action="store_true", help="also use the MiniLM embedding match")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = parser.parse_args()
    if not DATA.exists():
        print(f"Benchmark data not found at {DATA}", file=sys.stderr)
        return 1
    result = run(args.embeddings)
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    print(f"Skill extraction on {result['resumes']} benchmark resumes")
    print(f"{'extractor':<10} {'precision':>10} {'recall':>8} {'f1':>8} {'tp':>6} {'fp':>6} {'fn':>6}")
    for name in ("legacy", "new"):
        r = result[name]
        print(f"{name:<10} {r['precision']:>10.3f} {r['recall']:>8.3f} {r['f1']:>8.3f} "
              f"{r['tp']:>6} {r['fp']:>6} {r['fn']:>6}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
