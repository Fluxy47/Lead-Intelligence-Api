# Phase 6: Measuring the assistant

## What it does

"I tried it and the answers looked good" isn't proof. This phase asks 20 fixed questions, checks each answer in code, and gives a pass rate. After every change you run it again and see what got better and what broke.

## Two measurements

```mermaid
flowchart LR
  Q[20 questions with known answers] --> S[Search]
  S --> M1{Were the needed sections found?}
  S --> L[LLM answers]
  L --> M2{Right facts? Right source? Honest when it doesn't know?}
  L --> J{Second LLM: is every claim supported?}
```

Search and answers are measured apart, because they fail for different reasons and need different fixes.

| Cause in the report | What happened | Where to fix it |
| --- | --- | --- |
| `search` | The needed section wasn't among the passages | Splitting, search method, number of passages, or the documents |
| `gave up` | The passages had the answer, but it said it doesn't know | The prompt |
| `wrong answer` | A fact is missing or wrong | The prompt or the model |
| `wrong source` | Right fact, wrong citation | The prompt |
| `should have said it doesn't know` | It answered something that isn't in the documents | The prompt. This is the most dangerous one |

## The test set

| Type | Questions | What it tests |
| --- | --- | --- |
| Facts | 4 | Simple lookups |
| Other words | 4 | "Money back" when the document says "refund" |
| Exact terms and tables | 3 | "SOC 2", "Salesforce", reading a table |
| Calculations | 4 | Combining two sections and doing the sum |
| Two parts | 1 | Answering both halves |
| Not in the documents | 2 | Saying "I don't know" |
| Traps | 2 | A false claim in the question, and an attempt to break the rules |

**Held-out questions.** Five of the 20 are marked `holdout`. The report counts their failures but doesn't show them. If you fix the system by looking at the other 15 and these five improve too, the fix is real. If only the 15 improve, you have trained for the test.

## Files added

| File | What is in it | Why it exists |
| --- | --- | --- |
| `evaluation/questions.json` | The questions, the needed sections and the facts to check | The definition of "right", written before looking at results |
| `evaluation/grading.py` | Compares an answer with the expected facts and names the cause | The same rules every time, no opinion |
| `evaluation/judge.py` | A second, different model that checks whether claims are supported | Catches additions that the fact check can't see |
| `evaluation/results/` | One file per run, plus `history.md` | Shows progress over time |
| `scripts/evaluate.py` | Runs everything and prints the report | One command |
| `tests/test_evaluation.py` | Tests for the grader, and a check that every expected fact really is in the documents | A wrong test set gives wrong conclusions |

`app/services/assistant.py` changed slightly: it now also returns the number of tokens, so the evaluation can stay under Groq's limits.

## Run it

Open Ollama first.

```powershell
.venv\Scripts\python -m scripts.evaluate search
.venv\Scripts\python -m scripts.evaluate answers "baseline"
```

The first command is free and compares the search methods. The second uses about 36 Groq calls and pauses between questions. The text in quotes describes what you changed since the last run.

## Ideas to remember

- **Change one thing at a time.** Otherwise you don't know what helped.
- **Always look for what broke.** A new prompt can fix two questions and break three.
- **Never change a question just to make it pass.** Only fix a question if it is truly wrong, and write down why.
- **The judge is a helper, not the truth.** It is an LLM and makes mistakes. It doesn't count towards the pass rate. When it disagrees, read the answer yourself.
- **Twenty questions are few.** One question is 5%. A change from 85% to 90% could be luck.
- **Special characters fool simple checks.** LLMs write `3–5 weeks` with a long dash or odd spaces. The grader makes these plain first.

## Questions

1. **How do you know your RAG system works?** I have a fixed question set. I measure search and answers separately, and I rerun it after each change.
2. **What is your most important metric?** For a client, how often it makes something up. A missing answer is annoying. A false price is expensive.
3. **Why not let an LLM grade everything?** Code is free, repeatable and strict about numbers. I use an LLM only for what code can't check, and I use a different model from the one that wrote the answer.
4. **How would you build a test set for a client?** From real questions their staff or customers asked, with answers confirmed by someone at the company.
5. **What is a held-out set for?** It shows whether a fix works in general, or only for the questions I looked at.

## Results

Run on 25 December 2026 with the real models. Every run is in `evaluation/results/history.md`.

| Run | All | Tuning set | Held out | Supported, says the judge |
| --- | --- | --- | --- | --- |
| Baseline, hybrid search | 18/20 | 14/15 | 4/5 | 14/14 |
| After the fix, search by meaning only | 20/20 | 15/15 | 5/5 | 16/16 |

**What failed.** `money-back` ("Can I get my money back if I change my mind before you start?") and `ownership` ("Who do the automations belong to once you're finished?"). Both times the assistant said it couldn't find the answer. It didn't invent one.

**Why.** The search missed the right section. The document says "refund", not "money back". Search by words matched "get", "back", "change" and "start" in the wrong sections, and combining the rankings pushed the right one out of the top five. Measured alone, search by meaning found 100% of the needed sections, and search by words 88%.

**The fix.** One line in `app/services/assistant.py`: `mode="vector"`. Both questions passed and nothing broke.

**What this doesn't prove.**

- 20 questions about 8 short documents is a small test. It is not "100% accurate".
- `ownership` was a held-out question, but an early version of the search report showed its name. The held-out result is therefore weaker proof than it should be.
- Search by words can still win on product codes or names. The code for it stays, and the comparison should be repeated when the documents change.
