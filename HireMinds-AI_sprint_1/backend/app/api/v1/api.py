"""
API v1 Router Aggregator
Combines all domain routers for API version 1.
"""
from fastapi import APIRouter
from app.api.v1.endpoints import health, auth, resumes, jobs, matching, ats, assessments, interviews, reports
# --- lane Y ---
from app.api.v1.endpoints import notifications
# --- end lane Y ---

api_router = APIRouter()

# System endpoints
api_router.include_router(health.router, prefix="", tags=["System"])

# Authentication & User Management
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])

# Resume Upload, Parsing & Skill Extraction
api_router.include_router(resumes.router, prefix="/resumes", tags=["Resumes"])

# Job Management & Candidate Applications
api_router.include_router(jobs.router, prefix="/jobs", tags=["Jobs & Applications"])

# Resume-Job Matching Algorithms
api_router.include_router(matching.router, prefix="/matching", tags=["Matching"])

# Phase 7: Explainable ATS Scoring & Candidate Ranking
api_router.include_router(ats.router, prefix="/ats", tags=["ATS Scoring"])

# Phase 8: Technical Assessments
api_router.include_router(assessments.router, prefix="/assessments", tags=["Technical Assessments"])

# Phase 9: AI Mock Interviews
api_router.include_router(interviews.router, prefix="/interviews", tags=["AI Mock Interviews"])

# Phase 10: Unified Reports & Analytics
api_router.include_router(reports.router, prefix="/reports", tags=["Reports & Analytics"])

# --- lane Y ---
# Notifications (in-app bell and delivery preferences)
api_router.include_router(notifications.router, prefix="/notifications", tags=["Notifications"])
# --- end lane Y ---
