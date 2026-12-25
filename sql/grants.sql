-- Run as the admin role AFTER migrations. Safe to re-run.
-- SELECT is included because INSERT ... RETURNING needs it on returned columns.
GRANT INSERT, SELECT ON leads, lead_analyses TO lead_api;
GRANT INSERT, SELECT ON rejected_leads, failures TO n8n_logger;
GRANT SELECT ON daily_digest TO n8n_logger;
