"""Reusable LongCat chat-completions client (standard library only).

This module adapts the verified integration pattern of
``scripts/probe_longcat.py`` into a reusable client for classification prompts.

Design constraints honoured here:
- Fixed approved HTTPS endpoint; no user-overridable base URL.
- No automatic HTTP redirects: a redirect is rejected so the credential is
  never sent to an alternative host.
- ``thinking`` is explicitly disabled.
- Explicit request timeout and configurable maximum output tokens.
- The API key is read from the environment only when the client is constructed;
  it is never read at import time, never hardcoded, logged or persisted.
- Token usage is reported only when the provider returns it; missing usage
  stays ``None`` (unavailable), never zero and never fabricated.
- No monetary cost is computed (no verified pricing is available).
- Errors are reported by controlled category descriptions and numeric HTTP
  status codes only. Raw provider bodies, HTTP reason strings, authorization
  headers and customer content are never placed in exception messages.
- No tools / function calling are used, and no provider-specific
  structured-output feature is assumed.

HTTP handling:

- A successful status code is required before any provider content is
  accepted.
- ``finish_reason`` must be exactly ``"stop"`` for a completed classification;
  ``length``, ``content_filter``, ``tool_calls``, missing and any unsupported
  values are rejected explicitly.
- Response objects are always closed after reading, including failure paths
  where a response exists. ``HTTPError`` resources are closed without reading
  or logging their bodies.
- The default transport disables environment-derived proxies so the request
  cannot be routed through a local proxy. TLS certificate verification and
  redirect rejection are preserved.

Timeout semantics: the timeout is a per-network-operation timeout (connect,
send or read), not a guaranteed total wall-clock deadline for the whole
request. A slow response made of many small reads can exceed it in total.

The transport is injectable: ``transport`` is a callable that receives
``(request, timeout)`` and returns an object supporting ``status`` and
``read()``. Tests inject a fake transport, so no network is used.
"""

from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional

# --- Verified provider configuration ---------------------------------------
ENDPOINT = "https://api.longcat.chat/openai/v1/chat/completions"
MODEL = "LongCat-2.0"
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_TOKENS = 1024
THINKING_CONFIG = {"type": "disabled"}
API_KEY_ENV_VAR = "LONGCAT_API_KEY"

# Only a completed, untruncated generation is acceptable.
REQUIRED_FINISH_REASON = "stop"
SUCCESSFUL_STATUS_MIN = 200
SUCCESSFUL_STATUS_MAX = 299

# A transport performs the HTTP request and returns a response-like object.
Transport = Callable[[urllib.request.Request, float], object]


@dataclass(frozen=True)
class ErrorMetadata:
    """Immutable telemetry attached to a failed classification attempt.

    Only controlled, non-sensitive data is recorded. Token usage is ``None``
    when the provider did not return it; no cost is derived.
    """

    model: str
    prompt_version: Optional[str]
    taxonomy_version: Optional[str]
    latency_seconds: Optional[float]
    prompt_tokens: Optional[int]
    completion_tokens: Optional[int]
    total_tokens: Optional[int]
    error_category: str
    status_code: Optional[int]

    def to_dict(self) -> dict:
        return {
            "model": self.model,
            "prompt_version": self.prompt_version,
            "taxonomy_version": self.taxonomy_version,
            "latency_seconds": self.latency_seconds,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "error_category": self.error_category,
            "status_code": self.status_code,
        }


class LongCatClientError(Exception):
    """Raised for any client-side failure.

    The message is a controlled description: it identifies the failure
    category and, where useful, the numeric HTTP status code. It never contains
    the API key, authorization headers, provider response bodies, HTTP reason
    strings or customer ticket text.

    ``metadata`` carries the available request telemetry for the failed attempt
    and ``status_code`` the numeric HTTP status when one is applicable.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        metadata: Optional[ErrorMetadata] = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.metadata = metadata


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject HTTP redirects so credentials never reach another endpoint."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(newurl, code, "redirect rejected", headers, fp)


class _ProxyHandler(urllib.request.ProxyHandler):
    """Disable environment-derived proxies (explicit empty proxy map)."""

    def __init__(self):
        super().__init__({})


def build_opener() -> urllib.request.OpenerDirector:
    """Build an opener with redirects rejected and proxies disabled."""
    return urllib.request.build_opener(NoRedirectHandler(), _ProxyHandler())


@dataclass(frozen=True)
class LongCatResponse:
    """Typed view of one successful provider response."""

    content: str
    prompt_tokens: Optional[int]
    completion_tokens: Optional[int]
    total_tokens: Optional[int]
    latency_seconds: float
    model: str


def _close_quietly(response) -> None:
    """Close a response object if it supports closing; never raise or log."""
    if response is None:
        return
    close = getattr(response, "close", None)
    if not callable(close):
        return
    try:
        close()
    except Exception:
        pass


def _http_error_status(exc: urllib.error.HTTPError) -> Optional[int]:
    """Return a numeric HTTP status from an HTTPError, if present."""
    code = getattr(exc, "code", None)
    if isinstance(code, bool) or not isinstance(code, int):
        return None
    return code


def _read_body(response) -> bytes:
    """Read a response body, closing the response afterwards."""
    try:
        return response.read()
    finally:
        _close_quietly(response)


def _usage_triplet(data: dict) -> tuple:
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return None, None, None
    return (
        _optional_int(usage.get("prompt_tokens")),
        _optional_int(usage.get("completion_tokens")),
        _optional_int(usage.get("total_tokens")),
    )


def make_error_metadata(
    *,
    model: str,
    prompt_version: Optional[str],
    taxonomy_version: Optional[str],
    latency_seconds: Optional[float],
    error_category: str,
    status_code: Optional[int],
    prompt_tokens: Optional[int] = None,
    completion_tokens: Optional[int] = None,
    total_tokens: Optional[int] = None,
) -> ErrorMetadata:
    """Build the immutable telemetry record attached to a failed attempt."""
    return ErrorMetadata(
        model=model,
        prompt_version=prompt_version,
        taxonomy_version=taxonomy_version,
        latency_seconds=latency_seconds,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        error_category=error_category,
        status_code=status_code,
    )


def provider_error(
    message: str,
    *,
    model: str,
    prompt_version: Optional[str],
    taxonomy_version: Optional[str],
    latency_seconds: Optional[float],
    status_code: Optional[int],
    error_category: str = "provider_error",
    data: Optional[dict] = None,
) -> LongCatClientError:
    """Build a controlled provider-parsing error with available telemetry.

    When ``data`` is a valid JSON object, any valid token usage is extracted
    before the error is raised, so malformed choices, content or finish
    reasons still retain usage. Unavailable or invalid usage stays ``None``.
    """
    prompt_tokens = completion_tokens = total_tokens = None
    if isinstance(data, dict):
        prompt_tokens, completion_tokens, total_tokens = _usage_triplet(data)
    metadata = make_error_metadata(
        model=model,
        prompt_version=prompt_version,
        taxonomy_version=taxonomy_version,
        latency_seconds=latency_seconds,
        error_category=error_category,
        status_code=status_code,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
    )
    return LongCatClientError(
        message, status_code=status_code, metadata=metadata
    )


class LongCatClient:
    """Minimal, injectable client for the approved LongCat endpoint."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        model: str = MODEL,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        transport: Optional[Transport] = None,
    ):
        """Create a client.

        ``api_key`` is read from ``LONGCAT_API_KEY`` when not supplied
        explicitly. It is stored only in memory for the lifetime of the client
        and is never printed or logged.
        """
        if not model or not isinstance(model, str):
            raise LongCatClientError(
                "configuration error: model must be a nonempty string"
            )
        if isinstance(timeout_seconds, (bool, int, float)) and timeout_seconds <= 0:
            raise LongCatClientError(
                "configuration error: timeout_seconds must be positive"
            )
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
            raise LongCatClientError(
                "configuration error: max_tokens must be a positive integer"
            )

        key = api_key if api_key is not None else os.environ.get(API_KEY_ENV_VAR)
        if not key:
            raise LongCatClientError(
                f"configuration error: {API_KEY_ENV_VAR} is not set in the environment"
            )

        self._api_key = key
        self.model = model
        self.timeout_seconds = float(timeout_seconds)
        self.max_tokens = max_tokens
        self._transport: Transport = transport if transport is not None else _urllib_transport

    # --- request construction -------------------------------------------------
    def build_request(self, messages: list) -> urllib.request.Request:
        """Build the HTTP request for ``messages`` without sending it."""
        if not isinstance(messages, list) or not messages:
            raise LongCatClientError(
                "configuration error: messages must be a nonempty list"
            )
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "thinking": dict(THINKING_CONFIG),
        }
        return urllib.request.Request(
            ENDPOINT,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
            method="POST",
        )

    # --- public API -----------------------------------------------------------
    def complete(
        self,
        messages: list,
        *,
        prompt_version: Optional[str] = None,
        taxonomy_version: Optional[str] = None,
    ) -> LongCatResponse:
        """Send one chat completion request and return a validated response.

        Raises LongCatClientError for configuration problems, HTTP errors,
        timeouts, network failures, invalid JSON, unexpected structures, empty
        content, a non-success status or a non-``stop`` finish reason. Token
        usage fields remain ``None`` when the provider does not return them.
        """
        request = self.build_request(messages)
        return self._send(request, prompt_version=prompt_version, taxonomy_version=taxonomy_version)

    def _send(
        self,
        request: urllib.request.Request,
        *,
        prompt_version: Optional[str],
        taxonomy_version: Optional[str],
    ) -> LongCatResponse:
        """Perform the request, enforcing status/finish-reason and safe errors."""
        started = time.perf_counter()
        response = None
        try:
            response = self._transport(request, self.timeout_seconds)
        except urllib.error.HTTPError as exc:
            # Close the error response resource without reading or logging it.
            _close_quietly(getattr(exc, "file", None))
            _close_quietly(exc)
            raise self._error(
                "http_error",
                status_code=_http_error_status(exc),
                prompt_version=prompt_version,
                taxonomy_version=taxonomy_version,
                started=started,
                message="HTTP error: provider returned a non-success status",
            ) from None
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, (socket.timeout, TimeoutError)):
                message = "network error: request timed out"
            else:
                message = "network error: connection failed"
            raise self._error(
                "network_error",
                prompt_version=prompt_version,
                taxonomy_version=taxonomy_version,
                started=started,
                message=message,
            ) from None
        except (socket.timeout, TimeoutError):
            raise self._error(
                "timeout",
                prompt_version=prompt_version,
                taxonomy_version=taxonomy_version,
                started=started,
                message="network error: request timed out",
            ) from None
        except LongCatClientError:
            raise
        except Exception:
            # Defensive: never leak unexpected provider/library details.
            raise self._error(
                "network_error",
                prompt_version=prompt_version,
                taxonomy_version=taxonomy_version,
                started=started,
                message="network error: request failed",
            ) from None

        status = getattr(response, "status", None)
        if isinstance(status, bool) or not isinstance(status, int):
            status = None
        try:
            raw = _read_body(response)
        except urllib.error.HTTPError as exc:
            # A redirect-rejection HTTPError surfaces here, not from the
            # transport. Close the error resource without reading or logging it.
            _close_quietly(getattr(exc, "file", None))
            _close_quietly(exc)
            raise self._error(
                "http_error",
                status_code=_http_error_status(exc),
                prompt_version=prompt_version,
                taxonomy_version=taxonomy_version,
                started=started,
                message="HTTP error: provider returned a non-success status",
            ) from None
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, (socket.timeout, TimeoutError)):
                category = "timeout"
                message = "network error: request timed out"
            else:
                category = "network_error"
                message = "network error: connection failed"
            raise self._error(
                category,
                status_code=status,
                prompt_version=prompt_version,
                taxonomy_version=taxonomy_version,
                started=started,
                message=message,
            ) from None
        except (socket.timeout, TimeoutError):
            raise self._error(
                "timeout",
                status_code=status,
                prompt_version=prompt_version,
                taxonomy_version=taxonomy_version,
                started=started,
                message="network error: request timed out",
            ) from None
        except LongCatClientError:
            raise
        except Exception:
            # Defensive: never leak raw exception messages or provider content.
            raise self._error(
                "network_error",
                status_code=status,
                prompt_version=prompt_version,
                taxonomy_version=taxonomy_version,
                started=started,
                message="network error: reading the response failed",
            ) from None
        latency = time.perf_counter() - started

        if status is None or not (
            SUCCESSFUL_STATUS_MIN <= status <= SUCCESSFUL_STATUS_MAX
        ):
            raise self._error(
                "http_error",
                status_code=status,
                prompt_version=prompt_version,
                taxonomy_version=taxonomy_version,
                started=started,
                message="HTTP error: provider returned a non-success status",
            )

        return parse_response(
            raw,
            latency=latency,
            model=self.model,
            status=status,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
        )

    def _error(
        self,
        category: str,
        *,
        status_code: Optional[int] = None,
        prompt_version: Optional[str],
        taxonomy_version: Optional[str],
        started: Optional[float],
        message: str,
        prompt_tokens: Optional[int] = None,
        completion_tokens: Optional[int] = None,
        total_tokens: Optional[int] = None,
        metadata: Optional[ErrorMetadata] = None,
    ) -> LongCatClientError:
        """Build a LongCatClientError with controlled message and telemetry."""
        if metadata is None:
            latency = None
            if started is not None:
                latency = time.perf_counter() - started
            metadata = make_error_metadata(
                model=self.model,
                prompt_version=prompt_version,
                taxonomy_version=taxonomy_version,
                latency_seconds=latency,
                error_category=category,
                status_code=status_code,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
            )
        return LongCatClientError(message, status_code=status_code, metadata=metadata)


def _urllib_transport(request: urllib.request.Request, timeout: float):
    """Default transport: perform the request with redirects and proxies off."""
    opener = build_opener()
    return opener.open(request, timeout=timeout)


def parse_response(
    raw: bytes,
    *,
    latency: float,
    model: str,
    status: Optional[int] = None,
    prompt_version: Optional[str] = None,
    taxonomy_version: Optional[str] = None,
) -> LongCatResponse:
    """Validate a raw provider response body and extract content and usage.

    Raises LongCatClientError with telemetry for invalid JSON, a non-object
    body, a missing/invalid/non-success status, missing or empty choices, a
    missing message object, missing/empty/non-string content and a finish
    reason other than ``stop``. Token usage is extracted whenever the body is
    a valid JSON object, including on rejection paths; otherwise it stays
    ``None``.
    """
    try:
        data = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise provider_error(
            "provider error: response body is not valid JSON",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="invalid_json",
        ) from None

    if not isinstance(data, dict):
        raise provider_error(
            "provider error: response body is not a JSON object",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="malformed_response",
        )

    if (
        isinstance(status, bool)
        or not isinstance(status, int)
        or not (SUCCESSFUL_STATUS_MIN <= status <= SUCCESSFUL_STATUS_MAX)
    ):
        raise provider_error(
            "provider error: provider returned a non-success status",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status if isinstance(status, int) and not isinstance(status, bool) else None,
            error_category="http_error",
            data=data,
        )

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise provider_error(
            "provider error: response has no choices",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="malformed_response",
            data=data,
        )

    first = choices[0]
    if not isinstance(first, dict):
        raise provider_error(
            "provider error: first choice is not an object",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="malformed_response",
            data=data,
        )

    message = first.get("message")
    if not isinstance(message, dict):
        raise provider_error(
            "provider error: first choice has no message object",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="malformed_response",
            data=data,
        )

    content = message.get("content")
    if not isinstance(content, str):
        raise provider_error(
            "provider error: message content is missing or not a string",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="malformed_response",
            data=data,
        )

    content = content.strip()
    if not content:
        raise provider_error(
            "provider error: message content is empty",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="malformed_response",
            data=data,
        )

    finish_reason = first.get("finish_reason")
    if finish_reason is None:
        raise provider_error(
            "provider error: response finish reason is missing",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="malformed_response",
            data=data,
        )
    if not isinstance(finish_reason, str):
        raise provider_error(
            "provider error: response finish reason is not a string",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="malformed_response",
            data=data,
        )
    if finish_reason == "length":
        raise provider_error(
            "provider error: response was truncated by the token limit",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="truncated",
            data=data,
        )
    if finish_reason == "content_filter":
        raise provider_error(
            "provider error: response was blocked by a content filter",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="content_filter",
            data=data,
        )
    if finish_reason == "tool_calls":
        raise provider_error(
            "provider error: response attempted tool use, which is not supported",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="tool_calls",
            data=data,
        )
    if finish_reason != REQUIRED_FINISH_REASON:
        raise provider_error(
            "provider error: unsupported response finish reason",
            model=model,
            prompt_version=prompt_version,
            taxonomy_version=taxonomy_version,
            latency_seconds=latency,
            status_code=status,
            error_category="malformed_response",
            data=data,
        )

    prompt_tokens, completion_tokens, total_tokens = _usage_triplet(data)

    return LongCatResponse(
        content=content,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        latency_seconds=latency,
        model=model,
    )


def _optional_int(value) -> Optional[int]:
    """Return a non-negative int or None; never fabricate a value."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value < 0:
        return None
    return value
