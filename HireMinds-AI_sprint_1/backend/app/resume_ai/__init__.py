"""Resume parsing (v3) and explainable job-fit scoring (v3), built as one pipeline with one source of truth."""
from app.resume_ai.parser import PARSER_VERSION, legacy_fields, parse

__all__ = ["PARSER_VERSION", "legacy_fields", "parse"]
