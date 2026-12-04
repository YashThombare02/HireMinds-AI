"""
Education parsing: degree level, field, institution, years and grade.

Short degree abbreviations ("BE", "ME", "MS", "BS") are English words or tool names in other contexts,
so they only count when written in capitals, and the undotted two-letter ones need supporting evidence
(a field of study, an institution or a year) in the same entry. The parser works on the Education
section; without one it only trusts lines that carry that evidence.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from app.resume_ai.dates import find_range
from app.resume_ai.textclean import is_bullet, strip_bullet

LEVEL_RANK = {"high_school": 1, "diploma": 2, "bachelor": 3, "master": 4, "doctorate": 5}
LEVEL_LABEL = {"high_school": "High School", "diploma": "Diploma", "bachelor": "Bachelor's", "master": "Master's", "doctorate": "Doctorate"}

_L, _R = r"(?<![A-Za-z0-9])", r"(?![A-Za-z0-9])"

# (level, pattern). Patterns run with IGNORECASE; (?-i:...) pins capitals for abbreviations.
_DOTTED_OR_LONG: List[Tuple[str, str]] = [
    ("doctorate", rf"{_L}(?:(?-i:Ph)\.?\s?(?-i:D)|Doctor of Philosophy|Doctorate|D\.Phil){_R}"),
    ("master", rf"{_L}(?:Master(?:'?s)?(?:\s+of\s+[A-Za-z]+(?:\s+(?:and|&)?\s*[A-Za-z]+)?)?|Post[\s-]?graduate|PGDM|M\.?\s?Phil|"
              rf"(?-i:M)(?:\.\s?|\s)(?:Tech|Sc|Com|Des|Arch|Pharm|Stat)\.?|(?-i:MTech|MTECH|MSc|MSC|MCom|MCOM|MDes|MArch|MPharm|MStat)|(?-i:M\.\s?E\.|M\.\s?S\.|M\.\s?A\.|MBA|M\.B\.A\.|MCA|M\.\s?C\.\s?A\.?|LLM)){_R}"),
    ("bachelor", rf"{_L}(?:Bachelor(?:'?s)?(?:\s+of\s+[A-Za-z]+(?:\s+(?:and|&)?\s*[A-Za-z]+)?)?|Undergraduate|Licenciatura|"
                 rf"(?-i:B)(?:\.\s?|\s)(?:Tech|Sc|Com|Des|Arch|Pharm|Ed|Eng)\.?|(?-i:BTech|BTECH|BSc|BSC|BCom|BCOM|BDes|BArch|BPharm|BEd|BEng)|(?-i:B\.\s?E\.|B\.\s?S\.|B\.\s?A\.|BBA|B\.B\.A\.|BCA|B\.\s?C\.\s?A\.?|LLB)){_R}"),
    ("diploma", rf"{_L}(?:Diploma|Polytechnic|Associate(?:'?s)?\s+(?:degree|of)|PG\s+Diploma|Post[\s-]?Graduate\s+Diploma){_R}"),
    ("high_school", rf"{_L}(?:Class\s+(?:XII|XI|X|12|10)(?:th)?|(?:12|10)(?:th)?\s+(?:grade|standard|std|class)|(?:XII|XIIth|12th|10th|Xth)|HSC|SSC|SSLC|CBSE|ICSE|ISC|"
                    rf"Higher\s+Secondary|Senior\s+Secondary|Secondary\s+School|Intermediate|A[\s-]?Levels?|O[\s-]?Levels?|High\s+School|Matriculation|Pre[\s-]?University){_R}"),
]
# Capital two-letter abbreviations ("BE", "MS", "MA"): US state codes and English words look the same, so they
# count only at the start of a line or after a separator, followed by "in/of/(" or a separator, with evidence.
_BARE_TAIL = rf"(?=\s*(?:in{_R}|of{_R}|\(|[-–—,|]|$))"
_BARE_ABBREV: List[Tuple[str, str]] = [
    ("master", rf"(?:^|(?<=[|(–—-])\s?)(?-i:ME|MS|MA|MD){_BARE_TAIL}"),
    ("bachelor", rf"(?:^|(?<=[|(–—-])\s?)(?-i:BE|BS|BA){_BARE_TAIL}"),
]
_EVIDENCE = re.compile(
    r"(?:University|Institute|College|School|Academy|Polytechnic|Vidyalaya|IIT|NIT|IIIT|BITS|(?:19|20)\d{2}|Engineering|Science|Technology|"
    r"Computer|Commerce|Management|Arts|Information|Electronics|Mechanical|Civil|Business|Economics|Design)", re.IGNORECASE)

INSTITUTION = re.compile(
    r"(?<![A-Za-z])(?:University|Institute|College|School|Academy|Polytechnic|Vidyalaya|IIT|NIT|IIIT|BITS|Institution)(?![a-z])")

FIELD_GROUPS: Dict[str, Tuple[str, ...]] = {
    "computer_science": ("computer science", "computer engineering", "computer science and engineering", "cse", "software engineering",
                         "computer applications", "computing", "computer technology", "informatics"),
    "information_technology": ("information technology", "information systems", "information science", "it"),
    "data_science": ("data science", "data analytics", "machine learning", "artificial intelligence", "ai", "statistics", "analytics",
                     "mathematics", "applied mathematics"),
    "electronics": ("electronics", "electrical", "electronics and communication", "ece", "eee", "telecommunication", "instrumentation",
                    "embedded"),
    "mechanical": ("mechanical", "automobile", "production", "industrial engineering", "aerospace", "mechatronics"),
    "civil": ("civil", "structural", "architecture"),
    "business": ("business administration", "management", "commerce", "finance", "economics", "marketing", "human resource",
                 "accounting", "business", "mba", "banking"),
    "design": ("design", "communication design", "fine arts", "ux", "visual"),
    "science": ("physics", "chemistry", "biology", "science", "biotechnology", "mathematics"),
}
# Field groups that count as technical for tech roles (adjacent groups are partial matches elsewhere).
TECH_FIELDS = {"computer_science", "information_technology", "data_science", "electronics"}

_FIELD_AFTER = re.compile(r"(?:\s+in\s+|\s+of\s+|\s*\(|\s*[-–—]\s*|,\s*)([A-Za-z][A-Za-z&,.\s/\-]{2,60}?)(?=\s*(?:\)|\||,|\(|\d|$|from\b|at\b|-\s|–|—))", re.IGNORECASE)
_CGPA = re.compile(
    r"(?:cgpa|gpa|cpi|sgpa|grade\s+point(?:s)?(?:\s+average)?|aggregate|percentage|percent|marks|score)\s*(?:of|is)?\s*[:=\-]?\s*"
    r"(\d{1,3}(?:\.\d{1,3})?)\s*(?:(?:/|out\s+of)\s*(10(?:\.0)?|4(?:\.0)?|5(?:\.0)?|100))?|"
    r"(?<![\d.])(\d(?:\.\d{1,2})?)\s*(?:/|out\s+of)\s*(10(?:\.0)?|4(?:\.0)?|5(?:\.0)?)(?![\d.])|"
    r"(?<![\d.])(\d{2,3}(?:\.\d{1,2})?)\s*%", re.IGNORECASE)
_CLASS = re.compile(r"(first\s+class(?:\s+with\s+distinction)?|distinction|second\s+class|honou?rs|cum\s+laude|summa|magna)", re.IGNORECASE)
_PROGRESS = re.compile(r"(?:pursuing|expected|in\s+progress|ongoing|currently|present|appearing|final\s+year|persuing)", re.IGNORECASE)


def field_group(text: str) -> Optional[str]:
    t = " " + re.sub(r"[^a-z0-9& ]+", " ", (text or "").lower()) + " "
    best, best_len = None, 0
    for group, words in FIELD_GROUPS.items():
        for w in words:
            if f" {w} " in t and len(w) > best_len:
                best, best_len = group, len(w)
    return best


def _classify_line(line: str) -> Optional[Tuple[str, str, bool]]:
    """(level, matched text, needs_evidence) for the strongest degree mention in a line."""
    for level, pattern in _DOTTED_OR_LONG:
        m = re.search(pattern, line, re.IGNORECASE)
        if m:
            return level, m.group(0).strip(), False
    for level, pattern in _BARE_ABBREV:
        m = re.search(pattern, line)
        if m:
            return level, m.group(0).strip(), True
    return None


def _parse_grade(window: str) -> Optional[Dict[str, Any]]:
    m = _CGPA.search(window)
    if m:
        if m.group(1):
            val, scale = float(m.group(1)), m.group(2)
        elif m.group(3):
            val, scale = float(m.group(3)), m.group(4)
        else:
            return {"type": "percent", "value": float(m.group(5)), "scale": 100.0, "normalized": min(100.0, float(m.group(5)))}
        if scale:
            sc = float(scale)
        elif val <= 4.0:
            sc = 4.0
        elif val <= 10.0:
            sc = 10.0
        else:
            sc = 100.0
        if val > sc:
            return None
        return {"type": "cgpa" if sc <= 10 else "percent", "value": val, "scale": sc, "normalized": round(val / sc * 100.0, 1)}
    c = _CLASS.search(window)
    if c:
        return {"type": "class", "value": c.group(1).lower(), "scale": None, "normalized": None}
    return None


def _years(window: str, today: date) -> Tuple[Optional[int], Optional[int], bool]:
    """(start_year, end_year, in_progress) from the entry text."""
    rng = find_range(window, today)
    in_progress = bool(_PROGRESS.search(window))
    if rng and not (rng.start[0] == rng.end[0] and not rng.is_current):
        # find_range clamps the end to today; recover the written end year when it was in the future.
        years = [int(y) for y in re.findall(r"(?<!\d)((?:19|20)\d{2})(?!\d)", window)]
        end = max(years) if years and not rng.is_current else (today.year if rng.is_current else rng.end[0])
        if rng.is_current:
            in_progress = True
        return rng.start[0], end, in_progress or end > today.year
    years = sorted({int(y) for y in re.findall(r"(?<!\d)((?:19|20)\d{2})(?!\d)", window) if 1960 <= int(y) <= today.year + 8})
    if not years:
        return None, None, in_progress
    end = years[-1]
    start = years[0] if len(years) > 1 and end - years[0] <= 8 else None
    return start, end, in_progress or end > today.year


def _institution(window_lines: List[str]) -> Optional[str]:
    for line in window_lines:
        segments = re.split(r"\s*[|•]\s*|,\s+|\s+[-–—]\s+|\s*\(\s*|\s*\)\s*|\s{3,}", line)
        for seg in segments:
            seg = seg.strip(" .;:")
            if INSTITUTION.search(seg) and len(seg) <= 90 and not _classify_line(seg.replace("School", "")):
                return seg
            if INSTITUTION.search(seg) and len(seg) <= 90:
                # "Bachelor of Technology - Northvale Institute" style already split; a segment that is
                # itself a degree phrase with the college glued on is cut at the keyword's phrase.
                m = re.search(r"((?:[A-Z][\w&.']*\s+){0,5}(?:University|Institute|College|School|Academy|Polytechnic)(?:\s+of\s+[A-Z][\w&.']*(?:\s+[A-Z][\w&.']*){0,3})?)", seg)
                if m:
                    return m.group(1).strip()
    return None


def _degree_phrase(line: str, matched: str) -> str:
    start = line.find(matched)
    tail = line[start:] if start >= 0 else line
    cut = re.split(r"\s*(?:\||,\s+(?=[A-Z])|\s[-–—]\s|\(|\s{3,})\s*", tail, maxsplit=1)[0]
    return cut.strip(" .,:;")[:90] or matched


def parse_education(lines: List[str], today: Optional[date] = None, *, trusted_section: bool = True) -> List[Dict[str, Any]]:
    today = today or date.today()
    content = [strip_bullet(ln) if is_bullet(ln) else ln.strip() for ln in lines]
    content = [ln for ln in content if ln]
    entries: List[Dict[str, Any]] = []
    starts: List[Tuple[int, str, str, bool]] = []
    for i, line in enumerate(content):
        found = _classify_line(line)
        if not found:
            continue
        level, matched, needs_evidence = found
        window = " ".join(content[max(0, i - 1): i + 3])
        # A degree word in a sentence is not a credential; credential lines are short.
        if len(line) > 170 or (not trusted_section and not _EVIDENCE.search(window)) or (needs_evidence and not _EVIDENCE.search(window)):
            continue
        starts.append((i, level, matched, needs_evidence))
    for n, (i, level, matched, _) in enumerate(starts):
        nxt = starts[n + 1][0] if n + 1 < len(starts) else len(content)
        stop = min(nxt, i + 4)
        lo = i - 1 if i > 0 and INSTITUTION.search(content[i - 1]) and not _classify_line(content[i - 1]) and (n == 0 or starts[n - 1][0] < i - 1) else i
        window_lines = content[lo:stop]
        window = " ".join(window_lines)
        line = content[i]
        phrase = _degree_phrase(line, matched)
        field = None
        fm = _FIELD_AFTER.search(line[line.find(matched) + len(matched):]) if matched in line else None
        if level in ("bachelor", "master", "doctorate", "diploma") and fm:
            field = re.sub(r"\s+", " ", fm.group(1)).strip(" ,.-")
        group = field_group(field) or field_group(window)
        if not field and group and level != "high_school":
            field = next((w.title() for w in FIELD_GROUPS[group] if f" {w} " in " " + re.sub(r"[^a-z0-9& ]+", " ", window.lower()) + " "), None)
        start_year, end_year, in_progress = _years(window, today)
        entries.append({
            "degree": phrase,
            "level": level,
            "level_rank": LEVEL_RANK[level],
            "field": field,
            "field_group": group,
            "institution": _institution(window_lines),
            "start_year": start_year,
            "end_year": end_year,
            "in_progress": in_progress,
            "grade": _parse_grade(window),
        })
    return entries


def highest_level(entries: List[Dict[str, Any]], *, completed_only: bool = False) -> Optional[Dict[str, Any]]:
    pool = [e for e in entries if not (completed_only and e["in_progress"])]
    return max(pool, key=lambda e: (e["level_rank"], e.get("end_year") or 0), default=None)
