# Project Status

Last updated: Sprint 3.2.2 — Pre-commit quality fixes.

## Sprint 1 — Project Foundation

Status: complete (provisionally accepted).

Done:
- Git repository initialised (branch `main`).
- Initial directory structure created.
- Documentation skeleton populated.
- `.gitignore` and `.env.example` created.
- API connectivity probe prepared (not executed against the real API).

## Sprint 2 — LongCat Probe Code Review

Status: complete (offline tests pass; real API call confirmed by the Product Owner).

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

## Sprint 3.2 — Development Dataset

Status: complete.

Done:
- Authored 30 independent, fictional customer scenarios (no reuse of the demo
  generator, its pain-point templates, or its opener/closer combinations).
- Generated `evals/dev_tickets.csv` (input columns only) and
  `evals/dev_labels.csv` (draft expected classifications) via
  `scripts/build_dev_dataset.py` (standard library only, fixed content, no
  randomness).
- Coverage: all 8 categories, all 30 subcategory codes used exactly once,
  all 3 sentiment labels and all 4 urgency labels represented.
- Includes short and long messages, informal/typo-laden and imperfect writing,
  ambiguous and multi-issue tickets, polite-but-serious problems, angry-but-
  minor complaints, neutral questions and positive feedback. Urgency is based
  on customer impact, not emotional tone.

Actual distributions:
- Category: Authentication 4, Billing 4, Performance 4, Integrations 4,
  Product Functionality 5, Usability 5, Feature Request 3, Other 1.
- Sentiment: Neutral 14, Negative 9, Positive 7.
- Urgency: Medium 10, Low 9, High 7, Critical 4.
- Channel: email 12, chat 8, web_form 6, phone 4.
- Message length: 93–270 characters.

Verification (all checks passed):
- Exactly 30 tickets and 30 label rows; IDs `D0001`..`D0030`, unique.
- One-to-one ID matching between the two files.
- No ID overlap with the demo dataset (`T0001`..`T0200`).
- No exact or normalized duplicates within dev, and none across demo and dev
  (messages and subjects).
- All category/subcategory pairs valid against `configs/taxonomy.json`.
- All sentiment and urgency labels valid.
- All required fields non-empty; all timestamps match `YYYY-MM-DDTHH:MM:SSZ`.
- No classification columns present in the ticket input file.

## Sprint 3.2.1 — Human Adjudication and Taxonomy Refinement

Status: complete.

Done:
- Preserved the original Hermes annotations in
  `evals/annotations/dev_labels_hermes_draft.csv` (exact copy, verified
  byte-for-byte before any change).
- Reconstructed the ChatGPT alternative annotations in
  `evals/annotations/dev_labels_chatgpt_review.csv` by applying the agreed
  alternative values to the Hermes labels.
- Applied the Product Owner's approved decisions to the reference labels
  `evals/dev_labels.csv`. 13 fields changed across 12 tickets; categories and
  subcategories unchanged; exactly 30 records.
- Recorded the decision log in `evals/annotations/dev_adjudication.csv`
  (14 disputed fields). The Product Owner's explicit decisions are recorded in
  the `product_owner_final` column; explanatory rationales are marked as
  proposed and not attributed to the Product Owner. D0006 retained Medium
  urgency with no invented rationale.
- Updated `scripts/build_dev_dataset.py` so regeneration writes the approved
  labels; `evals/dev_tickets.csv` remains byte-for-byte unchanged.
- Refined sentiment and urgency definitions in `docs/TAXONOMY.md` and
  `configs/taxonomy.json` (explicit-evaluation sentiment, impact-based urgency).
- Documented category boundaries (Authentication vs API auth; defects vs
  feature requests; navigation vs broken functionality; timeouts vs functional
  defects; third-party integrations vs core functionality) and kept all eight
  categories and stable codes.
- Added `docs/EVALUATION.md` describing datasets, annotation, agreement,
  adjudication, label versioning, leakage prevention, future evaluation and
  limitations.
- Computed pre-adjudication agreement in
  `evals/results/dev_annotation_agreement.json` using the standard library.

Actual pre-adjudication agreement:
- Category 30/30 (kappa 1.0); subcategory 30/30 (kappa 1.0).
- Sentiment 23/30 (kappa 0.603); urgency 23/30 (kappa 0.682).
- Overall field agreement 106/120; exact ticket agreement 17/30.
- Disputed fields 14; disputed tickets 13.

Actual final label distributions:
- Sentiment: Neutral 21, Negative 7, Positive 2.
- Urgency: High 9, Critical 4, Medium 8, Low 9.

Verification (all passed):
- All 30 reference labels valid against the taxonomy.
- All Product Owner decisions applied exactly; no other labels changed.
- D0006 remains Medium.
- `evals/dev_tickets.csv` hash unchanged (49576f6e...); demo dataset unchanged.
- Regenerating the development dataset does not revert adjudicated labels.
- Existing offline tests still pass (13/13).

## Sprint 3.2.2 — Pre-commit Quality Fixes

Status: complete.

Done:
- Added repository-level `.gitattributes` marking the five evaluation CSVs as
  `-text` with `whitespace=cr-at-eol`, so CRLF is preserved and not reported
  as trailing whitespace. No line endings were converted.
- Corrected the proposed explanatory rationales for D0003, D0015, D0017,
  D0018 and D0026 to remove unsupported workaround assumptions and the
  contradictory D0026 (Low vs final Medium) wording. All rationales are
  explicitly marked as proposed notes, not Product Owner decisions; D0006
  remains Medium with no invented rationale.
- Updated `scripts/build_adjudication_log.py` so regeneration preserves the
  corrected rationales.

Verification:
- `git diff --cached --check` exits 0; `git check-attr` confirms `text=unset`
  and `whitespace=cr-at-eol` on all five CSVs.
- Files that must remain unchanged verified byte-for-byte: dev_labels.csv,
  dev_tickets.csv, dev_labels_hermes_draft.csv,
  dev_labels_chatgpt_review.csv, data/demo_tickets.csv, src/data/__init__.py,
  dev_annotation_agreement.json (hashes unchanged).
- 14 disputed fields retained; all 30 reference classifications unchanged;
  all Product Owner decisions unchanged; offline tests 13/13.

## Sprint 3.3 — Data and models (remaining)

Still to do:
- Pydantic models for Ticket/Analysis/Insight/BacklogItem.
- SQLite storage layer.
- (Not started: holdout dataset, AI classifier, dashboard.)

## Roadmap

### Sprint 1 — Foundation — complete
### Sprint 2 — Probe review — complete (offline + live connectivity confirmed)
### Sprint 3.1 — Demo dataset — complete
### Sprint 3.2 — Development dataset — complete
### Sprint 3.2.1 — Adjudication and taxonomy refinement — complete
### Sprint 3.2.2 — Pre-commit quality fixes — complete
### Sprint 3.3 — Data and models — not started
### Sprint 4 — AI integration
- AI client, prompt templates, per-ticket analysis.

### Sprint 5 — Analytics and insights
- Deterministic aggregation, metrics, insight building.

### Sprint 6 — UI and backlog
- Streamlit interface, backlog recommendations.

### Sprint 7 — Evaluation and hardening
- Evaluation harness, tests, docs finalisation.

## Blockers / unknowns

- API connectivity independently confirmed by the Product Owner on 2026-12-14:
  HTTP 200, response content `OK`, end-to-end latency 3.254 s, token usage
  total 19 (prompt 17 / completion 2), exit code 0. Recorded in
  `evals/results/longcat_probe_2026-12-14.json`.
- LongCat response schema is confirmed OpenAI-compatible; the `thinking`
  field is accepted. Redirect handling was not exercised in the live run but
  is enforced in the probe code and covered by offline unit tests.
- API credentials are not available in this environment; no live API call is
  performed by the application or tests.
- `scripts/__pycache__/` remains from an earlier syntax check (cleanup was
  denied); it is ignored by `.gitignore` and harmless.
