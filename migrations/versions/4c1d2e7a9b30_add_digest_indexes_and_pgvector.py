"""add indexes, the daily_digest view and pgvector

Revision ID: 4c1d2e7a9b30
Revises: 1fc45b873914
Create Date: 2026-12-25 08:55:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = '4c1d2e7a9b30'
down_revision: Union[str, Sequence[str], None] = '1fc45b873914'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DAILY_DIGEST = """
CREATE VIEW daily_digest AS
WITH recent AS (
    SELECT l.lead_id, l.company, l.received_at,
           a.status, a.lead_score, a.intent, a.recommended_action
    FROM leads l
    LEFT JOIN LATERAL (
        SELECT status, lead_score, intent, recommended_action
        FROM lead_analyses
        WHERE lead_id = l.lead_id
        ORDER BY created_at DESC, id DESC
        LIMIT 1
    ) a ON true
    WHERE l.received_at >= now() - interval '24 hours'
),
priority AS (
    SELECT * FROM recent
    WHERE lead_score >= 50
    ORDER BY lead_score DESC, received_at
    LIMIT 10
)
SELECT
    (SELECT count(*) FROM recent) AS leads,
    (SELECT count(*) FROM recent WHERE lead_score >= 80) AS hot,
    (SELECT count(*) FROM recent WHERE status IS DISTINCT FROM 'succeeded') AS unscored,
    (SELECT round(avg(lead_score)) FROM recent) AS average_score,
    (SELECT count(*) FROM rejected_leads
      WHERE logged_at >= now() - interval '24 hours') AS rejected,
    (SELECT count(*) FROM failures
      WHERE logged_at >= now() - interval '24 hours') AS failures,
    (SELECT coalesce(sum(prompt_tokens + completion_tokens), 0) FROM lead_analyses
      WHERE created_at >= now() - interval '24 hours') AS tokens,
    (SELECT coalesce(
        jsonb_agg(
            jsonb_build_object(
                'lead_id', lead_id, 'company', company, 'score', lead_score,
                'intent', intent, 'action', recommended_action
            ) ORDER BY lead_score DESC, received_at
        ), '[]'::jsonb) FROM priority) AS priority_leads
"""


def upgrade() -> None:
    """Add the indexes, the view and the vector extension."""
    op.create_index('ix_leads_received_at', 'leads', ['received_at'])
    op.create_index('ix_rejected_leads_logged_at', 'rejected_leads', ['logged_at'])
    op.create_index('ix_failures_logged_at', 'failures', ['logged_at'])
    op.create_index('ix_lead_analyses_created_at', 'lead_analyses', ['created_at'])
    op.create_index('ix_lead_analyses_lead_id_created_at', 'lead_analyses', ['lead_id', 'created_at'])
    op.drop_index('ix_lead_analyses_lead_id', table_name='lead_analyses')
    op.execute(DAILY_DIGEST)
    op.execute('CREATE EXTENSION IF NOT EXISTS vector')


def downgrade() -> None:
    """Undo upgrade."""
    op.execute('DROP EXTENSION IF EXISTS vector')
    op.execute('DROP VIEW daily_digest')
    op.create_index('ix_lead_analyses_lead_id', 'lead_analyses', ['lead_id'])
    op.drop_index('ix_lead_analyses_lead_id_created_at', table_name='lead_analyses')
    op.drop_index('ix_lead_analyses_created_at', table_name='lead_analyses')
    op.drop_index('ix_failures_logged_at', table_name='failures')
    op.drop_index('ix_rejected_leads_logged_at', table_name='rejected_leads')
    op.drop_index('ix_leads_received_at', table_name='leads')
