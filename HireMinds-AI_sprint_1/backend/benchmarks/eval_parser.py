"""
Parser accuracy on the messy generated corpus and on the 50 hand-written resumes.

    python benchmarks/eval_parser.py             # summary
    python benchmarks/eval_parser.py -v          # plus the worst misses per field

Gold comes from ``gen_corpus.py`` (known by construction) and ``resumes.json`` (hand labelled).
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
logging.disable(logging.WARNING)

from app.resume_ai import parse  # noqa: E402
from app.services.skill_taxonomy import load_taxonomy  # noqa: E402

TAX = load_taxonomy()


def canon(names):
    return {TAX.canonical(n) or n for n in names}

DATA = ROOT / "benchmarks" / "data"
TODAY = date.today()


def norm(s: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def gold_months(entries: List[Dict[str, Any]]) -> int:
    spans = []
    for e in entries:
        sy, sm = map(int, e["start"].split("-"))
        if e["end"]:
            ey, em = map(int, e["end"].split("-"))
        else:
            ey, em = TODAY.year, TODAY.month
        spans.append(((sy, sm), (ey, em)))
    spans.sort()
    total, cs, ce = 0, None, None
    month_count = lambda a, b: max(0, (b[0] - a[0]) * 12 + b[1] - a[1] + 1)  # noqa: E731
    for s, e in spans:
        nxt = (ce[0] + 1, 1) if ce and ce[1] == 12 else ((ce[0], ce[1] + 1) if ce else None)
        if ce is None or s > nxt:
            if ce is not None:
                total += month_count(cs, ce)
            cs, ce = s, e
        elif e > ce:
            ce = e
    if ce is not None:
        total += month_count(cs, ce)
    return total


def prf(tp: int, fp: int, fn: int):
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def eval_corpus(verbose: bool) -> Dict[str, Any]:
    corpus = json.loads((DATA / "messy_corpus.json").read_text(encoding="utf-8"))
    m = Counter()
    misses = defaultdict(list)
    by_layout = defaultdict(lambda: Counter())
    for item in corpus:
        g, st = item["gold"], item["style"]
        out = parse(item["text"], TODAY)
        year_only = st["date_style"] == "yyyy"
        # ---- experience total
        gm, pm = gold_months(g["experience"]), out["total_experience_months"]
        tol = 2 if not year_only else 12 * max(1, len(g["experience"]))
        ok = abs(gm - pm) <= tol
        m["months_ok"] += ok
        m["months_n"] += 1
        by_layout[st["job_layout"]]["ok"] += ok
        by_layout[st["job_layout"]]["n"] += 1
        if not ok:
            misses["months"].append((item["id"], st["job_layout"], st["date_style"], gm, pm))
        # ---- entries (matched on start month when dates carry months)
        gold_e, par_e = g["experience"], out["experience"]
        m["entries_gold"] += len(gold_e)
        m["entries_parsed"] += len(par_e)
        if year_only:
            m["entries_matched"] += min(len(gold_e), len(par_e))
            m["entries_matched_gold"] += min(len(gold_e), len(par_e))
        else:
            used = set()
            for ge in gold_e:
                for k, pe in enumerate(par_e):
                    if k not in used and pe["start"] == ge["start"]:
                        used.add(k)
                        m["entries_matched"] += 1
                        m["title_ok"] += norm(ge["title"]) == norm(pe["title"]) or norm(ge["title"]) in norm(pe["title"]) or norm(pe["title"]) in norm(ge["title"]) and bool(norm(pe["title"]))
                        m["company_ok"] += norm(ge["company"]) == norm(pe["company"]) or (bool(norm(pe["company"])) and norm(pe["company"]) in norm(ge["company"]))
                        if not (norm(ge["company"]) == norm(pe["company"])):
                            misses["company"].append((item["id"], st["job_layout"], ge["company"], pe["company"]))
                        if not (norm(ge["title"]) == norm(pe["title"])):
                            misses["title"].append((item["id"], st["job_layout"], ge["title"], pe["title"]))
                        break
        # ---- education
        ge_levels = [e["level"] for e in g["education"]]
        pe_levels = [e["level"] for e in out["education"]]
        m["edu_n"] += 1
        order = ["high_school", "diploma", "bachelor", "master", "doctorate"]
        gh = max((("doctorate" if l == "phd" else l) for l in ge_levels), key=order.index)
        ph = max(pe_levels, key=order.index, default=None)
        m["edu_highest_ok"] += gh == ph
        if gh != ph:
            misses["edu"].append((item["id"], st["edu_layout"], gh, ph, [e["degree"] for e in out["education"]]))
        for e in g["education"]:
            lvl = "doctorate" if e["level"] == "phd" else e["level"]
            m["edu_entries_gold"] += 1
            hit = next((x for x in out["education"] if x["level"] == lvl), None)
            m["edu_entries_found"] += hit is not None
            m["edu_year_ok"] += bool(hit and hit.get("end_year") == e["end_year"])
        m["edu_entries_parsed"] += len(out["education"])
        # ---- projects
        gp = {norm(p["title"]) for p in g["projects"]}
        pp = {norm(p["title"]) for p in out["projects"]}
        m["proj_tp"] += len(gp & pp)
        m["proj_fp"] += len(pp - gp)
        m["proj_fn"] += len(gp - pp)
        if gp != pp:
            misses["projects"].append((item["id"], st["proj_layout"], sorted(gp), sorted(pp)))
        for p in g["projects"]:
            hit = next((x for x in out["projects"] if norm(x["title"]) == norm(p["title"])), None)
            if hit:
                gt, pt = set(p["tech"]), set(hit["tech_stack"])
                m["tech_tp"] += len(gt & pt)
                m["tech_fp"] += len(pt - gt)
                m["tech_fn"] += len(gt - pt)
        # ---- skills
        gs = canon(g["skills"])
        # A skill that only a certification title implies is real evidence the gold list leaves out on purpose.
        ps = {x["name"] for x in out["skills"] if (x["tier"] == "tech" and x["sections"] != ["certifications"]) or x["name"] in gs}
        m["sk_tp"] += len(gs & ps)
        m["sk_fp"] += len(ps - gs)
        m["sk_fn"] += len(gs - ps)
        if gs != ps:
            misses["skills_fp"].extend((item["id"], x) for x in sorted(ps - gs))
            misses["skills_fn"].extend((item["id"], x) for x in sorted(gs - ps))
        # ---- certs
        m["cert_gold"] += len(g["certs"])
        m["cert_found"] += sum(any(norm(c) in norm(x["name"]) or norm(x["name"]) in norm(c) for x in out["certifications"]) for c in g["certs"])
        # ---- contact
        m["name_ok"] += norm(out["contact"].get("name")) == norm(item["name"])
        m["email_ok"] += bool(out["contact"].get("email"))
    return {"m": m, "misses": misses, "by_layout": by_layout, "n": len(corpus)}


def eval_hand_written() -> Dict[str, Any]:
    rows = json.loads((DATA / "resumes.json").read_text(encoding="utf-8"))
    tp = fp = fn = 0
    years_ok = 0
    edu_found = 0
    proj_found = 0
    fp_names, fn_names = Counter(), Counter()
    for r in rows:
        out = parse(r["text"], TODAY)
        gs, ps = canon(r["gold_skills"]), {x["name"] for x in out["skills"] if x["tier"] == "tech" and not x["is_soft"]}
        tp, fp, fn = tp + len(gs & ps), fp + len(ps - gs), fn + len(gs - ps)
        fp_names.update(ps - gs)
        fn_names.update(gs - ps)
        years = max(out["total_experience_years"], out["claimed_experience_years"] or 0)
        years_ok += abs(years - r["years_experience"]) <= 0.7
        edu_found += bool(out["education"])
        proj_found += bool(out["projects"])
    return {"tp": tp, "fp": fp, "fn": fn, "years_ok": years_ok, "n": len(rows), "edu_found": edu_found, "proj_found": proj_found,
            "fp_names": fp_names, "fn_names": fn_names}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    c = eval_corpus(args.verbose)
    m, n = c["m"], c["n"]
    pct = lambda a, b: f"{100 * a / b:.1f}%" if b else "n/a"  # noqa: E731
    print(f"== messy corpus ({n} resumes)")
    print(f"experience total within tolerance: {pct(m['months_ok'], m['months_n'])}")
    for layout, cnt in sorted(c["by_layout"].items()):
        print(f"    layout {layout:13s} {pct(cnt['ok'], cnt['n'])} of {cnt['n']}")
    print(f"experience entries: gold {m['entries_gold']} parsed {m['entries_parsed']} matched {m['entries_matched']}"
          f" | title ok {pct(m['title_ok'], m['entries_matched'])} company ok {pct(m['company_ok'], m['entries_matched'])}")
    print(f"education highest level exact: {pct(m['edu_highest_ok'], m['edu_n'])} | entries found {pct(m['edu_entries_found'], m['edu_entries_gold'])}"
          f" | end year ok {pct(m['edu_year_ok'], m['edu_entries_gold'])} | parsed extra {m['edu_entries_parsed'] - m['edu_entries_found']}")
    p, r, f = prf(m["proj_tp"], m["proj_fp"], m["proj_fn"])
    print(f"projects: P {p:.3f} R {r:.3f} F1 {f:.3f} | tech stack F1 {prf(m['tech_tp'], m['tech_fp'], m['tech_fn'])[2]:.3f}")
    p, r, f = prf(m["sk_tp"], m["sk_fp"], m["sk_fn"])
    print(f"skills: P {p:.3f} R {r:.3f} F1 {f:.3f}")
    print(f"certifications found {pct(m['cert_found'], m['cert_gold'])} | name {pct(m['name_ok'], n)} | email {pct(m['email_ok'], n)}")
    h = eval_hand_written()
    p, r, f = prf(h["tp"], h["fp"], h["fn"])
    print(f"\n== hand-written 50: skills P {p:.3f} R {r:.3f} F1 {f:.3f} | years within 0.7 {pct(h['years_ok'], h['n'])}"
          f" | education found {pct(h['edu_found'], h['n'])} | projects found {pct(h['proj_found'], h['n'])}")
    if args.verbose:
        for key in ("months", "company", "title", "edu", "projects"):
            print(f"\n-- {key} misses ({len(c['misses'][key])})")
            for row in c["misses"][key][:14]:
                print("  ", row)
        print("\n-- most common false-positive skills:", Counter(x[1] for x in c["misses"]["skills_fp"]).most_common(15))
        print("-- most common missed skills:", Counter(x[1] for x in c["misses"]["skills_fn"]).most_common(15))
        print("-- hand-written FP:", h["fp_names"].most_common(12))
        print("-- hand-written FN:", h["fn_names"].most_common(12))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
