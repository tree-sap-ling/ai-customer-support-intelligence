# AGENTS.md

Instructions for AI agents and developers working in this repository.

## Non-negotiable constraints

- Work only inside `/workspace/projects`. Do not access other projects.
- Never read, print, commit or exfiltrate API credentials or authorization
  headers. Read secrets from the environment at runtime.
- Do not create real `.env` files. `.env.example` is the only tracked template.
- Do not install dependencies without asking the user first.
- Do not make external network requests without asking the user first.
- Never fabricate test results, metrics or AI output.
- Do not modify Hermes or Docker configuration.
- Do not push to any remote repository.

## Workflow

- Work in small, verifiable iterations.
- Test code before reporting success.
- Keep `docs/PROJECT_STATUS.md` up to date.
- Prefer simple, maintainable solutions.
- Use synthetic or approved public data only.

## Code conventions

- Application code and UI text in English.
- Explain architectural decisions in Russian in reports to the user.
- Separate UI from business logic and AI integration (see `docs/ARCHITECTURE.md`).
- Use the LLM for semantic analysis only; use deterministic algorithms for
  aggregation, validation and metrics.
