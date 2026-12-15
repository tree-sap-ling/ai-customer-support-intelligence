"""Reusable single-ticket AI classification engine.

Public interface:

- :class:`ClassificationResult` — immutable typed result contract.
- :class:`ClassificationMetadata` — request telemetry for a successful attempt
  (model, prompt version, taxonomy version, latency, token usage).
- :class:`ErrorMetadata` — immutable telemetry attached to a failed attempt.
- :func:`classify_ticket` — classify one validated ticket end to end.
- :class:`LongCatClient` — reusable, injectable LongCat client.
- :class:`PromptBuilder` helpers — versioned prompt construction from the
  approved taxonomy (see :mod:`classification.prompt_builder`).
- :class:`ClassificationValidationError` / :class:`LongCatClientError` —
  explicit, distinguishable failure types that carry failure telemetry.

Standard library only. Independent of Streamlit, storage and aggregation.
"""

from __future__ import annotations

from .errors import ClassificationError, ClassificationValidationError
from .longcat_client import (
    ErrorMetadata,
    LongCatClient,
    LongCatClientError,
    LongCatResponse,
)
from .orchestrator import ClassificationMetadata, classify_ticket
from .prompt_builder import PROMPT_VERSION, build_messages, build_prompt, build_system_message
from .result import ClassificationResult
from .validator import validate_classification_response

__all__ = [
    "ClassificationResult",
    "ClassificationMetadata",
    "ErrorMetadata",
    "ClassificationError",
    "ClassificationValidationError",
    "LongCatClient",
    "LongCatClientError",
    "LongCatResponse",
    "classify_ticket",
    "validate_classification_response",
    "build_prompt",
    "build_messages",
    "build_system_message",
    "PROMPT_VERSION",
]
