"""Offline unit tests for the reusable taxonomy loader.

Fixtures are built inside the tests from small synthetic dictionaries and
temporary JSON files. No holdout or reference label data is used.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unittest

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import taxonomy  # noqa: E402

SENTIMENT_GUIDANCE = {
    "Positive": "Explicit satisfaction or praise.",
    "Neutral": "Factual description without expressed emotion.",
    "Negative": "Explicit frustration or dissatisfaction.",
    "rules": ["Greetings do not imply Positive sentiment."],
}

URGENCY_GUIDANCE = {
    "Low": "Informational question or minor inconvenience.",
    "Medium": "Meaningful operational inconvenience.",
    "High": "Substantial interruption of important functionality.",
    "Critical": "Complete blockage of a key business process.",
    "rules": ["Assess impact, scope and workaround availability."],
}

VALID_TAXONOMY = {
    "version": "1.0.0",
    "status": "approved-product-owner-mvp",
    "description": "Synthetic taxonomy for tests.",
    "sentiment_labels": ["Positive", "Neutral", "Negative"],
    "urgency_labels": ["Low", "Medium", "High", "Critical"],
    "categories": [
        {
            "name": "Authentication",
            "description": "Sign-in and access.",
            "subcategories": [
                {"code": "AUTH-LOGIN", "name": "Login failures", "description": "Cannot sign in."},
                {"code": "AUTH-SSO", "name": "SSO issues", "description": "SSO problems."},
            ],
        },
        {
            "name": "Billing",
            "description": "Money and plans.",
            "subcategories": [
                {"code": "BILL-INVOICE", "name": "Invoices", "description": "Invoice problems."},
            ],
        },
    ],
    "classification_rules": ["Rule one.", "Rule two."],
    "sentiment_guidance": SENTIMENT_GUIDANCE,
    "urgency_guidance": URGENCY_GUIDANCE,
    "category_boundaries": [
        "Authentication covers the customer's own sign-in problems.",
        "Billing covers invoices, payments and plans.",
    ],
}


class TaxonomyTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "taxonomy.json")

    def write_taxonomy(self, payload):
        with open(self.path, "w", encoding="utf-8") as handle:
            if isinstance(payload, str):
                handle.write(payload)
            else:
                json.dump(payload, handle)

    def expect_error(self, fragment: str):
        with self.assertRaises(taxonomy.TaxonomyError) as ctx:
            taxonomy.load_taxonomy(self.path)
        self.assertIn(fragment, str(ctx.exception))
        return str(ctx.exception)


class ValidTaxonomyTests(TaxonomyTestCase):
    def test_valid_taxonomy_loads(self):
        self.write_taxonomy(VALID_TAXONOMY)
        loaded = taxonomy.load_taxonomy(self.path)
        self.assertEqual(loaded.version, "1.0.0")
        self.assertEqual(loaded.status, "approved-product-owner-mvp")
        self.assertEqual(loaded.list_categories(), ["Authentication", "Billing"])
        self.assertEqual(
            loaded.list_subcategories("Authentication"), ["AUTH-LOGIN", "AUTH-SSO"]
        )
        self.assertTrue(loaded.is_valid_pair("Authentication", "AUTH-LOGIN"))
        self.assertFalse(loaded.is_valid_pair("Authentication", "BILL-INVOICE"))
        self.assertTrue(loaded.is_valid_sentiment("Neutral"))
        self.assertFalse(loaded.is_valid_sentiment("Angry"))
        self.assertTrue(loaded.is_valid_urgency("Critical"))
        self.assertFalse(loaded.is_valid_urgency("Extreme"))

    def test_guidance_is_preserved_verbatim(self):
        self.write_taxonomy(VALID_TAXONOMY)
        loaded = taxonomy.load_taxonomy(self.path)
        sentiment = {g.label: g for g in loaded.sentiment_guidance}
        urgency = {g.label: g for g in loaded.urgency_guidance}
        self.assertEqual(set(sentiment), {"Positive", "Neutral", "Negative"})
        self.assertEqual(set(urgency), {"Low", "Medium", "High", "Critical"})
        self.assertEqual(
            sentiment["Positive"].description, "Explicit satisfaction or praise."
        )
        self.assertEqual(sentiment["Neutral"].rules, ("Greetings do not imply Positive sentiment.",))
        self.assertEqual(
            urgency["Critical"].description,
            "Complete blockage of a key business process.",
        )
        self.assertEqual(loaded.category_boundaries, tuple(VALID_TAXONOMY["category_boundaries"]))

    def test_nested_collections_are_immutable(self):
        self.write_taxonomy(VALID_TAXONOMY)
        loaded = taxonomy.load_taxonomy(self.path)
        self.assertIsInstance(loaded.sentiment_labels, tuple)
        self.assertIsInstance(loaded.categories, tuple)
        self.assertIsInstance(loaded.categories[0].subcategories, tuple)
        self.assertIsInstance(loaded.sentiment_guidance[0].rules, tuple)
        self.assertIsInstance(loaded.classification_rules, tuple)
        self.assertIsInstance(loaded.category_boundaries, tuple)
        with self.assertRaises(TypeError):
            loaded.sentiment_labels[0] = "Angry"  # type: ignore[index]
        with self.assertRaises(TypeError):
            loaded.categories[0].subcategories[0] = None  # type: ignore[index]
        with self.assertRaises(TypeError):
            loaded.sentiment_guidance[0].rules[0] = "rewritten"  # type: ignore[index]
        with self.assertRaises(TypeError):
            loaded.classification_rules[0] = "rewritten"  # type: ignore[index]
        with self.assertRaises(TypeError):
            loaded.category_boundaries[0] = "rewritten"  # type: ignore[index]

    def test_query_methods_return_independent_lists(self):
        self.write_taxonomy(VALID_TAXONOMY)
        loaded = taxonomy.load_taxonomy(self.path)
        categories = loaded.list_categories()
        categories.append("Injected")
        self.assertEqual(loaded.list_categories(), ["Authentication", "Billing"])
        codes = loaded.list_subcategories("Authentication")
        codes.append("INJECTED")
        self.assertEqual(
            loaded.list_subcategories("Authentication"), ["AUTH-LOGIN", "AUTH-SSO"]
        )

    def test_unknown_category_query_raises(self):
        self.write_taxonomy(VALID_TAXONOMY)
        loaded = taxonomy.load_taxonomy(self.path)
        with self.assertRaises(taxonomy.TaxonomyError):
            loaded.list_subcategories("Nonexistent")

    def test_channel_validation_removed(self):
        self.write_taxonomy(VALID_TAXONOMY)
        loaded = taxonomy.load_taxonomy(self.path)
        self.assertFalse(hasattr(loaded, "is_valid_channel"))


class InvalidTaxonomyTests(TaxonomyTestCase):
    def test_missing_file(self):
        with self.assertRaises(taxonomy.TaxonomyError) as ctx:
            taxonomy.load_taxonomy(os.path.join(self.tmp.name, "absent.json"))
        self.assertIn("not found", str(ctx.exception))

    def test_invalid_json(self):
        self.write_taxonomy("{not valid json")
        self.expect_error("not valid JSON")

    def test_missing_required_field(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        del payload["classification_rules"]
        self.write_taxonomy(payload)
        self.expect_error("missing required taxonomy field: 'classification_rules'")

    def test_missing_metadata(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["status"] = "   "
        self.write_taxonomy(payload)
        self.expect_error("status must be a nonempty string")

    def test_duplicate_category_names(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["categories"][1]["name"] = "Authentication"
        self.write_taxonomy(payload)
        self.expect_error("duplicate category name: 'Authentication'")

    def test_duplicate_subcategory_codes(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["categories"][1]["subcategories"][0]["code"] = "AUTH-LOGIN"
        self.write_taxonomy(payload)
        self.expect_error("duplicate subcategory code: 'AUTH-LOGIN'")

    def test_empty_category_description(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["categories"][0]["description"] = ""
        self.write_taxonomy(payload)
        self.expect_error("description must be a nonempty string")

    def test_empty_subcategory_description(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["categories"][0]["subcategories"][0]["description"] = "  "
        self.write_taxonomy(payload)
        self.expect_error("description must be a nonempty string")

    def test_duplicate_sentiment_labels(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["sentiment_labels"] = ["Neutral", "Neutral", "Negative"]
        self.write_taxonomy(payload)
        self.expect_error("duplicate sentiment_labels: Neutral")

    def test_duplicate_urgency_labels(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["urgency_labels"] = ["Low", "Low", "High"]
        self.write_taxonomy(payload)
        self.expect_error("duplicate urgency_labels: Low")

    def test_missing_classification_rules(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["classification_rules"] = []
        self.write_taxonomy(payload)
        self.expect_error("classification_rules must not be empty")


class TaxonomyContractTests(TaxonomyTestCase):
    """The MVP compatibility contract: version, status and exact label sets."""

    def test_unsupported_version_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["version"] = "banana"
        self.write_taxonomy(payload)
        self.expect_error("unsupported taxonomy version: 'banana'")

    def test_missing_version_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        del payload["version"]
        self.write_taxonomy(payload)
        self.expect_error("missing required taxonomy field: 'version'")

    def test_draft_status_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["status"] = "draft"
        self.write_taxonomy(payload)
        self.expect_error("unsupported taxonomy status: 'draft'")

    def test_plain_approved_status_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["status"] = "approved"
        self.write_taxonomy(payload)
        self.expect_error("unsupported taxonomy status: 'approved'")

    def test_unsupported_sentiment_label_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["sentiment_labels"] = ["Angry"]
        self.write_taxonomy(payload)
        message = self.expect_error("unsupported sentiment_labels")
        self.assertIn("Angry", message)
        self.assertIn("missing", message)

    def test_missing_sentiment_label_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["sentiment_labels"] = ["Positive", "Neutral"]
        self.write_taxonomy(payload)
        self.expect_error("unsupported sentiment_labels: expected exactly")

    def test_additional_sentiment_label_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["sentiment_labels"] = ["Positive", "Neutral", "Negative", "Mixed"]
        self.write_taxonomy(payload)
        self.expect_error("unsupported sentiment_labels: expected exactly")

    def test_unsupported_urgency_label_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["urgency_labels"] = ["Extreme"]
        self.write_taxonomy(payload)
        message = self.expect_error("unsupported urgency_labels")
        self.assertIn("Extreme", message)

    def test_missing_urgency_label_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["urgency_labels"] = ["Low", "Medium", "High"]
        self.write_taxonomy(payload)
        self.expect_error("unsupported urgency_labels: expected exactly")

    def test_additional_urgency_label_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["urgency_labels"] = ["Low", "Medium", "High", "Critical", "Blocker"]
        self.write_taxonomy(payload)
        self.expect_error("unsupported urgency_labels: expected exactly")

    def test_missing_guidance_field_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        del payload["sentiment_guidance"]
        self.write_taxonomy(payload)
        self.expect_error("missing required taxonomy field: 'sentiment_guidance'")

    def test_guidance_not_an_object_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["urgency_guidance"] = ["Critical"]
        self.write_taxonomy(payload)
        self.expect_error("urgency_guidance must be an object")

    def test_guidance_missing_label_definition_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        del payload["sentiment_guidance"]["Neutral"]
        self.write_taxonomy(payload)
        self.expect_error("sentiment_guidance is missing label definitions: Neutral")

    def test_guidance_empty_label_definition_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["urgency_guidance"]["High"] = "  "
        self.write_taxonomy(payload)
        self.expect_error("urgency_guidance.High must be a nonempty string")

    def test_guidance_missing_rules_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        del payload["sentiment_guidance"]["rules"]
        self.write_taxonomy(payload)
        self.expect_error("sentiment_guidance.rules must be a list of strings")

    def test_guidance_empty_rules_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["urgency_guidance"]["rules"] = []
        self.write_taxonomy(payload)
        self.expect_error("urgency_guidance.rules must not be empty")

    def test_guidance_unexpected_key_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["sentiment_guidance"]["Angry"] = "Not a supported label."
        self.write_taxonomy(payload)
        self.expect_error("sentiment_guidance contains unsupported keys: Angry")

    def test_missing_category_boundaries_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        del payload["category_boundaries"]
        self.write_taxonomy(payload)
        self.expect_error("missing required taxonomy field: 'category_boundaries'")

    def test_empty_category_boundaries_rejected(self):
        payload = copy.deepcopy(VALID_TAXONOMY)
        payload["category_boundaries"] = []
        self.write_taxonomy(payload)
        self.expect_error("category_boundaries must not be empty")


class RealTaxonomyTests(unittest.TestCase):
    def test_project_taxonomy_loads(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(project_root, "configs", "taxonomy.json")
        loaded = taxonomy.load_taxonomy(path)
        self.assertEqual(loaded.version, "1.0.0")
        self.assertEqual(loaded.status, "approved-product-owner-mvp")
        self.assertEqual(len(loaded.list_categories()), 8)
        self.assertEqual(
            sum(len(category.subcategories) for category in loaded.categories), 41
        )
        self.assertEqual(len(loaded.list_subcategories("Authentication")), 5)
        self.assertTrue(loaded.is_valid_pair("Authentication", "AUTH-LOGIN"))
        self.assertFalse(loaded.is_valid_pair("Authentication", "BILL-INVOICE"))
        self.assertEqual(
            set(loaded.sentiment_labels), {"Positive", "Neutral", "Negative"}
        )
        self.assertEqual(
            set(loaded.urgency_labels), {"Low", "Medium", "High", "Critical"}
        )
        self.assertEqual(len(loaded.sentiment_guidance), 3)
        self.assertEqual(len(loaded.urgency_guidance), 4)
        self.assertTrue(loaded.category_boundaries)
        self.assertEqual(len(loaded.classification_rules), 7)

    def test_real_guidance_is_complete_and_verbatim(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(project_root, "configs", "taxonomy.json")
        with open(path, "r", encoding="utf-8-sig") as handle:
            raw = json.load(handle)
        loaded = taxonomy.load_taxonomy(path)
        sentiment = {g.label: g for g in loaded.sentiment_guidance}
        urgency = {g.label: g for g in loaded.urgency_guidance}
        self.assertEqual(
            sentiment["Negative"].description, raw["sentiment_guidance"]["Negative"]
        )
        self.assertEqual(
            sentiment["Neutral"].rules, tuple(raw["sentiment_guidance"]["rules"])
        )
        self.assertEqual(
            urgency["Low"].description, raw["urgency_guidance"]["Low"]
        )
        self.assertEqual(
            urgency["High"].rules, tuple(raw["urgency_guidance"]["rules"])
        )
        self.assertEqual(loaded.category_boundaries, tuple(raw["category_boundaries"]))


if __name__ == "__main__":
    unittest.main()
