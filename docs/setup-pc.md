# Setup on the PC (no Docker, no n8n)

This PC can't run Docker because virtualization is off. Nothing here needs it.

- **Postgres** runs as a normal program, downloaded from conda-forge on first use. It is version 16 with pgvector, the same major version as the Docker setup.
- **n8n** is skipped. It only passes requests along, so here you call the API directly.

## 1. Get a Groq API key

Groq runs the LLM. The key identifies your account.

1. Open https://console.groq.com and sign in.
2. Open **API Keys** and click **Create API Key**. Name it `lead-intelligence`.
3. Copy the key now. It starts with `gsk_` and is shown only once.

Never commit the key or paste it into a chat. If it leaks, delete it on the same page and make a new one.

## 2. Run one command

In PowerShell:

```powershell
cd "D:\ali\ML\Lead Intelligence Api"
& "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe" scripts\bootstrap.py
```

It asks for the Groq key once. Nothing shows while you paste it, so paste **once** and press Enter. The script then says how many characters it got and checks the key with Groq. You can run the command again at any time.

| Step | What it does | Why |
| --- | --- | --- |
| Create `.venv` | A private Python environment for this project | A venv only works for the Windows account that made it, so never copy one |
| Install packages | Everything in `requirements.txt` | The same versions on every machine |
| Set up the database | Creates `.env`, `.env.admin`, `.env.postgres`, then the tables, users and test database | The `.env` files hold secrets, so they are never in git and each machine makes its own |
| Check phases 1 to 3 | Runs the tests, then sends real leads through Groq and Postgres | Proves it works, including when the LLM fails |

Expect `10 of 10 checks passed`.

The two checks that compare scores depend on the model's judgement. If only one of those fails, read the printed reason before changing any code.

### Everyday commands

| Task | Command |
| --- | --- |
| Start the database (after a restart) | `.venv\Scripts\python -m scripts.local_db start` |
| Stop it | `.venv\Scripts\python -m scripts.local_db stop` |
| Run a query | `.venv\Scripts\python -m scripts.local_db sql "SELECT * FROM lead_analyses"` |
| Change the Groq key | `.venv\Scripts\python -m scripts.groq_key` |
| Load the documents (open Ollama first) | `.venv\Scripts\python -m scripts.ingest_docs` |
| Ask the assistant | `.venv\Scripts\python -m scripts.ask "your question"` |
| Measure the assistant | `.venv\Scripts\python -m scripts.evaluate search`, then `scripts.evaluate answers "what changed"` |
| Review drafts | `.venv\Scripts\python -m uvicorn app.main:app`, then open http://127.0.0.1:8000/review |
| Run the checks again | `.venv\Scripts\python -m scripts.verify_phase3`, then the same with `4`, `5` and `7` |
| Update the database after new code | `.venv\Scripts\python -m scripts.setup_local` |

The data is in `%LOCALAPPDATA%\lead-intelligence`, outside the project folder.

## 3. Try it yourself

```powershell
.venv\Scripts\python -m uvicorn app.main:app --reload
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
.venv\Scripts\python -m scripts.local_db sql "SELECT lead_score, intent, status, error_type, prompt_tokens, latency_ms FROM lead_analyses ORDER BY id DESC LIMIT 10"
```

## Why not the pip version of Postgres?

The first version of this setup used a pip package. Postgres itself ran, but its pgvector crashed with code `0xC000001D`, which means "illegal instruction". That build only works on processors with newer instructions such as AVX2. The conda-forge build checks the processor first and uses only what it supports.

Remember this one for client work: "works on my machine" can come down to the processor.

## Problems

| You see | Cause |
| --- | --- |
| `Postgres isn't reachable` | You restarted the PC. Run `.venv\Scripts\python -m scripts.local_db start` |
| `Ollama isn't answering` | Open the Ollama app from the Start menu and run the command again |
| `Another program is using port 5432` | Another Postgres is running. Close it, then run the command again |
| `Missing required environment variable` | That line is empty in `.env` |
| `password authentication failed` | The password in the URL doesn't match the database user |
| `permission denied for table lead_analyses` | Run `.venv\Scripts\python -m scripts.setup_local` again |
| `relation "lead_analyses" does not exist` | Run `.venv\Scripts\python -m scripts.setup_local` again |
| `analysis_status: failed` | Look at `error_type` in `lead_analyses`. `LLMAuthError` means a bad key (run `.venv\Scripts\python -m scripts.groq_key`), `LLMRateLimitError` means you hit Groq's limit |
