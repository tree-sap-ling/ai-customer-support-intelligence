"""Offline tests for single-ticket orchestration.

No network and no credentials are used. The LongCat client is injected with a
fake transport, so the whole pipeline runs offline.
"""

from __future__ import annotations

import json
import unittest
import urllib.error
from unittest import mock

import classification_fixtures as fx

from classification import (
    ClassificationValidationError,
    LongCatClient,
    LongCatClientError,
    classify_ticket,
)
from classification.orchestrator import ClassificationMetadata


class EndToEndSuccessTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()
        self.ticket = fx.make_ticket()
        usage = {"prompt_tokens": 300, "completion_tokens": 45, "total_tokens": 345}
        body = fx.make_provider_body(
            fx.make_payload_text("SYN-0001"), usage
        )
        self.transport = fx.make_fake_transport(body)
        self.client = LongCatClient(api_key="test-key", transport=self.transport)

    def test_complete_classification_succeeds(self):
        result, metadata = classify_ticket(self.ticket, self.taxonomy, self.client)
        self.assertEqual(result.ticket_id, "SYN-0001")
        self.assertEqual(result.category, "Product Functionality")
        self.assertEqual(result.subcategory, "FUNC-WORKFLOW")
        self.assertEqual(result.sentiment, "Neutral")
        self.assertEqual(result.urgency, "High")
        self.assertEqual(result.secondary_issues, ())
        self.assertFalse(result.needs_human_review)
        self.assertIsNone(result.review_reason)
        self.assertIsInstance(metadata, ClassificationMetadata)

    def test_metadata_contains_request_telemetry(self):
        _, metadata = classify_ticket(self.ticket, self.taxonomy, self.client)
        self.assertEqual(metadata.model, "LongCat-2.0")
        self.assertEqual(metadata.prompt_version, "1.0.0")
        self.assertEqual(metadata.taxonomy_version, "1.0.0")
        self.assertEqual(metadata.prompt_tokens, 300)
        self.assertEqual(metadata.completion_tokens, 45)
        self.assertEqual(metadata.total_tokens, 345)
        self.assertGreaterEqual(metadata.latency_seconds, 0.0)

    def test_metadata_usage_unavailable_when_provider_omits_it(self):
        body = fx.make_provider_body(fx.make_payload_text("SYN-0001"), usage=None)
        client = LongCatClient(api_key="test-key", transport=fx.make_fake_transport(body))
        _, metadata = classify_ticket(self.ticket, self.taxonomy, client)
        self.assertIsNone(metadata.prompt_tokens)
        self.assertIsNone(metadata.completion_tokens)
        self.assertIsNone(metadata.total_tokens)

    def test_client_receives_system_and_user_messages(self):
        classify_ticket(self.ticket, self.taxonomy, self.client)
        sent_request, _ = self.transport.calls[0]
        payload = json.loads(sent_request.data.decode("utf-8"))
        roles = [m["role"] for m in payload["messages"]]
        self.assertEqual(roles, ["system", "user"])
        self.assertIn("UNTRUSTED CUSTOMER TICKET", payload["messages"][1]["content"])

    def test_result_is_json_serialisable(self):
        result, metadata = classify_ticket(self.ticket, self.taxonomy, self.client)
        round_tripped = json.loads(json.dumps(result.to_dict()))
        self.assertEqual(round_tripped["ticket_id"], "SYN-0001")
        self.assertEqual(round_tripped["secondary_issues"], [])
        json.dumps(metadata.to_dict())


class EndToEndFailureTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()
        self.ticket = fx.make_ticket()

    def test_invalid_model_response_raises_validation_error(self):
        body = fx.make_provider_body("not json at all", usage={"total_tokens": 1})
        client = LongCatClient(api_key="test-key", transport=fx.make_fake_transport(body))
        with self.assertRaises(ClassificationValidationError):
            classify_ticket(self.ticket, self.taxonomy, client)

    def test_semantic_invalidity_raises_even_when_structurally_valid(self):
        payload = fx.make_valid_payload()
        payload["category"] = "Unknown"
        body = fx.make_provider_body(json.dumps(payload), usage={"total_tokens": 1})
        client = LongCatClient(api_key="test-key", transport=fx.make_fake_transport(body))
        with self.assertRaises(ClassificationValidationError):
            classify_ticket(self.ticket, self.taxonomy, client)

    def test_http_error_is_explicit_and_distinguishable(self):
        transport = mock.Mock()
        transport.side_effect = urllib.error.HTTPError(
            "https://api.longcat.chat/openai/v1/chat/completions",
            503,
            "Service Unavailable",
            {},
            None,
        )
        client = LongCatClient(api_key="test-key", transport=transport)
        with self.assertRaises(LongCatClientError):
            classify_ticket(self.ticket, self.taxonomy, client)

    def test_failure_does_not_return_a_default_classification(self):
        body = fx.make_provider_body("garbage", usage={"total_tokens": 1})
        client = LongCatClient(api_key="test-key", transport=fx.make_fake_transport(body))
        with self.assertRaises(ClassificationValidationError):
            classify_ticket(self.ticket, self.taxonomy, client)

    def test_ambiguous_ticket_forces_human_review(self):
        payload = fx.make_valid_payload()
        payload["needs_human_review"] = True
        payload["review_reason"] = "The report does not state the plan or impact."
        body = fx.make_provider_body(json.dumps(payload), usage={"total_tokens": 1})
        client = LongCatClient(api_key="test-key", transport=fx.make_fake_transport(body))
        result, _ = classify_ticket(self.ticket, self.taxonomy, client)
        self.assertTrue(result.needs_human_review)
        self.assertEqual(
            result.review_reason, "The report does not state the plan or impact."
        )


class InjectionSeparationTests(unittest.TestCase):
    def test_prompt_builder_is_independent_of_client(self):
        from classification.prompt_builder import build_prompt

        prompt = build_prompt(fx.make_taxonomy(), fx.make_ticket())
        self.assertNotIn("api_key", json.dumps(prompt))
        self.assertNotIn("Authorization", json.dumps(prompt))


if __name__ == "__main__":
    unittest.main()
