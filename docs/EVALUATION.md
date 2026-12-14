# Evaluation Methodology

Status: current as of Sprint 3.2.1. This document describes how the project's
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

### Holdout dataset — not created
- Reserved for a future, untouched evaluation set to prevent overfitting to the
  development labels. It does not yet exist.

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

- Demo, development and (future) holdout datasets are disjoint in ID and text.
- Labels are never placed in the ticket input file.
- No real customer data; all content is fictional.
- Regenerating the development dataset does not change its tickets or labels.

## 9. Future evaluation (not yet performed)

- **Accuracy and macro F1** per field (category, subcategory, sentiment,
  urgency) on the holdout dataset once it exists.
- **Structured output validation**: verify classifier output conforms to the
  taxonomy (valid category/subcategory codes, allowed sentiment/urgency) and
  degrade gracefully on invalid output.
- **Latency and token consumption**: repeated, measured runs with reported
  distributions (not a single sample), using the hardened probe methodology.

## 10. Limitations

- Both initial annotators are AI systems, not independent human annotators.
- The alternative annotation was not fully blind.
- The Product Owner reviewed and resolved the disputed fields; unanimous fields
  were not independently human-reviewed one by one.
- Synthetic data is not representative of actual production customer traffic.
- Agreement metrics are not classifier accuracy.
- Development labels are used for prompt tuning, not final unbiased evaluation.
- The holdout dataset has not yet been created.
- No actual AI classification benchmark has been performed.
