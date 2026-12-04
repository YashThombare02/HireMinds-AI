"""Check the parser against the hand-written resumes in wild_cases.py:  python benchmarks/eval_wild.py [-v]"""
from __future__ import annotations

import logging
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmarks"))
logging.disable(logging.WARNING)

from app.resume_ai import parse  # noqa: E402
from wild_cases import CASES  # noqa: E402

TODAY = date(2026, 12, 4)  # the dates in the cases were written against this day


def check(case):
    out = parse(case["text"], TODAY)
    fails = []
    entries = out["experience"]
    for title, company, start, end in case["entries"]:
        hit = next((e for e in entries if company.lower() in (e.get("company") or "").lower()
                    or (company.lower() in case["text"].lower() and company.lower() in " ".join(e.get("description", [])).lower() and False)), None)
        if hit is None:
            hit = next((e for e in entries if e["start"] == start), None)
        if hit is None:
            fails.append(f"entry not found: {title} @ {company} ({start})")
            continue
        if title.lower() not in (hit.get("title") or "").lower():
            fails.append(f"title: want ~{title!r} got {hit.get('title')!r}")
        if company.lower() not in (hit.get("company") or "").lower():
            fails.append(f"company: want ~{company!r} got {hit.get('company')!r}")
        if hit["start"] != start:
            fails.append(f"start: want {start} got {hit['start']} ({company})")
        if end == "present":
            if not hit["is_current"]:
                fails.append(f"end: want present got {hit['end']} ({company})")
        elif hit["end"] != end:
            fails.append(f"end: want {end} got {hit['end']} ({company})")
    if len(entries) != len(case["entries"]):
        fails.append(f"entry count: want {len(case['entries'])} got {len(entries)} {[(e['title'], e['company']) for e in entries]}")
    lo, hi = case["years"]
    yrs = out["total_experience_years"]
    if not lo <= yrs <= hi:
        fails.append(f"years: want {lo}-{hi} got {yrs}")
    hl = (out["highest_education"] or {}).get("level")
    if case["level"] and hl != case["level"]:
        fails.append(f"highest level: want {case['level']} got {hl} {[e['degree'] for e in out['education']]}")
    if len(out["projects"]) != case["projects"]:
        fails.append(f"projects: want {case['projects']} got {[p['title'] for p in out['projects']]}")
    names = set(out["skill_names"])
    miss = [s for s in case["skills"] if s not in names]
    if miss:
        fails.append(f"skills missing: {miss}")
    extra = [s for s in case["not_skills"] if s in names]
    if extra:
        fails.append(f"skills wrongly found: {extra}")
    return out, fails


def main() -> int:
    verbose = "-v" in sys.argv
    total = bad = 0
    for case in CASES:
        out, fails = check(case)
        total += 1
        bad += bool(fails)
        print(f"{'PASS' if not fails else 'FAIL'}  {case['id']}")
        for f in fails:
            print("      -", f)
        if verbose and fails:
            for e in out["experience"]:
                print("        exp:", e["title"], "|", e["company"], e["start"], e["end"])
            for e in out["education"]:
                print("        edu:", e["degree"], e["level"], e["institution"], e["end_year"], e["grade"])
    print(f"\n{total - bad}/{total} resumes fully correct")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
