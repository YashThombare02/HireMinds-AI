"""The lane L migration keeps existing assessments valid and downgrades cleanly."""
import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


def _load_migration():
    path = next(VERSIONS.glob("d4b8f2a61c93_*.py"))
    spec = importlib.util.spec_from_file_location("lane_l_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def old_schema():
    engine = sa.create_engine("sqlite://", poolclass=sa.pool.StaticPool)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE assessments (id INTEGER PRIMARY KEY, title VARCHAR(200), status VARCHAR(20))"
        )
        conn.exec_driver_sql("INSERT INTO assessments VALUES (1, 'Old test', 'active')")
    yield engine
    engine.dispose()


def _run(engine, fn):
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            fn()


def test_existing_assessments_become_unpublished_and_keep_their_data(old_schema):
    migration = _load_migration()
    _run(old_schema, migration.upgrade)
    with old_schema.connect() as conn:
        row = conn.exec_driver_sql(
            "SELECT title, is_published, published_at, invite_deadline_hours FROM assessments WHERE id = 1"
        ).one()
    assert row[0] == "Old test"
    assert not row[1]
    assert row[2] is None and row[3] is None


def test_downgrade_removes_only_what_it_added(old_schema):
    migration = _load_migration()
    _run(old_schema, migration.upgrade)
    _run(old_schema, migration.downgrade)
    columns = {c["name"] for c in sa.inspect(old_schema).get_columns("assessments")}
    assert columns == {"id", "title", "status"}


def test_revision_chain_points_at_the_pipeline_migration():
    migration = _load_migration()
    assert migration.down_revision == "c3a9e5d17b42"
