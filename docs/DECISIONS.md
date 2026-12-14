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

## ADR-009: Sentiment is explicit evaluation, urgency is business impact

- Status: accepted (Sprint 3.2.1)
- Context: AI annotators disagreed on sentiment (23/30) and urgency (23/30);
  disagreement concentrated on whether polite framing, routine gratitude and
  factual problem reports imply Positive/Negative sentiment, and on how to
  weigh blockage, scope and workarounds for urgency.
- Decision: define sentiment as the customer's expressed emotional evaluation
  (greetings, politeness and routine thanks do not imply Positive; reporting a
  problem does not imply Negative; positive expectations about a future feature
  do not imply satisfaction with the existing product; mixed sentiment uses the
  dominant evaluation, otherwise Neutral). Define urgency by business impact
  (blockage, scope, workaround, duration, time sensitivity), never by tone;
  financial/security impact can raise urgency with few users; do not assume
  missing facts; flag ambiguous cases for human review.
- Consequences: sharper, more reproducible labels; two annotation axes remain
  independent; annotators must judge impact rather than mood.

## ADR-010: Human adjudication of AI annotations with preserved history

- Status: accepted (Sprint 3.2.1)
- Context: two AI annotators produced labels and disagreed on 14 fields; the
  Product Owner resolved the disagreements.
- Decision: preserve the original Hermes labels and the alternative ChatGPT
  review as immutable snapshots, record every disputed field in
  `evals/annotations/dev_adjudication.csv`, apply the Product Owner's explicit
  decisions to `evals/dev_labels.csv`, and mark explanatory rationales as
  proposed rather than attributing them to the Product Owner. D0006 explicitly
  retains Medium urgency with no invented rationale.
- Consequences: auditable annotation lineage; regeneration cannot silently
  revert adjudication; unanimous fields were not independently human-reviewed,
  which is recorded as a limitation.

## ADR-011: Reference label versioning and leakage prevention

- Status: accepted (Sprint 3.2.1)
- Context: labels must be reproducible and must not leak into inputs.
- Decision: keep the original snapshot, alternative review, adjudication log and
  current reference labels as separate files; keep labels out of the ticket
  input file; keep demo, development and (future) holdout datasets disjoint;
  `scripts/build_dev_dataset.py` writes the approved labels.
- Consequences: regeneration is deterministic and preserves adjudication; a
  future holdout can remain untouched; evaluation can be reported honestly.
