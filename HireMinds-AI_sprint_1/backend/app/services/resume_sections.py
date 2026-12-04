"""
Split resume text into named sections by their headings.

Used for location weighting (a skill listed under SKILLS is stronger evidence
than a passing mention in a summary) and by the structured parser.
"""
from __future__ import annotations

import re
from typing import Dict, List, Tuple

# Heading synonyms -> canonical section name. Matching is on the whole line.
_HEADINGS: Dict[str, Tuple[str, ...]] = {
    "summary": ("summary", "professional summary", "profile", "objective", "career objective", "about me", "about"),
    "skills": ("skills", "technical skills", "key skills", "core skills", "core competencies", "skills & tools",
               "skills and tools", "tech stack", "technologies", "tools & technologies", "competencies"),
    "experience": ("experience", "work experience", "professional experience", "employment", "employment history",
                   "work history", "internships", "internship experience"),
    "projects": ("projects", "academic projects", "personal projects", "key projects", "selected projects"),
    "education": ("education", "academic background", "academics", "qualifications", "educational qualification"),
    "certifications": ("certifications", "certificates", "licenses & certifications", "courses",
                       "certifications & courses", "training"),
    "achievements": ("achievements", "awards", "honors", "accomplishments", "awards & achievements"),
    "other": ("interests", "hobbies", "languages", "references", "extracurricular", "activities", "publications"),
}

_HEADING_LOOKUP = {alias: key for key, aliases in _HEADINGS.items() for alias in aliases}


def heading_of(line: str):
    """Canonical section for a heading line, or None when the line is not a heading."""
    cleaned = re.sub(r"[^\w&/ ]+", " ", line).strip().lower()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned or len(cleaned) > 40:
        return None
    return _HEADING_LOOKUP.get(cleaned)


# "Tech Stack: ..." is a heading at top level but only a label inside a project or job.
_LABEL_ONLY_INSIDE = {"tech stack", "technologies", "tools & technologies", "tools and technologies"}
_ENTRY_SECTIONS = {"projects", "experience"}


def classify_line(stripped: str, current: str):
    """
    (section, inline_content) when the line starts a section, else (None, None).
    ``inline_content`` is the text after "Skills:" on the same line, if any.
    """
    if not stripped:
        return None, None
    heading = heading_of(stripped)
    if heading:
        label = re.sub(r"[^\w&/ ]+", " ", stripped).strip().lower()
        if current in _ENTRY_SECTIONS and label in _LABEL_ONLY_INSIDE:
            return None, None
        return heading, None
    if ":" in stripped:
        head, _, rest = stripped.partition(":")
        inline_heading = heading_of(head)
        if inline_heading and rest.strip():
            label = re.sub(r"[^\w&/ ]+", " ", head).strip().lower()
            if current in _ENTRY_SECTIONS and label in _LABEL_ONLY_INSIDE:
                return None, None
            return inline_heading, rest.strip()
    return None, None


def split_sections(text: str) -> Dict[str, str]:
    """
    Map canonical section name -> text. Text before the first heading is
    ``header``. A section that appears twice is concatenated.
    """
    sections: Dict[str, List[str]] = {"header": []}
    current = "header"
    for line in (text or "").splitlines():
        heading, inline = classify_line(line.strip(), current)
        if heading:
            current = heading
            sections.setdefault(current, [])
            if inline:
                sections[current].append(inline)
            continue
        sections[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in sections.items() if "".join(lines).strip()}
