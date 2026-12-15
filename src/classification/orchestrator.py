"""Single-ticket classification orchestration.

The public entry point is :func:`classify_ticket`. It wires together, in order:

1. the versioned prompt builder (taxonomy-driven, no few-shot examples);
2. an injected LongCat client (transport may be a mock);
3. strict response validation against the taxonomy.

It returns a :class:`ClassificationResult` and a :class:`ClassificationMetadata`
record. Failures are raised as exceptions and are never converted into a
default classification.

Failed attempts keep the telemetry that was available: the typed exceptions
carry an immutable :class:`ErrorMetadata` record with the requested model,
prompt version, taxonomy version, elapsed time, token usage when present, a
controlled error category and the numeric HTTP status when applicable. When a
provider response was received but classification validation failed, its
latency and available token usage are preserved.

The orchestrator is independent of Streamlit, storage and aggregation. It
performs no batching, retries, caching or concurrency.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from data import Ticket
from taxonomy import Taxonomy

from .errors import ClassificationError, ClassificationValidationError
from .longcat_client import (
    ENDPOINT,
    MODEL,
    ErrorMetadata,
    LongCatClient,
    LongCatClientError,
    LongCatResponse,
)
from .prompt_builder import PROMPT_VERSION, build_prompt
from .result import ClassificationResult
from .validator import validate_classification_response


@dataclass(frozen=True)
class ClassificationMetadata:
    """Request telemetry for one classification attempt.

    ``prompt_tokens``, ``completion_tokens`` and ``total_tokens`` are ``None``
    when the provider did not return usage; they are never fabricated as zero.
    No monetary cost is derived (pricing is not verified).
    """

    model: str
    prompt_version: str
    taxonomy_version: str
    latency_seconds: float
    prompt_tokens: Optional[int]
    completion_tokens: Optional[int]
    total_tokens: Optional[int]

    def to_dict(self) -> dict:
        return {
            "model": self.model,
            "prompt_version": self.prompt_version,
            "taxonomy_version": self.taxonomy_version,
            "latency_seconds": self.latency_seconds,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }


def _response_usage(response: LongCatResponse) -> tuple:
    return (
        response.prompt_tokens,
        response.completion_tokens,
        response.total_tokens,
    )


def classify_ticket(
    ticket: Ticket,
    taxonomy: Taxonomy,
    client: LongCatClient,
) -> tuple:
    """Classify one validated ticket end to end.

    Returns ``(ClassificationResult, ClassificationMetadata)``.

    Raises:
        LongCatClientError: for transport, HTTP, timeout, malformed provider
            response, empty content or a non-``stop`` finish reason.
        ClassificationValidationError: when the model response violates the
            classification contract or the taxonomy. Its ``metadata`` preserves
            the provider latency and token usage when a response was received.
    """
    prompt = build_prompt(taxonomy, ticket)
    messages = prompt["messages"]
    prompt_version = str(prompt["prompt_version"])
    taxonomy_version = str(prompt["taxonomy_version"])

    try:
        response = client.complete(
            messages, prompt_version=prompt_version, taxonomy_version=taxonomy_version
        )
    except LongCatClientError:
        raise

    try:
        result = validate_classification_response(
            response.content, ticket.ticket_id, taxonomy
        )
    except ClassificationValidationError as exc:
        # A provider response was received but the classification is invalid:
        # preserve its latency and available token usage on the exception.
        prompt_tokens, completion_tokens, total_tokens = _response_usage(response)
        metadata = ErrorMetadata(
            model=response.model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=response.latency_seconds,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            error_category="validation_error",
            status_code=None,
        )
        raise ClassificationValidationError(
            str(exc), metadata=metadata, status_code=None
        ) from None

    metadata = ClassificationMetadata(
        model=response.model,
        prompt_version=prompt_version,
        taxonomy_version=taxonomy_version,
        latency_seconds=response.latency_seconds,
        prompt_tokens=response.prompt_tokens,
        completion_tokens=response.completion_tokens,
        total_tokens=response.total_tokens,
    )
    return result, metadata


__all__ = [
    "ClassificationResult",
    "ClassificationMetadata",
    "ErrorMetadata",
    "ClassificationError",
    "ClassificationValidationError",
    "LongCatClientError",
    "classify_ticket",
    "PROMPT_VERSION",
    "ENDPOINT",
    "MODEL",
]
