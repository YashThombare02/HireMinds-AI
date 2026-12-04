"""
Resume upload, parsing, inspection, and correction endpoints for HireMinds AI
"""
import hashlib
import logging
import os
import uuid
from typing import List
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile, File, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.api.deps import get_current_user, require_candidate, check_resource_owner
from app.models.user import User, UserRole
from app.models.resume import Resume
from app.models.job import Job
from app.schemas.resume_insight import RecommendedJob, SuggestionItem
from app.services import job_recommendation_service, resume_suggestion_service
from app.schemas.resume import ResumeResponse, ResumeDetailResponse, ResumeCorrectionRequest
from app.services.pdf_parser import extract_text_from_resume, PDFParsingError
from app.services.resume_parser import PARSER_VERSION, parse_resume
from app.services.skill_extractor import extract_skills_from_text
from app.services.section_extractor import extract_education, extract_experience, extract_projects

router = APIRouter()
logger = logging.getLogger(__name__)

# Directory for secure local resume storage
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "uploads", "resumes")
os.makedirs(UPLOAD_DIR, exist_ok=True)


@router.post(
    "/upload",
    response_model=ResumeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and Parse PDF Resume",
    description="Uploads a candidate PDF resume, validates integrity, extracts text via PyMuPDF, and runs NLP skill extraction.",
)
async def upload_resume(
    file: UploadFile = File(...),
    current_user: User = Depends(require_candidate),
    db: Session = Depends(get_db),
) -> Resume:
    # 1. Validate filename and extension
    if not file.filename or not file.filename.lower().endswith((".pdf", ".docx")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file format. Only PDF files are supported (DOCX is also accepted).",
        )

    # 2. Read file contents
    contents = await file.read()
    if not contents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded PDF file is empty.",
        )

    # Max size: 10MB
    max_size_bytes = 10 * 1024 * 1024
    if len(contents) > max_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File size exceeds the 10MB limit.",
        )

    # 3. Extract text using PyMuPDF service
    try:
        raw_text = extract_text_from_resume(contents, file.filename)
    except PDFParsingError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"PDF Processing Error: {str(exc)}",
        )

    # 4. Compute SHA-256 hash
    content_hash = hashlib.sha256(contents).hexdigest()

    # 5. Extract structured metadata (skills, education, experience, projects)
    extracted_skills = extract_skills_from_text(raw_text)
    extracted_education = extract_education(raw_text)
    extracted_experience = extract_experience(raw_text)
    extracted_projects = extract_projects(raw_text)

    # Richer structured view (dated experience entries, tech stacks, certifications).
    # Best effort: a parser bug must never turn a good upload into a failure.
    parsed_resume = None
    parser_version = None
    if settings.RESUME_AI_V3_ENABLED:
        try:
            from app.resume_ai import PARSER_VERSION as V3_VERSION, legacy_fields, parse as parse_v3

            parsed_resume = parse_v3(raw_text)
            parser_version = V3_VERSION
            try:
                from app.resume_ai import readiness

                layout = readiness.inspect_pdf(contents) if file.filename.lower().endswith(".pdf") else None
                parsed_resume["readiness"] = readiness.assess(raw_text, parsed_resume, layout)
            except Exception:  # noqa: BLE001 - the readiness report is an extra; never fail an upload for it
                logger.exception("Readiness assessment failed; storing the parse without it")
            legacy = legacy_fields(parsed_resume)
            extracted_skills = legacy["extracted_skills"]
            extracted_education = legacy["extracted_education"]
            extracted_experience = legacy["extracted_experience"]
            extracted_projects = legacy["extracted_projects"]
        except Exception:  # noqa: BLE001 - fall back to the legacy parse below
            logger.exception("resume_ai v3 parse failed; falling back to the legacy parser")
            parsed_resume = None
    if parsed_resume is None:
        try:
            parsed_resume = parse_resume(raw_text)
            parser_version = PARSER_VERSION
        except Exception:  # noqa: BLE001 - see comment above
            logger.exception("Structured resume parsing failed; storing the upload without it")

    # 6. Save file to disk with unique collision-free filename
    safe_filename = f"{current_user.id}_{uuid.uuid4().hex[:8]}_{os.path.basename(file.filename)}"
    file_path = os.path.join(UPLOAD_DIR, safe_filename)
    with open(file_path, "wb") as f:
        f.write(contents)

    # 7. Store in database
    resume_record = Resume(
        user_id=current_user.id,
        filename=file.filename,
        file_path=file_path,
        file_size=len(contents),
        content_hash=content_hash,
        raw_text=raw_text,
        extracted_skills=extracted_skills,
        extracted_education=extracted_education,
        extracted_experience=extracted_experience,
        extracted_projects=extracted_projects,
        parsed_resume=parsed_resume,
        total_experience_months=parsed_resume["total_experience_months"] if parsed_resume else None,
        parser_version=parser_version if parsed_resume else None,
        candidate_corrected_data=None,
        is_reviewed_by_candidate=False,
    )
    db.add(resume_record)
    db.commit()
    db.refresh(resume_record)

    return resume_record


@router.get(
    "/my-resumes",
    response_model=List[ResumeResponse],
    status_code=status.HTTP_200_OK,
    summary="List Authenticated Candidate's Resumes",
)
@router.get(
    "/my",
    response_model=List[ResumeResponse],
    include_in_schema=False,
)
def list_my_resumes(
    current_user: User = Depends(require_candidate),
    db: Session = Depends(get_db),
) -> List[Resume]:
    return db.query(Resume).filter(Resume.user_id == current_user.id).order_by(Resume.created_at.desc()).all()


def _own_resume_or_404(db: Session, resume_id: int, user: User) -> Resume:
    """Owner-only lookup; someone else's resume is indistinguishable from a missing one."""
    resume = db.query(Resume).filter(Resume.id == resume_id, Resume.user_id == user.id).first()
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found.")
    return resume


@router.get(
    "/{resume_id}/suggestions",
    response_model=List[SuggestionItem],
    summary="Resume Improvement Suggestions",
    description="Rule-based advice for this resume; pass job_id for suggestions specific to a job. Cached per "
    "resume and recomputed when the resume changes.",
)
def get_resume_suggestions(
    resume_id: int,
    response: Response,
    job_id: Optional[int] = Query(None, description="Tailor the suggestions to this job"),
    refresh: bool = Query(False, description="Ignore the cache and recompute"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list:
    resume = _own_resume_or_404(db, resume_id, current_user)
    job = None
    if job_id is not None:
        job = db.query(Job).filter(Job.id == job_id, Job.is_active.is_(True)).first()
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    result = resume_suggestion_service.get_suggestions(db, resume, job=job, refresh=refresh)
    response.headers["X-Cache"] = "HIT" if result["cached"] else "MISS"
    return result["suggestions"]


@router.get(
    "/{resume_id}/recommended-jobs",
    response_model=List[RecommendedJob],
    summary="Jobs Recommended For This Resume",
    description="Active jobs ranked by fit with this resume. Cached; refreshed when the resume or the set of "
    "active jobs changes.",
)
def get_recommended_jobs(
    resume_id: int,
    response: Response,
    limit: int = Query(10, ge=1, le=50),
    refresh: bool = Query(False, description="Ignore the cache and recompute"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list:
    resume = _own_resume_or_404(db, resume_id, current_user)
    result = job_recommendation_service.get_recommendations(db, resume, limit=limit, refresh=refresh)
    response.headers["X-Cache"] = "HIT" if result["cached"] else "MISS"
    return result["jobs"]


@router.get(
    "/{resume_id}",
    response_model=ResumeDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Detailed Resume Information",
)
def get_resume(
    resume_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Resume:
    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    if not resume:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found.",
        )

    # Enforce access permissions:
    # Candidates can only access their own resume.
    # Recruiters and Admins can view resumes.
    if current_user.role == UserRole.CANDIDATE and resume.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: You cannot view another candidate's private resume.",
        )

    return resume


@router.put(
    "/{resume_id}/correct",
    response_model=ResumeResponse,
    status_code=status.HTTP_200_OK,
    summary="Candidate Review and Correction of Extracted Resume Details",
    description="Allows candidates to refine, add, or override extracted skills and parsed metadata.",
)
@router.put(
    "/{resume_id}/review",
    response_model=ResumeResponse,
    include_in_schema=False,
)
def correct_resume_details(
    resume_id: int,
    correction: ResumeCorrectionRequest,
    current_user: User = Depends(require_candidate),
    db: Session = Depends(get_db),
) -> Resume:
    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    if not resume:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found.",
        )

    # Ensure ownership: only owner or admin can update
    check_resource_owner(resource_owner_id=resume.user_id, current_user=current_user)

    # Update candidate corrections
    correction_data = correction.model_dump(exclude_unset=True)
    resume.candidate_corrected_data = correction_data
    resume.is_reviewed_by_candidate = True

    # If candidate supplied updated skills, merge or update the primary extracted_skills
    if correction.skills is not None:
        # Deduplicate and normalize
        unique_skills = []
        for s in correction.skills:
            clean_s = s.strip()
            if clean_s and clean_s not in unique_skills:
                unique_skills.append(clean_s)
        resume.extracted_skills = unique_skills

    db.commit()
    db.refresh(resume)
    return resume


@router.delete(
    "/{resume_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete Resume",
)
def delete_resume(
    resume_id: int,
    current_user: User = Depends(require_candidate),
    db: Session = Depends(get_db),
) -> dict:
    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    if not resume:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found.",
        )

    check_resource_owner(resource_owner_id=resume.user_id, current_user=current_user)

    # Remove file from disk if present
    if resume.file_path and os.path.exists(resume.file_path):
        try:
            os.remove(resume.file_path)
        except OSError:
            pass

    db.delete(resume)
    db.commit()
    return {"message": "Resume deleted successfully.", "id": resume_id}
