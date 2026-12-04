"""lane_v structured resume parse

Revision ID: e5c9a3b72d14
Revises: d4b8f2a61c93
Create Date: 2026-12-04 17:00:00.000000

Additive only: three nullable columns on resumes. Resumes uploaded before the
structured parser keep NULL and every existing reader ignores the new columns.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e5c9a3b72d14'
down_revision: Union[str, Sequence[str], None] = 'd4b8f2a61c93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('resumes', sa.Column('parsed_resume', sa.JSON(), nullable=True))
    op.add_column('resumes', sa.Column('total_experience_months', sa.Integer(), nullable=True))
    op.add_column('resumes', sa.Column('parser_version', sa.String(length=20), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('resumes', 'parser_version')
    op.drop_column('resumes', 'total_experience_months')
    op.drop_column('resumes', 'parsed_resume')
