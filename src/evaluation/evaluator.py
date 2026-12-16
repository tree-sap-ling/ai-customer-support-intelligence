"""Offline, deterministic evaluation of saved classification predictions.

The evaluator compares saved predictions with reference labels and produces a
machine-readable report plus a concise terminal summary. It is pure,
deterministic and independent of the LongCat client.

Two evidence formats are supported:

* **legacy** (schema ``1.0.0``) — the frozen single-ticket development
  baseline. Read without migration or modification.
* **request** (schema ``1.1.0``) — ticket-level predictions plus request-level
  telemetry.

Policy:

- Missing and invalid predictions count as incorrect in every quality metric
  and are never removed from a denominator.
- Duplicate ticket IDs, duplicate request IDs, invalid prediction-to-request
  links and inconsistent request configuration are rejected explicitly.
- Request telemetry is counted exactly once per request. Tokens and latency are
  never duplicated across ticket records.
- Missing telemetry stays missing: it is excluded from latency/token
  statistics and reported through coverage, never converted to zero. Invalid
  telemetry (non-finite, negative or wrongly typed) is excluded from
  statistics and from valid coverage, and distinguished from absent values.
- Incomplete token coverage is never treated as complete experiment cost. A
  reported total is the sum over measured requests only, and monetary cost is
  always unknown.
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
    validate_reference_mapping,
)
from .metrics import (
    FAILED_LABEL,
    MISSING_LABEL,
    classification_field_metrics,
    latency_statistics,
    token_statistics,
)
from .request_format import (
    detect_format,
    request_ticket_ids,
    validate_request_bundle,
    validate_request_reality,
    validate_request_record,
    validate_ticket_links,
)
from .request_metrics import (
    amortized_latency_per_ticket,
    critical_urgency_recall,
    coverage,
    request_latency_statistics,
    request_token_totals,
    tokens_per_ticket,
)

REPORT_SCHEMA_VERSION = "1.1.0"

# Legacy (ticket-level) metadata fields reported through metadata coverage.
LEGACY_METADATA_FIELDS = (
    "model",
    "prompt_version",
    "taxonomy_version",
    "latency_seconds",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
)

# Request-level telemetry fields reported through coverage.
REQUEST_TELEMETRY_FIELDS = (
    "latency_seconds",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
)

CRITICAL_URGENCY_LABEL = "Critical"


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

    ``bundle`` is the decoded prediction bundle (legacy or request format).
    ``reference`` maps ticket ID to its reference classification fields.
    ``taxonomy`` is the approved taxonomy used to judge structural validity.

    Raises :class:`EvaluationDataError` for duplicate IDs, unexpected IDs,
    invalid prediction-to-request links, inconsistent configuration,
    unsupported formats or malformed records.
    """
    fmt = detect_format(bundle)
    validate_reference_mapping(reference, taxonomy)
    if fmt == "legacy":
        return _evaluate_legacy(bundle, reference, taxonomy)
    return _evaluate_request(bundle, reference, taxonomy)


# --- legacy (single-ticket) evaluation -------------------------------------

def _evaluate_legacy(
    bundle: dict,
    reference: Dict[str, dict],
    taxonomy: Taxonomy,
) -> dict:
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

    baseline = records[0] if records else None
    if baseline is not None:
        for index, record in enumerate(records):
            for field in CONFIG_FIELDS:
                if record.get(field) != baseline.get(field):
                    raise EvaluationDataError(
                        f"inconsistent experiment configuration: field {field!r} "
                        f"differs between records"
                    )

    quality, mismatches, counts, review_flags = _ticket_quality(by_id, reference, taxonomy)
    latency, tokens, metadata_coverage = _legacy_telemetry(by_id, reference, counts)

    total_expected = len(reference_ids)
    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "evidence_format": "legacy_single_ticket",
        "experiment": bundle.get("experiment"),
        "git_commit": bundle.get("git_commit"),
        "deterministic": True,
        "counts": counts,
        "structural_validity": {
            "valid": counts["successful_predictions"],
            "invalid": counts["attempted_predictions"] - counts["successful_predictions"],
            "rate": (
                counts["successful_predictions"] / counts["attempted_predictions"]
            ) if counts["attempted_predictions"] else 0.0,
            "denominator": "attempted ticket predictions",
        },
        "quality": quality,
        "mismatches": mismatches,
        "human_review": {
            "flags": review_flags,
            "rate": (review_flags / total_expected) if total_expected else 0.0,
            "denominator": "total expected tickets",
        },
        "latency_seconds": latency,
        "tokens": tokens,
        "metadata_coverage": metadata_coverage,
        "monetary_cost": {
            "value": None,
            "status": "unknown",
            "reason": "no verified pricing data is available",
        },
    }
    return report


def _ticket_quality(by_id, reference, taxonomy):
    """Compute ticket-level quality shared by both formats."""
    expected_ids = sorted(reference)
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
    attempted_count = len([tid for tid in expected_ids if tid in by_id])
    failed = attempted_count - successful
    missing_count = len(expected_ids) - attempted_count

    quality: Dict[str, dict] = {}
    for field in CLASSIFICATION_FIELDS:
        expected_values = [reference[ticket_id][field] for ticket_id in expected_ids]
        predicted_values = [predicted[ticket_id][field] for ticket_id in expected_ids]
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

    review_flags = 0
    for ticket_id in expected_ids:
        record = by_id.get(ticket_id)
        if record is None or not valid_flags[ticket_id]:
            continue
        result = record.get("result") or {}
        if result.get("needs_human_review") is True:
            review_flags += 1

    counts = {
        "total_expected": len(expected_ids),
        "attempted_predictions": attempted_count,
        "records_present": attempted_count,
        "successful_predictions": successful,
        "failed_predictions": failed,
        "missing_predictions": missing_count,
    }
    quality["overall_label_accuracy"] = {
        "correct": overall_correct,
        "total": overall_total,
        "accuracy": (overall_correct / overall_total) if overall_total else 0.0,
    }
    quality["exact_match"] = {
        "correct": exact_correct,
        "total": len(expected_ids),
        "accuracy": (exact_correct / len(expected_ids)) if expected_ids else 0.0,
    }
    quality["mean_task_macro_f1"] = (
        sum(task_macro_f1) / len(task_macro_f1) if task_macro_f1 else 0.0
    )
    quality["critical_urgency_recall"] = critical_urgency_recall(
        [reference[ticket_id]["urgency"] for ticket_id in expected_ids],
        [predicted[ticket_id]["urgency"] for ticket_id in expected_ids],
        CRITICAL_URGENCY_LABEL,
    )
    return quality, mismatches, counts, review_flags


def _legacy_telemetry(by_id, reference, counts):
    """Compute legacy ticket-level telemetry (one request per ticket)."""
    expected_ids = sorted(reference)
    present_ids = [tid for tid in expected_ids if tid in by_id]
    latencies: List[float] = []
    input_tokens: List[int] = []
    output_tokens: List[int] = []
    total_tokens: List[int] = []
    metadata_valid = {field: 0 for field in LEGACY_METADATA_FIELDS}
    metadata_invalid = {field: 0 for field in LEGACY_METADATA_FIELDS}
    metadata_absent = {field: 0 for field in LEGACY_METADATA_FIELDS}
    config_present = {field: 0 for field in CONFIG_FIELDS}

    for ticket_id in present_ids:
        record = by_id[ticket_id]
        metadata = record.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}
        for field in ("model", "prompt_version", "taxonomy_version"):
            _tally_string_metadata(metadata, field, metadata_valid, metadata_invalid, metadata_absent)
        _tally_latency(metadata, metadata_valid, metadata_invalid, metadata_absent, latencies)
        for field, bucket in (
            ("prompt_tokens", input_tokens),
            ("completion_tokens", output_tokens),
            ("total_tokens", total_tokens),
        ):
            _tally_tokens(metadata, field, bucket, metadata_valid, metadata_invalid, metadata_absent)
        for field in CONFIG_FIELDS:
            if record.get(field) is not None:
                config_present[field] += 1

    records_present = len(present_ids)

    def cov(valid, invalid, absent, denominator):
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

    metadata_coverage = {
        "records_present": records_present,
        "metadata": cov(metadata_valid, metadata_invalid, metadata_absent, records_present),
        "request_configuration": {
            field: {
                "present": config_present[field],
                "total": records_present,
                "rate": (config_present[field] / records_present) if records_present else 0.0,
            }
            for field in config_present
        },
    }
    return (
        latency_statistics(latencies),
        {
            "input": token_statistics(input_tokens),
            "output": token_statistics(output_tokens),
            "total": token_statistics(total_tokens),
        },
        metadata_coverage,
    )


# --- request-level evaluation ----------------------------------------------

def _evaluate_request(
    bundle: dict,
    reference: Dict[str, dict],
    taxonomy: Taxonomy,
) -> dict:
    requests = validate_request_bundle(bundle)
    validate_request_reality(bundle)
    reference_ids = set(reference)
    if not reference_ids:
        raise EvaluationDataError("reference label mapping is empty")

    # --- link predictions to requests -------------------------------------
    tickets = bundle.get("tickets")
    if not isinstance(tickets, list):
        raise EvaluationDataError("request-level bundle must contain 'tickets'")

    by_id = validate_ticket_links(tickets, requests)

    unexpected = sorted(set(by_id) - reference_ids)
    if unexpected:
        raise EvaluationDataError(
            f"prediction bundle contains unexpected ticket ID(s): "
            f"{', '.join(unexpected[:5])}"
        )

    # Every requested ticket must have a prediction record.
    requested_ids = request_ticket_ids(requests)
    missing_links = sorted(set(requested_ids) - set(by_id))
    if missing_links:
        raise EvaluationDataError(
            f"requested ticket(s) have no prediction record: {', '.join(missing_links[:5])}"
        )
    # A prediction must not reference a ticket that was not requested.
    extra = sorted(set(by_id) - set(requested_ids))
    if extra:
        raise EvaluationDataError(
            f"prediction ticket(s) were not requested: {', '.join(extra[:5])}"
        )

    quality, mismatches, counts, review_flags = _ticket_quality(by_id, reference, taxonomy)
    request_block = _request_telemetry(requests, counts)

    total_expected = len(reference_ids)
    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "evidence_format": "request_level",
        "experiment": bundle.get("experiment"),
        "git_commit": bundle.get("git_commit"),
        "deterministic": True,
        "counts": counts,
        "requests": request_block["counts"],
        "structural_validity": {
            "valid": counts["successful_predictions"],
            "invalid": counts["attempted_predictions"] - counts["successful_predictions"],
            "rate": (
                counts["successful_predictions"] / counts["attempted_predictions"]
            ) if counts["attempted_predictions"] else 0.0,
            "denominator": "attempted ticket predictions",
        },
        "quality": quality,
        "mismatches": mismatches,
        "human_review": {
            "flags": review_flags,
            "rate": (review_flags / total_expected) if total_expected else 0.0,
            "denominator": "total expected tickets",
        },
        "latency_seconds": request_block["latency_seconds"],
        "tokens": request_block["tokens"],
        "tokens_per_ticket": request_block["tokens_per_ticket"],
        "amortized_latency_per_ticket_seconds": request_block[
            "amortized_latency_per_ticket_seconds"
        ],
        "request_telemetry_coverage": request_block["coverage"],
        "monetary_cost": {
            "value": None,
            "status": "unknown",
            "reason": "no verified pricing data is available",
        },
    }
    return report


def _request_telemetry(requests, counts) -> dict:
    """Compute request-level telemetry counted exactly once per request."""
    request_count = len(requests)
    request_failures = sum(1 for record in requests if record.get("status") == "failed")
    # Attempted tickets: tickets that were part of a performed request. This
    # differs from total_expected when the run was a partial experiment (pilot).
    attempted_tickets = sum(len(record.get("requested_ticket_ids", [])) for record in requests)

    latencies: List[float] = []
    input_tokens: List[int] = []
    output_tokens: List[int] = []
    total_tokens: List[int] = []
    valid = {field: 0 for field in REQUEST_TELEMETRY_FIELDS}
    invalid = {field: 0 for field in REQUEST_TELEMETRY_FIELDS}
    absent = {field: 0 for field in REQUEST_TELEMETRY_FIELDS}

    for record in requests:
        _tally_latency(record, valid, invalid, absent, latencies)
        for field, bucket in (
            ("prompt_tokens", input_tokens),
            ("completion_tokens", output_tokens),
            ("total_tokens", total_tokens),
        ):
            _tally_tokens(record, field, bucket, valid, invalid, absent)

    token_totals = request_token_totals(input_tokens, output_tokens, total_tokens)
    total_expected = counts["total_expected"]
    successful_tickets = counts["successful_predictions"]

    coverage_block = {
        "requests": request_count,
        "telemetry": {
            field: coverage(valid[field], invalid[field], absent[field], request_count)
            for field in REQUEST_TELEMETRY_FIELDS
        },
        "incomplete_measurement": {
            "token_coverage_complete": token_totals["total_count"] == request_count,
            "latency_coverage_complete": len(latencies) == request_count,
            "note": (
                "totals cover measured requests only; incomplete coverage is "
                "not treated as complete experiment cost"
            ),
        },
    }

    return {
        "counts": {
            "total_requests": request_count,
            "successful_requests": request_count - request_failures,
            "failed_requests": request_failures,
            "expected_tickets": total_expected,
            "attempted_tickets": attempted_tickets,
            "successful_tickets": successful_tickets,
            "failed_tickets": counts["failed_predictions"],
            "missing_tickets": counts["missing_predictions"],
        },
        "latency_seconds": request_latency_statistics(latencies),
        "tokens": {
            "input": token_totals["input"],
            "output": token_totals["output"],
            "total": token_totals["total"],
            "input_measured_requests": token_totals["input_count"],
            "output_measured_requests": token_totals["output_count"],
            "total_measured_requests": token_totals["total_count"],
        },
        "tokens_per_ticket": {
            "per_expected_ticket": tokens_per_ticket(token_totals["total"], total_expected),
            "per_successful_ticket": tokens_per_ticket(
                token_totals["total"], successful_tickets
            ),
            "denominator_expected": total_expected,
            "denominator_successful": successful_tickets,
        },
        "amortized_latency_per_ticket_seconds": amortized_latency_per_ticket(
            request_latency_statistics(latencies)["sum"], total_expected
        ),
        "coverage": coverage_block,
    }


# --- tally helpers ---------------------------------------------------------

def _tally_string_metadata(metadata, field, valid, invalid, absent) -> None:
    if field not in metadata or metadata[field] is None:
        absent[field] += 1
        return
    if isinstance(metadata[field], str) and metadata[field].strip():
        valid[field] += 1
    else:
        invalid[field] += 1


def _tally_latency(metadata, valid, invalid, absent, bucket) -> None:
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


def _tally_tokens(metadata, field, bucket, valid, invalid, absent) -> None:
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
        "Development evaluation (offline, deterministic)",
        "=" * 60,
        f"Evidence format:        {report['evidence_format']}",
        f"Tickets expected:        {counts['total_expected']}",
        f"Tickets attempted:       {counts.get('attempted_predictions', counts['records_present'])}",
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
        f"  Critical urgency recall: {num(quality['critical_urgency_recall']['recall'])} "
        f"({quality['critical_urgency_recall']['true_positive']}/"
        f"{quality['critical_urgency_recall']['support']})",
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
        f"  Input tokens:    {tokens['input'].get('sum') if isinstance(tokens['input'], dict) else tokens['input']}",
        f"  Output tokens:   {tokens['output'].get('sum') if isinstance(tokens['output'], dict) else tokens['output']}",
        f"  Total tokens:    {tokens['total'].get('sum') if isinstance(tokens['total'], dict) else tokens['total']}",
    ]

    if isinstance(tokens.get("total"), int):
        # Request-level tokens.total is an integer sum over measured requests.
        if not report.get("request_telemetry_coverage", {}).get(
            "incomplete_measurement", {}
        ).get("token_coverage_complete", True):
            lines.append(
                "  Telemetry scope: partial (totals cover measured requests only; "
                "not complete experiment cost)"
            )
        else:
            lines.append(
                "  Telemetry scope: complete (all requests measured)"
            )
    lines.append("")

    if report.get("requests"):
        req = report["requests"]
        lines.append(f"Requests total:          {req['total_requests']}")
        lines.append(f"Successful requests:     {req['successful_requests']}")
        lines.append(f"Failed requests:         {req['failed_requests']}")
        lines.append(f"Tickets attempted:       {req.get('attempted_tickets', 'n/a')}")
    if report.get("tokens_per_ticket"):
        tpt = report["tokens_per_ticket"]
        lines.append(
            f"Tokens per expected ticket: {num(tpt['per_expected_ticket'])}; "
            f"per successful ticket: {num(tpt['per_successful_ticket'])}"
        )
    if report.get("amortized_latency_per_ticket_seconds") is not None:
        lines.append(
            "Amortized API latency per ticket: "
            f"{num(report['amortized_latency_per_ticket_seconds'])} s "
            "(total request latency / expected tickets; not per-ticket response latency)"
        )
    lines.append("")
    lines.append(
        f"Monetary cost: {report['monetary_cost']['status']} "
        f"({report['monetary_cost']['reason']})"
    )
    return "\n".join(lines) + "\n"


def write_report(report: dict, output_path: str) -> None:
    """Write the machine-readable report as JSON.

    Serialized with ``allow_nan=False`` so a report can never contain NaN or
    Infinity.
    """
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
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
