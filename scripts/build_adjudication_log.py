#!/usr/bin/env python3
"""Build the human adjudication log (Sprint 3.2.1).

Creates evals/annotations/dev_adjudication.csv from the two preserved
annotation files. The 'rationale' column contains proposed explanatory notes,
clearly marked as such and never attributed to the Product Owner. The
Product Owner's explicit decisions are recorded in the 'product_owner_final'
column, sourced from the approved decision set.

Standard library only.
"""

from __future__ import annotations

import csv
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANNOT = os.path.join(ROOT, "evals", "annotations")
FIELDS = ["category", "subcategory", "sentiment", "urgency"]

# Disputed fields, in ticket order. (ticket_id, field).
DISPUTED = [
    ("D0003", "urgency"),
    ("D0004", "sentiment"),
    ("D0006", "urgency"),
    ("D0008", "sentiment"),
    ("D0014", "sentiment"),
    ("D0015", "urgency"),
    ("D0016", "sentiment"),
    ("D0017", "urgency"),
    ("D0018", "urgency"),
    ("D0019", "sentiment"),
    ("D0019", "urgency"),
    ("D0021", "sentiment"),
    ("D0026", "urgency"),
    ("D0029", "sentiment"),
]

# Proposed explanatory rationale for each disputed field. These are proposed
# notes for human consideration, NOT decisions by the Product Owner. For D0006
# no rationale is attributed to the Product Owner; the decision to retain
# Medium urgency is recorded on its own.
RATIONALE = {
    ("D0003", "urgency"): (
        "PROPOSED NOTE (not a Product Owner decision): repeated session "
        "interruptions and reported loss of work substantially disrupt the "
        "user's activity. Workaround availability is not established."
    ),
    ("D0004", "sentiment"): (
        "PROPOSED NOTE (not a Product Owner decision): polite greetings and "
        "routine thanks do not themselves express satisfaction; the message is "
        "a factual problem report without a clearly expressed emotional "
        "evaluation."
    ),
    ("D0006", "urgency"): (
        "Product Owner explicitly retained Medium urgency. No rationale is "
        "attributed to the Product Owner; this row records only the explicit "
        "decision. (Proposed note, not a decision: the refund is prolonged and "
        "unresolved but involves a single customer with no evidence of "
        "operational blockage.)"
    ),
    ("D0008", "sentiment"): (
        "PROPOSED NOTE (not a Product Owner decision): the message is a "
        "factual question/request; positive expectations about a requested "
        "future change do not imply satisfaction with the existing product."
    ),
    ("D0014", "sentiment"): (
        "PROPOSED NOTE (not a Product Owner decision): the message reports a "
        "problem factually; reporting a technical problem does not "
        "automatically imply Negative sentiment."
    ),
    ("D0015", "urgency"): (
        "PROPOSED NOTE (not a Product Owner decision): renewals are not being "
        "recorded and revenue is affected. Complete business-process blockage "
        "and workaround availability are not established."
    ),
    ("D0016", "sentiment"): (
        "PROPOSED NOTE (not a Product Owner decision): a polite, low-urgency "
        "request with thanks; greetings and routine gratitude do not "
        "automatically imply Positive sentiment."
    ),
    ("D0017", "urgency"): (
        "PROPOSED NOTE (not a Product Owner decision): the sales team's "
        "ability to register new business is blocked, and the customer reports "
        "losing deals every hour. No workaround is described; its availability "
        "remains unconfirmed."
    ),
    ("D0018", "urgency"): (
        "PROPOSED NOTE (not a Product Owner decision): saved edits revert to "
        "previous values, substantially impairing reliable record editing. No "
        "workaround is described."
    ),
    ("D0019", "sentiment"): (
        "PROPOSED NOTE (not a Product Owner decision): a polite cleanup "
        "request; courtesy does not itself express satisfaction, so the "
        "sentiment is factual."
    ),
    ("D0019", "urgency"): (
        "PROPOSED NOTE (not a Product Owner decision): housekeeping with no "
        "immediate operational impact, hence Low."
    ),
    ("D0021", "sentiment"): (
        "PROPOSED NOTE (not a Product Owner decision): the message is a "
        "factual report of mismatched figures; no explicit emotional "
        "evaluation is expressed."
    ),
    ("D0026", "urgency"): (
        "PROPOSED NOTE (not a Product Owner decision): the date format causes "
        "recurring confusion when planning deadlines, creating meaningful "
        "operational inconvenience rather than a purely cosmetic issue."
    ),
    ("D0029", "sentiment"): (
        "PROPOSED NOTE (not a Product Owner decision): a feature request; "
        "positive expectations about a future capability do not imply "
        "satisfaction with the existing product."
    ),
}


def read_labels(path: str) -> dict:
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return {r["ticket_id"]: {f: r[f] for f in FIELDS} for r in rows}


def main() -> int:
    hermes = read_labels(os.path.join(ANNOT, "dev_labels_hermes_draft.csv"))
    chatgpt = read_labels(os.path.join(ANNOT, "dev_labels_chatgpt_review.csv"))
    final = read_labels(os.path.join(ROOT, "evals", "dev_labels.csv"))
    out_path = os.path.join(ANNOT, "dev_adjudication.csv")

    with open(out_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "ticket_id",
                "field",
                "hermes_original",
                "chatgpt_review",
                "product_owner_final",
                "rationale",
            ],
        )
        writer.writeheader()
        for ticket_id, field in DISPUTED:
            writer.writerow(
                {
                    "ticket_id": ticket_id,
                    "field": field,
                    "hermes_original": hermes[ticket_id][field],
                    "chatgpt_review": chatgpt[ticket_id][field],
                    "product_owner_final": final[ticket_id][field],
                    "rationale": RATIONALE[(ticket_id, field)],
                }
            )
    print(f"wrote {len(DISPUTED)} disputed fields -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
