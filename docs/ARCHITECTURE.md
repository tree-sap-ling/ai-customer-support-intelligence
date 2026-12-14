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

- `tests/` — pytest unit tests for deterministic logic and models.
- `evals/` — evaluation scripts and fixtures for AI analysis quality on
  synthetic data. Results are stored and reported honestly; never invented.
