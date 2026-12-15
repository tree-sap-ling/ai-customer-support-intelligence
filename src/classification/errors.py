"""Explicit error types for the single-ticket classification engine.

Every failure mode raises one of these exceptions. A failure is never converted
into a default classification (for example ``Other`` / ``Neutral`` / ``Low``);
callers can therefore distinguish a successful result from a failure by type.
"""

from __future__ import annotations

from typing import Optional

from .longcat_client import ErrorMetadata


class ClassificationError(Exception):
    """Base class for all classification engine failures."""


class ClassificationValidationError(ClassificationError):
    """Raised when a model response violates the classification contract.

    This covers invalid JSON, duplicate keys, missing or unexpected fields,
    wrong types, empty required text, an incorrect ``ticket_id``, unknown
    category/subcategory values, invalid category/subcategory pairs, unsupported
    sentiment or urgency, inconsistent human-review fields and truncated
    responses.

    The message is a controlled description naming a known contract field. It
    never contains customer ticket text, provider response bodies, arbitrary
    model-generated values, key names or credentials.

    ``metadata`` preserves the request telemetry available for the failed
    attempt (model, prompt version, taxonomy version, elapsed time, token
    usage, controlled error category and numeric HTTP status when applicable).
    Token usage is ``None`` when unavailable and no cost is derived.
    """

    def __init__(
        self,
        message: str,
        *,
        metadata: Optional[ErrorMetadata] = None,
        status_code: Optional[int] = None,
    ):
        super().__init__(message)
        self.metadata = metadata
        self.status_code = status_code
