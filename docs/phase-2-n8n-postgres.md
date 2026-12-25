# Phase 2: n8n and Postgres

## What it does

n8n sits in front of the API. It receives the form, calls the API, logs what went wrong and posts to Slack. Postgres keeps the data.

```mermaid
flowchart LR
  F[Website form] --> W[n8n webhook]
  W --> H[HTTP Request]
  H --> A[API]
  A --> D[(leads)]
  H -->|201| S1[Slack: accepted]
  H -->|400 or 422| R[(rejected_leads)] 
  H -->|400 or 422| S2[Slack: rejected]
  H -->|anything else| X[(failures)]
  H -->|anything else| S3[Slack: failed]
```

## Files

| File | What is in it | Why it exists |
| --- | --- | --- |
| `n8n/lead-intake.json` | The whole workflow | Import it on any machine instead of clicking it together again |
| `docker-compose.yml` | Postgres (with pgvector) and n8n containers | The same versions run everywhere |
| `app/db/models.py` | The tables as Python classes | One place describes the database |
| `app/db/session.py` | Database connection and one session per request | Connections are reused and always closed |
| `migrations/` | Alembic scripts that change the database step by step | You can rebuild or upgrade any copy of the database |
| `sql/roles.sql` | Creates the `lead_api` and `n8n_logger` users | Each program gets its own login |
| `sql/grants.sql` | What each user may do | n8n can't read customer data, and the API can't drop tables |
| `migrations/versions/796bb568f85c_create_leads_rejected_leads_and_failures.py` | The first migration: three tables | The starting point of every copy of the database |
| `migrations/env.py`, `alembic.ini` | Settings of Alembic, the migration tool | Tell it where the database and our models are |
| `.env.admin.example`, `.env.postgres.example` | Templates for the admin settings | Admin access is kept apart from the API's access |
| `tests/test_lead_persistence.py` | Checks what is really saved | A `201` is only true if the row exists |

## How it works

1. The `Webhook` node accepts only calls with the secret header.
2. `HTTP Request` calls the API. "Never error" is on, so a `400` arrives as data and doesn't stop the workflow.
3. `Switch` looks at the status code:
   - `2xx`: answer the caller, tell Slack
   - `400` or `422`: answer the caller, write a row into `rejected_leads`, tell Slack
   - anything else, or no answer at all: answer `502`, write a row into `failures`, tell Slack
4. The answer to the caller doesn't wait for Slack or the log tables.
5. The API writes with the user `lead_api`, and n8n writes with `n8n_logger`. Each has only the rights in `sql/grants.sql`.

Every node is explained in the [laptop guide](setup-laptop-n8n.md#reference).

## Ideas to remember

- **Rejection is not failure.** A rejected lead is the system working. A failure needs a human. They go to different tables and different alerts.
- **Least privilege.** If the n8n password leaks, the attacker can't read the `leads` table.
- **Alerts must not block.** Slack and logging run beside the response. If Slack is down, the caller still gets an answer.
- **No personal data in alerts.** Slack gets IDs and codes, never names, emails or messages.
- **Break it on purpose.** Stopping the API and the database and checking what happens is the proof that error handling works.

## Try it

1. Send a good lead and a bad lead, then look at the tables:
   ```powershell
   .venv\Scripts\python -m scripts.local_db sql "SELECT * FROM rejected_leads"
   ```
2. On the laptop, stop the API and send a lead. You should get `502` and a row in `failures`.

## Questions

1. **What happens to a lead when the API is down?** The caller gets `502`, n8n writes a `failures` row, and Slack is alerted. The lead itself is not saved, so the caller must resend it.
2. **Why migrations instead of creating tables by hand?** They are ordered, reviewable and repeatable, and they can be undone.
3. **Why does n8n call an API instead of holding all the logic?** Python is easier to test and version. n8n is best at connecting systems.
