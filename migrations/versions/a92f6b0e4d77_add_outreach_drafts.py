"""add outreach drafts with a one-time human decision

Revision ID: a92f6b0e4d77
Revises: 7e5a0c3d1f42
Create Date: 2026-12-25 09:50:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'a92f6b0e4d77'
down_revision: Union[str, Sequence[str], None] = '7e5a0c3d1f42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

GUARD = """
CREATE FUNCTION guard_outreach_decision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status <> 'pending' THEN
        RAISE EXCEPTION 'draft % was already decided', OLD.draft_id USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
"""
TRIGGER = """
CREATE TRIGGER outreach_decision_is_final BEFORE UPDATE ON outreach_drafts
FOR EACH ROW EXECUTE FUNCTION guard_outreach_decision();
"""


def upgrade() -> None:
    """Create the table and the rule that a decision is final."""
    op.create_table(
        'outreach_drafts',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column('draft_id', sa.Uuid(), nullable=False),
        sa.Column('lead_id', sa.Uuid(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('subject', sa.Text(), nullable=True),
        sa.Column('body', sa.Text(), nullable=True),
        sa.Column('sources', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('warnings', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('steps', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('model', sa.Text(), nullable=False),
        sa.Column('prompt_version', sa.Text(), nullable=False),
        sa.Column('llm_calls', sa.Integer(), nullable=False),
        sa.Column('prompt_tokens', sa.Integer(), nullable=False),
        sa.Column('completion_tokens', sa.Integer(), nullable=False),
        sa.Column('latency_ms', sa.Integer(), nullable=False),
        sa.Column('error_type', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('final_subject', sa.Text(), nullable=True),
        sa.Column('final_body', sa.Text(), nullable=True),
        sa.Column('reviewed_by', sa.Text(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('review_note', sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'failed')",
            name=op.f('ck_outreach_drafts_status_valid'),
        ),
        sa.CheckConstraint(
            "(status IN ('approved', 'rejected'))"
            " = (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name=op.f('ck_outreach_drafts_decision_has_reviewer'),
        ),
        sa.CheckConstraint(
            "(status = 'approved') = (final_subject IS NOT NULL AND final_body IS NOT NULL)",
            name=op.f('ck_outreach_drafts_approved_has_final_text'),
        ),
        sa.CheckConstraint(
            "status = 'failed' OR (subject IS NOT NULL AND body IS NOT NULL)",
            name=op.f('ck_outreach_drafts_has_text'),
        ),
        sa.ForeignKeyConstraint(
            ['lead_id'], ['leads.lead_id'], name=op.f('fk_outreach_drafts_lead_id_leads')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_outreach_drafts')),
        sa.UniqueConstraint('draft_id', name=op.f('uq_outreach_drafts_draft_id')),
    )
    op.create_index(
        'uq_outreach_drafts_open_lead', 'outreach_drafts', ['lead_id'], unique=True,
        postgresql_where=sa.text("status IN ('pending', 'approved')"),
    )
    op.create_index(
        'ix_outreach_drafts_status_created_at', 'outreach_drafts', ['status', 'created_at']
    )
    op.execute(GUARD)
    op.execute(TRIGGER)


def downgrade() -> None:
    """Undo upgrade."""
    op.drop_table('outreach_drafts')
    op.execute('DROP FUNCTION guard_outreach_decision()')
