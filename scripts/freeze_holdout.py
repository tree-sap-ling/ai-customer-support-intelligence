#!/usr/bin/env python3
"""Historical one-time holdout freeze utility (Sprint 3.3.2).

Computes actual SHA-256 hashes, coverage and distributions from the frozen
artifacts and writes evals/holdout_manifest.json. Standard library only.

This is a historical, one-time freeze utility, not part of the application
runtime. It is fail-closed: it refuses to run if the manifest already exists,
and it creates the manifest with exclusive file creation so an existing freeze
can never be overwritten. Integrity verification must compare the existing
manifest hashes against the actual files; the manifest is never regenerated to
make changed files pass validation. The current manifest and its freeze date
must not be regenerated or changed.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
from collections import Counter
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVALS = os.path.join(ROOT, "evals")
ANNOT = os.path.join(EVALS, "annotations")
RESULTS = os.path.join(EVALS, "results")
EXCLUDED = ["H0011", "H0014", "H0020", "H0022", "H0024",
            "H0034", "H0036", "H0041", "H0051", "H0054"]


def sha256(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def read_rows(path: str) -> list:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def dist(rows, field):
    return dict(Counter(r[field] for r in rows))


def main() -> int:
    out = os.path.join(EVALS, "holdout_manifest.json")

    # Fail-closed: never regenerate an existing freeze. The manifest is a
    # versioned integrity contract, not a rebuildable artifact.
    if os.path.exists(out):
        print("ERROR: evals/holdout_manifest.json already exists; the holdout "
              "dataset is frozen. Refusing to regenerate the manifest.")
        return 1

    tickets = read_rows(os.path.join(EVALS, "holdout_tickets.csv"))
    labels = read_rows(os.path.join(EVALS, "holdout_labels.csv"))
    label_by_id = {r["ticket_id"]: r for r in labels}
    full_ids = [r["ticket_id"] for r in labels]
    reduced_ids = [t for t in full_ids if t not in EXCLUDED]

    def subset(ids):
        rows = [label_by_id[t] for t in ids]
        return {
            "tickets": len(rows),
            "categories_covered": len({r["category"] for r in rows}),
            "subcategories_covered": len({r["subcategory"] for r in rows}),
            "sentiment_distribution": dist(rows, "sentiment"),
            "urgency_distribution": dist(rows, "urgency"),
        }

    manifest = {
        "dataset_name": "holdout",
        "dataset_version": "1.0.0",
        "status": "frozen",
        "taxonomy_version": "1.0.0",
        "input_tickets_file": "evals/holdout_tickets.csv",
        "reference_labels_file": "evals/holdout_labels.csv",
        "taxonomy_file": "configs/taxonomy.json",
        "sha256": {
            "input_tickets": sha256(os.path.join(EVALS, "holdout_tickets.csv")),
            "reference_labels": sha256(os.path.join(EVALS, "holdout_labels.csv")),
            "taxonomy": sha256(os.path.join(ROOT, "configs", "taxonomy.json")),
            "original_hermes_annotations": sha256(
                os.path.join(ANNOT, "holdout_labels_hermes_draft.csv")),
            "alternative_chatgpt_annotations": sha256(
                os.path.join(ANNOT, "holdout_labels_chatgpt_review.csv")),
            "adjudication_log": sha256(
                os.path.join(ANNOT, "holdout_adjudication.csv")),
        },
        "ticket_count": len(tickets),
        "reference_record_count": len(labels),
        "coverage": {
            "categories": len({r["category"] for r in labels}),
            "subcategories": len({r["subcategory"] for r in labels}),
        },
        "sentiment_distribution": dist(labels, "sentiment"),
        "urgency_distribution": dist(labels, "urgency"),
        "subsets": {
            "full_holdout": {
                "description": "All 60 tickets; primary reported benchmark.",
                "ticket_ids": full_ids,
                **subset(full_ids),
            },
            "reduced_overlap": {
                "description": ("50-ticket sensitivity analysis excluding the "
                                "ten pre-registered overlapping scenarios; not "
                                "a second independent holdout."),
                "excluded_ticket_ids": EXCLUDED,
                "ticket_ids": reduced_ids,
                **subset(reduced_ids),
            },
        },
        "annotation_methodology": (
            "Original AI-assisted annotation (Hermes), a second AI-assisted "
            "alternative annotation (ChatGPT) reconstructed before it inspected "
            "individual Hermes labels, pre-adjudication agreement metrics, and "
            "Product Owner adjudication of the 34 disputed fields. Rationales "
            "are architect-proposed, not verbatim Product Owner wording."
        ),
        "product_owner_approval": "approved-final-for-dataset-v1.0.0",
        "freeze_date": date.today().isoformat(),
        "known_limitations": [
            "Synthetic data is not production-representative.",
            "The same engineering agent authored development and holdout data.",
            "The alternative annotation was not fully blind (aggregate "
            "distributions and project context were known).",
            "Both original annotators were AI systems, not independent humans.",
            "The Product Owner approved the disputed fields; unanimous fields "
            "were not independently human-reviewed one by one.",
            "Some scenarios remain semantically similar to development examples.",
            "The reduced-overlap subset is not guaranteed to be independent; "
            "both subsets share records.",
            "Rare classes have very small sample sizes.",
            "Agreement metrics measure annotation agreement, not classifier "
            "accuracy.",
            "No classification benchmark has been performed yet.",
        ],
    }

    out = os.path.join(EVALS, "holdout_manifest.json")
    with open(out, "x", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print("wrote", out)
    print("full:", subset(full_ids))
    print("reduced:", subset(reduced_ids))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
