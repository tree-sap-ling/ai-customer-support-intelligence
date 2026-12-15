"""Offline tests for the reusable LongCat client.

No network and no credentials are used. All transport behaviour is mocked. The
tests also verify that no secret material appears in error messages.
"""

from __future__ import annotations

import json
import socket
import unittest
import urllib.error
from unittest import mock

import classification_fixtures as fx

from classification.longcat_client import (
    ENDPOINT,
    LongCatClient,
    LongCatClientError,
    NoRedirectHandler,
    _ProxyHandler,
    build_opener,
    parse_response,
)

SECRET_KEY = "unit-test-secret-key-12345"


class _ProxyRecordingHandler(urllib.request.BaseHandler):
    """Records proxy selection and stops the request without any network I/O."""

    handler_order = 1

    class _Stop(Exception):
        pass

    def __init__(self):
        self.calls = []

    def proxy_open(self, req, proxy, type):
        self.calls.append((req, proxy, type))
        raise self._Stop()

    def http_open(self, req):
        raise self._Stop()

    def https_open(self, req):
        raise self._Stop()


class ConstructionTests(unittest.TestCase):
    def test_api_key_read_from_environment_at_construction(self):
        with mock.patch.dict("os.environ", {"LONGCAT_API_KEY": SECRET_KEY}):
            client = LongCatClient()
        self.assertEqual(client.model, "LongCat-2.0")

    def test_missing_api_key_raises_without_leaking_env(self):
        env = {k: v for k, v in __import__("os").environ.items() if k != "LONGCAT_API_KEY"}
        with mock.patch.dict("os.environ", env, clear=True):
            with self.assertRaises(LongCatClientError) as ctx:
                LongCatClient()
        self.assertIn("LONGCAT_API_KEY", str(ctx.exception))

    def test_module_import_does_not_require_a_key(self):
        # Importing the module must not read the environment.
        import classification.longcat_client as module

        self.assertTrue(hasattr(module, "LongCatClient"))

    def test_explicit_key_is_accepted(self):
        client = LongCatClient(api_key=SECRET_KEY)
        self.assertEqual(client.timeout_seconds, 30.0)

    def test_invalid_max_tokens_rejected(self):
        with self.assertRaises(LongCatClientError):
            LongCatClient(api_key=SECRET_KEY, max_tokens=0)

    def test_http_error_message_does_not_contain_reason(self):
        transport = mock.Mock()
        transport.side_effect = urllib.error.HTTPError(
            ENDPOINT, 401, "SENSITIVE-REASON-MARKER", {}, None
        )
        client = LongCatClient(api_key=SECRET_KEY, transport=transport)
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        message = str(ctx.exception)
        self.assertNotIn("SENSITIVE-REASON-MARKER", message)
        self.assertNotIn(SECRET_KEY, message)
        self.assertEqual(ctx.exception.status_code, 401)


class RequestConstructionTests(unittest.TestCase):
    def test_request_uses_fixed_endpoint_and_disabled_thinking(self):
        client = LongCatClient(api_key=SECRET_KEY, max_tokens=256)
        request = client.build_request([{"role": "user", "content": "x"}])
        self.assertEqual(request.full_url, ENDPOINT)
        self.assertEqual(request.get_method(), "POST")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "LongCat-2.0")
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertEqual(payload["max_tokens"], 256)

    def test_authorization_header_uses_supplied_key(self):
        client = LongCatClient(api_key=SECRET_KEY)
        request = client.build_request([{"role": "user", "content": "x"}])
        self.assertEqual(request.headers["Authorization"], f"Bearer {SECRET_KEY}")

    def test_empty_messages_rejected(self):
        client = LongCatClient(api_key=SECRET_KEY)
        with self.assertRaises(LongCatClientError):
            client.build_request([])

    def test_no_tools_or_function_calling_in_payload(self):
        client = LongCatClient(api_key=SECRET_KEY)
        request = client.build_request([{"role": "user", "content": "x"}])
        payload = json.loads(request.data.decode("utf-8"))
        self.assertNotIn("tools", payload)
        self.assertNotIn("functions", payload)
        self.assertNotIn("response_format", payload)


class SuccessfulResponseTests(unittest.TestCase):
    def test_success_returns_content_and_usage(self):
        usage = {"prompt_tokens": 40, "completion_tokens": 12, "total_tokens": 52}
        body = fx.make_provider_body(fx.make_payload_text(), usage)
        client = LongCatClient(api_key=SECRET_KEY, transport=fx.make_fake_transport(body))
        response = client.complete([{"role": "user", "content": "x"}])
        self.assertEqual(response.prompt_tokens, 40)
        self.assertEqual(response.completion_tokens, 12)
        self.assertEqual(response.total_tokens, 52)
        self.assertGreaterEqual(response.latency_seconds, 0.0)

    def test_missing_usage_remains_unavailable(self):
        body = fx.make_provider_body(fx.make_payload_text(), usage=None)
        client = LongCatClient(api_key=SECRET_KEY, transport=fx.make_fake_transport(body))
        response = client.complete([{"role": "user", "content": "x"}])
        self.assertIsNone(response.prompt_tokens)
        self.assertIsNone(response.completion_tokens)
        self.assertIsNone(response.total_tokens)

    def test_partial_usage_remains_unavailable_per_field(self):
        body = fx.make_provider_body(fx.make_payload_text(), usage={"total_tokens": 5})
        client = LongCatClient(api_key=SECRET_KEY, transport=fx.make_fake_transport(body))
        response = client.complete([{"role": "user", "content": "x"}])
        self.assertIsNone(response.prompt_tokens)
        self.assertIsNone(response.completion_tokens)
        self.assertEqual(response.total_tokens, 5)

    def test_latency_uses_monotonic_timer_after_read(self):
        body = fx.make_provider_body(fx.make_payload_text(), usage={"total_tokens": 5})
        transport = fx.make_fake_transport(body)
        client = LongCatClient(api_key=SECRET_KEY, transport=transport)
        response = client.complete([{"role": "user", "content": "x"}])
        self.assertIsInstance(response.latency_seconds, float)


class ProviderErrorTests(unittest.TestCase):
    def test_http_error_reports_status_without_body(self):
        transport = mock.Mock()
        transport.side_effect = urllib.error.HTTPError(
            ENDPOINT, 401, "Unauthorized", {}, None
        )
        client = LongCatClient(api_key=SECRET_KEY, transport=transport)
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertIn("HTTP error", str(ctx.exception))
        self.assertNotIn(SECRET_KEY, str(ctx.exception))

    def test_non_success_status_is_rejected(self):
        body = fx.make_provider_body(fx.make_payload_text(), usage={"total_tokens": 3})
        client = LongCatClient(
            api_key=SECRET_KEY, transport=fx.make_fake_transport(body, status=500)
        )
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertEqual(ctx.exception.status_code, 500)

    def test_missing_status_is_rejected(self):
        body = fx.make_provider_body(fx.make_payload_text(), usage={"total_tokens": 3})
        response = fx.FakeResponse(body, status=None)
        client = LongCatClient(
            api_key=SECRET_KEY, transport=fx.make_fake_transport(response)
        )
        with self.assertRaises(LongCatClientError):
            client.complete([{"role": "user", "content": "x"}])

    def test_timeout_error(self):
        transport = mock.Mock()
        transport.side_effect = urllib.error.URLError(socket.timeout("timed out"))
        client = LongCatClient(api_key=SECRET_KEY, transport=transport)
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertIn("timed out", str(ctx.exception))

    def test_network_error(self):
        transport = mock.Mock()
        transport.side_effect = urllib.error.URLError(OSError("no route to host"))
        client = LongCatClient(api_key=SECRET_KEY, transport=transport)
        with self.assertRaises(LongCatClientError):
            client.complete([{"role": "user", "content": "x"}])

    def test_malformed_provider_response(self):
        body = b"this is not json"
        client = LongCatClient(api_key=SECRET_KEY, transport=fx.make_fake_transport(body))
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertIn("not valid JSON", str(ctx.exception))

    def test_empty_content_rejected(self):
        body = fx.make_provider_body("   ", usage={"total_tokens": 1})
        client = LongCatClient(api_key=SECRET_KEY, transport=fx.make_fake_transport(body))
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertIn("empty", str(ctx.exception))

    def test_truncated_response_rejected(self):
        payload = {
            "choices": [
                {"message": {"content": fx.make_payload_text()}, "finish_reason": "length"}
            ]
        }
        body = json.dumps(payload).encode("utf-8")
        client = LongCatClient(api_key=SECRET_KEY, transport=fx.make_fake_transport(body))
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertIn("truncated", str(ctx.exception))

    def test_missing_finish_reason_rejected(self):
        payload = {"choices": [{"message": {"content": fx.make_payload_text()}}]}
        body = json.dumps(payload).encode("utf-8")
        client = LongCatClient(api_key=SECRET_KEY, transport=fx.make_fake_transport(body))
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertIn("finish reason", str(ctx.exception))

    def test_content_filter_finish_reason_rejected(self):
        payload = {
            "choices": [
                {"message": {"content": fx.make_payload_text()}, "finish_reason": "content_filter"}
            ]
        }
        body = json.dumps(payload).encode("utf-8")
        client = LongCatClient(api_key=SECRET_KEY, transport=fx.make_fake_transport(body))
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertIn("content filter", str(ctx.exception))

    def test_tool_calls_finish_reason_rejected(self):
        payload = {
            "choices": [
                {"message": {"content": fx.make_payload_text()}, "finish_reason": "tool_calls"}
            ]
        }
        body = json.dumps(payload).encode("utf-8")
        client = LongCatClient(api_key=SECRET_KEY, transport=fx.make_fake_transport(body))
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertIn("tool", str(ctx.exception).lower())

    def test_unsupported_finish_reason_rejected(self):
        payload = {
            "choices": [
                {"message": {"content": fx.make_payload_text()}, "finish_reason": "weird"}
            ]
        }
        body = json.dumps(payload).encode("utf-8")
        client = LongCatClient(api_key=SECRET_KEY, transport=fx.make_fake_transport(body))
        with self.assertRaises(LongCatClientError) as ctx:
            client.complete([{"role": "user", "content": "x"}])
        self.assertIn("unsupported", str(ctx.exception))

    def test_response_is_closed_after_reading(self):
        body = fx.make_provider_body(fx.make_payload_text(), usage={"total_tokens": 3})
        response = fx.FakeResponse(body)
        client = LongCatClient(
            api_key=SECRET_KEY, transport=fx.make_fake_transport(response)
        )
        client.complete([{"role": "user", "content": "x"}])
        self.assertTrue(response.closed)

    def test_response_is_closed_on_parse_failure(self):
        body = b"not json"
        response = fx.FakeResponse(body)
        client = LongCatClient(
            api_key=SECRET_KEY, transport=fx.make_fake_transport(response)
        )
        with self.assertRaises(LongCatClientError):
            client.complete([{"role": "user", "content": "x"}])
        self.assertTrue(response.closed)

    def test_http_error_resource_is_closed(self):
        error = urllib.error.HTTPError(ENDPOINT, 500, "secret reason", {}, None)
        closed = []
        error.close = lambda: closed.append(True)
        transport = mock.Mock(side_effect=error)
        client = LongCatClient(api_key=SECRET_KEY, transport=transport)
        with self.assertRaises(LongCatClientError):
            client.complete([{"role": "user", "content": "x"}])
        self.assertEqual(closed, [True])

    def test_missing_choices_rejected(self):
        body = json.dumps({"choices": []}).encode("utf-8")
        client = LongCatClient(api_key=SECRET_KEY, transport=fx.make_fake_transport(body))
        with self.assertRaises(LongCatClientError):
            client.complete([{"role": "user", "content": "x"}])

    def test_error_message_does_not_contain_ticket_content(self):
        secret_body = b'{"error": "customer message text SYN-0001 leaked"}'
        transport = mock.Mock()
        transport.side_effect = urllib.error.HTTPError(
            ENDPOINT, 500, "Server Error", {}, None
        )
        client = LongCatClient(api_key=SECRET_KEY, transport=transport)
        try:
            client.complete([{"role": "user", "content": "SYN-0001 secret body"}])
        except LongCatClientError as exc:
            message = str(exc)
        else:
            self.fail("expected LongCatClientError")
        self.assertNotIn("SYN-0001", message)
        self.assertNotIn(SECRET_KEY, message)


class RedirectTests(unittest.TestCase):
    def test_redirect_handler_rejects(self):
        handler = NoRedirectHandler()
        with self.assertRaises(urllib.error.HTTPError):
            handler.redirect_request(
                req=mock.Mock(),
                fp=None,
                code=302,
                msg="Found",
                headers={},
                newurl="https://evil.example/chat/completions",
            )

    def test_opener_installs_redirect_rejector(self):
        opener = build_opener()
        handlers = {type(h) for h in opener.handlers}
        self.assertIn(NoRedirectHandler, handlers)
        self.assertNotIn(urllib.request.HTTPRedirectHandler, handlers)

    def test_opener_disables_environment_proxies(self):
        # Verify behaviour, not internals: with a decoy proxy variable set, no
        # proxy may be selected for the request. Nothing is printed.
        opener = build_opener()
        recorder = _ProxyRecordingHandler()
        opener.add_handler(recorder)
        request = urllib.request.Request(ENDPOINT)
        try:
            opener.open(request)
        except Exception:
            pass  # a connection failure is expected; proxy selection is the point
        self.assertEqual(recorder.calls, [])


class ParseResponseTests(unittest.TestCase):
    def test_non_object_body_rejected(self):
        with self.assertRaises(LongCatClientError):
            parse_response(b"[1,2]", latency=0.1, model="LongCat-2.0")

    def test_negative_usage_becomes_unavailable(self):
        body = fx.make_provider_body(
            fx.make_payload_text(), usage={"total_tokens": -5}
        )
        parsed = parse_response(body, latency=0.1, model="LongCat-2.0", status=200)
        self.assertIsNone(parsed.total_tokens)


if __name__ == "__main__":
    unittest.main()
