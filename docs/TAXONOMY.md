# Taxonomy (draft)

Status: **draft — pending Product Owner review.** All labels in the evaluation
datasets are draft annotations, not ground truth.

This document defines the classification scheme used by the AI Customer
Support Intelligence application. The machine-readable version lives in
`configs/taxonomy.json`.

## Categories

| Category | Meaning |
| --- | --- |
| Authentication | Sign-in, identity, sessions, access recovery |
| Billing | Invoices, payments, plans, refunds, pricing |
| Performance | Speed, timeouts, availability, resource limits |
| Integrations | Third-party connections, API, webhooks, import/export |
| Product Functionality | Core product features not working as expected |
| Usability | Ease of use, navigation, onboarding, accessibility |
| Feature Request | Requests for new capability or enhancement |
| Other | Anything that does not fit the above |

Each category has subcategories with stable codes (see `configs/taxonomy.json`),
for example `AUTH-LOGIN`, `BILL-PAYMENT`, `PERF-OUTAGE`, `FUNC-REPORT`.

## Sentiment labels

- **Positive** — grateful, complimentary, clearly satisfied.
- **Neutral** — factual, unemotional, or mixed.
- **Negative** — frustrated, angry, disappointed, anxious.

Sentiment describes **emotional tone only**.

## Urgency labels

- **Critical** — complete blockage, security incident, or data loss affecting
  many users; no workaround.
- **High** — core functionality broken for one or more users; workaround painful
  or unavailable.
- **Medium** — partial degradation or significant inconvenience with a workable
  workaround.
- **Low** — question, minor annoyance, or feature request with no immediate
  operational impact.

Urgency describes **actual customer and business impact**.

## Classification rules

1. Category is the primary problem area; subcategory is the most specific code.
2. Sentiment and urgency are **independent axes**. Never infer urgency from
   sentiment. A calm message can be Critical; a furious one can be Low.
3. Multi-issue tickets: classify the **dominant issue by impact** as primary;
   secondary issues are recorded separately by the analyst/LLM, not by guessing.
4. Ambiguous cases: use `Other / OTHER-UNKNOWN` and document; do not assign an
   arbitrary specific label when the taxonomy is insufficient.
5. Feature Request takes precedence only when the customer is clearly asking
   for new functionality and not reporting a defect.

## Examples

- "I can't log in and the password reset email never arrives."
  → Authentication / AUTH-LOGIN, Negative, High.
- "The dashboard takes 40 seconds to load every morning."
  → Performance / PERF-SLOW, Neutral, Medium.
- "Could you add a dark mode?" → Feature Request / FR-ENHANCE, Neutral, Low.
- "Thanks, the new export is great!" → Other / OTHER-COMPLIMENT, Positive, Low.

## Ambiguous / multi-issue guidance

- A ticket reporting both a billing error and a broken feature is classified by
  which issue has the larger customer impact; the secondary issue is noted.
- Complaints that are really questions (and vice versa) are classified by the
  underlying intent, not the surface tone.
- Tickets with insufficient information default to `Other / OTHER-UNKNOWN` with
  urgency `Low` only when there is no evidence of impact; otherwise escalate
  for human review rather than guessing.
