# Architecture

## Overview

A small modular Python application. Three layers, strictly separated:

    UI (Streamlit)
      |
    Service / business logic
      |
    AI provider adapter  +  deterministic analytics

The UI never calls the LLM directly. Business logic never depends on
Streamlit. The AI adapter is the only place that knows about the API.

## Layers

### 1. UI layer — `src/ui/`
- Streamlit pages: data loading, tickets table, metrics dashboards,
  insights, backlog recommendations.
- Only presentation and user input. Calls service functions.

### 2. Service / domain layer — `src/services/`, `src/models/`
- `models/`: Pydantic models (Ticket, Analysis, Insight, BacklogItem).
- `services/`: ingestion, analysis orchestration, aggregation, insight
  building, backlog recommendation.
- Aggregation, metrics and prioritisation are deterministic Python/Pandas.
- The LLM is used only for semantic per-ticket analysis and narrative
  summaries.

### 3. AI provider adapter — `src/ai/`
- One client for the OpenAI-compatible chat completions API.
- Reads credentials from environment variables at runtime.
- Never prints credentials or authorization headers.
- Configurable base URL, model, timeout, retries.

### 4. Persistence — `src/storage/`
- SQLite via the standard library (`sqlite3`) or Pandas.
- Local file under `data/`, ignored by git.

### 5. Prompts — `prompts/`
- Prompt templates stored as text files, versioned in git, so analysis
  behaviour can be reviewed and rolled back.

### 6. Ingestion and taxonomy — `src/data/`, `src/taxonomy/`
- `src/data/`: deterministic CSV ingestion and validation plus the synthetic
  demo generator. Standard library only. See "Data ingestion" below.
- `src/taxonomy/`: loads and validates `configs/taxonomy.json`, the single
  authoritative source of categories, subcategory codes, sentiment/urgency
  labels and the complete classification guidance (sentiment definitions,
  urgency definitions and category boundaries). No taxonomy data is
  duplicated in Python constants. Independent of Streamlit and the LLM
  provider.

### 7. Classification engine — `src/classification/`
- Single-ticket AI classification: result contract, versioned prompt builder,
  reusable LongCat client and strict response validation. Standard library
  only, independent of Streamlit, storage and aggregation. See
  "Single-ticket classification" below.

### 8. Evaluation harness — `src/evaluation/`
- Reusable, deterministic, offline evaluation of saved classification
  predictions. Standard library only, independent of the LongCat client and
  the network. See "Evaluation harness" below.
- `metrics.py` — pure metric functions: accuracy, per-class precision/recall/F1,
  Macro F1 (union and reference-supported), confusion matrices, nearest-rank
  percentiles and latency/token statistics.
- `request_format.py` — evidence-format detection (legacy single-ticket vs
  request-level) and request-level validation: unique request IDs, supported
  batch sizes, `actual_batch_size <= configured_batch_size`, failed requests
  require a controlled `error_category`, cross-request configuration
  consistency.
- `request_metrics.py` — request-level metrics: request latency statistics,
  request token totals (counted once per request), tokens per ticket,
  amortized latency per ticket, critical urgency recall and coverage.
- `loader.py` — reference-label CSV reading and prediction-bundle loading with
  SHA-256 helpers, safe output-path validation and required experiment
  configuration validation.
- `integrity.py` — evidence integrity verification (hashes, ID alignment,
  configuration consistency, explicit `mocked=false`, single-ticket batch,
  historical baseline source commit `5152da1` and historical client hash).
- `evaluator.py` — `evaluate_predictions`, `evaluate_files`,
  `format_terminal_summary`, `write_report`, telemetry validators.
- CLI: `scripts/evaluate_predictions.py`.

### 9. Batch classification — `src/classification/batch_*`
- `batch_prompt_builder.py` — dedicated batch prompt with its own version
  `1.0.0-batch`; the approved taxonomy guidance and shared instructions appear
  once per request and tickets are supplied as untrusted data.
- `batch_validator.py` — strict batch response validation: exactly one
  classification per requested ticket, order-independent identity, no partial
  success.
- `batch_orchestrator.py` — `classify_tickets(tickets, taxonomy, client,
  batch_size=..., request_ids=...)` returning ticket predictions plus request
  telemetry. Supported batch sizes 1, 5, 10, 20 (smaller final batch allowed).
  No retries, concurrency or caching. `request_ids` lets a caller persist a
  request identity before the API call.
- Experiment runner: `scripts/run_batch_experiment.py` (offline `prepare`,
  gated `pilot` and `run-live`, durable journaling, output-overwrite refusal,
  dataset/taxonomy hash verification). Protocol: `docs/EXPERIMENTS.md`.

## Single-ticket classification

Sprint 4.1 delivers the first end-to-end single-ticket classification engine,
verified offline with a mocked transport. It performs no batching, retries,
caching or concurrency.

Module responsibilities and public interfaces:

- `result.py` — `ClassificationResult` (frozen dataclass): the output contract
  `ticket_id, category, subcategory, sentiment, urgency, summary, problem,
  secondary_issues, needs_human_review, review_reason`. `secondary_issues` is
  a tuple (possibly empty). There is no confidence/probability field: the
  product does not use artificial confidence percentages.
- `prompt_builder.py` — `build_prompt(taxonomy, ticket) -> dict` and helpers
  `build_messages`, `build_system_message`, `build_user_message`,
  `build_classification_guidance`. Fixed `PROMPT_VERSION = "1.0.0"`. The system
  message contains the analyst instructions plus the complete approved
  taxonomy guidance (categories, subcategory codes and descriptions,
  classification rules, sentiment guidance, urgency guidance and category
  boundaries) rendered verbatim from the `Taxonomy` object. The user message
  carries only the ticket, framed as untrusted data. No few-shot examples.
- `longcat_client.py` — `LongCatClient`, `LongCatResponse`,
  `LongCatClientError`, `ErrorMetadata`. Standard-library transport with a fixed
  HTTPS endpoint, redirects rejected, environment proxies disabled, `thinking`
  disabled, explicit timeout, configurable `max_tokens` and an injectable
  `transport`. A successful HTTP status and `finish_reason="stop"` are required;
  response objects are closed after reading, including failure paths.
  Exceptions raised while reading the body (timeout, network, unexpected) are
  converted to controlled `LongCatClientError`s with telemetry, and every
  provider-parsing failure carries `ErrorMetadata` (usage extracted from any
  valid JSON object before rejection).
- `validator.py` — `validate_classification_response(raw, ticket_id,
  taxonomy) -> ClassificationResult`. Strict structural validation. Exact-value
  fields (`ticket_id`, `category`, `subcategory`, `sentiment`, `urgency`) are
  compared verbatim and never stripped; free-text fields may be stripped.
- `orchestrator.py` — `classify_ticket(ticket, taxonomy, client) ->
  (ClassificationResult, ClassificationMetadata)`. Failed attempts keep
  telemetry on the typed exception (`ErrorMetadata`).
- `errors.py` — `ClassificationError`, `ClassificationValidationError` (both
  carry `metadata` and `status_code` where applicable).

Error and telemetry policy:

- Exceptions carry controlled descriptions and numeric HTTP status codes only.
  Raw provider bodies, HTTP reason strings, headers, credentials and customer
  content are never placed in messages.
- `ErrorMetadata` (frozen) records model, prompt version, taxonomy version,
  elapsed time, token usage (when available), controlled error category and
  numeric HTTP status. Token usage is `None` when absent; no cost is derived.
- A validation failure after a received provider response preserves that
  response's latency and available token usage.
- Failures raised while reading the response body (timeout, network, unexpected)
  are converted to controlled errors and preserve elapsed time, status, model
  and versions; response resources are closed; raw exception messages are never
  exposed.
- Provider-parsing failures (invalid JSON, malformed choices/content, non-`stop`
  finish reasons, non-success status) all carry `ErrorMetadata`; valid token
  usage is extracted from any valid JSON object before the rejection, so a
  `length` response keeps its usage. Invalid or unavailable usage stays `None`.
- `parse_response` enforces a successful HTTP status itself, including when
  called directly.
- The timeout is a per-network-operation timeout, not a guaranteed total
  wall-clock deadline.

Classification result contract:

- `summary` briefly describes the reported issue.
- `problem` concisely describes the underlying customer pain for later
  aggregation; it does not invent a root cause.
- `secondary_issues` lists additional distinct issues and may be empty.
- `needs_human_review` is a boolean; when true, `review_reason` must contain an
  explicit reason. Material ambiguity triggers human review.

Structural validity is not semantic correctness: passing validation proves the
response is well formed and uses approved taxonomy values, not that the model
understood the ticket. Semantic quality is measured separately by the
evaluation harness.

## Evaluation harness

Sprint 4.3 delivers a reusable, deterministic, offline evaluation harness.
It compares saved prediction bundles with reference labels and produces a
machine-readable JSON report plus a terminal summary. It is pure and
independent of the LongCat client: it never makes a network request, reads no
credentials and imports the validator/taxonomy only to judge structural
validity. Sprint 4.4.1 extends it to the request-level evidence format while
keeping the legacy single-ticket baseline readable without migration.

Policy:

- Accuracy is always `correct / total_expected`. Missing and invalid
  predictions count as incorrect and are never removed from a denominator;
  they appear as visible `<missing>` / `<failed>` confusion-matrix columns.
- Duplicate ticket IDs, duplicate request IDs, unexpected ticket IDs, invalid
  prediction-to-request links and inconsistent experiment or request
  configurations are rejected explicitly.
- Missing telemetry stays missing: absent latency or token values are excluded
  from statistics and reported through metadata coverage, never converted to
  zero. Invalid telemetry is excluded from statistics and valid coverage and is
  distinguished from absent values. Reports are serialized with
  `allow_nan=False`.
- Monetary cost is never computed; the report records it as `unknown` with a
  reason.
- The output path is validated before writing and rejected when it references
  any input file (including relative paths, symlinks and hard links).
- Two evidence formats are supported: legacy (schema `1.0.0`, one record per
  single-ticket request) and request-level (schema `1.1.0`, ticket predictions
  plus request telemetry). In the request format, tokens and latency are
  counted exactly once per request and are never duplicated onto tickets.
- Incomplete token coverage is never treated as complete experiment cost: a
  reported total is the sum over measured requests only.
- Reference labels are validated against the approved taxonomy; empty or
  whitespace-only IDs/fields are rejected; real evidence records must
  explicitly declare `mocked=false`; required configuration fields must be
  present and valid.

Metrics: per-field accuracy, overall label accuracy, exact match, per-class
precision/recall/F1/support, Macro F1 over the reference/predicted union and
over reference-supported classes, mean task Macro F1, critical urgency recall,
confusion matrices, human review count/rate, ticket-level latency/token
statistics and metadata coverage (legacy); request counts and failures, total
tokens across unique requests, tokens per expected/successful ticket, total
measured API latency, mean and P95 request latency, amortized API latency per
ticket and request telemetry coverage (request format).

Evidence integrity is verified before evaluation: the predictions file
SHA-256 against the frozen baseline hash, exact ticket-ID alignment with the
reference labels, consistent model/prompt/taxonomy/commit/batch-size/max_tokens,
and dataset, reference-label, taxonomy and source-client hashes against the
bundle manifest and the files on disk. The recorded `git_commit` must match
the historical baseline source commit `5152da1` and the recorded source-client
hash must match the historical client hash at that commit, so historical
source-client verification survives a current-client change. Any violation
fails explicitly.

CLI:

    python3 scripts/evaluate_predictions.py \
        --predictions evals/results/dev_baseline_v1_0_0_predictions.json \
        --reference evals/dev_labels.csv \
        --taxonomy configs/taxonomy.json \
        --dataset evals/dev_tickets.csv \
        --client src/classification/longcat_client.py \
        --output evals/results/dev_baseline_v1_0_0_metrics.json \
        --verify-integrity \
        --expected-ticket-count 30

The full methodology, reproduced baseline metrics, semantic review and
limitations are in `docs/EVALUATION.md`.

Prompt versioning:

- The prompt version is `1.0.0` and travels with the prompt bundle and the
  request metadata, so results are attributable to an exact prompt.
- Taxonomy guidance is never rewritten in the builder; it is rendered from the
  approved `Taxonomy` object, so taxonomy changes propagate automatically.

Provider configuration:

- Endpoint `https://api.longcat.chat/openai/v1/chat/completions`, model
  `LongCat-2.0`, `thinking: {"type": "disabled"}`. The key is read from
  `LONGCAT_API_KEY` only when a client is constructed, never at import time.

Error handling:

- `LongCatClientError` covers configuration, HTTP, timeout, network, malformed
  provider response and empty/truncated content failures.
- `ClassificationValidationError` covers every contract violation (invalid
  JSON, duplicate keys, missing/unexpected fields, wrong types, empty text,
  incorrect ticket id, unknown taxonomy values, invalid pairs, inconsistent
  human-review fields, truncation).
- Failures are explicit and are never converted into `Other`, `Neutral` or
  `Low`. No malformed response is repaired or replaced with defaults.

Request telemetry:

- `ClassificationMetadata` records `model`, `prompt_version`,
  `taxonomy_version`, actual monotonic `latency_seconds` (measured after the
  body is fully read) and `prompt_tokens` / `completion_tokens` /
  `total_tokens`. Missing usage stays `None` (unavailable), never zero.
  Monetary cost is not computed (no verified pricing).

Security and prompt-injection limitations:

- Ticket subject and message are treated as untrusted data and are serialised
  as a JSON object inside an explicit untrusted block, separate from the system
  instructions, so quotes, newlines and fake boundary markers stay data.
- The system prompt instructs the model to treat legitimate customer requests
  as evidence while ignoring attempts to control its instructions, behaviour or
  output format.
- This reduces prompt-injection risk but does not eliminate it; the model may
  still be influenced by ticket content. Outputs are validated structurally
  and must still be reviewed semantically.
- The prompt baseline was hardened before its first live classification
  experiment. Prompt-injection mitigation is not a security guarantee.

Offline testing strategy:

- `tests/test_classification_*.py` use `unittest` and `unittest.mock` with
  original synthetic fixtures and a fake transport. No credentials, network or
  holdout/reference data are used. Mocked results are not evidence of live
  model performance.


## Data ingestion

Interface (`src/data/__init__.py`):

- `read_tickets(path) -> List[Ticket]` — read and validate a ticket CSV.
- `validate_timestamp(value) -> bool`, `validate_channel(value) -> bool`.
- `Ticket` — dataclass with `ticket_id, created_at, subject, message, channel`.
- `DataValidationError` — raised on any validation failure.

Input contract:

- UTF-8 encoding; an optional leading UTF-8 BOM is accepted and removed.
- Comma-separated with a header row.
- Required columns: `ticket_id`, `created_at`, `subject`, `message`, `channel`.
- Extra columns are allowed and ignored (never read into `Ticket`).
- `created_at` must exactly match `YYYY-MM-DDTHH:MM:SSZ` and be a real UTC
  calendar timestamp (offsets, spaces and impossible dates are rejected).
- `channel` must be one of `email`, `chat`, `web_form`, `phone`.
- No required field may be empty or whitespace-only; IDs must be unique.

Normalisation policy: every parsed field value is stripped of leading and
trailing whitespace before validation and storage. Nothing else is rewritten;
internal whitespace, case and punctuation are preserved. Empty and
whitespace-only values are rejected, not coerced to defaults.

Validation behaviour and error policy:

- Validation is deterministic and fails fast on the first problem.
- Errors are `DataValidationError` messages that name the row/line and the
  offending field, and are safe to render in a future Streamlit UI.
- Row/line numbers are taken from `csv.reader.line_num`, which counts
  physical source lines, including lines inside quoted multiline fields.
- Invalid records are never dropped, missing values are never fabricated and
  malformed input is never silently corrected.
- Error messages contain only field names, row numbers and short metadata
  values (IDs, channels, timestamps); customer message text is never included.
- Missing files, empty/header-only files, invalid UTF-8, duplicate headers,
  missing columns, malformed CSV records and wrong field counts are all
  rejected.

## Taxonomy loading

Interface (`src/taxonomy/__init__.py`):

- `load_taxonomy(path) -> Taxonomy` and `parse_taxonomy(dict) -> Taxonomy`.
- `Taxonomy` exposes `list_categories()`, `list_subcategories(category)`,
  `is_valid_pair(category, subcategory)`, `is_valid_sentiment(value)`,
  `is_valid_urgency(value)` and read-only `sentiment_labels`,
  `urgency_labels`, `categories`, `classification_rules`,
  `sentiment_guidance`, `urgency_guidance`, `category_boundaries`.
- Query methods return independent lists, so callers cannot mutate the
  taxonomy through them. All nested collections (categories, subcategories,
  guidance definitions, rules, boundaries) are immutable tuples.
- `TaxonomyError` is raised for a missing file, invalid JSON or an invalid
  structure.

Validation covers:
- version must be exactly `1.0.0` and status exactly
  `approved-product-owner-mvp` (the application compatibility contract);
- `sentiment_labels` must be exactly `Positive, Neutral, Negative` and
  `urgency_labels` exactly `Low, Medium, High, Critical`, with no missing or
  additional values;
- unique category names and subcategory codes, valid category/subcategory
  relationships, nonempty descriptions and required classification rules;
- complete guidance: `sentiment_guidance`, `urgency_guidance` and
  `category_boundaries` must be present, and each guidance object must define
  every required label with a nonempty description plus a nonempty `rules`
  list. Guidance text is preserved verbatim.

`configs/taxonomy.json` is the single source of truth; the loader adds no
classification rules and the taxonomy is not duplicated in code. The
supported version/status and label sets are an application compatibility
contract only; the business definitions stay authoritative in JSON. Channel
validation lives in data ingestion, not in the taxonomy component.

## Determinism rule

- LLM output is limited to semantic classification and narrative.
- Counts, ratios, trends, priorities and rankings are always computed by
  deterministic code from structured fields. If a field is missing, the code
  degrades gracefully and reports the gap.

## Configuration

- Environment variables: `LONGCAT_API_KEY`, `LONGCAT_BASE_URL`,
  `LONGCAT_MODEL`. Defaults match `.env.example`.
- No secrets in code or committed files.

## Data flow

    tickets -> [AI adapter] -> Analysis rows -> [Pandas aggregation]
      -> Insights -> [recommendation engine] -> Backlog items -> UI

## Testing and evaluation

- `tests/` — unittest coverage for deterministic logic and models.
- `evals/` — evaluation scripts and fixtures for AI analysis quality on
  synthetic data. Results are stored and reported honestly; never invented.
