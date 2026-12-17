# AI Customer Support Intelligence

**Working Python prototype | LLM classification, evaluation and batch optimization**

Customer support messages contain valuable product signals, but manually categorizing every ticket is time-consuming. This prototype turns unstructured tickets into validated, structured classifications that can support product prioritization and support triage.

## Key result

In real LongCat-2.0 API experiments on 30 synthetic development tickets, the maximum batch-size-20 configuration used **88.5% fewer tokens** and **67.9% less cumulative API latency** than individual requests. Exact-match accuracy decreased from **93.3% to 86.7%**, revealing a practical quality–efficiency tradeoff, especially in urgency detection.

## What works today

- Strict CSV ticket ingestion and versioned taxonomy validation (8 categories, 41 subcategories).
- Single-ticket and batch LLM classification with structured JSON output: category, subcategory, sentiment, urgency, summary, customer problem, secondary issues and human-review flag.
- Validated responses, explicit failures instead of default labels, and provider error telemetry.
- Request-level token accounting, latency measurements and durable experiment journals; no double-counting of batch usage.
- Reproducible offline evaluation of saved predictions, with accuracy, exact match, macro F1, confusion matrices and critical-urgency recall.

The classification engine and evaluation framework are implemented. The dashboard, persistent storage, aggregation and backlog recommendations are planned, not yet implemented.

## Architecture

```mermaid
flowchart LR
    A[Ticket CSV] --> B[Input validation]
    T[Versioned taxonomy] --> C[Prompt builder]
    B --> C
    C --> D[LongCat API client]
    D --> E[Response validation]
    E --> F[Structured classifications]
    D --> G[Request telemetry]
    F --> H[Offline evaluation]
    G --> H
    R[Reference labels] --> H
    H --> I[Quality and performance report]
```

The core is written in Python 3.11 using the standard library, including `unittest` for offline tests. The provider client uses an OpenAI-compatible HTTPS API and an injectable transport, so tests do not require external services or credentials.

## Real API experiment results

Each configuration classified the same 30 development tickets. All 30 predictions per configuration passed structural validation. Batch sizes denote configured maximums; batch 20 used one request for 20 tickets and another for 10.

| Maximum batch size | Requests | Label accuracy | Exact match | Mean task macro F1 | Total tokens | Cumulative API latency |
|---:|---:|---:|---:|---:|---:|---:|
| 1 (baseline) | 30 | 98.33% | 93.33% | 0.9854 | 92,973 | 124.53 s |
| 5 | 6 | 92.50% | 73.33% | 0.9324 | 23,332 | 54.03 s |
| 10 | 3 | 95.83% | 83.33% | 0.9629 | 13,980 | 45.29 s |
| 20 | 2 | 96.67% | 86.67% | 0.9705 | 10,729 | 39.92 s |

Label accuracy measures agreement across the four classification fields; exact match requires all four fields to match the reference labels for a ticket.

**Engineering decision:** batch 20 is the strongest efficiency-oriented candidate among the tested batch configurations, but not an approved production default. The single-ticket baseline remains the quality-first reference. All four reference Critical tickets were detected in every configuration; this is only four examples, not evidence of production safety.

Batching also increases the time spent on one request. The largest observed batch-20 request took 25.11 s, compared with a maximum of 7.96 s for individual requests. Cumulative API latency is the sum of measured request durations, not an end-to-end wall-clock benchmark or an individual ticket's response time. Token savings are a usage proxy; verified monetary pricing was unavailable.

See the [full batch experiment report](docs/BATCH_EXPERIMENT_REPORT.md), [machine-readable comparison](evals/results/batch_size_v1_0_0/comparison.json) and [evidence manifest](evals/results/batch_size_v1_0_0/manifest.json).

## Reproduce the results locally (no API key required)

From the repository root, with Python 3.11:

```bash
# Run the standard-library offline test suite.
python3 -m unittest discover -s tests

# Recalculate the comparison from saved real API evidence.
python3 scripts/compare_batch_experiments.py --print-summary
```

The second command recomputes the metrics using the existing evaluation framework and prints the comparison without overwriting the checked-in report. Both commands are designed to run offline without credentials or additional package installation. They do not repeat the live experiments.

The saved evidence includes predictions, request-level telemetry, original experiment journals and SHA-256 manifests. Hash and consistency checks help preserve reproducibility; they are not a cryptographic attestation of the provider's execution or a complete semantic audit of all journal contents.

## Repository guide

| Path | Contents |
|---|---|
| `src/classification/` | Single-ticket and batch prompts, API client, response validators and orchestration |
| `src/data/`, `src/taxonomy/` | Ticket ingestion and taxonomy validation |
| `src/evaluation/` | Offline scoring, integrity checks and request-level metrics |
| `scripts/` | Dataset utilities, experiment runners and reproducible evaluation |
| `tests/` | Offline unit and regression tests |
| `evals/results/` | Recorded predictions, telemetry and derived evaluation reports |
| `docs/` | Architecture, evaluation methodology, experiment design and decision records |

## Evaluation limits

- The development set is synthetic (30 tickets), with AI-assisted annotation and Product Owner adjudication. It is not representative production traffic or an independently human-labeled gold standard.
- There was one run per configuration. Differences in batch and single-ticket prompts and request settings mean the results compare configurations, not the isolated causal effect of batch size.
- Semantic quality of summaries and problem descriptions is not measured by the four-label accuracy figures. Rare classes have very small support.
- The frozen holdout set was not used for inference or configuration selection in these experiments. No holdout accuracy or production-readiness claim is made.

## AI-assisted development workflow

I defined the product scope, acceptance criteria and data-label decisions, used ChatGPT for architecture and review, and Hermes for implementation and test development in an isolated environment. I approved changes, ran the controlled real API experiments, and compared the evidence before making tradeoff decisions. The project demonstrates both AI-assisted engineering and measurable LLM application development.

## Further reading

- [Architecture](docs/ARCHITECTURE.md)
- [Evaluation methodology](docs/EVALUATION.md)
- [Experiment protocol](docs/EXPERIMENTS.md)
- [Architecture decision records](docs/DECISIONS.md)
- [Current project status](docs/PROJECT_STATUS.md)
