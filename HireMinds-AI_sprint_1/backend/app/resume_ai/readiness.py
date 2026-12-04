"""
Resume readiness: will an applicant tracking system read this file correctly, and is it written to be found?

This is deliberately separate from job fit (``scoring.py``). Fit asks "does this candidate suit this job";
readiness asks "can a parser see what the candidate wrote". It needs no job, so a candidate gets it on upload.

Two inputs: the extracted text plus the v3 parse (always available), and optionally a layout report taken
from the PDF itself (columns, tables, images, repeated header/footer text), which text alone cannot show.
Without a layout report the layout checks are left out and the score is taken over the checks that ran.

Every check is deterministic. The score is 100 minus severity penalties, a warning costing half a failure,
the approach used by the open-source ATS checkers Resume-Matcher and ats-screener (both reviewed before this
was written). Their per-vendor weightings were not adopted: they are not validated against anything.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List, Optional

READINESS_VERSION = "readiness-v1.0"
PENALTY = {"high": 20.0, "medium": 10.0, "low": 4.0}
IMPACT_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}

# Contact details inside a page header or footer are skipped by several parsers, so a name or phone that
# only appears there is invisible. These margins are the top and bottom height, in points (0.4 inch), where page headers and footers sit; body text starts below it.
MARGIN_POINTS = 30.0
MIN_TEXT_CHARS = 50
SPARSE_PAGE_CHARS = 200

_GARBLED = re.compile(r"\(cid:\d+\)|�|[\x00-\x08\x0b\x0c\x0e-\x1f]")
_EMAIL = re.compile(r"[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?:\+?\d[\d\s().-]{5,}\d)")
_YEAR = r"(?:19|20)\d{2}"
_MON = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DATE_STYLES = [
    ("iso", re.compile(rf"(?<![\d/])({_YEAR})[-/](\d{{1,2}})(?![\d/])")),
    ("numeric", re.compile(rf"(?<![\d/])(\d{{1,2}})[/.]({_YEAR})(?![\d/])")),
    ("month_name", re.compile(rf"(?<![A-Za-z]){_MON}\.?,?\s+{_YEAR}", re.IGNORECASE)),
    ("month_apostrophe", re.compile(rf"(?<![A-Za-z]){_MON}\.?\s*['’]\d{{2}}", re.IGNORECASE)),
]
_BARE_YEAR = re.compile(rf"(?<![\d/A-Za-z]){_YEAR}(?![\d/])")
_BULLET = re.compile(r"^\s*([-•*·▪►➤○●–—■‣])\s+")
_NUMBER = re.compile(r"\d")
_ACTION_VERBS = frozenset(
    "achieved accelerated administered analysed analyzed architected automated built coordinated created cut decreased delivered "
    "deployed designed developed directed drove eliminated engineered established executed expanded implemented improved increased "
    "integrated introduced launched led managed migrated mentored modernised modernized negotiated optimised optimized orchestrated "
    "owned reduced refactored resolved scaled shipped simplified spearheaded streamlined trained transformed wrote maintained tested "
    "collaborated contributed supported configured monitored investigated documented reviewed researched presented planned organised "
    "organized produced generated handled operated prepared performed conducted ran set took won made".split())


def _check(check_id: str, category: str, severity: str, status: str, message: str, fix: Optional[str] = None, **details: Any) -> Dict[str, Any]:
    return {"id": check_id, "category": category, "severity": severity, "status": status, "message": message, "fix": fix, "details": details}


# --------------------------------------------------------------------------- #
# Layout report from the PDF                                                   #
# --------------------------------------------------------------------------- #
def inspect_pdf(file_bytes: bytes) -> Optional[Dict[str, Any]]:
    """Layout facts about a PDF that its text cannot show. None if the file cannot be inspected."""
    try:
        import fitz  # PyMuPDF
    except Exception:  # noqa: BLE001 - layout is optional
        return None
    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception:  # noqa: BLE001
        return None
    try:
        pages: List[Dict[str, Any]] = []
        margin_lines: List[Counter] = [Counter(), Counter()]
        for page in doc:
            width, height = float(page.rect.width) or 1.0, float(page.rect.height) or 1.0
            blocks = [b for b in page.get_text("blocks") if len(b) >= 7 and b[6] == 0 and str(b[4]).strip()]
            text = page.get_text("text") or ""
            two_col = _has_columns(page, width)
            try:
                tables = [t for t in page.find_tables().tables if len(t.cells) >= 4]
            except Exception:  # noqa: BLE001 - table finder is best effort
                tables = []
            images = [i for i in page.get_image_info() if (i.get("width") or 0) * (i.get("height") or 0) > 40 * 40]
            top = " ".join(str(b[4]).strip() for b in blocks if b[3] <= MARGIN_POINTS)
            bottom = " ".join(str(b[4]).strip() for b in blocks if b[1] >= height - MARGIN_POINTS)
            if top:
                margin_lines[0][re.sub(r"\d+", "#", top.strip().lower())[:120]] += 1
            if bottom:
                margin_lines[1][re.sub(r"\d+", "#", bottom.strip().lower())[:120]] += 1
            pages.append({"chars": sum(1 for ch in text if not ch.isspace()), "two_column": two_col, "tables": len(tables),
                          "images": len(images), "top_text": top, "bottom_text": bottom})
        repeated = sum(1 for counter in margin_lines for _, n in counter.items() if n >= 2) if len(pages) >= 2 else 0
        return {"page_count": len(pages), "pages": pages, "repeated_margin_lines": repeated}
    except Exception:  # noqa: BLE001
        return None
    finally:
        doc.close()


def _has_columns(page, width: float) -> bool:
    """True when a vertical gutter splits many text lines into a left and a right column.

    Judged on lines, not blocks, because a column is often one block. Full-width lines cross every candidate
    gutter in a single-column page. Dates right-aligned beside job titles also leave a clear band, so a
    narrow right group that all ends at one edge is not counted as a column.
    """
    try:
        lines = [l["bbox"] for b in page.get_text("dict")["blocks"] if b.get("type") == 0 for l in b.get("lines", [])
                 if "".join(sp["text"] for sp in l["spans"]).strip()]
    except Exception:  # noqa: BLE001
        return False
    if len(lines) < 8:
        return False
    for step in range(25, 76, 3):
        x = width * step / 100.0
        left = [b for b in lines if b[2] <= x]
        right = [b for b in lines if b[0] >= x]
        crossing = len(lines) - len(left) - len(right)
        if len(left) < 4 or len(right) < 4 or crossing > max(2, len(lines) // 8):
            continue
        edge = max(b[2] for b in right)
        flush = sum(1 for b in right if edge - b[2] <= 2.0)
        if flush >= 0.8 * len(right) and max(b[2] - b[0] for b in right) < 0.3 * width:
            continue
        return True
    return False


# --------------------------------------------------------------------------- #
# Checks                                                                       #
# --------------------------------------------------------------------------- #
def _layout_checks(layout: Dict[str, Any], parsed: Dict[str, Any]) -> List[Dict[str, Any]]:
    pages = layout["pages"]
    n = len(pages)
    checks: List[Dict[str, Any]] = []
    cols = [i + 1 for i, p in enumerate(pages) if p["two_column"]]
    checks.append(_check("multi_column", "layout", "high", "fail" if cols else "pass",
                         "A multi-column layout was found." if cols else "Single-column layout.",
                         "Use one column. Parsers often read across both columns and mix up jobs and dates." if cols else None, pages=cols))
    tabs = [i + 1 for i, p in enumerate(pages) if p["tables"]]
    checks.append(_check("tables", "layout", "medium", "fail" if tabs else "pass",
                         "The resume contains tables." if tabs else "No tables.",
                         "Replace tables with plain lines. Text inside tables can be skipped or reordered." if tabs else None, pages=tabs))
    imgs = sum(p["images"] for p in pages)
    checks.append(_check("images", "layout", "low", "warn" if imgs else "pass",
                         f"{imgs} image(s) were found." if imgs else "No images.",
                         "Remove photos, logos and skill bars. Parsers cannot read text inside images." if imgs else None, count=imgs))
    sparse = [i + 1 for i, p in enumerate(pages) if p["images"] and p["chars"] < SPARSE_PAGE_CHARS]
    if sparse:
        checks.append(_check("scanned_pages", "extraction", "high", "fail" if len(sparse) == n else "warn",
                             "Some pages look scanned: they hold images and almost no text.",
                             "Export the resume as a text-based PDF instead of scanning or screenshotting it.", pages=sparse))
    contact = parsed.get("contact") or {}
    margin_text = " ".join(p["top_text"] + " " + p["bottom_text"] for p in pages)
    in_margin = bool(_EMAIL.search(margin_text) or (contact.get("phone") and re.sub(r"\D", "", contact["phone"]) in re.sub(r"\D", "", margin_text)))
    hf_status = "fail" if in_margin else ("warn" if layout.get("repeated_margin_lines") else "pass")
    checks.append(_check("header_footer", "layout", "high" if in_margin else "low", hf_status,
                         "Contact details sit in the page header or footer." if in_margin else
                         ("Text repeats in the page margins." if hf_status == "warn" else "Nothing important sits in headers or footers."),
                         "Move contact details into the body. Many parsers skip headers and footers." if hf_status != "pass" else None))
    checks.append(_check("page_count", "layout", "low", "pass" if n <= 2 else "warn",
                         f"{n} page(s)." if n <= 2 else f"The resume is {n} pages long.",
                         "Keep it to one or two pages; trim older or less relevant roles." if n > 2 else None, pages=n))
    return checks


def _date_styles(text: str) -> Counter:
    styles: Counter = Counter()
    taken: List[range] = []
    for name, pat in _DATE_STYLES:
        for m in pat.finditer(text):
            if any(m.start() in r for r in taken):
                continue
            taken.append(range(m.start(), m.end()))
            styles[name] += 1
    for m in _BARE_YEAR.finditer(text):
        if not any(m.start() in r for r in taken):
            styles["year_only"] += 1
    return styles


def _bullets(parsed: Dict[str, Any]) -> List[str]:
    return [line for e in parsed.get("experience", []) for line in e.get("description", []) if len(line.split()) >= 4]


def _content_checks(text: str, parsed: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    visible = sum(1 for ch in text if not ch.isspace())
    checks.append(_check("text_layer", "extraction", "high", "pass" if visible >= MIN_TEXT_CHARS else "fail",
                         "The file has readable text." if visible >= MIN_TEXT_CHARS else "Almost no text could be read from the file.",
                         "Upload a text-based PDF or Word file, not an image." if visible < MIN_TEXT_CHARS else None, characters=visible))
    if visible < MIN_TEXT_CHARS:
        return checks
    garbled = len(_GARBLED.findall(text))
    ratio = garbled / visible
    status = "fail" if ratio > 0.05 else "warn" if ratio > 0.005 else "pass"
    checks.append(_check("garbled_text", "extraction", "high", status, "Some text came out garbled." if status != "pass" else "No garbled characters.",
                         "Re-export the PDF with standard fonts (embedded text, no icon fonts)." if status != "pass" else None, count=garbled))
    words = len(text.split())
    status = "fail" if words < 120 else "warn" if words > 1400 else "pass"
    checks.append(_check("length", "content", "medium" if words < 120 else "low", status,
                         f"Only {words} words were found." if words < 120 else (f"{words} words is long." if status == "warn" else f"{words} words."),
                         "Add detail on roles, projects and skills." if words < 120 else ("Trim to the most relevant content." if status == "warn" else None), words=words))

    contact = parsed.get("contact") or {}
    has_email = bool(contact.get("email") or _EMAIL.search(text))
    checks.append(_check("contact_email", "contact", "high", "pass" if has_email else "fail", "Email found." if has_email else "No email address was found.",
                         None if has_email else "Add a professional email address near the top."))
    phone_digits = [re.sub(r"\D", "", m.group()) for m in _PHONE.finditer(text)]
    has_phone = bool(contact.get("phone") or any(7 <= len(d) <= 15 and not re.fullmatch(rf"{_YEAR}{_YEAR}", d) for d in phone_digits))
    checks.append(_check("contact_phone", "contact", "low", "pass" if has_phone else "warn", "Phone found." if has_phone else "No phone number was found.",
                         None if has_phone else "Add a phone number so recruiters can reach you."))

    found = set(parsed.get("sections_found") or parsed.get("quality", {}).get("sections_found") or [])
    missing = [s for s in ("experience", "education", "skills") if s not in found]
    has_work = bool(parsed.get("experience"))
    if has_work:
        missing = [s for s in missing if s != "experience"]
    status = "pass" if not missing else ("fail" if len(missing) >= 2 else "warn")
    checks.append(_check("section_headings", "structure", "high" if status == "fail" else "medium", status,
                         "Standard Experience, Education and Skills sections were found." if not missing else
                         f"These sections were not found: {', '.join(missing)}.",
                         None if not missing else "Use plain headings such as Experience, Education and Skills; creative headings are often missed.", missing=missing))
    if parsed.get("experience") or parsed.get("education"):
        styles = _date_styles(text)
        total = sum(styles.values())
        if total >= 2:
            dominant = styles.most_common(1)[0][1] / total
            status = "pass" if dominant >= 0.9 else "warn" if dominant >= 0.6 else "fail"
            checks.append(_check("date_consistency", "structure", "medium", status,
                                 "Dates use one format." if status == "pass" else f"Dates are written in {len(styles)} different formats.",
                                 None if status == "pass" else 'Write every date the same way, e.g. "Jan 2020 - Mar 2023". Mixed formats can make a parser miscount your experience.',
                                 styles=dict(styles)))
    if parsed.get("quality", {}).get("completeness", 1.0) < 0.5 and has_work is False:
        checks.append(_check("work_history_readable", "structure", "high", "fail", "No dated work history could be read.",
                             "Put each job on its own heading with a clear date range, e.g. Title, Company (Jan 2021 - Present)."))

    bullets = _bullets(parsed)
    if len(bullets) >= 3:
        verbs = sum(1 for b in bullets if re.split(r"[^A-Za-z]+", b.strip(), maxsplit=1)[0].lower() in _ACTION_VERBS)
        nums = sum(1 for b in bullets if _NUMBER.search(b))
        vshare, nshare = verbs / len(bullets), nums / len(bullets)
        checks.append(_check("action_verbs", "writing", "low", "pass" if vshare >= 0.5 else "warn",
                             f"{vshare:.0%} of bullets start with an action verb.", None if vshare >= 0.5 else
                             "Start bullets with strong verbs such as built, led, reduced or delivered.", share=round(vshare, 2)))
        checks.append(_check("quantified_results", "writing", "medium" if nshare < 0.15 else "low", "pass" if nshare >= 0.3 else "warn",
                             f"{nshare:.0%} of bullets include a number.", None if nshare >= 0.3 else
                             "Add numbers where you can: users, percentages, time saved, size of the system.", share=round(nshare, 2)))
    lines = [ln for ln in text.splitlines() if _BULLET.match(ln)]
    kinds = {m.group(1) for ln in lines for m in [_BULLET.match(ln)] if m}
    if len(kinds) > 2:
        checks.append(_check("bullet_styles", "writing", "low", "warn", f"{len(kinds)} different bullet symbols are used.", "Use one bullet style throughout.", kinds=sorted(kinds)))
    return checks


def _score(checks: List[Dict[str, Any]]) -> float:
    lost = 0.0
    for c in checks:
        if c["status"] == "fail":
            lost += PENALTY[c["severity"]]
        elif c["status"] == "warn":
            lost += PENALTY[c["severity"]] / 2
    return round(max(0.0, 100.0 - lost), 1)


def _impact(c: Dict[str, Any]) -> str:
    base = {"high": "high", "medium": "medium", "low": "low"}[c["severity"]]
    return "critical" if base == "high" and c["status"] == "fail" else base


def assess(text: str, parsed: Dict[str, Any], layout: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Readiness report: score, every check, ranked suggestions and the top three quick wins."""
    checks = _content_checks(text or "", parsed)
    if layout:
        checks.extend(_layout_checks(layout, parsed))
    problems = [c for c in checks if c["status"] != "pass" and c.get("fix")]
    problems.sort(key=lambda c: (-IMPACT_RANK[_impact(c)], 0 if c["status"] == "fail" else 1))
    suggestions = [{"id": c["id"], "impact": _impact(c), "summary": c["message"], "fix": c["fix"]} for c in problems]
    return {"readiness_version": READINESS_VERSION, "score": _score(checks), "layout_checked": bool(layout), "checks": checks,
            "suggestions": suggestions, "quick_wins": suggestions[:3]}
