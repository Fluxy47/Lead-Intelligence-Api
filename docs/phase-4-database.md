# Phase 4: Database depth

## What it does

Phases 1 to 3 put data into Postgres. This phase makes the database useful and safe:

1. **Daily digest.** Every morning at 9, Slack gets a summary and a ranked list of who to contact first.
2. **Indexes.** Date queries stay fast as the table grows.
3. **Backup and restore drill.** Proof that the data can be recovered.
4. **Rescoring.** Leads that arrived while Groq was down get their score later.
5. **pgvector.** The extension phase 5 needs is switched on and tested.

```mermaid
flowchart LR
  T[Every day at 9:00] --> R[Read daily_digest]
  R -->|ok| F[Format the text]
  F --> S[Slack: digest]
  R -->|database error| X[Slack: digest failed]
```

## Files added

| File | What is in it | Why it exists |
| --- | --- | --- |
| `migrations/versions/4c1d2e7a9b30_add_digest_indexes_and_pgvector.py` | The indexes, the `daily_digest` view and the vector extension | One upgrade step for any copy of the database |
| `n8n/daily-digest.json` | The scheduled workflow | n8n reads the view, formats it and posts it |
| `scripts/backup.py` | `save` writes a backup, `drill` restores it into a second database and compares every row | A backup you have never restored is only a hope |
| `scripts/rescore_failed.py` | Scores leads whose latest analysis failed | An outage no longer leaves gaps |
| `scripts/verify_phase4.py` | Seven checks for this phase | Proves it on your machine |
| `scripts/checks.py` | Prints PASS and FAIL | Shared by both verify scripts |
| `tests/test_digest.py` | Tests for the digest and rescoring | Covers ranking, old leads, rescored leads and personal data |

## How it works

**The digest.** The view `daily_digest` first collects the leads of the last 24 hours, each with its newest analysis. From that it counts leads, hot leads (80 or more) and unscored ones, and builds a list of up to 10 leads with 50 points or more. n8n reads this one row, a Code node turns it into text, and Slack shows it. If the database can't be read, Slack gets a warning, because silence would look like "no leads".

**The restore drill.** `scripts/backup.py` counts the rows of every table and calculates a checksum. Then it saves a backup, creates a second database, restores into it, calculates again and compares. At the end the second database is deleted.

**Rescoring.** `scripts/rescore_failed.py` looks for leads whose newest analysis isn't `succeeded` and sends up to 20 of them through the normal scoring.

## Files changed

| File | Change |
| --- | --- |
| `app/db/models.py` | Declares the new indexes |
| `sql/grants.sql` | The n8n user may read `daily_digest` |
| `scripts/verify_phase3.py` | Uses the shared `checks.py` |
| `.gitignore` | Ignores `backups/`, because backups contain customer data |

## Ideas to remember

- **A view is a saved query.** n8n runs `SELECT * FROM daily_digest`. The logic lives in the database, where it is tested, not in a workflow node.
- **A view is also a permission tool.** The n8n user can read the digest but not `leads`. It sees counts, company names and scores, never names, emails or messages.
- **An index is like a book's index.** Without one, Postgres reads every row. With one, it jumps to the right rows. The price is slightly slower inserts and more disk, so you add them for queries you really run.
- **Column order matters.** `(lead_id, created_at)` finds the latest analysis of one lead quickly. It replaced the index on `lead_id` alone, because it also covers that case.
- **`EXPLAIN ANALYZE` shows the truth.** It runs a query and tells you how Postgres found the rows and how long it took.
- **Latest analysis wins.** Rescoring adds a new row and keeps the failed one, so history isn't lost.
- **User text is never trusted.** Someone could enter `<!channel>` as their company to ping everyone in Slack. The format node escapes it.

## Try it

1. See the digest:
   ```powershell
   .venv\Scripts\python -m scripts.local_db sql "SELECT * FROM daily_digest"
   ```
2. See how Postgres runs a query. Look for `Seq Scan` or `Index Scan`. On a tiny table a full scan is normal, because it is faster than using an index:
   ```powershell
   .venv\Scripts\python -m scripts.local_db sql "EXPLAIN ANALYZE SELECT * FROM leads WHERE received_at > now() - interval '1 day'"
   ```
3. Fix the leads that `verify_phase3` left unscored on purpose. This uses one Groq call per lead:
   ```powershell
   .venv\Scripts\python -m scripts.rescore_failed
   ```
4. Run the restore drill:
   ```powershell
   .venv\Scripts\python -m scripts.backup drill
   ```

## Questions

1. **How do you know your backups work?** I restore one into a separate database and compare row counts and checksums for every table.
2. **Why not index every column?** Each index slows inserts and takes space. I index what the real queries filter or sort by.
3. **Why does n8n read a view and not the tables?** Least privilege, and the logic can be tested. If the tables change, only the view needs updating.
4. **What happens to leads that arrive during an LLM outage?** They are saved unscored, counted in the digest, and scored later with one command.
5. **What isn't in the backup?** The database users and their passwords. On a new server you create them first with `sql/roles.sql`.

## Known limits

- Backups are started by hand and stay on the same machine. A client system needs a schedule and a copy elsewhere.
- Rescoring is started by hand, 20 leads at a time.
- The digest covers the last 24 hours from when it runs, not the calendar day.
