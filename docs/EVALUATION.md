# Evaluation Methodology

Status: current as of Sprint 4.3 (development baseline evaluated offline; holdout
frozen at v1.0.0 and still unused for inference and configuration selection).
This document describes how the project's datasets are built, annotated,
adjudicated and evaluated. It records what has actually been done and what
remains future work.

## 1. Datasets

### Demo dataset — `data/demo_tickets.csv`
- 200 fictional tickets generated reproducibly by `src/data/__init__.py`
  (fixed seed `20260314`, standard library only).
- No classification labels. Used for UI development, ingestion testing and
  manual inspection only.
- Not a benchmark.

### Development dataset — `evals/dev_tickets.csv` + `evals/dev_labels.csv`
- 30 independently authored fictional tickets with draft expected
  classifications (`category`, `subcategory`, `sentiment`, `urgency`).
- Used to develop and tune prompts and to sanity-check the classifier.
- Labels are draft annotations, pending Product Owner review. They are **not**
  final unbiased ground truth.

### Holdout dataset — `evals/holdout_tickets.csv` + `evals/holdout_labels.csv`
- 60 fictional tickets with reference annotations
  (`category`, `subcategory`, `sentiment`, `urgency`).
- Version 1.0.0, **frozen** (`evals/holdout_manifest.json`). The original
  Sprint 3.3 draft was revised in Sprint 3.3.1 after 24 scenarios were found
  excessively similar to development examples; the Product Owner then approved
  the final adjudication in Sprint 3.3.2.
- Annotation history is preserved: `evals/annotations/holdout_labels_hermes_draft.csv`
  (original), `holdout_labels_chatgpt_review.csv` (alternative),
  `holdout_adjudication.csv` (34 disputed fields). Agreement metrics are in
  `evals/results/holdout_annotation_agreement.json`.
- Reference annotations must not be used for prompt development, few-shot
  examples, model selection, classifier implementation, threshold tuning or
  error-driven optimization before final evaluation.

## 2. Taxonomy and annotation guidelines

- Machine-readable taxonomy: `configs/taxonomy.json`. Human-readable:
  `docs/TAXONOMY.md`.
- Eight categories with stable subcategory codes. Sentiment (Positive /
  Neutral / Negative) and urgency (Low / Medium / High / Critical) are
  independent axes.
- Revised sentiment definitions: explicit emotional evaluation only; polite
  framing, routine gratitude, factual problem reports and positive
  expectations about future features do not by themselves set Positive or
  Negative.
- Revised urgency definitions: business impact (blockage, scope, workaround,
  duration, time sensitivity), not emotional tone. Financial/security impact
  can raise urgency even with few users.

## 3. Original AI-assisted annotation

- The initial labels were produced by an AI assistant (Hermes) from the
  ticket text. They are preserved verbatim in
  `evals/annotations/dev_labels_hermes_draft.csv`.

## 4. Alternative AI-assisted annotation review

- A second AI assistant (ChatGPT) reviewed the original labels and proposed
  alternative values for a subset of fields. These alternatives are
  reconstructed from the preserved Hermes labels and stored in
  `evals/annotations/dev_labels_chatgpt_review.csv`.
- The review was **not fully blind**: the reviewer saw the original labels.

## 5. Inter-annotator agreement

Metrics are computed from the two preserved annotation files (Hermes original
vs ChatGPT review), **before** human adjudication, in
`evals/results/dev_annotation_agreement.json`.

Actual pre-adjudication results (30 tickets, 4 fields = 120 comparisons):

- Category agreement: 30/30 (kappa 1.0)
- Subcategory agreement: 30/30 (kappa 1.0)
- Sentiment agreement: 23/30 (kappa ≈ 0.603)
- Urgency agreement: 23/30 (kappa ≈ 0.682)
- Overall field agreement: 106/120
- Exact ticket agreement: 17/30
- Disputed fields: 14; disputed tickets: 13

Kappa is unweighted Cohen's kappa, computed with the Python standard library
using explicit label ordering. Sentiment and urgency confusion matrices are
included in the JSON with explicit label ordering. Category/subcategory
agreement was complete, so only diagonal counts are recorded for them.

## 6. Human adjudication

- The Product Owner reviewed the 14 disputed fields and resolved each one.
- The approved final decisions are applied in `evals/dev_labels.csv` (the
  reference labels) and recorded in `evals/annotations/dev_adjudication.csv`.
- Fields where both annotators agreed were **not** independently human-reviewed
  one by one.
- Proposed explanatory rationales are marked as proposed and are never
  attributed to the Product Owner. For D0006 the Product Owner explicitly
  retained Medium urgency; no rationale is invented for that decision.
- Post-adjudication, 13 fields changed relative to the original Hermes labels,
  across 12 tickets. Categories and subcategories were unchanged.

## 7. Reference label versioning

- `evals/annotations/dev_labels_hermes_draft.csv` — original snapshot, kept
  unchanged.
- `evals/annotations/dev_labels_chatgpt_review.csv` — alternative review.
- `evals/annotations/dev_adjudication.csv` — per-field decision log.
- `evals/dev_labels.csv` — current reference labels (post-adjudication).
- `scripts/build_dev_dataset.py` now writes the approved labels, so
  regenerating the dataset does not revert adjudication.

## 8. Data leakage prevention

- Demo, development and holdout datasets are disjoint in ID and text.
- Labels are never placed in the ticket input file.
- No real customer data; all content is fictional.
- Regenerating the development dataset does not change its tickets or labels.
- The same engineering agent authored the development and holdout datasets and
  may later participate in implementation, so the holdout evaluation is
  procedurally separated rather than guaranteed to be fully blind or
  independent. The holdout labels are not used during development.

## 9. Holdout annotation and adjudication

### Holdout agreement (pre-adjudication)
Computed from the preserved Hermes draft and frozen ChatGPT alternative
(`evals/results/holdout_annotation_agreement.json`), 60 tickets, 240 field
comparisons:

- Category 55/60 (kappa ≈ 0.903723); subcategory 52/60 (≈ 0.862739).
- Sentiment 51/60 (≈ 0.695603); urgency 48/60 (≈ 0.707674).
- Overall field agreement 206/240; exact ticket agreement 35/60.
- Disputed fields 34; disputed tickets 25.

### Holdout adjudication
- The Product Owner approved final decisions for the 25 disputed tickets.
- The final reference labels start from the ChatGPT alternative and apply three
  approved field exceptions (H0007 subcategory, H0021 category and subcategory).
- 31 fields changed versus the original Hermes draft; 3 disputed fields retain
  the Hermes value; 25 tickets modified.
- Rationales are architect-proposed explanations accompanying Product
  Owner-approved labels, not verbatim Product Owner wording.

## 10. Frozen holdout subsets

- `full_holdout`: all 60 tickets; the primary reported benchmark.
- `reduced_overlap`: 50 tickets, a secondary sensitivity analysis excluding the
  ten pre-registered IDs (H0011, H0014, H0020, H0022, H0024, H0034, H0036,
  H0041, H0051, H0054). It is not an independent holdout; both subsets share
  records. Full results are primary; reduced-overlap is secondary, and the
  better-looking subset is never chosen as the headline.

## 11. Evaluation protocol

- Use development data for prompt development, model selection, error analysis,
  batch-size selection and optimisation.
- Do not use holdout examples, reference labels or adjudication notes for
  classifier implementation or prompt construction.
- Freeze the chosen model configuration, prompt version and evaluation protocol
  before final holdout evaluation.
- Run the classifier on input tickets only; join predictions with reference
  labels exclusively inside the evaluation process.
- Report accuracy, macro F1, per-class precision, recall, F1 and support, and
  exact ticket match. Count missing or invalid predictions as failures.
- When comparing subsets, additionally report metrics over common supported
  classes.
- Any tuning based on holdout results compromises its status as an unseen
  final evaluation set.
- Future classifier implementation should begin in a fresh Hermes session
  without holdout examples or annotations in context; this reduces context
  leakage but is not complete access isolation.
- The two historical holdout preparation scripts (`scripts/adjudicate_holdout.py`
  and `scripts/freeze_holdout.py`) contain reference annotation information.
  They must not be used by classifier runtime, prompt construction, model
  selection or optimisation. The frozen artifacts cannot be regenerated or
  overwritten by these historical scripts; both refuse to run once the freeze
  manifest exists, and a future dataset version requires explicit Product
  Owner approval. These guards prevent accidental regeneration; they are not
  an access-control or security boundary.

## 12. Offline evaluation harness

Sprint 4.3 delivers the reusable, deterministic, offline evaluation harness in
`src/evaluation/` (standard library only) and the CLI
`scripts/evaluate_predictions.py`.

### 12.1 Design principles

- Deterministic: the same inputs always produce the same report. The harness
  contains no randomness, no network and no provider dependency.
- Independent of the LongCat client: it imports the validator and taxonomy for
  structural validity only and never constructs or calls a client.
- Two evidence formats are supported:
  - **legacy** (schema `1.0.0`) — the frozen single-ticket baseline, read
    without migration or modification;
  - **request** (schema `1.1.0`) — ticket-level predictions plus request-level
    telemetry, with tokens and latency counted once per request.
- Missing and invalid predictions count as incorrect in every quality metric.
  They are never removed from a denominator; they appear as the visible
  `<missing>` / `<failed>` columns in confusion matrices.
- Missing telemetry stays missing: absent latency or token values are excluded
  from statistics and reported through metadata coverage; they are never
  converted to zero. Invalid telemetry (non-finite, negative or wrongly typed
  values) is excluded from statistics and from valid coverage, and is
  distinguished from absent values. Reports are serialized with
  `allow_nan=False` so they can never contain `NaN` or `Infinity`.
- Monetary cost is never computed. No verified pricing data exists, so the
  report records cost as `unknown` with a reason.
- The output path is checked before writing and rejected when it references
  any input file, including through relative paths, symlinks or hard links.
- Duplicate request IDs, invalid prediction-to-request links and inconsistent
  request configuration are rejected explicitly.
- Reference labels are validated against the approved taxonomy; empty or
  whitespace-only reference IDs/fields are rejected; real evidence records
  must explicitly declare `mocked=false`; required experiment configuration
  fields must be present and valid.
- Incomplete token coverage is never treated as complete experiment cost: a
  reported total is the sum over measured requests only.
- Reference mappings supplied directly to the public evaluator are validated
  against the approved taxonomy (IDs, fields, category/subcategory pairs,
  sentiment and urgency), not only CSV-based entry points.
- Standalone legacy integrity verification checks cross-record configuration
  consistency.
- Request-to-ticket integrity is enforced: each ticket is requested by at most
  one request, each prediction is linked to the request that requested it, and
  request and ticket statuses must agree. `actual_batch_size` must equal the
  number of requested tickets, `timeout_seconds` must be a finite positive
  number consistent across requests, and a failed request must carry a
  controlled error category while a successful request must not.
- Low-level confusion matrices keep every expected observation visible and
  reject mismatched sequence lengths instead of truncating through zip.

### 12.2 Metrics

- Accuracy per field and overall label accuracy: `correct / total`, with
  `total` = tickets × 4 classification fields.
- Exact match: tickets where all four classification fields match.
- Per-class precision, recall, F1 and support.
- Macro F1 over the union of reference and predicted classes (the headline
  `macro_f1`), and Macro F1 over reference-supported classes.
- Mean of the four task-level Macro F1 scores.
- Confusion matrices with reference labels as rows and predicted labels as
  columns.
- Human review flag count and rate.
- Latency: count, sum, mean, median, minimum, maximum and P95
  (nearest-rank: `ceil(0.95 * n)`).
- Token statistics: input, output and total, with count, sum, mean, median,
  minimum and maximum.
- Metadata coverage: per-field present/total and rate for telemetry and request
  configuration.
- Request-level telemetry (schema `1.1.0`): request counts and failures, total
  tokens across unique requests, tokens per expected ticket, tokens per
  successfully classified ticket, total measured API latency, mean and P95
  request latency, and amortized API latency per ticket. Amortized latency is
  total request latency divided by expected tickets and is clearly distinguished
  from the latency of an individual ticket response.
- Critical urgency recall: recall for the `Critical` urgency class, computed at
  ticket level with missing and failed predictions counted as not Critical.
- Attempted vs expected ticket counts: attempted counts report the tickets that
  were part of a performed request; expected counts report the full reference
  set. Missing (unattempted) tickets stay visible and count as incorrect in
  quality metrics.
- Complete vs partial telemetry: a token/latency total is marked complete only
  when every request was measured; otherwise it is partial and is never treated
  as complete experiment cost or used to claim full-experiment savings.

### 12.3 Evidence integrity

Before evaluation the harness can verify the saved prediction bundle:

- the predictions file SHA-256 matches the frozen baseline hash
  `b73f7c3d0d2883a91b7b745986d9a5b8b876716ade680ac716ec18bf9586909e`;
- exactly the expected number of unique ticket IDs;
- exact alignment with the reference label IDs (no missing, no unexpected);
- consistent model, prompt version, taxonomy version, git commit, batch size
  and `max_tokens` across records;
- dataset, reference-label, taxonomy and source-client hashes against the
  bundle manifest and the files on disk;
- no mocked records and no failed records;
- the recorded `git_commit` matches the historical baseline source commit
  `5152da1` and the recorded source-client hash matches the historical client
  hash at that commit, so historical source-client verification survives a
  current-client change.

Any violation fails explicitly with a non-zero exit code and a controlled
message. The frozen evidence file is never modified, regenerated or overwritten.
The historical expected hashes are never replaced with current source hashes.

### 12.4 Running the evaluator

    python3 scripts/evaluate_predictions.py \
        --predictions evals/results/dev_baseline_v1_0_0_predictions.json \
        --reference evals/dev_labels.csv \
        --taxonomy configs/taxonomy.json \
        --dataset evals/dev_tickets.csv \
        --client src/classification/longcat_client.py \
        --output evals/results/dev_baseline_v1_0_0_metrics.json \
        --verify-integrity \
        --expected-ticket-count 30

The command writes a machine-readable JSON report and prints a concise terminal
summary. It performs no network calls and reads no credentials.

### 12.5 Development baseline results (Sprint 4.3)

Reproduced offline from the saved evidence
`evals/results/dev_baseline_v1_0_0_predictions.json` against
`evals/dev_labels.csv`. All values below are calculated from the actual
evidence; none are hardcoded into the production evaluation logic.

- Tickets: 30; successful classifications: 30; structural validity: 100%.
- Category accuracy 30/30; subcategory 30/30; sentiment 28/30; urgency 30/30.
- Overall label accuracy: 118/120 = 98.3333%.
- Exact match: 28/30 = 93.3333%.
- Macro F1: category 1.0; subcategory 1.0; sentiment 0.9416667; urgency 1.0.
- Mean of the four task-level Macro F1 scores: 0.9854167.
- Human review flags: 0.
- Tokens: input 90094; output 2879; total 92973; mean total per ticket 3099.1.
- Latency: total 124.5271 s; mean 4.1509 s; median 3.8646 s; P95 5.6550 s;
  minimum 3.1738 s; maximum 7.9605 s.

Classification mismatches (both sentiment, on Critical-urgency tickets):

- D0007: expected Neutral, predicted Negative.
- D0017: expected Neutral, predicted Negative.

Report: `evals/results/dev_baseline_v1_0_0_metrics.json`.

### 12.6 Semantic review (ChatGPT-assisted, subjective)

A ChatGPT-assisted review of all 30 development predictions applied a
retrospectively defined rubric:

- Pass: core meaning preserved without substantive concerns.
- Minor: limited semantic imprecision, unsupported qualification or secondary
  issue handling concern.
- Major: material distortion of the primary customer problem.

Results: Pass 18/30, Minor 12/30, Major 0/30.

Minor findings:

- D0001: preparing a deliverable generalized to completing work.
- D0002: recurrence and request for preventive measures treated as secondary issues.
- D0003: session expiration inferred from unexpected sign-outs.
- D0011: export failure attributed to timeouts without explicit evidence.
- D0016: reported mapping error treated as established cause.
- D0017: uncertainty about the button behavior omitted.
- D0019: apparent unavailability stated as established fact.
- D0020: two issues merged without a secondary issue entry.
- D0021: report presentation to leadership interpreted as escalation.
- D0023: setup difficulties generalized to inability to complete setup.
- D0027: absence of mobile approval capability inferred.
- D0029: Slack integration request interpreted as replacing email reliance.

This semantic review is subjective and is not independently validated human
ground truth. The rubric was defined retrospectively. Human review accuracy
cannot be established because corresponding reference annotations do not
exist.

Both sentiment mismatches occurred on Critical urgency tickets. This suggests
possible conflation of business impact and negative sentiment, but the sample
is too small to establish a general pattern; it is a future improvement
hypothesis, not a finding.

## 13. Limitations

- Both initial annotators are AI systems, not independent human annotators.
- The alternative annotation was not fully blind.
- The Product Owner reviewed and resolved the disputed fields; unanimous fields
  were not independently human-reviewed one by one.
- Synthetic data is not representative of actual production customer traffic.
- Agreement metrics are not classifier accuracy.
- Development labels are used for prompt tuning, not final unbiased evaluation.
- The holdout dataset is version 1.0.0 and frozen
  (`evals/holdout_manifest.json`), but it is not claimed to be fully blind,
  statistically representative or independently validated.
- Semantic independence was assessed qualitatively; normalized duplicate
  detection (lowercased alphanumerics only) does not prove semantic
  independence, and paraphrased scenarios can still be similar.
- The reduced-overlap subset is a sensitivity analysis, not an independent
  holdout; both subsets share records.
- The development baseline is a synthetic development dataset with
  AI-assisted annotations and Product Owner adjudication. These results are
  not independent generalization evidence.
- Only 30 of 41 taxonomy subcategories are represented in the development
  dataset, and each represented subcategory has exactly one example.
- The sample size (30 tickets) is small; the sentiment mismatch analysis has no
  statistical power.
- Monetary API cost is unknown: no verified pricing data is available.
- The holdout remains unused for inference and configuration selection.
- Batch classification may introduce batching context effects: classifying
  several tickets in one request can change model behaviour compared with the
  single-ticket baseline. The experiment compares quality across batch sizes
  precisely to detect this, but the sample (30 tickets) is small and cannot
  establish a general effect.
- Amortized API latency per ticket is a whole-experiment average over request
  latency; it is not the latency of an individual ticket response and must not
  be reported as such.
- Provider output-token and timeout limits are not verified; the proposed
  `max_tokens` and timeout values are proposals only.
- The live batch experiment has not been executed; no live batch quality,
  token or latency results exist yet.

## 14. Batch size experiment (Sprint 4.4.1)

Batch classification and request-level telemetry are implemented and
offline-tested. The controlled batch-size comparison (1, 5, 10, 20) is
prepared but not executed; the protocol and runner are in
`docs/EXPERIMENTS.md` and `scripts/run_batch_experiment.py`.

The frozen batch-1 baseline is reused as the control. Planned request counts
are 6, 3 and 2 for batch sizes 5, 10 and 20 respectively. The live experiment
requires explicit Product Owner approval and a real key; it is not part of the
offline scope.

## 14A. Batch size experiment results (Sprint 4.4.1, offline analysis)

The real development experiments for batch sizes 5, 10 and 20 were run by the
Product Owner outside the sandbox and saved under
`evals/results/batch_size_v1_0_0/` (source commit
`7eb16d7439e68a9470f46729b60a34b37f6e9d65`). The frozen batch-1 baseline is the
control.

The offline comparison is reproducible with `scripts/compare_batch_experiments.py`
and is stored in `evals/results/batch_size_v1_0_0/comparison.json`. The report is
`docs/BATCH_EXPERIMENT_REPORT.md`.

Headline results (30 development tickets):

- Batch 1 (control): overall 98.33%, exact match 93.33%, 92973 tokens,
  total latency 124.53 s.
- Batch 5: overall 92.50%, exact match 73.33%, 23332 tokens, 54.03 s.
- Batch 10: overall 95.83%, exact match 83.33%, 13980 tokens, 45.29 s.
- Batch 20: overall 96.67%, exact match 86.67%, 10729 tokens, 39.92 s.

Critical urgency recall is 1.0 for all configurations; batch 5 has Critical
precision 0.8, batch 10 and 20 have 1.0. Batch 20 is the most promising tested
variant but is not an asserted production default. Monetary cost is unknown.

## 15. Next planned experiment

Execute the controlled batch-size comparison (1, 5, 10, 20) on the development
dataset when approved, following `docs/EXPERIMENTS.md`. Batching and
request-level telemetry are now implemented and offline-tested; the live run
remains gated on explicit Product Owner approval and a real key.

The batch size is an experiment configuration field, so a change requires a new
saved evidence bundle and a new evaluation run rather than a modification of the
frozen baseline. Prompt improvements and caching remain separate concerns and
are not part of this experiment.
