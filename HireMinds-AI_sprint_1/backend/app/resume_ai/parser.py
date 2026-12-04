"""
Resume parser (v3): one pass over cleaned lines that produces every field the rest of the system needs.

This replaces the earlier split between the legacy regex extractors (which fed scoring) and the newer
structured parser (which did not). Skills carry where and for how long they were used, so scoring can
weigh "Python for five years in two jobs" over "Python listed once".

``parse(text)`` is total: it never raises on odd input and reports what it could not find in
``quality.warnings`` instead of guessing.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from app.resume_ai import education as edu
from app.resume_ai import experience as exp
from app.resume_ai.dates import DateRange, find_range, total_months
from app.resume_ai.sections import split_sections
from app.resume_ai.textclean import clean_lines, is_bullet, strip_bullet

PARSER_VERSION = "3.0"

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{2,5}\)?[\s-]?)?\d{3,5}[\s-]?\d{4,6}(?!\d)")
_LINK = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com|github\.com|gitlab\.com|behance\.net|kaggle\.com|medium\.com|leetcode\.com)/[^\s,|;]+", re.IGNORECASE)
_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
              "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
              "nineteen": 19, "twenty": 20, "twenty-five": 25, "thirty": 30}
_NUM = r"(?:\d{1,2}(?:\.\d+)?|" + "|".join(sorted(_NUM_WORDS, key=len, reverse=True)) + r")"
_CLAIM = re.compile(
    rf"(?<![A-Za-z0-9])({_NUM})(\s+and\s+a\s+half)?\s*\+?\s*(?:years?|yrs?)(?:\s*,?\s*(\d{{1,2}})\s*months?)?\s+(?:of\s+)?(?:[A-Za-z-]+\s+){{0,3}}?"
    r"(?:experience|exp)(?![A-Za-z])", re.IGNORECASE)
_SKILL_YEARS = [
    re.compile(r"(?P<skill>[A-Za-z][\w+#.\-/ ]{1,30}?)\s*[\(\[:\-–]\s*(?P<n>\d{1,2}(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s*[\)\]]?", re.IGNORECASE),
    re.compile(r"(?P<n>\d{1,2}(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:hands[- ]on\s+)?(?:experience\s+)?(?:in|with|using|of)\s+(?P<skill>[A-Za-z][\w+#.\-/ ]{1,30}?)(?=[,.;)\n]|\s+and\s|$)", re.IGNORECASE),
]
_TECH_LABEL = re.compile(r"^\s*(?:tech(?:nologies)?(?:\s+stack)?|stack|tools(?:\s+used)?|built\s+(?:with|using)|environment|technologies\s+used|skills\s+used)\s*[:\-]\s*(.+)$", re.IGNORECASE)
_ACTION_FIRST = exp._ACTION  # one verb list for "this is a description line"


def _claimed_years(text: str) -> Optional[float]:
    best: Optional[float] = None
    for m in _CLAIM.finditer(text):
        raw = m.group(1).lower()
        val = float(_NUM_WORDS.get(raw, raw) if raw in _NUM_WORDS else raw)
        if m.group(2):
            val += 0.5
        if m.group(3):
            val += int(m.group(3)) / 12
        if 0 < val <= 45 and (best is None or val > best):
            best = val
    return round(best, 1) if best is not None else None


def _contact(header: List[str], text: str) -> Dict[str, Any]:
    name = None
    for line in header[:6]:
        s = re.sub(r"\(.*?\)", "", line).strip()
        if not s or _EMAIL.search(s) or re.search(r"\d|http|www\.|@|\|", s) or len(s.split()) > 5 or len(s) > 50:
            continue
        if re.search(r"[A-Za-z]", s) and not re.search(r"resume|curriculum|vitae|\bcv\b", s, re.IGNORECASE):
            name = s.title() if s.isupper() else s
            break
    email = _EMAIL.search(text)
    phone = next((m.group(0).strip() for m in _PHONE.finditer("\n".join(header[:8])) if len(re.sub(r"\D", "", m.group(0))) >= 9), None)
    return {"name": name, "email": email.group(0) if email else None, "phone": phone,
            "links": list(dict.fromkeys(m.group(0) for m in _LINK.finditer(text)))[:5]}


# --------------------------------------------------------------------------- #
# Projects                                                                     #
# --------------------------------------------------------------------------- #
def _starts_project(line: str) -> bool:
    s = line.strip()
    if is_bullet(line) or len(s) >= 110 or s.endswith((".", ",", ";")) or not s[0].isupper() and not s[0].isdigit():
        return False
    if _TECH_LABEL.match(s):
        return False
    first = re.split(r"[^A-Za-z]+", s, maxsplit=1)[0].lower()
    return first not in _ACTION_FIRST


def parse_projects(lines: List[str]) -> List[Dict[str, Any]]:
    from app.resume_ai.skills import skills_in

    projects: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    for raw in lines:
        s = raw.strip()
        if not s:
            continue
        label = _TECH_LABEL.match(strip_bullet(s) if is_bullet(s) else s)
        if label and cur is not None:
            cur["_tech"].append(label.group(1))
            continue
        # "Title - description. Tech stack: A, B." all on one line.
        inline = re.match(r"^(?P<title>[^-–—:|]{3,60}?)\s+[-–—:]\s+(?P<rest>.{25,})$", s) if not is_bullet(s) and len(s) >= 60 else None
        has_tech_label = bool(re.search(r"(?:tech(?:nologies)?(?:\s+stack)?|stack|built\s+(?:with|using))\s*[:\-]", s, re.IGNORECASE))
        if inline and (has_tech_label or cur is None):
            if cur:
                projects.append(cur)
            rest = inline.group("rest")
            tech = re.search(r"(?:tech(?:nologies)?(?:\s+stack)?|stack|tools(?:\s+used)?|built\s+(?:with|using))\s*[:\-]\s*(.+?)\.?$", rest, re.IGNORECASE)
            cur = {"title": inline.group("title").strip(), "description": [rest], "_tech": [tech.group(1)] if tech else [], "_head": s}
            continue
        if _starts_project(s) or cur is None:
            if cur:
                projects.append(cur)
            title = re.split(r"\s+[|–—]\s+|\s+-\s+|\s*\(|\s*:\s", s.lstrip("•").strip(), maxsplit=1)[0].strip(" :-")
            tech_part = ""
            m = re.search(r"[|(]\s*([^|()]+?)\s*\)?$", s)
            if m and m.group(1) != title:
                tech_part = m.group(1)
            cur = {"title": title or s, "description": [], "_tech": [tech_part] if tech_part else [], "_head": s}
            continue
        cur["description"].append(strip_bullet(s) if is_bullet(s) else s)
    if cur:
        projects.append(cur)
    out = []
    for p in projects[:12]:
        blob = " ".join([p.pop("_head", ""), *p.pop("_tech"), *p["description"]])
        out.append({"title": p["title"], "description": " ".join(p["description"]) or p["title"], "tech_stack": skills_in(blob)})
    return out


def parse_certifications(lines: List[str]) -> List[Dict[str, Any]]:
    out = []
    for raw in lines:
        s = strip_bullet(raw) if is_bullet(raw) else raw.strip()
        if len(s) < 3 or len(s) > 140:
            continue
        year = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", s)
        name = re.sub(r"[\(\[]?\s*(?<!\d)(?:19|20)\d{2}(?!\d)\s*[\)\]]?", "", s).strip(" ,|-–—")
        issuer = None
        for sep in (" - ", " – ", " | ", " by ", ", "):
            if sep in name:
                name, issuer = [p.strip() for p in name.split(sep, 1)]
                break
        out.append({"name": name, "issuer": issuer, "year": int(year.group(1)) if year else None})
    return out


# --------------------------------------------------------------------------- #
# Whole resume                                                                 #
# --------------------------------------------------------------------------- #
def parse(text: str, today: Optional[date] = None) -> Dict[str, Any]:
    """Everything the parser can find, JSON-serialisable. Never raises."""
    today = today or date.today()
    try:
        return _parse(text or "", today)
    except Exception as exc:  # noqa: BLE001 - parsing must degrade, never block an upload
        return {**_empty(), "quality": {"completeness": 0.0, "warnings": [f"parser error: {type(exc).__name__}"], "sections_found": []}}


def _empty() -> Dict[str, Any]:
    return {"parser_version": PARSER_VERSION, "contact": {}, "summary": "", "sections_found": [], "experience": [],
            "total_experience_months": 0, "total_experience_years": 0.0, "claimed_experience_years": None,
            "education": [], "highest_education": None, "projects": [], "certifications": [], "skills": [], "skill_names": []}


def _parse(text: str, today: date) -> Dict[str, Any]:
    from app.resume_ai.skills import extract, skill_months

    lines = clean_lines(text)
    sections = split_sections(lines)
    warnings: List[str] = []

    exp_lines = sections.get("experience")
    if not exp_lines:
        # No recognisable heading: look for dated entries outside the sections known to be something else.
        fallback = [ln for key in ("header", "summary") for ln in sections.get(key, [])]
        entries = exp.parse_experience(fallback, today) if fallback else []
        if entries:
            warnings.append("No experience heading found; work history was read from dated entries.")
    else:
        entries = exp.parse_experience(exp_lines, today)
    entries = [e for e in entries if e["months"] > 0]
    months = exp.months_of(entries)
    if not entries and "experience" in sections:
        warnings.append("An experience section exists but no dated entries could be read from it.")

    edu_lines = sections.get("education")
    if edu_lines:
        education = edu.parse_education(edu_lines, today)
    else:
        education = edu.parse_education([ln for ln in lines if ln.strip()], today, trusted_section=False)
        if education:
            warnings.append("No education heading found; degrees were read from the whole text.")
    if not education:
        warnings.append("No degree could be read.")

    projects = parse_projects(sections.get("projects", []))
    certs = parse_certifications(sections.get("certifications", []))
    claimed = _claimed_years(text)

    skills = extract(text, lines, sections, entries, today)
    header = sections.get("header", [])
    contact = _contact(header, text)
    summary = " ".join(strip_bullet(x) for x in sections.get("summary", []) if x.strip())[:600]

    found = [k for k in sections if k != "header"]
    checks = [bool(contact.get("email") or contact.get("phone")), bool(skills), bool(entries) or "experience" not in sections,
              bool(education), bool(found)]
    completeness = round(sum(checks) / len(checks), 2)
    if not skills:
        warnings.append("No skills were recognised.")

    public_entries = [{k: v for k, v in e.items() if not k.startswith("_")} for e in entries]
    for e, pub in zip(entries, public_entries):
        pub["skills"] = e.get("_skills", [])
    best = edu.highest_level(education)
    return {
        "parser_version": PARSER_VERSION,
        "contact": contact,
        "summary": summary,
        "sections_found": found,
        "experience": public_entries,
        "total_experience_months": months,
        "total_experience_years": round(months / 12, 1),
        "claimed_experience_years": claimed,
        "education": education,
        "highest_education": ({k: best[k] for k in ("degree", "level", "level_rank", "field", "field_group", "in_progress")} if best else None),
        "projects": projects,
        "certifications": certs,
        "skills": skills,
        "skill_names": [s["name"] for s in skills],
        "quality": {"completeness": completeness, "warnings": warnings, "sections_found": found},
    }


# --------------------------------------------------------------------------- #
# Adapters for the code that still reads the stored legacy columns             #
# --------------------------------------------------------------------------- #
def legacy_fields(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Shapes the existing columns and UI expect, derived from the one parse."""
    years = parsed.get("total_experience_years") or 0.0
    claimed = parsed.get("claimed_experience_years")
    est = max(years, claimed or 0.0) or None
    roles = list(dict.fromkeys(e["title"] for e in parsed["experience"] if e.get("title")))[:5]
    return {
        "extracted_skills": parsed["skill_names"],
        "extracted_education": [{
            "degree": e["degree"], "institution_context": " ".join(x for x in (e.get("institution"), e.get("field")) if x) or e["degree"],
            "year": str(e["end_year"]) if e.get("end_year") else None,
            "grade_or_cgpa": (str(e["grade"]["value"]) if e.get("grade") and e["grade"].get("scale") else None),
        } for e in parsed["education"]],
        "extracted_experience": {
            "estimated_years": est, "identified_roles": roles,
            "has_internship": any(e.get("is_internship") for e in parsed["experience"]),
        },
        "extracted_projects": [{"title": p["title"], "description": p["description"]} for p in parsed["projects"][:6]],
    }
