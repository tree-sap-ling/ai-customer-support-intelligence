# Batch-Size Experiment Report

Status: complete (offline analysis of the saved real development experiments).
No live inference was performed for this report; all values are reproduced
deterministically from the frozen evidence.

## 1. Scope and provenance

- Experiment: `development_batch_size_comparison`.
- Dataset: development, 30 tickets (`D0001`..`D0030`).
- Model: `LongCat-2.0`; batch prompt version `1.0.0-batch`.
- Source commit recorded in the manifest: `7eb16d7439e68a9470f46729b60a34b37f6e9d65`.
- Dataset SHA-256: `49576f6e08a999b137b5f1df4e8ac90d2b9eb1542a0aa60fe544816270b90e15`.
- Taxonomy SHA-256: `46b0a4c2d66eb12afd1fc5c396321bb9c7dee81e7c8c81743b558b54b0c94e25`.
- Evidence directory: `evals/results/batch_size_v1_0_0/`.
- Evidence integrity: 14 artifacts and both baseline files verified against
  `manifest.json` SHA-256 values.
- Real-execution markers: every request-level artifact declares `mocked=false`.
- Request-ticket links validated: 30 unique requested tickets per variant, no
  duplicates, complete token and latency coverage.

The frozen batch-1 control is
`evals/results/dev_baseline_v1_0_0_predictions.json`
(SHA-256 `b73f7c3d0d2883a91b7b745986d9a5b8b876716ade680ac716ec18bf9586909e`).

## 2. Methodology

- Tickets are processed in the exact order of `evals/dev_tickets.csv`.
- Grouping is deterministic: consecutive tickets fill batches of the configured
  size; the final batch may be smaller.
- The batch-5 evidence is the merge of the pilot (D0001..D0005, one request) and
  the remainder (D0006..D0030, five requests). The merge was verified: ticket
  and request payloads are identical, ticket ownership is unique and the
  configuration is consistent.
- Quality metrics are computed over all 30 development tickets; missing or
  failed predictions count as incorrect and stay in the denominator.
- Request-level telemetry (tokens, latency) is counted once per request and is
  never duplicated onto ticket records.
- Amortized latency per ticket is total request latency divided by expected
  tickets. It is **not** the latency of an individual ticket response.
- Monetary cost is unknown: no verified pricing data exists.

## 3. Comparison table

| Batch | Requests | Overall label acc. | Exact match | Mean task Macro F1 | Total tokens | Total latency (s) | P95 request latency (s) | Amortized latency/ticket (s) |
|------:|---------:|-------------------:|------------:|-------------------:|-------------:|------------------:|------------------------:|-----------------------------:|
| 1     | 30       | 98.33%             | 93.33%      | 0.9854             | 92973        | 124.53            | 5.66                    | 4.1509                       |
| 5     | 6        | 92.50%             | 73.33%      | 0.9324             | 23332        | 54.03             | 10.25                   | 1.8009                       |
| 10    | 3        | 95.83%             | 83.33%      | 0.9629             | 13980        | 45.29             | 16.42                   | 1.5097                       |
| 20    | 2        | 96.67%             | 86.67%      | 0.9705             | 10729        | 39.92             | 25.11                   | 1.3307                       |

Per-field accuracy:

| Batch | Category | Subcategory | Sentiment | Urgency |
|------:|---------:|------------:|----------:|--------:|
| 1     | 100.00%  | 100.00%     | 93.33%    | 100.00% |
| 5     | 100.00%  | 100.00%     | 86.67%    | 83.33%  |
| 10    | 100.00%  | 100.00%     | 96.67%    | 86.67%  |
| 20    | 100.00%  | 100.00%     | 100.00%   | 86.67%  |

Critical urgency precision/recall (support 4):

| Batch | Precision | Recall |
|------:|----------:|-------:|
| 1     | 1.0000    | 1.0000 |
| 5     | 0.8000    | 1.0000 |
| 10    | 1.0000    | 1.0000 |
| 20    | 1.0000    | 1.0000 |

Relative to the batch-1 baseline:

| Batch | Tokens vs baseline | Total latency vs baseline | Requests vs baseline | Overall accuracy delta | Exact match delta |
|------:|-------------------:|--------------------------:|---------------------:|-----------------------:|------------------:|
| 5     | 0.2510             | 0.4339                    | 0.2000               | -5.83 pp               | -20.00 pp         |
| 10    | 0.1504             | 0.3637                    | 0.1000               | -2.50 pp               | -10.00 pp         |
| 20    | 0.1154             | 0.3206                    | 0.0667               | -1.67 pp               | -6.67 pp          |

## 4. Error analysis

- Batch 5 has the largest quality drop (overall -5.83 pp, exact match -20.00 pp).
  Urgency accuracy falls to 83.33% and Critical urgency precision drops to
  0.80: D0015 (reference urgency High) was predicted as Critical, producing a
  false Critical prediction, while all 4 reference Critical tickets were
  recognized (Critical recall stays 1.0).
- Batch 10 recovers most quality (overall 95.83%, exact match 83.33%) with
  3 requests and 15.0% of baseline tokens.
- Batch 20 is the best tested variant on quality (overall 96.67%, exact match
  86.67%), uses the fewest requests (2) and the fewest tokens (11.5% of
  baseline), and has the lowest total measured latency, while retaining perfect
  Critical urgency precision and recall.
- The single largest remaining quality gap for batch 20 is urgency accuracy
  (86.67%); category, subcategory and sentiment are perfect on this sample.

## 5. Quality vs performance trade-off

Batching reduces the number of requests and the total measured token and
latency cost, but the effect on quality is not monotonic:

- Going from batch 1 to batch 5 costs quality (overall -5.83 pp) while cutting
  tokens to 25.1% and total latency to 43.4%.
- Larger batches (10 and 20) recover quality and are cheaper still: batch 20
  reaches 96.67% overall accuracy with 11.5% of baseline tokens, 32.1% of
  baseline total latency and 2 requests.
- Request latency rises with batch size (P95 5.66 s at batch 1 vs 25.11 s at
  batch 20), because one request covers more tickets. Amortized latency per
  ticket falls (4.15 s to 1.33 s). These are different quantities and must not
  be conflated.
- No monetary cost can be derived: pricing is unknown, so token savings cannot
  be converted into a currency amount and no full-experiment cost saving is
  claimed.

## 6. Interpretation

Batch 20 is the most promising of the tested batch variants: it has the highest
overall accuracy and exact match, the lowest token count, the lowest total
measured latency and the lowest amortized latency per ticket, with perfect
Critical urgency precision and recall. It is **not** an asserted production
default: a single 30-ticket synthetic development sample, one run per
configuration and no holdout evaluation cannot establish a general optimum.

## 7. Limitations

- Synthetic, AI-assisted development data with Product Owner adjudication; not
  representative of production traffic and not independent generalization
  evidence.
- Small sample (30 tickets; 4 Critical examples), so per-field differences of a
  few tickets move the percentages substantially.
- One run per configuration; no variance or confidence intervals are available.
- Batching context effects may exist; this experiment compares configurations
  but cannot isolate their cause.
- Provider output-token and timeout limits were not verified; the configured
  `max_tokens` and timeouts are proposals.
- The holdout dataset was not used.
- Monetary cost is unknown (no verified pricing).

## 8. Reproduction

    python3 scripts/compare_batch_experiments.py \
        --results-dir evals/results/batch_size_v1_0_0 \
        --reference evals/dev_labels.csv \
        --taxonomy configs/taxonomy.json \
        --print-summary

Machine-readable output: `evals/results/batch_size_v1_0_0/comparison.json`.
The comparison script refuses to overwrite an existing output and never
modifies the saved evidence.

## 9. Integrity

- `manifest.json` declares SHA-256 for 14 artifacts and both baseline files;
  all were re-verified.
- Request-ticket links, request IDs, statuses, configurations and telemetry
  coverage were validated for every request-level artifact; ticket payloads
  were verified in the pilot/remainder merge. Full semantic validation of the
  request journals and request payloads is not implemented.
- The pilot/remainder merge was verified to preserve every ticket and request
  payload.
- `mocked=false` is present on all real request-level artifacts.
