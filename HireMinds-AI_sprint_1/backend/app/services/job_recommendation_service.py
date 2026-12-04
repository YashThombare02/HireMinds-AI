"""
Job recommendations for a resume (V6, contract C8).

Scores every active job without the full ATS pipeline: no ``MatchResult`` rows are
written and no model is loaded, so a candidate browsing "Jobs for you" costs one
pass over the active jobs. The result is cached per resume and recomputed when the
resume changes or any active job is added, edited or deactivated.

The score here is a ranking aid, not the ATS score; the detailed ATS score is still
computed when the candidate applies.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.job import Job, JobApplication
from app.models.resume_insight import ResumeJobRecommendation
from app.services import matching_engine
from app.services.resume_suggestion_service import resume_fingerprint
from app.services.skill_taxonomy import load_taxonomy

_W_SKILLS, _W_TEXT, _W_EXPERIENCE = 0.60, 0.25, 0.15
# Cosine similarity between a resume and a job is rarely above ~0.5 even for a
# strong fit, so it is scaled before blending.
_TEXT_SATURATION = 0.5


def jobs_fingerprint(db: Session) -> str:
    count, newest = db.query(func.count(Job.id), func.max(Job.updated_at)).filter(Job.is_active.is_(True)).one()
    return f"{count}:{newest}"


def _years(resume) -> Optional[float]:
    months = getattr(resume, "total_experience_months", None)
    if isinstance(months, (int, float)) and months:
        return round(months / 12, 1)
    legacy = getattr(resume, "extracted_experience", None)
    value = legacy.get("estimated_years") if isinstance(legacy, dict) else None
    return float(value) if isinstance(value, (int, float)) else None


def score_job(resume, job, corpus, resume_skills: set, resume_text: str) -> Dict[str, Any]:
    from app.services.ats_service import _job_text

    taxonomy = load_taxonomy()
    required = [s for s in (job.required_skills or []) if isinstance(s, str) and s.strip()]
    preferred = [s for s in (job.preferred_skills or []) if isinstance(s, str) and s.strip()]
    wanted = required or preferred
    canon = {s: taxonomy.canonical(s) or s for s in wanted}
    matched = [s for s in wanted if canon[s] in resume_skills]
    missing = [s for s in wanted if canon[s] not in resume_skills]
    skill_part: Optional[float] = len(matched) / len(wanted) if wanted else None

    text_part: Optional[float] = None
    if corpus.usable:
        sim = corpus.tfidf_similarity(resume_text, _job_text(job))
        text_part = min(1.0, (sim or 0.0) / _TEXT_SATURATION)

    years, needed = _years(resume), float(job.min_experience_years or 0)
    exp_part: Optional[float] = None
    if needed <= 0:
        exp_part = 1.0
    elif years is not None:
        exp_part = min(1.0, years / needed)

    parts = [(skill_part, _W_SKILLS), (text_part, _W_TEXT), (exp_part, _W_EXPERIENCE)]
    known = [(v, w) for v, w in parts if v is not None]
    total_weight = sum(w for _, w in known)
    score = sum(v * w for v, w in known) / total_weight * 100.0 if total_weight else 0.0

    reasons: List[str] = []
    if wanted:
        label = "required" if required else "preferred"
        reasons.append(f"Matches {len(matched)} of {len(wanted)} {label} skills"
                       + (f" ({', '.join(matched[:5])})" if matched else ""))
    if needed > 0 and years is not None:
        reasons.append(f"{years:g} years of experience found; the job asks for {needed:g}"
                       + (" — meets it" if years >= needed else ""))
    elif needed > 0:
        reasons.append(f"The job asks for {needed:g} years; your resume's dates could not be read")
    return {
        "job_id": job.id, "title": job.title, "company_name": job.company_name,
        "location": job.location, "job_type": job.job_type,
        "match_score": round(score, 1),
        "match_percent": int(round(score)),
        "reason": "; ".join(reasons),
        "matched_skills": matched, "missing_skills": missing, "reasons": reasons,
        "min_experience_years": needed,
    }


def compute_recommendations(db: Session, resume) -> List[Dict[str, Any]]:
    from app.services.ats_service import _resume_skills, sanitize_text_for_scoring

    taxonomy = load_taxonomy()
    resume_skills = {taxonomy.canonical(s) or s for s in _resume_skills(resume)}
    resume_text = sanitize_text_for_scoring(getattr(resume, "raw_text", "") or "")
    corpus = matching_engine.get_job_corpus(db)
    jobs = db.query(Job).filter(Job.is_active.is_(True)).all()
    scored = [score_job(resume, job, corpus, resume_skills, resume_text) for job in jobs]
    # A job sharing no required skill with the resume is noise, not a recommendation.
    scored = [s for s in scored if s["matched_skills"] or not (s["matched_skills"] or s["missing_skills"])]
    scored.sort(key=lambda s: (-s["match_score"], s["job_id"]))
    return scored


def get_recommendations(
    db: Session, resume, limit: Optional[int] = None, refresh: bool = False
) -> Dict[str, Any]:
    limit = limit or settings.RECOMMENDED_JOBS_LIMIT
    fingerprint, jobs_fp = resume_fingerprint(resume), jobs_fingerprint(db)
    row = db.query(ResumeJobRecommendation).filter(ResumeJobRecommendation.resume_id == resume.id).first()
    cached = bool(row and not refresh and row.resume_fingerprint == fingerprint and row.jobs_fingerprint == jobs_fp)
    if cached:
        items = row.payload
    else:
        items = compute_recommendations(db, resume)
        if row is None:
            row = ResumeJobRecommendation(resume_id=resume.id)
            db.add(row)
        row.resume_fingerprint, row.jobs_fingerprint = fingerprint, jobs_fp
        row.job_count, row.payload = len(items), items
        db.commit()
    # The list is cached; whether the candidate has applied is live state, not cached.
    applied = {
        job_id for (job_id,) in db.query(JobApplication.job_id)
        .filter(JobApplication.candidate_id == resume.user_id).all()
    }
    page = [{**item, "already_applied": item["job_id"] in applied} for item in items[:limit]]
    return {
        "resume_id": resume.id,
        "generated_at": (row.updated_at or datetime.now(timezone.utc)).isoformat(),
        "cached": cached,
        "total_candidates": len(items),
        "jobs": page,
    }
