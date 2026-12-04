"""
Structured resume parsing (V4): experience entries with date ranges, education,
projects with tech stack, certifications.

Pure text in, plain dicts out, no model and no network. The older extractors in
``section_extractor`` stay as they are; this adds a richer view next to them.

Dates: a range with only years ("2019 - 2021") is counted as Jan of the start
year to Dec of the end year, and "Present"/"Current" ends today. Overlapping
jobs are merged before totalling, so two part-time roles in the same months are
not counted twice.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from app.services.resume_sections import split_sections
from app.services.section_extractor import DEGREE_PATTERNS, extract_education

PARSER_VERSION = "2.0"

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9,
    "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MONTH_NAME = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DATE = rf"(?:{_MONTH_NAME}\.?,?\s+(?:19|20)\d{{2}}|\d{{1,2}}\s*[/.\-]\s*(?:19|20)\d{{2}}|(?:19|20)\d{{2}})"
_END = rf"(?:{_DATE}|present|current|now|ongoing|till date|to date)"
RANGE_RE = re.compile(
    rf"(?P<start>{_DATE})\s*(?:-|–|—|to|until|till)\s*(?P<end>{_END})|(?:since|from)\s+(?P<since>{_DATE})",
    re.IGNORECASE,
)
_BULLET = ("-", "•", "*", "–", "·", "▪", "‣")
_TITLE_WORDS = re.compile(
    r"\b(engineer|developer|intern|analyst|manager|consultant|lead|architect|scientist|designer|"
    r"administrator|specialist|associate|trainee|officer|executive|programmer|tester|head|director|"
    r"researcher|assistant|coordinator)\b",
    re.IGNORECASE,
)


def parse_month(token: str, *, end: bool, today: date) -> Optional[Tuple[int, int]]:
    """(year, month) for one side of a range; None when it cannot be read."""
    token = token.strip().lower().rstrip(".,")
    if token in {"present", "current", "now", "ongoing", "till date", "to date"}:
        return today.year, today.month
    m = re.fullmatch(rf"({_MONTH_NAME})\.?,?\s+((?:19|20)\d{{2}})", token)
    if m:
        return int(m.group(2)), _MONTHS[m.group(1)[:3]]
    m = re.fullmatch(r"(\d{1,2})\s*[/.\-]\s*((?:19|20)\d{2})", token)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(2)), int(m.group(1))
    m = re.fullmatch(r"((?:19|20)\d{2})", token)
    if m:
        return int(m.group(1)), 12 if end else 1
    return None


def range_months(start: Tuple[int, int], end: Tuple[int, int]) -> int:
    """Inclusive month count, never negative."""
    return max(0, (end[0] - start[0]) * 12 + (end[1] - start[1]) + 1)


def find_date_range(line: str, today: date) -> Optional[Dict[str, Any]]:
    match = RANGE_RE.search(line)
    if not match:
        return None
    if match.group("since"):
        start = parse_month(match.group("since"), end=False, today=today)
        end, current = (today.year, today.month), True
        raw_start = match.group("since")
    else:
        start = parse_month(match.group("start"), end=False, today=today)
        end_raw = match.group("end").strip().lower()
        current = end_raw in {"present", "current", "now", "ongoing", "till date", "to date"}
        end = parse_month(match.group("end"), end=True, today=today)
        raw_start = match.group("start")
    if start is None or end is None or end < start:
        return None
    return {
        "start": f"{start[0]:04d}-{start[1]:02d}",
        "end": f"{end[0]:04d}-{end[1]:02d}",
        "is_current": current,
        "months": range_months(start, end),
        "span": (match.start(), match.end()),
        "_start": start,
        "_end": end,
        "raw_start": raw_start,
    }


def total_months(entries: List[Dict[str, Any]]) -> int:
    """Months covered by the entries, with overlaps counted once."""
    spans = sorted(
        (e["_range"]["_start"], e["_range"]["_end"]) for e in entries if e.get("_range")
    )
    total, current_end = 0, None
    cur_start = None
    for start, end in spans:
        if current_end is None or start > _next_month(current_end):
            if current_end is not None:
                total += range_months(cur_start, current_end)
            cur_start, current_end = start, end
        elif end > current_end:
            current_end = end
    if current_end is not None:
        total += range_months(cur_start, current_end)
    return total


def _next_month(ym: Tuple[int, int]) -> Tuple[int, int]:
    return (ym[0] + 1, 1) if ym[1] == 12 else (ym[0], ym[1] + 1)


def _is_bullet(line: str) -> bool:
    return line.lstrip().startswith(_BULLET)


def _split_title_company(header: str) -> Tuple[Optional[str], Optional[str]]:
    header = re.sub(r"\s+", " ", header).strip(" |,-–—@()")
    if not header:
        return None, None
    for sep in (" at ", " @ ", " | ", " - ", " – ", " — ", ", "):
        if sep in header:
            left, right = [p.strip(" |,-–—") for p in header.split(sep, 1)]
            if _TITLE_WORDS.search(left) or not _TITLE_WORDS.search(right):
                return left or None, right or None
            return right or None, left or None
    return (header, None) if _TITLE_WORDS.search(header) else (None, header)


def parse_experience(section_text: str, today: Optional[date] = None) -> List[Dict[str, Any]]:
    today = today or date.today()
    lines = [ln.rstrip() for ln in section_text.splitlines()]
    date_idx = [i for i, ln in enumerate(lines) if ln.strip() and find_date_range(ln, today)]
    if not date_idx:
        return []

    def header_start(i: int, floor: int) -> int:
        j = i - 1
        while j > floor and not lines[j].strip():
            j -= 1
        if j > floor and lines[j].strip() and not _is_bullet(lines[j]) and len(lines[j].strip()) < 90 \
                and not lines[j].strip().endswith(".") and not find_date_range(lines[j], today):
            return j
        return i

    entries: List[Dict[str, Any]] = []
    starts = []
    floor = -1
    for i in date_idx:
        hs = header_start(i, max(floor, -1))
        starts.append(hs)
        floor = i
    for n, i in enumerate(date_idx):
        end_of_body = starts[n + 1] if n + 1 < len(starts) else len(lines)
        rng = find_date_range(lines[i], today)
        header_parts = [lines[k].strip() for k in range(starts[n], i) if lines[k].strip()]
        stripped = (lines[i][: rng["span"][0]] + " " + lines[i][rng["span"][1]:]).strip()
        header_parts.append(stripped)
        parts = [p for p in header_parts if p]
        if len(parts) >= 2:
            first, second = parts[-2], parts[-1]
            if _TITLE_WORDS.search(second) and not _TITLE_WORDS.search(first):
                first, second = second, first
            t1, c1 = _split_title_company(first)
            t2, c2 = _split_title_company(second)
            title = t1 or (first if not c1 else None)
            company = c2 or t2 or c1 or second
            if title is None:
                title = t2
        elif parts:
            title, company = _split_title_company(parts[0])
        else:
            title = company = None
        body = [ln.strip() for ln in lines[i + 1:end_of_body] if ln.strip()]
        bullets = [ln.lstrip("".join(_BULLET) + " \t") for ln in body]
        entries.append({
            "title": title,
            "company": company,
            "start": rng["start"],
            "end": rng["end"],
            "is_current": rng["is_current"],
            "months": rng["months"],
            "description": bullets,
            "_range": rng,
        })
    return entries


def parse_education(section_text: str, full_text: str) -> List[Dict[str, Any]]:
    lines = [ln.strip() for ln in (section_text or "").splitlines() if ln.strip()]
    out: List[Dict[str, Any]] = []
    for i, line in enumerate(lines):
        degree = None
        for pattern in DEGREE_PATTERNS:
            m = re.search(pattern, line, re.IGNORECASE)
            if m:
                degree = m.group(0).strip()
                break
        if not degree:
            continue
        window = " ".join(lines[max(0, i - 1): i + 3])
        field_match = re.search(
            r"(?:in|of)\s+([A-Z][A-Za-z&,\- ]{2,50}?)(?=\s*(?:[,|(]|\d|$|\bfrom\b|\bat\b))", line
        )
        institution = None
        for cand in (line, *lines[max(0, i - 1): i + 3]):
            im = re.search(r"([A-Z][\w&.' -]{2,60}(?:University|Institute|College|School|Academy)[\w&.' -]{0,30})", cand)
            if im:
                institution = im.group(1).strip(" ,|-")
                break
        years = re.findall(r"\b(?:19|20)\d{2}\b", window)
        cg = re.search(r"(?:cgpa|gpa|percentage|grade)\s*[:=-]?\s*(\d{1,3}(?:\.\d{1,2})?)", window, re.IGNORECASE)
        out.append({
            "degree": degree,
            "field": field_match.group(1).strip() if field_match else None,
            "institution": institution,
            "start_year": int(years[0]) if len(years) > 1 else None,
            "end_year": int(years[-1]) if years else None,
            "grade": cg.group(1) if cg else None,
        })
    if not out:
        for legacy in extract_education(full_text):
            out.append({
                "degree": legacy["degree"], "field": None, "institution": legacy["institution_context"],
                "start_year": None, "end_year": int(legacy["year"]) if legacy.get("year") else None,
                "grade": legacy.get("grade_or_cgpa"),
            })
    return out


_TECH_LABEL = re.compile(
    r"^\s*(?:tech(?:nologies)?(?: stack)?|stack|tools(?: used)?|built (?:with|using)|environment)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)


def parse_projects(section_text: str) -> List[Dict[str, Any]]:
    from app.services.skill_extractor_v2 import extract_skills

    projects: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    for raw in (section_text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if not _is_bullet(line) and len(line) < 100 and not line.endswith(".") and not _TECH_LABEL.match(line):
            if current:
                projects.append(current)
            title = re.split(r"\s+[|–—-]\s+|\s*\(", line, maxsplit=1)[0].strip(" :")
            current = {"title": title, "description": [], "tech_stack": [], "_header": line}
            continue
        if current is None:
            continue
        label = _TECH_LABEL.match(line)
        if label:
            current["_tech_text"] = label.group(1)
        else:
            current["description"].append(line.lstrip("".join(_BULLET) + " \t"))
    if current:
        projects.append(current)
    for project in projects:
        blob = " ".join([project.pop("_header", ""), project.pop("_tech_text", ""), *project["description"]])
        project["tech_stack"] = extract_skills(blob)
        project["description"] = " ".join(project["description"]) or project["title"]
    return projects


def parse_certifications(section_text: str) -> List[Dict[str, Any]]:
    out = []
    for raw in (section_text or "").splitlines():
        line = raw.strip().lstrip("".join(_BULLET) + " \t")
        if len(line) < 3:
            continue
        year = re.search(r"\b(?:19|20)\d{2}\b", line)
        name = re.sub(r"[\(\[]?\b(?:19|20)\d{2}\b[\)\]]?", "", line).strip(" ,|-–—")
        issuer = None
        for sep in (" - ", " – ", " | ", " by ", ", "):
            if sep in name:
                name, issuer = [p.strip() for p in name.split(sep, 1)]
                break
        out.append({"name": name, "issuer": issuer, "year": int(year.group(0)) if year else None})
    return out


def parse_resume(text: str, today: Optional[date] = None) -> Dict[str, Any]:
    """Everything the structured parser can find, JSON-serialisable."""
    today = today or date.today()
    sections = split_sections(text or "")
    exp_text = sections.get("experience", "")
    entries = parse_experience(exp_text, today)
    months = total_months(entries)
    public_entries = [{k: v for k, v in e.items() if k != "_range"} for e in entries]
    return {
        "parser_version": PARSER_VERSION,
        "sections_found": [name for name in sections if name != "header"],
        "experience": public_entries,
        "total_experience_months": months,
        "total_experience_years": round(months / 12, 1),
        "education": parse_education(sections.get("education", ""), text or ""),
        "projects": parse_projects(sections.get("projects", "")),
        "certifications": parse_certifications(sections.get("certifications", "")),
    }
