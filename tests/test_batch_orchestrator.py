"""Offline tests for batch classification validation and orchestration.

No network and no credentials are used. The LongCat client is injected with a
fake transport. Synthetic fixtures only.
"""

from __future__ import annotations

import json
import unittest

import classification_fixtures as fx

from classification import LongCatClient
from classification.batch_orchestrator import (
    SUPPORTED_BATCH_SIZES,
    BatchClassificationError,
    classify_tickets,
)
from classification.batch_prompt_builder import BATCH_PROMPT_VERSION
from classification.batch_validator import validate_batch_classification_response
from classification.errors import ClassificationValidationError
from classification.validator import validate_classification_response


def _payload(ticket_id: str, **overrides) -> dict:
    payload = fx.make_valid_payload(ticket_id)
    payload.update(overrides)
    return payload


def _batch_body(items, usage=None) -> bytes:
    """Build a provider body whose content is a classifications array."""
    content = json.dumps({"classifications": items})
    return fx.make_provider_body(content, usage)


class BatchValidatorTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    def test_valid_batch_returns_results_in_request_order(self):
        items = [
            _payload("SYN-0002"),
            _payload("SYN-0001"),
        ]
        results = validate_batch_classification_response(
            json.dumps({"classifications": items}),
            ["SYN-0001", "SYN-0002"],
            self.taxonomy,
        )
        self.assertEqual([r.ticket_id for r in results], ["SYN-0001", "SYN-0002"])

    def test_reordered_response_accepted(self):
        items = [_payload("SYN-0003"), _payload("SYN-0001"), _payload("SYN-0002")]
        results = validate_batch_classification_response(
            json.dumps({"classifications": items}),
            ["SYN-0001", "SYN-0002", "SYN-0003"],
            self.taxonomy,
        )
        self.assertEqual(len(results), 3)
        self.assertEqual([r.ticket_id for r in results], ["SYN-0001", "SYN-0002", "SYN-0003"])

    def test_missing_id_rejected(self):
        items = [_payload("SYN-0001")]
        with self.assertRaises(ClassificationValidationError):
            validate_batch_classification_response(
                json.dumps({"classifications": items}),
                ["SYN-0001", "SYN-0002"],
                self.taxonomy,
            )

    def test_duplicate_id_rejected(self):
        items = [_payload("SYN-0001"), _payload("SYN-0001")]
        with self.assertRaises(ClassificationValidationError):
            validate_batch_classification_response(
                json.dumps({"classifications": items}),
                ["SYN-0001", "SYN-0002"],
                self.taxonomy,
            )

    def test_unexpected_id_rejected(self):
        items = [_payload("SYN-0001"), _payload("SYN-9999")]
        with self.assertRaises(ClassificationValidationError):
            validate_batch_classification_response(
                json.dumps({"classifications": items}),
                ["SYN-0001", "SYN-0002"],
                self.taxonomy,
            )

    def test_count_mismatch_rejected(self):
        items = [_payload("SYN-0001"), _payload("SYN-0002"), _payload("SYN-0003")]
        with self.assertRaises(ClassificationValidationError):
            validate_batch_classification_response(
                json.dumps({"classifications": items}),
                ["SYN-0001", "SYN-0002"],
                self.taxonomy,
            )

    def test_invalid_classification_field_rejected(self):
        items = [_payload("SYN-0001"), _payload("SYN-0002", category="Not A Category")]
        with self.assertRaises(ClassificationValidationError):
            validate_batch_classification_response(
                json.dumps({"classifications": items}),
                ["SYN-0001", "SYN-0002"],
                self.taxonomy,
            )

    def test_malformed_json_rejected(self):
        with self.assertRaises(ClassificationValidationError):
            validate_batch_classification_response(
                "not json", ["SYN-0001"], self.taxonomy
            )

    def test_truncated_json_rejected(self):
        truncated = json.dumps({"classifications": [_payload("SYN-0001")]})[:-3]
        with self.assertRaises(ClassificationValidationError):
            validate_batch_classification_response(truncated, ["SYN-0001"], self.taxonomy)

    def test_non_object_rejected(self):
        with self.assertRaises(ClassificationValidationError):
            validate_batch_classification_response(
                json.dumps(["not", "an", "object"]), ["SYN-0001"], self.taxonomy
            )

    def test_unexpected_top_level_field_rejected(self):
        with self.assertRaises(ClassificationValidationError):
            validate_batch_classification_response(
                json.dumps({"classifications": [_payload("SYN-0001")], "extra": 1}),
                ["SYN-0001"],
                self.taxonomy,
            )

    def test_single_ticket_validator_unchanged(self):
        # The existing single-ticket contract still works.
        result = validate_classification_response(
            fx.make_payload_text("SYN-0001"), "SYN-0001", self.taxonomy
        )
        self.assertEqual(result.ticket_id, "SYN-0001")


class BatchOrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()
        self.tickets = [
            fx.make_ticket(ticket_id=f"SYN-{i:04d}") for i in range(1, 6)
        ]

    def _client_returning(self, body):
        return LongCatClient(api_key="test-key", transport=fx.make_fake_transport(body))

    def test_supported_batch_sizes(self):
        self.assertEqual(SUPPORTED_BATCH_SIZES, (1, 5, 10, 20))

    def test_unsupported_batch_size_rejected(self):
        with self.assertRaises(BatchClassificationError):
            classify_tickets(
                self.tickets, self.taxonomy, self._client_returning(b"{}"), batch_size=7
            )

    def test_duplicate_ticket_ids_rejected(self):
        tickets = [fx.make_ticket(ticket_id="SYN-0001"), fx.make_ticket(ticket_id="SYN-0001")]
        with self.assertRaises(BatchClassificationError):
            classify_tickets(
                tickets, self.taxonomy, self._client_returning(b"{}"), batch_size=5
            )

    def test_empty_ticket_list_rejected(self):
        with self.assertRaises(BatchClassificationError):
            classify_tickets([], self.taxonomy, self._client_returning(b"{}"), batch_size=5)

    def _batch_body_for(self, ids):
        return _batch_body([_payload(ticket_id) for ticket_id in ids])

    def test_batch_of_five_success(self):
        ids = [t.ticket_id for t in self.tickets]
        client = self._client_returning(self._batch_body_for(ids))
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=5)
        self.assertEqual(len(outcome.requests), 1)
        self.assertEqual(len(outcome.predictions), 5)
        self.assertEqual(outcome.requests[0].status, "success")
        self.assertEqual(outcome.requests[0].actual_batch_size, 5)
        self.assertEqual(outcome.requests[0].configured_batch_size, 5)
        self.assertTrue(all(p.status == "success" for p in outcome.predictions))
        self.assertTrue(all(p.result is not None for p in outcome.predictions))

    def test_smaller_final_batch(self):
        ids = [t.ticket_id for t in self.tickets]
        # Batch size 10 over 5 tickets -> one request of 5 (final partial).
        client = self._client_returning(self._batch_body_for(ids))
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=10)
        self.assertEqual(len(outcome.requests), 1)
        self.assertEqual(outcome.requests[0].configured_batch_size, 10)
        self.assertEqual(outcome.requests[0].actual_batch_size, 5)

    def test_batch_size_one_multiple_requests(self):
        ids = [t.ticket_id for t in self.tickets]

        def transport(request, timeout):
            # Respond with a single classification per request.
            body = _batch_body([_payload(ids[transport.call_count])])
            transport.call_count += 1
            return fx.FakeResponse(body)

        transport.call_count = 0
        client = LongCatClient(api_key="test-key", transport=transport)
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=1)
        self.assertEqual(len(outcome.requests), 5)
        self.assertEqual(transport.call_count, 5)

    def test_reordered_response_handled(self):
        ids = [t.ticket_id for t in self.tickets]
        reordered = [_payload(ids[2]), _payload(ids[0]), _payload(ids[1]), _payload(ids[4]), _payload(ids[3])]
        client = self._client_returning(_batch_body(reordered))
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=5)
        self.assertEqual(outcome.requests[0].status, "success")
        self.assertEqual(
            [p.ticket_id for p in outcome.predictions], ids
        )

    def test_missing_id_fails_request_without_partial_success(self):
        ids = [t.ticket_id for t in self.tickets]
        body = _batch_body([_payload(ids[0]), _payload(ids[1])])  # only 2 of 5
        client = self._client_returning(body)
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=5)
        self.assertEqual(outcome.requests[0].status, "failed")
        self.assertEqual(outcome.requests[0].error_category, "validation_error")
        self.assertEqual(len(outcome.predictions), 5)
        self.assertTrue(all(p.status == "failed" for p in outcome.predictions))
        self.assertTrue(all(p.result is None for p in outcome.predictions))

    def test_duplicate_id_fails_request(self):
        ids = [t.ticket_id for t in self.tickets]
        body = _batch_body([_payload(ids[0]), _payload(ids[0])] + [_payload(i) for i in ids[1:]])
        # Fix length: replace to keep 5 items with a duplicate.
        body = _batch_body([_payload(ids[0]), _payload(ids[0]), _payload(ids[2]), _payload(ids[3]), _payload(ids[4])])
        client = self._client_returning(body)
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=5)
        self.assertEqual(outcome.requests[0].status, "failed")

    def test_malformed_response_fails_request(self):
        client = self._client_returning(fx.make_provider_body("not json"))
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=5)
        self.assertEqual(outcome.requests[0].status, "failed")
        self.assertTrue(all(p.status == "failed" for p in outcome.predictions))

    def test_truncated_response_fails_request(self):
        truncated = json.dumps({"classifications": [_payload("SYN-0001")]})[:-3]
        client = self._client_returning(fx.make_provider_body(truncated))
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=5)
        self.assertEqual(outcome.requests[0].status, "failed")

    def test_transport_error_records_failed_request_telemetry(self):
        def transport(request, timeout):
            raise RuntimeError("boom")

        client = LongCatClient(api_key="test-key", transport=transport)
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=5)
        self.assertEqual(outcome.requests[0].status, "failed")
        self.assertIsNotNone(outcome.requests[0].error_category)
        self.assertTrue(all(p.status == "failed" for p in outcome.predictions))

    def test_request_telemetry_recorded_once_per_request(self):
        ids = [t.ticket_id for t in self.tickets]
        client = self._client_returning(self._batch_body_for(ids))
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=5)
        self.assertEqual(len(outcome.requests), 1)
        request = outcome.requests[0]
        self.assertEqual(request.prompt_version, BATCH_PROMPT_VERSION)
        self.assertEqual(request.taxonomy_version, "1.0.0")
        self.assertEqual(request.model, "LongCat-2.0")
        self.assertIsInstance(request.request_id, str)
        self.assertTrue(request.request_id)

    def test_ticket_predictions_linked_to_request(self):
        ids = [t.ticket_id for t in self.tickets]
        client = self._client_returning(self._batch_body_for(ids))
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=5)
        request_id = outcome.requests[0].request_id
        self.assertTrue(all(p.request_id == request_id for p in outcome.predictions))

    def test_token_accounting_not_duplicated_on_tickets(self):
        ids = [t.ticket_id for t in self.tickets]
        body = _batch_body([_payload(t) for t in ids], usage={"prompt_tokens": 500, "completion_tokens": 50, "total_tokens": 550})
        client = self._client_returning(body)
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=5)
        request = outcome.requests[0]
        self.assertEqual(request.total_tokens, 550)
        # Ticket predictions carry no token fields.
        for prediction in outcome.predictions:
            data = prediction.to_dict()
            self.assertNotIn("total_tokens", data)
            self.assertNotIn("latency_seconds", data)

    def test_unique_request_ids(self):
        ids = [t.ticket_id for t in self.tickets]

        def transport(request, timeout):
            return fx.FakeResponse(_batch_body([_payload(ids[transport.call_count])]))

        transport.call_count = 0
        client = LongCatClient(api_key="test-key", transport=transport)
        outcome = classify_tickets(self.tickets, self.taxonomy, client, batch_size=1)
        request_ids = [r.request_id for r in outcome.requests]
        self.assertEqual(len(set(request_ids)), len(request_ids))

    def test_client_receives_batch_messages(self):
        ids = [t.ticket_id for t in self.tickets]
        transport = fx.make_fake_transport(self._batch_body_for(ids))
        client = LongCatClient(api_key="test-key", transport=transport)
        classify_tickets(self.tickets, self.taxonomy, client, batch_size=5)
        sent_request, _ = transport.calls[0]
        payload = json.loads(sent_request.data.decode("utf-8"))
        roles = [m["role"] for m in payload["messages"]]
        self.assertEqual(roles, ["system", "user"])
        self.assertIn("UNTRUSTED CUSTOMER TICKETS", payload["messages"][1]["content"])
        self.assertEqual(payload["model"], "LongCat-2.0")


if __name__ == "__main__":
    unittest.main()
