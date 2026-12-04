"""
HireMinds AI - FastAPI Application Entrypoint
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from app.core.config import settings
from app.api.v1.api import api_router

logger = logging.getLogger(__name__)


def _sweep_expired_attempts() -> int:
    """One pass of auto-submit with its own session (runs in a worker thread)."""
    from app.core.database import SessionLocal
    from app.services import assessment_service

    db = SessionLocal()
    try:
        return assessment_service.auto_submit_expired_attempts(db)
    finally:
        db.close()


async def _auto_submit_loop(interval: int) -> None:
    while True:
        try:
            count = await asyncio.to_thread(_sweep_expired_attempts)
            if count:
                logger.info("Auto-submitted %s expired assessment attempt(s)", count)
        except Exception:  # noqa: BLE001 - the loop must survive any single failed sweep
            logger.exception("Expired-attempt sweep failed")
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = None
    if settings.ASSESSMENT_AUTO_SUBMIT_INTERVAL_SECONDS > 0:
        task = asyncio.create_task(_auto_submit_loop(settings.ASSESSMENT_AUTO_SUBMIT_INTERVAL_SECONDS))
    try:
        yield
    finally:
        if task:
            task.cancel()


app = FastAPI(
    lifespan=lifespan,
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="HireMinds AI - Intelligent recruitment, resume matching, and candidate assessment platform.",
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url=f"{settings.API_V1_STR}/docs",
    redoc_url=f"{settings.API_V1_STR}/redoc",
)

# Configure CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS or ["http://localhost:5173", "http://127.0.0.1:5173"],
    # Only configured origins. The old pattern accepted any origin together with credentials.
    allow_origin_regex=settings.BACKEND_CORS_ORIGIN_REGEX or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API v1 Router
app.include_router(api_router, prefix=settings.API_V1_STR)


@app.get("/", include_in_schema=False)
def root_redirect():
    """
    Redirect root path to interactive API documentation.
    """
    return RedirectResponse(url=f"{settings.API_V1_STR}/docs")


@app.get("/recruiter/{path:path}", include_in_schema=False)
@app.get("/recruiter", include_in_schema=False)
@app.get("/candidate/{path:path}", include_in_schema=False)
@app.get("/candidate", include_in_schema=False)
@app.get("/dashboard", include_in_schema=False)
def frontend_fallback(request: Request, path: str = ""):
    """
    If a user accesses frontend routes on the backend port (8000), redirect to Vite dev server on port 5173.
    """
    host = request.headers.get("host", "127.0.0.1:8000")
    frontend_host = host.split(":")[0] + ":5173" if ":" in host else host
    return RedirectResponse(url=f"http://{frontend_host}{request.url.path}")

