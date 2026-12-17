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

## ADR-021: Versioned, taxonomy-driven single-ticket prompt with untrusted ticket framing

- Status: accepted (Sprint 4.1)
- Context: the first classifier prompt must carry the complete approved
  taxonomy guidance without duplicating it, and ticket text is untrusted
  customer content that could contain instructions.
- Decision: build the prompt from the validated `Taxonomy` object only, keep
  system instructions separate from the ticket, fence the ticket in an explicit
  untrusted block, instruct the model to ignore embedded instructions, fix the
  prompt version at `1.0.0` and omit few-shot examples from the baseline.
  Require exactly one JSON object and exact `ticket_id` correspondence, and
  forbid invented facts, causes, impact and workarounds.
- Consequences: single source of truth for guidance; prompt behaviour is
  reviewable and versionable; prompt-injection risk is reduced but not
  eliminated; the baseline is intentionally example-free.

## ADR-022: Explicit failure over default classification

- Status: accepted (Sprint 4.1)
- Context: malformed or non-conforming model output must not silently become a
  plausible-looking label, and structural validity must not be confused with
  semantic correctness.
- Decision: validate strictly and raise distinct exception types for transport
  failures (`LongCatClientError`) and contract violations
  (`ClassificationValidationError`). Never repair a response, never substitute
  defaults, and never convert a failure into `Other`/`Neutral`/`Low`. Record
  token usage as unavailable (`None`) when absent, and compute no cost.
- Consequences: failures are explicit and distinguishable; no fabricated labels
  or metrics; semantic quality remains a separate evaluation concern.

## ADR-023: Controlled exception messages and exact taxonomy values

- Status: accepted (Sprint 4.1.1)
- Context: exception messages echoed model values, unexpected/duplicate JSON key
  names and HTTP reason strings, and exact taxonomy values were stripped before
  comparison, so padded identifiers could pass.
- Decision: report controlled error descriptions and numeric HTTP status codes
  only; never echo model-generated values, key names, provider bodies, headers,
  credentials or customer text. Compare `ticket_id`, `category`, `subcategory`,
  `sentiment` and `urgency` verbatim (no stripping/normalisation); stripping is
  permitted only for free-text descriptions and is documented.
- Consequences: no sensitive data or untrusted content in messages; stricter,
  more predictable value contract; free-text handling stays convenient.

## ADR-024: Hardened HTTP handling, proxies off, failure telemetry

- Status: accepted (Sprint 4.1.1)
- Context: responses with a non-success status or a non-`stop` finish reason
  could be treated as successful, response/error resources could leak, and
  environment proxies could reroute the credential; failed attempts lost their
  telemetry.
- Decision: require a 2xx status and `finish_reason="stop"`; reject length,
  content_filter, tool_calls, missing and unsupported reasons explicitly; close
  responses (and HTTPError resources) on all paths; disable environment-derived
  proxies while keeping the fixed endpoint, TLS verification and redirect
  rejection; attach immutable `ErrorMetadata` (model, prompt version, taxonomy
  version, elapsed time, token usage when available, controlled error category,
  numeric HTTP status) to typed exceptions, preserving provider latency and
  usage when a response was received.
- Consequences: failures are explicit and resource-safe; telemetry survives
  validation failures; the timeout remains a per-operation timeout, documented
  as such; no fabricated usage or cost.

## ADR-025: JSON-framed untrusted ticket, hardened before first live run

- Status: accepted (Sprint 4.1.1)
- Context: ticket text was framed with plain delimiters, so quotes, newlines or
  fake boundary markers inside customer content could be mistaken for prompt
  structure; the baseline had not yet run live.
- Decision: serialise `ticket_id`, `subject` and `message` as a JSON object in
  the separate user message; keep system instructions and approved guidance
  separate; instruct the model to treat legitimate customer requests as
  evidence while ignoring attempts to control its instructions, behaviour or
  output format; keep prompt version 1.0.0 because the baseline is uncommitted
  and pre-inference.
- Consequences: untrusted content stays structured data; injection risk reduced
  but not eliminated; the hardened baseline is the first live experiment.

## ADR-026: Controlled errors for body reads and parser telemetry

- Status: accepted (Sprint 4.1.2)
- Context: the architect reproduced three defects: an exception raised by
  `response.read()` escaped as a raw `TimeoutError` without metadata; provider
  parsing failures (notably `finish_reason="length"` with valid usage) lost all
  telemetry; and `parse_response` ignored its `status` argument.
- Decision: run `_read_body` inside the exception-handling block and convert
  read timeouts, network and unexpected failures into controlled
  `LongCatClientError`s with `ErrorMetadata`, closing the response and never
  exposing raw messages. Make every `parse_response` failure carry
  `ErrorMetadata`, extracting valid token usage from any valid JSON object
  before rejecting malformed choices, content or finish reasons; keep invalid or
  unavailable usage as `None`; and enforce a successful HTTP status inside
  `parse_response` itself (missing, non-int and non-2xx rejected) while
  preserving the client's existing status check.
- Consequences: all failure paths are explicit, resource-safe and telemetry-rich;
  no usage or cost is fabricated; latency, model, versions and status survive
  both read and parse failures.

## ADR-027: Offline, deterministic, provider-independent evaluation harness

- Status: accepted (Sprint 4.3)
- Context: the first real development baseline had to be evaluated reproducibly
  and independently of the LongCat client, and the frozen evidence had to be
  protected from silent modification.
- Decision: add `src/evaluation/` (standard library only) with pure metric
  functions, reference/bundle loaders, evidence-integrity verification and an
  evaluator that imports the validator/taxonomy only for structural validity.
  Accuracy denominators always use total expected tickets; missing and invalid
  predictions count as incorrect and stay visible as `<missing>`/`<failed>`
  confusion-matrix columns. Missing telemetry stays missing and is never
  converted to zero. Monetary cost is never computed. Duplicate IDs,
  unexpected IDs and inconsistent experiment configurations are rejected.
  The frozen baseline predictions hash is recorded as an integrity constant.
- Consequences: reproducible, auditable evaluation independent of the network
  and credentials; the baseline is reproduced exactly from saved evidence;
  the harness is reusable for the future batch-size experiment and holdout.

## ADR-028: Missing and invalid predictions count as incorrect

- Status: accepted (Sprint 4.3)
- Context: a ticket can be absent from the prediction bundle or fail validation,
  and silently dropping it would inflate quality metrics.
- Decision: missing predictions count as incorrect in every quality metric and
  are reported separately; failed predictions are counted as incorrect and
  shown as `<failed>` columns. Structural validity uses records present as its
  denominator, while quality metrics use total expected tickets.
- Consequences: honest, conservative quality reporting; the gap between
  structural validity and accuracy is visible rather than hidden.

## ADR-029: Semantic review recorded as subjective, not ground truth

- Status: accepted (Sprint 4.3)
- Context: a ChatGPT-assisted semantic review of the development predictions
  was performed retrospectively, and it must not be confused with the
  deterministic classification metrics.
- Decision: document the rubric, results (Pass 18 / Minor 12 / Major 0) and
  findings in `docs/EVALUATION.md`; state explicitly that the rubric was
  defined retrospectively, is not independently validated human ground truth,
  and that human review accuracy cannot be established because corresponding
  reference annotations do not exist.
- Consequences: the semantic review is clearly separated from deterministically
  calculated metrics, real API telemetry and future improvement hypotheses.

## ADR-030: Evaluation harness hardening before commit

- Status: accepted (Sprint 4.3.1)
- Context: architect review identified six hardening gaps in the first
  evaluator: unsafe output paths could overwrite inputs, telemetry validation
  was too loose, batch sizes were not rejected, reference/input validation was
  incomplete, confusion matrices could drop entries through zip truncation, and
  reports could theoretically contain NaN/Infinity.
- Decision:
  - Validate the CLI output path against every input (relative paths, symlinks
    and hard links) and reject unsafe paths before writing.
  - Accept latency only as a finite nonnegative number and token counts only
    as nonnegative integers, excluding booleans; invalid telemetry is excluded
    from statistics and from valid coverage and is distinguished from absent
    values. Serialize reports with `allow_nan=False`.
  - Reject `batch_size` greater than 1 explicitly: the current evidence format
    is single-ticket only and request-level telemetry is not yet supported.
    Batch telemetry will require request-level accounting in Sprint 4.4.
  - Validate reference IDs/fields (reject empty and whitespace-only), validate
    reference labels and category/subcategory pairs against the taxonomy, reject
    empty reference mappings, require explicit `mocked=false`, and require
    valid required experiment configuration fields rather than accepting
    consistently absent values.
  - Normalize `None` predictions to the missing sentinel, reject mismatched
    sequence lengths, and ensure every expected ticket contributes exactly one
    confusion-matrix entry per field. Macro F1 definitions are unchanged.
- Consequences: the frozen baseline is protected from accidental overwrite;
  invalid telemetry cannot inflate metrics; the baseline reproduction is
  unchanged; batch experiments remain explicitly out of scope until Sprint 4.4.

## ADR-031: Batch classification with request-level telemetry

- Status: accepted (Sprint 4.4.1)
- Context: the controlled batch-size experiment (1, 5, 10, 20) needs a batch
  prompt, strict batch validation and request-level telemetry, without changing
  the existing single-ticket prompt v1.0.0 or the frozen baseline evidence.
- Decision:
  - Add a dedicated batch prompt builder with its own version `1.0.0-batch`.
    The approved taxonomy guidance and shared instructions appear once per
    request; tickets are supplied as untrusted data; each ticket is classified
    independently; the response must be one JSON object with a single
    `classifications` array containing exactly one classification per ticket.
  - Add a strict batch validator that establishes identity by `ticket_id`,
    accepts reordered responses, and rejects missing, duplicate, unexpected or
    malformed results. An invalid response never becomes a partial success.
  - Add `classify_tickets(...)` returning ticket predictions plus one
    `RequestTelemetry` per request. Supported batch sizes 1, 5, 10, 20 with a
    smaller final batch. No retries, concurrency or caching.
  - Tokens and latency belong to the request and are never duplicated onto
    ticket records. Failed requests are recorded exactly once.
  - Extend the evaluation harness with a request-level evidence format
    (schema `1.1.0`) alongside the legacy single-ticket format, and compute
    quality at ticket level and performance at request level.
- Consequences: batch experiments become attributable and auditable; the
  single-ticket prompt and baseline are unchanged; amortized latency is
  explicitly distinguished from per-ticket response latency; provider limits
  remain unverified and monetary cost stays unknown.

## ADR-032: Historical baseline provenance anchor at commit 5152da1

- Status: accepted (Sprint 4.4.1)
- Context: the deferred architect finding required preserving historical
  source-client verification if the current client changes, without replacing
  historical expected hashes with current source hashes.
- Decision: record the baseline source commit `5152da1` and the historical
  `longcat_client.py` SHA-256 at that commit as provenance constants, and verify
  the bundle's declared `git_commit` and `client_sha256` against them. The
  frozen baseline predictions hash and all other expected hashes are unchanged.
- Consequences: the baseline remains verifiable against its historical source
  even if the current client evolves; historical hashes are never overwritten.

## ADR-033: Batch experiment integrity and safe live execution

- Status: accepted (Sprint 4.4.1)
- Context: architect review blocked live execution until file-level format
  support, request-to-ticket integrity, safe output handling, durable
  journaling, a five-ticket pilot and provenance recording were addressed.
- Decision:
  - `read_prediction_bundle` accepts both legacy (`records`) and request-level
    (`requests` + `tickets`) shapes; the CLI evaluates both.
  - Request-to-ticket integrity is enforced through an explicit ownership map:
    unique request IDs, unique attempted tickets, correct prediction links,
    matching request/ticket statuses, `actual_batch_size` equal to the requested
    count, finite positive consistent `timeout_seconds`, and consistent error
    categories. Real request-level evidence must declare `mocked=false`.
  - Runners refuse to overwrite any existing output artifact (including
    symlink and hard link) and check output availability before any API call.
  - Durable request-level journaling persists a started state before each API
    call and the completed/failed outcome immediately after; interrupted
    requests stay in the started state and are never treated as successful or
    repeated. No retries, fallback, resume, concurrency or caching.
  - A five-ticket pilot (D0001..D0005) runs exactly one batch-5 request, saved
    separately, and is never reported as full-development accuracy.
  - Live execution is restricted to the approved development dataset and
    taxonomy, verified against committed baseline provenance; holdout files are
    never opened; reference labels are joined only offline.
  - The runner rejects invalid `batch_size` types (booleans and non-integers)
    before sending any request.
- Consequences: live batch execution is safe and auditable; invalid evidence is
  rejected explicitly; historical evidence and hashes are preserved.

## ADR-034: Offline, reproducible batch-size comparison

- Status: accepted (Sprint 4.4.1d)
- Context: the real development batch experiments (1, 5, 10, 20) needed a
  reproducible offline analysis suitable for publishing, without modifying the
  saved evidence.
- Decision: add `scripts/compare_batch_experiments.py` and
  `tests/test_batch_comparison.py`. The script verifies `manifest.json` hashes,
  provenance consistency, request-ticket links and the pilot/remainder merge;
  reproduces all metrics through the existing evaluation harness; and writes
  `comparison.json` with quality, request counts, tokens, latency, relative
  changes and Critical urgency precision/recall. It refuses to overwrite an
  existing output.
- Consequences: the comparison is deterministic and auditable; the frozen
  evidence stays untouched; batch 20 is reported as the most promising tested
  variant, not a production default; monetary cost stays unknown.
