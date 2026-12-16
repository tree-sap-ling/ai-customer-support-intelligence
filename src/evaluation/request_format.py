"""Evidence format detection and request-level validation.

The harness supports two evidence formats:

* **legacy** (schema ``1.0.0``) — one record per single-ticket request
  (``batch_size`` 1), with ticket-level metadata. This is the frozen
  development baseline format and is read without migration or modification.
* **request** (schema ``1.1.0``) — one ``tickets`` list of ticket-level
  predictions plus one ``requests`` list of request-level telemetry records.
  Tokens and latency belong to the request and are never duplicated onto
  tickets.

This module decides which format a bundle uses and validates the request-level
structure. It performs no I/O.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence

from .loader import CONFIG_FIELDS, EvaluationDataError

LEGACY_SCHEMA_VERSION = "1.0.0"
REQUEST_SCHEMA_VERSION = "1.1.0"
SUPPORTED_SCHEMA_VERSIONS = (LEGACY_SCHEMA_VERSION, REQUEST_SCHEMA_VERSION)

# Batch sizes supported by the controlled experiment (a smaller final batch is
# allowed and is validated against the requested ticket count, not this list).
SUPPORTED_REQUEST_BATCH_SIZES = (1, 5, 10, 20)

REQUEST_STATUSES = ("success", "failed")

# Request-level configuration fields that must be consistent across requests.
REQUEST_CONFIG_FIELDS = (
    "model",
    "prompt_version",
    "taxonomy_version",
    "max_tokens",
    "configured_batch_size",
)


def detect_format(bundle: dict) -> str:
    """Return ``"legacy"`` or ``"request"`` for a decoded bundle.

    Raises :class:`EvaluationDataError` for an unsupported or missing schema
    version, or for a bundle that mixes both shapes.
    """
    if not isinstance(bundle, dict):
        raise EvaluationDataError("prediction bundle must be a JSON object")

    schema_version = bundle.get("schema_version")
    if schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        raise EvaluationDataError(
            f"unsupported schema_version {schema_version!r}; supported: "
            f"{', '.join(SUPPORTED_SCHEMA_VERSIONS)}"
        )

    has_requests = "requests" in bundle
    has_records = "records" in bundle
    if has_requests and has_records:
        raise EvaluationDataError(
            "prediction bundle mixes 'records' and 'requests'; choose one format"
        )
    if schema_version == REQUEST_SCHEMA_VERSION and not has_requests:
        raise EvaluationDataError(
            "request-level bundle (schema 1.1.0) must contain 'requests'"
        )
    if schema_version == LEGACY_SCHEMA_VERSION and not has_records:
        raise EvaluationDataError(
            "legacy bundle (schema 1.0.0) must contain 'records'"
        )
    return "request" if has_requests else "legacy"


def validate_request_record(record: object, index: int) -> None:
    """Validate one request-level telemetry record.

    Every required field must be present and valid. ``requested_ticket_ids``
    must be a nonempty list of unique nonempty strings. ``configured_batch_size``
    must be a supported size; ``actual_batch_size`` must be a positive integer
    not exceeding the configured size. ``status`` must be ``success`` or
    ``failed``; a failed request must carry a controlled ``error_category``.
    """
    if not isinstance(record, dict):
        raise EvaluationDataError(f"request {index} is not a JSON object")

    request_id = record.get("request_id")
    if not isinstance(request_id, str) or not request_id.strip():
        raise EvaluationDataError(f"request {index} has an invalid request_id")

    requested = record.get("requested_ticket_ids")
    if (
        not isinstance(requested, list)
        or not requested
        or not all(
            isinstance(ticket_id, str) and ticket_id.strip() for ticket_id in requested
        )
    ):
        raise EvaluationDataError(
            f"request {index} ({request_id}) has invalid requested_ticket_ids"
        )
    if len(set(requested)) != len(requested):
        raise EvaluationDataError(
            f"request {index} ({request_id}) has duplicate requested_ticket_ids"
        )

    for field in ("model", "prompt_version", "taxonomy_version"):
        value = record.get(field)
        if not isinstance(value, str) or not value.strip():
            raise EvaluationDataError(
                f"request {index} ({request_id}) is missing required field {field!r}"
            )

    configured = record.get("configured_batch_size")
    if (
        isinstance(configured, bool)
        or not isinstance(configured, int)
        or configured not in SUPPORTED_REQUEST_BATCH_SIZES
    ):
        raise EvaluationDataError(
            f"request {index} ({request_id}) has an unsupported "
            f"configured_batch_size {configured!r}"
        )

    actual = record.get("actual_batch_size")
    if (
        isinstance(actual, bool)
        or not isinstance(actual, int)
        or actual <= 0
        or actual > configured
    ):
        raise EvaluationDataError(
            f"request {index} ({request_id}) has an invalid actual_batch_size "
            f"{actual!r} (must be 1..{configured})"
        )

    max_tokens = record.get("max_tokens")
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
        raise EvaluationDataError(
            f"request {index} ({request_id}) has an invalid max_tokens"
        )

    timeout = record.get("timeout_seconds")
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise EvaluationDataError(
            f"request {index} ({request_id}) has an invalid timeout_seconds"
        )

    status = record.get("status")
    if status not in REQUEST_STATUSES:
        raise EvaluationDataError(
            f"request {index} ({request_id}) has an invalid status {status!r}"
        )

    category = record.get("error_category")
    if status == "failed":
        if not isinstance(category, str) or not category.strip():
            raise EvaluationDataError(
                f"request {index} ({request_id}) failed but has no error_category"
            )
    else:
        if category is not None:
            raise EvaluationDataError(
                f"request {index} ({request_id}) succeeded but carries an "
                "error_category"
            )


def _build_ticket_ownership(requests: Sequence[dict]) -> Dict[str, str]:
    """Return ``{ticket_id: request_id}`` ownership, rejecting shared tickets.

    A ticket must be requested by at most one request. The same ticket appearing
    in two requests is rejected as a duplicate attempted ticket.
    """
    owner: Dict[str, str] = {}
    for record in requests:
        request_id = record["request_id"]
        for ticket_id in record["requested_ticket_ids"]:
            if ticket_id in owner:
                raise EvaluationDataError(
                    f"ticket {ticket_id!r} is requested by more than one request"
                )
            owner[ticket_id] = request_id
    return owner


def validate_request_bundle(bundle: dict) -> List[dict]:
    """Validate request-level structure and return the request records.

    Checks unique request IDs, ticket-to-request ownership, batch-size
    consistency, cross-request configuration consistency, finite positive
    timeout and error-category consistency. Prediction-to-request link
    validation is performed by the evaluator, which owns the ticket records.
    """
    requests = bundle.get("requests")
    if not isinstance(requests, list) or not requests:
        raise EvaluationDataError("'requests' must be a nonempty list")

    seen_ids = set()
    for index, record in enumerate(requests):
        validate_request_record(record, index)
        request_id = record["request_id"]
        if request_id in seen_ids:
            raise EvaluationDataError(f"duplicate request ID: {request_id}")
        seen_ids.add(request_id)

    # actual_batch_size must equal the number of requested tickets.
    for record in requests:
        if record["actual_batch_size"] != len(record["requested_ticket_ids"]):
            raise EvaluationDataError(
                f"request {record['request_id']!r} actual_batch_size "
                f"{record['actual_batch_size']} does not equal the number of "
                "requested tickets"
            )

    _build_ticket_ownership(requests)

    baseline = requests[0]
    for index, record in enumerate(requests):
        for field in REQUEST_CONFIG_FIELDS:
            if record.get(field) != baseline.get(field):
                raise EvaluationDataError(
                    f"inconsistent request configuration: field {field!r} "
                    f"differs between requests"
                )
        if record.get("timeout_seconds") != baseline.get("timeout_seconds"):
            raise EvaluationDataError(
                "inconsistent request configuration: field 'timeout_seconds' "
                "differs between requests"
            )
    return requests


def request_ticket_ids(requests: Sequence[dict]) -> List[str]:
    """Return the requested ticket IDs across requests, in request order."""
    ticket_ids: List[str] = []
    for record in requests:
        ticket_ids.extend(record["requested_ticket_ids"])
    return ticket_ids


def validate_ticket_links(
    tickets: Sequence[dict],
    requests: Sequence[dict],
) -> Dict[str, dict]:
    """Validate prediction-to-request links and return ``{ticket_id: ticket}``.

    Every ticket prediction must reference an existing request that requested
    it, and must not reference a ticket that request did not request. A failed
    request must not contain successful ticket predictions, and a successful
    request must contain a successful prediction for every requested ticket.
    Ticket statuses must be ``success`` or ``failed``.
    """
    request_index = {record["request_id"]: record for record in requests}
    owner = _build_ticket_ownership(requests)

    by_id: Dict[str, dict] = {}
    for index, ticket in enumerate(tickets):
        if not isinstance(ticket, dict):
            raise EvaluationDataError(f"ticket prediction {index} is not a JSON object")
        ticket_id = ticket.get("ticket_id")
        if not isinstance(ticket_id, str) or not ticket_id.strip():
            raise EvaluationDataError(f"ticket prediction {index} has an invalid ticket_id")
        if ticket_id in by_id:
            raise EvaluationDataError(f"duplicate prediction ticket ID: {ticket_id}")

        request_id = ticket.get("request_id")
        if not isinstance(request_id, str) or request_id not in request_index:
            raise EvaluationDataError(
                f"ticket prediction {ticket_id!r} has an invalid request link"
            )
        if owner.get(ticket_id) != request_id:
            raise EvaluationDataError(
                f"ticket prediction {ticket_id!r} is linked to a request that "
                "did not request it"
            )

        status = ticket.get("status")
        if status not in ("success", "failed"):
            raise EvaluationDataError(
                f"ticket prediction {ticket_id!r} has an invalid status"
            )
        request_status = request_index[request_id].get("status")
        if request_status == "failed" and status == "success":
            raise EvaluationDataError(
                f"ticket prediction {ticket_id!r} is successful but belongs to "
                "a failed request"
            )
        if request_status == "success" and status != "success":
            raise EvaluationDataError(
                f"ticket prediction {ticket_id!r} is not successful but belongs "
                "to a successful request"
            )
        by_id[ticket_id] = ticket

    # A successful request must have a prediction for every requested ticket.
    for record in requests:
        if record.get("status") != "success":
            continue
        for ticket_id in record["requested_ticket_ids"]:
            if ticket_id not in by_id:
                raise EvaluationDataError(
                    f"successful request {record['request_id']!r} has no "
                    f"prediction for requested ticket {ticket_id!r}"
                )
    return by_id


def validate_request_reality(bundle: dict) -> None:
    """Require explicit ``mocked=false`` for real request-level evidence."""
    if bundle.get("mocked") is not False:
        raise EvaluationDataError(
            "request-level bundle must explicitly declare mocked=false; "
            "mocked or missing reality markers are not real evidence"
        )


__all__ = [
    "LEGACY_SCHEMA_VERSION",
    "REQUEST_SCHEMA_VERSION",
    "SUPPORTED_SCHEMA_VERSIONS",
    "SUPPORTED_REQUEST_BATCH_SIZES",
    "REQUEST_STATUSES",
    "detect_format",
    "validate_request_record",
    "validate_request_bundle",
    "validate_ticket_links",
    "validate_request_reality",
    "request_ticket_ids",
]
