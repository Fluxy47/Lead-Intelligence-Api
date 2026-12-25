# Setup on the PC (no n8n)

You can build and test phases 3 to 7 here. n8n only passes requests along, so you call the API directly.

Run everything in PowerShell from the project folder.

## 1. Python environment

```powershell
py -m venv .venv
Set-ExecutionPolicy -Scope Process Bypass
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

A virtual environment only works on the machine and Windows account that made it. Never copy one. Make a new one.

`Set-ExecutionPolicy` lets this one PowerShell window run the activate script. It resets when you close the window.

## 2. Groq API key

Groq runs the LLM. The key identifies your account.

1. Open https://console.groq.com and sign in.
2. Open **API Keys** and click **Create API Key**. Name it `lead-intelligence`.
3. Copy the key now. It starts with `gsk_` and is shown only once.
4. Check your limits at https://console.groq.com/settings/limits.

Never commit the key or paste it into a chat. If it leaks, delete it on the same page and make a new one.

## 3. Set everything up

Open Docker Desktop and wait until it says it is running. Then:

```powershell
python -m scripts.setup_local
```

It asks for the Groq key (nothing shows while you paste) and then:

1. Creates `.env`, `.env.admin` and `.env.postgres` with new random passwords. These files are not in git because they hold secrets.
2. Starts Postgres only, not n8n.
3. Creates the tables, the two limited users and the test database.

You can run it again safely. It keeps settings files that already exist.

| File | Holds | Used by |
| --- | --- | --- |
| `.env` | Groq key and the `lead_api` password | The running API |
| `.env.admin` | The admin password | Migrations and tests only |
| `.env.postgres` | The admin password | The Postgres container, on first start |

## 4. Verify phases 1 to 3

```powershell
python -m scripts.verify_phase3
```

It runs the automated tests, then sends real leads through the real database and real Groq. It also breaks the LLM on purpose and checks the lead survives. Expect `10 of 10 checks passed`.

The two checks that compare scores depend on the model's judgement. If only one of those fails, read the printed reason before changing any code.

## 5. Try it yourself

```powershell
python -m uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs, choose **POST /lead**, then **Try it out**, and send:

```json
{
  "name": "Ali",
  "email": "ali@example.com",
  "company": "Acme Retail",
  "message": "We need a CRM for 50 people. Budget is 8k and we want to start next month."
}
```

Expect `201` with `"analysis_status": "succeeded"`. Then change the message and see how the score moves.

Look at what was stored:

```powershell
docker exec leads_postgres psql -U lead_admin -d lead_intelligence -c "SELECT lead_score, intent, status, error_type, prompt_tokens, latency_ms FROM lead_analyses ORDER BY id DESC LIMIT 10"
```

## Problems

| You see | Cause |
| --- | --- |
| `py` is not recognized | Install Python from https://www.python.org/downloads and open a new PowerShell |
| Port 5432 is already in use | Another Postgres is running on this PC. Stop it, then run the setup script again |
| `Missing required environment variable` | That line is empty in `.env` |
| `password authentication failed` | The password in the URL doesn't match the database user |
| `permission denied for table lead_analyses` | Run `python -m scripts.setup_local` again |
| `relation "lead_analyses" does not exist` | Run `python -m scripts.setup_local` again |
| `analysis_status: failed` | Look at `error_type` in `lead_analyses`. `LLMAuthError` means a bad key, `LLMRateLimitError` means you hit Groq's limit |
