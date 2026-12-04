"""
Database models package
Exports Base and all models for discovery by Alembic and FastAPI.
"""
from app.core.database import Base
from app.models.user import User, UserRole
from app.models.resume import Resume
from app.models.job import Job, JobApplication, ApplicationStatus
from app.models.match import MatchResult
from app.models.assessment import (
    Assessment,
    AssessmentQuestion,
    AssessmentAttempt,
    AssessmentAnswer,
    AssessmentStatus,
    QuestionType,
    AttemptStatus,
)
from app.models.interview import (
    InterviewSession,
    InterviewQuestion,
    InterviewAnswer,
    InterviewEvaluation,
    InterviewStatus,
)
# --- lane Y ---
from app.models.job import ApplicationEvent
from app.models.notification import Notification, NotificationPreference
# --- end lane Y ---
# --- lane V ---
from app.models.resume_insight import ResumeSuggestion, ResumeJobRecommendation
# --- end lane V ---

__all__ = [
    "Base",
    "User",
    "UserRole",
    "Resume",
    "Job",
    "JobApplication",
    "ApplicationStatus",
    "MatchResult",
    "Assessment",
    "AssessmentQuestion",
    "AssessmentAttempt",
    "AssessmentAnswer",
    "AssessmentStatus",
    "QuestionType",
    "AttemptStatus",
    "InterviewSession",
    "InterviewQuestion",
    "InterviewAnswer",
    "InterviewEvaluation",
    "InterviewStatus",
    # --- lane Y ---
    "ApplicationEvent",
    "Notification",
    "NotificationPreference",
    # --- end lane Y ---
    # --- lane V ---
    "ResumeSuggestion",
    "ResumeJobRecommendation",
    # --- end lane V ---
]
