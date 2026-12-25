# Case study 2: An assistant that is measured, not just demonstrated

*A demo project with documents from an invented company. Built with AI-assisted development.*

## The problem

Staff ask the same questions about prices, contracts and support rules. A chatbot can answer them, but a confident wrong price is worse than no answer. And "it looked good when I tried it" doesn't tell a client whether to trust it.

## The solution

The assistant searches the company's documents, answers only from the passages it finds, and shows its sources. Code checks every source number. If the answer isn't in the documents, it says so.

## How I measured it

I wrote 20 questions with known answers: facts, reworded questions, price calculations, questions the documents don't answer, and two traps. Search and answers are graded separately, so a failure points to the part that caused it. Five questions were held out to check that a fix works in general.

## The failure, and the fix

The first run got **18 of 20**. One failed question was "Can I get my money back if I change my mind before you start?" The document says "refund", not "money back".

The assistant combined two searches, one by meaning and one by words. The word search matched "back", "change" and "start" in the wrong sections and pushed the right one out.

| Search | Needed sections found |
| --- | --- |
| By words | 88% |
| Both combined | 88% |
| By meaning | 100% |

Combining both is common advice. For these documents it was worse, so I changed one line to search by meaning only.

| | Before | After |
| --- | --- | --- |
| Correct answers | 18/20 | **20/20** |
| Questions that broke | | 0 |

A second LLM checked whether the answers were supported by the passages they cited. It found no unsupported claims.

## Limits

20 questions about 8 short documents is a small test, not proof of 100% accuracy. One held-out question became visible while I was comparing search methods, so that part of the evidence is weaker. With a client's real documents, I would build the test set from questions their staff really asked, and measure again.

**Stack:** Python, FastAPI, PostgreSQL, pgvector, Ollama (nomic-embed-text), Groq (gpt-oss-120b)
