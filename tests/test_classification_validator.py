"""Offline tests for strict classification response validation.

No network and no credentials are used. Every failure case must raise
ClassificationValidationError and must never produce a default classification.
"""

from __future__ import annotations

import json
import unittest

import classification_fixtures as fx

from classification.errors import ClassificationValidationError
from classification.validator import validate_classification_response


class ValidResponseTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    def test_valid_response_returns_typed_result(self):
        result = validate_classification_response(
            fx.make_payload_text("SYN-0001"), "SYN-0001", self.taxonomy
        )
        self.assertEqual(result.ticket_id, "SYN-0001")
        self.assertEqual(result.category, "Product Functionality")
        self.assertEqual(result.subcategory, "FUNC-WORKFLOW")
        self.assertEqual(result.sentiment, "Neutral")
        self.assertEqual(result.urgency, "High")
        self.assertEqual(result.secondary_issues, ())
        self.assertFalse(result.needs_human_review)
        self.assertIsNone(result.review_reason)

    def test_secondary_issues_are_preserved_as_tuple(self):
        payload = fx.make_valid_payload()
        payload["secondary_issues"] = ["Also cannot filter by date"]
        result = validate_classification_response(
            json.dumps(payload), "SYN-0001", self.taxonomy
        )
        self.assertEqual(result.secondary_issues, ("Also cannot filter by date",))

    def test_human_review_with_reason_is_accepted(self):
        payload = fx.make_valid_payload()
        payload["needs_human_review"] = True
        payload["review_reason"] = "Message does not state which plan is affected."
        result = validate_classification_response(
            json.dumps(payload), "SYN-0001", self.taxonomy
        )
        self.assertTrue(result.needs_human_review)
        self.assertEqual(
            result.review_reason, "Message does not state which plan is affected."
        )


class InvalidJsonTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    def assert_rejected(self, text, fragment):
        with self.assertRaises(ClassificationValidationError) as ctx:
            validate_classification_response(text, "SYN-0001", self.taxonomy)
        self.assertIn(fragment, str(ctx.exception))

    def test_invalid_json_rejected(self):
        self.assert_rejected("this is not json", "not valid JSON")

    def test_empty_response_rejected(self):
        self.assert_rejected("   ", "empty")

    def test_non_object_json_rejected(self):
        self.assert_rejected(json.dumps([1, 2, 3]), "not a JSON object")

    def test_duplicate_keys_rejected(self):
        text = (
            '{"ticket_id": "SYN-0001", "ticket_id": "SYN-0001", '
            '"category": "Other", "subcategory": "OTHER-GENERAL", '
            '"sentiment": "Neutral", "urgency": "Low", '
            '"summary": "s", "problem": "p", "secondary_issues": [], '
            '"needs_human_review": false, "review_reason": null}'
        )
        self.assert_rejected(text, "duplicate JSON key")
        # The echoed key name must not appear.
        with self.assertRaises(ClassificationValidationError) as ctx:
            validate_classification_response(text, "SYN-0001", self.taxonomy)
        self.assertNotIn("ticket_id", str(ctx.exception))


class FieldContractTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    def assert_rejected(self, payload, fragment):
        with self.assertRaises(ClassificationValidationError) as ctx:
            validate_classification_response(
                json.dumps(payload), "SYN-0001", self.taxonomy
            )
        self.assertIn(fragment, str(ctx.exception))

    def test_missing_required_field_rejected(self):
        payload = fx.make_valid_payload()
        del payload["summary"]
        self.assert_rejected(payload, "missing required fields: summary")

    def test_unexpected_field_rejected(self):
        payload = fx.make_valid_payload()
        payload["confidence"] = 0.97
        self.assert_rejected(payload, "unexpected fields")

    def test_empty_required_text_rejected(self):
        payload = fx.make_valid_payload()
        payload["summary"] = "   "
        self.assert_rejected(payload, "must not be empty")

    def test_non_string_field_rejected(self):
        payload = fx.make_valid_payload()
        payload["category"] = 5
        self.assert_rejected(payload, "must be a string")

    def test_secondary_issues_wrong_type_rejected(self):
        payload = fx.make_valid_payload()
        payload["secondary_issues"] = "also broken"
        self.assert_rejected(payload, "secondary_issues")

    def test_secondary_issues_non_string_item_rejected(self):
        payload = fx.make_valid_payload()
        payload["secondary_issues"] = [1]
        self.assert_rejected(payload, "must be a string")

    def test_secondary_issues_empty_item_rejected(self):
        payload = fx.make_valid_payload()
        payload["secondary_issues"] = ["  "]
        self.assert_rejected(payload, "must not be empty")

    def test_needs_human_review_wrong_type_rejected(self):
        payload = fx.make_valid_payload()
        payload["needs_human_review"] = "false"
        self.assert_rejected(payload, "needs_human_review")


class TaxonomyValueTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    def assert_rejected(self, payload, fragment):
        with self.assertRaises(ClassificationValidationError) as ctx:
            validate_classification_response(
                json.dumps(payload), "SYN-0001", self.taxonomy
            )
        self.assertIn(fragment, str(ctx.exception))

    def test_incorrect_ticket_id_rejected(self):
        payload = fx.make_valid_payload()
        payload["ticket_id"] = "OTHER-9999"
        self.assert_rejected(payload, "ticket_id")

    def test_unknown_category_rejected(self):
        payload = fx.make_valid_payload()
        payload["category"] = "Marketing"
        self.assert_rejected(payload, "not an approved taxonomy category")

    def test_unknown_subcategory_rejected(self):
        payload = fx.make_valid_payload()
        payload["subcategory"] = "FUNC-NOPE"
        self.assert_rejected(payload, "does not belong to the given category")

    def test_subcategory_from_other_category_rejected(self):
        payload = fx.make_valid_payload()
        payload["subcategory"] = "AUTH-LOGIN"
        self.assert_rejected(payload, "does not belong to the given category")

    def test_invalid_sentiment_rejected(self):
        payload = fx.make_valid_payload()
        payload["sentiment"] = "Angry"
        self.assert_rejected(payload, "not an approved sentiment label")

    def test_invalid_urgency_rejected(self):
        payload = fx.make_valid_payload()
        payload["urgency"] = "Severe"
        self.assert_rejected(payload, "not an approved urgency label")


class HumanReviewConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    def assert_rejected(self, payload, fragment):
        with self.assertRaises(ClassificationValidationError) as ctx:
            validate_classification_response(
                json.dumps(payload), "SYN-0001", self.taxonomy
            )
        self.assertIn(fragment, str(ctx.exception))

    def test_review_true_without_reason_rejected(self):
        payload = fx.make_valid_payload()
        payload["needs_human_review"] = True
        payload["review_reason"] = None
        self.assert_rejected(payload, "review_reason")

    def test_review_true_with_blank_reason_rejected(self):
        payload = fx.make_valid_payload()
        payload["needs_human_review"] = True
        payload["review_reason"] = "   "
        self.assert_rejected(payload, "review_reason")

    def test_review_false_with_reason_rejected(self):
        payload = fx.make_valid_payload()
        payload["needs_human_review"] = False
        payload["review_reason"] = "not needed"
        self.assert_rejected(payload, "review_reason")

    def test_failed_validation_is_never_a_default_classification(self):
        payload = fx.make_valid_payload()
        payload["category"] = "Unknown"
        with self.assertRaises(ClassificationValidationError):
            validate_classification_response(
                json.dumps(payload), "SYN-0001", self.taxonomy
            )


class TruncationTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    def test_unterminated_json_rejected(self):
        truncated = '{"ticket_id": "SYN-0001", "category": "Other"'
        with self.assertRaises(ClassificationValidationError) as ctx:
            validate_classification_response(
                truncated, "SYN-0001", self.taxonomy
            )
        self.assertIn("not valid JSON", str(ctx.exception))

    def test_json_cut_mid_string_rejected(self):
        payload = fx.make_valid_payload()
        text = json.dumps(payload)[: len(json.dumps(payload)) - 20]
        with self.assertRaises(ClassificationValidationError):
            validate_classification_response(text, "SYN-0001", self.taxonomy)


if __name__ == "__main__":
    unittest.main()
