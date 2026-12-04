"""lane_y add hiring pipeline tables and columns

Revision ID: c3a9e5d17b42
Revises: 6f4e2d8c1b3a
Create Date: 2026-12-04 10:00:00.000000

Everything here is additive: new columns are nullable or carry a server
default, so rows that exist today stay valid and need no backfill. New
application statuses are plain strings (the column is VARCHAR(30), not a
native enum), so they need no DDL.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3a9e5d17b42'
down_revision: Union[str, Sequence[str], None] = '6f4e2d8c1b3a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Server defaults give existing jobs the documented pass marks (60).
    op.add_column('jobs', sa.Column('pipeline_enabled', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('jobs', sa.Column('shortlist_threshold', sa.Float(), nullable=False, server_default='60'))
    op.add_column('jobs', sa.Column('interview_pass_score', sa.Float(), nullable=False, server_default='60'))

    op.add_column('job_applications', sa.Column('screening_score', sa.Float(), nullable=True))
    op.add_column('job_applications', sa.Column('screening_details', sa.JSON(), nullable=True))
    op.add_column('job_applications', sa.Column('stage_failed', sa.String(length=30), nullable=True))
    op.add_column('job_applications', sa.Column('pipeline_flag', sa.String(length=200), nullable=True))

    # Batch mode so the foreign key can also be added on SQLite (used in tests).
    with op.batch_alter_table('interview_sessions') as batch_op:
        batch_op.add_column(sa.Column('application_id', sa.Integer(), nullable=True))
        batch_op.create_index('ix_interview_sessions_application_id', ['application_id'])
        batch_op.create_foreign_key(
            'fk_interview_sessions_application_id',
            'job_applications',
            ['application_id'],
            ['id'],
            ondelete='SET NULL',
        )

    op.create_table(
        'application_events',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('application_id', sa.Integer(), nullable=False),
        sa.Column('from_status', sa.String(length=30), nullable=True),
        sa.Column('to_status', sa.String(length=30), nullable=False),
        sa.Column('actor_type', sa.String(length=20), nullable=False, server_default='system'),
        sa.Column('actor_id', sa.Integer(), nullable=True),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['application_id'], ['job_applications.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_application_events_id', 'application_events', ['id'])
    op.create_index('ix_application_events_application_id', 'application_events', ['application_id'])

    op.create_table(
        'notifications',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('type', sa.String(length=50), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('link', sa.String(length=300), nullable=True),
        sa.Column('application_id', sa.Integer(), nullable=True),
        sa.Column('is_read', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('email_sent', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['application_id'], ['job_applications.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_notifications_id', 'notifications', ['id'])
    op.create_index('ix_notifications_user_id', 'notifications', ['user_id'])
    op.create_index('ix_notifications_type', 'notifications', ['type'])
    op.create_index('ix_notifications_application_id', 'notifications', ['application_id'])
    op.create_index('ix_notifications_is_read', 'notifications', ['is_read'])

    op.create_table(
        'notification_preferences',
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('email_enabled', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('muted_email_types', sa.JSON(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id'),
    )


def downgrade() -> None:
    """Downgrade schema. Drops only what this revision added."""
    op.drop_table('notification_preferences')
    op.drop_table('notifications')
    op.drop_table('application_events')

    with op.batch_alter_table('interview_sessions') as batch_op:
        batch_op.drop_constraint('fk_interview_sessions_application_id', type_='foreignkey')
        batch_op.drop_index('ix_interview_sessions_application_id')
        batch_op.drop_column('application_id')

    op.drop_column('job_applications', 'pipeline_flag')
    op.drop_column('job_applications', 'stage_failed')
    op.drop_column('job_applications', 'screening_details')
    op.drop_column('job_applications', 'screening_score')

    op.drop_column('jobs', 'interview_pass_score')
    op.drop_column('jobs', 'shortlist_threshold')
    op.drop_column('jobs', 'pipeline_enabled')
