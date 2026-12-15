"""Typed classification result contract for a single support ticket.

The dataclass below is the only shape the classification engine returns on
success. It is immutable and free of any confidence/probability field: the
product does not use artificial confidence percentages, so none are produced.

Output contract
---------------
``ticket_id``            Exact identifier of the classified ticket. Must match
                         the ticket supplied to the engine.
``category``             Approved taxonomy category name.
``subcategory``          Approved taxonomy subcategory code belonging to
                         ``category``.
``sentiment``            One of the approved sentiment labels.
``urgency``              One of the approved urgency labels.
``summary``              Brief description of the reported issue.
``problem``              Concise description of the underlying customer pain,
                         suitable for later aggregation. It describes the pain,
                         not an invented root cause.
``secondary_issues``     Tuple of concise secondary issue descriptions. May be
                         empty. Represents additional distinct issues only when
                         the ticket actually reports them.
``needs_human_review``   True when the case is materially ambiguous and a human
                         should look at it.
``review_reason``        Explicit reason when ``needs_human_review`` is True,
                         otherwise ``None``.

Structural validity (this contract) is not semantic correctness. Passing
validation proves the response is well formed and uses approved taxonomy
values; it does not prove the model understood the ticket. Semantic quality is
a separate concern measured later by the evaluation harness.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class ClassificationResult:
    """Immutable result of classifying one support ticket."""

    ticket_id: str
    category: str
    subcategory: str
    sentiment: str
    urgency: str
    summary: str
    problem: str
    secondary_issues: Tuple[str, ...]
    needs_human_review: bool
    review_reason: Optional[str]

    def to_dict(self) -> dict:
        """Return a JSON-serialisable dict using the public field names."""
        return {
            "ticket_id": self.ticket_id,
            "category": self.category,
            "subcategory": self.subcategory,
            "sentiment": self.sentiment,
            "urgency": self.urgency,
            "summary": self.summary,
            "problem": self.problem,
            "secondary_issues": list(self.secondary_issues),
            "needs_human_review": self.needs_human_review,
            "review_reason": self.review_reason,
        }
