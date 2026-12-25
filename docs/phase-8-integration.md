# Phase 8: Everything connected

## The full chain

```mermaid
flowchart TD
  F[Website form] --> N[n8n webhook]
  N --> A[API: check and save the lead]
  A --> S[LLM scores it]
  S --> K[Slack: lead accepted, with the score]
  S --> Q{Score 50 or more?}
  Q -->|no| E[Done. The lead is in the database]
  Q -->|yes| G[Agent researches the documents and writes a draft]
  G --> R[Slack: draft ready for review]
  R --> P[A person opens /review]
  P --> D[Approved or rejected]
  T[Every morning at 9] --> I[Slack: daily digest]
```

The person who filled in the form doesn't wait for the agent. n8n answers as soon as the lead is saved and scored. The draft is written afterwards.

## What changed

Five nodes were added to `n8n/lead-intake.json`:

| Node | Key settings | Why |
| --- | --- | --- |
| `worth-a-draft` | IF: score is 50 or more, and the action isn't `discard` | Don't spend tokens on weak leads |
| `create-draft` | POST to `/leads/{lead_id}/draft`, timeout 240 s, never error on, continue using error output | The agent makes several LLM calls, so it needs longer |
| `draft-ok` | IF: status is 201 | Separates success from failure |
| `slack-draft-ready` | Draft ID, number of warnings, link to `/review` | No personal data in Slack |
| `slack-draft-failed` | Lead ID and the error code | A person can write to the lead by hand |

## What happens when something breaks

| Broken | Result |
| --- | --- |
| Groq, while scoring | Lead saved without a score. No draft. The digest counts it, and `rescore_failed` fixes it |
| Groq or Ollama, while drafting | Lead and score saved. Slack: "Draft could not be written" |
| Slack | Everything is still saved |
| The API | Caller gets `502`, a row in `failures`, Slack: "Upstream failure" |
| Postgres | Caller gets `502`, Slack is the only record |

## What was tested, and how

The complete chain ran in real n8n 2.39.10 with the real API and Postgres: a good lead up to the draft, a rejected lead, and a failing agent. Groq, Ollama and Slack were stand-ins in that run. Real Groq and Ollama are checked by `verify_phase7`. Real Slack is step 7 of the [laptop checklist](setup-laptop-n8n.md).

## Questions

1. **Why does n8n start the agent, and not the API itself?** The form gets its answer first, and the condition can be changed in n8n without new code.
2. **Where would this break first with 1,000 leads an hour?** At the LLM's rate limit. I would put drafts into a queue and work through them at a fixed speed.
3. **What would a client need before going live?** Logins, HTTPS, a hosted server, a paid LLM plan, scheduled backups off the machine, a rule for deleting personal data, and an agreement about sending data to the LLM provider.
