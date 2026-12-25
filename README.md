# Lead Intelligence API

A demo project, built with AI-assisted development. The company in `knowledge/` is invented.

**Start here:** [Code guide](docs/code-guide.md) | [Concepts](docs/concepts.md) | [Issue register](docs/ISSUES.md) | [All docs](docs/README.md)

**Case studies:** [From enquiry to approved reply](docs/case-studies/1-lead-pipeline.md) | [An assistant that is measured](docs/case-studies/2-measured-assistant.md)

A FastAPI service that validates, scores and stores inbound sales leads, and answers questions about the company from its own documents. An n8n workflow in front of it handles routing, failure logging and Slack alerts. For good leads, an agent researches the documents and drafts a reply, which a person must approve.

## What it does

`POST /lead` accepts a lead submission, validates it, and runs two business rules before creating it:

- Rejects malformed input (invalid email, missing fields, message too short) — `422`
- Rejects disposable/throwaway email addresses — `400`
- Rejects low-effort messages (e.g. repeated characters) — `400`
- On success, saves the lead to PostgreSQL, scores it with an LLM and returns both — `201`
- If the LLM fails, the lead is still saved and returned with `analysis_status: "failed"`

Errors return a consistent JSON shape regardless of cause.

`POST /ask` answers questions from the documents in `knowledge/`. It combines vector and keyword search in PostgreSQL, answers with an LLM, checks every citation in code, and says so when the documents don't contain the answer. See [the phase 5 report](docs/phase-5-rag.md).

`POST /leads/{lead_id}/draft` starts the sales agent. It can search and draft, but it has no way to approve or send. A person decides at `/review`, and the API, a token and database rules each enforce that. See [the phase 7 report](docs/phase-7-agent.md).

The assistant is measured with 20 fixed questions. It went from 18/20 to 20/20 after the evaluation showed that keyword search was hiding the right passages. See [the phase 6 report](docs/phase-6-evaluation.md).

## Architecture

```
caller
  │  POST /webhook/lead   (header: X-Webhook-Secret)
  ▼
n8n webhook ──► HTTP Request ──► FastAPI ──► PostgreSQL (leads, lead_analyses)
                    │              └──► Groq LLM (score, intent, reason, action)
                    │
                    ├─ 2xx ───────────► respond with API status/body + Slack "accepted"
                    ├─ 400 / 422 ─────► respond with API status/body
                    │                   + insert rejected_leads + Slack "rejected"
                    └─ anything else ─► respond 502 (generic)
                       (non-2xx other than 400/422, no response, timeout)
                                        + insert failures + Slack "failed"
```

The key design point is separating two kinds of non-success:

- **Rejection (400/422):** the API understood the request and said the lead is invalid. Expected business outcome.
- **Failure (anything else):** the API errored, was unreachable, or timed out. Infrastructure problem, logged separately and alerted louder.

### n8n workflow

The workflow is exported at `n8n/lead-intake.json`. A second one, `n8n/daily-digest.json`, posts a ranked summary to Slack every morning.

- **Request ID:** the n8n execution ID is sent to the API as `X-Request-ID` and stored with every log row, so an API record, an n8n execution and a Slack alert can be matched.
- **HTTP Request node:** `fullResponse` and `neverError` are on, so 4xx/5xx responses arrive as data to route on instead of crashing the workflow. Timeout is 30 s, longer than the API's worst-case LLM budget. The node's error output catches the no-response cases (connection refused, timeout).
- **Logging and alerts run in parallel with the response**, not before it, and all are set to continue on fail. A Slack or logging problem cannot delay or break the caller's response.
- **No PII in logs or alerts.** `rejected_leads` and `failures` store metadata only. Slack messages carry IDs and status codes, never name, email or message text. Rejection `details` hold only the field name and the API's validation message; the API does not echo submitted values.

### Database

PostgreSQL 16 (pgvector image) with four tables, managed by Alembic:

| Table            | Written by              | Contents                                                                |
| ---------------- | ----------------------- | ----------------------------------------------------------------------- |
| `leads`          | API (`lead_api` role)   | Accepted leads                                                          |
| `lead_analyses`  | API (`lead_api` role)   | LLM result or failure, model, prompt version, tokens, latency           |
| `rejected_leads` | n8n (`n8n_logger` role) | `request_id`, `http_status`, `error_code`, `message`, `details` (JSONB) |
| `failures`       | n8n (`n8n_logger` role) | `request_id`, `upstream_status` (nullable), `reason`                    |

Least-privilege roles: `lead_api` has `INSERT, SELECT` on `leads` and `lead_analyses`; `n8n_logger` has `INSERT, SELECT` on `rejected_leads` and `failures`, plus `SELECT` on the `daily_digest` view, which holds no names, emails or messages. Migrations run as a separate admin role.

## Setup

```bash
git clone https://github.com/Fluxy47/lead-intelligence-api.git
cd lead-intelligence-api
python -m venv venv
venv\Scripts\Activate.ps1   # Windows PowerShell
# source venv/bin/activate  # macOS/Linux

pip install -r requirements.txt
copy .env.example .env      # Windows
# cp .env.example .env      # macOS/Linux
```

Fill in the database settings and `GROQ_API_KEY` in `.env`. Without Docker, `python scripts/bootstrap.py` sets up everything except n8n. Step-by-step guides: [PC setup](docs/setup-pc.md) and [Slack + n8n setup](docs/setup-laptop-n8n.md).

### Database and n8n

```bash
docker compose up -d        # PostgreSQL and n8n
alembic upgrade head        # run as the admin role
```

Then, as the admin role, run the role bootstrap once and the grants after migrations:

1. Roles: `sql/roles.sql` (passwords are passed with `psql -v`, never stored in the file)
2. Grants: `sql/grants.sql` (safe to re-run)

n8n runs at `http://localhost:5678`. Import `n8n/lead-intake.json`, then:

1. Create a **Header Auth** credential (name `X-Webhook-Secret`, value a random secret) and attach it to the Webhook node.
2. Create a **Postgres** credential for `n8n_logger`. Host is the compose service name `leads_postgres` and port is the internal `5432`, not `localhost`.
3. Create a **Slack** credential (bot token with `chat:write`, bot invited to the alerts channel).
4. Activate the workflow.

## Run

```bash
uvicorn app.main:app --reload
```

The API listens on port 8000. n8n reaches it at `host.docker.internal:8000`. Interactive docs: `http://127.0.0.1:8000/docs`

## Tests

```bash
pytest -v
```

## Examples

### Success — `201`

```bash
curl -i -X POST http://127.0.0.1:8000/lead \
  -H "Content-Type: application/json" \
  -d '{"name": "Ali", "email": "ali@example.com", "message": "Interested in your services"}'
```

```json
{
  "lead_id": "27b4f3b5-0e9a-4c3e-9e2a-1f2b3c4d5e6f",
  "name": "Ali",
  "email": "ali@example.com",
  "company": null,
  "message": "Interested in your services",
  "received_at": "2026-10-05T12:00:00+00:00",
  "analysis_status": "succeeded",
  "analysis": {
    "lead_score": 35,
    "intent": "general_question",
    "reason": "General interest without scope, budget or timeline.",
    "recommended_action": "request_more_info"
  }
}
```

### Validation failure — `422`

```bash
curl -i -X POST http://127.0.0.1:8000/lead \
  -H "Content-Type: application/json" \
  -d '{"name": "A", "email": "ali@example.com", "message": "hi"}'
```

```json
{
  "error_code": "VALIDATION_ERROR",
  "message": "Request validation failed.",
  "details": [
    { "field": "name", "message": "String should have at least 2 characters" },
    {
      "field": "message",
      "message": "String should have at least 10 characters"
    }
  ]
}
```

### Business rule failure — `400`

```bash
curl -i -X POST http://127.0.0.1:8000/lead \
  -H "Content-Type: application/json" \
  -d '{"name": "Ali", "email": "test@mailinator.com", "message": "Interested in your services"}'
```

```json
{
  "error_code": "DISPOSABLE_EMAIL",
  "message": "Disposable/throwaway email addresses are not accepted.",
  "details": null
}
```

### Through n8n

```bash
curl -i -X POST http://localhost:5678/webhook/lead \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: $WEBHOOK_SECRET" \
  --data-binary "@tests/fixtures/lead.json"
```

Accepted and rejected leads return the API's own status and body. Failures return a generic `502`:

```json
{
  "status": "failed",
  "request_id": "105",
  "message": "Upstream processing failed"
}
```

Use `--data-binary "@file"`. Without the `@`, curl sends the literal path text instead of the file.

## Failure drill (Week 2 acceptance test)

Each scenario was triggered deliberately and the response, database rows and Slack alerts were checked.

| Scenario                               | Caller sees                  | Database                                                | Slack                  |
| -------------------------------------- | ---------------------------- | ------------------------------------------------------- | ---------------------- |
| Valid lead                             | `201` + lead                 | row in `leads`                                          | accepted               |
| Missing email                          | `422` + error body           | `rejected_leads` row                                    | rejected               |
| Disposable email                       | `400` + error body           | `rejected_leads` row, `details` is `[]` (no PII)        | rejected               |
| API stopped                            | `502`                        | `failures` row: status NULL, `ECONNREFUSED`             | failed                 |
| API restarted                          | `201` + lead                 | row in `leads`                                          | accepted               |
| PostgreSQL stopped, API up             | `502` after the n8n timeout (10 s then, 30 s now) | no row (the log table is on the same, unreachable DB)   | failed, `ECONNABORTED` |
| `lead_api` `INSERT` on `leads` revoked | `502`                        | `failures` row: status `500`, `HTTP_500:INTERNAL_ERROR` | failed                 |
| Grant restored                         | `201` + lead                 | row in `leads`                                          | accepted               |

When the database itself is down, Slack is the only record of the failure. That is why the alert nodes do not depend on the log insert succeeding.

## Known limitations

- **No duplicate protection.** The API generates `lead_id`, so the same payload sent twice creates two leads. n8n does not retry, so it will not create duplicates itself, but a caller that retries can.
- **Ambiguous timeouts.** n8n gives up after 30 s. If the API commits just after that, the caller sees a `502` and a `failures` row even though the lead was saved. The proper fix is an idempotency key.
- **Slow failure when PostgreSQL is unreachable.** The API hangs for up to 10 s (`connect_timeout`) instead of failing fast. A short connection timeout on the SQLAlchemy engine would turn this into an immediate `500`.

## Tech stack

FastAPI, Groq (gpt-oss-120b), Ollama (nomic-embed-text), Pydantic, SQLAlchemy 2 (psycopg 3), Alembic, PostgreSQL 16 + pgvector, Docker Compose, n8n, Slack, pytest + TestClient, python-dotenv

## Roadmap

Part of a 9-week build.

| Week | Focus                                          | Status |
| ---- | ---------------------------------------------- | ------ |
| 1    | Python-as-software + HTTP/API                  | Done   |
| 2    | n8n production patterns + Postgres foundations | Done   |
| 3    | LLM APIs: structured output, retry-on-invalid  | Done   |
| 4    | Postgres depth + pgvector readiness            | Done   |
| 5    | RAG foundations                                | Done   |
| 6    | RAG evaluation                                 | Done   |
| 7    | Tool calling, first agent loop                 | Done   |
| 8    | Integration                                    | Done   |
| 9    | Consolidation                                  | Done   |
