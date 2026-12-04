"""
Work-history parsing.

A job is anchored on its date range. The title and company are read from the anchor line (minus the
dates) plus up to two short non-bullet lines above it, or two below it when the dates come first. That
covers one-line headers ("Engineer, Acme (Jan 2020 - Present)"), stacked headers, company-first
headers and dates right-aligned with spaces. Whatever follows up to the next header is the description.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from app.resume_ai.dates import DateRange, find_point, find_range, total_months
from app.resume_ai.textclean import is_bullet, strip_bullet

TITLE_WORDS = re.compile(
    r"(?<![A-Za-z])(?:engineer|engineering|developer|programmer|analyst|scientist|architect|consultant|manager|lead|head|director|"
    r"vp|president|intern|internship|trainee|apprentice|associate|specialist|administrator|admin|designer|tester|qa|sdet|officer|"
    r"executive|coordinator|assistant|researcher|technician|supervisor|accountant|recruiter|representative|strategist|advisor|"
    r"adviser|owner|founder|co-founder|freelancer|fellow|teacher|professor|lecturer|instructor|mentor|devops|sre|cto|ceo|"
    r"operator|generalist|partner|principal|staff|sde|swe|writer|editor|auditor|planner|buyer|agent|clerk|analyst|support)"
    r"(?![A-Za-z])", re.IGNORECASE)
COMPANY_HINT = re.compile(
    r"(?<![A-Za-z])(?:inc|llc|ltd|pvt|limited|corp|corporation|co|company|technologies|technology|solutions|systems|labs|software|services|"
    r"group|bank|consulting|networks|studios|industries|capital|health|healthcare|media|logistics|payments|analytics|commerce|games|"
    r"retail|insurance|telecom|robotics|education|institute|university|foundation|ventures|digital|infotech|softech|enterprises|"
    r"partners|global|international|labs|works|forge|freight|self-employed|freelance)(?![A-Za-z])", re.IGNORECASE)
_LOCATION = re.compile(r"^(?:remote|hybrid|on-?site|[A-Z][a-z]+(?:\s[A-Z][a-z]+)?,\s*[A-Z][a-zA-Z]+|(?:Pune|Bengaluru|Bangalore|Hyderabad|Mumbai|Chennai|Delhi|"
                       r"New Delhi|Noida|Gurgaon|Gurugram|Kochi|Kolkata|Ahmedabad|London|Berlin|Singapore|Dubai|Toronto|Austin|Seattle|Boston|San Francisco|"
                       r"New York|India|USA|UK))$")
_ACTION = frozenset(
    "built led ran wrote made used won drove cut set took taught developed designed implemented created integrated deployed managed improved "
    "reduced increased optimized optimised automated collaborated engineered architected launched migrated tested analysed analyzed trained "
    "achieved delivered responsible worked leveraged utilized utilised applied enabled owned own mentored monitored coordinated prepared "
    "conducted supported maintained performed handled assisted helped fixed tuned wrote planned ran organized organised established drove "
    "spearheaded streamlined resolved identified evaluated researched participated contributed provided ensured collaborated tracked kept "
    "estimated joined reviewed produced reused proposed presented negotiated generated executed initiated oversaw supervised".split())
_SEPARATORS = re.compile(r"\s+@\s+|\s+at\s+|\s*\|\s*|\s+[-–—]\s+|,\s+|\s{3,}")
_COMPANY_SUFFIX = {"inc", "inc.", "llc", "ltd", "ltd.", "pvt", "pvt.", "limited", "corp", "corp.", "co.", "llp", "plc"}


def _remainder(line: str, rng: DateRange) -> str:
    rest = (line[: rng.span[0]] + " " + line[rng.span[1]:])
    rest = re.sub(r"[()\[\]]", " ", rest)
    rest = re.sub(r"\s+", " ", rest).strip(" |,-–—:@·•")
    return rest


_PROSE = re.compile(r"(?:^|\s)(?:I|my|we)\s|worked|working|joined|employed", re.IGNORECASE)
_CAPS = r"(?:[A-Z][A-Za-z/&.\-]*(?:\s+(?=[A-Z]))?)+"
_PROSE_AS_AT = re.compile(rf"(?:as|was)\s+(?:an?\s+|the\s+)?(?P<t>{_CAPS}?)\s+(?:at|with|for)\s+(?P<c>{_CAPS})")
_PROSE_AT_AS = re.compile(rf"(?:at|with|for)\s+(?P<c>{_CAPS})(?:\s*\([^)]*\))?\s+as\s+(?:an?\s+|the\s+)?(?P<t>{_CAPS})")


def prose_title_company(text: str) -> Tuple[Optional[str], Optional[str]]:
    """Title and company from a sentence like "I was a Software Engineer at Fernhill Insurance where..."."""
    m = _PROSE_AT_AS.search(text) or _PROSE_AS_AT.search(text)
    if not m:
        return None, None
    return m.group("t").strip(), m.group("c").strip()


def date_in(line: str, today: date) -> Optional[DateRange]:
    return find_range(line, today) or find_point(line, today)


def looks_like_skill_list(line: str) -> bool:
    atoms = [a.strip() for a in re.split(r"[,|•;/]", line) if a.strip()]
    return len(atoms) >= 3 and all(len(a.split()) <= 3 for a in atoms) and not any(TITLE_WORDS.search(a) for a in atoms)


def header_like(line: str) -> bool:
    s = line.strip()
    if not s or is_bullet(line) or len(s) > 85 or len(s.split()) > 11:
        return False
    if s.endswith((".", ";")) and not COMPANY_HINT.search(s):
        return False
    if not (s[0].isupper() or s[0].isdigit()):
        return False
    first = re.split(r"[^A-Za-z]+", s, maxsplit=1)[0].lower()
    if first in _ACTION:
        return False
    if looks_like_skill_list(s):
        return False
    return True


def _atoms(texts: List[str]) -> List[str]:
    atoms: List[str] = []
    for text in texts:
        for a in _SEPARATORS.split(text):
            a = a.strip(" ,|-–—·")
            if not a:
                continue
            if a.lower() in _COMPANY_SUFFIX and atoms:
                atoms[-1] = f"{atoms[-1]}, {a}"
                continue
            atoms.append(a)
    return atoms


def resolve_title_company(parts: List[str]) -> Tuple[Optional[str], Optional[str]]:
    atoms = [a for a in _atoms(parts) if not _LOCATION.match(a)]
    if not atoms:
        return None, None
    titled = [a for a in atoms if TITLE_WORDS.search(a)]
    # A company name can contain a title word ("Associates", "Engineering Works"); prefer the atom that
    # does not look like a company when both kinds are present.
    title = next((a for a in titled if not COMPANY_HINT.search(a)), titled[0] if titled else None)
    rest = [a for a in atoms if a != title]
    company = next((a for a in rest if COMPANY_HINT.search(a)), None) or next((a for a in rest if not TITLE_WORDS.search(a)), None)
    if title is None and company is None and atoms:
        title = atoms[0]
    if company is None and title is None:
        return None, None
    if title is None and len(atoms) >= 2:
        title = next((a for a in atoms if a != company), None)
    return (title.strip() if title else None), (company.strip() if company else None)


def parse_experience(lines: List[str], today: Optional[date] = None) -> List[Dict[str, Any]]:
    today = today or date.today()
    L = [ln.rstrip() for ln in lines]
    anchors: List[Tuple[int, DateRange]] = []
    for i, line in enumerate(L):
        if not line.strip() or is_bullet(line):
            continue
        rng = date_in(line, today)
        if rng is None:
            continue
        rem_len = len(_remainder(line, rng))
        if rem_len > 110 and not (rem_len <= 420 and _PROSE.search(line) and find_range(line, today)):
            continue
        anchors.append((i, rng))
    if not anchors:
        return []

    plans: List[Dict[str, Any]] = []
    prev_anchor = -1
    for n, (i, rng) in enumerate(anchors):
        rem = _remainder(L[i], rng)
        pre: List[int] = []
        j = i - 1
        while j > prev_anchor and len(pre) < 2:
            if not L[j].strip():
                j -= 1
                continue
            if header_like(L[j]) and not date_in(L[j], today):
                pre.append(j)
                j -= 1
                continue
            break
        pre.reverse()
        post: List[int] = []
        incomplete = False
        if not pre and rem and len(rem) <= 110:
            t0, c0 = resolve_title_company([rem])
            incomplete = t0 is None or c0 is None
        if (not pre and not rem) or incomplete:
            k = i + 1
            limit = 1 if incomplete else 2
            while k < len(L) and len(post) < limit and (n + 1 >= len(anchors) or k < anchors[n + 1][0]):
                if not L[k].strip():
                    k += 1
                    continue
                if header_like(L[k]) and not date_in(L[k], today):
                    post.append(k)
                    k += 1
                    continue
                break
        plans.append({"anchor": i, "rng": rng, "rem": rem, "pre": pre, "post": post})
        prev_anchor = i

    entries: List[Dict[str, Any]] = []
    for n, plan in enumerate(plans):
        i, rng = plan["anchor"], plan["rng"]
        header_start = plan["pre"][0] if plan["pre"] else i
        body_start = (plan["post"][-1] if plan["post"] else i) + 1
        body_end = (plans[n + 1]["pre"][0] if plans[n + 1]["pre"] else plans[n + 1]["anchor"]) if n + 1 < len(plans) else len(L)
        parts = [L[k].strip() for k in plan["pre"]] + ([plan["rem"]] if plan["rem"] else []) + [L[k].strip() for k in plan["post"]]
        if len(plan["rem"]) > 110 or (not plan["pre"] and len(plan["rem"]) > 60 and _PROSE.search(plan["rem"])):
            window = plan["rem"] + " " + (L[i + 1].strip() if i + 1 < len(L) else "")
            title, company = prose_title_company(window)
        else:
            title, company = resolve_title_company(parts)
        body = [strip_bullet(ln) if is_bullet(ln) else ln.strip() for ln in L[body_start:body_end] if ln.strip()]
        start_iso, end_iso = rng.iso()
        entries.append({
            "title": title, "company": company, "start": start_iso, "end": end_iso, "is_current": rng.is_current,
            "months": rng.months, "year_only": rng.year_only,
            "is_internship": bool(re.search(r"intern|trainee|apprentice", f"{title or ''}", re.IGNORECASE)),
            "description": body, "_range": rng, "_header_start": header_start,
        })
    return entries


def months_of(entries: List[Dict[str, Any]]) -> int:
    return total_months([e["_range"] for e in entries if e.get("_range")])
