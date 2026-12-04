"""The lane V parser migration is additive and the upload stores the structured parse."""
import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


def _load():
    path = next(VERSIONS.glob("e5c9a3b72d14_*.py"))
    spec = importlib.util.spec_from_file_location("lane_v_parse_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def old_schema():
    engine = sa.create_engine("sqlite://", poolclass=sa.pool.StaticPool)
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE resumes (id INTEGER PRIMARY KEY, filename VARCHAR(255))")
        conn.exec_driver_sql("INSERT INTO resumes VALUES (1, 'cv.pdf')")
    yield engine
    engine.dispose()


def _run(engine, fn):
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            fn()


def test_existing_resumes_keep_their_data_and_get_null_parse(old_schema):
    migration = _load()
    _run(old_schema, migration.upgrade)
    with old_schema.connect() as conn:
        row = conn.exec_driver_sql(
            "SELECT filename, parsed_resume, total_experience_months, parser_version FROM resumes WHERE id = 1"
        ).one()
    assert row == ("cv.pdf", None, None, None)


def test_downgrade_removes_only_what_it_added(old_schema):
    migration = _load()
    _run(old_schema, migration.upgrade)
    _run(old_schema, migration.downgrade)
    assert {c["name"] for c in sa.inspect(old_schema).get_columns("resumes")} == {"id", "filename"}


def test_revision_chain_points_at_the_assessment_migration():
    assert _load().down_revision == "d4b8f2a61c93"


def test_model_and_schema_expose_the_new_fields():
    from app.models.resume import Resume
    from app.schemas.resume import ResumeResponse

    assert {"parsed_resume", "total_experience_months", "parser_version"} <= set(Resume.__table__.columns.keys())
    fields = ResumeResponse.model_fields
    assert all(fields[name].default is None for name in ("parsed_resume", "total_experience_months", "parser_version"))
