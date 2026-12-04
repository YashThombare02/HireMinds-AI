"""
Resume improvement suggestions (V6, contract C9).

Rule-based and deterministic: no LLM, no network, so the same resume always gets
the same advice and it works offline. Every suggestion points at something found
(or not found) in the resume, and job-specific ones are phrased "if you have this"
because the resume alone cannot prove a skill is absent from the candidate's
experience.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.resume_insight import ResumeSuggestion

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
_WEAK_OPENERS = re.compile(r"^(?:responsible for|worked on|helped|duties included|assisted with|involved in)\b", re.I)


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def resume_fingerprint(resume) -> str:
    """Changes whenever anything the suggestions depend on changes."""
    from app.services.ats_service import _resume_skills

    return _digest([
        getattr(resume, "content_hash", None),
        sorted(_resume_skills(resume)),
        bool(getattr(resume, "is_reviewed_by_candidate", False)),
        getattr(resume, "candidate_corrected_data", None),
        getattr(resume, "parser_version", None),
    ])


def job_fingerprint(job) -> str:
    return _digest([
        job.title, job.description, sorted(job.required_skills or []), sorted(job.preferred_skills or []),
        job.min_experience_years, job.required_education,
    ])


def _suggestion(sid: str, category: str, severity: str, title: str, detail: str, **extra) -> Dict[str, Any]:
    # Contract C9 requires ``evidence``: the resume lines that triggered the advice when there are
    # some, otherwise the measured facts (counts, dates, the skill concerned).
    evidence = extra.get("examples") or (dict(extra) if extra else None)
    return {"id": sid, "category": category, "severity": severity, "title": title, "detail": detail,
            "evidence": evidence, **extra}


def _parsed(resume) -> Dict[str, Any]:
    stored = getattr(resume, "parsed_resume", None)
    if isinstance(stored, dict) and stored:
        return stored
    from app.services.resume_parser import parse_resume

    return parse_resume(getattr(resume, "raw_text", "") or "")


def _gap_months(experience: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    dated = sorted((e for e in experience if e.get("start") and e.get("end")), key=lambda e: e["start"])
    gaps = []
    for prev, nxt in zip(dated, dated[1:]):
        py, pm = map(int, prev["end"].split("-"))
        ny, nm = map(int, nxt["start"].split("-"))
        months = (ny - py) * 12 + (nm - pm) - 1
        if months > 6:
            gaps.append({"after": prev["end"], "before": nxt["start"], "months": months})
    return gaps


def general_suggestions(resume) -> List[Dict[str, Any]]:
    from app.services.ats_service import _resume_skills

    parsed = _parsed(resume)
    found = set(parsed.get("sections_found") or [])
    skills = _resume_skills(resume)
    text = getattr(resume, "raw_text", "") or ""
    words = len(text.split())
    experience = parsed.get("experience") or []
    out: List[Dict[str, Any]] = []

    if "skills" not in found:
        out.append(_suggestion("add-skills-section", "structure", "medium", "Add a dedicated Skills section",
                               "No Skills heading was found. A clearly labelled list lets applicant tracking "
                               "systems and recruiters find your technologies at a glance."))
    if len(skills) < 8:
        out.append(_suggestion("few-skills", "skills", "medium", "List more of your technical skills",
                               f"Only {len(skills)} skills were recognised. Add the languages, frameworks, "
                               "databases and tools you have actually used.", count=len(skills)))
    if "summary" not in found:
        out.append(_suggestion("add-summary", "structure", "low", "Add a short professional summary",
                               "Two or three lines at the top stating your role, years of experience and "
                               "strongest skills help a recruiter place you quickly."))
    if "education" not in found and not parsed.get("education"):
        out.append(_suggestion("add-education", "structure", "medium", "Add an Education section",
                               "No education details were found; many roles filter on degree and field."))
    if "experience" in found and not experience:
        out.append(_suggestion("add-dates", "experience", "high", "Add dates to your experience entries",
                               "An Experience section exists but no job with a start and end date could be read. "
                               "Use a format like 'Jun 2021 - Mar 2023'."))
    if "projects" not in found and (parsed.get("total_experience_months") or 0) < 24:
        out.append(_suggestion("add-projects", "structure", "medium", "Add a Projects section",
                               "With limited work history, projects (with their tech stack and what you built) "
                               "are the main evidence of your skills."))

    bullets = [b for e in experience for b in e.get("description", [])]
    if len(bullets) >= 3:
        plain = [b for b in bullets if not re.search(r"\d", b)]
        if len(plain) / len(bullets) > 0.6:
            out.append(_suggestion("quantify-impact", "experience", "medium", "Quantify your achievements",
                                   f"{len(plain)} of {len(bullets)} experience bullets contain no numbers. "
                                   "Add scale or results (users served, % faster, cost saved) where you can.",
                                   examples=plain[:2]))
        weak = [b for b in bullets if _WEAK_OPENERS.match(b)]
        if weak:
            out.append(_suggestion("stronger-verbs", "experience", "low", "Start bullets with action verbs",
                                   "Phrases like 'Responsible for' describe duties, not impact. Lead with what you "
                                   "did: 'Built', 'Reduced', 'Led'.", examples=weak[:2]))
    for gap in _gap_months(experience):
        out.append(_suggestion("employment-gap", "experience", "low", "Explain the gap in your timeline",
                               f"About {gap['months']} months between {gap['after']} and {gap['before']}. A line "
                               "about study, freelance work or a break avoids questions.", **gap))
    if words < 150:
        out.append(_suggestion("too-short", "length", "high", "Your resume looks very short",
                               f"Only {words} words were read. Add detail on responsibilities, projects and results.",
                               words=words))
    elif words > 1100:
        out.append(_suggestion("too-long", "length", "low", "Consider trimming your resume",
                               f"About {words} words. Keep the strongest, most recent and most relevant material.",
                               words=words))
    return out


def job_suggestions(resume, job) -> List[Dict[str, Any]]:
    from app.services import matching_engine

    requirements = matching_engine.match_requirements(resume, job)
    out: List[Dict[str, Any]] = []
    missing = [i for i in requirements["items"] if i["kind"] == "skill" and i["status"] == "missing"]
    for item in missing[:6]:
        severity = "high" if item["importance"] == "required" else "low"
        out.append(_suggestion(
            f"job-missing-{re.sub(r'[^a-z0-9]+', '-', item['requirement'].lower()).strip('-')}", "job-fit", severity,
            f"The job asks for {item['requirement']}",
            f"{item['requirement']} does not appear in your resume. If you have used it, add it to your skills and "
            "mention where you applied it; if not, a small project or course would close this gap.",
            skill=item["requirement"], importance=item["importance"]))
    for item in [i for i in requirements["items"] if i["kind"] == "skill" and i["status"] == "partial"][:4]:
        related = item.get("related_skill")
        out.append(_suggestion(
            f"job-partial-{re.sub(r'[^a-z0-9]+', '-', item['requirement'].lower()).strip('-')}", "job-fit", "medium",
            f"Show stronger evidence for {item['requirement']}",
            (f"Your resume shows {related}, which is related. " if related else "")
            + f"State clearly how you have used {item['requirement']}.",
            skill=item["requirement"]))
    sections = {s["section"]: s for s in matching_engine.compare_sections(resume, job, requirements)}
    if sections["experience"]["status"] == "weak":
        out.append(_suggestion("job-experience", "job-fit", "medium", "Experience is below the job's minimum",
                               sections["experience"]["detail"] + " Emphasise relevant internships, freelance "
                               "work and projects to show equivalent depth."))
    return out


def build_suggestions(resume, job=None) -> Dict[str, Any]:
    items = general_suggestions(resume) + (job_suggestions(resume, job) if job is not None else [])
    items.sort(key=lambda s: _SEVERITY_ORDER[s["severity"]])
    counts = {level: sum(1 for s in items if s["severity"] == level) for level in _SEVERITY_ORDER}
    return {
        "resume_id": resume.id,
        "scope": f"job:{job.id}" if job is not None else "general",
        "job_id": job.id if job is not None else None,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "suggestions": items,
        "summary": {**counts, "total": len(items)},
    }


def get_suggestions(db: Session, resume, job=None, refresh: bool = False) -> Dict[str, Any]:
    """Cached suggestions; recomputed when the resume (or the job) changed or ``refresh`` is set."""
    scope = f"job:{job.id}" if job is not None else "general"
    fingerprint = resume_fingerprint(resume)
    context = job_fingerprint(job) if job is not None else None
    row = (
        db.query(ResumeSuggestion)
        .filter(ResumeSuggestion.resume_id == resume.id, ResumeSuggestion.scope_key == scope)
        .first()
    )
    if row and not refresh and row.resume_fingerprint == fingerprint and row.context_fingerprint == context:
        return {**row.payload, "cached": True}
    payload = build_suggestions(resume, job)
    if row is None:
        row = ResumeSuggestion(resume_id=resume.id, scope_key=scope)
        db.add(row)
    row.resume_fingerprint, row.context_fingerprint, row.payload = fingerprint, context, payload
    db.commit()
    return {**payload, "cached": False}
