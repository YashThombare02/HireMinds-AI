"""lane_l official interview deadline

Revision ID: a7e2c5d94f36
Revises: f6d1b4c83e25
Create Date: 2026-12-04 20:00:00.000000

Additive only: one nullable column. Practice interviews leave it null.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7e2c5d94f36'
down_revision: Union[str, Sequence[str], None] = 'f6d1b4c83e25'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'interview_sessions',
        sa.Column(
            'deadline_at', sa.DateTime(timezone=True), nullable=True,
            comment='When the official interview stops accepting answers',
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('interview_sessions', 'deadline_at')
