# AI Customer Support Intelligence

An AI-powered application that converts customer support tickets into
evidence-based product insights and actionable product backlog recommendations.

Target users: Product Managers, Customer Experience Managers, Product
Operations Managers and Support Managers.

## Stack

- Python 3.11
- Streamlit (UI)
- Pandas (data handling)
- Pydantic (validation)
- Plotly (visualisation)
- SQLite (local storage)
- pytest (testing)
- LongCat-2.0 via an OpenAI-compatible API (semantic analysis)

## Project status

Sprint 4.3 — evaluation harness and development baseline documentation. The
repository structure and documentation are in place; the single-ticket
classification engine is implemented and the development baseline is evaluated
offline. The application itself (Streamlit UI, storage, analytics) is not
implemented yet.

## Testing and evaluation

- Run the offline tests (standard library only):

      python3 -m unittest discover -s tests

- Reproduce the development baseline evaluation offline (no network, no
  credentials):

      python3 scripts/evaluate_predictions.py \
          --predictions evals/results/dev_baseline_v1_0_0_predictions.json \
          --reference evals/dev_labels.csv \
          --taxonomy configs/taxonomy.json \
          --dataset evals/dev_tickets.csv \
          --client src/classification/longcat_client.py \
          --output evals/results/dev_baseline_v1_0_0_metrics.json \
          --verify-integrity \
          --expected-ticket-count 30

  See `docs/EVALUATION.md` for the methodology, metrics and limitations.

## Security rules

- Work only inside `/workspace/projects`.
- Never access real API credentials.
- Never create real `.env` files.
- No external network requests beyond the explicitly approved API probe.
- Do not modify Hermes or Docker configuration.
- No installing dependencies and no pushing to a remote repository.

See `docs/ARCHITECTURE.md` and `docs/DECISIONS.md` for details.
