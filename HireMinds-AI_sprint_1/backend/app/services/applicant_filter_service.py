"""
Recruiter applicant filters and application timelines (lane Y).

Skill filters sit on top of ``skill_matcher.compute_skill_match`` (contract C10),
so aliases such as "js" / "JavaScript" match the same way as in scoring. The
candidate's skills are their own corrections when they reviewed the resume,
otherwise the extracted list, exactly as the interview and matching code read them.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.job import ApplicationEvent, Job, JobApplication
from app.services import skill_matcher


def resume_skills(application: JobApplication) -> List[str]:
    resume = getattr(application, "resume", None)
    if resume is None:
        return []
    skills = list(getattr(resume, "extracted_skills", None) or [])
    if getattr(resume, "is_reviewed_by_candidate", False):
        corrected = getattr(resume, "candidate_corrected_data", None) or {}
        if isinstance(corrected, dict) and corrected.get("skills"):
            skills = list(corrected["skills"])
    return [str(s).strip() for s in skills if str(s).strip()]


def clean_terms(terms: Optional[List[str]]) -> List[str]:
    """Split comma-separated query values, drop blanks, keep order, de-duplicate case-insensitively."""
    seen, out = set(), []
    for chunk in terms or []:
        for term in str(chunk).split(","):
            term = term.strip()
            if term and term.lower() not in seen:
                seen.add(term.lower())
                out.append(term)
    return out


def skill_match_for(application: JobApplication, must_have: List[str], nice_to_have: List[str]) -> Dict[str, Any]:
    """Which of the recruiter's must-have / nice-to-have skills this candidate has."""
    result = skill_matcher.compute_skill_match(resume_skills(application), must_have, nice_to_have)
    return {
        "matched_must_have": result["matched_required"],
        "missing_must_have": result["missing_required"],
        "matched_nice_to_have": result["matched_preferred"],
        "missing_nice_to_have": result["missing_preferred"],
    }


def filter_applications(
    applications: List[JobApplication], must_have: List[str], nice_to_have: List[str]
) -> List[tuple[JobApplication, Optional[Dict[str, Any]]]]:
    """
    Keep applications that have EVERY must-have skill and, when nice-to-have skills
    are given, at least ONE of them. Returns ``(application, skill_match)`` pairs;
    ``skill_match`` is None when no skill filter was given. With nice-to-have skills
    the best-covered candidates come first (stable: ties keep the incoming order).
    """
    if not must_have and not nice_to_have:
        return [(a, None) for a in applications]
    kept = []
    for application in applications:
        match = skill_match_for(application, must_have, nice_to_have)
        if match["missing_must_have"]:
            continue
        if nice_to_have and not match["matched_nice_to_have"]:
            continue
        kept.append((application, match))
    if nice_to_have:
        kept.sort(key=lambda pair: -len(pair[1]["matched_nice_to_have"]))
    return kept


# --------------------------------------------------------------------------- #
# Timeline                                                                     #
# --------------------------------------------------------------------------- #
def load_application_for_viewer(db: Session, application_id: int, user) -> tuple[JobApplication, bool]:
    """
    ``(application, is_recruiter_view)``. The job's recruiter and admins get the full
    view; the candidate who owns the application gets the limited one. Anyone else, or
    a missing id, gets 404 (never 403, so an id's existence is not leaked).
    """
    application = db.get(JobApplication, application_id)
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job application not found.")
    role = getattr(getattr(user, "role", None), "value", None)
    job: Job = application.job
    if role == "admin" or (role == "recruiter" and job.recruiter_id == user.id):
        return application, True
    if role == "candidate" and application.candidate_id == user.id:
        return application, False
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job application not found.")


def build_timeline(db: Session, application: JobApplication, recruiter_view: bool) -> List[Dict[str, Any]]:
    """Events oldest first. The candidate view omits reasons, details and actor ids."""
    events = (
        db.query(ApplicationEvent)
        .filter(ApplicationEvent.application_id == application.id)
        .order_by(ApplicationEvent.created_at, ApplicationEvent.id)
        .all()
    )
    out = []
    for event in events:
        item: Dict[str, Any] = {
            "id": event.id,
            "from_status": event.from_status,
            "to_status": event.to_status,
            "actor_type": event.actor_type,
            "created_at": event.created_at,
        }
        if recruiter_view:
            item.update(actor_id=event.actor_id, reason=event.reason, details=event.details)
        out.append(item)
    return out
