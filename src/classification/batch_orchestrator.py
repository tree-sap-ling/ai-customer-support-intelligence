"""Batch classification orchestration with request-level telemetry.

The public entry point is :func:`classify_tickets`. It classifies a list of
validated tickets by sending them in batches of a configured size (1, 5, 10 or
20) through the hardened :class:`LongCatClient`, and returns request-level
telemetry records alongside ticket-level classifications.

Design rules:

* The existing single-ticket API (:func:`classification.orchestrator.classify_ticket`)
  is unchanged. This module is an additional, separate path.
* No automatic retries, fallback requests, concurrency or caching. A failed
  request is recorded exactly once with its failure telemetry.
* The provider is never assumed to return results in input order. Identity is
  established by the ``ticket_id`` field.
* An invalid response never silently becomes a successful classification: the
  whole request is marked failed and no partial classifications are returned.
* Ticket IDs must be unique within a batch request.
* Request telemetry is recorded exactly once per request, including failures,
  and is never duplicated onto ticket records. Tokens and latency belong to the
  request, not to individual tickets.
* Monetary cost is never computed.

This module is independent of Streamlit, storage and aggregation.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from data import Ticket
from taxonomy import Taxonomy

from .batch_prompt_builder import BATCH_PROMPT_VERSION, build_batch_prompt
from .batch_validator import validate_batch_classification_response
from .errors import ClassificationError, ClassificationValidationError
from .longcat_client import (
    MODEL,
    ErrorMetadata,
    LongCatClient,
    LongCatClientError,
)
from .result import ClassificationResult

# Supported batch sizes for the controlled experiment. A smaller final batch
# is always allowed (the last batch may contain fewer tickets than configured).
SUPPORTED_BATCH_SIZES = (1, 5, 10, 20)


class BatchClassificationError(ClassificationError):
    """Raised for batch-level configuration and orchestration failures."""


@dataclass(frozen=True)
class TicketPrediction:
    """One ticket-level classification linked to its request.

    ``status`` is ``"success"`` or ``"failed"``. A failed ticket carries no
    classification and no ticket-level telemetry: request telemetry lives on
    :class:`RequestTelemetry` and is never duplicated here.
    """

    ticket_id: str
    request_id: str
    status: str
    result: Optional[ClassificationResult] = None
    error_category: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "ticket_id": self.ticket_id,
            "request_id": self.request_id,
            "status": self.status,
            "result": self.result.to_dict() if self.result is not None else None,
            "error_category": self.error_category,
        }


@dataclass(frozen=True)
class RequestTelemetry:
    """Request-level API telemetry, recorded exactly once per request.

    Token usage and latency belong to the request. ``configured_batch_size`` is
    the configured maximum; ``actual_batch_size`` is the number of tickets in
    this request (the final batch may be smaller). ``status`` is ``"success"``
    or ``"failed"``. ``error_category`` is a controlled category string when
    the request failed, otherwise ``None``. No monetary cost is derived.
    """

    request_id: str
    requested_ticket_ids: List[str]
    configured_batch_size: int
    actual_batch_size: int
    model: str
    prompt_version: str
    taxonomy_version: str
    max_tokens: int
    timeout_seconds: float
    status: str
    latency_seconds: Optional[float]
    prompt_tokens: Optional[int]
    completion_tokens: Optional[int]
    total_tokens: Optional[int]
    error_category: Optional[str] = None
    error_status_code: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id,
            "requested_ticket_ids": list(self.requested_ticket_ids),
            "configured_batch_size": self.configured_batch_size,
            "actual_batch_size": self.actual_batch_size,
            "model": self.model,
            "prompt_version": self.prompt_version,
            "taxonomy_version": self.taxonomy_version,
            "max_tokens": self.max_tokens,
            "timeout_seconds": self.timeout_seconds,
            "status": self.status,
            "latency_seconds": self.latency_seconds,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "error_category": self.error_category,
            "error_status_code": self.error_status_code,
        }


@dataclass
class BatchClassificationResult:
    """Aggregate result of a batch classification run.

    ``predictions`` contains one :class:`TicketPrediction` per requested ticket
    (in request order). ``requests`` contains one :class:`RequestTelemetry` per
    request performed (including failed requests), in execution order.
    """

    predictions: List[TicketPrediction] = field(default_factory=list)
    requests: List[RequestTelemetry] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "predictions": [prediction.to_dict() for prediction in self.predictions],
            "requests": [request.to_dict() for request in self.requests],
        }


def _chunk(items: Sequence[Ticket], size: int) -> List[List[Ticket]]:
    """Split ``items`` into chunks of at most ``size`` preserving order."""
    return [list(items[i : i + size]) for i in range(0, len(items), size)]


def _telemetry_from_error(
    *,
    request_id: str,
    requested_ticket_ids: List[str],
    configured_batch_size: int,
    actual_batch_size: int,
    model: str,
    taxonomy_version: str,
    max_tokens: int,
    timeout_seconds: float,
    exc: Exception,
) -> RequestTelemetry:
    """Build failed request telemetry from any exception, preserving metadata."""
    metadata: Optional[ErrorMetadata] = getattr(exc, "metadata", None)
    status_code: Optional[int] = getattr(exc, "status_code", None)

    if isinstance(metadata, ErrorMetadata):
        latency = metadata.latency_seconds
        prompt_tokens = metadata.prompt_tokens
        completion_tokens = metadata.completion_tokens
        total_tokens = metadata.total_tokens
        error_category = metadata.error_category
        if status_code is None:
            status_code = metadata.status_code
    else:
        latency = None
        prompt_tokens = None
        completion_tokens = None
        total_tokens = None
        # Controlled category only; never leak raw exception text.
        if isinstance(exc, ClassificationValidationError):
            error_category = "validation_error"
        elif isinstance(exc, LongCatClientError):
            error_category = "client_error"
        else:
            error_category = "unknown_error"

    return RequestTelemetry(
        request_id=request_id,
        requested_ticket_ids=list(requested_ticket_ids),
        configured_batch_size=configured_batch_size,
        actual_batch_size=actual_batch_size,
        model=model,
        prompt_version=BATCH_PROMPT_VERSION,
        taxonomy_version=taxonomy_version,
        max_tokens=max_tokens,
        timeout_seconds=timeout_seconds,
        status="failed",
        latency_seconds=latency,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        error_category=error_category,
        error_status_code=status_code,
    )


def _classify_request(
    tickets: List[Ticket],
    taxonomy: Taxonomy,
    client: LongCatClient,
    configured_batch_size: int,
    request_id: Optional[str] = None,
) -> tuple:
    """Classify one request (one batch of tickets).

    Returns ``(request_telemetry, predictions)``. On any failure the request is
    marked failed and every ticket in the request is marked failed with no
    classification; there is no partial success.

    ``request_id`` may be supplied by a caller that needs to persist the
    request identity before the API call (durable journaling). When omitted a
    fresh local identifier is generated.
    """
    if request_id is None:
        request_id = uuid.uuid4().hex
    requested_ids = [ticket.ticket_id for ticket in tickets]

    prompt = build_batch_prompt(taxonomy, tickets)
    messages = prompt["messages"]
    taxonomy_version = str(prompt["taxonomy_version"])

    try:
        response = client.complete(
            messages, prompt_version=BATCH_PROMPT_VERSION, taxonomy_version=taxonomy_version
        )
    except Exception as exc:  # noqa: BLE001 - converted to telemetry, never leaked
        telemetry = _telemetry_from_error(
            request_id=request_id,
            requested_ticket_ids=requested_ids,
            configured_batch_size=configured_batch_size,
            actual_batch_size=len(tickets),
            model=getattr(client, "model", MODEL),
            taxonomy_version=taxonomy_version,
            max_tokens=getattr(client, "max_tokens", 0),
            timeout_seconds=getattr(client, "timeout_seconds", 0.0),
            exc=exc,
        )
        predictions = [
            TicketPrediction(
                ticket_id=ticket_id,
                request_id=request_id,
                status="failed",
                result=None,
                error_category=telemetry.error_category,
            )
            for ticket_id in requested_ids
        ]
        return telemetry, predictions

    try:
        results = validate_batch_classification_response(
            response.content, requested_ids, taxonomy
        )
    except ClassificationValidationError as exc:
        metadata = ErrorMetadata(
            model=response.model,
            prompt_version=BATCH_PROMPT_VERSION,
            taxonomy_version=taxonomy_version,
            latency_seconds=response.latency_seconds,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            total_tokens=response.total_tokens,
            error_category="validation_error",
            status_code=None,
        )
        telemetry = RequestTelemetry(
            request_id=request_id,
            requested_ticket_ids=requested_ids,
            configured_batch_size=configured_batch_size,
            actual_batch_size=len(tickets),
            model=response.model,
            prompt_version=BATCH_PROMPT_VERSION,
            taxonomy_version=taxonomy_version,
            max_tokens=getattr(client, "max_tokens", 0),
            timeout_seconds=getattr(client, "timeout_seconds", 0.0),
            status="failed",
            latency_seconds=response.latency_seconds,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            total_tokens=response.total_tokens,
            error_category="validation_error",
            error_status_code=None,
        )
        predictions = [
            TicketPrediction(
                ticket_id=ticket_id,
                request_id=request_id,
                status="failed",
                result=None,
                error_category="validation_error",
            )
            for ticket_id in requested_ids
        ]
        del metadata  # metadata is inlined above; kept for clarity of contract
        return telemetry, predictions

    telemetry = RequestTelemetry(
        request_id=request_id,
        requested_ticket_ids=requested_ids,
        configured_batch_size=configured_batch_size,
        actual_batch_size=len(tickets),
        model=response.model,
        prompt_version=BATCH_PROMPT_VERSION,
        taxonomy_version=taxonomy_version,
        max_tokens=getattr(client, "max_tokens", 0),
        timeout_seconds=getattr(client, "timeout_seconds", 0.0),
        status="success",
        latency_seconds=response.latency_seconds,
        prompt_tokens=response.prompt_tokens,
        completion_tokens=response.completion_tokens,
        total_tokens=response.total_tokens,
        error_category=None,
        error_status_code=None,
    )
    predictions = [
        TicketPrediction(
            ticket_id=result.ticket_id,
            request_id=request_id,
            status="success",
            result=result,
            error_category=None,
        )
        for result in results
    ]
    return telemetry, predictions


def classify_tickets(
    tickets: Sequence[Ticket],
    taxonomy: Taxonomy,
    client: LongCatClient,
    *,
    batch_size: int = 1,
    request_ids: Optional[Sequence[str]] = None,
) -> BatchClassificationResult:
    """Classify tickets in batches of ``batch_size``.

    ``batch_size`` must be one of :data:`SUPPORTED_BATCH_SIZES`. The final
    batch may be smaller. Ticket IDs must be unique.

    ``request_ids`` optionally supplies one local identifier per batch, in
    batch order, so a caller can persist the request identity before the API
    call. When supplied it must contain at least one identifier per batch.

    No retries, concurrency or caching are performed. Each request is recorded
    exactly once, including failed requests.

    Raises :class:`BatchClassificationError` for an unsupported batch size
    (including booleans and non-integer values), an empty ticket list or
    duplicate ticket IDs.
    """
    if isinstance(batch_size, bool) or not isinstance(batch_size, int):
        raise BatchClassificationError(
            "batch_size must be an integer; got "
            f"{type(batch_size).__name__}"
        )
    if batch_size not in SUPPORTED_BATCH_SIZES:
        raise BatchClassificationError(
            f"unsupported batch size {batch_size!r}; supported sizes are "
            f"{', '.join(str(size) for size in SUPPORTED_BATCH_SIZES)}"
        )
    if not tickets:
        raise BatchClassificationError("ticket list must not be empty")

    ticket_list = list(tickets)
    seen = set()
    for ticket in ticket_list:
        if ticket.ticket_id in seen:
            raise BatchClassificationError(
                f"duplicate ticket_id {ticket.ticket_id!r}"
            )
        seen.add(ticket.ticket_id)

    outcome = BatchClassificationResult()
    chunks = _chunk(ticket_list, batch_size)
    for index, chunk in enumerate(chunks):
        supplied_id = None
        if request_ids is not None:
            if index >= len(request_ids):
                raise BatchClassificationError(
                    "request_ids must supply one identifier per batch"
                )
            supplied_id = request_ids[index]
        telemetry, predictions = _classify_request(
            chunk, taxonomy, client, batch_size, request_id=supplied_id
        )
        outcome.requests.append(telemetry)
        outcome.predictions.extend(predictions)
    return outcome


__all__ = [
    "SUPPORTED_BATCH_SIZES",
    "BatchClassificationError",
    "BatchClassificationResult",
    "TicketPrediction",
    "RequestTelemetry",
    "classify_tickets",
]
