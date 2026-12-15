"""Strict validation of a model classification response.

The validator turns raw model text into a typed :class:`ClassificationResult`
or raises :class:`ClassificationValidationError`. It never repairs a malformed
response, never substitutes default values and never converts a failure into
``Other`` / ``Neutral`` / ``Low``.

Value policy:

- Exact-value fields (``ticket_id``, ``category``, ``subcategory``,
  ``sentiment``, ``urgency``) are compared verbatim. They are never stripped
  or normalised, so an identifier or label with unexpected leading or trailing
  whitespace is rejected.
- Free-text description fields (``summary``, ``problem``,
  ``secondary_issues``, ``review_reason``) may be stripped of leading and
  trailing whitespace; this policy is documented and intentional.

Error messages use controlled descriptions that name known contract fields.
Arbitrary model-generated values, unexpected key names and duplicate key
names are never echoed back.

Structural validity is not semantic correctness. A response that passes this
validator is well formed and uses approved taxonomy values; whether the model
understood the ticket is a separate question answered by the evaluation
harness, not by validation.
"""

from __future__ import annotations

import json
from typing import List, Optional

from taxonomy import Taxonomy

from .errors import ClassificationValidationError
from .result import ClassificationResult

REQUIRED_FIELDS = {
    "ticket_id",
    "category",
    "subcategory",
    "sentiment",
    "urgency",
    "summary",
    "problem",
    "secondary_issues",
    "needs_human_review",
    "review_reason",
}

# Exact-value fields: compared verbatim, never stripped or normalised.
EXACT_FIELDS = ("ticket_id", "category", "subcategory", "sentiment", "urgency")
# Free-text fields: leading/trailing whitespace may be stripped.
TEXT_FIELDS = ("summary", "problem")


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
                # Keep the last value so parsing can continue; the error is
                # raised after the whole document is inspected.
            seen.add(key)
            result[key] = value
        return result


def _load_json(text: str) -> dict:
    """Parse JSON text, rejecting invalid JSON and duplicate keys."""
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


def _require_exact_string(data: dict, field: str) -> str:
    """Return a nonempty string field unchanged (no stripping/normalisation)."""
    value = data.get(field)
    if not isinstance(value, str):
        raise ClassificationValidationError(f"field {field!r} must be a string")
    if value == "":
        raise ClassificationValidationError(f"field {field!r} must not be empty")
    return value


def _require_text(data: dict, field: str) -> str:
    """Return a free-text field stripped of leading/trailing whitespace."""
    value = data.get(field)
    if not isinstance(value, str):
        raise ClassificationValidationError(f"field {field!r} must be a string")
    stripped = value.strip()
    if not stripped:
        raise ClassificationValidationError(f"field {field!r} must not be empty")
    return stripped


def validate_classification_response(
    raw: str, ticket_id: str, taxonomy: Taxonomy
) -> ClassificationResult:
    """Validate raw model text against the contract and taxonomy.

    ``raw`` is the model message content. ``ticket_id`` is the identifier of
    the ticket that was sent; the response must match it exactly.
    """
    data = _load_json(raw)

    keys = set(data.keys())
    missing = sorted(REQUIRED_FIELDS - keys)
    if missing:
        raise ClassificationValidationError(
            f"missing required fields: {', '.join(missing)}"
        )
    unexpected = sorted(keys - REQUIRED_FIELDS)
    if unexpected:
        raise ClassificationValidationError(
            "response contains unexpected fields"
        )

    exact = {field: _require_exact_string(data, field) for field in EXACT_FIELDS}
    text = {field: _require_text(data, field) for field in TEXT_FIELDS}

    # --- ticket identity ------------------------------------------------------
    if exact["ticket_id"] != ticket_id:
        raise ClassificationValidationError(
            "field 'ticket_id' does not match the supplied ticket"
        )

    # --- taxonomy values ------------------------------------------------------
    category = exact["category"]
    subcategory = exact["subcategory"]
    if category not in taxonomy.list_categories():
        raise ClassificationValidationError(
            "field 'category' is not an approved taxonomy category"
        )
    if not taxonomy.is_valid_pair(category, subcategory):
        raise ClassificationValidationError(
            "field 'subcategory' does not belong to the given category"
        )
    if not taxonomy.is_valid_sentiment(exact["sentiment"]):
        raise ClassificationValidationError(
            "field 'sentiment' is not an approved sentiment label"
        )
    if not taxonomy.is_valid_urgency(exact["urgency"]):
        raise ClassificationValidationError(
            "field 'urgency' is not an approved urgency label"
        )

    # --- secondary issues -----------------------------------------------------
    raw_secondary = data.get("secondary_issues")
    if not isinstance(raw_secondary, list):
        raise ClassificationValidationError(
            "field 'secondary_issues' must be a list of strings"
        )
    secondary: List[str] = []
    for index, item in enumerate(raw_secondary):
        if not isinstance(item, str):
            raise ClassificationValidationError(
                f"field 'secondary_issues[{index}]' must be a string"
            )
        item = item.strip()
        if not item:
            raise ClassificationValidationError(
                f"field 'secondary_issues[{index}]' must not be empty"
            )
        secondary.append(item)

    # --- human review consistency --------------------------------------------
    needs_review = data.get("needs_human_review")
    if not isinstance(needs_review, bool):
        raise ClassificationValidationError(
            "field 'needs_human_review' must be a boolean"
        )
    review_reason_raw = data.get("review_reason")
    if needs_review:
        if not isinstance(review_reason_raw, str) or not review_reason_raw.strip():
            raise ClassificationValidationError(
                "field 'review_reason' must be a nonempty string when "
                "needs_human_review is true"
            )
        review_reason: Optional[str] = review_reason_raw.strip()
    else:
        if review_reason_raw is not None:
            raise ClassificationValidationError(
                "field 'review_reason' must be null when needs_human_review is false"
            )
        review_reason = None

    return ClassificationResult(
        ticket_id=exact["ticket_id"],
        category=category,
        subcategory=subcategory,
        sentiment=exact["sentiment"],
        urgency=exact["urgency"],
        summary=text["summary"],
        problem=text["problem"],
        secondary_issues=tuple(secondary),
        needs_human_review=needs_review,
        review_reason=review_reason,
    )
