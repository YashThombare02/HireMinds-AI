"""Render generated resumes to real PDFs (single and two-column), extract with the app's PDF reader, parse, compare."""
from __future__ import annotations

import json
import logging
import sys
from datetime import date
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmarks"))
logging.disable(logging.WARNING)

from app.resume_ai import parse  # noqa: E402
from app.services.pdf_parser import extract_text_from_pdf  # noqa: E402
from eval_parser import canon, gold_months  # noqa: E402

TODAY = date.today()
LEFT_KEYS = ("contact", "skills", "education", "certifications")


def render(blocks, two_column: bool) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=1500)
    fs = 8.5

    def put(rect, lines):
        text = "\n".join(lines)
        rc = page.insert_textbox(rect, text, fontsize=fs, fontname="helv")
        if rc < 0:
            raise RuntimeError("overflow")

    if not two_column:
        lines = []
        for k in ("contact", "summary", "skills", "experience", "projects", "education", "certifications"):
            if blocks.get(k):
                lines += blocks[k] + [""]
        put(fitz.Rect(40, 40, 555, 1450), lines)
    else:
        left = [l for k in LEFT_KEYS if blocks.get(k) for l in blocks[k] + [""]]
        right = [l for k in ("summary", "experience", "projects") if blocks.get(k) for l in blocks[k] + [""]]
        put(fitz.Rect(30, 40, 200, 1450), left)
        put(fitz.Rect(230, 40, 565, 1450), right)
    return doc.tobytes()


def main():
    corpus = json.loads((ROOT / "benchmarks" / "data" / "messy_corpus.json").read_text(encoding="utf-8"))
    stats = {"single": [0, 0, 0, 0], "two": [0, 0, 0, 0]}
    shown = 0
    for i, item in enumerate(corpus[:80]):
        two = i % 2 == 1
        key = "two" if two else "single"
        try:
            pdf = render(item["blocks"], two)
            text = extract_text_from_pdf(pdf)
        except Exception as exc:  # noqa: BLE001
            print("render/extract failed", item["id"], exc)
            continue
        out = parse(text, TODAY)
        g = item["gold"]
        yo = item["style"]["date_style"] == "yyyy"
        gm = gold_months(g["experience"])
        ok_months = abs(gm - out["total_experience_months"]) <= (2 if not yo else 12 * max(1, len(g["experience"])))
        gs, ps = canon(g["skills"]), {x["name"] for x in out["skills"] if x["tier"] == "tech" and x["sections"] != ["certifications"]}
        recall = len(gs & ps) / len(gs) if gs else 1
        order = ["high_school", "diploma", "bachelor", "master", "doctorate"]
        gh = max((("doctorate" if e["level"] == "phd" else e["level"]) for e in g["education"]), key=order.index)
        ok_edu = gh == (out["highest_education"] or {}).get("level")
        st = stats[key]
        st[0] += 1
        st[1] += ok_months
        st[2] += ok_edu
        st[3] += recall
        if not ok_months and shown < 6:
            shown += 1
            print("MONTHS MISS", item["id"], key, item["style"]["job_layout"], item["style"]["date_style"], gm, out["total_experience_months"])
            print(text[:600].replace("\n", " / "))
    for key, (n, m, e, r) in stats.items():
        print(f"{key:6s} n={n} months_ok={m / n:.0%} edu_ok={e / n:.0%} skill_recall={r / n:.3f}")


if __name__ == "__main__":
    main()
