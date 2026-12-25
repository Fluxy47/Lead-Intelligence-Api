# Setup on the laptop: Slack and n8n

The workflow is already built: `n8n/lead-intake.json`. You import it and connect your accounts.

It was run in n8n 2.39.10 against the real API and Postgres, covering a scored lead, LLM outage, LLM timeout, both rejections, a wrong secret and a stopped API. In that run Groq and Slack were stand-ins, so those two are what you are checking here.

## 1. Get the code and the API running

```powershell
git pull
```

Follow steps 1 to 4 of [setup-pc.md](setup-pc.md) on the laptop. It has its own database and its own `.env` files. If the laptop still has those files and the database from phase 2, the script keeps them.

Then start n8n:

```powershell
docker compose up -d
```

Start the API so n8n's container can reach it:

```powershell
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

If Windows Firewall asks, allow private networks.

## 2. Slack

Skip this if your phase 2 Slack credential still works in n8n.

1. Open https://api.slack.com/apps, click **Create New App**, then **From scratch**. Name it `Lead Alerts` and pick your workspace.
2. Open **OAuth & Permissions**. Under **Bot Token Scopes** add `chat:write`. This lets the bot post and nothing else.
3. Click **Install to Workspace** and allow it.
4. Copy the **Bot User OAuth Token**. It starts with `xoxb-`.
5. In Slack, open your alerts channel and type `/invite @Lead Alerts`. A bot can't post to a channel it hasn't joined.
6. Click the channel name. The channel ID is at the bottom and starts with `C`.

## 3. Import the workflow

1. Open http://localhost:5678.
2. Open your old `lead-intake` workflow and unpublish (deactivate) it. Two live workflows can't share the webhook path `lead`.
3. Create a new workflow. In the menu at the top right choose **Import from file** and pick `n8n/lead-intake.json`.

## 4. Connect credentials

If your `.env` is from phase 2 and lacks `WEBHOOK_SECRET` or `N8N_LOGGER_PASSWORD`, keep using the credentials already saved in n8n.

If this is the same n8n you used in phase 2, they may already be connected. Otherwise open each node and create them:

| Credential | Nodes | Values |
| --- | --- | --- |
| Header Auth | `Webhook` | Name `X-Webhook-Secret`, value: `WEBHOOK_SECRET` from `.env` |
| Postgres | `insert-rejected`, `insert-failed` | Host `leads_postgres`, port `5432`, database `lead_intelligence`, user `n8n_logger`, password: `N8N_LOGGER_PASSWORD` from `.env`, SSL off |
| Slack (access token) | `Slack-Accepted`, `slack-rejected`, `slack-failed` | The `xoxb-` token |

The Postgres host is the container's name, not `localhost`. Inside a container, `localhost` means that container.

If you use a different channel, change the channel ID in all three Slack nodes.

Save, then publish (activate) the workflow.

## 5. Test

Use `curl.exe`, because plain `curl` can mean something else in PowerShell. Replace `SECRET`.

```powershell
curl.exe -i -X POST http://localhost:5678/webhook/lead -H "Content-Type: application/json" -H "X-Webhook-Secret: SECRET" --data-binary "@tests/fixtures/lead.json"
```

| Test | How | Expect |
| --- | --- | --- |
| Good lead | Command above | `201`, a score, Slack "Lead accepted" |
| Throwaway email | Use `lead_disposable.json` | `400`, a `rejected_leads` row, Slack "Lead rejected" |
| Malformed | Use `lead-invalid.json` | `422`, a `rejected_leads` row, Slack "Lead rejected" |
| Wrong secret | Change `SECRET` | `403`, nothing saved |
| LLM down | Wrong `GROQ_API_KEY`, restart the API | `201` without a score, Slack "not scored" |
| API down | Stop the API | `502`, a `failures` row, Slack "Upstream failure" |

Take screenshots of the workflow and the Slack messages. You will use them in the case study.

## How the nodes connect

```mermaid
flowchart LR
  W[Webhook] --> H[HTTP Request]
  H -->|response| S{Switch}
  H -->|no response| RF[respond-failed]
  H -->|no response| PF[prep-failed]
  S -->|accepted| RA[respond-accepted]
  S -->|accepted| SA[Slack-Accepted]
  S -->|rejected| RR[respond-rejected]
  S -->|rejected| PR[prep-rejected]
  PR --> IR[insert-rejected]
  PR --> SR[slack-rejected]
  S -->|fallback| RF
  S -->|fallback| PF
  PF --> IF[insert-failed]
  PF --> SF[slack-failed]
```

## What each node does

You only need this to understand the workflow or fix a node. The import sets it all.

| Node | Key settings | Why |
| --- | --- | --- |
| `Webhook` | POST, path `lead`, Header Auth, respond using a Respond to Webhook node | Only callers with the secret get in |
| `HTTP Request` | POST to `http://host.docker.internal:8000/lead`, header `X-Request-ID` = `{{ $execution.id }}`, full response on, never error on, timeout `30000`, on error: continue using error output | A 400 arrives as data to route on instead of crashing. `host.docker.internal` is the laptop as seen from a container |
| `Switch` | accepted: status 200 to 299. rejected: 400 or 422. fallback output on | Three outcomes, three paths |
| `respond-accepted`, `respond-rejected` | Return the API's own body and status | The caller sees the real answer |
| `respond-failed` | Status `502`, generic message | Internals aren't exposed |
| `prep-rejected`, `prep-failed` | Code nodes that build the row to insert | Column names must match the table |
| `insert-rejected`, `insert-failed` | Insert into `rejected_leads` / `failures`, map automatically, continue on error | A logging problem can't break the reply |
| Slack nodes | Post to the channel, continue on error | No personal data, only IDs, codes and scores |
