# Architecture Decision Records

Each significant decision gets an entry below.

---

## ADR-001: LLM only for semantic analysis, deterministic code for metrics

- Status: accepted
- Context: LLM output is non-deterministic; metrics and prioritisation must
  be reproducible and auditable.
- Decision: restrict the LLM to per-ticket semantic classification and
  narrative. All counts, ratios, trends, rankings and priorities are computed
  with Pandas/deterministic Python.
- Consequences: reproducible metrics; lower cost; LLM errors cannot corrupt
  aggregation. Semantic fields need validation and fallback handling.

## ADR-002: Three-layer separation (UI / services / AI adapter)

- Status: accepted
- Context: Streamlit apps tend to mix UI, logic and API calls.
- Decision: UI, business logic and AI integration live in separate modules
  with one-directional dependencies.
- Consequences: testable services, swappable UI/provider, clearer reasoning.

## ADR-003: Local SQLite, no external services

- Status: accepted
- Context: early stage, synthetic data, single user.
- Decision: persist tickets, analyses, insights in a local SQLite file.
- Consequences: zero infrastructure; not suited to multi-user production
  without revisiting this decision.

## ADR-004: Secrets from environment only

- Status: accepted
- Context: security constraint; credentials must never be stored.
- Decision: read `LONGCAT_API_KEY` from the environment at runtime; never log
  it; never create real `.env` files; `.env.example` is the only template.
- Consequences: safe by default; local setup requires exporting the key.

## ADR-005: Standard-library-only connectivity probe

- Status: accepted
- Context: verify API connectivity before building the full client, without
  installing dependencies.
- Decision: `scripts/probe_longcat.py` uses only `urllib.request` and reads the
  key from the environment. It reports HTTP status, response content, elapsed
  time and token usage, and never prints credentials.
- Consequences: no install step for the first check; probe is not a client.

## ADR-006: Prompt templates in version control

- Status: accepted
- Context: prompts are part of the product behaviour.
- Decision: store prompts as text files under `prompts/` and version them.
- Consequences: reviewable diffs and easy rollback of analysis behaviour.

## ADR-007: Probe hardening — fixed endpoint, no redirects, strict validation

- Status: accepted (Sprint 2)
- Context: the connectivity probe sends a real credential and is the first
  manual integration step, so it must be safe and its result trustworthy.
- Decision:
  - Fixed HTTPS endpoint and model; no user-overridable base URL for the probe.
  - Automatic HTTP redirects disabled so the credential is never sent to an
    alternative host.
  - Thinking explicitly disabled to keep the probe deterministic and cheap.
  - Latency measured after the full body is read (end-to-end).
  - Non-zero exit for any HTTP/network/validation failure, including content
    that does not strip to `OK`.
  - Token usage reported as `unavailable` when absent; never fabricated.
  - Raw error bodies, API keys and authorization headers never printed.
- Consequences: safe, auditable connectivity check; failures are explicit;
  secrets cannot leak through redirects or error dumps.

## ADR-008: Offline unit tests with mocks, no network in CI

- Status: accepted (Sprint 2)
- Context: the probe must be verified without credentials or network access.
- Decision: cover success, HTTP error, timeout, invalid JSON, missing content,
  missing usage, unexpected content and redirect rejection using unittest and
  mocks only.
- Consequences: deterministic, dependency-free verification; the real API is
  exercised only by a manual, user-approved run.

