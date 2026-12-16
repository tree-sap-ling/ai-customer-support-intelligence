"""Strict validation of a batch classification response.

The batch validator parses the provider content into a list of typed
:class:`ClassificationResult` objects, one per requested ticket, or raises
:class:`ClassificationValidationError`. It never repairs a malformed response,
never substitutes default values and never converts a failure into a partial
success.

Failure policy (an invalid response never silently becomes a classification):

- The response must be exactly one JSON object with exactly one field,
  ``classifications``, holding a JSON array.
- The array must contain exactly one object per requested ticket.
- Every ticket ID must appear exactly once; missing, duplicate and unexpected
  IDs are rejected.
- Every element must independently satisfy the existing single-ticket
  classification contract and the approved taxonomy.
- Order is irrelevant: the provider is not assumed to return results in input
  order. Identity is established by the ``ticket_id`` field only.

Error messages use controlled descriptions naming known contract fields.
Arbitrary model-generated values, unexpected key names and duplicate key names
are never echoed back.
"""

from __future__ import annotations

import json
from typing import Dict, List, Sequence

from taxonomy import Taxonomy

from .errors import ClassificationValidationError
from .result import ClassificationResult
from .validator import validate_classification_response

RESPONSE_FIELDS = {"classifications"}


class _DuplicateKeyDetector:
    """``json.loads`` hook that rejects duplicate object keys."""

    def __init__(self) -> None:
        self.has_duplicate = False

    def hook(self, pairs):
        seen = set()
        result = {}
        for key, value in pairs:
            if key in seen:
                self.has_duplicate = True
            seen.add(key)
            result[key] = value
        return result


def _load_json_object(text: str) -> dict:
    """Parse JSON text, rejecting invalid JSON, duplicate keys and non-objects."""
    if not isinstance(text, str) or not text.strip():
        raise ClassificationValidationError("model response is empty")

    detector = _DuplicateKeyDetector()
    try:
        data = json.loads(text, object_pairs_hook=detector.hook)
    except json.JSONDecodeError:
        raise ClassificationValidationError(
            "model response is not valid JSON"
        ) from None

    if detector.has_duplicate:
        raise ClassificationValidationError(
            "model response contains a duplicate JSON key"
        )
    if not isinstance(data, dict):
        raise ClassificationValidationError("model response is not a JSON object")
    return data


def validate_batch_classification_response(
    raw: str,
    ticket_ids: Sequence[str],
    taxonomy: Taxonomy,
) -> List[ClassificationResult]:
    """Validate a batch response against the requested ticket IDs.

    ``raw`` is the model message content. ``ticket_ids`` are the identifiers of
    the tickets that were sent, in request order. The result is a list of
    validated :class:`ClassificationResult` objects ordered to match
    ``ticket_ids`` (order of the provider response is irrelevant).

    Raises :class:`ClassificationValidationError` on any structural, identity or
    taxonomy violation. The whole batch is rejected: there is no partial
    success.
    """
    requested = list(ticket_ids)
    requested_set = set(requested)

    data = _load_json_object(raw)

    keys = set(data.keys())
    missing = sorted(RESPONSE_FIELDS - keys)
    if missing:
        raise ClassificationValidationError(
            f"missing required fields: {', '.join(missing)}"
        )
    unexpected = sorted(keys - RESPONSE_FIELDS)
    if unexpected:
        raise ClassificationValidationError(
            "response contains unexpected fields"
        )

    classifications = data.get("classifications")
    if not isinstance(classifications, list):
        raise ClassificationValidationError(
            "field 'classifications' must be a JSON array"
        )

    # --- per-element validation (identity established inside the element) -----
    parsed: Dict[str, ClassificationResult] = {}
    for index, element in enumerate(classifications):
        if not isinstance(element, dict):
            raise ClassificationValidationError(
                f"classifications[{index}] is not a JSON object"
            )
        element_id = element.get("ticket_id")
        if not isinstance(element_id, str) or element_id == "":
            raise ClassificationValidationError(
                f"classifications[{index}] has an invalid ticket_id"
            )
        if element_id not in requested_set:
            raise ClassificationValidationError(
                "response contains a ticket_id that was not requested"
            )
        if element_id in parsed:
            raise ClassificationValidationError(
                "response contains a duplicate ticket_id"
            )
        # Reuse the hardened single-ticket contract for each element. The
        # validator compares ticket_id against the supplied id, so passing the
        # element's own id enforces exact self-consistency of the element.
        parsed[element_id] = validate_classification_response(
            json.dumps(element, ensure_ascii=False), element_id, taxonomy
        )

    if len(classifications) != len(requested):
        raise ClassificationValidationError(
            "the number of classifications does not match the number of tickets"
        )

    missing_ids = sorted(requested_set - set(parsed))
    if missing_ids:
        raise ClassificationValidationError(
            "response is missing one or more requested ticket IDs"
        )

    # Return in request order so downstream accounting is deterministic and
    # independent of the provider's ordering.
    return [parsed[ticket_id] for ticket_id in requested]


__all__ = [
    "validate_batch_classification_response",
    "RESPONSE_FIELDS",
]
