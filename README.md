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

Sprint 1 — project foundation. The repository structure and initial
documentation are in place. The application itself is not implemented yet.

## Security rules

- Work only inside `/workspace/projects`.
- Never access real API credentials.
- Never create real `.env` files.
- No external network requests beyond the explicitly approved API probe.
- Do not modify Hermes or Docker configuration.
- No installing dependencies and no pushing to a remote repository.

See `docs/ARCHITECTURE.md` and `docs/DECISIONS.md` for details.
