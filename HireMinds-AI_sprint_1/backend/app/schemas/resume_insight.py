"""Response schemas for resume suggestions (C9) and recommended jobs (C8)."""
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict


class SuggestionItem(BaseModel):
    id: str
    category: str
    severity: str
    title: str
    detail: str
    evidence: Optional[Any] = None
    model_config = ConfigDict(extra="allow")  # evidence fields vary by rule (examples, skill, months...)


class SuggestionSummary(BaseModel):
    high: int
    medium: int
    low: int
    total: int


class ResumeSuggestionsResponse(BaseModel):
    resume_id: int
    scope: str
    job_id: Optional[int] = None
    generated_at: str
    cached: bool
    suggestions: List[SuggestionItem]
    summary: SuggestionSummary


class RecommendedJob(BaseModel):
    job_id: int
    title: str
    company_name: str
    location: Optional[str] = None
    job_type: Optional[str] = None
    match_percent: int
    reason: str = ""
    match_score: float
    matched_skills: List[str]
    missing_skills: List[str]
    reasons: List[str]
    min_experience_years: float = 0.0
    already_applied: bool = False


class RecommendedJobsResponse(BaseModel):
    resume_id: int
    generated_at: str
    cached: bool
    total_candidates: int
    jobs: List[RecommendedJob]
