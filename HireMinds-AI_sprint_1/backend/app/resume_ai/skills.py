"""
Skill extraction with evidence: which skills, where they appear, and for how long they were used.

Recognition is the taxonomy matcher in ``app.services.skill_extractor_v2`` (one compiled pattern over
585 skills and their aliases, ambiguity guards for words like "go" and "r", conservative typo repair).
What this module adds is what scoring needs and the plain list cannot say:

* ``months``: months of work history in which the skill was mentioned, overlaps counted once;
* ``claimed_years``: "Python (3 years)" / "5+ years of experience with Java";
* ``last_used``: the end of the most recent job that mentions it;
* ``is_soft``: communication, leadership and similar, which should not outweigh a missing technology.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional

from app.resume_ai.dates import DateRange, total_months
from app.services.skill_extractor_v2 import extract_skill_hits
from app.services.skill_taxonomy import load_taxonomy

_SOFT_CATEGORIES = {"Professional Skills"}
# Concept-level entries inferred from ordinary words ("wrote tests", "dashboard", a job title). They are real
# signals but weak ones, so they never count as much as a named tool, language or platform.
_CONCEPT_CATEGORIES = {"Professional Skills"}
_CONCEPT_NAMES = {"Dashboarding & Reporting", "Backend Development", "Frontend Development", "Data Science", "Exploratory Data Analysis",
                  "Test Case Design", "Site Reliability Engineering", "DevOps", "Robotics & Autonomous Systems", "Quality Assurance",
                  "Unit Testing", "Requirements Engineering", "Security Risk Assessment", "Data Quality", "KPI Analysis",
                  "Software Development Life Cycle", "Defect Tracking", "Full-Stack Development", "Mobile App Development",
                  "iOS Development", "Android Development", "Data Engineering", "Cybersecurity", "Observability"}
_NOISE = re.compile(r"https?://\S+|www\.\S+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+|(?:linkedin|github|gitlab|behance|kaggle|medium|leetcode)\.com/\S*", re.IGNORECASE)


def clean_for_skills(text: str) -> str:
    """Profile links and e-mail addresses name sites, not skills ("github.com/x" is not Git)."""
    return _NOISE.sub(" ", text)
# Generic practice words the taxonomy lists but a bare mention does not evidence ("agile", "teamwork" in a
# job ad sentence). They stay in the list for display; scoring treats them as soft.
_PRACTICE = {"Agile", "Problem Solving", "Software Development Life Cycle"}


def skills_in(text: str) -> List[str]:
    return [h.name for h in sorted(extract_skill_hits(text, fuzzy=True).values(), key=lambda h: (-h.weight, h.first_pos))]


def _claims(text: str, known: Dict[str, str]) -> Dict[str, float]:
    from app.resume_ai.parser import _SKILL_YEARS  # local: parser imports this module

    out: Dict[str, float] = {}
    tax = load_taxonomy()
    for pattern in _SKILL_YEARS:
        for m in pattern.finditer(text):
            name = tax.canonical(m.group("skill").strip(" ,.:;()-"))
            if name and name in known:
                out[name] = max(out.get(name, 0.0), float(m.group("n")))
    return out


def extract(text: str, lines: List[str], sections: Dict[str, List[str]], entries: List[Dict[str, Any]], today: date) -> List[Dict[str, Any]]:
    tax = load_taxonomy()
    hits = extract_skill_hits(clean_for_skills(text), fuzzy=True)
    # Months of use per skill from the dated jobs that mention it.
    ranges: Dict[str, List[DateRange]] = {}
    last_end: Dict[str, str] = {}
    for entry in entries:
        blob = "\n".join([entry.get("title") or "", entry.get("company") or "", *entry["description"]])
        names = [h.name for h in extract_skill_hits(blob, fuzzy=True).values()] if blob.strip() else []
        entry["_skills"] = names
        for name in names:
            ranges.setdefault(name, []).append(entry["_range"])
            if entry["end"] > last_end.get(name, ""):
                last_end[name] = entry["end"]
    claims = _claims(text, {h.name: h.name for h in hits.values()})
    out: List[Dict[str, Any]] = []
    for hit in sorted(hits.values(), key=lambda h: (-h.weight, h.first_pos)):
        skill = tax.skills.get(hit.name)
        category = skill.category if skill else None
        months = total_months(ranges[hit.name]) if hit.name in ranges else 0
        out.append({
            "name": hit.name,
            "category": category,
            "is_soft": category in _SOFT_CATEGORIES or hit.name in _PRACTICE,
            "tier": "concept" if (category in _CONCEPT_CATEGORIES or hit.name in _CONCEPT_NAMES) and "skills" not in hit.sections else "tech",
            "weight": hit.weight,
            "count": hit.count,
            "sections": sorted(hit.sections),
            "via": sorted(hit.via),
            "months": months,
            "claimed_years": claims.get(hit.name),
            "last_used": last_end.get(hit.name),
        })
    return out


def skill_months(skills: List[Dict[str, Any]]) -> Dict[str, int]:
    return {s["name"]: s["months"] for s in skills}
