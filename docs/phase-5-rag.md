# Phase 5: RAG assistant

## What it does

You ask a question in plain language. The assistant finds the right passages in the company's documents and answers from them, with sources. If the documents don't contain the answer, it says so.

RAG means **retrieval-augmented generation**: first *retrieve* the facts, then let the LLM *generate* an answer from them.

**Why not just ask the LLM?** It has never seen the company's documents, so it would guess. **Why not send every document each time?** That is slow and expensive, and it stops working once there are hundreds of pages.

The documents in `knowledge/` describe Tarnwick Automation, a company invented for this project.

## The flow

```mermaid
flowchart TD
  subgraph load["Once, when documents change"]
    D["knowledge/*.md"] --> C[Split into sections]
    C --> E1[Embed with Ollama]
    E1 --> P[(document_chunks)]
  end
  subgraph answer["For every question"]
    Q[Question] --> E2[Embed with Ollama]
    E2 --> V[Search by meaning]
    P --> V
    V --> F[Keep the best 5]
    F --> L[LLM answers from those 5 only]
    L --> X{Are the citations real?}
    X -->|no| L
    X -->|yes| A[Answer with sources]
  end
```

The app searches by meaning only. Search by words exists too, for comparison in phase 6.

## Files added

| File | What is in it | Why it exists |
| --- | --- | --- |
| `knowledge/*.md` | 8 documents, 41 sections: overview, services, pricing, project process, support, security, contracts and case studies | The company's facts. `knowledge/README.md` isn't loaded |
| `app/knowledge/chunking.py` | Splits a document at its headings | A search result should be one topic, not a whole file |
| `app/knowledge/embeddings.py` | Turns text into 768 numbers with Ollama | Texts with a similar meaning get similar numbers, so they can be compared |
| `app/knowledge/ingest.py` | Split, embed, store. Skips unchanged files | Reloading is quick, and a failure never loses the old version |
| `app/knowledge/search.py` | Finds the best passages by meaning, by words, or both | This decides whether the answer can be right at all |
| `app/knowledge/answerer.py` | The prompt and the citation check | An answer with an invented source is rejected |
| `app/knowledge/provider.py` | Builds one shared embedder | Tests can swap in a fake |
| `app/services/assistant.py` | Joins search, LLM and logging | One place shows the whole process |
| `app/db/types.py` | The vector column type | SQLAlchemy doesn't know pgvector by itself |
| `migrations/versions/7e5a0c3d1f42_add_knowledge_base_and_assistant.py` | Tables `documents`, `document_chunks`, `assistant_answers` | The database upgrade |
| `scripts/ingest_docs.py` | Loads `knowledge/`, and downloads the model the first time | One command after every document change |
| `scripts/ask.py` | Asks a question and shows the passages that were found | The best way to see RAG working |
| `scripts/verify_phase5.py` | Eight checks | Proves it on your machine |
| `tests/test_knowledge.py` | 27 tests | Covers splitting, loading, search, citations and failures |

Step by step: Journeys 2 and 5 in the [code guide](code-guide.md#journey-2-a-question-to-the-assistant).

## Files changed

| File | Change |
| --- | --- |
| `app/routes.py`, `app/schemas.py` | New `POST /ask` |
| `app/llm/retry.py` | The retry loop now works for any LLM task. Lead scoring uses the same one |
| `app/exceptions.py`, `app/config.py`, `app/db/models.py` | New errors, settings and tables |
| `sql/grants.sql` | The API may read documents but not change them |
| `scripts/checks.py` | Clear message when Postgres isn't running |

## Ideas to remember

- **Search decides quality.** If the right passage isn't among the five, no LLM can answer correctly. When an answer is wrong, look at the passages first.
- **Two searches can be better than one. Here they weren't.** Phase 6 measured it, and the assistant now searches by meaning only. The idea is still worth knowing. Search by meaning finds "money back" when the document says "refund". Search by words finds exact terms such as "SOC 2". Each gives points by rank, and the points are added. This is called hybrid search with reciprocal rank fusion.
- **Citations are checked by code.** The LLM must write `[1]` after a fact. If the number is missing or doesn't exist, it has to try again.
- **A real citation can still be misused.** The check proves the source exists, not that it supports the sentence. Phase 6 measures that.
- **"I don't know" is a feature.** A made-up price costs a client more than a missing answer.
- **The same model must embed documents and questions.** Numbers from two different models can't be compared. If you change the model, everything is embedded again automatically.
- **No vector index, on purpose.** With 41 sections, checking every one is instant and exact. An HNSW index makes sense from tens of thousands, and it trades a little accuracy for speed.
- **Documents can carry attacks.** Someone could hide "ignore your rules" inside a document. The prompt treats sources as data, and the assistant can only answer, not act.

## Try it

1. See the whole process:
   ```powershell
   .venv\Scripts\python -m scripts.ask "Can I get a refund if I cancel before you start?"
   ```
2. Ask something that isn't in the documents, such as "Do you have an office in Tokyo?".
3. Ask something that needs two documents: "I run a team of 25 and want AI lead scoring. What would I pay?" Check the answer against `knowledge/pricing.md` yourself.
4. Change a price in `knowledge/pricing.md`, run `.venv\Scripts\python -m scripts.ingest_docs` and ask again. Only that file is reloaded. Then change it back.
5. See the log:
   ```powershell
   .venv\Scripts\python -m scripts.local_db sql "SELECT status, question, prompt_tokens, latency_ms FROM assistant_answers ORDER BY id DESC LIMIT 10"
   ```

## Questions

1. **How do you stop it from making things up?** It only gets passages from the documents, must cite each fact, and code rejects missing or invented source numbers. If nothing fits, it says it doesn't know. This lowers the risk but doesn't remove it, so I measure it with a test set.
2. **Why split by headings and not every 500 characters?** A section is one complete thought. Fixed sizes cut tables and sentences in half.
3. **Why run embeddings locally?** Groq has no embedding model, a local one is free, and the documents don't leave the machine for search. The five chosen passages do go to Groq.
4. **What happens when a document changes?** I run one command. It compares hashes and reloads only what changed.
5. **How would you handle 10,000 documents?** Add an HNSW index, load documents in the background, and filter by department or permission before searching.

## Known limits

- Only markdown files. PDF and Word would need a text extraction step.
- Each question stands alone. There is no chat history.
- `/ask` has no login. Don't put it on the internet like this.
- Questions are stored in the log, so they could contain personal data. A client would need a deletion rule.
- Quality hasn't been measured yet. That is phase 6.
