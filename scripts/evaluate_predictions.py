#!/usr/bin/env python3
"""Offline, deterministic evaluation CLI for saved classification predictions.

Standard library only. No network calls, no credentials, no holdout data.

Usage:

    python3 scripts/evaluate_predictions.py \
        --predictions evals/results/dev_baseline_v1_0_0_predictions.json \
        --reference evals/dev_labels.csv \
        --taxonomy configs/taxonomy.json \
        --output evals/results/dev_baseline_v1_0_0_metrics.json \
        --verify-integrity

The evaluator compares saved predictions with reference labels and writes a
machine-readable JSON report plus a terminal summary. Missing and invalid
predictions count as incorrect; monetary cost stays unknown.
"""

from __future__ import annotations

import argparse
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from evaluation import (  # noqa: E402
    BASELINE_PREDICTIONS_SHA256,
    EvaluationDataError,
    evaluate_files,
    format_terminal_summary,
    validate_output_path,
    verify_baseline_integrity,
    write_report,
)
from evaluation.loader import sha256_file  # noqa: E402


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline deterministic evaluation of saved predictions."
    )
    parser.add_argument(
        "--predictions",
        required=True,
        help="Path to the saved prediction bundle JSON.",
    )
    parser.add_argument(
        "--reference",
        required=True,
        help="Path to the reference labels CSV.",
    )
    parser.add_argument(
        "--taxonomy",
        default=os.path.join(REPO_ROOT, "configs", "taxonomy.json"),
        help="Path to the approved taxonomy JSON (default: configs/taxonomy.json).",
    )
    parser.add_argument(
        "--dataset",
        default=os.path.join(REPO_ROOT, "evals", "dev_tickets.csv"),
        help="Path to the development ticket CSV used for hash verification.",
    )
    parser.add_argument(
        "--client",
        default=os.path.join(REPO_ROOT, "src", "classification", "longcat_client.py"),
        help="Path to the source client used for hash verification.",
    )
    parser.add_argument(
        "--output",
        help="Path to write the machine-readable JSON report.",
    )
    parser.add_argument(
        "--verify-integrity",
        action="store_true",
        help="Verify evidence integrity before evaluating.",
    )
    parser.add_argument(
        "--expected-predictions-sha256",
        default=None,
        help="Expected SHA-256 of the prediction bundle (default: the frozen "
        "development baseline hash).",
    )
    parser.add_argument(
        "--expected-ticket-count",
        type=int,
        default=None,
        help="Expected number of development tickets.",
    )
    return parser


def main(argv=None) -> int:
    args = _parser().parse_args(argv)

    # Reject unsafe output paths before any work or writing.
    if args.output:
        try:
            validate_output_path(
                args.output,
                [args.predictions, args.reference, args.taxonomy, args.dataset, args.client],
            )
        except EvaluationDataError as exc:
            print(f"UNSAFE OUTPUT PATH: {exc}", file=sys.stderr)
            return 2

    predictions_sha = args.expected_predictions_sha256 or BASELINE_PREDICTIONS_SHA256
    expected_dataset_sha = None
    expected_reference_sha = None
    expected_taxonomy_sha = None
    expected_client_sha = None
    if args.verify_integrity:
        try:
            bundle_hashes = _read_bundle_hashes(args.predictions)
            expected_dataset_sha = bundle_hashes.get("dataset_sha256")
            expected_reference_sha = bundle_hashes.get("reference_labels_sha256")
            expected_taxonomy_sha = bundle_hashes.get("taxonomy_sha256")
            expected_client_sha = bundle_hashes.get("client_sha256")
        except EvaluationDataError as exc:
            print(f"INTEGRITY FAILURE: {exc}", file=sys.stderr)
            return 2

    if args.verify_integrity:
        try:
            verified = verify_baseline_integrity(
                args.predictions,
                args.reference,
                dataset_path=args.dataset,
                taxonomy_path=args.taxonomy,
                client_path=args.client,
                expected_predictions_sha256=predictions_sha,
                expected_dataset_sha256=expected_dataset_sha,
                expected_reference_labels_sha256=expected_reference_sha,
                expected_taxonomy_sha256=expected_taxonomy_sha,
                expected_client_sha256=expected_client_sha,
                expected_ticket_count=args.expected_ticket_count,
            )
            print("Evidence integrity verified:")
            for key, value in verified.items():
                print(f"  {key}: {value}")
            print()
        except EvaluationDataError as exc:
            print(f"INTEGRITY FAILURE: {exc}", file=sys.stderr)
            return 2

    try:
        report = evaluate_files(args.predictions, args.reference, args.taxonomy)
    except EvaluationDataError as exc:
        print(f"EVALUATION FAILURE: {exc}", file=sys.stderr)
        return 2

    summary = format_terminal_summary(report)
    print(summary)

    if args.output:
        write_report(report, args.output)
        print(f"\nMachine-readable report written to: {args.output}")

    return 0


def _read_bundle_hashes(path: str) -> dict:
    import json

    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise EvaluationDataError(f"cannot read prediction bundle: {exc}") from exc
    if not isinstance(data, dict):
        raise EvaluationDataError("prediction bundle must be a JSON object")
    return data


if __name__ == "__main__":
    raise SystemExit(main())
