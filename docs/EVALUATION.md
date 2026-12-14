# Evaluation Methodology

Status: current as of Sprint 3.3.2 (holdout frozen at v1.0.0). This document describes how the project's
datasets are built, annotated, adjudicated and (in future) evaluated. It
records what has actually been done and what remains future work.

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

## 11. Evaluation protocol (not yet performed)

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

## 12. Limitations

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
- No actual AI classification benchmark has been performed.
- Semantic independence was assessed qualitatively; normalized duplicate
  detection (lowercased alphanumerics only) does not prove semantic
  independence, and paraphrased scenarios can still be similar.
- The reduced-overlap subset is a sensitivity analysis, not an independent
  holdout; both subsets share records.
