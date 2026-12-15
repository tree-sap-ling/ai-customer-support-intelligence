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

## ADR-012: Holdout dataset revised after semantic independence review

- Status: accepted (Sprint 3.3.1)
- Context: the first holdout draft passed structural checks but 24 scenarios
  were excessively similar to development examples, so it could not be
  considered independent or frozen.
- Decision: rewrite the flagged scenarios (changing circumstances, problem
  manifestations, customer context, consequences and evidence), mix scenario
  order, reassign holdout IDs, and reannotate against the clarified taxonomy.
  Keep the holdout draft separate from inputs and do not use it in development.
- Consequences: a more independent draft; still not fully blind or
  independently validated; similarity assessment is qualitative and pending
  Product Owner review.

## ADR-013: Limited taxonomy clarifications

- Status: accepted as limited clarifications (Sprint 3.3.1); final approval
  and versioning pending holdout review
- Context: the runtime taxonomy still contained an outdated sentiment rule, a
  misleading polite-blocking rule and a ticket-specific D0006 instruction.
- Decision: define sentiment as explicitly expressed emotional evaluation;
  state that a polite blocking report may be Neutral sentiment and Critical
  urgency; state that unknown workaround availability does not automatically
  prevent Critical when impact is severe; add category boundaries (login vs
  recovery; lag vs stopped sync; wrong report values vs stale data; import
  export failure vs new export request; security incident vs data request);
  remove the D0006 rule from runtime guidance while preserving the approved
  label and adjudication history.
- Consequences: clearer, more reproducible annotation; no approved development
  label changed; final taxonomy approval still pending.

## ADR-014: Holdout freeze at v1.0.0 with two evaluation subsets

- Status: accepted (Sprint 3.3.2)
- Context: the Product Owner approved the final holdout adjudication, both
  evaluation views and completion of dataset preparation.
- Decision: freeze the holdout at v1.0.0 with the final adjudicated labels,
  version the taxonomy to 1.0.0 (Product Owner-approved for the MVP), and
  define `full_holdout` (60, primary) and `reduced_overlap` (50, secondary,
  pre-registered exclusions). Record integrity hashes in
  `evals/holdout_manifest.json`.
- Consequences: a versioned integrity contract; future changes require an
  explicitly approved new dataset version; full holdout remains the headline
  benchmark and the reduced subset is a sensitivity analysis only.

## ADR-015: Taxonomy version 1.0.0 approval separate from dataset status

- Status: accepted (Sprint 3.3.2)
- Context: the taxonomy had accumulated clarifications but was still marked
  draft, while dataset labels had a separate review status.
- Decision: mark taxonomy version 1.0.0 as Product Owner-approved for the MVP,
  distinguish taxonomy approval from dataset annotation status, and remove
  ticket-specific references (D0006) from runtime taxonomy rules while keeping
  the approved development labels and adjudication history in evaluation
  artifacts.
- Consequences: an approved, versioned classification scheme; dataset labels
  can be referenced independently without implying the taxonomy is draft.

## ADR-016: Deterministic, fail-fast CSV ingestion with explicit extra-column and BOM policy

- Status: accepted (Sprint 3.4)
- Context: the classifier needs a reliable, reusable ingestion step before any
  AI work, and invalid input must not silently produce partial or fabricated
  data.
- Decision: extend `src/data/__init__.py` rather than rewrite it. Validate
  deterministically and fail fast on the first problem, raising
  `DataValidationError` with the row/field where possible. Allow extra CSV
  columns (ignored) and accept one leading UTF-8 BOM. Never drop invalid
  records, fabricate values or auto-correct input. Canonical timestamp is
  exactly `YYYY-MM-DDTHH:MM:SSZ` with calendar validity enforced.
- Consequences: predictable, UI-safe errors; stricter input contract; extra
  columns are tolerated but renamed required columns are rejected.

## ADR-017: Taxonomy loaded from configs, not duplicated in code

- Status: accepted (Sprint 3.4)
- Context: classification values must have one authoritative source and be
  reusable without Streamlit or the LLM provider.
- Decision: `src/taxonomy/` loads and validates `configs/taxonomy.json` and
  exposes query helpers (`list_categories`, `list_subcategories`,
  `is_valid_pair`, `is_valid_sentiment`, `is_valid_urgency`). No taxonomy
  values are duplicated in Python constants; the loader adds no rules.
- Consequences: single source of truth; taxonomy changes are data changes;
  structural validity is enforced at load time.

## ADR-018: Offline unittest coverage with in-test fixtures

- Status: accepted (Sprint 3.4)
- Context: ingestion and taxonomy must be verified without holdout/reference
  data or new dependencies.
- Decision: cover valid input and the important failure cases with Python
  standard library unittest and small temporary/in-test fixtures; keep the
  existing probe tests intact.
- Consequences: dependency-free, deterministic verification; no evaluation
  data leaks into tests.

## ADR-019: Complete taxonomy guidance, MVP compatibility contract and immutable taxonomy objects

- Status: accepted (Sprint 3.4.1)
- Context: the runtime taxonomy silently dropped the approved sentiment
  definitions, urgency definitions and category boundaries, so the future
  prompt builder could not access the full classification guidance. The
  loader also accepted any version, status and label values, and its nested
  collections were mutable.
- Decision: extend (not rewrite) `src/taxonomy/` to parse and validate
  `sentiment_guidance`, `urgency_guidance` and `category_boundaries`,
  preserving all definitions and rules verbatim. Enforce the application
  compatibility contract — version `1.0.0`, status
  `approved-product-owner-mvp`, exactly `Positive/Neutral/Negative` and
  `Low/Medium/High/Critical` — as runtime constants, while keeping
  `configs/taxonomy.json` the authoritative source of business definitions.
  Make nested collections immutable tuples, remove the duplicate channel
  validator (channel validation belongs to ingestion) and keep query methods
  returning independent lists.
- Consequences: the complete approved guidance is available to the prompt
  builder; unsupported taxonomy metadata and label sets are rejected at load
  time; callers cannot mutate loaded taxonomy objects; taxonomy changes
  remain data changes.

## ADR-020: Physical line tracking in CSV validation

- Status: accepted (Sprint 3.4.1)
- Context: row numbers were derived from a row counter, so an invalid record
  following a quoted multiline record was reported at the wrong physical line.
- Decision: use `csv.reader.line_num` as the single source of physical line
  numbers in `src/data/__init__.py`, and document the leading/trailing
  whitespace normalisation policy.
- Consequences: row/line references in validation errors match the real source
  file; no change to validation semantics or the demo generator.
