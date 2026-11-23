-- Run once as the admin role (see the Phase B bootstrap).
-- Passwords are passed with psql -v and are never stored in this file.
CREATE ROLE lead_api LOGIN PASSWORD :'api_password';
CREATE ROLE n8n_logger LOGIN PASSWORD :'n8n_password';