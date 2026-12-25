# Issue register

Everything known to be weak, missing or broken. Check it before you promise something to a client, and look here for ideas when you want to practise.

**How to use it**

- Found a problem? Add it under **Open** with the next number, even if you can't fix it now.
- Fixed it? Move it to **Fixed** with the cause and what you changed. Never delete a line. This list is proof of how you work.
- **Severity:** High means don't go live with it. Medium means it will hurt at some point. Low means it is good to know.
- **Practice** marks good first tasks.

## Open

### High: needed before a real company uses it

| # | Problem | What can happen | Idea |
| --- | --- | --- | --- |
| 1 | `/lead`, `/ask` and `/leads/{id}/draft` have no login | Anyone who reaches the API can use up your Groq limit or read company documents | An API key checked in a dependency, like `require_reviewer` |
| 2 | Lead messages go to Groq as they are | Name and email fields aren't sent, but people sign their messages or write a phone number in them | Replace emails and phone numbers in the text before sending |
| 3 | No rule for deleting personal data | Leads, questions and drafts stay forever | A script that deletes or anonymizes data older than X days |
| 4 | Reviewers share one token and type their own name | You can't prove who approved something | Real user accounts |
| 5 | Backups are started by hand, aren't encrypted, and stay on the same machine | A broken disk loses the data and the backup | A schedule, encryption and a second location |
| 6 | It isn't hosted, and there is no HTTPS | It only works while your computer runs | A small server with a reverse proxy |

### Medium: will hurt at some point

| # | Problem | What can happen | Idea |
| --- | --- | --- | --- |
| 7 | The same lead sent twice is saved twice | Two alerts, two drafts, and wrong numbers in the digest | Refuse the same email and message within a few minutes. **Practice** |
| 8 | Leads scored later by `rescore_failed` get no draft | A good lead that arrived during an outage is easy to miss | Call the draft endpoint after a successful rescore. **Practice** |
| 9 | A failed draft isn't tried again | A person has to notice the Slack message | A command like `rescore_failed`, for drafts |
| 10 | The caller waits while the LLM scores | Slow at high volume. At the free Groq limits, a few leads per minute is the maximum | A queue in the background |
| 11 | Lead scores were never compared with human judgement | Nobody knows whether 85 is right | Have a person score 30 leads and compare. **Practice** |
| 12 | The agent's emails have no test set | A prompt change can make them worse without anyone noticing | 10 fixed leads with rules to check, like phase 6 |
| 13 | The assistant's test set is small: 20 questions, 8 short documents | 20/20 isn't proof for other documents | Questions from real users |
| 14 | The warnings only find digits and known units | "four weeks", "8k" or "half price" aren't flagged | More patterns, or a second LLM as a checker |
| 15 | A sentence can be wrong although its source exists | A cited source doesn't have to support the sentence | Run the judge from phase 6 on every draft |
| 16 | Prompt injection is reduced, not solved | A clever enquiry can influence the text of a draft | Keep the human approval, always |
| 17 | Postgres writes refused rows into its own log | That log can contain personal data | Limit the detail in the Postgres log settings |

### Low: good to know

| # | Problem | Note |
| --- | --- | --- |
| 18 | Approved emails aren't sent | On purpose. One n8n node would do it |
| 19 | The company name is fixed in the agent's prompt | Move it to a setting before using it for a client. **Practice** |
| 20 | Only markdown documents | PDF and Word need text extraction first |
| 21 | `/ask` has no memory of the last question | Each question stands alone |
| 22 | Keyword and hybrid search aren't used by the app any more | Kept for comparisons in `scripts.evaluate search` |
| 23 | The Slack channel ID is in the workflow files, which are public | Not a password, but every client needs a different one |
| 24 | On the PC, Postgres takes about 350 MB on drive C | It is in `%LOCALAPPDATA%\lead-intelligence` |
| 25 | The PC's Postgres doesn't start by itself after a restart | `.venv\Scripts\python -m scripts.local_db start` |
| 26 | The new n8n workflows haven't run with real Slack yet | Steps 6 to 8 of the [laptop guide](setup-laptop-n8n.md) |

## Fixed

| # | Problem | Cause | Fix | Lesson |
| --- | --- | --- | --- | --- |
| F1 | The LLM code crashed on a fresh install | `httpx` was used but missing from `requirements.txt` | Added it | Test in a clean environment |
| F2 | n8n could report a failure for a lead that was saved | n8n waited 10 s, scoring could take longer | API limit about 23 s, n8n 30 s | Timeouts must nest |
| F3 | Groq refused every request | The key was pasted about nine times, because the hidden prompt gave no feedback | The script counts characters, cleans the key and tests it with Groq before saving | Check input where it is entered |
| F4 | Postgres crashed when loading pgvector | That build needed processor instructions the PC doesn't have (`0xC000001D`) | Another build, from conda-forge | "Works on my machine" can depend on the processor |
| F5 | The setup needed Docker, which can't run on the PC | Virtualization is off | Postgres runs as a normal program | Ask about the environment first |
| F6 | "Can I get my money back" wasn't answered | Keyword search pushed the right section out of the top five | Search by meaning only: 18/20 to 20/20 | Measure common advice before following it |
| F7 | A held-out question became visible | The search report printed its name | The report hides those names | Even the measuring tool needs checking |
| F8 | A draft contained "(source 1)" | The check only knew `[1]` | The check knows more forms, and the draft goes back to the agent | A prompt makes it rarer, code makes sure |
| F9 | A draft promised a finish in 4 weeks | A case study's project time was turned into a promise | A warning for such times, and a prompt rule | "The number is in the source" isn't "the sentence is true" |
| F10 | Email addresses were written to the log | Old log lines from phase 1 | Only IDs and domains are logged, and a test checks it | Look for personal data in logs too |
| F11 | The agent could run longer than n8n waits | There was a step limit, but no time limit | It stops starting new steps after 150 s | Every loop needs a limit in steps **and** time |
| F12 | The Groq key wasn't saved in an old `.env` | The script could only replace a line, not add one | It adds the line | Test the upgrade, not only the fresh install |

## Where to look when something breaks

| You see | Look here first |
| --- | --- |
| No Slack message at all | n8n, **Executions**: did the workflow run, and which node is red? |
| "not scored" in Slack | `SELECT error_type, attempts FROM lead_analyses ORDER BY id DESC LIMIT 5` |
| "Draft could not be written" | `SELECT error_type, steps FROM outreach_drafts WHERE status = 'failed' ORDER BY id DESC LIMIT 5` |
| A wrong answer from the assistant | `scripts.ask` shows the passages. Is the right one missing, or was it ignored? |
| `502` from n8n | Is the API running? Then `SELECT * FROM failures ORDER BY id DESC LIMIT 5` |
| `500` from the API | The API window. Search for the request ID |

Run queries with `.venv\Scripts\python -m scripts.local_db sql "..."`.

| `error_type` | Meaning | What to do |
| --- | --- | --- |
| `LLMAuthError` | Groq refused the key | `python -m scripts.groq_key` |
| `LLMRateLimitError` | Too many requests or tokens | Wait a minute, or until tomorrow |
| `LLMTimeoutError`, `LLMServerError`, `LLMConnectionError` | Groq or your internet connection | Try later, then `rescore_failed` |
| `LLMRequestError` | Groq didn't accept the request | Often a retired model. Check `GROQ_MODEL` |
| `LLMInvalidOutputError` | Three answers in a row didn't fit the format | Look at the prompt, or try again |
| `EmbeddingError` | Ollama isn't running, or the model is missing | Open Ollama, then `ingest_docs` |
| `StepLimitReached`, `TimeLimitReached` | The agent didn't finish | Look at `steps` to see where it got stuck |
