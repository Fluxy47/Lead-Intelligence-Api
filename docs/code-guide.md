# Code guide

How the whole project works, from the outside in. Read the journeys first, with the code open beside you. Use the reference when you want to know what one file or function does.

- [The big picture](#the-big-picture)
- [Journey 1: a lead arrives](#journey-1-a-lead-arrives)
- [Journey 2: a question to the assistant](#journey-2-a-question-to-the-assistant)
- [Journey 3: the agent writes a draft](#journey-3-the-agent-writes-a-draft)
- [Journey 4: a person decides](#journey-4-a-person-decides)
- [Journey 5: loading documents](#journey-5-loading-documents)
- [Journey 6: setting up a machine](#journey-6-setting-up-a-machine)
- [The database](#the-database)
- [Settings](#settings)
- [How the tests work](#how-the-tests-work)
- [How to add something](#how-to-add-something)
- [Reference: every file and function](#reference-every-file-and-function)

## The big picture

```mermaid
flowchart LR
  W[Website form] --> N[n8n]
  N --> API[FastAPI app]
  API --> DB[(PostgreSQL + pgvector)]
  API --> G[Groq: LLM]
  API --> O[Ollama: embeddings]
  N --> SL[Slack]
  P[Person] --> R["/review page"]
  R --> API
```

| Folder | Holds | Phase |
| --- | --- | --- |
| `app/` | The program that runs | all |
| `app/llm/` | Everything about talking to Groq, and scoring a lead | 3 |
| `app/knowledge/` | Documents, search and answers | 5 |
| `app/agent/` | The sales agent | 7 |
| `app/services/` | The steps of each task, one file per task | all |
| `app/db/` | Tables and the connection | 2 |
| `migrations/`, `sql/` | Changes to the database, users and rights | 2 to 7 |
| `n8n/` | The two workflows | 2, 4, 8 |
| `knowledge/` | The invented company's documents | 5 |
| `evaluation/` | Test questions, grading, results | 6 |
| `scripts/` | Commands for you: set up, check, load, ask, back up | 3 to 7 |
| `tests/` | Automated tests | all |

**One rule holds everywhere:** routes call services, services call the LLM, search and database code. Never the other way round.

## Journey 1: a lead arrives

Files: `n8n/lead-intake.json`, `app/routes.py`, `app/services/leads.py`, `app/services/analysis.py`, `app/llm/`

1. The form calls the n8n **webhook** with a secret in the header. A wrong secret gets `403`, and nothing else happens.
2. n8n sends the data to `POST /lead` and adds `X-Request-ID`.
3. `RequestIDMiddleware` picks up that ID, so it appears in every log line.
4. FastAPI checks the data against `LeadRequest`. Something wrong? `validation_error_handler` answers `422`, and our code never runs.
5. FastAPI hands the route a database session and the LLM client. This is dependency injection.
6. `leads.create_lead` applies the rules. A throwaway address raises `DisposableEmailError`, and `app_error_handler` turns that into `400`.
7. **The lead is saved and committed.** From here on it can't be lost.
8. `analysis.analyze_and_store` starts the scoring:
   - `build_messages` puts our rules in the system message, and the company and message in tags in the user message. Name and email aren't included
   - `LLMClient.complete` sends it. Any failure becomes a named error, such as `LLMTimeoutError`
   - `LeadAnalysis` checks the answer: score from 0 to 100, known intent, known action
   - `run_with_retry` tries again if that makes sense: after a wait for temporary errors, or at once with an explanation for an invalid answer
9. Success or failure, a row goes into `lead_analyses`.
10. The route answers `201` with the lead and the score, or with `analysis_status: "failed"`.
11. n8n's **Switch** sorts by status code: accepted, rejected or failed. The caller gets the answer, and Slack and the log tables are filled at the same time.

**Try to find:** which line makes sure that an LLM outage can't lose a lead? (Step 7. `session.commit()` in `create_lead` comes before `analyze_and_store`.)

## Journey 2: a question to the assistant

Files: `app/routes.py`, `app/services/assistant.py`, `app/knowledge/`

1. `POST /ask` receives a question of 3 to 500 characters.
2. `OllamaEmbedder.embed_query` turns it into 768 numbers. It adds `search_query:` in front, because this model was trained to tell questions and documents apart.
3. `search` asks Postgres for the 5 sections with the most similar numbers.
4. The session is committed, so no database connection is held while the LLM thinks.
5. `answerer.build_messages` numbers the sections as sources 1 to 5.
6. The LLM answers with `answered` and `answer`.
7. `answer_question` checks it: valid JSON, at least one citation, and only source numbers that exist. If not, `run_with_retry` asks again and shows the mistake.
8. If `answered` is false, a fixed sentence replaces whatever the model wrote.
9. The question, answer, sources, tokens and time go into `assistant_answers`.

## Journey 3: the agent writes a draft

Files: `app/outreach_routes.py`, `app/services/outreach.py`, `app/agent/`

1. n8n calls `POST /leads/{lead_id}/draft` if the score is 50 or more.
2. `create_draft` refuses if the lead is unknown (`404`), isn't scored or was marked as `discard` (`409`), or already has an open draft (`409`).
3. `run_agent` starts the loop. The model sees the company, message, intent and recommended action, but not the name or email.
4. In each round the model picks one tool:
   - `search_documents` returns numbered passages. `Toolbox` remembers them all
   - `previous_enquiries` says only how often this address wrote before
   - `submit_draft` hands in subject, text and source numbers
5. `Toolbox._submit` checks the draft: does it start with `Hi {{name}},`? Are there no source notes in the text? Do the sources exist? A mistake goes back to the model as text, and it tries again.
6. After 5 rounds only `submit_draft` is offered. After 7 rounds or 150 seconds the run ends as failed.
7. `find_warnings` compares prices, percentages, times and links with the cited passages.
8. Code replaces `{{name}}` with the real name, and the draft is saved as `pending`. If two requests come at the same moment, a unique index lets only one through.

## Journey 4: a person decides

Files: `app/static/review.html`, `app/outreach_routes.py`, `app/services/outreach.py`

1. `/review` serves an empty page. Without the token it shows no data.
2. With the token, it loads `GET /drafts`. `require_reviewer` compares the token in a way that doesn't reveal by timing how much of it was right.
3. The person edits, approves or rejects. A rejection needs a reason.
4. `review` runs one UPDATE with the condition "only if still pending". If nothing changed, someone else was faster, and the answer is `409`.
5. The database checks again: a decision needs a reviewer, an approval needs a final text, and a decided draft can't be changed.
6. The agent's original text stays in `subject` and `body`. The approved text is in `final_subject` and `final_body`.

## Journey 5: loading documents

Files: `scripts/ingest_docs.py`, `app/knowledge/ingest.py`, `app/knowledge/chunking.py`

1. `ensure_model` checks that Ollama runs, and downloads the model the first time.
2. For each file in `knowledge/`, a hash of text, model and splitting version is compared with the stored one. The same hash means the file is skipped.
3. `split_markdown` splits at `##` headings, and long sections at blank lines.
4. `embed_documents` turns every section into numbers. The title and heading are included, so a section knows what it is about.
5. The old version is replaced in one transaction. If Ollama fails in the middle, the old version stays.
6. Files that no longer exist are removed.

This runs as the database admin, because the API may only read documents.

## Journey 6: setting up a machine

Files: `scripts/bootstrap.py`, `scripts/setup_local.py`, `scripts/local_db.py`, `scripts/groq_key.py`

1. `bootstrap` creates `.venv`, installs the packages and starts the next steps. It is for the PC.
2. `setup_local` creates missing `.env` files with random passwords, and never overwrites existing ones.
3. `groq_key` checks the key with Groq before it is saved.
4. Postgres starts: with `--docker` as a container, otherwise as a normal program through `local_db`.
5. Alembic runs all migrations that are still missing.
6. The users `lead_api` and `n8n_logger` get their passwords, and `sql/grants.sql` gives them their rights.

Run it again after every `git pull` that brings a new migration.

## The database

```mermaid
erDiagram
  leads ||--o{ lead_analyses : "is scored by"
  leads ||--o{ outreach_drafts : "gets"
  documents ||--|{ document_chunks : "is split into"
  leads {
    uuid lead_id
    text name
    text email
    text company
    text message
    timestamptz received_at
  }
  lead_analyses {
    text status
    int lead_score
    text intent
    text recommended_action
    text error_type
    int attempts
  }
  outreach_drafts {
    uuid draft_id
    text status
    text body
    text final_body
    text reviewed_by
    jsonb warnings
    jsonb steps
  }
  documents {
    text path
    text title
    text content_hash
  }
  document_chunks {
    text heading
    text content
    vector embedding
  }
```

Tables that stand alone: `rejected_leads`, `failures` (both written by n8n) and `assistant_answers`.

| Table or view | API user `lead_api` | n8n user `n8n_logger` |
| --- | --- | --- |
| `leads`, `lead_analyses`, `assistant_answers` | read, add | nothing |
| `outreach_drafts` | read, add, change only the decision | nothing |
| `documents`, `document_chunks` | read | nothing |
| `rejected_leads`, `failures` | nothing | read, add |
| `daily_digest` | nothing | read |

## Settings

They come from `.env`. Lines that start with `#` in `.env.example` show the default value.

| Setting | Meaning |
| --- | --- |
| `DATABASE_URL` | Address and password of the API's database user |
| `GROQ_API_KEY`, `GROQ_MODEL` | Access to the LLM, and which model |
| `LLM_TIMEOUT_SECONDS` (8), `LLM_DEADLINE_SECONDS` (15) | One call may take 8 s. After 15 s no new try starts |
| `LLM_MAX_COMPLETION_TOKENS` (1024) | Longest answer |
| `OLLAMA_URL`, `EMBEDDING_MODEL` | Where Ollama runs, and which model |
| `ASSISTANT_PASSAGES` (5) | How many sections the LLM gets |
| `REVIEW_TOKEN` | The password for `/review` |
| `N8N_LOGGER_PASSWORD`, `WEBHOOK_SECRET` | You enter these in n8n. The API doesn't use them |
| `.env.admin` | Admin access for migrations, tests and backups |
| `.env.postgres` | The admin password for the database's first start |

## How the tests work

- `tests/conftest.py` runs before everything. It switches to a separate test database, and refuses to start if its name doesn't end in `_test`. Tests delete all rows, so this protects your data.
- It replaces Groq and Ollama with fakes. `FakeLLM` returns a fixed answer or an error you choose. `FakeAgentLLM` plays a list of tool calls. `FakeEmbedder` gives texts that share words similar numbers.
- So the tests prove **our** code: the checks, the retries, the saving. They don't prove that the real models behave. The `verify_phase` scripts do that.

| Test file | Checks |
| --- | --- |
| `test_leads.py` | Status codes for good and bad leads |
| `test_lead_persistence.py` | What really ends up in the database |
| `test_lead_analysis.py` | Scoring is stored, and a failed LLM never loses a lead |
| `test_llm_client.py` | Every kind of provider error gets the right name |
| `test_llm_analyzer.py` | The prompt, and refusing invalid answers |
| `test_llm_retry.py` | When to try again, how long to wait, when to give up |
| `test_digest.py` | The daily digest and rescoring |
| `test_knowledge.py` | Splitting, loading, search, citations, outages |
| `test_evaluation.py` | The grader itself, and that the test questions fit the documents |
| `test_outreach.py` | The agent, its limits, and everything around approval |
| `test_groq_key.py` | Saving and cleaning the Groq key |

## How to add something

**A new field in the lead score, for example `urgency`:**

1. `app/llm/schemas.py`: add it to `LeadAnalysis` and `RESPONSE_FORMAT`
2. `app/llm/analyzer.py`: explain it in `SYSTEM_PROMPT` and raise `PROMPT_VERSION`
3. `app/db/models.py`: add the column to `LeadAnalysisRecord`
4. Create the migration with `.venv\Scripts\python -m alembic revision --autogenerate -m "add urgency"`, and read it before you use it
5. `app/services/analysis.py`, `app/schemas.py`, `app/routes.py`: store it and return it
6. `n8n/lead-intake.json`: add it to the Slack text
7. Change the tests. They will show you what you forgot

**A new tool for the agent:** describe it in `app/agent/tools.py`, run it in `Toolbox.run`, offer it in `app/agent/runner.py`, mention it in the prompt, and write a test. Ask yourself first: what is the worst thing the model could do with it?

**A new document:** put a `.md` file with one `#` title and several `##` sections into `knowledge/`, then run `ingest_docs`. Add a question about it to `evaluation/questions.json`.

## Reference: every file and function

Names that start with `_` are helpers used only inside their file.

### `app/`

**`app/config.py`**: Reads all settings from the environment and .env. Other files import them from here.

| Name | What it does |
| --- | --- |
| `_require()` | Return a setting, or stop at startup if it is missing. |

**`app/exceptions.py`**: Expected errors. app/main.py turns each one into a JSON answer with its status code.

| Name | What it does |
| --- | --- |
| `AppError` | Base class for expected, business-level errors. |

Also contains: `DisposableEmailError`, `LowEffortMessageError`, `AssistantUnavailableError`, `KnowledgeBaseEmptyError`, `NotFoundError`, `LeadNotReadyError`, `DraftExistsError`, `DraftAlreadyReviewedError`, `ReviewAccessError`

**`app/main.py`**: Creates the app, connects the endpoints, and gives every error the same JSON shape.

| Name | What it does |
| --- | --- |
| `app_error_handler()` | Answer an expected error with its own status code. |
| `validation_error_handler()` | Answer a malformed request with 422 and the list of wrong fields. |
| `unhandled_error_handler()` | Log a crash in full, and answer with a generic 500. |

**`app/outreach_routes.py`**: Endpoints for the agent and for the person who reviews its drafts.

| Name | What it does |
| --- | --- |
| `require_reviewer()` | Allow only people who know the review token. |
| `create_draft()` | Let the agent prepare an email. The answer contains no customer data. |
| `list_drafts()` | List drafts for review. |
| `approve()` | Approve a draft, with changes if needed. |
| `reject()` | Reject a draft and say why. |
| `review_page()` | Serve the review page. It holds no data until the token is entered. |

**`app/request_id.py`**: Gives every request an ID and writes it on each log line.

| Name | What it does |
| --- | --- |
| `RequestIDFilter.filter()` | Add the current request ID to a log record. |
| `setup_logging()` | Set the log format and level for the whole app. |

Also contains: `RequestIDMiddleware`, `RequestIDFilter`

**`app/routes.py`**: The endpoints for leads and for the assistant.

| Name | What it does |
| --- | --- |
| `_to_analysis()` | Expose the analysis only when it succeeded. |
| `create_lead()` | Save the lead first, then score it. A failed score never loses the lead. |
| `ask()` | Answer a question from the company documents, with sources. |

**`app/schemas.py`**: The shape of every request and answer. FastAPI refuses requests that do not fit.

Also contains: `LeadRequest`, `LeadAnalysisResponse`, `LeadResponse`, `FieldError`, `ErrorResponse`, `AskRequest`, `AnswerSource`, `AskResponse`, `DraftCreated`, `DraftLead`, `DraftSource`, `DraftDetails`, `ApproveRequest`, `RejectRequest`, `DraftReviewed`

### `app/db/`

**`app/db/models.py`**: The database tables as Python classes.

| Name | What it does |
| --- | --- |
| `Lead` | Accepted leads. Written by the API. |
| `LeadAnalysisRecord` | One LLM analysis run for a lead, including failed runs. Written by the API. |
| `RejectedLead` | Rejected requests (metadata only, no PII). Written by n8n. |
| `Failure` | Upstream failures (metadata only, no PII). Written by n8n. |
| `Document` | A knowledge base file. Written by the ingest script. |
| `DocumentChunk` | One searchable section of a document, with its vector and its word index. |
| `AssistantAnswer` | One question to the assistant and what happened. Written by the API. |
| `OutreachDraft` | An email prepared by the agent, and the decision of the person who reviewed it. |

Also contains: `Base`

**`app/db/session.py`**: The database connection pool and one session per request.

| Name | What it does |
| --- | --- |
| `get_session()` | FastAPI dependency: one session per request, always closed. |

**`app/db/types.py`**: Column type for pgvector.

| Name | What it does |
| --- | --- |
| `Vector` | A fixed-length list of numbers, stored as a pgvector value. |
| `Vector.get_col_spec()` | Return the SQL type. |
| `Vector.bind_expression()` | Cast the text form to a vector. |
| `Vector.bind_processor()` | Send a list as text, for example [0.1,0.2]. |

### `app/services/`

**`app/services/analysis.py`**: Scores a saved lead with the LLM and stores the outcome, success or failure.

| Name | What it does |
| --- | --- |
| `_build_record()` | Run the LLM and turn the result, or the failure, into a database row. |
| `analyze_and_store()` | Analyze a lead that is already committed. Never raises for LLM or database errors. |

**`app/services/assistant.py`**: Answers a question from the knowledge base and logs every attempt.

| Name | What it does |
| --- | --- |
| `_log()` | Save the log row. A logging problem never hides the answer. |
| `ask()` | Search, answer with citations and log the result. |

Also contains: `AssistantResult`

**`app/services/leads.py`**: Business rules for a new lead, and saving it.

| Name | What it does |
| --- | --- |
| `is_disposable_email()` | Check the domain against a list of throwaway email providers. |
| `is_low_effort_message()` | Check for messages made of one repeated character. |
| `create_lead()` | Apply business rules, then persist the lead in one transaction. |

**`app/services/outreach.py`**: Creates outreach drafts with the agent, and lets a person approve or reject them.

| Name | What it does |
| --- | --- |
| `LeadWorkspace` | What the agent may read about one lead. No name or email is ever returned. |
| `LeadWorkspace.search()` | Search the documents. |
| `LeadWorkspace.previous_enquiries()` | Say how often the same address wrote before. |
| `_latest_analysis()` | Return the newest analysis of a lead. |
| `create_draft()` | Run the agent for a scored lead and save the draft as pending. |
| `review()` | Approve or reject a pending draft, exactly once. The agent's own text is never changed. |
| `list_drafts()` | Return drafts with their lead and newest score, oldest first. |

### `app/llm/`

**`app/llm/analyzer.py`**: Lead analysis: prompt construction, one LLM call, and output validation.

| Name | What it does |
| --- | --- |
| `CompletionClient` | Anything that can run a chat completion. LLMClient satisfies this. |
| `_strip_tags()` | Remove our delimiter tags from untrusted text, repeating until none remain. |
| `build_messages()` | Build the prompt: our rules as the system message, the lead as tagged data. |
| `_summarize_errors()` | Turn validation errors into one line that the LLM can act on. |
| `analyze_lead()` | Run one analysis attempt. |

Also contains: `AnalysisResult`

**`app/llm/client.py`**: Transport client for an OpenAI-style chat completions endpoint.

| Name | What it does |
| --- | --- |
| `_parse_retry_after()` | Parse a Retry-After header given in seconds. The HTTP-date form is not supported. |
| `_raise_for_status()` | Turn an HTTP error from the provider into the matching error class. |
| `LLMClient.close()` | Close the connection pool, if this client created it. |
| `LLMClient.complete()` | Send one request and return the text or tool calls. Raises an LLMError on any failure. |

Also contains: `ToolCall`, `LLMResponse`, `LLMClient`

**`app/llm/exceptions.py`**: Failure types raised by the LLM transport layer.

| Name | What it does |
| --- | --- |
| `LLMError` | Base class for every failure raised by app.llm. |
| `LLMAuthError` | 401/403: bad or unauthorized key. Retrying cannot fix this. |
| `LLMGenerationError` | 400: the model produced broken JSON or a broken tool call. A new run can succeed. |
| `LLMRequestError` | Other 4xx: our request is wrong. Retrying the same request cannot fix this. |
| `LLMIncompleteResponseError` | finish_reason was not 'stop', so the content may be cut off. |
| `LLMEmptyResponseError` | The model finished but returned no content. |
| `LLMMalformedResponseError` | HTTP 200, but the body is not the shape we expect. |
| `LLMInvalidOutputError` | The model answered, but the content failed validation against our schema. |
| `LLMAnalysisFailedError` | Every attempt to analyze a lead failed, or a non-retryable failure stopped the loop. |

Also contains: `LLMTimeoutError`, `LLMConnectionError`, `LLMRateLimitError`, `LLMServerError`

**`app/llm/provider.py`**: Builds the LLM clients the API shares across requests.

| Name | What it does |
| --- | --- |
| `get_llm_client()` | FastAPI dependency: create the client on first use, then reuse it. |
| `get_agent_client()` | FastAPI dependency: a client with more time and room, because an email is longer. |

**`app/llm/retry.py`**: Retry policy around LLM tasks.

| Name | What it does |
| --- | --- |
| `_feedback_messages()` | Show the model its invalid answer and what was wrong with it. |
| `_backoff_delay()` | Return how long to wait: what the provider asked for, or a growing random time. |
| `run_with_retry()` | Run an LLM task until it works or the budget is used up. Returns the result and attempts. |
| `analyze_lead_with_retry()` | Analyze a lead within the policy's budget. Returns the result with `attempts` set. |

Also contains: `RetryPolicy`

**`app/llm/schemas.py`**: Output contract for lead analysis: the validated model and the provider-side schema.

Also contains: `LeadAnalysis`

### `app/knowledge/`

**`app/knowledge/answerer.py`**: Answers a question from numbered sources, and checks that every citation is real.

| Name | What it does |
| --- | --- |
| `_without_tags()` | Remove our own tags from text, repeating until none are left. |
| `build_messages()` | Build the prompt with numbered sources and the question. |
| `_invalid()` | Build the error that makes the retry loop ask again. |
| `answer_question()` | Run one attempt. Raises LLMInvalidOutputError if the answer or a citation is not valid. |

Also contains: `_ModelAnswer`, `Answer`

**`app/knowledge/chunking.py`**: Splits a markdown document into small sections that can be searched one by one.

| Name | What it does |
| --- | --- |
| `_split_long()` | Split text at blank lines so that each part stays under the limit where possible. |
| `split_markdown()` | Return the document title and one chunk per section, or several for a long section. |

Also contains: `Chunk`

**`app/knowledge/embeddings.py`**: Turns text into vectors with a local Ollama model. Similar meanings give similar vectors.

| Name | What it does |
| --- | --- |
| `EmbeddingError` | Ollama could not produce usable vectors. |
| `OllamaEmbedder.embed_documents()` | Embed passages that will be searched. |
| `OllamaEmbedder.embed_query()` | Embed a question. |
| `OllamaEmbedder._embed()` | Call Ollama and check the number and size of the vectors. |

Also contains: `OllamaEmbedder`

**`app/knowledge/ingest.py`**: Loads documents into the database: split, embed, store.

| Name | What it does |
| --- | --- |
| `_fingerprint()` | Return a hash that changes when the text, the splitting or the model changes. |
| `ingest_folder()` | Bring the database in line with the folder. Unchanged files are skipped. |

Also contains: `IngestReport`

**`app/knowledge/provider.py`**: Builds the one embedder the API shares across requests.

| Name | What it does |
| --- | --- |
| `get_embedder()` | FastAPI dependency: create the embedder on first use, then reuse it. |

**`app/knowledge/search.py`**: Finds the passages that fit a question best, by meaning and by exact words.

| Name | What it does |
| --- | --- |
| `Embedder` | Anything that can turn text into vectors. |
| `search()` | Return the best passages, best first. |

Also contains: `Passage`

### `app/agent/`

**`app/agent/runner.py`**: The agent loop: the LLM picks a tool, code runs it, the result goes back, until a draft is in.

| Name | What it does |
| --- | --- |
| `ToolClient` | Anything that can answer with a tool call. LLMClient satisfies this. |
| `_enquiry()` | Describe the lead without a name or an email address. |
| `run_agent()` | Work until a draft is handed in, the LLM fails, or the step or time limit is reached. Never raises for LLM errors: `draft` is None and `error_type` says why. |

Also contains: `AgentRun`

**`app/agent/tools.py`**: The only things the agent can do: search, look up earlier enquiries, and hand in a draft.

| Name | What it does |
| --- | --- |
| `_tool()` | Describe a tool in the format the LLM expects. |
| `Workspace` | What the agent may read. Implemented by the service, and by a fake in tests. |
| `Toolbox` | Runs tool calls and remembers every passage the agent has seen. |
| `Toolbox.run()` | Run one tool and return text for the LLM. Mistakes come back as text, so it can fix them. |
| `Toolbox._search()` | Number the passages. A passage keeps its number when it is found again. |
| `Toolbox._submit()` | Accept the draft, or say what has to change. |
| `find_warnings()` | List prices, percentages, deadlines and links that a reviewer must check by hand. |

Also contains: `_SearchArguments`, `Draft`

### `evaluation/`

**`evaluation/grading.py`**: Decides whether an answer is right, and if not, which part of the system failed.

| Name | What it does |
| --- | --- |
| `load_questions()` | Read the test set. |
| `normalize()` | Make special spaces, dashes and quotes plain, so they can't cause a false failure. |
| `matches()` | Search for a pattern, ignoring upper and lower case. |
| `recall()` | Return the share of needed sections that the search found. |
| `reciprocal_rank()` | Return 1 for a needed section in first place, 1/2 for second place, and so on. |
| `grade()` | Compare one answer with the expected facts and sources. |

Also contains: `Question`, `Grade`

**`evaluation/judge.py`**: A second LLM that checks whether an answer is supported by the passages it cites.

| Name | What it does |
| --- | --- |
| `judge()` | Run one check. |

Also contains: `Verdict`

### `scripts/`

**`scripts/ask.py`**: Asks the assistant a question and shows what it searched, so you can see how RAG works.

| Name | What it does |
| --- | --- |
| `main()` | Print the passages that were found, then the answer and its sources. |

**`scripts/backup.py`**: Backs up the database, and proves the backup can be restored.

| Name | What it does |
| --- | --- |
| `admin_url()` | Return the admin connection settings. |
| `connect()` | Open an admin connection. |
| `run_tool()` | Run a Postgres program against a database. |
| `save()` | Write a compressed backup file and return its path. |
| `fingerprint()` | Return the row count and a content checksum of every table. |
| `drill()` | Back up, restore into a separate database, compare every row, then remove the copy. |
| `main()` | Read the command and run it. |

**`scripts/bootstrap.py`**: Prepares this PC from nothing: virtual environment, packages, database, then the checks.

| Name | What it does |
| --- | --- |
| `step()` | Run one step and stop if it fails. |
| `main()` | Run every step in order. |

**`scripts/checks.py`**: Prints and counts the results of the verify scripts.

| Name | What it does |
| --- | --- |
| `check()` | Record and print one check. |
| `require_database()` | Stop with a clear message if Postgres isn't running. |
| `finish()` | Print the total, and exit with an error if any check failed. |

**`scripts/day1_llm_probe.py`**: Day 1 probe: one raw LLM call, printing everything we get back.

| Name | What it does |
| --- | --- |
| `main()` | Send one raw request and print everything that comes back. |

**`scripts/day2_structured_probe.py`**: Day 2 probe: how reliable is each structured-output mode?

| Name | What it does |
| --- | --- |
| `build_response_format()` | Return the request setting for one output mode. |
| `run_once()` | Return (outcome_label, raw_content) for one call. |
| `main()` | Run every mode several times and count the failures. |

Also contains: `LeadAnalysis`

**`scripts/day3_analyze_probe.py`**: Live check: run analyze_lead against the real provider on three sample leads.

| Name | What it does |
| --- | --- |
| `main()` | Score three sample leads and print the results. |

**`scripts/evaluate.py`**: Runs the test questions, prints the pass rate, and saves the result.

| Name | What it does |
| --- | --- |
| `Pacer` | Keeps one model under its tokens-per-minute limit. |
| `Pacer.wait()` | Sleep until the next call fits into the last 60 seconds. |
| `Pacer.add()` | Record the tokens of a finished call. |
| `compare_search()` | Print how often each search method finds the needed sections. |
| `ask_once()` | Ask the assistant. After an outage wait and try once more, then return None. |
| `check_support()` | Let the judge model check the answer. Returns the verdict and a note. |
| `run_question()` | Ask, grade and judge one question. |
| `rate()` | Return passes and total as text. |
| `previous_run()` | Return the status of each question in the last saved run. |
| `save()` | Write the full result and add a line to the history. |
| `report()` | Print the summary. Failed held-out questions are only counted, not shown. |
| `evaluate_answers()` | Run every question, print the report and save it. |
| `main()` | Read the command and run it. |

Also contains: `Row`

**`scripts/groq_key.py`**: Asks for the Groq API key, checks it with Groq, and saves it in .env.

| Name | What it does |
| --- | --- |
| `clean()` | Remove spaces and collapse a key that was pasted several times. |
| `problem_with()` | Return what is wrong with a key, or None if Groq accepts it. |
| `ask()` | Ask until Groq accepts the key, at most five times. |
| `save()` | Replace the key line in .env, or add it if there is none. |
| `ensure()` | Repair a repeated key in .env, and ask for a new one if it still doesn't work. |

**`scripts/ingest_docs.py`**: Loads the files in knowledge/ into the database. Unchanged files are skipped.

| Name | What it does |
| --- | --- |
| `ensure_model()` | Check that Ollama runs, and download the embedding model on first use. |
| `ingest()` | Load the documents as the admin, because the API may only read them. |
| `main()` | Load everything and print what changed. |

**`scripts/local_db.py`**: Runs Postgres 16 with pgvector as a normal program, for PCs that can't run Docker.

| Name | What it does |
| --- | --- |
| `install()` | Download Postgres and pgvector once, checking the installer before running it. |
| `binary()` | Return the path of a Postgres program, installing Postgres if needed. |
| `stop_old_server()` | Stop the first version of the local server, whose pgvector crashes on older processors. |
| `is_running()` | Check whether our own server is running. |
| `port_in_use()` | Check whether something already listens on the Postgres port. |
| `create()` | Create an empty password-protected server owned by lead_admin. |
| `start()` | Start the server, creating it on first use. |
| `stop()` | Stop the server. The data stays on disk. |
| `run_sql()` | Run a query as the admin and print the result. |
| `main()` | Read the command and run it. |

**`scripts/rescore_failed.py`**: Scores leads whose latest analysis failed or is missing, such as after a Groq outage.

| Name | What it does |
| --- | --- |
| `unscored_leads()` | Return the oldest leads without a successful latest analysis. |
| `rescore()` | Analyze each unscored lead again. Return how many were tried and how many worked. |
| `main()` | Rescore one batch. |

**`scripts/setup_local.py`**: One-time local setup: settings files, Postgres, tables, users and test database.

| Name | What it does |
| --- | --- |
| `stop()` | Print a clear reason and exit. |
| `run()` | Run a command and stop with a hint if it fails. |
| `write_from_example()` | Create a settings file from its .example file, replacing each placeholder once. |
| `add_review_token()` | Add the review token to a .env file from before phase 7. |
| `create_settings()` | Create the three settings files that are missing. |
| `wait_for_database()` | Connect as admin, waiting while the server starts. |
| `ensure_role()` | Create a login role, or update its password if it exists. |
| `ensure_database()` | Create a database if it is missing. |
| `start_docker()` | Start the Postgres container, without n8n. |
| `main()` | Run every setup step in order. |

**`scripts/verify_phase3.py`**: Checks phases 1 to 3 with the real app, the real database and the real Groq API.

| Name | What it does |
| --- | --- |
| `send()` | Send one lead through the API. |
| `stored_analysis()` | Read the saved analysis for a lead. |
| `lead_count()` | Count saved leads. |
| `groq_error()` | Ask Groq once more, directly, to get its own error message. |
| `check_scored()` | Send a lead, check it was scored and stored, and return the score. |
| `main()` | Run every check and print a summary. |

**`scripts/verify_phase4.py`**: Checks phase 4: digest, permissions, indexes, backup and pgvector. Uses no Groq calls.

| Name | What it does |
| --- | --- |
| `query_plan()` | Run the recent-leads query and return how Postgres found the rows, and the time in ms. |
| `check_index()` | Compare the query with and without the index on 100,000 rows, then undo everything. |
| `check_permissions()` | Check that the n8n user can read the digest and nothing about customers. |
| `main()` | Run every check and print a summary. |

**`scripts/verify_phase5.py`**: Checks phase 5 with the real Ollama model, the real database and real Groq (3 calls).

| Name | What it does |
| --- | --- |
| `ask()` | Ask through the real API. |
| `check_answer()` | Check that an answer has the right fact and cites the right file. |
| `main()` | Run every check and print a summary. |

**`scripts/verify_phase7.py`**: Checks phases 7 and 8: lead in, score, research, draft, human approval. Uses real Groq (about 12 calls) and Ollama. Leaves two test leads and one draft waiting for you at /review.

| Name | What it does |
| --- | --- |
| `lead_to_draft()` | Send a lead through the whole chain and return its draft. |
| `show()` | Print a draft. |
| `main()` | Run every check and print a summary. |

### `migrations/`

**`migrations/env.py`**: Connects Alembic to our models and to the database address.

| Name | What it does |
| --- | --- |
| `get_url()` | Return the admin database address. |
| `run_migrations_offline()` | Print the SQL without connecting. |
| `run_migrations_online()` | Connect and run the migrations. |

### `migrations/versions/`

**`migrations/versions/1fc45b873914_add_lead_analyses.py`**: add lead_analyses

**`migrations/versions/4c1d2e7a9b30_add_digest_indexes_and_pgvector.py`**: add indexes, the daily_digest view and pgvector

**`migrations/versions/796bb568f85c_create_leads_rejected_leads_and_failures.py`**: create leads, rejected_leads and failures

**`migrations/versions/7e5a0c3d1f42_add_knowledge_base_and_assistant.py`**: add the knowledge base and the assistant log

**`migrations/versions/a92f6b0e4d77_add_outreach_drafts.py`**: add outreach drafts with a one-time human decision

### Everything else

| File | What it is |
| --- | --- |
| `app/static/review.html` | The review page: HTML, style and script in one file. It inserts all text as text, never as HTML, so an enquiry can't run code in your browser |
| `n8n/lead-intake.json` | The main workflow. Every node is explained in the [laptop guide](setup-laptop-n8n.md) |
| `n8n/daily-digest.json` | The morning summary |
| `sql/roles.sql` | Creates the two limited database users by hand. `setup_local` does the same for you |
| `sql/grants.sql` | Their rights. `setup_local` runs it every time |
| `docker-compose.yml` | Postgres and n8n containers for the laptop |
| `alembic.ini`, `migrations/script.py.mako`, `migrations/README` | Settings and template of Alembic, the migration tool. You rarely touch them |
| `pytest.ini` | Tells pytest where the tests are |
| `requirements.txt` | The exact package versions |
| `.env.example`, `.env.admin.example`, `.env.postgres.example` | Templates for the secret files. Safe to publish, because they contain no secrets |
| `.gitignore` | What git must never upload: `.env` files, `.venv`, backups, `career/` |
| `evaluation/questions.json` | The 20 test questions with the expected facts and sections |
| `evaluation/results/` | One file per evaluation run, and `history.md` as an overview |
| `knowledge/company-overview.md`, `services.md`, `pricing.md`, `onboarding.md`, `support.md`, `security-and-data.md`, `contracts-and-payment.md`, `case-studies.md` | The documents of the invented company |
| `tests/fixtures/*.json` | Example leads to send with `curl.exe` |
| `docs/github-actions/tests.yml` | Runs the tests on GitHub. See [its README](github-actions/README.md) |
