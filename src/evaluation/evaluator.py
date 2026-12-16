"""Offline, deterministic evaluation of saved classification predictions.

The evaluator compares a saved prediction bundle with reference labels and
produces a machine-readable report plus a concise terminal summary. It is
pure, deterministic and independent of the LongCat client: it never makes a
network request, never reads credentials and never imports the provider
transport.

Policy:

- Missing and invalid predictions count as incorrect in every quality metric
  and are never removed from a denominator.
- Duplicate ticket IDs, unexpected ticket IDs and inconsistent experiment
  configurations are rejected explicitly.
- The current evidence format supports single-ticket requests only; batch
  sizes greater than 1 are rejected because request-level telemetry is not yet
  supported.
- Missing telemetry stays missing: it is excluded from latency/token
  statistics and reported through metadata coverage, never converted to zero.
  Invalid telemetry (non-finite, negative or wrongly typed values) is excluded
  from statistics and from valid coverage, and is distinguished from absent
  values.
- Monetary cost is never computed; it stays unknown unless verified pricing
  data exists.
"""

from __future__ import annotations

import json
import math
from typing import Dict, List, Optional

from classification.validator import (
    ClassificationValidationError,
    validate_classification_response,
)
from taxonomy import Taxonomy

from .loader import (
    CLASSIFICATION_FIELDS,
    CONFIG_FIELDS,
    EvaluationDataError,
    read_prediction_bundle,
    read_reference_labels,
    validate_record_configuration,
)
from .metrics import (
    FAILED_LABEL,
    MISSING_LABEL,
    classification_field_metrics,
    latency_statistics,
    token_statistics,
)

REPORT_SCHEMA_VERSION = "1.0.0"

# Metadata fields whose presence is reported through metadata coverage.
METADATA_FIELDS = (
    "model",
    "prompt_version",
    "taxonomy_version",
    "latency_seconds",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
)


def _structural_validity(result: dict, ticket_id: str, taxonomy: Taxonomy) -> bool:
    """Return True when a saved result satisfies the classification contract."""
    try:
        validate_classification_response(json.dumps(result), ticket_id, taxonomy)
    except ClassificationValidationError:
        return False
    except (TypeError, ValueError):
        return False
    return True


def is_valid_latency(value) -> bool:
    """Return True for a finite, nonnegative number, excluding booleans."""
    if isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)):
        return False
    return math.isfinite(value) and value >= 0


def is_valid_token_count(value) -> bool:
    """Return True for a nonnegative integer, excluding booleans."""
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and value >= 0
    )


def _normalize_prediction(value: Optional[str]) -> Optional[str]:
    """Normalize ``None`` to the missing prediction sentinel."""
    return MISSING_LABEL if value is None else value


def evaluate_predictions(
    bundle: dict,
    reference: Dict[str, dict],
    taxonomy: Taxonomy,
) -> dict:
    """Evaluate a prediction bundle against reference labels.

    ``bundle`` is the decoded prediction bundle. ``reference`` maps ticket ID
    to its reference classification fields. ``taxonomy`` is the approved
    taxonomy used to judge structural validity.

    Raises :class:`EvaluationDataError` for duplicate IDs, unexpected IDs,
    inconsistent experiment configuration, unsupported batch sizes, or
    malformed records.
    """
    records = bundle.get("records")
    if not isinstance(records, list):
        raise EvaluationDataError("'records' must be a list")

    reference_ids = set(reference)
    if not reference_ids:
        raise EvaluationDataError("reference label mapping is empty")

    by_id: Dict[str, dict] = {}
    for index, record in enumerate(records):
        validate_record_configuration(record, index)
        ticket_id = record["ticket_id"]
        if ticket_id in by_id:
            raise EvaluationDataError(f"duplicate prediction ticket ID: {ticket_id}")
        by_id[ticket_id] = record

    unexpected = sorted(set(by_id) - reference_ids)
    if unexpected:
        raise EvaluationDataError(
            f"prediction bundle contains unexpected ticket ID(s): "
            f"{', '.join(unexpected[:5])}"
        )
    # Missing predictions are a normal, reportable outcome, not a hard error:
    # they count as incorrect in every quality metric.

    baseline = records[0] if records else None
    if baseline is not None:
        for index, record in enumerate(records):
            for field in CONFIG_FIELDS:
                if record.get(field) != baseline.get(field):
                    raise EvaluationDataError(
                        f"inconsistent experiment configuration: field {field!r} "
                        f"differs between records"
                    )

    expected_ids = sorted(reference_ids)
    present_ids = [ticket_id for ticket_id in expected_ids if ticket_id in by_id]

    # --- per-ticket classification values and validity ----------------------
    predicted: Dict[str, Dict[str, Optional[str]]] = {}
    valid_flags: Dict[str, bool] = {}
    for ticket_id in expected_ids:
        record = by_id.get(ticket_id)
        if record is None:
            predicted[ticket_id] = {field: MISSING_LABEL for field in CLASSIFICATION_FIELDS}
            valid_flags[ticket_id] = False
            continue
        result = record.get("result")
        if record.get("status") != "success" or not isinstance(result, dict):
            predicted[ticket_id] = {field: FAILED_LABEL for field in CLASSIFICATION_FIELDS}
            valid_flags[ticket_id] = False
            continue
        if not _structural_validity(result, ticket_id, taxonomy):
            predicted[ticket_id] = {field: FAILED_LABEL for field in CLASSIFICATION_FIELDS}
            valid_flags[ticket_id] = False
            continue
        predicted[ticket_id] = {
            field: _normalize_prediction(result.get(field))
            for field in CLASSIFICATION_FIELDS
        }
        valid_flags[ticket_id] = True

    successful = sum(1 for ticket_id in expected_ids if valid_flags[ticket_id])
    failed = len(present_ids) - successful
    missing_count = len(expected_ids) - len(present_ids)

    # --- quality metrics ----------------------------------------------------
    quality: Dict[str, dict] = {}
    for field in CLASSIFICATION_FIELDS:
        expected_values = [reference[ticket_id][field] for ticket_id in expected_ids]
        predicted_values = [predicted[ticket_id][field] for ticket_id in expected_ids]
        if len(expected_values) != len(predicted_values):
            raise EvaluationDataError(
                f"internal length mismatch for field {field!r}"
            )
        quality[field] = classification_field_metrics(expected_values, predicted_values)

    overall_correct = sum(quality[field]["correct"] for field in CLASSIFICATION_FIELDS)
    overall_total = len(expected_ids) * len(CLASSIFICATION_FIELDS)
    exact_correct = sum(
        1
        for ticket_id in expected_ids
        if all(
            predicted[ticket_id][field] == reference[ticket_id][field]
            for field in CLASSIFICATION_FIELDS
        )
    )

    task_macro_f1 = [quality[field]["macro_f1"] for field in CLASSIFICATION_FIELDS]

    # --- mismatches --------------------------------------------------------
    mismatches: List[dict] = []
    for ticket_id in expected_ids:
        for field in CLASSIFICATION_FIELDS:
            expected_value = reference[ticket_id][field]
            predicted_value = predicted[ticket_id][field]
            if predicted_value != expected_value:
                mismatches.append(
                    {
                        "ticket_id": ticket_id,
                        "field": field,
                        "expected": expected_value,
                        "predicted": (
                            None
                            if predicted_value in (MISSING_LABEL, FAILED_LABEL)
                            else predicted_value
                        ),
                        "prediction_status": (
                            "missing"
                            if predicted_value == MISSING_LABEL
                            else "failed"
                            if predicted_value == FAILED_LABEL
                            else "present"
                        ),
                    }
                )

    # --- human review ------------------------------------------------------
    review_flags = 0
    for ticket_id in expected_ids:
        record = by_id.get(ticket_id)
        if record is None or not valid_flags[ticket_id]:
            continue
        result = record.get("result") or {}
        if result.get("needs_human_review") is True:
            review_flags += 1

    # --- telemetry ---------------------------------------------------------
    latencies: List[float] = []
    input_tokens: List[int] = []
    output_tokens: List[int] = []
    total_tokens: List[int] = []
    metadata_valid = {field: 0 for field in METADATA_FIELDS}
    metadata_invalid = {field: 0 for field in METADATA_FIELDS}
    metadata_absent = {field: 0 for field in METADATA_FIELDS}
    config_present = {field: 0 for field in CONFIG_FIELDS}
    records_present = len(present_ids)

    for ticket_id in present_ids:
        record = by_id[ticket_id]
        metadata = record.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}

        for field in ("model", "prompt_version", "taxonomy_version"):
            _tally_string_metadata(
                metadata, field, metadata_valid, metadata_invalid, metadata_absent
            )
        _tally_latency(
            metadata, metadata_valid, metadata_invalid, metadata_absent, latencies
        )
        for field, bucket in (
            ("prompt_tokens", input_tokens),
            ("completion_tokens", output_tokens),
            ("total_tokens", total_tokens),
        ):
            _tally_tokens(
                metadata, field, bucket, metadata_valid, metadata_invalid, metadata_absent
            )

        for field in CONFIG_FIELDS:
            if record.get(field) is not None:
                config_present[field] += 1

    def coverage(
        valid: Dict[str, int],
        invalid: Dict[str, int],
        absent: Dict[str, int],
        denominator: int,
    ) -> Dict[str, dict]:
        return {
            field: {
                "valid": valid[field],
                "invalid": invalid[field],
                "absent": absent[field],
                "total": denominator,
                "valid_rate": (valid[field] / denominator) if denominator else 0.0,
            }
            for field in valid
        }

    total_expected = len(expected_ids)

    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "experiment": bundle.get("experiment"),
        "git_commit": bundle.get("git_commit"),
        "deterministic": True,
        "counts": {
            "total_expected": total_expected,
            "records_present": records_present,
            "successful_predictions": successful,
            "failed_predictions": failed,
            "missing_predictions": missing_count,
        },
        "structural_validity": {
            "valid": successful,
            "invalid": records_present - successful,
            "rate": (successful / records_present) if records_present else 0.0,
            "denominator": "records present",
        },
        "quality": {
            **quality,
            "overall_label_accuracy": {
                "correct": overall_correct,
                "total": overall_total,
                "accuracy": (overall_correct / overall_total) if overall_total else 0.0,
            },
            "exact_match": {
                "correct": exact_correct,
                "total": total_expected,
                "accuracy": (exact_correct / total_expected) if total_expected else 0.0,
            },
            "mean_task_macro_f1": (
                sum(task_macro_f1) / len(task_macro_f1) if task_macro_f1 else 0.0
            ),
        },
        "mismatches": mismatches,
        "human_review": {
            "flags": review_flags,
            "rate": (review_flags / total_expected) if total_expected else 0.0,
            "denominator": "total expected tickets",
        },
        "latency_seconds": latency_statistics(latencies),
        "tokens": {
            "input": token_statistics(input_tokens),
            "output": token_statistics(output_tokens),
            "total": token_statistics(total_tokens),
        },
        "metadata_coverage": {
            "records_present": records_present,
            "metadata": coverage(
                metadata_valid, metadata_invalid, metadata_absent, records_present
            ),
            "request_configuration": {
                field: {
                    "present": config_present[field],
                    "total": records_present,
                    "rate": (
                        config_present[field] / records_present
                    ) if records_present else 0.0,
                }
                for field in config_present
            },
        },
        "monetary_cost": {
            "value": None,
            "status": "unknown",
            "reason": "no verified pricing data is available",
        },
    }
    return report


def _tally_string_metadata(
    metadata: dict,
    field: str,
    valid: Dict[str, int],
    invalid: Dict[str, int],
    absent: Dict[str, int],
) -> None:
    if field not in metadata or metadata[field] is None:
        absent[field] += 1
        return
    if isinstance(metadata[field], str) and metadata[field].strip():
        valid[field] += 1
    else:
        invalid[field] += 1


def _tally_latency(
    metadata: dict,
    valid: Dict[str, int],
    invalid: Dict[str, int],
    absent: Dict[str, int],
    bucket: List[float],
) -> None:
    field = "latency_seconds"
    if field not in metadata or metadata[field] is None:
        absent[field] += 1
        return
    value = metadata[field]
    if is_valid_latency(value):
        valid[field] += 1
        bucket.append(float(value))
    else:
        invalid[field] += 1


def _tally_tokens(
    metadata: dict,
    field: str,
    bucket: List[int],
    valid: Dict[str, int],
    invalid: Dict[str, int],
    absent: Dict[str, int],
) -> None:
    if field not in metadata or metadata[field] is None:
        absent[field] += 1
        return
    value = metadata[field]
    if is_valid_token_count(value):
        valid[field] += 1
        bucket.append(value)
    else:
        invalid[field] += 1


def evaluate_files(
    predictions_path: str,
    reference_labels_path: str,
    taxonomy_path: str,
) -> dict:
    """Load the evidence files and evaluate them.

    This is the file-level entry point used by the CLI. It performs no network
    access and reads no credentials.
    """
    from taxonomy import load_taxonomy

    bundle = read_prediction_bundle(predictions_path)
    taxonomy = load_taxonomy(taxonomy_path)
    reference = read_reference_labels(reference_labels_path, taxonomy=taxonomy)
    return evaluate_predictions(bundle, reference, taxonomy)


def format_terminal_summary(report: dict) -> str:
    """Return a concise, human-readable summary of an evaluation report."""
    counts = report["counts"]
    quality = report["quality"]
    latency = report["latency_seconds"]
    tokens = report["tokens"]

    def pct(value: Optional[float]) -> str:
        return "n/a" if value is None else f"{value * 100:.4f}%"

    def num(value: Optional[float]) -> str:
        return "n/a" if value is None else f"{value:.4f}"

    lines = [
        "Development baseline evaluation (offline, deterministic)",
        "=" * 60,
        f"Tickets expected:        {counts['total_expected']}",
        f"Successful predictions:  {counts['successful_predictions']}",
        f"Failed predictions:      {counts['failed_predictions']}",
        f"Missing predictions:     {counts['missing_predictions']}",
        f"Structural validity:     {pct(report['structural_validity']['rate'])}",
        "",
        "Quality (missing/failed counted as incorrect):",
        f"  Category accuracy:     {quality['category']['correct']}/{quality['category']['total']} "
        f"({pct(quality['category']['accuracy'])})",
        f"  Subcategory accuracy:  {quality['subcategory']['correct']}/{quality['subcategory']['total']} "
        f"({pct(quality['subcategory']['accuracy'])})",
        f"  Sentiment accuracy:    {quality['sentiment']['correct']}/{quality['sentiment']['total']} "
        f"({pct(quality['sentiment']['accuracy'])})",
        f"  Urgency accuracy:       {quality['urgency']['correct']}/{quality['urgency']['total']} "
        f"({pct(quality['urgency']['accuracy'])})",
        f"  Overall label accuracy: {quality['overall_label_accuracy']['correct']}/"
        f"{quality['overall_label_accuracy']['total']} "
        f"({pct(quality['overall_label_accuracy']['accuracy'])})",
        f"  Exact match:           {quality['exact_match']['correct']}/{quality['exact_match']['total']} "
        f"({pct(quality['exact_match']['accuracy'])})",
        f"  Mean task Macro F1:    {num(quality['mean_task_macro_f1'])}",
        "",
        "Macro F1 (union): "
        + ", ".join(
            f"{field}={num(quality[field]['macro_f1'])}" for field in CLASSIFICATION_FIELDS
        ),
        "",
        f"Classification mismatches: {len(report['mismatches'])}",
        f"Human review flags:        {report['human_review']['flags']} "
        f"({pct(report['human_review']['rate'])})",
        "",
        "Telemetry (real API measurements; missing stays missing):",
        f"  Total latency:   {num(latency['sum'])} s "
        f"(mean {num(latency['mean'])}, median {num(latency['median'])}, "
        f"P95 {num(latency['p95'])})",
        f"  Latency range:   {num(latency['min'])} - {num(latency['max'])} s",
        f"  Input tokens:    {tokens['input']['sum']}",
        f"  Output tokens:   {tokens['output']['sum']}",
        f"  Total tokens:    {tokens['total']['sum']}",
        "",
        f"Monetary cost: {report['monetary_cost']['status']} "
        f"({report['monetary_cost']['reason']})",
    ]
    return "\n".join(lines)


def write_report(report: dict, path: str) -> None:
    """Write the machine-readable JSON report to ``path``.

    Serialized with ``allow_nan=False`` so the report can never contain
    ``NaN`` or ``Infinity`` tokens; such values raise ``ValueError``.
    """
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=False, allow_nan=False)
        handle.write("\n")


__all__ = [
    "REPORT_SCHEMA_VERSION",
    "evaluate_predictions",
    "evaluate_files",
    "format_terminal_summary",
    "write_report",
    "is_valid_latency",
    "is_valid_token_count",
]
