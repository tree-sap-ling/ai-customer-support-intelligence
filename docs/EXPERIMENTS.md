# Batch Size Experiment Protocol

Status: prepared (offline-tested runner and protocol only). No live experiment
has been executed. Live modes require explicit Product Owner approval, an
explicit reviewed `--git-commit`, a real `LONGCAT_API_KEY` and network access.

## 1. Purpose

Compare classification quality, critical urgency recall, token usage and
latency across batch sizes 1, 5, 10 and 20 on the same 30-ticket development
dataset, while recording request-level telemetry exactly once per request.

The batch size is an experiment configuration field. A change requires a new
saved evidence bundle and a new evaluation run; it never modifies the frozen
baseline.

## 2. Control

The frozen 30-ticket batch-1 baseline
(`evals/results/dev_baseline_v1_0_0_predictions.json`, SHA-256
`b73f7c3d0d2883a91b7b745986d9a5b8b876716ade680ac716ec18bf9586909e`) is the
control. It is reused as-is and is not regenerated.

## 3. Deterministic ordering and grouping

Tickets are processed in the exact order of `evals/dev_tickets.csv` (IDs
`D0001`..`D0030`). Grouping is deterministic: consecutive tickets are placed
into batches of the configured size, and the final batch may be smaller.

Actual planned request counts (30 tickets):

| Batch size | Planned requests | Final batch size |
|-----------:|-----------------:|-----------------:|
| 1          | 30               | 1                |
| 5          | 6                | 5                |
| 10         | 3                | 10               |
| 20         | 2                | 10               |

Final partial batches are explicit: for batch size 20 the second batch contains
10 tickets; for batch size 10 the third batch contains 10 tickets; for batch
size 5 the sixth batch contains 5 tickets. No ticket is dropped to make batches
even.

## 4. Prompt and response contract

The batch prompt has a distinct version `1.0.0-batch`. The single-ticket prompt
`1.0.0` is unchanged. The approved taxonomy guidance and shared instructions
appear once per request; the tickets are supplied as untrusted data. The
response must be one JSON object with a single `classifications` array
containing exactly one classification per requested ticket.

## 5. Proposed output token limits and timeouts

These are **proposals**, not verified provider limits. Provider limits are NOT
verified; a live run must confirm them before relying on these values.

| Batch size | Proposed max_tokens | Proposed timeout_seconds | Limit status |
|-----------:|--------------------:|-------------------------:|--------------|
| 1          | 1024                | 30                       | proposed     |
| 5          | 4096                | 60                       | proposed     |
| 10         | 8192                | 90                       | proposed     |
| 20         | 16384               | 120                      | proposed     |

Rationale: output grows roughly with the number of tickets, so `max_tokens` is
scaled with batch size. The timeout is a per-network-operation timeout, not a
guaranteed total wall-clock deadline; larger batches may legitimately take
longer. If a provider limit is exceeded, the request fails and is recorded as a
failed request; it is never silently truncated into a success.

## 6. Failure and telemetry policy

- No automatic retries, no fallback requests, no concurrency, no caching.
- Every request is recorded exactly once, including failed requests.
- A failed request never silently becomes a successful classification. Tickets in
  a failed request are marked failed with no classification.
- All failed requests and missing predictions are reported; no failed example is
  selectively removed.
- Request tokens and latency are never duplicated onto ticket records.
- Monetary cost stays unknown (no verified pricing).

## 7. Execution interface

Offline plan (no network, no credentials):

    python3 scripts/run_batch_experiment.py prepare \
        --tickets evals/dev_tickets.csv \
        --taxonomy configs/taxonomy.json \
        --output evals/results/batch_experiment_plan.json

Five-ticket live pilot (one batch request over D0001..D0005, batch-5
configuration, saved separately):

    python3 scripts/run_batch_experiment.py pilot \
        --approve-live --git-commit <reviewed-commit> \
        --tickets evals/dev_tickets.csv \
        --taxonomy configs/taxonomy.json \
        --output evals/results/batch_5_pilot_predictions.json

Batch-5 remainder (exactly five requests over D0006..D0030, same configuration
as the pilot, saved separately):

    python3 scripts/run_batch_experiment.py remainder \
        --approve-live --git-commit <reviewed-commit> \
        --tickets evals/dev_tickets.csv \
        --taxonomy configs/taxonomy.json \
        --output evals/results/batch_5_remainder_predictions.json

Full live run (requires explicit approval, an explicit reviewed commit and a
real key):

    python3 scripts/run_batch_experiment.py run-live \
        --approve-live --git-commit <reviewed-commit> --batch-size 5 \
        --tickets evals/dev_tickets.csv \
        --taxonomy configs/taxonomy.json \
        --output evals/results/batch_5_predictions.json

All modes refuse to overwrite an existing output artifact (including symlink
and hard link). Live modes refuse to execute without `--approve-live`, without
an explicit `--git-commit` and without `LONGCAT_API_KEY` in the environment.
The historical single-ticket commit is never used as a default. The offline
scope does not execute them.

### 7.1 Sequential durable journaling

Requests are executed strictly sequentially. For each request:

1. generate one request ID;
2. persist and fsync that request's started entry;
3. call `classify_tickets` for that chunk only, with the original configured
   batch size and the supplied request ID;
4. immediately persist and fsync its request and ticket outcomes;
5. only then proceed to the next chunk.

An interruption during request N leaves requests 1..N-1 completed on disk,
request N started, and later requests not started. The evidence bundle and its
separate durable journal are reserved exclusively before transport execution
using secure temporary creation (`O_CREAT | O_EXCL`), never a predictable
`.tmp` opened with mode `w`. The journal is never truncated to write the final
bundle and is preserved if final serialization fails.

Injected test clients produce `mocked=true`; only the actual live path produces
`mocked=false`. Provenance (experiment ID, source commit, dataset/taxonomy/
prompt/client hashes, configuration, planned and attempted scope) is part of the
journal state, is persisted before the first API call, is included in every
atomic journal rewrite and survives interruption and final serialization
failure. The journal and the final evidence artifact are separate files; the
parent directory is fsynced after each atomic journal replacement on Linux.

### 7.2 Pilot and remainder incorporation

The pilot uses the same batch prompt and batch-5 configuration as the full
batch-5 experiment, over exactly D0001..D0005. The remainder covers exactly
D0006..D0030 in five requests with the same configuration. Pilot and remainder
evidence is saved separately and is never merged automatically. To incorporate
completed pilot and remainder evidence into the final batch-5 comparison without
reclassification, their request and ticket records can be combined into one
schema 1.1.0 bundle, provided ticket ownership remains unique and configuration
stays consistent. Neither the pilot nor the remainder alone must be reported as
a full-development accuracy.

### 7.3 Completed experiments

The real development experiments were completed by the Product Owner and saved
under `evals/results/batch_size_v1_0_0/`. The pilot (D0001..D0005) and remainder
(D0006..D0030) artifacts merge exactly into `batch_5_predictions.json` (6
requests, 30 tickets); the merge is verified offline. Batch 10 and batch 20 were
run over all 30 tickets. The offline comparison is in
`evals/results/batch_size_v1_0_0/comparison.json` and the analysis is in
`docs/BATCH_EXPERIMENT_REPORT.md`.

## 8. Comparison metrics

Quality (ticket level): per-field accuracy, overall label accuracy, exact
match, per-class precision/recall/F1/support, Macro F1, mean task Macro F1 and
critical urgency recall.

Performance (request level): request counts and request failures, total tokens
across unique requests, tokens per expected ticket, tokens per successfully
classified ticket, total measured API latency, mean and P95 request latency,
and amortized API latency per ticket. Amortized latency is total request
latency divided by expected tickets; it is clearly distinguished from the
latency of an individual ticket response.

## 9. Provenance recorded by the runner

The live evidence bundle records: experiment ID and UTC timestamps; the exact
reviewed source Git commit (supplied explicitly, never defaulted); dataset and
taxonomy SHA-256; batch prompt version and source hash; client source hash;
requested model; configured batch size, max_tokens and timeout; planned and
attempted request/ticket counts; and explicit `mocked=false`. Injected test
clients record `mocked=true`.

Before any live execution the runner verifies the development dataset and
taxonomy hashes against the committed baseline provenance. Reference labels are
never opened in the live inference environment; they are joined only during
offline evaluation. The runner is restricted to the approved development
dataset and taxonomy and does not open holdout files.

## 10. Distinctions

- **Historical baseline** — the frozen 30-ticket batch-1 development baseline;
  reused as the control, never regenerated.
- **Five-ticket live pilot** — one batch-5 request over D0001..D0005; a safe
  first live check, not a full comparison.
- **Batch-5 remainder** — five batch-5 requests over D0006..D0030 with the same
  configuration, saved separately; combined with the pilot only offline.
- **Full development comparison** — batch sizes 1, 5, 10, 20 over all 30
  development tickets.
- **Request latency vs amortized latency** — request latency is the measured
  time of one batch request; amortized latency per ticket is total request
  latency divided by expected tickets and is not an individual ticket response
  time.
- **Complete vs partial telemetry** — a total over all measured requests is
  complete; a total over a subset is partial and is never reported as complete
  experiment cost or used to claim full-experiment savings.
- **Proposed vs verified provider limits** — the max_tokens and timeout values
  are proposals; provider limits are not verified.

## 11. Isolation of other changes

Prompt improvements and caching are kept separate from this experiment. This
experiment changes only batching and request-level telemetry; it introduces no
taxonomy or sentiment changes.
