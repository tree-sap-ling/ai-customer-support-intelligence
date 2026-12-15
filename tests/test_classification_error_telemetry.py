"""Regression tests for Sprint 4.1.2 error-handling defects.

Three architect-reproduced defects:

1. ``response.read()`` raising escapes as a raw exception (no controlled error,
   no metadata).
2. ``parse_response`` failures lose telemetry (notably a ``length`` finish
   reason with valid usage).
3. ``parse_response`` ignores its ``status`` argument.

The tests assert metadata values, not only exception types.
"""

from __future__ import annotations

import json
import socket
import unittest
import urllib.error

import classification_fixtures as fx

from classification.longcat_client import (
    LongCatClient,
    LongCatClientError,
    parse_response,
)

SENSITIVE = "SENSITIVE-READ-ERROR-MARKER"


class RaisingReadResponse(fx.FakeResponse):
    """A response whose read() raises instead of the transport failing."""

    def __init__(self, exc: Exception, status: int = 200):
        super().__init__(b"", status=status)
        self._exc = exc
        self.closed = False

    def read(self) -> bytes:
        raise self._exc

    def close(self) -> None:
        self.closed = True


class ReadExceptionTests(unittest.TestCase):
    def _client(self, response):
        return LongCatClient(
            api_key="k", transport=fx.make_fake_transport(response)
        )

    def test_read_timeout_produces_controlled_error_with_metadata(self):
        response = RaisingReadResponse(socket.timeout("timed out"))
        client = self._client(response)
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete(
                [{"role": "user", "content": "x"}],
                prompt_version="1.0.0",
                taxonomy_version="1.0.0",
            )
        exc = ctx.exception
        self.assertIn("timed out", str(exc))
        self.assertTrue(response.closed)
        metadata = exc.metadata
        self.assertEqual(metadata.model, "LongCat-2.0")
        self.assertEqual(metadata.prompt_version, "1.0.0")
        self.assertEqual(metadata.taxonomy_version, "1.0.0")
        self.assertEqual(metadata.status_code, 200)
        self.assertIsNotNone(metadata.latency_seconds)

    def test_read_network_error_produces_controlled_error(self):
        response = RaisingReadResponse(OSError("connection reset"))
        client = self._client(response)
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertIn("reading the response failed", str(ctx.exception))
        self.assertTrue(response.closed)
        self.assertIsNotNone(ctx.exception.metadata)

    def test_read_urlerror_timeout_is_categorised_as_timeout(self):
        response = RaisingReadResponse(urllib.error.URLError(socket.timeout("timed out")))
        client = self._client(response)
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertEqual(ctx.exception.metadata.error_category, "timeout")
        self.assertTrue(response.closed)

    def test_read_http_error_is_closed_and_controlled(self):
        error = urllib.error.HTTPError(
            "https://api.longcat.chat/openai/v1/chat/completions",
            302,
            "redirect rejected",
            {},
            None,
        )
        closed = []
        error.close = lambda: closed.append(True)
        response = RaisingReadResponse(error)
        client = self._client(response)
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertEqual(ctx.exception.metadata.error_category, "http_error")
        self.assertEqual(ctx.exception.status_code, 302)
        self.assertEqual(closed, [True])

    def test_raw_read_error_message_not_exposed(self):
        response = RaisingReadResponse(RuntimeError(SENSITIVE))
        client = self._client(response)
        message = None
        metadata_json = None
        try:
            client.complete([{"role": "user", "content": "x"}])
        except LongCatClientError as exc:
            message = str(exc)
            metadata_json = json.dumps(exc.metadata.to_dict())
        self.assertIsNotNone(message, "expected LongCatClientError")
        self.assertNotIn(SENSITIVE, message)
        self.assertIsNotNone(metadata_json)
        self.assertNotIn(SENSITIVE, metadata_json)


class ProviderTelemetryTests(unittest.TestCase):
    """Every parsing failure keeps available request telemetry."""

    USAGE = {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}

    def _body(self, finish_reason):
        return json.dumps(
            {
                "choices": [
                    {
                        "message": {"content": fx.make_payload_text()},
                        "finish_reason": finish_reason,
                    }
                ],
                "usage": dict(self.USAGE),
            }
        ).encode("utf-8")

    def _assert_usage_metadata(self, exc):
        metadata = exc.metadata
        self.assertEqual(metadata.prompt_tokens, 10)
        self.assertEqual(metadata.completion_tokens, 2)
        self.assertEqual(metadata.total_tokens, 12)
        self.assertEqual(metadata.model, "LongCat-2.0")
        self.assertEqual(metadata.prompt_version, "1.0.0")
        self.assertEqual(metadata.taxonomy_version, "1.0.0")
        self.assertEqual(metadata.status_code, 200)
        self.assertEqual(metadata.latency_seconds, 0.1)

    def test_length_finish_reason_preserves_usage(self):
        with self.assertRaises(LongCatClientError) as ctx:
            parse_response(
                self._body("length"),
                latency=0.1,
                model="LongCat-2.0",
                status=200,
                prompt_version="1.0.0",
                taxonomy_version="1.0.0",
            )
        self.assertEqual(ctx.exception.metadata.error_category, "truncated")
        self._assert_usage_metadata(ctx.exception)

    def test_malformed_choices_preserve_usage(self):
        body = json.dumps({"choices": [], "usage": dict(self.USAGE)}).encode("utf-8")
        with self.assertRaises(LongCatClientError) as ctx:
            parse_response(
                body,
                latency=0.1,
                model="LongCat-2.0",
                status=200,
                prompt_version="1.0.0",
                taxonomy_version="1.0.0",
            )
        self._assert_usage_metadata(ctx.exception)

    def test_empty_content_preserves_usage(self):
        body = json.dumps(
            {
                "choices": [
                    {"message": {"content": "   "}, "finish_reason": "stop"}
                ],
                "usage": dict(self.USAGE),
            }
        ).encode("utf-8")
        with self.assertRaises(LongCatClientError) as ctx:
            parse_response(
                body,
                latency=0.1,
                model="LongCat-2.0",
                status=200,
                prompt_version="1.0.0",
                taxonomy_version="1.0.0",
            )
        self._assert_usage_metadata(ctx.exception)

    def test_content_filter_preserves_usage(self):
        with self.assertRaises(LongCatClientError) as ctx:
            parse_response(
                self._body("content_filter"),
                latency=0.1,
                model="LongCat-2.0",
                status=200,
                prompt_version="1.0.0",
                taxonomy_version="1.0.0",
            )
        self.assertEqual(ctx.exception.metadata.error_category, "content_filter")
        self._assert_usage_metadata(ctx.exception)

    def test_tool_calls_preserves_usage(self):
        with self.assertRaises(LongCatClientError) as ctx:
            parse_response(
                self._body("tool_calls"),
                latency=0.1,
                model="LongCat-2.0",
                status=200,
                prompt_version="1.0.0",
                taxonomy_version="1.0.0",
            )
        self.assertEqual(ctx.exception.metadata.error_category, "tool_calls")
        self._assert_usage_metadata(ctx.exception)

    def test_invalid_json_preserves_request_metadata_without_usage(self):
        with self.assertRaises(LongCatClientError) as ctx:
            parse_response(
                b"this is not json",
                latency=0.1,
                model="LongCat-2.0",
                status=200,
                prompt_version="1.0.0",
                taxonomy_version="1.0.0",
            )
        metadata = ctx.exception.metadata
        self.assertEqual(metadata.error_category, "invalid_json")
        self.assertEqual(metadata.prompt_version, "1.0.0")
        self.assertEqual(metadata.taxonomy_version, "1.0.0")
        self.assertEqual(metadata.status_code, 200)
        self.assertEqual(metadata.latency_seconds, 0.1)
        self.assertIsNone(metadata.prompt_tokens)
        self.assertIsNone(metadata.completion_tokens)
        self.assertIsNone(metadata.total_tokens)

    def test_non_object_json_preserves_request_metadata(self):
        with self.assertRaises(LongCatClientError) as ctx:
            parse_response(
                b"[1,2,3]",
                latency=0.1,
                model="LongCat-2.0",
                status=200,
                prompt_version="1.0.0",
                taxonomy_version="1.0.0",
            )
        self.assertEqual(ctx.exception.metadata.prompt_version, "1.0.0")
        self.assertIsNone(ctx.exception.metadata.total_tokens)

    def test_invalid_usage_values_stay_none(self):
        body = json.dumps(
            {
                "choices": [
                    {"message": {"content": fx.make_payload_text()}, "finish_reason": "length"}
                ],
                "usage": {"prompt_tokens": -1, "completion_tokens": "x", "total_tokens": 2.5},
            }
        ).encode("utf-8")
        with self.assertRaises(LongCatClientError) as ctx:
            parse_response(body, latency=0.1, model="LongCat-2.0", status=200)
        metadata = ctx.exception.metadata
        self.assertIsNone(metadata.prompt_tokens)
        self.assertIsNone(metadata.completion_tokens)
        self.assertIsNone(metadata.total_tokens)


class ParserStatusTests(unittest.TestCase):
    """parse_response must enforce a successful HTTP status itself."""

    def test_missing_status_rejected(self):
        with self.assertRaises(LongCatClientError) as ctx:
            parse_response(
                fx.make_provider_body(fx.make_payload_text()),
                latency=0.1,
                model="LongCat-2.0",
            )
        self.assertIsNone(ctx.exception.metadata.status_code)

    def test_non_success_status_rejected(self):
        for status in (100, 199, 301, 400, 500):
            with self.assertRaises(LongCatClientError) as ctx:
                parse_response(
                    fx.make_provider_body(fx.make_payload_text()),
                    latency=0.1,
                    model="LongCat-2.0",
                    status=status,
                )
            self.assertEqual(ctx.exception.metadata.status_code, status)
            self.assertEqual(ctx.exception.metadata.error_category, "http_error")

    def test_invalid_status_type_rejected(self):
        with self.assertRaises(LongCatClientError):
            parse_response(
                fx.make_provider_body(fx.make_payload_text()),
                latency=0.1,
                model="LongCat-2.0",
                status="200",
            )

    def test_success_status_accepted(self):
        parsed = parse_response(
            fx.make_provider_body(fx.make_payload_text(), usage={"total_tokens": 7}),
            latency=0.1,
            model="LongCat-2.0",
            status=200,
        )
        self.assertEqual(parsed.total_tokens, 7)

    def test_end_to_end_read_timeout_metadata_preserved(self):
        from classification import classify_ticket

        response = RaisingReadResponse(socket.timeout("timed out"), status=200)
        client = LongCatClient(api_key="k", transport=fx.make_fake_transport(response))
        ticket = fx.make_ticket()
        taxonomy = fx.make_taxonomy()
        with self.assertRaises(LongCatClientError) as ctx:
            classify_ticket(ticket, taxonomy, client)
        metadata = ctx.exception.metadata
        self.assertEqual(metadata.prompt_version, "1.0.0")
        self.assertEqual(metadata.taxonomy_version, "1.0.0")
        self.assertIsNotNone(metadata.latency_seconds)
        self.assertTrue(response.closed)


if __name__ == "__main__":
    unittest.main()
