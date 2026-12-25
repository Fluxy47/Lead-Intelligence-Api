# Phase 1: The API

## What it does

A website form sends a lead (name, email, company, message). The API decides whether the data is usable and answers with a clear result.

| Answer | Meaning |
| --- | --- |
| `201` | Lead accepted |
| `422` | The data is malformed, such as a missing email |
| `400` | The data is well formed, but a business rule says no, such as a throwaway email |
| `500` | Something broke on our side |

Everything later depends on this split. n8n uses the status code to decide what to do next.

## Files

| File | What is in it | Why it exists |
| --- | --- | --- |
| `app/main.py` | Creates the app and turns every error into the same JSON shape | Callers handle one error format instead of many |
| `app/routes.py` | The `POST /lead` endpoint | Kept thin: it receives, calls a service, responds |
| `app/schemas.py` | Pydantic models for requests and responses | Bad data is refused before any of our code runs |
| `app/services/leads.py` | Business rules and saving the lead | Rules can be tested and changed without touching HTTP code |
| `app/exceptions.py` | `DisposableEmailError`, `LowEffortMessageError` | A rule raises a named error, and `main.py` turns it into a response |
| `app/request_id.py` | Gives each request an ID and puts it on every log line | You can follow one lead through all the logs |
| `app/config.py` | Reads settings from `.env` | Secrets stay out of the code, and missing ones stop startup with a clear message |
| `tests/test_leads.py` | Tests for each kind of answer | You can change code and know at once if you broke something |

## How it works

1. FastAPI checks the request against `LeadRequest` in `app/schemas.py`. Wrong data gets `422`, and no code of ours runs.
2. The route calls `create_lead` in `app/services/leads.py`.
3. The rules run one after the other. A broken rule raises an error from `app/exceptions.py`.
4. `app/main.py` catches it and answers with the error's own status code, always as `error_code`, `message` and `details`.
5. Anything unexpected is logged in full, but the caller only sees "Something went wrong on our side".
6. `app/request_id.py` puts the same ID on every log line of this request and into the answer's header.

The same path with all later phases included is Journey 1 in the [code guide](code-guide.md#journey-1-a-lead-arrives).

## Ideas to remember

- **Validation and business rules are different.** `422` means "I can't read this". `400` means "I read it and I refuse it".
- **Layers.** Route, then service, then database. Each knows only about the next one.
- **Never leak internals.** An unexpected crash returns a generic message. The details go to the log.

## Try it

1. Start the API ([setup-pc.md](setup-pc.md)) and open http://127.0.0.1:8000/docs.
2. Send a valid lead, then one with `"email": "abc"`, then one with `test@mailinator.com`. Predict each status code first.
3. Add your own domain to `DISPOSABLE_DOMAINS` in `app/services/leads.py` and see it refused.

## Questions

1. **Why return 422 for one failure and 400 for another?** The caller can fix a 422 by correcting the form. A 400 is a decision, and correcting the format won't change it.
2. **Why is there a request ID?** Several systems handle one lead. A shared ID links their logs together.
3. **Why not put the rules inside the route?** They would be tied to HTTP. As a service, the same rules work from a script or another endpoint.
