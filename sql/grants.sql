-- Run as the admin role AFTER migrations. Safe to re-run.
-- SELECT is included because INSERT ... RETURNING needs it on returned columns.
GRANT INSERT, SELECT ON leads, lead_analyses TO lead_api;
GRANT INSERT, SELECT ON rejected_leads, failures TO n8n_logger;
GRANT SELECT ON daily_digest TO n8n_logger;
GRANT SELECT ON documents, document_chunks TO lead_api;
GRANT INSERT, SELECT ON assistant_answers TO lead_api;
GRANT INSERT, SELECT ON outreach_drafts TO lead_api;
GRANT UPDATE (status, final_subject, final_body, reviewed_by, reviewed_at, review_note)
    ON outreach_drafts TO lead_api;
