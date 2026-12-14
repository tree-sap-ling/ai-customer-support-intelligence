"""Offline unit tests for the LongCat connectivity probe.

These tests never perform network I/O. All HTTP behaviour is mocked, so they
run without credentials and without access to the real API.
"""

from __future__ import annotations

import io
import json
import socket
import sys
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock

PROBE_DIR = "scripts"
if PROBE_DIR not in sys.path:
    sys.path.insert(0, PROBE_DIR)

import probe_longcat  # noqa: E402


def make_response(status: int, body: bytes):
    """A context-manager stand-in for an urllib response object."""
    response = mock.Mock()
    response.status = status
    response.read.return_value = body
    response.__enter__ = mock.Mock(return_value=response)
    response.__exit__ = mock.Mock(return_value=False)
    return response


def run_probe():
    """Run probe.run() capturing stdout; return (exit_code, output_text)."""
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = probe_longcat.run()
    return code, buffer.getvalue()


class SuccessfulResponseTests(unittest.TestCase):
    def test_success_returns_zero_and_reports_usage(self):
        body = json.dumps(
            {
                "choices": [{"message": {"content": " OK "}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 2,
                    "total_tokens": 12,
                },
            }
        ).encode("utf-8")
        response = make_response(200, body)
        opener = mock.Mock()
        opener.open.return_value = response

        with mock.patch.dict("os.environ", {"LONGCAT_API_KEY": "test-key"}):
            with mock.patch.object(probe_longcat, "build_opener", return_value=opener):
                code, output = run_probe()

        self.assertEqual(code, 0, output)
        self.assertIn("HTTP status: 200", output)
        self.assertIn("Response content: 'OK'", output)
        self.assertIn("prompt=10", output)
        self.assertIn("completion=2", output)
        self.assertIn("total=12", output)
        # Elapsed is reported only after the body was fully read.
        opener.open.assert_called_once()
        response.read.assert_called_once()

    def test_success_without_token_usage_does_not_fabricate(self):
        body = json.dumps({"choices": [{"message": {"content": "OK"}}]}).encode(
            "utf-8"
        )
        response = make_response(200, body)
        opener = mock.Mock()
        opener.open.return_value = response

        with mock.patch.dict("os.environ", {"LONGCAT_API_KEY": "test-key"}):
            with mock.patch.object(probe_longcat, "build_opener", return_value=opener):
                code, output = run_probe()

        self.assertEqual(code, 0, output)
        self.assertIn("prompt=unavailable", output)
        self.assertIn("completion=unavailable", output)
        self.assertIn("total=unavailable", output)


class HttpErrorTests(unittest.TestCase):
    def test_http_error_returns_nonzero_and_hides_body(self):
        opener = mock.Mock()
        opener.open.side_effect = urllib.error.HTTPError(
            probe_longcat.ENDPOINT, 401, "Unauthorized", {}, io.BytesIO(b"secret body")
        )

        with mock.patch.dict("os.environ", {"LONGCAT_API_KEY": "test-key"}):
            with mock.patch.object(probe_longcat, "build_opener", return_value=opener):
                code, output = run_probe()

        self.assertNotEqual(code, 0)
        self.assertIn("HTTP error: 401", output)
        self.assertNotIn("secret body", output)
        self.assertNotIn("test-key", output)

    def test_missing_key_returns_nonzero(self):
        env = {k: v for k, v in __import__("os").environ.items() if k != "LONGCAT_API_KEY"}
        with mock.patch.dict("os.environ", env, clear=True):
            code, output = run_probe()
        self.assertNotEqual(code, 0)
        self.assertIn("LONGCAT_API_KEY", output)


class NetworkTimeoutTests(unittest.TestCase):
    def test_timeout_returns_nonzero(self):
        opener = mock.Mock()
        opener.open.side_effect = urllib.error.URLError(socket.timeout("timed out"))

        with mock.patch.dict("os.environ", {"LONGCAT_API_KEY": "test-key"}):
            with mock.patch.object(probe_longcat, "build_opener", return_value=opener):
                code, output = run_probe()

        self.assertNotEqual(code, 0)
        self.assertIn("timed out", output)


class InvalidJsonTests(unittest.TestCase):
    def test_invalid_json_returns_nonzero(self):
        response = make_response(200, b"this is not json")
        opener = mock.Mock()
        opener.open.return_value = response

        with mock.patch.dict("os.environ", {"LONGCAT_API_KEY": "test-key"}):
            with mock.patch.object(probe_longcat, "build_opener", return_value=opener):
                code, output = run_probe()

        self.assertNotEqual(code, 0)
        self.assertIn("not valid JSON", output)


class MissingContentTests(unittest.TestCase):
    def test_missing_content_returns_nonzero(self):
        body = json.dumps({"choices": [{"message": {}}]}).encode("utf-8")
        response = make_response(200, body)
        opener = mock.Mock()
        opener.open.return_value = response

        with mock.patch.dict("os.environ", {"LONGCAT_API_KEY": "test-key"}):
            with mock.patch.object(probe_longcat, "build_opener", return_value=opener):
                code, output = run_probe()

        self.assertNotEqual(code, 0)
        self.assertIn("content", output)

    def test_empty_choices_returns_nonzero(self):
        body = json.dumps({"choices": []}).encode("utf-8")
        response = make_response(200, body)
        opener = mock.Mock()
        opener.open.return_value = response

        with mock.patch.dict("os.environ", {"LONGCAT_API_KEY": "test-key"}):
            with mock.patch.object(probe_longcat, "build_opener", return_value=opener):
                code, output = run_probe()

        self.assertNotEqual(code, 0)
        self.assertIn("no choices", output)

    def test_blank_content_returns_nonzero(self):
        body = json.dumps({"choices": [{"message": {"content": "   "}}]}).encode(
            "utf-8"
        )
        response = make_response(200, body)
        opener = mock.Mock()
        opener.open.return_value = response

        with mock.patch.dict("os.environ", {"LONGCAT_API_KEY": "test-key"}):
            with mock.patch.object(probe_longcat, "build_opener", return_value=opener):
                code, output = run_probe()

        self.assertNotEqual(code, 0)
        self.assertIn("empty", output)


class UnexpectedContentTests(unittest.TestCase):
    def test_unexpected_content_returns_nonzero(self):
        body = json.dumps({"choices": [{"message": {"content": "NOT_OK"}}]}).encode(
            "utf-8"
        )
        response = make_response(200, body)
        opener = mock.Mock()
        opener.open.return_value = response

        with mock.patch.dict("os.environ", {"LONGCAT_API_KEY": "test-key"}):
            with mock.patch.object(probe_longcat, "build_opener", return_value=opener):
                code, output = run_probe()

        self.assertNotEqual(code, 0)
        self.assertIn("unexpected content", output)


class RedirectRejectionTests(unittest.TestCase):
    def test_redirect_is_rejected_and_never_followed(self):
        # Simulate the redirect handler being invoked as urllib would.
        handler = probe_longcat.NoRedirectHandler()
        with self.assertRaises(urllib.error.HTTPError):
            handler.redirect_request(
                req=mock.Mock(),
                fp=None,
                code=302,
                msg="Found",
                headers={},
                newurl="https://evil.example/chat/completions",
            )

    def test_build_opener_installs_redirect_rejector(self):
        opener = probe_longcat.build_opener()
        # The opener must contain our rejecting handler, not the default.
        handlers = {type(h) for h in opener.handlers}
        self.assertIn(probe_longcat.NoRedirectHandler, handlers)
        self.assertNotIn(urllib.request.HTTPRedirectHandler, handlers)


class RequestConstructionTests(unittest.TestCase):
    def test_request_uses_fixed_endpoint_model_and_disabled_thinking(self):
        with mock.patch.dict("os.environ", {"LONGCAT_API_KEY": "test-key"}):
            request = probe_longcat.build_request()

        self.assertEqual(request.full_url, probe_longcat.ENDPOINT)
        self.assertEqual(request.get_method(), "POST")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "LongCat-2.0")
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertEqual(
            request.headers["Authorization"], "Bearer test-key"
        )


if __name__ == "__main__":
    unittest.main()
