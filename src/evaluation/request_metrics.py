"""Deterministic request-level and ticket-level metrics.

Standard library only. This module is pure and deterministic.

Metric separation:

* **Ticket-level (quality)** metrics are computed over the expected tickets:
  accuracy, exact match, per-class precision/recall/F1, Macro F1 and confusion
  matrices. Missing and failed predictions count as incorrect and are never
  removed from a denominator.
* **Request-level (performance)** metrics are computed over unique requests:
  request counts, failures, total tokens across unique requests, tokens per
  expected ticket, tokens per successfully classified ticket, total measured
  API latency, mean and P95 request latency, and amortized API latency per
  ticket.

Amortized API latency per ticket is the total measured request latency divided
by the number of expected tickets. It is *not* the latency of an individual
ticket response: a batch request produces one latency measurement covering
several tickets. The two are reported separately and clearly labelled.

Monetary cost is never computed.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from .metrics import nearest_rank_percentile


def request_latency_statistics(values: Sequence[float]) -> dict:
    """Return request-level latency statistics.

    ``count`` is the number of requests with valid latency, ``sum`` the total
    measured API latency. Missing latency stays missing and is never zero.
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
    ordered = sorted(values)
    return {
        "count": len(values),
        "sum": sum(values),
        "mean": sum(values) / len(values),
        "median": _median(ordered),
        "min": ordered[0],
        "max": ordered[-1],
        "p95": nearest_rank_percentile(values, 95),
    }


def _median(ordered: Sequence[float]) -> float:
    count = len(ordered)
    middle = count // 2
    if count % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def request_token_totals(
    prompt_tokens: Sequence[int],
    completion_tokens: Sequence[int],
    total_tokens: Sequence[int],
) -> dict:
    """Return total tokens across requests with valid usage.

    Only requests with a valid ``total_tokens`` value contribute to the total;
    a request with missing or invalid usage is excluded and reported through
    coverage. The total is never extrapolated from partial coverage.
    """

    def total(values: Sequence[int]):
        return sum(values) if values else None

    return {
        "input": total(prompt_tokens),
        "output": total(completion_tokens),
        "total": total(total_tokens),
        "input_count": len(prompt_tokens),
        "output_count": len(completion_tokens),
        "total_count": len(total_tokens),
    }


def tokens_per_ticket(
    total_tokens: Optional[int], ticket_count: int
) -> Optional[float]:
    """Return total tokens divided by ``ticket_count`` (``None`` when unknown)."""
    if total_tokens is None or ticket_count <= 0:
        return None
    return total_tokens / ticket_count


def amortized_latency_per_ticket(
    total_latency: Optional[float], ticket_count: int
) -> Optional[float]:
    """Return total request latency divided by ``ticket_count``.

    This is an amortized figure over the whole expected ticket set, not the
    latency of an individual ticket response.
    """
    if total_latency is None or ticket_count <= 0:
        return None
    return total_latency / ticket_count


def critical_urgency_recall(
    expected_urgency: Sequence[str],
    predicted_urgency: Sequence[Optional[str]],
    critical_label: str = "Critical",
) -> dict:
    """Return recall for the Critical urgency class.

    Recall is ``tp / support`` where support is the number of expected Critical
    tickets. Missing and failed predictions are not Critical predictions. A
    class with no expected examples has recall ``None`` (unknown), not 0.0.
    """
    support = sum(1 for value in expected_urgency if value == critical_label)
    true_positive = sum(
        1
        for actual, guess in zip(expected_urgency, predicted_urgency)
        if actual == critical_label and guess == critical_label
    )
    if support == 0:
        return {"support": 0, "true_positive": 0, "recall": None}
    return {
        "support": support,
        "true_positive": true_positive,
        "recall": true_positive / support,
    }


def coverage(
    valid: int, invalid: int, absent: int, total: int
) -> dict:
    """Return a coverage record for one telemetry field."""
    denominator = total
    return {
        "valid": valid,
        "invalid": invalid,
        "absent": absent,
        "total": denominator,
        "valid_rate": (valid / denominator) if denominator else 0.0,
    }


__all__ = [
    "request_latency_statistics",
    "request_token_totals",
    "tokens_per_ticket",
    "amortized_latency_per_ticket",
    "critical_urgency_recall",
    "coverage",
]
