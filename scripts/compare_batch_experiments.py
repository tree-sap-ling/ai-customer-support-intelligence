#!/usr/bin/env python3
"""Offline, deterministic comparison of the batch-size experiments.

Standard library only. No network calls, no credentials, no holdout data.

The script verifies the integrity of the saved experiment evidence and
reproduces the quality, token and latency metrics from the existing evaluation
harness, then writes a machine-readable ``comparison.json``.

It never modifies the saved evidence. The output path is reserved exclusively
and an existing file is refused, so the original artifacts cannot be
overwritten.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from evaluation import (  # noqa: E402
    EvaluationDataError,
    evaluate_files,
    format_terminal_summary,
    verify_baseline_integrity,
)
from evaluation.loader import (  # noqa: E402
    ensure_output_available,
    read_prediction_bundle,
    read_reference_labels,
    sha256_file,
)
from evaluation.request_format import (  # noqa: E402
    request_ticket_ids,
    validate_request_bundle,
    validate_request_reality,
    validate_ticket_links,
)

DEFAULT_RESULTS_DIR = os.path.join(REPO_ROOT, "evals", "results", "batch_size_v1_0_0")
DEFAULT_BASELINE_PREDICTIONS = os.path.join(
    REPO_ROOT, "evals", "results", "dev_baseline_v1_0_0_predictions.json"
)
DEFAULT_BASELINE_METRICS = os.path.join(
    REPO_ROOT, "evals", "results", "dev_baseline_v1_0_0_metrics.json"
)
DEFAULT_REFERENCE = os.path.join(REPO_ROOT, "evals", "dev_labels.csv")
DEFAULT_DATASET = os.path.join(REPO_ROOT, "evals", "dev_tickets.csv")
DEFAULT_TAXONOMY = os.path.join(REPO_ROOT, "configs", "taxonomy.json")

COMPARISON_SCHEMA_VERSION = "1.0.0"

# The original evidence artifacts recorded in manifest.json, in a stable
# order. The manifest itself and the two baseline files are verified
# separately. The merged batch-5 journal was not retained as a separate
# artifact; the merged bundle is reconstructed from pilot + remainder.
ARTIFACT_NAMES = (
    "experiment_plan.json",
    "batch_5_pilot_predictions.json",
    "batch_5_pilot_predictions.json.journal",
    "batch_5_pilot_metrics.json",
    "batch_5_remainder_predictions.json",
    "batch_5_remainder_predictions.json.journal",
    "batch_5_predictions.json",
    "batch_5_metrics.json",
    "batch_10_predictions.json",
    "batch_10_predictions.json.journal",
    "batch_10_metrics.json",
    "batch_20_predictions.json",
    "batch_20_predictions.json.journal",
    "batch_20_metrics.json",
)

VARIANT_FILES = {
    5: "batch_5_predictions.json",
    10: "batch_10_predictions.json",
    20: "batch_20_predictions.json",
}


class ComparisonError(EvaluationDataError):
    """Raised for any comparison or integrity violation."""


# --- integrity -------------------------------------------------------------

def _load_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def verify_manifest(results_dir: str, manifest: dict) -> dict:
    """Verify manifest structure, artifact hashes and the baseline hashes."""
    problems: List[str] = []

    declared_artifacts = manifest.get("artifacts_sha256")
    if not isinstance(declared_artifacts, dict) or not declared_artifacts:
        raise ComparisonError("manifest is missing artifacts_sha256")

    # Exactly the declared artifacts must be present; missing or unexpected
    # entries are reported.
    for name in ARTIFACT_NAMES:
        path = os.path.join(results_dir, name)
        if not os.path.exists(path):
            problems.append(f"missing artifact: {name}")
            continue
        actual = sha256_file(path)
        declared = declared_artifacts.get(name)
        if declared is None:
            problems.append(f"artifact not declared in manifest: {name}")
        elif actual != declared:
            problems.append(f"artifact hash mismatch: {name}")

    unexpected = sorted(set(declared_artifacts) - set(ARTIFACT_NAMES))
    if unexpected:
        problems.append(
            "manifest declares unexpected artifacts: " + ", ".join(unexpected)
        )

    baseline = manifest.get("baseline_sha256")
    if not isinstance(baseline, dict):
        raise ComparisonError("manifest is missing baseline_sha256")
    for name, expected in baseline.items():
        path = os.path.join(REPO_ROOT, "evals", "results", name)
        if not os.path.exists(path):
            problems.append(f"missing baseline artifact: {name}")
            continue
        if sha256_file(path) != expected:
            problems.append(f"baseline hash mismatch: {name}")

    if problems:
        raise ComparisonError("; ".join(problems))

    return {
        "artifacts_verified": len(ARTIFACT_NAMES),
        "baseline_hashes_verified": len(baseline),
        "manifest_source_commit": manifest.get("source_commit"),
        "manifest_experiment": manifest.get("experiment"),
        "manifest_dataset": manifest.get("dataset"),
    }


def verify_provenance(results_dir: str, manifest: dict) -> dict:
    """Verify that every request-level artifact shares one consistent provenance."""
    source_commit = manifest.get("source_commit")
    if not isinstance(source_commit, str) or not source_commit.strip():
        raise ComparisonError("manifest source_commit is missing or invalid")

    checked: List[str] = []
    provenance: Dict[str, dict] = {}
    for name in ARTIFACT_NAMES:
        if not name.endswith("_predictions.json"):
            continue
        bundle = _load_json(os.path.join(results_dir, name))
        if bundle.get("git_commit") != source_commit:
            raise ComparisonError(
                f"{name} git_commit does not match the manifest source commit"
            )
        if bundle.get("mocked") is not False:
            raise ComparisonError(
                f"{name} must declare mocked=false for real evidence"
            )
        if not bundle.get("dataset_sha256") or not bundle.get("taxonomy_sha256"):
            raise ComparisonError(f"{name} is missing dataset or taxonomy hash")
        if not bundle.get("batch_prompt_sha256") or not bundle.get("client_sha256"):
            raise ComparisonError(f"{name} is missing prompt or client hash")
        checked.append(name)
        provenance[name] = {
            "git_commit": bundle.get("git_commit"),
            "dataset_sha256": bundle.get("dataset_sha256"),
            "taxonomy_sha256": bundle.get("taxonomy_sha256"),
            "batch_prompt_version": bundle.get("batch_prompt_version"),
            "batch_prompt_sha256": bundle.get("batch_prompt_sha256"),
            "client_sha256": bundle.get("client_sha256"),
            "requested_model": bundle.get("requested_model"),
            "configured_batch_size": bundle.get("configured_batch_size"),
            "max_tokens": bundle.get("max_tokens"),
            "timeout_seconds": bundle.get("timeout_seconds"),
            "mocked": bundle.get("mocked"),
        }

    # All request-level bundles must agree on the shared provenance fields.
    reference = next(iter(provenance.values()))
    for name, record in provenance.items():
        for field in (
            "git_commit",
            "dataset_sha256",
            "taxonomy_sha256",
            "batch_prompt_version",
            "batch_prompt_sha256",
            "client_sha256",
            "requested_model",
        ):
            if record[field] != reference[field]:
                raise ComparisonError(
                    f"inconsistent provenance field {field!r} in {name}"
                )
    return {
        "source_commit": source_commit,
        "artifacts_checked": checked,
        "provenance": provenance,
    }


def verify_request_links(bundle: dict, name: str) -> dict:
    """Validate request-ticket links, statuses, configuration and telemetry."""
    requests = validate_request_bundle(bundle)
    validate_request_reality(bundle)
    tickets = bundle.get("tickets")
    if not isinstance(tickets, list):
        raise ComparisonError(f"{name} is missing 'tickets'")
    by_id = validate_ticket_links(tickets, requests)

    requested_ids = request_ticket_ids(requests)
    if len(requested_ids) != len(set(requested_ids)):
        raise ComparisonError(f"{name} requests the same ticket more than once")

    measured_requests = sum(
        1
        for record in requests
        if isinstance(record.get("total_tokens"), int)
    )
    measured_latency = sum(
        1
        for record in requests
        if isinstance(record.get("latency_seconds"), (int, float))
    )
    return {
        "requests": len(requests),
        "tickets": len(tickets),
        "unique_requested_tickets": len(set(requested_ids)),
        "token_coverage_complete": measured_requests == len(requests),
        "latency_coverage_complete": measured_latency == len(requests),
        "attempted_ticket_count": sum(
            len(record["requested_ticket_ids"]) for record in requests
        ),
    }


def verify_pilot_remainder_merge(results_dir: str) -> dict:
    """Verify that pilot + remainder equals the full batch-5 evidence."""
    pilot = _load_json(os.path.join(results_dir, "batch_5_pilot_predictions.json"))
    remainder = _load_json(
        os.path.join(results_dir, "batch_5_remainder_predictions.json")
    )
    merged = _load_json(os.path.join(results_dir, "batch_5_predictions.json"))

    pilot_tickets = {t["ticket_id"] for t in pilot.get("tickets", [])}
    remainder_tickets = {t["ticket_id"] for t in remainder.get("tickets", [])}
    merged_tickets = {t["ticket_id"] for t in merged.get("tickets", [])}

    if pilot_tickets & remainder_tickets:
        raise ComparisonError("pilot and remainder share ticket IDs")
    if pilot_tickets | remainder_tickets != merged_tickets:
        raise ComparisonError(
            "pilot + remainder ticket set does not match batch_5_predictions.json"
        )

    # Request IDs and ticket outcomes must be preserved by the merge.
    pilot_requests = {r["request_id"] for r in pilot.get("requests", [])}
    remainder_requests = {r["request_id"] for r in remainder.get("requests", [])}
    merged_requests = {r["request_id"] for r in merged.get("requests", [])}
    if pilot_requests | remainder_requests != merged_requests:
        raise ComparisonError(
            "pilot + remainder request IDs do not match batch_5_predictions.json"
        )

    # Ticket payloads must be identical after the merge.
    def ticket_key(record):
        return json.dumps(record, sort_keys=True, ensure_ascii=False)

    merged_by_id = {t["ticket_id"]: ticket_key(t) for t in merged.get("tickets", [])}
    for source, label in ((pilot, "pilot"), (remainder, "remainder")):
        for record in source.get("tickets", []):
            if merged_by_id.get(record["ticket_id"]) != ticket_key(record):
                raise ComparisonError(
                    f"{label} ticket {record['ticket_id']} changed during merge"
                )

    # Configuration must be identical across pilot, remainder and merged.
    def config(bundle):
        return (
            bundle.get("configured_batch_size"),
            bundle.get("max_tokens"),
            bundle.get("timeout_seconds"),
            bundle.get("batch_prompt_version"),
            bundle.get("requested_model"),
        )

    if not (config(pilot) == config(remainder) == config(merged)):
        raise ComparisonError(
            "pilot, remainder and merged batch-5 configuration differ"
        )

    return {
        "pilot_requests": len(pilot.get("requests", [])),
        "remainder_requests": len(remainder.get("requests", [])),
        "merged_requests": len(merged.get("requests", [])),
        "pilot_tickets": len(pilot_tickets),
        "remainder_tickets": len(remainder_tickets),
        "merged_tickets": len(merged_tickets),
        "merge_consistent": True,
    }


# --- metrics ---------------------------------------------------------------

def _critical_precision_recall(report: dict) -> dict:
    """Return Critical urgency precision and recall from a report."""
    urgency = report["quality"]["urgency"]
    recall_block = report["quality"].get("critical_urgency_recall")
    precision = None
    for row in urgency.get("per_class", []):
        if row.get("label") == "Critical":
            precision = row.get("precision")
            break
    return {
        "precision": precision,
        "recall": recall_block.get("recall") if recall_block else None,
        "support": recall_block.get("support") if recall_block else None,
        "true_positive": recall_block.get("true_positive") if recall_block else None,
    }


def _variant_metrics(report: dict, bundle: dict) -> dict:
    counts = report["counts"]
    requests = report["requests"]
    return {
        "batch_size": bundle.get("configured_batch_size"),
        "expected_tickets": counts["total_expected"],
        "attempted_tickets": requests["attempted_tickets"],
        "successful_tickets": counts["successful_predictions"],
        "failed_tickets": counts["failed_predictions"],
        "missing_tickets": counts["missing_predictions"],
        "request_count": requests["total_requests"],
        "successful_requests": requests["successful_requests"],
        "failed_requests": requests["failed_requests"],
        "quality": {
            "category_accuracy": report["quality"]["category"]["accuracy"],
            "subcategory_accuracy": report["quality"]["subcategory"]["accuracy"],
            "sentiment_accuracy": report["quality"]["sentiment"]["accuracy"],
            "urgency_accuracy": report["quality"]["urgency"]["accuracy"],
            "overall_label_accuracy": report["quality"]["overall_label_accuracy"][
                "accuracy"
            ],
            "exact_match": report["quality"]["exact_match"]["accuracy"],
            "mean_task_macro_f1": report["quality"]["mean_task_macro_f1"],
            "critical_urgency": _critical_precision_recall(report),
        },
        "tokens": {
            "input": report["tokens"]["input"],
            "output": report["tokens"]["output"],
            "total": report["tokens"]["total"],
            "per_expected_ticket": report["tokens_per_ticket"]["per_expected_ticket"],
            "per_successful_ticket": report["tokens_per_ticket"][
                "per_successful_ticket"
            ],
        },
        "latency_seconds": report["latency_seconds"],
        "amortized_latency_per_ticket_seconds": report[
            "amortized_latency_per_ticket_seconds"
        ],
        "telemetry_coverage": report["request_telemetry_coverage"]["incomplete_measurement"],
    }


def _relative(value: Optional[float], baseline: Optional[float]) -> Optional[float]:
    """Return ``value / baseline`` (None when either side is unknown or zero)."""
    if value is None or baseline in (None, 0):
        return None
    return value / baseline


def build_comparison(results_dir: str, reference_path: str, taxonomy_path: str) -> dict:
    """Build the full comparison report from the saved evidence."""
    manifest_path = os.path.join(results_dir, "manifest.json")
    if not os.path.exists(manifest_path):
        raise ComparisonError(f"manifest not found: {manifest_path}")
    manifest = _load_json(manifest_path)

    integrity = verify_manifest(results_dir, manifest)
    provenance = verify_provenance(results_dir, manifest)
    merge = verify_pilot_remainder_merge(results_dir)

    # Reproduce the frozen batch-1 baseline through the same harness.
    baseline_report = evaluate_files(
        DEFAULT_BASELINE_PREDICTIONS, reference_path, taxonomy_path
    )

    variants: Dict[str, dict] = {}
    link_summaries: Dict[str, dict] = {}
    for batch_size, filename in VARIANT_FILES.items():
        bundle = read_prediction_bundle(os.path.join(results_dir, filename))
        link_summaries[str(batch_size)] = verify_request_links(bundle, filename)
        report = evaluate_files(
            os.path.join(results_dir, filename), reference_path, taxonomy_path
        )
        variants[str(batch_size)] = _variant_metrics(report, bundle)

    # The batch-5 evidence must cover the same 30 tickets as the baseline.
    baseline_ids = set(read_reference_labels(reference_path))
    for key, summary in link_summaries.items():
        if summary["unique_requested_tickets"] != len(baseline_ids):
            raise ComparisonError(
                f"batch {key} does not cover the full development ticket set"
            )
        if not summary["token_coverage_complete"]:
            raise ComparisonError(f"batch {key} has incomplete token coverage")
        if not summary["latency_coverage_complete"]:
            raise ComparisonError(f"batch {key} has incomplete latency coverage")

    # Baseline batch-1 metrics, expressed in the same shape.
    baseline_block = {
        "batch_size": 1,
        "expected_tickets": baseline_report["counts"]["total_expected"],
        "attempted_tickets": baseline_report["counts"]["attempted_predictions"],
        "successful_tickets": baseline_report["counts"]["successful_predictions"],
        "request_count": baseline_report["counts"]["attempted_predictions"],
        "quality": {
            "category_accuracy": baseline_report["quality"]["category"]["accuracy"],
            "subcategory_accuracy": baseline_report["quality"]["subcategory"][
                "accuracy"
            ],
            "sentiment_accuracy": baseline_report["quality"]["sentiment"]["accuracy"],
            "urgency_accuracy": baseline_report["quality"]["urgency"]["accuracy"],
            "overall_label_accuracy": baseline_report["quality"][
                "overall_label_accuracy"
            ]["accuracy"],
            "exact_match": baseline_report["quality"]["exact_match"]["accuracy"],
            "mean_task_macro_f1": baseline_report["quality"]["mean_task_macro_f1"],
            "critical_urgency": _critical_precision_recall(baseline_report),
        },
        "tokens": {
            "input": baseline_report["tokens"]["input"]["sum"],
            "output": baseline_report["tokens"]["output"]["sum"],
            "total": baseline_report["tokens"]["total"]["sum"],
        },
        "latency_seconds": baseline_report["latency_seconds"],
        "amortized_latency_per_ticket_seconds": (
            baseline_report["latency_seconds"]["sum"]
            / baseline_report["counts"]["total_expected"]
        ),
    }

    relative: Dict[str, dict] = {}
    for key, block in variants.items():
        relative[key] = {
            "tokens_total_vs_baseline": _relative(
                block["tokens"]["total"], baseline_block["tokens"]["total"]
            ),
            "latency_total_vs_baseline": _relative(
                block["latency_seconds"]["sum"],
                baseline_block["latency_seconds"]["sum"],
            ),
            "requests_vs_baseline": _relative(
                block["request_count"], baseline_block["request_count"]
            ),
            "overall_label_accuracy_delta": (
                block["quality"]["overall_label_accuracy"]
                - baseline_block["quality"]["overall_label_accuracy"]
            ),
            "exact_match_delta": (
                block["quality"]["exact_match"]
                - baseline_block["quality"]["exact_match"]
            ),
        }

    report = {
        "schema_version": COMPARISON_SCHEMA_VERSION,
        "experiment": manifest.get("experiment"),
        "source_commit": manifest.get("source_commit"),
        "dataset": manifest.get("dataset"),
        "deterministic": True,
        "integrity": {
            **integrity,
            "merge": merge,
            "request_links": link_summaries,
            "all_telemetry_complete": all(
                s["token_coverage_complete"] and s["latency_coverage_complete"]
                for s in link_summaries.values()
            ),
        },
        "provenance": provenance,
        "baseline_batch_1": baseline_block,
        "variants": variants,
        "relative_to_baseline": relative,
        "monetary_cost": {
            "value": None,
            "status": "unknown",
            "reason": "no verified pricing data is available",
        },
        "notes": [
            "Amortized latency per ticket is total request latency divided by "
            "expected tickets; it is not the latency of an individual ticket "
            "response.",
            "Quality metrics are computed over all 30 development tickets with "
            "missing/failed predictions counted as incorrect.",
            "Batch 20 is the most promising tested batch variant, not an "
            "asserted production default.",
        ],
    }
    return report


def format_summary(report: dict) -> str:
    """Return a concise terminal summary of the comparison."""
    lines = [
        "Batch-size experiment comparison (offline, deterministic)",
        "=" * 62,
        f"Source commit: {report['source_commit']}",
        f"Baseline SHA-256 verified: {report['integrity']['baseline_hashes_verified']}",
        f"Artifacts verified: {report['integrity']['artifacts_verified']}",
        "",
        f"{'batch':>5} {'req':>4} {'overall':>8} {'exact':>8} {'meanF1':>8} "
        f"{'tokens':>8} {'lat(s)':>9} {'P95(s)':>8}",
    ]
    base = report["baseline_batch_1"]
    lines.append(
        f"{1:>5} {base['request_count']:>4} "
        f"{base['quality']['overall_label_accuracy'] * 100:>7.2f}% "
        f"{base['quality']['exact_match'] * 100:>7.2f}% "
        f"{base['quality']['mean_task_macro_f1']:>8.4f} "
        f"{base['tokens']['total']:>8} "
        f"{base['latency_seconds']['sum']:>9.2f} "
        f"{base['latency_seconds']['p95']:>8.2f}"
    )
    for key in ("5", "10", "20"):
        block = report["variants"][key]
        q = block["quality"]
        lines.append(
            f"{key:>5} {block['request_count']:>4} "
            f"{q['overall_label_accuracy'] * 100:>7.2f}% "
            f"{q['exact_match'] * 100:>7.2f}% "
            f"{q['mean_task_macro_f1']:>8.4f} "
            f"{block['tokens']['total']:>8} "
            f"{block['latency_seconds']['sum']:>9.2f} "
            f"{block['latency_seconds']['p95']:>8.2f}"
        )
    lines += [
        "",
        "Amortized latency per ticket (not per-ticket response latency):",
    ]
    lines.append(f"  batch 1: {base['amortized_latency_per_ticket_seconds']:.4f} s")
    for key in ("5", "10", "20"):
        lines.append(
            f"  batch {key}: "
            f"{report['variants'][key]['amortized_latency_per_ticket_seconds']:.4f} s"
        )
    lines += [
        "",
        f"Monetary cost: {report['monetary_cost']['status']} "
        f"({report['monetary_cost']['reason']})",
    ]
    return "\n".join(lines) + "\n"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline deterministic comparison of batch-size experiments."
    )
    parser.add_argument("--results-dir", default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--reference", default=DEFAULT_REFERENCE)
    parser.add_argument("--taxonomy", default=DEFAULT_TAXONOMY)
    parser.add_argument(
        "--output",
        help="Path to write comparison.json. Must not already exist.",
    )
    parser.add_argument(
        "--print-summary", action="store_true", help="Print the terminal summary."
    )
    return parser


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        report = build_comparison(args.results_dir, args.reference, args.taxonomy)
    except (EvaluationDataError, ComparisonError) as exc:
        print(f"COMPARISON FAILURE: {exc}", file=sys.stderr)
        return 2

    if args.print_summary:
        print(format_summary(report))

    if args.output:
        try:
            ensure_output_available(args.output)
        except EvaluationDataError as exc:
            print(f"OUTPUT UNAVAILABLE: {exc}", file=sys.stderr)
            return 2
        with open(args.output, "x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, allow_nan=False)
            handle.write("\n")
        print(f"Comparison written to: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
