"""Shared offline fixtures for classification engine tests.

All tickets and expected classifications here are original synthetic data
authored for these tests. They are not copied from any holdout or reference
annotation set, and no real customer data is used.
"""

from __future__ import annotations

import json
import os
import sys

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from data import Ticket  # noqa: E402
from taxonomy import Taxonomy, parse_taxonomy  # noqa: E402


def make_taxonomy() -> Taxonomy:
    """Return the real approved taxonomy loaded from configs/taxonomy.json."""
    from taxonomy import load_taxonomy

    return load_taxonomy(
        os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "configs",
            "taxonomy.json",
        )
    )


def make_ticket(
    ticket_id: str = "SYN-0001",
    subject: str = "Cannot approve requests on mobile",
    message: str = (
        "Since yesterday the approve button in the mobile app does nothing "
        "when I tap it. I need to approve purchase requests daily."
    ),
    channel: str = "chat",
) -> Ticket:
    return Ticket(
        ticket_id=ticket_id,
        created_at="2026-02-10T09:15:00Z",
        subject=subject,
        message=message,
        channel=channel,
    )


def make_valid_payload(ticket_id: str = "SYN-0001") -> dict:
    """Return a syntactically valid classification payload for the fixture."""
    return {
        "ticket_id": ticket_id,
        "category": "Product Functionality",
        "subcategory": "FUNC-WORKFLOW",
        "sentiment": "Neutral",
        "urgency": "High",
        "summary": "Approve button in the mobile app does not respond.",
        "problem": "Approvers cannot process purchase requests on mobile.",
        "secondary_issues": [],
        "needs_human_review": False,
        "review_reason": None,
    }


def make_payload_text(ticket_id: str = "SYN-0001") -> str:
    return json.dumps(make_valid_payload(ticket_id))


class FakeResponse:
    """Minimal stand-in for an urllib response object."""

    def __init__(self, body: bytes, status: int = 200):
        self.status = status
        self._body = body
        self.read_calls = 0

    def read(self) -> bytes:
        self.read_calls += 1
        return self._body

    def close(self) -> None:
        self.closed = True


def make_fake_transport(response_or_body, status: int = 200):
    """Return a transport callable producing one fake response.

    Accepts either a prebuilt response object or a raw body.
    """
    calls = []
    if isinstance(response_or_body, FakeResponse):
        response = response_or_body
    else:
        response = FakeResponse(response_or_body, status=status)

    def transport(request, timeout):
        calls.append((request, timeout))
        return response

    transport.calls = calls
    return transport


def make_provider_body(content: str, usage=None) -> bytes:
    """Build an OpenAI-compatible chat completion body."""
    payload = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
    if usage is not None:
        payload["usage"] = usage
    return json.dumps(payload).encode("utf-8")


def captured_error_text(exc: Exception) -> str:
    """Return a single safe string for secret-exposure assertions."""
    return f"{type(exc).__name__}: {exc}"
