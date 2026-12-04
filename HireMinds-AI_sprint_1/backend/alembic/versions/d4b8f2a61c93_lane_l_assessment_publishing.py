"""lane_l assessment publishing

Revision ID: d4b8f2a61c93
Revises: c3a9e5d17b42
Create Date: 2026-12-04 15:30:00.000000

Additive only: existing assessments become unpublished (the server default),
so nothing is sent to candidates automatically and old rows stay valid.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd4b8f2a61c93'
down_revision: Union[str, Sequence[str], None] = 'c3a9e5d17b42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'assessments',
        sa.Column('is_published', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column('assessments', sa.Column('published_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('assessments', sa.Column('invite_deadline_hours', sa.Integer(), nullable=True))
    op.create_index('ix_assessments_is_published', 'assessments', ['is_published'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_assessments_is_published', table_name='assessments')
    op.drop_column('assessments', 'invite_deadline_hours')
    op.drop_column('assessments', 'published_at')
    op.drop_column('assessments', 'is_published')
