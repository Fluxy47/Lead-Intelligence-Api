# Laptop guide: from `git pull` to a running project

Everything that has to happen on the laptop is in this file. Work from top to bottom and tick things off.

- [ ] 1. Get the code
- [ ] 2. Check your secrets
- [ ] 3. Set up the database and run the checks
- [ ] 4. Start n8n, Ollama and the API
- [ ] 5. Slack
- [ ] 6. Import the lead workflow and connect it
- [ ] 7. Test the lead workflow
- [ ] 8. Import the daily digest
- [ ] 9. Take screenshots for the case study

After the first time, you only need [Every day](#every-day).

**What is already tested:** both workflows ran in n8n 2.39.10 against the real API and Postgres, including when things break. Groq and Slack were stand-ins in those runs. Real Groq is confirmed on the PC, so what you are proving here is real Slack and your own n8n.

**The upgrade itself was rehearsed too:** a copy in the state of phase 2, with old `.env` files, an old database and an old lead, was updated with exactly these steps. Old leads, passwords and the n8n login kept working. Docker was simulated in that rehearsal.

Run all commands in PowerShell, in the project folder.

## Before you start

| You need | Check it with | If it's missing |
| --- | --- | --- |
| Git | `git --version` | https://git-scm.com/downloads |
| Python 3.11 or newer | `py --version` | https://www.python.org/downloads |
| Docker Desktop, running | `docker info` | Start it from the Start menu |
| Ollama | `ollama --version` | https://ollama.com/download |
| About 3 GB of free disk space | File Explorer | Docker images, the Python packages and the embedding model need room |

## 1. Get the code

```powershell
git status
git pull
```

If `git status` lists changed files, save them first with `git stash`, then pull. `git pull` never touches your `.env` files.

**No copy on this laptop yet?** Then use this, and skip step 2, because step 3 creates all secrets:

```powershell
git clone https://github.com/Fluxy47/Lead-Intelligence-Api.git
cd Lead-Intelligence-Api
```

If git says "dubious ownership", run the `git config --global --add safe.directory ...` line it prints.

## 2. Check your secrets

Your old `.env`, `.env.admin` and `.env.postgres` should still be here, because git ignores them.

- Your Groq key doesn't have to be in `.env` yet. Step 3 tests it, and asks you if it is missing or wrong. A separate key for the laptop is best, so you can delete one without breaking the other. Get it at https://console.groq.com under **API Keys**.
- The laptop's database passwords are different from the PC's. That is fine, because each machine has its own database.
- Never copy secrets through git or chat. Use a password manager such as Bitwarden.

## 3. Set up the database and run the checks

Open Docker Desktop and wait until it is running. Then:

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m scripts.setup_local --docker
.venv\Scripts\python -m scripts.verify_phase3
.venv\Scripts\python -m scripts.verify_phase4
```

What each line does:

| Command | What it does |
| --- | --- |
| `py -m venv .venv` | Makes a fresh Python environment. Don't use an old `venv` folder |
| `pip install` | Installs the packages |
| `setup_local --docker` | Creates missing secrets, starts Postgres, updates the tables, sets the users' rights |
| `verify_phase3` | Tests, then real scoring with Groq (4 calls) |
| `verify_phase4` | Digest, rights, indexes, backup and pgvector |

Always add `--docker` to `setup_local` on the laptop. It keeps existing `.env` files and creates only the missing ones.

You want `10 of 10` and `7 of 7`. One check may say `[SKIP] n8n permissions` if your `.env` is from phase 2, and then you want `5 of 5`.

The backup check downloads the Postgres tools once, which can take a few minutes.

## 4. Start n8n, Ollama and the API

The assistant from phase 5 needs Ollama. If the laptop doesn't have it, install it from https://ollama.com/download and open it. Then load the documents and check:

```powershell
.venv\Scripts\python -m scripts.ingest_docs
.venv\Scripts\python -m scripts.verify_phase5
```

The first run downloads a 274 MB model. It is small enough to run without a graphics card. You want `8 of 8`. Check the agent as well, which takes about two minutes:

```powershell
.venv\Scripts\python -m scripts.verify_phase7
```

Then start n8n and the API:

```powershell
docker compose up -d
.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Leave that window open. `0.0.0.0` lets n8n's container reach the API. If Windows Firewall asks, allow private networks.

## 5. Slack

Skip this if your phase 2 Slack credential still works in n8n.

1. Open https://api.slack.com/apps, click **Create New App**, then **From scratch**. Name it `Lead Alerts` and pick your workspace.
2. Open **OAuth & Permissions**. Under **Bot Token Scopes** add `chat:write`. This lets the bot post and nothing else.
3. Click **Install to Workspace** and allow it.
4. Copy the **Bot User OAuth Token**. It starts with `xoxb-`.
5. In Slack, open your alerts channel and type `/invite @Lead Alerts`. A bot can't post to a channel it hasn't joined.
6. Click the channel name. The channel ID is at the bottom and starts with `C`.

## 6. Import the lead workflow and connect it

This replaces the version you tested in phase 2. The new one shows the score in Slack, waits 30 seconds instead of 10, and starts the sales agent for good leads.

1. Open http://localhost:5678.
2. Open your old `lead-intake` workflow and unpublish (deactivate) it. Two live workflows can't share the webhook path `lead`.
3. Create a new workflow. In the menu at the top right choose **Import from file** and pick `n8n/lead-intake.json`.
4. Open the nodes below and check that each has its credential. If this is the same n8n as in phase 2, they may already be connected.

| Credential | Nodes | Values |
| --- | --- | --- |
| Header Auth | `Webhook` | Name `X-Webhook-Secret`, value: `WEBHOOK_SECRET` from `.env` |
| Postgres | `insert-rejected`, `insert-failed` | Host `leads_postgres`, port `5432`, database `lead_intelligence`, user `n8n_logger`, password: `N8N_LOGGER_PASSWORD` from `.env`, SSL off |
| Slack (access token) | `Slack-Accepted`, `slack-rejected`, `slack-failed` | The `xoxb-` token |

The Slack credential also belongs to `slack-draft-ready` and `slack-draft-failed`.

If your `.env` is from phase 2 and lacks `WEBHOOK_SECRET` or `N8N_LOGGER_PASSWORD`, keep using the credentials already saved in n8n.

The Postgres host is the container's name, not `localhost`. Inside a container, `localhost` means that container.

If you use a different channel, change the channel ID in all five Slack nodes. Save, then publish (activate) the workflow.

## 7. Test the lead workflow

Open a second PowerShell window in the project folder. Use `curl.exe`, because plain `curl` can mean something else in PowerShell. Replace `SECRET`.

```powershell
curl.exe -i -X POST http://localhost:5678/webhook/lead -H "Content-Type: application/json" -H "X-Webhook-Secret: SECRET" --data-binary "@tests/fixtures/lead.json"
```

| Test | How | Expect |
| --- | --- | --- |
| Good lead | Command above | `201`, a score, Slack "Lead accepted" |
| Strong lead | Use `lead_strong.json` | `201`, Slack "Lead accepted - HOT LEAD", and a little later "Draft ready for review" |
| Throwaway email | Use `lead_disposable.json` | `400`, a `rejected_leads` row, Slack "Lead rejected" |
| Malformed | Use `lead-invalid.json` | `422`, a `rejected_leads` row, Slack "Lead rejected" |
| Wrong secret | Change `SECRET` | `403`, nothing saved |
| LLM down | Put a wrong `GROQ_API_KEY` in `.env`, restart the API | `201` without a score, Slack "not scored" |
| API down | Stop the API | `502`, a `failures` row, Slack "Upstream failure" |

Then open http://localhost:8000/review on the laptop. The token is `REVIEW_TOKEN` in `.env`. Read the draft, change something and approve it.

Put the right Groq key back afterwards, restart the API, and score the lead that was missed:

```powershell
.venv\Scripts\python -m scripts.rescore_failed
```

## 8. Import the daily digest

1. Create a new workflow, choose **Import from file** and pick `n8n/daily-digest.json`.
2. Connect the same Postgres credential to `read-digest`, and the same Slack credential to `slack-digest` and `slack-digest-failed`. Change the channel ID if yours is different.
3. Click **Execute workflow**. The digest should appear in Slack.
4. Publish it. It then runs every day at 9:00 (Asia/Karachi) while the laptop, Docker and n8n are running.

If `read-digest` says permission denied, run `.venv\Scripts\python -m scripts.setup_local --docker` again.

## 9. Take screenshots for the case study

- Both workflows on the n8n canvas
- A "Lead accepted" message with a score, a "Lead rejected" and an "Upstream failure"
- The daily digest in Slack
- "Draft ready for review" in Slack, and the review page with a draft

Use made-up leads only, so no real person's data appears.

# Every day

After the laptop was off:

1. Open Docker Desktop and Ollama, and wait until both run. Postgres and n8n start by themselves with Docker.
2. Start the API and leave the window open:
   ```powershell
   .venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
3. n8n is at http://localhost:5678, the review page at http://localhost:8000/review, and all endpoints at http://localhost:8000/docs.

After pulling new code:

```powershell
git pull
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m scripts.setup_local --docker
.venv\Scripts\python -m scripts.ingest_docs
```

If a file in `n8n/` changed, import that workflow again and unpublish the old one.

# If something goes wrong

| You see | Cause and fix |
| --- | --- |
| `STOPPED: Docker isn't running` | Open Docker Desktop and wait until it says it is running |
| `Postgres refused the admin password` | `.env.postgres` and `.env.admin` don't match the existing database. Put the old password back into both. If you don't need the old data: `docker compose down`, then `docker volume ls` to find the volume that ends in `leads_pg_data`, delete that one with `docker volume rm NAME`, and run step 3 again. **This deletes all leads on the laptop** |
| `port is already allocated` or `Another program is using port 5432` | Another Postgres is running. Stop it, or restart the laptop |
| `STOPPED: Ollama isn't answering` | Open the Ollama app and run the command again |
| `LLMAuthError` | `.venv\Scripts\python -m scripts.groq_key` |
| `LLMRateLimitError` | Groq's limit. Wait a minute, or until tomorrow |
| n8n: `ECONNREFUSED` in `HTTP Request` | The API isn't running, or was started without `--host 0.0.0.0` |
| n8n: `insert-rejected` can't connect | The host must be `leads_postgres`, not `localhost` |
| n8n: permission denied | Run `setup_local --docker` again |
| Slack: `not_in_channel` | Type `/invite @Lead Alerts` in the channel |
| Slack: `invalid_auth` | Copy the bot token again. It starts with `xoxb-` |
| The webhook answers `404` | The workflow isn't published. For tests in the editor the address is `/webhook-test/lead` |
| `401` on the review page | Wrong token, or the API was started before `setup_local` added it. Restart the API |

More error names are explained in the [issue register](ISSUES.md#where-to-look-when-something-breaks).

# Reference

You only need this part to understand the workflows or fix a node. The import sets it all.

## Lead workflow

```mermaid
flowchart LR
  W[Webhook] --> H[HTTP Request]
  H -->|response| S{Switch}
  H -->|no response| RF[respond-failed]
  H -->|no response| PF[prep-failed]
  S -->|accepted| RA[respond-accepted]
  S -->|accepted| SA[Slack-Accepted]
  S -->|accepted| WD{worth-a-draft}
  WD -->|yes| CD[create-draft]
  CD --> DO{draft-ok}
  DO -->|yes| DR[slack-draft-ready]
  DO -->|no| DF[slack-draft-failed]
  S -->|rejected| RR[respond-rejected]
  S -->|rejected| PR[prep-rejected]
  PR --> IR[insert-rejected]
  PR --> SR[slack-rejected]
  S -->|fallback| RF
  S -->|fallback| PF
  PF --> IF[insert-failed]
  PF --> SF[slack-failed]
```

| Node | Key settings | Why |
| --- | --- | --- |
| `Webhook` | POST, path `lead`, Header Auth, respond using a Respond to Webhook node | Only callers with the secret get in |
| `HTTP Request` | POST to `http://host.docker.internal:8000/lead`, header `X-Request-ID` = `{{ $execution.id }}`, full response on, never error on, timeout `30000`, on error: continue using error output | A 400 arrives as data to route on instead of crashing. `host.docker.internal` is the laptop as seen from a container |
| `Switch` | accepted: status 200 to 299. rejected: 400 or 422. fallback output on | Three outcomes, three paths |
| `respond-accepted`, `respond-rejected` | Return the API's own body and status | The caller sees the real answer |
| `respond-failed` | Status `502`, generic message | Internals aren't exposed |
| `prep-rejected`, `prep-failed` | Code nodes that build the row to insert | Column names must match the table |
| `insert-rejected`, `insert-failed` | Insert into `rejected_leads` / `failures`, map automatically, continue on error | A logging problem can't break the reply |
| `worth-a-draft`, `create-draft`, `draft-ok` | Start the agent for scores of 50 or more. See [phase 8](phase-8-integration.md) | Runs after the caller has the answer |
| Slack nodes | Post to the channel, continue on error | No personal data, only IDs, codes and scores |

## Daily digest workflow

| Node | Key settings | Why |
| --- | --- | --- |
| `every-morning-9` | Schedule, daily, hour 9 | Starts the workflow |
| `read-digest` | Execute query `SELECT * FROM daily_digest`, on error: continue using error output | One row holds everything |
| `format-digest` | Code node that builds the message and escapes user text | Keeps the message readable and safe |
| `slack-digest` | Posts `{{ $json.text }}` | The morning message |
| `slack-digest-failed` | Posts a short warning | Silence would look like "no leads" |
