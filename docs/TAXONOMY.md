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

Sentiment captures the customer's **expressed emotional evaluation** of the
product, service or experience.

- **Positive** — explicit satisfaction, praise or positive evaluation of the
  existing product, service or customer experience.
- **Neutral** — factual descriptions, questions, requests or problem reports
  without a clearly expressed emotional evaluation.
- **Negative** — explicit frustration, dissatisfaction, disappointment, anger
  or anxiety.

Additional rules:

- Greetings, polite language and routine expressions of gratitude do not
  automatically imply Positive sentiment.
- Reporting a technical problem does not automatically imply Negative
  sentiment.
- Positive expectations about a requested future feature do not automatically
  imply satisfaction with the existing product.
- For mixed sentiment, use the dominant expressed emotional evaluation. If no
  clear dominant evaluation exists, use Neutral.
- Sentiment and urgency are independent.

## Urgency labels

Urgency captures **actual customer and business impact**.

- **Critical** — complete blockage of a key business process with no practical
  workaround, major operational disruption, serious security incident or
  serious data loss. Consider business impact rather than user count alone.
- **High** — substantial interruption of important functionality, with no
  practical workaround or a difficult workaround, but insufficient evidence to
  establish Critical impact.
- **Medium** — meaningful operational inconvenience, recurring disruption,
  partial degradation, or a materially significant unresolved customer issue.
- **Low** — informational questions, minor inconvenience or feature requests
  without meaningful immediate operational impact.

Additional rules:

- Assess impact, scope, workaround availability, duration and time
  sensitivity.
- Do not infer urgency from emotional tone.
- Financial and security impact may justify higher urgency even when few users
  are affected.
- Do not assume missing facts, such as the number of affected users or the
  absence of a workaround.
- Flag materially ambiguous cases for human review.
- Distinguish product urgency from support SLA escalation.
- The prolonged unresolved refund in D0006 is explicitly classified as Medium
  by the Product Owner.

Urgency describes **actual customer and business impact**.

## Category boundaries

All eight categories and their stable subcategory codes are preserved. Use the
existing codes; do not introduce new categories or silently rename codes.

- **Authentication vs API authentication failures.** Sign-in, SSO, 2FA,
  session and account-recovery problems (Authentication, e.g. `AUTH-LOGIN`,
  `AUTH-SSO`) describe the customer's own access to the product. Failures of
  the *public API* used by the customer's integration (e.g. `INT-API`) belong
  to Integrations, even though both involve credentials.
- **Existing feature defects vs feature requests.** A feature that exists but
  does not work as expected is a defect (Product Functionality, e.g.
  `FUNC-CREATE`, `FUNC-REPORT`). A request for functionality that does not
  exist, or an enhancement to it, is a Feature Request (e.g. `FR-NEW`,
  `FR-ENHANCE`). Feature Request takes precedence only when the customer is
  clearly asking for new functionality and not reporting a defect.
- **Navigation problems vs broken functionality.** Cannot-find, confusing
  layout or findability problems are Usability (`UX-NAVIGATION`,
  `UX-CONFUSING`). An action that fails or data that is wrong when used is
  broken functionality (Product Functionality, e.g. `FUNC-SEARCH`,
  `FUNC-EDIT`).
- **Performance timeouts vs functional defects.** Requests that time out, are
  slow, lag or exhaust resources are Performance (`PERF-TIMEOUT`, `PERF-SLOW`,
  `PERF-LAG`, `PERF-RESOURCE`). A request that completes but returns a wrong
  result or silently does nothing is a functional defect (Product
  Functionality).
- **Third-party integrations vs core product functionality.** Problems caused
  by an external vendor, connected app, webhook or import/export pipeline are
  Integrations (e.g. `INT-SYNC`, `INT-WEBHOOK`, `INT-EXPORT`). Problems in the
  product's own core features, even if they affect connected workflows, are
  Product Functionality.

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
- "Hello, thank you for your help. The authenticator codes are rejected and
  three colleagues are blocked." → Authentication / AUTH-2FA, Neutral, High
  (polite framing does not make it Positive; blocking several users raises
  urgency).
- "It just says 'operation failed' with no reason, which is annoying."
  → Usability / UX-CONFUSING, Negative, Low (explicit frustration, but minor
  impact).

## Ambiguous / multi-issue guidance

- A ticket reporting both a billing error and a broken feature is classified by
  which issue has the larger customer impact; the secondary issue is noted.
- Complaints that are really questions (and vice versa) are classified by the
  underlying intent, not the surface tone.
- Tickets with insufficient information default to `Other / OTHER-UNKNOWN` with
  urgency `Low` only when there is no evidence of impact; otherwise escalate
  for human review rather than guessing.
