"""
Core configuration module for HireMinds AI
"""
from typing import Dict, List, Union
from pydantic import AnyHttpUrl, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_DEFAULT_SECRET_KEY = "hireminds_super_secret_jwt_key_development_32chars"
_DEV_ENVIRONMENTS = {"development", "dev", "local", "test", "testing"}


class Settings(BaseSettings):
    """
    Application settings powered by Pydantic Settings.
    Reads values from environment variables or .env file.
    """
    PROJECT_NAME: str = "HireMinds AI"
    VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    API_V1_STR: str = "/api/v1"

    # CORS origins allowed to communicate with backend
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",")]
        elif isinstance(v, list):
            return v
        return []

    # Database Configuration
    DB_HOST: str = "localhost"
    DB_PORT: int = 3306
    DB_USER: str = "root"
    DB_PASSWORD: str = ""
    DB_NAME: str = "hireminds_ai"
    DATABASE_URL: Union[str, None] = None

    @property
    def SQLALCHEMY_DATABASE_URI(self) -> str:
        if self.DATABASE_URL:
            return self.DATABASE_URL
        return f"mysql+pymysql://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}?charset=utf8mb4"

    # Security & JWT Authentication
    SECRET_KEY: str = _DEFAULT_SECRET_KEY
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours
    # ---- lane Y auth hardening ----
    # Refresh tokens are stateless JWTs bound to the user's current password hash,
    # so changing the password revokes every refresh token.
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14
    PASSWORD_RESET_EXPIRE_MINUTES: int = 30
    # Failed logins allowed per (client IP, email) inside the window before a 429.
    # The client IP alone gets 4x this, to slow password spraying across emails.
    LOGIN_RATE_LIMIT_ATTEMPTS: int = 5
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 300
    # Password-reset requests allowed per (client IP, email) inside the window.
    PASSWORD_RESET_RATE_LIMIT_ATTEMPTS: int = 3
    PASSWORD_RESET_RATE_LIMIT_WINDOW_SECONDS: int = 900
    # Optional extra CORS origin pattern (for example preview deployments). Empty by
    # default: only BACKEND_CORS_ORIGINS are allowed. It used to be "any origin".
    BACKEND_CORS_ORIGIN_REGEX: str = ""
    # ---- end lane Y auth hardening ----

    # Phase 7: ATS scoring weights (must sum to 1.0)
    # These are initial assumptions, not validated hiring criteria.
    ATS_WEIGHT_SKILL: float = 0.40
    ATS_WEIGHT_EXPERIENCE: float = 0.25
    ATS_WEIGHT_EDUCATION: float = 0.15
    ATS_WEIGHT_PROJECT: float = 0.10
    ATS_WEIGHT_SEMANTIC: float = 0.10
    ATS_SCORING_VERSION: str = "ats-v1.0"

    # ------------------------------------------------------------------
    # Phase 8: Technical assessments
    # ------------------------------------------------------------------
    # LLM provider used for assessment generation: "gemini" or "deepseek".
    LLM_PROVIDER: str = "gemini"

    @field_validator("LLM_PROVIDER")
    @classmethod
    def _validate_llm_provider(cls, v: str) -> str:
        provider = (v or "gemini").strip().lower()
        if provider not in {"gemini", "deepseek", "groq"}:
            raise ValueError(
                "LLM_PROVIDER must be 'gemini', 'deepseek' or 'groq'; "
                f"got {v!r}."
            )
        return provider

    # Gemini API (key is intentionally empty by default; generation is
    # unavailable until the deployment supplies a key).
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-flash-lite-latest"
    # Legacy REST base URL. The official SDK appends its own API version, so
    # the trailing version segment is stripped when this value is supplied.
    GEMINI_API_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    # Gemini can take well over a minute under load; keep this generous and
    # lower it only if the deployment needs faster failure.
    GEMINI_TIMEOUT_SECONDS: float = 180.0
    GEMINI_MAX_OUTPUT_TOKENS: int = 8192
    GEMINI_TEMPERATURE: float = 0.4

    # DeepSeek API (OpenAI-compatible chat completions).
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_MODEL: str = "deepseek-chat"
    DEEPSEEK_API_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_TIMEOUT_SECONDS: float = 60.0
    DEEPSEEK_MAX_OUTPUT_TOKENS: int = 8192
    DEEPSEEK_TEMPERATURE: float = 0.4

    # Groq API (OpenAI-compatible chat completions).
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GROQ_API_BASE_URL: str = "https://api.groq.com/openai/v1"
    GROQ_TIMEOUT_SECONDS: float = 60.0
    GROQ_MAX_OUTPUT_TOKENS: int = 8192
    GROQ_TEMPERATURE: float = 0.4

    ASSESSMENT_PROMPT_VERSION: str = "assessment-v1"
    ASSESSMENT_MAX_MCQ_QUESTIONS: int = 20
    ASSESSMENT_MAX_CODING_QUESTIONS: int = 5
    ASSESSMENT_DEFAULT_DURATION_MINUTES: int = 60
    ASSESSMENT_DEFAULT_PASSING_SCORE: float = 60.0

    # ------------------------------------------------------------------
    # Phase 9: AI mock interviews
    # ------------------------------------------------------------------
    INTERVIEW_PROMPT_VERSION: str = "interview-v1"
    INTERVIEW_RUBRIC_VERSION: str = "interview-rubric-v1"
    INTERVIEW_DEFAULT_QUESTION_COUNT: int = 5
    INTERVIEW_MIN_QUESTION_COUNT: int = 3
    INTERVIEW_MAX_QUESTION_COUNT: int = 10
    INTERVIEW_MAX_FOLLOW_UPS: int = 3
    INTERVIEW_MAX_ANSWER_LENGTH: int = 10000
    INTERVIEW_MAX_TOTAL_QUESTIONS: int = 15

    # Coding execution is DISABLED by default. Candidate code is never
    # executed inside the FastAPI process. When enabled, only the Docker
    # backend is supported and the container must run with network and
    # filesystem restrictions (see docs/PHASE8_TECHNICAL_ASSESSMENTS.md).
    CODE_EXECUTION_ENABLED: bool = False
    CODE_EXECUTION_BACKEND: str = "disabled"
    CODE_EXECUTION_DOCKER_BINARY: str = "docker"
    CODE_EXECUTION_DOCKER_IMAGE: str = "python:3.12-slim"
    CODE_EXECUTION_TIMEOUT_SECONDS: int = 10
    CODE_EXECUTION_STARTUP_GRACE_SECONDS: float = 5.0
    CODE_EXECUTION_MEMORY_MB: int = 256
    CODE_EXECUTION_CPU_LIMIT: float = 0.5
    CODE_EXECUTION_PIDS_LIMIT: int = 64
    CODE_EXECUTION_MAX_OUTPUT_BYTES: int = 10000

    # ---- lane L settings ----
    # When the LLM is unavailable (no key, timeout, API error, unusable JSON after
    # one retry), build the assessment from the curated question bank instead of
    # failing. Set to false to get the explicit 5xx errors back.
    ASSESSMENT_BANK_FALLBACK_ENABLED: bool = True
    # Output that parses but fails validation twice stays a 422 by default. Turn
    # this on to fall back to the bank in that case too.
    ASSESSMENT_FALLBACK_ON_INVALID_OUTPUT: bool = False
    # How long an invited candidate has to start a published assessment.
    ASSESSMENT_DEFAULT_INVITE_DEADLINE_HOURS: int = 72
    # Each candidate sees the questions (and the options inside each MCQ) in an
    # order that is fixed for their attempt but differs between candidates.
    ASSESSMENT_SHUFFLE_PER_CANDIDATE: bool = True
    # Seconds between sweeps that submit expired attempts. 0 (default) = off; the script
    # scripts/auto_submit_expired.py or lazy submit on open still work.
    ASSESSMENT_AUTO_SUBMIT_INTERVAL_SECONDS: int = 0
    # Extra seconds after the deadline before the server stops accepting answers,
    # so a submit that was in flight when the timer ran out is not lost.
    ASSESSMENT_TIMER_GRACE_SECONDS: int = 15
    # Legacy behaviour: an assessment that is NOT published can still be started
    # by any candidate. Published assessments always require the pipeline invite
    # (application status assessment_pending). Set false to require the invite
    # for every assessment.
    ASSESSMENT_LEGACY_OPEN_ACCESS: bool = True
    # Official (recruiter-gated) interview: total time box, how many main
    # questions, and the extra seconds after the deadline during which an answer
    # that was already in flight is still accepted.
    OFFICIAL_INTERVIEW_DURATION_MINUTES: int = 45
    OFFICIAL_INTERVIEW_QUESTION_COUNT: int = 5
    OFFICIAL_INTERVIEW_GRACE_SECONDS: int = 30
    # ---- end lane L settings ----

    # ---- lane Y settings ----
    # Email is optional: with SMTP_HOST empty, notifications stay in-app only.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    SMTP_USE_TLS: bool = True
    # Short on purpose: a slow mail server must not pile up background workers.
    SMTP_TIMEOUT_SECONDS: float = 10.0
    # Base URL used to build absolute links inside emails.
    FRONTEND_BASE_URL: str = "http://localhost:5173"
    # Screening runs inside the apply request. Semantic scoring loads the MiniLM
    # model on first use; turn off to screen with the lexical signals only.
    PIPELINE_SCREENING_USE_SEMANTIC: bool = True
    # ---- end lane Y settings ----

    # ---- lane V settings ----
    # Taxonomy-driven skill extractor (boundary-safe phrases, typo tolerance,
    # section weighting). ON by default since the V7 benchmark (docs/ACCURACY_REPORT.md):
    # F1 0.849 vs 0.731 for the legacy extractor, at lower precision (0.763 vs 0.932).
    # Set false to return to the legacy matcher; stored resumes keep their skills until re-parsed.
    NEW_SKILL_EXTRACTOR_ENABLED: bool = True
    # resume_ai v3: new parser at upload and the ats-v2 scorer (docs/ACCURACY_REPORT.md, benchmarks/eval_scoring.py:
    # Spearman 0.746 / NDCG@10 0.988 vs 0.645 / 0.918 for ats-v1). Off by default so production scores stay
    # byte-identical until it is switched on; stored resumes are re-parsed on demand when scored.
    RESUME_AI_V3_ENABLED: bool = False
    # Let the new extractor use the MiniLM model to recognise skill phrases that
    # are not in the taxonomy. Off by default: it is slower and only helps on
    # unseen wording; the extractor works fully offline without it.
    SKILL_EMBEDDING_MATCH_ENABLED: bool = False
    SKILL_EMBEDDING_MATCH_THRESHOLD: float = 0.82
    # Edit-distance tolerance for typos like "Javascipt" or "Postgre SQL".
    SKILL_FUZZY_MATCH_CUTOFF: float = 0.92
    # Suggestions and job recommendations are cached per resume; recomputed when
    # the resume changes or when a newer job is posted after the cache was made.
    RECOMMENDED_JOBS_LIMIT: int = 10
    # OCR is only tried when a PDF has no selectable text, and needs Tesseract on
    # the server; without it the upload gets a clear error instead.
    RESUME_OCR_ENABLED: bool = True
    RESUME_OCR_MAX_PAGES: int = 5
    # ---- end lane V settings ----

    @model_validator(mode="after")
    def _validate_secrets_and_cors(self) -> "Settings":
        """Refuse to start in production with a guessable signing key or wildcard CORS."""
        if "*" in self.BACKEND_CORS_ORIGINS:
            raise ValueError(
                "BACKEND_CORS_ORIGINS must list explicit origins; '*' is not allowed "
                "because credentials are enabled."
            )
        if self.ENVIRONMENT.strip().lower() not in _DEV_ENVIRONMENTS:
            if self.SECRET_KEY == _DEFAULT_SECRET_KEY or len(self.SECRET_KEY) < 32:
                raise ValueError(
                    "SECRET_KEY must be set to a unique value of at least 32 characters when "
                    f"ENVIRONMENT is '{self.ENVIRONMENT}'. The built-in default is for development only."
                )
        return self

    @model_validator(mode="after")
    def _validate_ats_weights(self) -> "Settings":
        total = (
            self.ATS_WEIGHT_SKILL
            + self.ATS_WEIGHT_EXPERIENCE
            + self.ATS_WEIGHT_EDUCATION
            + self.ATS_WEIGHT_PROJECT
            + self.ATS_WEIGHT_SEMANTIC
        )
        if abs(total - 1.0) > 1e-6:
            raise ValueError(
                "ATS weights must sum to 1.0; "
                f"got {total:.6f}. Check ATS_WEIGHT_* environment variables."
            )
        return self

    @property
    def ATS_WEIGHTS(self) -> Dict[str, float]:
        """Current ATS component weights keyed by component name."""
        return {
            "skills": self.ATS_WEIGHT_SKILL,
            "experience": self.ATS_WEIGHT_EXPERIENCE,
            "education": self.ATS_WEIGHT_EDUCATION,
            "projects": self.ATS_WEIGHT_PROJECT,
            "semantic": self.ATS_WEIGHT_SEMANTIC,
        }

    model_config = SettingsConfigDict(
        env_file=[".env", "backend/.env"],
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


settings = Settings()
