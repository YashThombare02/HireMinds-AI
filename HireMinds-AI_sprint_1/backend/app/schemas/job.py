"""
Pydantic schemas for Job Listings, Filtering, Applications, and Status Tracking.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, ConfigDict
from app.models.job import ApplicationStatus


class JobBase(BaseModel):
    """
    Base schema shared across Job creation and responses.
    """
    title: str = Field(..., min_length=3, max_length=200, json_schema_extra={"example": "Senior Full-Stack Engineer"})
    company_name: str = Field(..., min_length=2, max_length=200, json_schema_extra={"example": "HireMinds Technologies"})
    location: str = Field("Remote", max_length=150, json_schema_extra={"example": "Bengaluru, India / Remote"})
    job_type: str = Field("Full-time", max_length=50, json_schema_extra={"example": "Full-time"})
    description: str = Field(..., min_length=10, json_schema_extra={"example": "We are looking for an experienced developer with Python & React..."})
    required_skills: List[str] = Field(default_factory=list, json_schema_extra={"example": ["Python", "FastAPI", "React", "MySQL"]})
    preferred_skills: List[str] = Field(default_factory=list, json_schema_extra={"example": ["Docker", "TypeScript", "AWS"]})
    min_experience_years: float = Field(0.0, ge=0.0, json_schema_extra={"example": 2.0})
    required_education: str = Field("Bachelor's Degree", max_length=200, json_schema_extra={"example": "B.Tech in Computer Science / IT"})
    is_active: bool = Field(True, description="Whether the job listing is open for applications")
    # Hiring pipeline settings (additive; the defaults match the model defaults).
    pipeline_enabled: bool = Field(True, description="Screen, test and interview automatically; false = move candidates by hand")
    shortlist_threshold: float = Field(60.0, ge=0.0, le=100.0, description="Minimum ATS score (0-100) to shortlist automatically")
    interview_pass_score: float = Field(60.0, ge=0.0, le=100.0, description="Minimum interview score (0-100) to be recommended")


class JobCreate(JobBase):
    """Schema for recruiter job posting."""
    pass


class JobUpdate(BaseModel):
    """Schema for updating an existing job listing."""
    title: Optional[str] = Field(None, min_length=3, max_length=200)
    company_name: Optional[str] = Field(None, min_length=2, max_length=200)
    location: Optional[str] = Field(None, max_length=150)
    job_type: Optional[str] = Field(None, max_length=50)
    description: Optional[str] = Field(None, min_length=10)
    required_skills: Optional[List[str]] = None
    preferred_skills: Optional[List[str]] = None
    min_experience_years: Optional[float] = Field(None, ge=0.0)
    required_education: Optional[str] = Field(None, max_length=200)
    is_active: Optional[bool] = None
    pipeline_enabled: Optional[bool] = None
    shortlist_threshold: Optional[float] = Field(None, ge=0.0, le=100.0)
    interview_pass_score: Optional[float] = Field(None, ge=0.0, le=100.0)


class JobResponse(JobBase):
    """Response schema for public or recruiter job representations."""
    id: int
    recruiter_id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PaginatedJobsResponse(BaseModel):
    """Paginated list of jobs."""
    items: List[JobResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class JobApplicationCreate(BaseModel):
    """Schema for candidate submitting a job application."""
    resume_id: int = Field(..., description="ID of the candidate's uploaded resume")
    cover_letter: Optional[str] = Field(None, description="Optional candidate statement or cover letter")


class JobApplicationStatusUpdate(BaseModel):
    """Schema for recruiter updating application review status."""
    status: ApplicationStatus = Field(..., description="New lifecycle status")
    recruiter_notes: Optional[str] = Field(None, description="Private evaluation remarks from recruiter")


class ApplicationOverrideRequest(BaseModel):
    """Recruiter moves an application to a later stage. The reason is mandatory and audited."""
    to_status: ApplicationStatus = Field(..., description="A later pipeline stage")
    reason: str = Field(..., min_length=5, max_length=1000, description="Why the automatic result is being overridden")


class ApplicationDecisionRequest(BaseModel):
    """Recruiter accepts or rejects."""
    decision: ApplicationStatus = Field(..., description="'accepted' or 'rejected'")
    reason: Optional[str] = Field(None, max_length=1000)


class RescreenRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=1000)


class JobApplicationResponse(BaseModel):
    """Response schema for candidate and recruiter application tracking."""
    id: int
    job_id: int
    candidate_id: int
    resume_id: int
    cover_letter: Optional[str] = None
    status: ApplicationStatus
    recruiter_notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    # Denormalized context fields for UI convenience
    job_title: Optional[str] = None
    company_name: Optional[str] = None
    candidate_name: Optional[str] = None
    candidate_email: Optional[str] = None

    # Recruiter-only extras; left null on candidate-facing responses.
    screening_score: Optional[float] = None
    stage_failed: Optional[str] = None
    pipeline_flag: Optional[str] = None
    skill_match: Optional[Dict[str, Any]] = None
    # Latest official interview for this application (recruiter list only), so the UI can link to results.
    interview_session_id: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


class PaginatedApplicationsResponse(BaseModel):
    """Paginated list of job applications."""
    items: List[JobApplicationResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
