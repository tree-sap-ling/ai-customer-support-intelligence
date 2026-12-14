#!/usr/bin/env python3
"""Historical one-time holdout evaluation preparation (Sprint 3.3.2).

Reads the preserved Hermes holdout snapshot, reconstructs the frozen ChatGPT
alternative annotations, computes pre-adjudication agreement with the Python
standard library, applies the Product Owner's final decisions to the reference
labels, and writes the human adjudication log.

This is a historical, one-time evaluation preparation utility. It is NOT part
of the application runtime and must not be used for classifier implementation,
prompt construction, model selection or optimisation. The holdout dataset is
frozen; this script refuses to run once the freeze manifest exists and never
overwrites existing outputs, so the frozen artifacts cannot be regenerated or
silently replaced. A future dataset version requires explicit Product Owner
approval. The holdout input tickets are never modified.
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

# Alternative (ChatGPT) values applied to the Hermes draft.
CHATGPT_ALT = {
    "H0001": {"sentiment": "Neutral", "urgency": "High"},
    "H0002": {"urgency": "Medium"},
    "H0004": {"urgency": "Medium"},
    "H0005": {"urgency": "High"},
    "H0007": {"subcategory": "PERF-OUTAGE", "sentiment": "Neutral"},
    "H0008": {"sentiment": "Neutral"},
    "H0009": {"category": "Other", "subcategory": "OTHER-COMPLIMENT"},
    "H0010": {"sentiment": "Neutral", "urgency": "High"},
    "H0012": {"urgency": "Medium"},
    "H0016": {"sentiment": "Neutral"},
    "H0018": {"category": "Performance", "subcategory": "PERF-OUTAGE"},
    "H0019": {"urgency": "Medium"},
    "H0021": {"category": "Usability", "subcategory": "UX-NAVIGATION", "urgency": "Medium"},
    "H0022": {"sentiment": "Neutral"},
    "H0031": {"category": "Product Functionality", "subcategory": "FUNC-REPORT"},
    "H0032": {"subcategory": "AUTH-RECOVERY"},
    "H0034": {"sentiment": "Neutral"},
    "H0036": {"sentiment": "Neutral"},
    "H0037": {"sentiment": "Negative"},
    "H0039": {"urgency": "High"},
    "H0042": {"urgency": "Medium"},
    "H0044": {"urgency": "Low"},
    "H0053": {"subcategory": "INT-THIRD-PARTY"},
    "H0056": {"urgency": "Low"},
    "H0059": {"category": "Integrations", "subcategory": "INT-EXPORT"},
}

# Three approved field-level exceptions over the ChatGPT alternative. H0021
# carries two approved fields in a single entry.
PO_EXCEPTIONS = {
    "H0007": {"subcategory": "PERF-SLOW"},
    "H0021": {"category": "Product Functionality", "subcategory": "FUNC-CREATE"},
}

# Rationales (architect-proposed, not verbatim Product Owner wording).
RATIONALE = {
    "H0001": "Material reporting error, but the ledger provides a temporary alternative. No explicit emotional dissatisfaction.",
    "H0002": "Partial API degradation with throttling as a workaround.",
    "H0004": "2FA enrolment is blocked, but the compliance deadline is still ahead and no immediate operational blockage is reported.",
    "H0005": "Suspicious login attempts require prompt security review, but successful compromise is not confirmed.",
    "H0007": "Periodic dashboard degradation; retain PERF-SLOW. No explicit emotional dissatisfaction.",
    "H0008": "Routine polite refund request without positive evaluation of existing service.",
    "H0009": "Explicit praise of onboarding without an actionable issue.",
    "H0010": "Unreliable task reassignment causes missed work and materially disrupts handoffs. The message describes consequences without explicit emotional evaluation.",
    "H0012": "Reports can be run individually as a workable alternative.",
    "H0016": "Factual description of a workflow problem without explicit emotional dissatisfaction.",
    "H0018": "The team's core task board is unavailable; this is an availability issue rather than a reporting defect.",
    "H0019": "Duplicate notifications cause employees to ignore notifications, creating meaningful operational inconvenience.",
    "H0021": "The customer explicitly cannot create records. Retain FUNC-CREATE, while acknowledging uncertainty about the underlying cause and scope. Medium urgency is approved.",
    "H0022": "Factual report of blocked authentication without explicit emotional dissatisfaction.",
    "H0031": "Report generation fails, but no timeout is reported. The financial close is critically blocked.",
    "H0032": "Initial account access is blocked by a missing invitation and failed resend.",
    "H0034": "Factual description of repeated session interruptions.",
    "H0036": "Positive expectations about a future integration are not satisfaction with existing functionality.",
    "H0037": "The customer explicitly expresses concern about unauthorised access.",
    "H0039": "External vendor failure disrupts customer communications and switching providers is difficult.",
    "H0042": "Account suspension is a risk, not a confirmed current blockage.",
    "H0044": "Data access request for an audit without an explicit immediate deadline.",
    "H0053": "External connector configuration failure; INT-THIRD-PARTY is the closest available code. Do not assume the external vendor caused the problem.",
    "H0056": "Informational request for security-related documentation without stated immediate operational impact.",
    "H0059": "Existing export operation fails; no timeout is reported. Export is the dominant issue.",
}


def read_labels(path: str) -> dict:
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return {r["ticket_id"]: {f: r[f] for f in FIELDS} for r in rows}


def write_labels(path: str, labels: dict, ids: list) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["ticket_id"] + FIELDS,
                                lineterminator="\r\n")
        writer.writeheader()
        for ticket_id in ids:
            row = {"ticket_id": ticket_id}
            row.update(labels[ticket_id])
            writer.writerow(row)


def kappa(a: list, b: list, order: list) -> tuple:
    n = len(a)
    obs = sum(1 for x, y in zip(a, b) if x == y) / n
    ca, cb = Counter(a), Counter(b)
    exp = sum((ca[l] / n) * (cb[l] / n) for l in order)
    return (obs - exp) / (1 - exp), obs, exp


def confusion(a: list, b: list, order: list) -> dict:
    m = {x: {y: 0 for y in order} for x in order}
    for x, y in zip(a, b):
        m[x][y] += 1
    return {"labels": order, "rows_annotator_a": m}


def main() -> int:
    hermes_path = os.path.join(ANNOT, "holdout_labels_hermes_draft.csv")
    chatgpt_path = os.path.join(ANNOT, "holdout_labels_chatgpt_review.csv")
    final_path = os.path.join(ROOT, "evals", "holdout_labels.csv")
    agreement_path = os.path.join(RESULTS, "holdout_annotation_agreement.json")
    log_path = os.path.join(ANNOT, "holdout_adjudication.csv")
    manifest_path = os.path.join(ROOT, "evals", "holdout_manifest.json")

    # Fail-closed: the frozen dataset must never be regenerated. If the freeze
    # manifest exists, or any output artifact already exists, refuse to run.
    if os.path.exists(manifest_path):
        print("ERROR: evals/holdout_manifest.json already exists; the holdout "
              "dataset is frozen. Refusing to regenerate it.")
        return 1
    for path in (chatgpt_path, final_path, agreement_path, log_path):
        if os.path.exists(path):
            print(f"ERROR: output artifact already exists, refusing to "
                  f"overwrite: {path}")
            return 1

    hermes = read_labels(hermes_path)
    ids = sorted(hermes)

    chatgpt = {}
    for t in ids:
        row = dict(hermes[t])
        row.update(CHATGPT_ALT.get(t, {}))
        chatgpt[t] = row
    write_labels(chatgpt_path, chatgpt, ids)

    final = {}
    for t in ids:
        row = dict(chatgpt[t])
        if t in PO_EXCEPTIONS:
            row.update(PO_EXCEPTIONS[t])
        final[t] = row
    write_labels(final_path, final, ids)

    # Agreement metrics between the two preserved annotation files.
    a = read_labels(hermes_path)
    b = read_labels(chatgpt_path)
    per_field = {}
    disputed_fields = 0
    disputed_tickets = 0
    exact_tickets = 0
    changed_fields = 0
    changed_tickets = 0
    for t in ids:
        diffs = [f for f in FIELDS if a[t][f] != b[t][f]]
        if diffs:
            disputed_tickets += 1
            disputed_fields += len(diffs)
        else:
            exact_tickets += 1
        if any(final[t][f] != a[t][f] for f in FIELDS):
            changed_tickets += 1
        for f in FIELDS:
            if final[t][f] != a[t][f]:
                changed_fields += 1
    for f in FIELDS:
        va = [a[t][f] for t in ids]
        vb = [b[t][f] for t in ids]
        agree = sum(1 for x, y in zip(va, vb) if x == y)
        if f == "sentiment":
            order = SENTIMENT_ORDER
        elif f == "urgency":
            order = URGENCY_ORDER
        else:
            order = sorted(set(va) | set(vb))
        k, obs, exp = kappa(va, vb, order)
        per_field[f] = {
            "agreement": f"{agree}/{len(ids)}",
            "cohen_kappa": round(k, 6),
            "observed_agreement": round(obs, 6),
            "expected_agreement": round(exp, 6),
            "confusion_matrix": confusion(va, vb, order),
        }
    total = sum(int(per_field[f]["agreement"].split("/")[0]) for f in FIELDS)
    agreement = {
        "measurement_type": "inter_annotator_agreement_pre_adjudication",
        "note": ("Holdout agreement between the original Hermes annotations and "
                 "the frozen ChatGPT alternative annotations, before human "
                 "adjudication. Annotation agreement, not classifier accuracy."),
        "tickets": len(ids),
        "classification_fields": len(ids) * len(FIELDS),
        "fields": per_field,
        "overall_field_agreement": f"{total}/{len(ids) * len(FIELDS)}",
        "exact_ticket_agreement": f"{exact_tickets}/{len(ids)}",
        "disputed_fields": disputed_fields,
        "disputed_tickets": disputed_tickets,
        "changed_fields_vs_hermes": changed_fields,
        "changed_tickets_vs_hermes": changed_tickets,
    }
    with open(agreement_path, "w", encoding="utf-8") as handle:
        json.dump(agreement, handle, indent=2, ensure_ascii=False)
        handle.write("\n")

    # Adjudication log: exactly the disputed fields.
    with open(log_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["ticket_id", "field", "hermes_original",
                        "chatgpt_review", "product_owner_final", "rationale"],
            lineterminator="\r\n",
        )
        writer.writeheader()
        for t in ids:
            for f in FIELDS:
                if a[t][f] != b[t][f]:
                    writer.writerow({
                        "ticket_id": t,
                        "field": f,
                        "hermes_original": a[t][f],
                        "chatgpt_review": b[t][f],
                        "product_owner_final": final[t][f],
                        "rationale": (
                            "Architect-proposed explanation accompanying a "
                            "Product Owner-approved label; not a verbatim "
                            "Product Owner statement. "
                            + RATIONALE.get(t, "")
                        ).strip(),
                    })

    print("tickets:", len(ids))
    print("overall:", agreement["overall_field_agreement"])
    print("exact:", agreement["exact_ticket_agreement"])
    print("disputed fields/tickets:", disputed_fields, disputed_tickets)
    print("changed fields/tickets:", changed_fields, changed_tickets)
    for f in FIELDS:
        print(f"  {f}: {per_field[f]['agreement']} kappa={per_field[f]['cohen_kappa']}")
    print("final sentiment:", dict(Counter(final[t]["sentiment"] for t in ids)))
    print("final urgency:", dict(Counter(final[t]["urgency"] for t in ids)))
    print("subcats:", len({final[t]['subcategory'] for t in ids}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
