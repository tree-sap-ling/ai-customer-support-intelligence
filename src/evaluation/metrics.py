"""Deterministic classification and telemetry metrics.

Standard library only. This module is pure and deterministic: the same inputs
always produce the same outputs. It knows nothing about the LLM provider, the
network or the repository layout.

Metric definitions used by the whole project:

- Accuracy is always ``correct / total_expected``. Missing and failed
  predictions are counted as incorrect and are never removed from the
  denominator.
- Per-class precision is ``tp / predicted_count`` (a class the model never
  predicted has precision 0.0); recall is ``tp / support`` (a class with no
  reference examples has recall 0.0); F1 is the harmonic mean, or 0.0 when
  both precision and recall are 0.0.
- ``macro_f1_union`` averages F1 over the union of reference and predicted
  classes.
- ``macro_f1_reference_supported`` averages F1 over the classes that actually
  appear in the reference labels.
- The headline ``macro_f1`` is ``macro_f1_union``.
- Confusion matrices use reference labels as rows and predicted labels as
  columns. Missing and failed predictions are kept visible as the dedicated
  columns ``<missing>`` and ``<failed>`` instead of silently disappearing.
- Percentiles use the nearest-rank method: for ``n`` ordered values the P95
  is the value at rank ``ceil(0.95 * n)`` (1-indexed).
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Union

CLASSIFICATION_FIELDS = ("category", "subcategory", "sentiment", "urgency")

# Special predicted-label tokens. They are used only so that absent or failed
# predictions stay visible in confusion matrices; they are never treated as
# real taxonomy labels and never contribute a predicted class to Macro F1.
MISSING_LABEL = "<missing>"
FAILED_LABEL = "<failed>"
SPECIAL_LABELS = (MISSING_LABEL, FAILED_LABEL)


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def accuracy_score(correct: int, total: int) -> float:
    """Return ``correct / total`` (0.0 when ``total`` is zero)."""
    return correct / total if total else 0.0


def median(values: Sequence[float]) -> Optional[float]:
    """Return the median, or ``None`` when there are no values."""
    if not values:
        return None
    ordered = sorted(values)
    count = len(ordered)
    middle = count // 2
    if count % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def nearest_rank_percentile(values: Sequence[float], percentile: float) -> Optional[float]:
    """Return the nearest-rank percentile, or ``None`` when there are no values.

    ``k = ceil(percentile / 100 * n)`` (1-indexed), clamped to ``[1, n]``.
    """
    if not values:
        return None
    if not 0 <= percentile <= 100:
        raise ValueError("percentile must be between 0 and 100")
    ordered = sorted(values)
    rank = math.ceil(percentile / 100.0 * len(ordered))
    rank = min(max(rank, 1), len(ordered))
    return ordered[rank - 1]


def _is_special(value: Optional[str]) -> bool:
    return value is None or value in SPECIAL_LABELS


def normalize_prediction(value: Optional[str]) -> str:
    """Return ``value`` or the missing sentinel when it is ``None``.

    ``None`` is always normalized to ``MISSING_LABEL`` so that every expected
    ticket contributes exactly one confusion-matrix entry.
    """
    return MISSING_LABEL if value is None else value


def _require_aligned(
    reference: Sequence[str], predicted: Sequence[Optional[str]]
) -> None:
    """Reject mismatched sequence lengths instead of truncating through zip."""
    if len(reference) != len(predicted):
        raise ValueError(
            "reference and predicted sequences must have equal length "
            f"(got {len(reference)} and {len(predicted)})"
        )


def per_class_metrics(
    reference: Sequence[str],
    predicted: Sequence[Optional[str]],
    labels: Sequence[str],
) -> List[dict]:
    """Return precision, recall, F1, support and counts for every label."""
    _require_aligned(reference, predicted)
    rows: List[dict] = []
    for label in labels:
        support = sum(1 for actual in reference if actual == label)
        predicted_count = sum(1 for guess in predicted if guess == label)
        true_positive = sum(
            1
            for actual, guess in zip(reference, predicted)
            if actual == label and guess == label
        )
        precision = true_positive / predicted_count if predicted_count else 0.0
        recall = true_positive / support if support else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if (precision + recall)
            else 0.0
        )
        rows.append(
            {
                "label": label,
                "precision": precision,
                "recall": recall,
                "f1": f1,
                "support": support,
                "predicted_count": predicted_count,
                "true_positive": true_positive,
            }
        )
    return rows


def macro_f1(per_class: Sequence[dict], classes: Sequence[str]) -> float:
    """Return the unweighted mean F1 over ``classes``."""
    if not classes:
        return 0.0
    selected = {label for label in classes}
    return _mean([row["f1"] for row in per_class if row["label"] in selected])


def build_confusion_matrix(
    reference: Sequence[str],
    predicted: Sequence[Optional[str]],
    row_labels: Sequence[str],
    column_labels: Sequence[str],
) -> dict:
    """Build a confusion matrix with explicit row and column label ordering.

    Every expected ticket contributes exactly one entry. ``None`` predictions
    are normalized to ``MISSING_LABEL``; mismatched sequence lengths are
    rejected.
    """
    _require_aligned(reference, predicted)
    normalized = [normalize_prediction(guess) for guess in predicted]
    row_index = {label: index for index, label in enumerate(row_labels)}
    column_index = {label: index for index, label in enumerate(column_labels)}
    counts = [[0 for _ in column_labels] for _ in row_labels]
    for actual, guess in zip(reference, normalized):
        if actual not in row_index or guess not in column_index:
            continue
        counts[row_index[actual]][column_index[guess]] += 1
    return {
        "row_labels": list(row_labels),
        "column_labels": list(column_labels),
        "counts": counts,
    }


def classification_field_metrics(
    expected: Sequence[str],
    predicted: Sequence[Optional[str]],
) -> dict:
    """Compute every quality metric for one classification field.

    ``predicted`` is aligned with ``expected``. Real predicted labels are
    taxonomy values; ``None``, ``<missing>`` and ``<failed>`` all mean "no
    usable prediction" and count as incorrect. Mismatched lengths are
    rejected.
    """
    _require_aligned(expected, predicted)
    effective: List[Optional[str]] = [
        None if _is_special(guess) else guess for guess in predicted
    ]
    reference_labels = sorted(set(expected))
    predicted_labels = sorted({guess for guess in effective if guess is not None})
    union_labels = sorted(set(reference_labels) | set(predicted_labels))

    per_class = per_class_metrics(expected, effective, union_labels)
    correct = sum(
        1 for actual, guess in zip(expected, effective) if actual == guess
    )
    total = len(expected)

    extra_columns: List[str] = []
    if any(guess in (MISSING_LABEL, None) for guess in predicted):
        extra_columns.append(MISSING_LABEL)
    if any(guess == FAILED_LABEL for guess in predicted):
        extra_columns.append(FAILED_LABEL)

    matrix = build_confusion_matrix(
        expected,
        predicted,
        union_labels,
        union_labels + extra_columns,
    )

    return {
        "accuracy": accuracy_score(correct, total),
        "correct": correct,
        "total": total,
        "macro_f1": macro_f1(per_class, union_labels),
        "macro_f1_reference_supported": macro_f1(per_class, reference_labels),
        "macro_f1_union": macro_f1(per_class, union_labels),
        "per_class": per_class,
        "confusion_matrix": matrix,
    }


def latency_statistics(values: Sequence[float]) -> dict:
    """Return count, sum, mean, median, minimum, maximum and P95 for latency.

    Missing telemetry is simply absent from ``values``; it is never converted
    to zero. When no values are present every statistic is ``None``.
    """
    if not values:
        return {
            "count": 0,
            "sum": None,
            "mean": None,
            "median": None,
            "min": None,
            "max": None,
            "p95": None,
        }
    return {
        "count": len(values),
        "sum": sum(values),
        "mean": _mean(values),
        "median": median(values),
        "min": min(values),
        "max": max(values),
        "p95": nearest_rank_percentile(values, 95),
    }


def token_statistics(values: Sequence[int]) -> dict:
    """Return count, sum, mean, median, minimum and maximum for token usage.

    Missing usage stays missing: absent values are not included and are never
    replaced with zero.
    """
    if not values:
        return {
            "count": 0,
            "sum": None,
            "mean": None,
            "median": None,
            "min": None,
            "max": None,
        }
    return {
        "count": len(values),
        "sum": sum(values),
        "mean": _mean(values),
        "median": median(values),
        "min": min(values),
        "max": max(values),
    }


__all__ = [
    "CLASSIFICATION_FIELDS",
    "MISSING_LABEL",
    "FAILED_LABEL",
    "SPECIAL_LABELS",
    "accuracy_score",
    "normalize_prediction",
    "median",
    "nearest_rank_percentile",
    "per_class_metrics",
    "macro_f1",
    "build_confusion_matrix",
    "classification_field_metrics",
    "latency_statistics",
    "token_statistics",
]
