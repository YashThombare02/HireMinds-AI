"""Does the readiness check see what it should? Renders generated resumes as single- and two-column PDFs and checks detection."""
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

from app.resume_ai import parse, readiness  # noqa: E402
from app.services.pdf_parser import extract_text_from_pdf  # noqa: E402
from eval_pdf import render  # noqa: E402


def with_header_contact(blocks) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((40, 20), " | ".join(blocks["contact"][:2]), fontsize=8)  # inside the top margin
    body = [l for k in ("summary", "skills", "experience", "education") if blocks.get(k) for l in blocks[k] + [""]]
    page.insert_textbox(fitz.Rect(40, 60, 555, 800), "\n".join(body), fontsize=8, fontname="helv")
    return doc.tobytes()


def scanned(blocks) -> bytes:
    src = fitz.open(stream=render(blocks, False), filetype="pdf")
    pix = src[0].get_pixmap(dpi=60)
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, pixmap=pix)
    return doc.tobytes()


def main():
    corpus = json.loads((ROOT / "benchmarks" / "data" / "messy_corpus.json").read_text(encoding="utf-8"))[:60]
    stats = {"single": {"n": 0, "cols_flagged": 0, "score": 0.0}, "two": {"n": 0, "cols_flagged": 0, "score": 0.0}}
    hf = {"n": 0, "flagged": 0}
    scan = {"n": 0, "flagged": 0}
    for i, item in enumerate(corpus):
        blocks = item["blocks"]
        try:
            for kind, two in (("single", False), ("two", True)):
                pdf = render(blocks, two)
                text = extract_text_from_pdf(pdf)
                rep = readiness.assess(text, parse(text, date.today()), readiness.inspect_pdf(pdf))
                s = stats[kind]
                s["n"] += 1
                s["score"] += rep["score"]
                s["cols_flagged"] += any(c["id"] == "multi_column" and c["status"] == "fail" for c in rep["checks"])
            pdf = with_header_contact(blocks)
            text = extract_text_from_pdf(pdf)
            rep = readiness.assess(text, parse(text, date.today()), readiness.inspect_pdf(pdf))
            hf["n"] += 1
            hf["flagged"] += any(c["id"] == "header_footer" and c["status"] == "fail" for c in rep["checks"])
            if i < 20:
                pdf = scanned(blocks)
                rep = readiness.assess("", parse("", date.today()), readiness.inspect_pdf(pdf))
                scan["n"] += 1
                scan["flagged"] += any(c["id"] in ("text_layer", "scanned_pages") and c["status"] == "fail" for c in rep["checks"])
        except Exception as exc:  # noqa: BLE001
            print("skip", item["id"], type(exc).__name__, exc)
    for k, s in stats.items():
        print(f"{k:7} n={s['n']} multi-column flagged {s['cols_flagged']}/{s['n']}  mean readiness {s['score'] / max(1, s['n']):.1f}")
    print(f"contact in header flagged {hf['flagged']}/{hf['n']}")
    print(f"scanned page flagged {scan['flagged']}/{scan['n']}")
    plain = [readiness.assess(i["text"], parse(i["text"], date.today())) for i in corpus]
    print("text-only mean readiness", round(sum(p["score"] for p in plain) / len(plain), 1))


if __name__ == "__main__":
    main()
