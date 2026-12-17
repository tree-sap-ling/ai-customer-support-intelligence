# Project Status

Last updated: Sprint 4.4.1d — portfolio-ready batch experiment analysis (offline).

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

## Sprint 3.3 — Holdout Evaluation Dataset

Status: dataset created; draft annotations pending Product Owner review.

Done:
- Created `evals/holdout_tickets.csv` (60 tickets, IDs H0001–H0060) and
  `evals/holdout_labels.csv` (60 draft reference records), authored
  independently and written directly (no persistent generator containing
  holdout examples).
- Columns: tickets `ticket_id, created_at, subject, message, channel`;
  labels `ticket_id, category, subcategory, sentiment, urgency`.
- CRLF line endings, consistent with the other evaluation CSVs and covered by
  `.gitattributes` (`-text`, `whitespace=cr-at-eol`).

Dataset characteristics:
- Coverage: all 8 categories; all 41 taxonomy subcategory codes; all 3
  sentiment labels; all 4 urgency labels; all 4 channels.
- Channels: email 23, chat 15, web_form 15, phone 7.
- Categories: Authentication 9, Billing 8, Performance 9, Integrations 7,
  Product Functionality 10, Usability 6, Feature Request 5, Other 6.
- Sentiment: Neutral 48, Negative 10, Positive 2.
- Urgency: Low 20, Medium 22, High 14, Critical 4.
- Message length: min 89, max 186, average 146 characters.
- Challenging/ambiguous cases: at least 12 (short/incomplete messages, polite
  severe incidents, angry minor complaints, mixed sentiment, multi-issue
  tickets, ambiguous problem area, explicit workaround, unknown workaround,
  multi-issue with separate problems).

Validation (all passed):
- 60 tickets and 60 labels; unique IDs H0001–H0060; one-to-one matching.
- No ID overlap with demo or development datasets.
- No exact or normalized duplicate messages within holdout or across holdout,
  development and demo.
- All category/subcategory pairs valid; all sentiment/urgency valid; all
  channels valid; all fields nonempty; all timestamps valid calendar dates.
- No classification columns in the ticket file.
- Existing datasets, labels, annotation history, taxonomy and generator remain
  byte-for-byte unchanged.
- Offline tests: 13/13, exit status 0.

Pending:
- Product Owner review of the draft holdout annotations.
- Dataset freeze before final evaluation.
- No AI classification evaluation has been performed.

Evaluation leakage restrictions:
- Holdout labels must not be used for prompt development, few-shot examples,
  model selection, classifier implementation, threshold tuning or
  error-driven optimization before final evaluation.
- The same engineering agent authored the development and holdout datasets and
  may later participate in implementation; the evaluation is procedurally
  separated, not guaranteed to be fully blind or independent.

## Sprint 3.3.1 — Holdout Dataset Quality Improvement

Status: revised draft; annotations pending Product Owner review.

Reason for revision:
- The original Sprint 3.3 holdout draft passed structural validation but failed
  the semantic independence review: 24 scenarios were excessively similar to
  development examples. The dataset was not approved or frozen.

Done:
- Rewrote all 24 flagged scenarios, changing circumstances, problem
  manifestations, customer context, operational consequences and evidence
  rather than swapping names or synonyms.
- Reviewed the remaining records and adjusted only where needed to satisfy
  composition and coverage requirements.
- Mixed scenario order across categories; IDs H0001–H0060 reassigned after
  mixing. Input and annotation files remain separate.
- Applied limited taxonomy refinements (see below).

Composition targets met:
- 60 tickets / 60 labels; unique IDs H0001–H0060; one-to-one.
- All 8 categories and all 41 subcategory codes covered.
- Sentiment: Positive 8, Negative 15, Neutral 37 (targets 8–10 / 15–20 /
  remainder).
- Urgency: Critical 6, High 12, Medium 25, Low 17 (target Critical 6–8).
- Channels: email 19, chat 18, web_form 16, phone 7.
- Message length: min 20, max 751, average 208; 6 messages < 50 characters and
  5 messages > 300 characters; varied lengths throughout.
- At least 12 challenging/ambiguous cases (incomplete messages, polite severe
  incidents, angry minor complaints, mixed sentiment, multi-issue tickets,
  ambiguous area, explicit workaround, unknown workaround, varied impact).

Taxonomy refinements (approved as limited clarifications, pending final
versioning after holdout review):
- Replaced the outdated sentiment rule with the explicitly expressed
  emotional evaluation definition.
- Replaced the misleading polite-blocking-issue rule with the Neutral
  sentiment / Critical urgency clarification.
- Clarified that unknown workaround availability does not automatically
  prevent Critical when impact is severe; flag uncertainty without inventing
  facts.
- Added boundaries: login failures vs account recovery; delayed updates vs
  stopped external synchronisation; incorrect report values vs stale data;
  existing import/export failures vs new export requests; security incidents
  vs personal data access/deletion requests.
- Removed the ticket-specific D0006 instruction from the runtime taxonomy
  rules. The approved D0006 Medium label and adjudication history remain in
  the evaluation artifacts; no approved development label was changed.

Validation (all passed):
- 60 tickets and 60 labels; unique IDs; exact one-to-one correspondence.
- All category/subcategory pairs, sentiment, urgency and channels valid.
- Exact CSV columns; nonempty fields; valid calendar timestamps.
- No classification columns in the ticket file.
- No exact or normalized duplicate messages within holdout or across holdout,
  development and demo.
- Mixed category ordering (maximum consecutive same-category run: 2).
- Existing demo, development, annotation-history and generator files remain
  byte-for-byte unchanged.
- Offline tests: 13/13, exit status 0.

Semantic independence note:
- Similarity was assessed qualitatively (normalized text ratio against
  development examples). No formal semantic-similarity method is implemented,
  and normalized duplicate checks do not prove semantic independence.

## Sprint 3.3.2 — Final Adjudication, Holdout Freeze and Taxonomy Versioning

Status: complete; holdout v1.0.0 frozen.

Done:
- Verified the Sprint 3.3.1 artifacts before any change; hashes matched the
  reported values. Preserved the original Hermes holdout annotations at
  `evals/annotations/holdout_labels_hermes_draft.csv` (byte-for-byte).
- Reconstructed the frozen ChatGPT alternative at
  `evals/annotations/holdout_labels_chatgpt_review.csv` (40 distinct
  subcategory codes; FUNC-CREATE absent).
- Computed pre-adjudication agreement in
  `evals/results/holdout_annotation_agreement.json`.
- Applied the Product Owner's final decisions to `evals/holdout_labels.csv`:
  34 disputed fields, 31 changed, 3 retained Hermes values, 25 tickets
  modified, 60 reference records.
- Recorded the human adjudication log at
  `evals/annotations/holdout_adjudication.csv` (34 rows, architect-proposed
  rationales).
- Defined the frozen subsets (full_holdout 60; reduced_overlap 50) in
  `evals/holdout_manifest.json`.
- Finalised taxonomy version 1.0.0, Product Owner-approved for the MVP, and
  removed ticket-specific references from the runtime rules.
- Froze the dataset in `evals/holdout_manifest.json` with actual hashes and
  freeze date.

Actual agreement (pre-adjudication):
- Category 55/60 (kappa 0.903723); subcategory 52/60 (0.862739).
- Sentiment 51/60 (0.695603); urgency 48/60 (0.707674).
- Overall 206/240; exact ticket 35/60; disputed fields 34; disputed tickets 25.

Final holdout distributions:
- Sentiment: Positive 6, Neutral 44, Negative 10.
- Urgency: Low 18, Medium 27, High 11, Critical 4.
- Coverage: 8 categories, 41 subcategories.

Subset statistics:
- full_holdout: 60 tickets, 8 categories, 41 subcategories.
- reduced_overlap: 50 tickets, 8 categories, 34 subcategories; sentiment
  Positive 3 / Neutral 39 / Negative 8; urgency Low 15 / Medium 22 /
  High 10 / Critical 3; excludes H0011, H0014, H0020, H0022, H0024, H0034,
  H0036, H0041, H0051, H0054.

Verification:
- Holdout input tickets unchanged byte-for-byte (68465aa2…).
- Demo, development and annotation-history artifacts unchanged.
- Manifest hashes match the actual files.
- Offline tests: 13/13, exit status 0.

Final frozen hashes (v1.0.0):
- holdout_tickets.csv: 68465aa2398dbf4b541c3b4179eee00f2dc35e5ff3333f38fbebdc8e6679d230
- holdout_labels.csv: a550495835fa2c245ecf72d78faec131f2ff27d69ba8c614804f1f5ad9e4d4bc
- configs/taxonomy.json (v1.0.0): 46b0a4c2d66eb12afd1fc5c396321bb9c7dee81e7c8c81743b558b54b0c94e25
- annotations/holdout_labels_hermes_draft.csv: afe37e9e1f2c9b18e071047abea200a799821877be6ad223bc8eb1eda70a8979
- annotations/holdout_labels_chatgpt_review.csv: e6880f0caa2918de2d36a6686bebfc05481b1ffd680f592e3e4e013475bddfde
- annotations/holdout_adjudication.csv: 6b053c85b8eba5dac8768b63ad2e6ddc785a43a681c8619ac52672fa6fc5bea0

## Sprint 3.3.2 — Data and models (remaining)

Still to do:
- Pydantic models for Ticket/Analysis/Insight/BacklogItem.
- SQLite storage layer.
- (Not started: AI classifier, dashboard.)

## Sprint 3.4 — Automated Data Validation and Taxonomy Loading

Status: complete.

Done:
- Extended `src/data/__init__.py` (no rewrite of the generator or `Ticket`):
  deterministic CSV ingestion with fail-fast validation and actionable
  row/field-level errors safe for a future Streamlit UI.
- New validation coverage: missing file, empty and header-only files, missing
  required columns, duplicate headers, malformed CSV records, wrong field
  count, empty/whitespace-only fields, duplicate ticket IDs, invalid calendar
  dates, invalid timestamp formats, unsupported channels and invalid UTF-8.
- Explicit, documented policy: extra CSV columns are allowed and ignored;
  a single leading UTF-8 BOM is accepted and removed. No invalid record is
  dropped, no value is fabricated, nothing is silently corrected.
- Exact canonical timestamp `YYYY-MM-DDTHH:MM:SSZ` enforced, including calendar
  validity (e.g. 2026-02-30 rejected).
- New reusable `src/taxonomy/` loader. `configs/taxonomy.json` remains the
  single authoritative source; no taxonomy is duplicated in Python constants.
  Provides loading/validation plus `list_categories`, `list_subcategories`,
  `is_valid_pair`, `is_valid_sentiment`, `is_valid_urgency`. Independent of
  Streamlit and the LLM provider.
- Added `tests/test_data_ingestion.py` and `tests/test_taxonomy.py` using
  unittest and in-test fixtures; no holdout or reference data used. Preserved
  the existing `tests/test_probe_longcat.py`.

Verification (actual runs):
- `python3 -m unittest discover -s tests` -> Ran 52 tests, OK, exit status 0
  (39 new + 13 existing probe tests).
- Demo dataset `data/demo_tickets.csv` loads with exactly 200 tickets; all
  channels valid.
- Taxonomy v1.0.0 loads: 8 categories, 41 subcategory codes, 3 sentiment and
  4 urgency labels; pair validation works (`AUTH-LOGIN` valid,
  `BILL-INVOICE` invalid under Authentication).
- `python3 -m py_compile` -> SYNTAX_OK.
- No changes to demo, development or holdout datasets; taxonomy v1.0.0
  unchanged; no new dependencies; no network or API calls.

Interface summary:
- Ingestion: `read_tickets(path)`, `validate_timestamp`, `validate_channel`,
  `Ticket`, `DataValidationError`.
- Taxonomy: `load_taxonomy`, `parse_taxonomy`, `Taxonomy`, `TaxonomyError`.

Remaining limitations:
- Ingestion fails fast on the first problem; it does not return a full list of
  all validation errors in one pass.
- Extra columns are ignored, so a file relying on a renamed required column is
  rejected rather than mapped.
- The taxonomy loader validates structure, not the semantics of free-text
  guidance fields.

## Sprint 3.4.1 — Final Data and Taxonomy Validation Fixes

Status: complete.

Done:
- `src/taxonomy/` now parses and validates the complete approved guidance:
  `sentiment_guidance`, `urgency_guidance` and `category_boundaries` are
  required fields and are preserved verbatim (no summarising or rewriting).
  The real v1.0.0 taxonomy exposes all three sections.
- Enforced the MVP compatibility contract in the loader: version exactly
  `1.0.0`, status exactly `approved-product-owner-mvp`, sentiment labels
  exactly `Positive/Neutral/Negative`, urgency labels exactly
  `Low/Medium/High/Critical`. Unsupported, missing and additional values are
  rejected with a clear message. The JSON remains the authoritative source of
  business definitions, categories, subcategories and rules.
- Added structural validation for the guidance schema: missing fields,
  non-object guidance, missing label definitions, empty definitions, missing
  or empty `rules`, unexpected guidance keys and empty boundaries are rejected.
- Made all nested taxonomy collections immutable tuples (categories,
  subcategories, guidance definitions, rules, boundaries, label sets); query
  methods still return independent lists. Removed the duplicate
  `is_valid_channel` helper (channel validation belongs to ingestion).
- `src/data/__init__.py` now uses `csv.reader.line_num` for physical source
  line numbers, so an invalid record after a quoted multiline record is
  reported at the correct line. Documented the leading/trailing whitespace
  normalisation policy.
- Demo dataset regression test now fails (not skips) when
  `data/demo_tickets.csv` is missing.
- Updated synthetic test fixtures to the required status and full guidance
  schema, and added regression tests for the failure cases above.

Verification (actual runs):
- `python3 -m unittest discover -s tests` -> Ran 77 tests, OK, exit status 0;
  0 failures, 0 errors, 0 skipped.
- Real taxonomy loads: 8 categories, 41 subcategories, 3 sentiment and 4
  urgency labels, 7 classification rules, 3 sentiment guidance entries,
  4 urgency guidance entries, 10 category boundaries.
- Demo dataset `data/demo_tickets.csv` loads with exactly 200 tickets.
- `git diff --check` -> clean (no output).
- `configs/taxonomy.json` unchanged; no dataset changes; no new dependencies;
  no network or API calls.

Interface summary (updated):
- Taxonomy: `load_taxonomy`, `parse_taxonomy`, `Taxonomy`, `TaxonomyError`;
  `Taxonomy` additionally exposes immutable `sentiment_guidance`,
  `urgency_guidance` and `category_boundaries`. `is_valid_channel` removed.

## Sprint 4.1 — Single-Ticket AI Classification Engine

Status: complete (offline implementation and mocked verification only).

Done:
- New reusable `src/classification/` package (standard library only, no new
  dependencies), independent of Streamlit, storage and aggregation:
  - `result.py`: frozen `ClassificationResult` contract with
    `ticket_id, category, subcategory, sentiment, urgency, summary, problem,
    secondary_issues, needs_human_review, review_reason`. `secondary_issues` is
    a tuple and may be empty. No confidence/probability field.
  - `prompt_builder.py`: versioned prompt builder (`PROMPT_VERSION = "1.0.0"`)
    rendering the complete approved taxonomy guidance verbatim from the
    `Taxonomy` object (categories, subcategory codes and descriptions,
    classification rules, sentiment guidance, urgency guidance and category
    boundaries). Separate system instructions and user message; the ticket is
    fenced as untrusted data and the model is told to ignore embedded
    instructions. No few-shot examples.
  - `longcat_client.py`: reusable `LongCatClient` with fixed approved endpoint
    `https://api.longcat.chat/openai/v1/chat/completions`, model `LongCat-2.0`,
    `thinking: {"type": "disabled"}`, explicit timeout, configurable
    `max_tokens`, redirects rejected, injectable transport, monotonic latency
    measured after the body is read, token usage preserved when present and
    `None` when absent, no cost calculation.
  - `validator.py`: strict validation rejecting invalid JSON, duplicate keys,
    missing/unexpected fields, wrong types, empty text, incorrect ticket id,
    unknown category/subcategory, invalid pairs, unsupported sentiment/urgency,
    inconsistent human-review fields and truncated responses. No repair and no
    default substitution.
  - `orchestrator.py`: `classify_ticket(ticket, taxonomy, client)` returning
    `(ClassificationResult, ClassificationMetadata)` with model, prompt version,
    taxonomy version, latency and token usage.
  - `errors.py`: `ClassificationError`, `ClassificationValidationError`.
- Offline tests added: `tests/test_classification_prompt.py`,
  `tests/test_classification_validator.py`,
  `tests/test_classification_client.py`,
  `tests/test_classification_orchestrator.py` plus shared
  `tests/classification_fixtures.py`. Original synthetic fixtures only; no
  holdout or reference labels; fake transport, no network, no credentials.
- Documentation updated: `docs/ARCHITECTURE.md` (classification engine and
  output contract), `docs/PROJECT_STATUS.md`, `docs/DECISIONS.md` (ADR-021,
  ADR-022).

Verification (actual runs):
- `python3 -m unittest discover -s tests` -> Ran 156 tests, OK; 0 failures,
  0 errors, 0 skipped, exit status 0 (79 new + 77 pre-existing).
- One complete mocked single-ticket classification executed successfully with a
  new synthetic ticket (explicitly labelled mocked).
- `git diff --check` -> clean (no output).
- No dataset or taxonomy file modified; no new third-party dependencies; no
  real API requests.

Interface summary (updated):
- Classification: `classify_ticket`, `ClassificationResult`,
  `ClassificationMetadata`, `LongCatClient`, `LongCatClientError`,
  `ClassificationValidationError`, `build_prompt`, `PROMPT_VERSION`.

Remaining limitations:
- Live model performance is unknown. All classification behaviour so far is
  mocked; no accuracy claim is made and the classifier is not production ready.
- The prompt builder emits guidance as text only; provider-specific structured
  output is deliberately not used.
- Prompt-injection risk is reduced, not eliminated.
- No batching, retries, caching, concurrency, storage or aggregation yet.

## Sprint 4.1.1 — Classification Engine Hardening

Status: complete (offline fixes and regression tests only; no live inference).

Done:
- Sensitive-data exposure removed from exceptions: `LongCatClientError`
  messages now carry controlled descriptions and numeric HTTP status codes
  only (no `HTTPError.reason`); `ClassificationValidationError` no longer
  echoes model values, unexpected key names or duplicate key names.
- HTTP handling hardened: a successful status (2xx) is required before content
  is accepted; `finish_reason` must be exactly `stop` (length, content_filter,
  tool_calls, missing and unsupported values are rejected explicitly); response
  objects are closed after reading, including failure paths; `HTTPError`
  resources are closed without reading or logging; environment-derived proxies
  are disabled in the default transport while the fixed endpoint, TLS
  verification and redirect rejection are preserved; the injectable offline
  transport is unchanged.
- Exact classification values enforced: `ticket_id`, `category`,
  `subcategory`, `sentiment`, `urgency` are compared verbatim and never
  stripped; padded identifiers/labels are rejected. Free-text stripping policy
  documented.
- Failure telemetry preserved: typed exceptions carry an immutable
  `ErrorMetadata` (model, prompt version, taxonomy version, elapsed time,
  token usage when available, controlled error category, numeric HTTP status).
  A validation failure after a received provider response keeps its latency and
  available usage. No usage or cost is fabricated.
- Untrusted framing improved: the ticket is serialised as a JSON object in the
  separate user message, so quotes, newlines and fake boundary markers stay
  data; the prompt distinguishes legitimate customer requests (evidence) from
  attempts to control the model. Prompt version remains 1.0.0 (uncommitted,
  pre-inference baseline).
- Regression tests added in `tests/test_classification_hardening.py`, plus
  updates to existing tests/fixtures for the stricter contract. Synthetic
  sensitive-data markers used; no holdout/reference data.

Verification (actual runs):
- `python3 -m unittest discover -s tests` -> Ran 188 tests, OK; 0 failures,
  0 errors, 0 skipped, exit status 0.
- `git diff --check` -> clean.
- No dataset or taxonomy file modified; no new dependencies; no network or API
  calls.

Remaining limitations:
- All classification behaviour is still mocked; no live model performance data.
- Prompt-injection mitigation is not a security guarantee.
- Timeout remains a per-network-operation timeout, not a total wall-clock
  deadline.

## Sprint 4.1.2 — Final Error Handling Fix

Status: complete (offline fixes and regression tests only; no live inference).

Fixed defects (architect-reproduced):

1. Response-reading exceptions. `_read_body` is now executed inside the network
   exception handling block. A timeout, network or unexpected exception raised
   by `response.read()` becomes a controlled `LongCatClientError` with
   `ErrorMetadata`; the response is closed and raw messages are never exposed.
2. Provider parsing telemetry. `parse_response` failures now carry
   `ErrorMetadata`; valid token usage is extracted from any valid JSON object
   before malformed choices/content/finish-reason rejection. The reproduced
   `finish_reason="length"` case with 10/2/12 tokens now keeps its usage,
   latency, model, versions and status. Invalid JSON keeps request metadata
   with usage `None`; invalid usage values stay `None`.
3. HTTP status consistency. `parse_response` now enforces a successful status
   itself (missing, non-int and non-2xx rejected); the client's existing status
   check is preserved.

Changed: `src/classification/longcat_client.py`, new
`tests/test_classification_error_telemetry.py`, docs updated.

Verification (actual runs):
- `python3 -m unittest discover -s tests` -> Ran 206 tests, OK; 0 failures,
  0 errors, 0 skipped, exit status 0.
- `git diff --check` -> clean.
- Prompt version 1.0.0, taxonomy v1.0.0 and all datasets unchanged; no network,
  no credentials, no new dependencies.

## Sprint 4.3 — Evaluation Harness and Baseline Documentation

Status: complete (offline evaluation and documentation only; no network, no
new real LLM requests, no holdout access).

Context: the Product Owner completed the real development experiment (30
tickets classified through real API requests, outside the Hermes sandbox) and
saved the evidence at `evals/results/dev_baseline_v1_0_0_predictions.json`
(SHA-256 `b73f7c3d0d2883a91b7b745986d9a5b8b876716ade680ac716ec18bf9586909e`).
The evidence is immutable and was not modified, regenerated or deleted.

Done:
- Evidence integrity verified: baseline SHA-256, 30 unique ticket IDs, exact
  alignment with `evals/dev_labels.csv`, consistent model/prompt/taxonomy/
  commit/batch-size/max_tokens, dataset/reference/taxonomy/client hashes against
  the bundle manifest, no mocked records. Integrity violations fail explicitly.
- New reusable, deterministic, offline evaluation harness `src/evaluation/`
  (standard library only): `metrics.py`, `loader.py`, `integrity.py`,
  `evaluator.py`. Independent of the LongCat client; no network, no
  credentials.
- CLI `scripts/evaluate_predictions.py` producing a machine-readable JSON report
  and a terminal summary, with optional `--verify-integrity`.
- Policy implemented: missing/invalid predictions count as incorrect and stay
  in denominators; missing telemetry stays missing; monetary cost stays
  unknown; duplicate/unexpected IDs and inconsistent configurations rejected.
- Reproduced the baseline offline into
  `evals/results/dev_baseline_v1_0_0_metrics.json`.
- Documented the ChatGPT-assisted semantic review (Pass 18/30, Minor 12/30,
  Major 0/30) with its limitations; clearly separated deterministic metrics,
  real API telemetry, subjective semantic review and future hypotheses.
- Documentation updated: `docs/EVALUATION.md` (harness, metrics, integrity,
  results, semantic review, limitations, next experiment), `docs/ARCHITECTURE.md`
  (evaluation harness), `docs/DECISIONS.md` (ADR-027, ADR-028, ADR-029),
  `docs/PROJECT_STATUS.md`.

Actual reproduced baseline metrics:
- Tickets 30; successful 30; structural validity 100%.
- Accuracy: category 30/30; subcategory 30/30; sentiment 28/30; urgency 30/30.
- Overall label accuracy 118/120 = 98.3333%; exact match 28/30 = 93.3333%.
- Macro F1: category 1.0; subcategory 1.0; sentiment 0.9416667; urgency 1.0;
  mean of four task-level Macro F1 = 0.9854167.
- Human review flags 0. Mismatches: D0007 and D0017 sentiment
  (expected Neutral, predicted Negative).
- Tokens: input 90094; output 2879; total 92973; mean total 3099.1 per ticket.
- Latency: total 124.5271 s; mean 4.1509 s; median 3.8646 s; P95 5.6550 s;
  min 3.1738 s; max 7.9605 s.

Verification (actual runs):
- `python3 scripts/evaluate_predictions.py ... --verify-integrity` → integrity
  verified, report written, exit 0.
- `python3 -m unittest discover -s tests` → Ran 252 tests, OK; 0 failures,
  0 errors, 0 skipped (46 new + 206 pre-existing).
- `git diff --check` → clean.
- Baseline evidence SHA-256 unchanged
  (`b73f7c3d0d2883a91b7b745986d9a5b8b876716ade680ac716ec18bf9586909e`); no
  dataset, taxonomy or prompt change; no holdout access; no new dependencies.

Remaining limitations:
- Development baseline is synthetic, AI-annotated and adjudicated; not
  independent generalization evidence.
- 30 of 41 subcategories represented, one example each; small sample.
- Monetary API cost unknown (no verified pricing).
- Holdout remains unused for inference and configuration selection.

Next planned experiment:
- Compare batch sizes 1, 5, 10 and 20 on the development dataset, measuring
  quality, token usage and latency. Batch processing and caching are not
  implemented yet. Batch telemetry will require request-level accounting in
  Sprint 4.4; the current evaluator accepts `batch_size` 1 only.

## Sprint 4.3.1 — Evaluation Harness Hardening

Status: complete (offline fixes and regression tests only; no network, no new
real LLM requests, no holdout access).

Done (targeted architect fixes):
- Output path protection: the CLI validates the report output path against every
  input (relative paths, symlinks, hard links) and rejects unsafe paths before
  writing. The original baseline predictions JSON cannot be overwritten.
- Telemetry validation: latency accepted only as a finite nonnegative number and
  token counts only as nonnegative integers, excluding booleans. Invalid values
  are excluded from statistics and from valid metadata coverage and are
  distinguished from absent values. Reports are serialized with `allow_nan=False`
  so they cannot contain NaN or Infinity.
- Batch accounting: `batch_size` greater than 1 is rejected explicitly with a
  clear error explaining that request-level telemetry is not yet supported. No
  batching implemented.
- Reference/input validation: empty and whitespace-only reference IDs/fields are
  rejected; reference labels and category/subcategory pairs are validated against
  the approved taxonomy; empty reference mappings are rejected; real evidence
  records must explicitly declare `mocked=false`; required experiment
  configuration fields must be present and valid (consistently absent values are
  not accepted); malformed records raise controlled `EvaluationDataError`s.
- Confusion matrix completeness: `None` predictions are normalized to the
  missing sentinel; every expected ticket contributes exactly one entry per
  field; mismatched sequence lengths are rejected instead of truncated through
  zip. Macro F1 definitions unchanged.

Verification (actual runs):
- `python3 -m unittest discover -s tests` → Ran 283 tests, OK; 0 failures,
  0 errors, 0 skipped (31 new + 206 pre-existing; 77 evaluation tests total).
- CLI reproduction with `--verify-integrity` → integrity verified, report
  written, exit 0.
- CLI rejects `--output` equal to the predictions file and to the reference
  labels file with exit 2 and a controlled message.
- `python3 -m py_compile ...` → SYNTAX_OK; `git diff --check` → clean.
- Baseline evidence SHA-256 unchanged
  (`b73f7c3d0d2883a91b7b745986d9a5b8b876716ade680ac716ec18bf9586909e`); all
  previously reported classification and telemetry values unchanged.

Remaining limitations:
- Development baseline is synthetic, AI-annotated and adjudicated; not
  independent generalization evidence.
- 30 of 41 subcategories represented, one example each; small sample.
- Monetary API cost unknown (no verified pricing).
- Holdout remains unused for inference and configuration selection.
- Batch telemetry will require request-level accounting in Sprint 4.4.

## Sprint 4.4.1 — Batch Classification and Request-Level Telemetry

Status: complete (offline implementation, tests and documentation only; no
network, no real LLM requests, no holdout access).

Done:
- Dedicated batch prompt builder `src/classification/batch_prompt_builder.py`
  with its own version `1.0.0-batch`. The approved taxonomy guidance and
  shared instructions are rendered once per request; tickets are supplied as
  untrusted data; each ticket is classified independently; the single-ticket
  prompt v1.0.0 is unchanged.
- Strict batch validator `src/classification/batch_validator.py`:
  order-independent identity by `ticket_id`, exactly one classification per
  requested ticket, rejection of missing, duplicate, unexpected, malformed and
  truncated results. No partial success.
- Batch orchestrator `src/classification/batch_orchestrator.py`:
  `classify_tickets(tickets, taxonomy, client, batch_size=...)` with supported
  batch sizes 1, 5, 10, 20, smaller final batch, one `RequestTelemetry` per
  request (including failed requests), no retries, fallback, concurrency or
  caching. Reuses the hardened LongCat transport.
- Request-level evidence format (schema `1.1.0`) in `src/evaluation/`:
  `request_format.py` (detection and validation), `request_metrics.py`
  (request latency, token totals counted once per request, tokens per ticket,
  amortized latency per ticket, critical urgency recall, coverage), extended
  `evaluator.py`. Legacy single-ticket format (schema `1.0.0`) remains readable
  without migration.
- Offline-tested runner `scripts/run_batch_experiment.py` (`prepare` and gated
  `run-live`) and protocol `docs/EXPERIMENTS.md`.
- Historical provenance anchor: baseline source commit `5152da1` and historical
  client hash preserved in `integrity.py`; historical expected hashes are not
  replaced.
- Documentation updated: `docs/EXPERIMENTS.md` (new), `docs/EVALUATION.md`,
  `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` (ADR-031, ADR-032),
  `docs/PROJECT_STATUS.md`. Corrected the outdated Sprint 4.2 roadmap status.

Verification (actual runs):
- `python3 -m unittest discover -s tests` -> Ran 348 tests, OK; 0 failures,
  0 errors, 0 skipped (65 new + 283 pre-existing).
- `python3 scripts/evaluate_predictions.py ... --verify-integrity` -> integrity
  verified, report written, exit 0. Baseline SHA-256 unchanged
  (`b73f7c3d0d2883a91b7b745986d9a5b8b876716ade680ac716ec18bf9586909e`).
- Baseline metrics reproduced exactly (only addition: `critical_urgency_recall`
  in the report; no existing value changed).
- `python3 scripts/run_batch_experiment.py prepare` -> deterministic plan:
  30 tickets, batch 5 -> 6 requests, batch 10 -> 3, batch 20 -> 2.
- `python3 -m py_compile ...` -> SYNTAX_OK; `git diff --check` -> clean.
- No dataset, taxonomy, prompt v1.0.0 or historical evidence change; no network,
  no credentials, no new dependencies.

Remaining limitations:
- The live batch experiment has not been executed; no live batch quality,
  token or latency results exist.
- Provider output-token and timeout limits are not verified; the proposed values
  are proposals only.
- Batch classification may introduce batching context effects; the 30-ticket
  sample is small.
- Amortized latency per ticket is a whole-experiment average, not per-ticket
  response latency.
- Monetary API cost remains unknown.

## Roadmap

### Sprint 1 — Foundation — complete
### Sprint 2 — Probe review — complete (offline + live connectivity confirmed)
### Sprint 3.1 — Demo dataset — complete
### Sprint 3.2 — Development dataset — complete
### Sprint 3.2.1 — Adjudication and taxonomy refinement — complete
### Sprint 3.2.2 — Pre-commit quality fixes — complete
### Sprint 3.3 — Holdout dataset — frozen v1.0.0 (final adjudication applied)
### Sprint 3.3.2 — Data and models — ingestion and taxonomy complete; models/storage pending
### Sprint 3.4 — Data validation and taxonomy loading — complete
### Sprint 3.4.1 — Final data and taxonomy validation fixes — complete
### Sprint 4 — AI integration
- AI client, prompt templates, per-ticket analysis.

### Sprint 4.1 — Single-ticket AI classification engine — complete (offline)
- Result contract, versioned prompt builder, LongCat client, strict validation,
  single-ticket orchestration; mocked end-to-end test only.

### Sprint 4.1.1 — Classification engine hardening — complete (offline)
- Safe exception messages, strict HTTP/finish-reason handling, proxy disabled,
  exact taxonomy values, failure telemetry, JSON-framed untrusted ticket;
  188 offline tests pass.

### Sprint 4.1.2 — Final error handling fix — complete (offline)
- Response-read exceptions converted to controlled errors with telemetry;
  provider parsing failures keep metadata/usage; parser enforces HTTP status;
  206 offline tests pass.

### Sprint 4.3 — Evaluation harness and baseline documentation — complete (offline)
- Reusable deterministic offline evaluator, evidence integrity verification,
  CLI, machine-readable report, semantic review documentation and docs;
  252 offline tests pass. Development baseline reproduced from saved evidence.

### Sprint 4.3.1 — Evaluation harness hardening — complete (offline)
- Output path protection, strict telemetry validation, batch-size rejection,
  strengthened reference/input validation and confusion-matrix completeness;
  283 offline tests pass. Baseline metrics and evidence hash unchanged.

### Sprint 4.4.1 — Batch classification and request-level telemetry — complete (offline)
- Dedicated batch prompt builder (`batch_prompt_builder.py`) with its own
  version `1.0.0-batch`; approved taxonomy guidance and shared instructions
  appear once per request; tickets are untrusted data; single-ticket prompt
  v1.0.0 unchanged.
- Strict batch validator (`batch_validator.py`): order-independent identity,
  exactly one classification per requested ticket, no partial success.
- Batch orchestrator (`batch_orchestrator.py`): `classify_tickets(...)` with
  supported batch sizes 1, 5, 10, 20, smaller final batch, one
  `RequestTelemetry` per request (including failures), no retries/concurrency/
  caching.
- Request-level evidence format (schema `1.1.0`) plus legacy single-ticket
  format (schema `1.0.0`) in `src/evaluation/`; ticket-level quality and
  request-level performance metrics; critical urgency recall; tokens-per-ticket;
  amortized latency per ticket.
- Offline-tested runner `scripts/run_batch_experiment.py` and protocol
  `docs/EXPERIMENTS.md`. Live experiment not executed.
- Historical provenance anchor: baseline source commit `5152da1` and historical
  client hash preserved in `integrity.py`.
- 348 offline tests pass. Baseline metrics and evidence hash unchanged.

### Sprint 4.4.1a — Batch experiment integrity and safe execution — complete (offline)
- `read_prediction_bundle` and the CLI now support both legacy (`records`) and
  request-level (`requests` + `tickets`) evidence; end-to-end file and CLI
  regression test added for the new format.
- Request-to-ticket integrity enforced: explicit ticket-to-request ownership,
  unique attempted tickets, correct links, matching statuses,
  `actual_batch_size == len(requested_ticket_ids)`, finite positive consistent
  `timeout_seconds`, consistent error categories, explicit `mocked=false`.
- Runner safety: refuses to overwrite existing outputs (symlink/hardlink
  included) before any transport; durable request-level journaling with
  started-before-call and flush-after-request; interrupted requests stay
  started and are never successful or repeated; no retries/fallback/resume/
  concurrency/caching.
- Five-ticket pilot (D0001..D0005) runs exactly one batch-5 request, saved
  separately; pilot evidence incorporation documented.
- Provenance recorded: experiment ID, UTC timestamps, reviewed git commit,
  dataset/taxonomy hashes, prompt version/hash, client hash, model, batch size,
  max_tokens, timeout, planned/attempted counts, `mocked=false`. Dataset and
  taxonomy hashes verified against the committed baseline before live runs.
- Deferred evaluation fixes: reference mappings validated in the public
  evaluator; cross-record configuration consistency in standalone legacy
  integrity; confusion-matrix completeness preserved; historical baseline
  source verified via the historical client artifact at `5152da1`; historical
  hashes preserved; complete vs partial telemetry distinguished in JSON and
  terminal summaries; attempted counts reported explicitly.
- 389 offline tests pass. Baseline metrics and evidence hash unchanged.

### Sprint 4.4.1b — Targeted runner correction — complete (offline)
- `_run_live_experiment` now executes requests strictly sequentially: one
  request ID, started entry persisted and fsynced, `classify_tickets` for that
  chunk only, outcomes persisted and fsynced, then the next chunk. An
  interruption leaves prior requests completed, the interrupted request started
  and later requests not started (verified by tests).
- Separate durable journal and final evidence artifact; artifacts reserved
  exclusively before transport with `O_CREAT | O_EXCL` (no predictable `.tmp`
  with mode `w`); journal preserved on final serialization failure.
- Injected test clients produce `mocked=true`; only the real live path produces
  `mocked=false`. Live CLI requires an explicit `--git-commit` (no historical
  default). Provenance persisted before the first API call.
- Added `remainder` mode: exactly five batch-5 requests over D0006..D0030, same
  configuration as the pilot, saved separately; no automatic resume or retry.
- Regression tests exercise the real `_run_live_experiment`, including
  KeyboardInterrupt durability, transport-entry durability observation,
  malicious temp symlink, serialization failure, pilot/remainder call counts,
  missing commit and missing key.
- 395 offline tests pass. Baseline metrics and evidence hash unchanged.

### Sprint 4.4.1c — Minimal CLI and journal fix — complete (offline)
- Removed the duplicate output/journal reservation from `main()`; reservation
  now happens exclusively inside `_run_live_experiment()` as the single
  authoritative location before transport construction.
- Journal provenance is now part of the journal state and is included in every
  atomic rewrite, so it no longer disappears after the first flush. Planned
  scope is persisted separately from actual attempted counts, and both are
  preserved during interruption and final serialization failure.
- The parent directory is fsynced after each atomic journal replacement on
  Linux.
- Added an end-to-end CLI regression test (`main()` pilot mode, approval,
  explicit commit, patched client, fake transport): exit 0, exactly one
  transport call, valid output and a separate journal with provenance.
- Remainder regression test now returns only the classifications requested by
  each individual batch and asserts five successful requests and 25 successful
  predictions.
- Interruption regression test now verifies the persisted journal retains
  experiment ID, Git commit, dataset/taxonomy/prompt/client hashes, mocked
  marker, configuration and attempted counts.
- 396 offline tests pass. Baseline metrics and evidence hash unchanged.

### Sprint 4.4.1d — Portfolio-ready batch experiment analysis — complete (offline)
- Verified `manifest.json` against 14 artifacts and both baseline files;
  verified request-level provenance consistency and request-ticket links;
  verified pilot/remainder merge into batch 5.
- Added `scripts/compare_batch_experiments.py` (deterministic, refuses to
  overwrite existing output, reproduces metrics through the evaluation harness)
  and `tests/test_batch_comparison.py` (26 tests).
- Added `evals/results/batch_size_v1_0_0/comparison.json` with quality, request
  counts, tokens, latency, relative changes and Critical urgency precision/
  recall.
- Added `docs/BATCH_EXPERIMENT_REPORT.md` (English) with methodology,
  comparison table, error analysis, quality/performance trade-off, synthetic
  sample limitations and unknown monetary cost.
- Headline: batch 20 overall 96.67%, exact match 86.67%, 10729 tokens,
  39.92 s total latency, 2 requests — the most promising tested variant, not an
  asserted production default.
- 422 offline tests pass. Baseline metrics and evidence hash unchanged.

### Sprint 4.2 — Controlled live inference — complete (development baseline)
- The Product Owner executed the approved live single-ticket development
  experiment (30 real requests) outside the Hermes sandbox; evidence frozen at
  `evals/results/dev_baseline_v1_0_0_predictions.json`
  (SHA-256 `b73f7c3d0d2883a91b7b745986d9a5b8b876716ade680ac716ec18bf9586909e`).
- Real latency, token usage and failures recorded honestly; evaluated offline.
- Connectivity probe confirmed separately on 2026-12-14.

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
- The development baseline was produced by the Product Owner outside this
  sandbox; its evidence is frozen and evaluated offline only.
- Monetary API cost remains unknown because no verified pricing data exists.
- The holdout remains unused for inference and configuration selection.
