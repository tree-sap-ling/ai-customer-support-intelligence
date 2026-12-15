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
