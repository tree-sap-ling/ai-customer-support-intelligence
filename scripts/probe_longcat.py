#!/usr/bin/env python3
"""Minimal LongCat API connectivity probe.

Standard library only. Reads the credential from the LONGCAT_API_KEY
environment variable at runtime, sends one small chat completion request to a
fixed HTTPS endpoint, and reports HTTP status, response content, elapsed time
and token usage.

Security and measurement notes:
- The endpoint and model are fixed. HTTP redirects are rejected, so the
  credential is never sent to an alternative host.
- Raw error bodies, API keys and authorization headers are never printed.
- Token usage is reported only when the API returns it; missing usage is
  reported as unavailable rather than fabricated.
- Elapsed time is measured only after the entire response body has been read.

Run manually with the key exported in the environment. Avoid pasting the key
into shared shell history:

    export LONGCAT_API_KEY
    python3 scripts/probe_longcat.py
"""

from __future__ import annotations

import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request

ENDPOINT = "https://api.longcat.chat/openai/v1/chat/completions"
MODEL = "LongCat-2.0"
TIMEOUT_SECONDS = 30
PROMPT = "Reply with the single word: OK"
EXPECTED_CONTENT = "OK"


class ProbeValidationError(Exception):
    """Raised when the request or the API response cannot be used."""


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject HTTP redirects so credentials never reach another endpoint."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(newurl, code, "redirect rejected", headers, fp)


def build_opener() -> urllib.request.OpenerDirector:
    """Build an opener whose only redirect handler rejects redirection."""
    return urllib.request.build_opener(NoRedirectHandler())


def build_request() -> urllib.request.Request:
    api_key = os.environ.get("LONGCAT_API_KEY")
    if not api_key:
        raise ProbeValidationError("LONGCAT_API_KEY is not set in the environment")

    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": 16,
        "thinking": {"type": "disabled"},
    }
    return urllib.request.Request(
        ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )


def send_request(opener, request):
    """Perform the request and return (status, raw_body, elapsed_seconds).

    Elapsed time is captured only after the entire response body has been
    read, so it reflects the full end-to-end request latency.
    """
    started = time.perf_counter()
    with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
        status = response.status
        raw = response.read()
    return status, raw, time.perf_counter() - started


def parse_response(raw: bytes) -> dict:
    """Validate the response structure and extract content and token usage.

    Raises ProbeValidationError for invalid JSON, unexpected structures, empty
    content or content that does not match the expected answer.
    """
    try:
        data = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ProbeValidationError("response body is not valid JSON") from exc

    if not isinstance(data, dict):
        raise ProbeValidationError("response body is not a JSON object")

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ProbeValidationError("response has no choices")

    first = choices[0]
    if not isinstance(first, dict):
        raise ProbeValidationError("first choice is not an object")

    message = first.get("message")
    if not isinstance(message, dict):
        raise ProbeValidationError("first choice has no message object")

    content = message.get("content")
    if not isinstance(content, str):
        raise ProbeValidationError("message content is missing or not a string")

    content = content.strip()
    if not content:
        raise ProbeValidationError("message content is empty")
    if content != EXPECTED_CONTENT:
        preview = content[:200]
        raise ProbeValidationError(
            f"unexpected content: expected {EXPECTED_CONTENT!r}, got {preview!r}"
        )

    usage = data.get("usage")
    if isinstance(usage, dict):
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        total_tokens = usage.get("total_tokens")
    else:
        prompt_tokens = completion_tokens = total_tokens = None

    return {
        "content": content,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
    }


def _format_token(value) -> str:
    return "unavailable" if value is None else str(value)


def run() -> int:
    """Execute the probe. Return 0 only for a fully successful connectivity check."""
    try:
        request = build_request()
    except ProbeValidationError as exc:
        print(f"Configuration error: {exc}")
        return 1

    opener = build_opener()
    try:
        status, raw, elapsed = send_request(opener, request)
    except urllib.error.HTTPError as exc:
        # Only the status code and reason are printed; the raw error body and
        # headers are intentionally suppressed.
        print(f"HTTP error: {exc.code} {exc.reason}")
        return 1
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, (socket.timeout, TimeoutError)):
            print("Network error: request timed out")
        else:
            print(f"Network error: {reason}")
        return 1
    except Exception as exc:  # defensive: never leak unexpected details
        print(f"Unexpected error: {type(exc).__name__}")
        return 1

    print(f"HTTP status: {status}")
    print(f"Elapsed: {elapsed:.3f}s")

    try:
        parsed = parse_response(raw)
    except ProbeValidationError as exc:
        print(f"Validation error: {exc}")
        return 1

    print(f"Response content: {parsed['content']!r}")
    print(
        "Token usage: "
        f"prompt={_format_token(parsed['prompt_tokens'])} "
        f"completion={_format_token(parsed['completion_tokens'])} "
        f"total={_format_token(parsed['total_tokens'])}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(run())
