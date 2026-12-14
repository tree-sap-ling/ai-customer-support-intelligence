# Product Specification

## 1. Problem

Customer support teams collect large volumes of tickets, but the signal
inside them is rarely turned into structured product insight. Product
managers waste time reading tickets manually, and backlog prioritisation is
driven by anecdote rather than evidence.

## 2. Goal

Build an application that:

1. Ingests customer support tickets.
2. Uses an LLM to classify and summarise each ticket semantically
   (topic, sentiment, severity, affected product area, evidence snippet).
3. Uses deterministic aggregation to compute metrics (counts, trends,
   sentiment distribution, top issues, affected areas).
4. Produces evidence-based product insights.
5. Recommends an actionable, prioritised product backlog.

## 3. Target users

- Product Managers — understand what customers struggle with.
- Customer Experience Managers — monitor satisfaction drivers.
- Product Operations Managers — route and triage recurring issues.
- Support Managers — identify top pain points and documentation gaps.

## 4. Scope (MVP)

- Local synthetic ticket dataset (no real customer data).
- Streamlit UI.
- LLM-backed semantic analysis of tickets.
- Deterministic aggregation and metrics.
- Insight generation and backlog recommendations.
- SQLite persistence.
- Evaluation harness for analysis quality.

## 5. Out of scope (for now)

- Real ticket-system integrations (Zendesk, Intercom, etc.).
- Production deployment / auth / multi-tenancy.
- Automatic writes to external product tools (Jira, Linear).

## 6. Core entities

- Ticket: id, channel, created_at, subject, body, customer_id, status.
- Analysis: ticket_id, topic, sentiment, severity, product_area,
  summary, evidence_quote, confidence.
- Insight: period, topic, metric, trend, evidence ticket ids, narrative.
- BacklogItem: title, rationale, priority, evidence, expected impact.

## 7. Acceptance criteria (product)

- The UI lets a user load/inspect tickets and view metrics.
- Every insight links back to concrete ticket evidence.
- Aggregations are reproducible and not LLM-generated.
- Backlog recommendations are traceable to insights.
- No fabricated evaluation results.

## 8. Data policy

Only synthetic or explicitly approved public data may be used. Real customer
data is not permitted in this project.
