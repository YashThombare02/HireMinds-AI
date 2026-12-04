"""
Guard against two people adding Alembic migrations on top of the same parent.

With three developers adding migrations in parallel, a second head is the most
likely way to break a merge. This reads the migration scripts only; it needs no
database.
"""
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_alembic_has_exactly_one_head():
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1, (
        f"Alembic has {len(heads)} heads: {heads}. Re-point the newest "
        "migration's down_revision to the head that is on develop."
    )
