"""
Section extraction service for Education, Work Experience, and Projects from resume text.
Uses regular expressions, section header parsing, and rule-based heuristics.
"""
import re
from typing import List, Dict, Any, Optional

# Short abbreviations are matched case-sensitively via the scoped ``(?-i:...)`` flag even
# though callers search with IGNORECASE. Case-insensitively "B.E." matched the word "be"
# and "M.S." matched "ms", so "will be a great fit" became a degree record.
DEGREE_PATTERNS = [
    r"\b(?:B\.?\s?Tech|Bachelor of Technology)\b",
    r"(?-i:\bB\.\s?E\b|\bBE\b)|\bBachelor of Engineering\b",
    r"(?-i:\bB\.\s?Sc\b|\bB\.\s?S\b|\bBSc\b|\bBS\b)|\bBachelor of Science\b",
    r"(?-i:\bB\.?\s?C\.?\s?A\b)|\bBachelor of Computer Applications\b",
    r"\b(?:M\.?\s?Tech|Master of Technology)\b",
    r"(?-i:\bM\.\s?Sc\b|\bM\.\s?S\b|\bMSc\b|\bMS\b(?!\s*(?:Office|Word|Excel|Access|SQL|Project|Teams|Azure|Dynamics|Power)))|\bMaster of Science\b",
    r"(?-i:\bM\.?\s?C\.?\s?A\b)|\bMaster of Computer Applications\b",
    r"(?-i:\bMBA\b)|\bMaster of Business Administration\b",
    r"\b(?:Ph\.?\s?D\.?|Doctor of Philosophy)(?![A-Za-z])",
    r"\b(?:Diploma in [A-Za-z ]+)\b",
    r"\b(?:Bachelor['’]?s|Master['’]?s)\b",
]

YEAR_PATTERN = r"\b(19\d{2}|20\d{2})\b"
# A grade needs a label ("CGPA 8.2") or a scale ("8.2/10"). The old pattern had an optional
# label, so any stray number near a degree ("3 months", "12 projects") became the CGPA.
CGPA_PATTERN = (
    r"(?:CGPA|GPA|Percentage|Percent|Grade)\s*[:=\-]?\s*(\d{1,3}(?:\.\d{1,2})?)"
    r"|(?<![\d.])(\d(?:\.\d{1,2})?)\s*/\s*(?:10|4(?:\.0)?)(?![\d.])"
)
_MAX_DEGREE_LINE = 160  # a degree mention inside a long sentence is prose, not a credential


def _education_text(text: str) -> str:
    """The Education section when the resume has one, else the whole text."""
    from app.services.resume_sections import split_sections

    return split_sections(text or "").get("education") or text or ""


def extract_education(text: str) -> List[Dict[str, Any]]:
    """
    Extract educational credentials, institutions, and graduation years.

    Searches only the Education section when one exists: scanning the whole resume let
    the context window run into the next section and pick up a job's year as the
    graduation year.
    """
    education_records = []
    seen = set()
    lines = _education_text(text).splitlines()

    for i, line in enumerate(lines):
        if len(line) > _MAX_DEGREE_LINE:
            continue
        for pattern in DEGREE_PATTERNS:
            match = re.search(pattern, line, re.IGNORECASE)
            if match:
                degree = match.group(0).strip()
                key = (degree.lower(), line.strip().lower())
                if key in seen:
                    break
                seen.add(key)
                # Search nearby context (+/- 2 lines) for institution and year
                context_str = " ".join(lines[max(0, i - 1):min(len(lines), i + 3)])

                # The degree's own line is the best source for its dates.
                years = re.findall(YEAR_PATTERN, line) or re.findall(YEAR_PATTERN, context_str)
                grad_year = years[-1] if years else None

                cgpa_match = re.search(CGPA_PATTERN, context_str, re.IGNORECASE)
                cgpa = (cgpa_match.group(1) or cgpa_match.group(2)) if cgpa_match else None

                education_records.append({
                    "degree": degree,
                    "institution_context": line.strip(),
                    "year": grad_year,
                    "grade_or_cgpa": cgpa,
                })
                break

    # If no explicit degree pattern matched, search for educational keywords
    if not education_records and re.search(r"\b(University|Institute|College|School|Academy)\b", text, re.IGNORECASE):
        for line in text.splitlines():
            # Same institution words as the guard above; "School" alone stays excluded
            # (too many non-education hits) but "School of X" and Academy are real institutions.
            if re.search(r"\b(University|Institute|College|Academy|School of)\b", line, re.IGNORECASE):
                education_records.append({
                    "degree": "Higher Education",
                    "institution_context": line.strip(),
                    "year": None,
                    "grade_or_cgpa": None,
                })
                break

    return education_records


# "5+ years of experience", "3 years' experience", "7 years professional experience".
# "experience" must follow the number: the old pattern made it optional, so a skill tag such
# as "Python (2 years)" was read as the candidate's total experience.
_YEARS_CLAIM = re.compile(
    r"(\d{1,2}(?:\.\d+)?)\s*\+?\s*years?[\s']*(?:of\s+)?(?:[a-z]+\s+){0,2}experience",
    re.IGNORECASE,
)


def _dated_years(text: str) -> Optional[float]:
    """Years covered by the dated entries of the Experience section (overlaps counted once)."""
    # Imported here: resume_parser imports this module.
    from app.services.resume_parser import parse_experience, total_months
    from app.services.resume_sections import split_sections

    section = split_sections(text).get("experience", "")
    if not section:
        return None
    months = total_months(parse_experience(section))
    return round(months / 12, 1) if months else None


def extract_experience(text: str) -> Dict[str, Any]:
    """
    Estimate professional experience, identify job titles, and extract experience snippets.

    Years are the larger of the dated work history and an explicit "N years of experience"
    claim. Dates alone undercount when entries are missed; a claim alone is the candidate's
    own number. Taking the larger one avoids penalising either style of resume.
    """
    from app.services.resume_sections import split_sections

    job_title_patterns = [
        r"\b(?:Senior|Junior|Lead|Principal)?\s*(?:Software|Frontend|Backend|Full[\s-]Stack|DevOps|Data|Machine Learning|AI|QA|Cloud)?\s*(?:Engineer|Developer|Architect|Scientist|Consultant|Intern|Specialist)\b",
        r"\b(?:Product|Project|Technical)?\s*Manager\b",
        r"\b(?:Data|Business|System)\s*Analyst\b",
    ]

    # Titles come from the Experience section when there is one; the Skills and Projects
    # sections mention "developer" and "engineer" in ways that are not job titles.
    sections = split_sections(text or "")
    role_source = sections.get("experience") or text or ""

    identified_roles: List[str] = []
    for line in role_source.splitlines():
        for pattern in job_title_patterns:
            for m in re.finditer(pattern, line, re.IGNORECASE):
                role = re.sub(r"\s+", " ", m.group(0)).strip()
                if len(role) > 3 and role.lower() not in {r.lower() for r in identified_roles}:
                    identified_roles.append(role)
    # "Engineer" next to "Software Engineer" is the same title found twice.
    identified_roles = [
        r for r in identified_roles
        if not any(r.lower() != o.lower() and r.lower() in o.lower() for o in identified_roles)
    ]

    claims = [float(m.group(1)) for m in _YEARS_CLAIM.finditer(text or "")]
    candidates = [v for v in (_dated_years(text or ""), max(claims) if claims else None) if v is not None]
    estimated_years: Optional[float] = max(candidates) if candidates else None

    return {
        "estimated_years": estimated_years,
        "identified_roles": identified_roles[:5],  # top identified roles
        "has_internship": bool(re.search(r"\bintern(?:ship)?\b", text or "", re.IGNORECASE)),
    }


# A bullet that lost its glyph in PDF extraction still starts with an action verb.
_ACTION_VERBS = frozenset(
    "built led ran wrote made used won drove cut set took taught developed designed implemented created "
    "integrated deployed managed improved reduced increased optimized optimised automated collaborated "
    "engineered architected launched migrated tested analysed analyzed trained achieved delivered "
    "responsible worked leveraged utilized utilised applied enabled".split()
)
_PROJECT_LABEL = re.compile(
    r"^(?:tech(?:nologies)?(?: stack)?|stack|tools(?: used)?|built (?:with|using)|environment|link|github|demo)\s*[:\-]",
    re.IGNORECASE,
)
_BULLETS = ("-", "•", "*", "–", "·", "▪", "‣")


def _starts_project(clean: str) -> bool:
    """
    Whether a line opens a new project rather than continuing the current one.

    The old rule was "short and not a bullet", which made every unbulleted description
    line its own project. PDF extraction often drops bullet glyphs, so that was common.
    """
    if clean.startswith(_BULLETS) or len(clean) >= 100 or clean.endswith((".", ",", ";")):
        return False
    if _PROJECT_LABEL.match(clean) or clean[0].islower():
        return False
    first = re.split(r"\W+", clean, maxsplit=1)[0].lower()
    return first not in _ACTION_VERBS


def extract_projects(text: str) -> List[Dict[str, Any]]:
    """
    Extract personal, academic, or professional projects mentioned in resume text.
    """
    from app.services.resume_sections import split_sections

    section = split_sections(text or "").get("projects", "")
    projects: List[Dict[str, Any]] = []
    current = None
    for line in section.splitlines():
        clean = line.strip()
        if not clean:
            continue
        if current is None or _starts_project(clean):
            if current:
                projects.append(current)
            current = {"title": clean, "description": []}
        else:
            current["description"].append(clean.lstrip("".join(_BULLETS) + " "))
    if current:
        projects.append(current)

    # Format project descriptions into unified strings
    return [
        {
            "title": p["title"],
            "description": " ".join(p["description"]) if p["description"] else p["title"],
        }
        for p in projects[:6]
    ]
