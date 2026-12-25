# Project docs

**New here, or back after a break?** Read in this order: [concepts](concepts.md), then [code guide](code-guide.md), then the phase reports.

Read the phase reports in order. Each one ends with exercises and questions. If you can answer the questions without looking, you own that phase.

| Doc | What it covers |
| --- | --- |
| [phase-1-api.md](phase-1-api.md) | The FastAPI service: validation, business rules, errors, logging |
| [phase-2-n8n-postgres.md](phase-2-n8n-postgres.md) | The n8n workflow, Postgres, roles, migrations, failure handling |
| [phase-3-llm.md](phase-3-llm.md) | LLM scoring: prompt, validated output, retries, storage |
| [phase-4-database.md](phase-4-database.md) | Daily digest, indexes, backup and restore, pgvector |
| [phase-5-rag.md](phase-5-rag.md) | The assistant that answers from documents: embeddings, hybrid search, citations |
| [phase-6-evaluation.md](phase-6-evaluation.md) | Test questions, pass rate, finding out why an answer is wrong |
| [phase-7-agent.md](phase-7-agent.md) | The agent that drafts replies and stops for human approval |
| [phase-8-integration.md](phase-8-integration.md) | How all parts work together, and what happens when one breaks |
| [case-studies/1-lead-pipeline.md](case-studies/1-lead-pipeline.md) | Case study: from enquiry to approved reply |
| [case-studies/2-measured-assistant.md](case-studies/2-measured-assistant.md) | Case study: measuring and fixing the assistant |
| [concepts.md](concepts.md) | **Every idea you need to own this project**, in plain words, with sentences for clients |
| [code-guide.md](code-guide.md) | **How everything works, step by step**, and what every file and function does |
| [ISSUES.md](ISSUES.md) | **Issue register:** what is weak or missing, what was fixed, and where to look when something breaks |
| [github-actions/README.md](github-actions/README.md) | What `tests.yml` does, and how to switch it on |
| [setup-pc.md](setup-pc.md) | Groq key, database and running the API (no n8n needed) |
| [setup-laptop-n8n.md](setup-laptop-n8n.md) | **Laptop guide.** From `git pull` to a running project: checklist, daily start, and fixes for common errors |

## Progress

| Phase | Status |
| --- | --- |
| 1. API | Done |
| 2. n8n + Postgres | Done |
| 3. LLM scoring | Done. Checked with real Groq. The new workflow still needs importing on the laptop |
| 4. Database depth | Done. Checked on the PC. The digest still needs a real Slack check on the laptop |
| 5. RAG assistant | Done. Checked on the PC with the real models |
| 6. RAG evaluation | Done. 18/20 at first, 20/20 after one fix |
| 7. Sales agent with approval | Done. Checked with real Groq |
| 8. Integration | Code done. Needs the laptop for real n8n and Slack |
| 9. Case studies and resume | Done, except the demo video and the laptop screenshots |
