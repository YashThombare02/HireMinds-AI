"""
Split cleaned resume lines into named sections.

A line is a heading when, stripped of decoration (numbering, colons, symbols), it is a known heading
phrase, or begins with one and adds at most two more words ("Education & Training"), or is a one-edit
typo of one when written in capitals. "Skills: Python, SQL" is a heading plus inline content.
Unknown short capitalised lines are NOT treated as headings: "ORBITEK SOLUTIONS" inside the experience
block is a company, and cutting the section there would lose the rest of the job history.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

from app.resume_ai.textclean import is_bullet

HEADINGS: Dict[str, Tuple[str, ...]] = {
    "summary": ("summary", "professional summary", "career summary", "executive summary", "profile", "professional profile",
                "personal profile", "objective", "career objective", "professional objective", "about me", "about",
                "summary of qualifications", "overview", "highlights", "career profile"),
    "skills": ("skills", "technical skills", "key skills", "core skills", "core competencies", "competencies", "skills & tools",
               "skills and tools", "tech stack", "technologies", "tools & technologies", "tools and technologies",
               "technical expertise", "technical proficiency", "areas of expertise", "expertise", "skill set", "skillset",
               "technical skill set", "it skills", "computer skills", "professional skills", "strengths", "technical summary",
               "languages & frameworks", "tools"),
    "experience": ("experience", "work experience", "professional experience", "employment", "employment history",
                   "work history", "career history", "internships", "internship", "internship experience", "relevant experience",
                   "professional background", "work experience & internships", "industry experience", "experience summary",
                   "employment experience", "job history", "professional history", "career experience", "training & internships",
                   "internships & experience", "experience & internships", "where i've worked"),
    "projects": ("projects", "academic projects", "personal projects", "key projects", "selected projects", "project experience",
                 "technical projects", "major projects", "side projects", "project work", "notable projects", "projects & research",
                 "software projects", "capstone projects", "project"),
    "education": ("education", "academic background", "academics", "academic qualifications", "qualifications",
                  "educational qualification", "educational qualifications", "education & training", "academic profile",
                  "education and training", "academic credentials", "educational background", "scholastic record", "academic record"),
    "certifications": ("certifications", "certificates", "certification", "licenses & certifications", "licenses and certifications",
                       "courses", "certifications & courses", "training", "courses & certifications", "professional certifications",
                       "training & certifications", "online courses", "licenses", "courses and certifications"),
    "achievements": ("achievements", "awards", "honors", "honours", "accomplishments", "awards & achievements", "awards and honors",
                     "achievements & awards", "recognition", "key achievements", "scholarships", "honors & awards"),
    "other": ("interests", "hobbies", "hobbies & interests", "languages", "references", "extracurricular", "extra curricular",
              "extracurricular activities", "extra-curricular", "activities", "publications", "volunteer", "volunteering",
              "volunteer experience", "personal details", "personal information", "declaration", "additional information",
              "additional details", "misc", "patents", "leadership", "positions of responsibility", "co-curricular activities",
              "interests & hobbies", "social", "links", "contact", "personal", "other"),
}
LOOKUP: Dict[str, str] = {phrase: kind for kind, phrases in HEADINGS.items() for phrase in phrases}
# "Tech Stack:" opens the skills block at top level but is only a label inside a project or job.
_LABEL_INSIDE = {"tech stack", "technologies", "tools & technologies", "tools and technologies", "tools"}
_ENTRY_SECTIONS = {"projects", "experience"}
_HEAD_LEXICON = sorted(LOOKUP, key=len, reverse=True)
_CORE_NOUNS = {"experience": "experience", "skills": "skills", "projects": "projects", "education": "education",
               "certifications": "certifications", "achievements": "achievements", "qualifications": "education"}
_FILLER = {"the", "my", "of", "and", "with", "for", "in", "at", "on", "a", "an"}


def _squash(line: str) -> str:
    s = re.sub(r"^\s*(?:\d{1,2}[.)]\s+|[IVX]{1,4}[.)]\s+)", "", line)       # "1. Skills", "II) Education"
    s = re.sub(r"[^\w&/' ]+", " ", s).strip().lower()
    return re.sub(r"\s+", " ", s)


def match_heading(line: str) -> Optional[str]:
    """Canonical section for a heading-only line, else None."""
    if is_bullet(line):
        return None
    cleaned = _squash(line)
    if not cleaned or len(cleaned) > 45 or len(cleaned.split()) > 6:
        return None
    if cleaned in LOOKUP:
        return LOOKUP[cleaned]
    stripped = line.strip().rstrip(":").strip()
    shouty = stripped.isupper() or stripped.istitle() or line.rstrip().endswith(":")
    words = cleaned.split()
    if shouty and len(words) <= 4:
        # "Education & Training Details": a known phrase plus up to two filler words.
        for phrase in _HEAD_LEXICON:
            if cleaned.startswith(phrase + " ") and len(words) - len(phrase.split()) <= 2 and len(phrase) >= 5:
                rest = cleaned[len(phrase) + 1:]
                if re.fullmatch(r"(?:details|summary|section|background|profile|history|record|and \w+|& \w+|\w+)", rest):
                    return LOOKUP[phrase]
        # "Research Experience", "Technical Projects": a qualifier in front of a core heading noun.
        if len(words) <= 3 and words[-1] in _CORE_NOUNS and len(words) >= 2 and not any(w in _FILLER for w in words[:-1]):
            return _CORE_NOUNS[words[-1]]
        if stripped.isupper():
            for phrase in _HEAD_LEXICON:
                if abs(len(phrase) - len(cleaned)) <= 1 and len(phrase) >= 6 and SequenceMatcher(None, phrase, cleaned).ratio() >= 0.9:
                    return LOOKUP[phrase]
    return None


def split_inline(line: str, current: str) -> Tuple[Optional[str], Optional[str]]:
    """(section, content) for "Skills: Python, SQL"-style lines, else (None, None)."""
    if ":" not in line or is_bullet(line):
        return None, None
    head, _, rest = line.partition(":")
    rest = rest.strip()
    if not rest or len(head) > 40:
        return None, None
    key = _squash(head)
    kind = LOOKUP.get(key)
    if kind is None:
        return None, None
    if current in _ENTRY_SECTIONS and key in _LABEL_INSIDE:
        return None, None
    # Inside the skills block, "Languages: Python" is a category label, not a new section.
    if current == "skills" and kind in ("other", "skills"):
        return None, None
    return kind, rest


def classify(line: str, current: str) -> Tuple[Optional[str], Optional[str]]:
    stripped = line.strip()
    if not stripped:
        return None, None
    kind = match_heading(stripped)
    if kind:
        # A bare "Tech Stack" line is a heading even inside a project: as a label it always carries
        # content on the same line ("Tech Stack: React, Node"), which split_inline handles.
        if current == "skills" and kind == "other" and _squash(stripped) in {"languages", "tools"}:
            return None, None
        return kind, None
    return split_inline(stripped, current)


def split_sections(lines: List[str]) -> Dict[str, List[str]]:
    """Section name -> lines. Lines before the first heading are ``header``; repeated sections concatenate."""
    out: Dict[str, List[str]] = {"header": []}
    current = "header"
    for line in lines:
        kind, inline = classify(line, current)
        if kind:
            current = kind
            out.setdefault(current, [])
            if inline:
                out[current].append(inline)
            continue
        out[current].append(line)
    return {k: v for k, v in out.items() if any(x.strip() for x in v)}
