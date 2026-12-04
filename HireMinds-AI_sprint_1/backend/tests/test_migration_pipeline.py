"""
The lane Y migration upgrades pre-existing rows safely and downgrades cleanly.

Runs the revision's own upgrade()/downgrade() against a SQLite database that
holds the pre-migration shape of the three touched tables, so no MySQL is needed.
"""
import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


def _load_migration():
    path = next(VERSIONS.glob("c3a9e5d17b42_*.py"))
    spec = importlib.util.spec_from_file_location("lane_y_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def old_schema():
    engine = sa.create_engine("sqlite://", poolclass=sa.pool.StaticPool)
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(255))")
        conn.exec_driver_sql("CREATE TABLE jobs (id INTEGER PRIMARY KEY, title VARCHAR(200))")
        conn.exec_driver_sql(
            "CREATE TABLE job_applications (id INTEGER PRIMARY KEY, job_id INTEGER, status VARCHAR(30))"
        )
        conn.exec_driver_sql("CREATE TABLE interview_sessions (id INTEGER PRIMARY KEY, title VARCHAR(200))")
        conn.exec_driver_sql("INSERT INTO users VALUES (1, 'a@x.com')")
        conn.exec_driver_sql("INSERT INTO jobs VALUES (1, 'Dev')")
        conn.exec_driver_sql("INSERT INTO job_applications VALUES (1, 1, 'applied')")
        conn.exec_driver_sql("INSERT INTO interview_sessions VALUES (1, 'Practice')")
    yield engine
    engine.dispose()


def _run(engine, fn):
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            fn()


def test_upgrade_keeps_existing_rows_and_applies_defaults(old_schema):
    migration = _load_migration()
    _run(old_schema, migration.upgrade)
    with old_schema.connect() as conn:
        job = conn.exec_driver_sql(
            "SELECT pipeline_enabled, shortlist_threshold, interview_pass_score FROM jobs"
        ).one()
        assert tuple(job) == (1, 60.0, 60.0)
        app_row = conn.exec_driver_sql(
            "SELECT status, screening_score, screening_details, stage_failed, pipeline_flag FROM job_applications"
        ).one()
        assert tuple(app_row) == ("applied", None, None, None, None)
        assert conn.exec_driver_sql("SELECT application_id FROM interview_sessions").scalar() is None
    names = set(sa.inspect(old_schema).get_table_names())
    assert {"application_events", "notifications", "notification_preferences"} <= names


def test_downgrade_restores_the_old_shape_and_keeps_rows(old_schema):
    migration = _load_migration()
    _run(old_schema, migration.upgrade)
    _run(old_schema, migration.downgrade)
    insp = sa.inspect(old_schema)
    assert not {"application_events", "notifications", "notification_preferences"} & set(insp.get_table_names())
    assert {c["name"] for c in insp.get_columns("jobs")} == {"id", "title"}
    assert {c["name"] for c in insp.get_columns("interview_sessions")} == {"id", "title"}
    assert {c["name"] for c in insp.get_columns("job_applications")} == {"id", "job_id", "status"}
    with old_schema.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM job_applications").scalar() == 1


def test_migration_points_at_the_previous_head():
    migration = _load_migration()
    assert migration.down_revision == "6f4e2d8c1b3a"
