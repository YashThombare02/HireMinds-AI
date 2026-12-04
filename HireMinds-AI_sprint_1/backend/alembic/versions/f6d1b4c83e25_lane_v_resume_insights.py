"""lane_v resume suggestions and job recommendation caches

Revision ID: f6d1b4c83e25
Revises: e5c9a3b72d14
Create Date: 2026-12-04 18:00:00.000000

Additive only: two new cache tables. Nothing existing is altered, and the rows are
derived data that can be dropped and rebuilt at any time.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f6d1b4c83e25'
down_revision: Union[str, Sequence[str], None] = 'e5c9a3b72d14'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'resume_suggestions',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('resume_id', sa.Integer(), sa.ForeignKey('resumes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('scope_key', sa.String(length=40), nullable=False),
        sa.Column('resume_fingerprint', sa.String(length=64), nullable=False),
        sa.Column('context_fingerprint', sa.String(length=64), nullable=True),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('resume_id', 'scope_key', name='uq_resume_suggestions_scope'),
    )
    op.create_index('ix_resume_suggestions_resume_id', 'resume_suggestions', ['resume_id'])
    op.create_table(
        'resume_job_recommendations',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('resume_id', sa.Integer(), sa.ForeignKey('resumes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('resume_fingerprint', sa.String(length=64), nullable=False),
        sa.Column('jobs_fingerprint', sa.String(length=80), nullable=False),
        sa.Column('job_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_resume_job_recommendations_resume_id', 'resume_job_recommendations', ['resume_id'], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_resume_job_recommendations_resume_id', table_name='resume_job_recommendations')
    op.drop_table('resume_job_recommendations')
    op.drop_index('ix_resume_suggestions_resume_id', table_name='resume_suggestions')
    op.drop_table('resume_suggestions')
