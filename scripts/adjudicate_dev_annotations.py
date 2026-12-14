#!/usr/bin/env python3
"""Adjudicate the development annotations (Sprint 3.2.1).

Reads the preserved Hermes snapshot, reconstructs the ChatGPT alternative
annotations, applies the Product Owner's approved decisions to the reference
labels, and computes inter-annotator agreement metrics from the two preserved
annotation files using only the Python standard library.

Inputs:
- evals/annotations/dev_labels_hermes_draft.csv  (original Hermes labels)
- evals/annotations/dev_labels_chatgpt_review.csv (alternative annotations)

Outputs:
- evals/dev_labels.csv                          (post-adjudication reference)
- evals/results/dev_annotation_agreement.json   (agreement metrics)
- prints a verification summary

The input tickets file is never touched.
"""

from __future__ import annotations

import csv
import json
import os
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANNOT = os.path.join(ROOT, "evals", "annotations")
RESULTS = os.path.join(ROOT, "evals", "results")
FIELDS = ["category", "subcategory", "sentiment", "urgency"]
SENTIMENT_ORDER = ["Positive", "Neutral", "Negative"]
URGENCY_ORDER = ["Low", "Medium", "High", "Critical"]

# ChatGPT alternative values, reconstructed from the original Hermes labels.
CHATGPT_ALT = {
    "D0003": {"urgency": "High"},
    "D0004": {"sentiment": "Neutral"},
    "D0006": {"urgency": "Low"},
    "D0008": {"sentiment": "Neutral"},
    "D0014": {"sentiment": "Neutral"},
    "D0015": {"urgency": "High"},
    "D0016": {"sentiment": "Neutral"},
    "D0017": {"urgency": "Critical"},
    "D0018": {"urgency": "High"},
    "D0019": {"sentiment": "Neutral", "urgency": "Low"},
    "D0021": {"sentiment": "Neutral"},
    "D0026": {"urgency": "Medium"},
    "D0029": {"sentiment": "Neutral"},
}

# Product Owner approved final decisions.
PO_FINAL = {
    "D0003": {"urgency": "High"},
    "D0004": {"sentiment": "Neutral"},
    "D0006": {"urgency": "Medium"},
    "D0008": {"sentiment": "Neutral"},
    "D0014": {"sentiment": "Neutral"},
    "D0015": {"urgency": "High"},
    "D0016": {"sentiment": "Neutral"},
    "D0017": {"urgency": "Critical"},
    "D0018": {"urgency": "High"},
    "D0019": {"sentiment": "Neutral", "urgency": "Low"},
    "D0021": {"sentiment": "Neutral"},
    "D0026": {"urgency": "Medium"},
    "D0029": {"sentiment": "Neutral"},
}


def read_labels(path: str) -> dict:
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return {r["ticket_id"]: {f: r[f] for f in FIELDS} for r in rows}


def write_labels(path: str, labels: dict, ids: list) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["ticket_id"] + FIELDS)
        writer.writeheader()
        for ticket_id in ids:
            row = {"ticket_id": ticket_id}
            row.update(labels[ticket_id])
            writer.writerow(row)


def kappa(labels_a: list, labels_b: list, order: list) -> tuple:
    """Unweighted Cohen's kappa with explicit label ordering."""
    n = len(labels_a)
    assert n == len(labels_b) and n > 0
    obs = sum(1 for a, b in zip(labels_a, labels_b) if a == b) / n
    ca = Counter(labels_a)
    cb = Counter(labels_b)
    exp = sum((ca[l] / n) * (cb[l] / n) for l in order)
    return (obs - exp) / (1 - exp), obs, exp


def confusion(labels_a: list, labels_b: list, order: list) -> dict:
    """Confusion matrix: rows = annotator A, columns = annotator B."""
    matrix = {a: {b: 0 for b in order} for a in order}
    for a, b in zip(labels_a, labels_b):
        matrix[a][b] += 1
    return {"labels": order, "rows_annotator_a": matrix}


def main() -> int:
    hermes_path = os.path.join(ANNOT, "dev_labels_hermes_draft.csv")
    chatgpt_path = os.path.join(ANNOT, "dev_labels_chatgpt_review.csv")
    final_path = os.path.join(ROOT, "evals", "dev_labels.csv")
    agreement_path = os.path.join(RESULTS, "dev_annotation_agreement.json")

    hermes = read_labels(hermes_path)
    ids = sorted(hermes)

    chatgpt = {}
    for ticket_id in ids:
        row = dict(hermes[ticket_id])
        row.update(CHATGPT_ALT.get(ticket_id, {}))
        chatgpt[ticket_id] = row
    write_labels(chatgpt_path, chatgpt, ids)

    final = {}
    for ticket_id in ids:
        row = dict(hermes[ticket_id])
        row.update(PO_FINAL.get(ticket_id, {}))
        final[ticket_id] = row
    write_labels(final_path, final, ids)

    # Agreement metrics computed from the two preserved annotation files.
    a = read_labels(hermes_path)
    b = read_labels(chatgpt_path)
    per_field = {}
    changed_fields = 0
    changed_tickets = 0
    exact_tickets = 0
    disputed_fields = 0
    disputed_tickets = 0
    for ticket_id in ids:
        diffs = [f for f in FIELDS if a[ticket_id][f] != b[ticket_id][f]]
        if diffs:
            disputed_tickets += 1
            disputed_fields += len(diffs)
        else:
            exact_tickets += 1
        if any(final[ticket_id][f] != a[ticket_id][f] for f in FIELDS):
            changed_tickets += 1
        for f in FIELDS:
            if final[ticket_id][f] != a[ticket_id][f]:
                changed_fields += 1
    for f in FIELDS:
        va = [a[t][f] for t in ids]
        vb = [b[t][f] for t in ids]
        agree = sum(1 for x, y in zip(va, vb) if x == y)
        order = SENTIMENT_ORDER if f == "sentiment" else (
            URGENCY_ORDER if f == "urgency" else sorted(set(va) | set(vb))
        )
        k, obs, exp = kappa(va, vb, order)
        if f in ("sentiment", "urgency"):
            matrix = confusion(va, vb, order)
            per_field[f] = {
                "agreement": f"{agree}/{len(ids)}",
                "cohen_kappa": round(k, 4),
                "observed_agreement": round(obs, 4),
                "expected_agreement": round(exp, 4),
                "confusion_matrix": matrix,
            }
        else:
            per_field[f] = {
                "agreement": f"{agree}/{len(ids)}",
                "cohen_kappa": round(k, 4),
                "observed_agreement": round(obs, 4),
                "expected_agreement": round(exp, 4),
                "diagonal_counts": {
                    label: sum(
                        1 for x, y in zip(va, vb) if x == label and y == label
                    )
                    for label in order
                },
                "note": "Full agreement; off-diagonal entries are zero.",
            }
    total_agree = sum(
        int(per_field[f]["agreement"].split("/")[0]) for f in FIELDS
    )
    agreement = {
        "measurement_type": "inter_annotator_agreement_pre_adjudication",
        "note": (
            "Agreement between the original Hermes annotations and the "
            "alternative ChatGPT review annotations, before human adjudication."
        ),
        "tickets": len(ids),
        "fields": per_field,
        "overall_field_agreement": f"{total_agree}/{len(ids) * len(FIELDS)}",
        "exact_ticket_agreement": f"{exact_tickets}/{len(ids)}",
        "disputed_fields": disputed_fields,
        "disputed_tickets": disputed_tickets,
        "changed_fields_vs_hermes": changed_fields,
        "changed_tickets_vs_hermes": changed_tickets,
    }
    os.makedirs(RESULTS, exist_ok=True)
    with open(agreement_path, "w", encoding="utf-8") as handle:
        json.dump(agreement, handle, indent=2, ensure_ascii=False)
        handle.write("\n")

    print("tickets:", len(ids))
    print("overall_field_agreement:", agreement["overall_field_agreement"])
    print("exact_ticket_agreement:", agreement["exact_ticket_agreement"])
    print("disputed_fields:", disputed_fields, "disputed_tickets:", disputed_tickets)
    print("changed_fields_vs_hermes:", changed_fields, "changed_tickets_vs_hermes:", changed_tickets)
    for f in FIELDS:
        print(f"  {f}: {per_field[f]['agreement']} kappa={per_field[f]['cohen_kappa']}")
    print("sentiment final:", dict(Counter(final[t]['sentiment'] for t in ids)))
    print("urgency final:", dict(Counter(final[t]['urgency'] for t in ids)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
