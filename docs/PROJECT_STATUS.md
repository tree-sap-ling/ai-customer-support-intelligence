# Project Status

Last updated: Sprint 2 — LongCat probe code review.

## Sprint 1 — Project Foundation

Status: complete (provisionally accepted).

Done:
- Git repository initialised (branch `main`).
- Initial directory structure created.
- Documentation skeleton populated.
- `.gitignore` and `.env.example` created.
- API connectivity probe prepared (not executed against the real API).

## Sprint 2 — LongCat Probe Code Review

Status: complete (offline tests pass; real API call pending).

Done:
- Probe hardened per code review:
  - Fixed HTTPS endpoint `https://api.longcat.chat/openai/v1/chat/completions`.
  - Automatic HTTP redirects disabled; credential is never forwarded.
  - Thinking explicitly disabled (`"thinking": {"type": "disabled"}`).
  - Model fixed to `LongCat-2.0`.
  - Elapsed time measured only after the full response body is read.
  - Non-zero exit code for HTTP errors, network/timeout errors, invalid JSON,
    unexpected structures, empty content and content not equal to `OK`.
  - Response structure validated; assistant content must strip to exactly `OK`.
  - Missing/null token usage reported as `unavailable`, never fabricated.
  - Raw error bodies, API keys and authorization headers never printed.
  - Shell-history secret example removed; standard library only.
- Offline unit tests added under `tests/test_probe_longcat.py` (unittest + mocks).
- All 13 offline tests pass; syntax checks pass.

Verification:
- `python3 -m unittest discover -s tests -v` -> Ran 13 tests, OK.
- `python3 -m py_compile ...` -> SYNTAX_OK.
- No network requests, no credentials accessed, no dependencies installed.

## Sprint 3.1 — Demo Dataset

Status: complete.

Done:
- Reproducible synthetic ticket generator implemented in `src/data/__init__.py`
  using the Python standard library only (`csv`, `random`, `datetime`,
  `dataclasses`), fixed seed `20260314`, no third-party dependencies.
- Demo dataset generated: `data/demo_tickets.csv`, exactly 200 tickets, columns
  `ticket_id, created_at, subject, message, channel`.
- Covers all eight taxonomy categories at least once (verified 8/8).
- Varied wording: openers, closers and word substitutions applied; 200 unique
  messages over 60 distinct subjects.
- Fictional customer data only; no classification labels (category/subcategory/
  sentiment/urgency) in the CSV.

Verification (actual runs):
- `generate_demo_dataset()` -> 200 tickets written; file 30474 bytes, 201 lines
  (header + 200 rows).
- CSV validation: 200 rows, unique IDs `T0001`..`T0200`, all fields non-empty,
  all timestamps match `YYYY-MM-DDTHH:MM:SSZ`.
- Channels: web_form 55, email 54, chat 46, phone 45.
- `read_tickets()` round-trip -> 200 tickets, validation passes.
- Reproducibility: two in-memory runs with the same seed produce identical
  SHA-256; generated file hash matches `c15a0d8edfc0bc768bf78e5eacda2f8c6b671abbd8dd5fde7ec8836e7eeb06bc`.
- Label scan: no category/urgency tokens found in the CSV.

## Sprint 3.2 — Data and models (remaining)

Still to do:
- Pydantic models for Ticket/Analysis/Insight/BacklogItem.
- SQLite storage layer.
- (Not started: dev/holdout datasets, AI classifier, dashboard.)

## Roadmap

### Sprint 1 — Foundation — complete
### Sprint 2 — Probe review — complete (offline); real API call pending
### Sprint 3.1 — Demo dataset — complete
### Sprint 3.2 — Data and models — not started
### Sprint 4 — AI integration
- AI client, prompt templates, per-ticket analysis.

### Sprint 5 — Analytics and insights
- Deterministic aggregation, metrics, insight building.

### Sprint 6 — UI and backlog
- Streamlit interface, backlog recommendations.

### Sprint 7 — Evaluation and hardening
- Evaluation harness, tests, docs finalisation.

## Blockers / unknowns

- API credentials are not available in this environment; the probe requires a
  real key and a network request, which the user must run manually.
- LongCat response schema is assumed OpenAI-compatible; verified during the
  manual probe.
- `scripts/__pycache__/` remains from an earlier syntax check (cleanup was
  denied); it is ignored by `.gitignore` and harmless.
