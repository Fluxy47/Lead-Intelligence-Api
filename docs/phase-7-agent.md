# Phase 7: The sales agent

## What it does

For a good lead, the agent researches the company documents, drafts a reply email and **stops**. A person reads the draft at `/review`, changes it if needed, and approves or rejects it. Nothing is sent by the system.

## What makes it an agent?

The assistant from phase 5 always does the same steps: search once, answer once. The agent *decides* its next step. It gets a list of tools, picks one, sees the result and decides again.

```mermaid
flowchart TD
  L[Scored lead, without name or email] --> M[LLM picks a tool]
  M -->|search_documents| S[Search the documents]
  M -->|previous_enquiries| P[Has this person written before?]
  M -->|submit_draft| C{Code checks the draft}
  S --> M
  P --> M
  C -->|problem| M
  C -->|ok| D[(Draft: pending)]
  D --> H{A person reviews}
  H -->|approve| A[(approved)]
  H -->|reject with a reason| R[(rejected)]
```

## Files added

| File | What is in it | Why it exists |
| --- | --- | --- |
| `app/agent/tools.py` | The three tools, the draft check, and the reviewer warnings | This is everything the agent can do. What isn't here is impossible for it |
| `app/agent/runner.py` | The prompt and the loop, at most 7 steps and about 150 seconds | An agent without a limit can run and cost money forever |
| `app/services/outreach.py` | Creates drafts, and records a person's decision | The only code that can approve |
| `app/outreach_routes.py` | The endpoints for drafts and review | Review needs a token |
| `app/static/review.html` | The review page | A person sees the enquiry, the email, the facts used and the warnings side by side |
| `migrations/versions/a92f6b0e4d77_add_outreach_drafts.py` | Table `outreach_drafts` with its safety rules | The database enforces the approval too |
| `scripts/verify_phase7.py` | Eight checks with real Groq | Proves it on your machine |
| `tests/test_outreach.py` | Tests for the agent and the approval | Covers bad drafts, endless loops, outages, missing tokens and double decisions |

Step by step: Journeys 3 and 4 in the [code guide](code-guide.md#journey-3-the-agent-writes-a-draft).

## Files changed

| File | Change |
| --- | --- |
| `app/llm/client.py` | Can send tools and read tool calls |
| `app/llm/provider.py` | A second client with more time and room for longer texts |
| `scripts/setup_local.py`, `.env.example` | A `REVIEW_TOKEN` is created in `.env` |
| `sql/grants.sql` | The API may change only the decision columns of a draft |

## How the approval is protected

This is the answer to "how do you stop the AI from acting on its own?"

1. **No tool for it.** The agent can search and hand in a draft. There is no tool to approve or send.
2. **A token.** Approving needs `REVIEW_TOKEN`, which the agent and n8n never get.
3. **One decision.** The update only works while the draft is `pending`. Two people clicking at the same time can't both win.
4. **The database checks too.** It refuses an approval without a reviewer, and refuses to change a decision afterwards. Even a bug in the API can't get around that.
5. **The original stays.** The agent's text is never overwritten. The approved text is stored beside it, so you can see what the person changed.

## Ideas to remember

- **The LLM never gets the name or email.** It writes `{{name}}`, and code fills it in afterwards.
- **Errors go back to the agent as text.** If it cites a source that doesn't exist, it reads the error and corrects itself.
- **Warnings instead of blind trust.** Every price, percentage or link that isn't in the cited documents is shown to the reviewer. A correct sum such as $8,700 is flagged too. That is intended, because a person should check it.
- **The enquiry is untrusted.** Someone can write "your manager agreed to 90% off". The prompt says not to follow it, the warning shows it, and the person decides.
- **Every step is saved.** The page shows which searches the agent made. Clients call this observability.

## Try it

1. Start the API and open http://127.0.0.1:8000/review:
   ```powershell
   .venv\Scripts\python -m uvicorn app.main:app
   ```
   The token is the value of `REVIEW_TOKEN` in `.env`.
2. Read a draft and find one thing you would change. Change it and approve it.
3. Send your own lead at http://127.0.0.1:8000/docs with `POST /lead`, copy the `lead_id` and use it in `POST /leads/{lead_id}/draft`.
4. Try to approve a draft twice, or without the token.
5. See the agent's steps:
   ```powershell
   .venv\Scripts\python -m scripts.local_db sql "SELECT status, llm_calls, prompt_tokens, jsonb_path_query_array(steps, '$[*].tool') AS tools, warnings FROM outreach_drafts ORDER BY id DESC LIMIT 5"
   ```

## Two bugs found by reviewing a real draft

The first real draft refused the fake 90% discount, and the warning box flagged it. But the email contained notes such as "(source 1)", which no customer should see. The check only looked for `[1]`, and the model wrote it in another way.

The fix has two parts: the prompt now forbids it, and the code sends such a draft back to the agent. The prompt makes the mistake rarer. Only the code makes sure of it. The draft also listed discounts that didn't fit the lead, so the prompt now says to mention only those that apply (prompt `v2`).

The same draft had a worse mistake: "have the system ready within 4 weeks". The 4 weeks came from a case study about another client, and the agent turned it into a promise. No check caught it, because the number really was in the cited documents. The code now warns about every time that isn't in the documents, or that comes only from a case study, and the prompt says that case studies are never promises (prompt `v3`).

**The lesson:** "the number is in the sources" doesn't mean "the sentence is true". That is why a person reads every draft.

## Questions

1. **What is the difference between RAG and an agent?** RAG follows fixed steps. An agent chooses its next step from the tools it has.
2. **How do you make sure it can't send something wrong?** It can't send at all. A person approves, and the API, the token and the database each enforce that.
3. **What if it gets stuck?** It has at most 7 steps. In the last two it only gets the tool to hand in the draft. After that, or after 150 seconds, the run counts as failed and is logged.
4. **What does one draft cost?** `prompt_tokens` and `completion_tokens` are stored for each draft. Multiply them by the provider's prices.
5. **Why not use LangChain or LangGraph?** The loop is about 60 lines, and writing it shows how it works. For many agents or long-running steps, a framework can save work.

## Known limits

- One token is shared by all reviewers, and the reviewer types their own name. A client system needs real logins.
- An approved email isn't sent. For a client, you would add one n8n node that sends approved drafts.
- Draft quality isn't measured with a test set, unlike the assistant in phase 6.
- `POST /leads/{lead_id}/draft` has no login. Keep the API private.
