"""Offline tests for the evaluation harness.

Standard library only. No network, no credentials, no holdout data.

Covers: perfect/incorrect predictions, known Macro F1 examples, confusion
matrices, missing and failed predictions, duplicate IDs, unexpected IDs,
configuration inconsistencies, absent telemetry, P95, empty/invalid input,
evidence integrity and reproduction of the actual development baseline.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from evaluation import (  # noqa: E402
    BASELINE_PREDICTIONS_SHA256,
    EvaluationDataError,
    evaluate_files,
    evaluate_predictions,
    validate_output_path,
    verify_baseline_integrity,
    write_report,
)
from evaluation.evaluator import (  # noqa: E402
    is_valid_latency,
    is_valid_token_count,
)
from evaluation.loader import (  # noqa: E402
    validate_record_configuration,
)
from evaluation.metrics import (  # noqa: E402
    FAILED_LABEL,
    MISSING_LABEL,
    accuracy_score,
    build_confusion_matrix,
    classification_field_metrics,
    latency_statistics,
    macro_f1,
    median,
    nearest_rank_percentile,
    normalize_prediction,
    per_class_metrics,
    token_statistics,
)

import classification_fixtures as fx  # noqa: E402

BASELINE_PREDICTIONS = os.path.join(
    REPO_ROOT, "evals", "results", "dev_baseline_v1_0_0_predictions.json"
)
BASELINE_REFERENCE = os.path.join(REPO_ROOT, "evals", "dev_labels.csv")
BASELINE_DATASET = os.path.join(REPO_ROOT, "evals", "dev_tickets.csv")
BASELINE_TAXONOMY = os.path.join(REPO_ROOT, "configs", "taxonomy.json")
BASELINE_CLIENT = os.path.join(REPO_ROOT, "src", "classification", "longcat_client.py")

CLASSIFICATION_FIELDS = ("category", "subcategory", "sentiment", "urgency")


def make_reference(ticket_ids, field_values):
    """Build a reference dict from per-field value lists."""
    return {
        ticket_id: dict(zip(CLASSIFICATION_FIELDS, values))
        for ticket_id, values in zip(ticket_ids, field_values)
    }


def make_record(ticket_id, result, status="success", metadata=None, **config):
    record = {
        "experiment_id": ticket_id,
        "ticket_id": ticket_id,
        "requested_model": config.get("requested_model", "LongCat-2.0"),
        "prompt_version": config.get("prompt_version", "1.0.0"),
        "taxonomy_version": config.get("taxonomy_version", "1.0.0"),
        "git_commit": config.get("git_commit", "5152da1"),
        "batch_size": config.get("batch_size", 1),
        "max_tokens": config.get("max_tokens", 1024),
        "mocked": False,
        "status": status,
        "result": result,
        "metadata": metadata
        if metadata is not None
        else {
            "model": "LongCat-2.0",
            "prompt_version": "1.0.0",
            "taxonomy_version": "1.0.0",
            "latency_seconds": 4.0,
            "prompt_tokens": 3000,
            "completion_tokens": 100,
            "total_tokens": 3100,
        },
    }
    return record


def make_result(ticket_id, category="Billing", subcategory="BILL-INVOICE",
                sentiment="Neutral", urgency="Medium"):
    return {
        "ticket_id": ticket_id,
        "category": category,
        "subcategory": subcategory,
        "sentiment": sentiment,
        "urgency": urgency,
        "summary": "Summary text.",
        "problem": "Problem text.",
        "secondary_issues": [],
        "needs_human_review": False,
        "review_reason": None,
    }


def make_bundle(records, experiment="test", git_commit="abc123"):
    return {
        "schema_version": "1.0.0",
        "experiment": experiment,
        "git_commit": git_commit,
        "dataset_sha256": "d" * 64,
        "reference_labels_sha256": "r" * 64,
        "taxonomy_sha256": "t" * 64,
        "client_sha256": "c" * 64,
        "records": records,
    }


class MetricUnitTest(unittest.TestCase):
    def test_accuracy_score(self):
        self.assertEqual(accuracy_score(3, 4), 0.75)
        self.assertEqual(accuracy_score(0, 0), 0.0)

    def test_median_odd_and_even(self):
        self.assertEqual(median([1.0, 2.0, 3.0]), 2.0)
        self.assertEqual(median([1.0, 2.0, 3.0, 4.0]), 2.5)
        self.assertIsNone(median([]))

    def test_nearest_rank_percentile(self):
        values = [float(i) for i in range(1, 101)]
        self.assertEqual(nearest_rank_percentile(values, 95), 95.0)
        self.assertEqual(nearest_rank_percentile([1.0, 2.0, 3.0, 4.0], 50), 2.0)
        self.assertIsNone(nearest_rank_percentile([], 95))
        with self.assertRaises(ValueError):
            nearest_rank_percentile([1.0], 101)

    def test_confusion_matrix_shape_and_counts(self):
        matrix = build_confusion_matrix(
            ["A", "A", "B"], ["A", "B", "B"], ["A", "B"], ["A", "B"]
        )
        self.assertEqual(matrix["row_labels"], ["A", "B"])
        self.assertEqual(matrix["column_labels"], ["A", "B"])
        self.assertEqual(matrix["counts"], [[1, 1], [0, 1]])

    def test_confusion_matrix_keeps_missing_visible(self):
        matrix = build_confusion_matrix(
            ["A", "A"], ["A", MISSING_LABEL], ["A"], ["A", MISSING_LABEL]
        )
        self.assertEqual(matrix["counts"], [[1, 1]])

    def test_known_macro_f1_example(self):
        # Reference: A A B B, predicted A B B B.
        # A: tp=1, support=2, predicted=1 -> p=1.0, r=0.5, f1=0.6667
        # B: tp=2, support=2, predicted=3 -> p=0.6667, r=1.0, f1=0.8
        # macro = (0.6667 + 0.8) / 2 = 0.7333
        result = classification_field_metrics(
            ["A", "A", "B", "B"], ["A", "B", "B", "B"]
        )
        self.assertAlmostEqual(result["accuracy"], 0.75)
        self.assertAlmostEqual(result["macro_f1"], 0.7333333333333334)
        self.assertAlmostEqual(result["per_class"][0]["precision"], 1.0)
        self.assertAlmostEqual(result["per_class"][0]["recall"], 0.5)

    def test_perfect_macro_f1_is_one(self):
        result = classification_field_metrics(
            ["A", "B", "C"], ["A", "B", "C"]
        )
        self.assertEqual(result["macro_f1"], 1.0)
        self.assertEqual(result["accuracy"], 1.0)

    def test_missing_prediction_counts_as_incorrect(self):
        result = classification_field_metrics(
            ["A", "A", "A"], [MISSING_LABEL, "A", "A"]
        )
        self.assertAlmostEqual(result["accuracy"], 2 / 3)
        self.assertEqual(result["correct"], 2)
        self.assertEqual(result["total"], 3)

    def test_failed_prediction_counts_as_incorrect(self):
        result = classification_field_metrics(
            ["A", "A"], [FAILED_LABEL, "A"]
        )
        self.assertAlmostEqual(result["accuracy"], 0.5)

    def test_absent_predicted_class_does_not_enter_union(self):
        result = classification_field_metrics(["A", "A"], ["A", "A"])
        labels = [row["label"] for row in result["per_class"]]
        self.assertEqual(labels, ["A"])
        self.assertEqual(result["macro_f1"], 1.0)

    def test_reference_supported_macro_f1(self):
        result = classification_field_metrics(["A", "A", "B"], ["A", "A", "A"])
        # A: tp=2, support=2, predicted=3 -> p=2/3, r=1.0, f1=0.8
        # B: tp=0, support=1, predicted=0 -> p=0, r=0, f1=0
        self.assertAlmostEqual(result["macro_f1_reference_supported"], 0.4)
        self.assertAlmostEqual(result["macro_f1_union"], 0.4)

    def test_latency_statistics(self):
        stats = latency_statistics([1.0, 2.0, 3.0, 4.0])
        self.assertEqual(stats["count"], 4)
        self.assertEqual(stats["sum"], 10.0)
        self.assertEqual(stats["mean"], 2.5)
        self.assertEqual(stats["median"], 2.5)
        self.assertEqual(stats["min"], 1.0)
        self.assertEqual(stats["max"], 4.0)
        self.assertEqual(stats["p95"], 4.0)

    def test_empty_latency_is_none_not_zero(self):
        stats = latency_statistics([])
        self.assertEqual(stats["count"], 0)
        self.assertIsNone(stats["sum"])
        self.assertIsNone(stats["mean"])
        self.assertIsNone(stats["p95"])

    def test_token_statistics(self):
        stats = token_statistics([10, 20, 30])
        self.assertEqual(stats["sum"], 60)
        self.assertEqual(stats["mean"], 20.0)
        self.assertEqual(stats["median"], 20.0)
        self.assertEqual(stats["min"], 10)
        self.assertEqual(stats["max"], 30)

    def test_empty_token_statistics(self):
        stats = token_statistics([])
        self.assertEqual(stats["count"], 0)
        self.assertIsNone(stats["sum"])


class EvaluatorBehaviourTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    def test_perfect_predictions(self):
        reference = make_reference(
            ["T1", "T2"],
            [
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
            ],
        )
        records = [
            make_record("T1", make_result("T1")),
            make_record("T2", make_result("T2")),
        ]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertEqual(report["counts"]["total_expected"], 2)
        self.assertEqual(report["counts"]["successful_predictions"], 2)
        self.assertEqual(report["counts"]["failed_predictions"], 0)
        self.assertEqual(report["counts"]["missing_predictions"], 0)
        self.assertEqual(report["quality"]["category"]["accuracy"], 1.0)
        self.assertEqual(report["quality"]["exact_match"]["accuracy"], 1.0)
        self.assertEqual(report["quality"]["overall_label_accuracy"]["accuracy"], 1.0)

    def test_incorrect_predictions_counted(self):
        reference = make_reference(
            ["T1", "T2"],
            [
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
                ("Billing", "BILL-INVOICE", "Negative", "Medium"),
            ],
        )
        records = [
            make_record("T1", make_result("T1")),
            make_record("T2", make_result("T2", sentiment="Neutral")),
        ]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertEqual(report["quality"]["sentiment"]["correct"], 1)
        self.assertEqual(report["quality"]["sentiment"]["total"], 2)
        self.assertEqual(len(report["mismatches"]), 1)
        self.assertEqual(report["mismatches"][0]["ticket_id"], "T2")

    def test_missing_predictions_are_incorrect_and_reported(self):
        reference = make_reference(
            ["T1", "T2"],
            [
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
            ],
        )
        records = [make_record("T1", make_result("T1"))]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertEqual(report["counts"]["missing_predictions"], 1)
        self.assertEqual(report["counts"]["successful_predictions"], 1)
        self.assertEqual(report["quality"]["category"]["correct"], 1)
        self.assertEqual(report["quality"]["category"]["total"], 2)
        mismatch = report["mismatches"][0]
        self.assertEqual(mismatch["ticket_id"], "T2")
        self.assertEqual(mismatch["prediction_status"], "missing")

    def test_failed_predictions_are_incorrect_and_reported(self):
        reference = make_reference(
            ["T1", "T2"],
            [
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
            ],
        )
        records = [
            make_record("T1", make_result("T1")),
            make_record("T2", None, status="error"),
        ]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertEqual(report["counts"]["failed_predictions"], 1)
        self.assertEqual(report["counts"]["successful_predictions"], 1)
        self.assertEqual(report["quality"]["category"]["correct"], 1)
        mismatch = report["mismatches"][0]
        self.assertEqual(mismatch["prediction_status"], "failed")

    def test_structurally_invalid_prediction_is_failed(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        bad = make_result("T1")
        bad["category"] = "Not A Category"
        records = [make_record("T1", bad)]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertEqual(report["counts"]["successful_predictions"], 0)
        self.assertEqual(report["counts"]["failed_predictions"], 1)
        self.assertEqual(report["structural_validity"]["valid"], 0)

    def test_duplicate_ids_rejected(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        records = [
            make_record("T1", make_result("T1")),
            make_record("T1", make_result("T1")),
        ]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle(records), reference, self.taxonomy)

    def test_unexpected_ids_rejected(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        records = [make_record("T1", make_result("T1")), make_record("T9", make_result("T9"))]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle(records), reference, self.taxonomy)

    def test_configuration_inconsistency_rejected(self):
        reference = make_reference(
            ["T1", "T2"],
            [
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
            ],
        )
        records = [
            make_record("T1", make_result("T1"), batch_size=1),
            make_record("T2", make_result("T2"), batch_size=5),
        ]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle(records), reference, self.taxonomy)

    def test_mocked_record_rejected(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        record = make_record("T1", make_result("T1"))
        record["mocked"] = True
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([record]), reference, self.taxonomy)

    def test_absent_telemetry_stays_missing(self):
        reference = make_reference(
            ["T1", "T2"],
            [
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
            ],
        )
        metadata_without_latency = {
            "model": "LongCat-2.0",
            "prompt_version": "1.0.0",
            "taxonomy_version": "1.0.0",
            "prompt_tokens": 100,
            "completion_tokens": 10,
            "total_tokens": 110,
        }
        records = [
            make_record("T1", make_result("T1")),
            make_record("T2", make_result("T2"), metadata=metadata_without_latency),
        ]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertEqual(report["latency_seconds"]["count"], 1)
        self.assertEqual(report["latency_seconds"]["sum"], 4.0)
        self.assertEqual(report["tokens"]["input"]["count"], 2)
        coverage = report["metadata_coverage"]["metadata"]["latency_seconds"]
        self.assertEqual(coverage["valid"], 1)
        self.assertEqual(coverage["absent"], 1)
        self.assertEqual(coverage["total"], 2)
        self.assertAlmostEqual(coverage["valid_rate"], 0.5)

    def test_empty_input(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        report = evaluate_predictions(make_bundle([]), reference, self.taxonomy)
        self.assertEqual(report["counts"]["total_expected"], 1)
        self.assertEqual(report["counts"]["missing_predictions"], 1)
        self.assertEqual(report["quality"]["category"]["accuracy"], 0.0)

    def test_monetary_cost_is_unknown(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        report = evaluate_predictions(
            make_bundle([make_record("T1", make_result("T1"))]), reference, self.taxonomy
        )
        self.assertIsNone(report["monetary_cost"]["value"])
        self.assertEqual(report["monetary_cost"]["status"], "unknown")

    def test_human_review_flag_counted(self):
        reference = make_reference(
            ["T1", "T2"],
            [
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
            ],
        )
        flagged = make_result("T1", sentiment="Negative")
        flagged["needs_human_review"] = True
        flagged["review_reason"] = "ambiguous"
        records = [
            make_record("T1", flagged),
            make_record("T2", make_result("T2")),
        ]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertEqual(report["human_review"]["flags"], 1)
        self.assertAlmostEqual(report["human_review"]["rate"], 0.5)


class HardeningRegressionTests(unittest.TestCase):
    """Regression tests for the Sprint 4.3.1 targeted fixes."""

    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    # --- 1. output path protection -----------------------------------------
    def test_output_path_equal_to_input_rejected(self):
        with self.assertRaises(EvaluationDataError):
            validate_output_path("predictions.json", ["predictions.json"])

    def test_output_path_relative_alias_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_path = os.path.join(tmp, "in.json")
            open(input_path, "w").close()
            alias = os.path.join(tmp, ".", "in.json")
            with self.assertRaises(EvaluationDataError):
                validate_output_path(alias, [input_path])

    def test_output_path_symlink_to_input_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_path = os.path.join(tmp, "in.json")
            open(input_path, "w").close()
            link = os.path.join(tmp, "link.json")
            os.symlink(input_path, link)
            with self.assertRaises(EvaluationDataError):
                validate_output_path(link, [input_path])

    def test_output_path_hardlink_to_input_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_path = os.path.join(tmp, "in.json")
            open(input_path, "w").close()
            link = os.path.join(tmp, "hard.json")
            os.link(input_path, link)
            with self.assertRaises(EvaluationDataError):
                validate_output_path(link, [input_path])

    def test_safe_output_path_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_path = os.path.join(tmp, "in.json")
            open(input_path, "w").close()
            out = os.path.join(tmp, "out.json")
            validate_output_path(out, [input_path])  # must not raise

    def test_empty_output_path_rejected(self):
        with self.assertRaises(EvaluationDataError):
            validate_output_path("", ["x"])

    # --- 2. telemetry validation -------------------------------------------
    def test_valid_latency_forms(self):
        self.assertTrue(is_valid_latency(0))
        self.assertTrue(is_valid_latency(1.5))
        self.assertTrue(is_valid_latency(3))

    def test_invalid_latency_forms(self):
        for value in (True, False, -1.0, float("nan"), float("inf"), -float("inf"), "4.0", None):
            self.assertFalse(is_valid_latency(value), value)

    def test_valid_token_counts(self):
        self.assertTrue(is_valid_token_count(0))
        self.assertTrue(is_valid_token_count(100))

    def test_invalid_token_counts(self):
        for value in (True, False, -1, 1.5, "100", None):
            self.assertFalse(is_valid_token_count(value), value)

    def test_invalid_latency_excluded_from_stats_and_coverage(self):
        reference = make_reference(
            ["T1", "T2", "T3"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")] * 3,
        )
        bad = {"latency_seconds": float("nan"), "prompt_tokens": 100,
               "completion_tokens": 10, "total_tokens": 110}
        records = [
            make_record("T1", make_result("T1")),
            make_record("T2", make_result("T2"), metadata=bad),
            make_record("T3", make_result("T3")),
        ]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertEqual(report["latency_seconds"]["count"], 2)
        coverage = report["metadata_coverage"]["metadata"]["latency_seconds"]
        self.assertEqual(coverage["valid"], 2)
        self.assertEqual(coverage["invalid"], 1)
        self.assertEqual(coverage["absent"], 0)

    def test_invalid_token_excluded_from_stats_and_coverage(self):
        reference = make_reference(
            ["T1", "T2"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")] * 2,
        )
        bad = {"latency_seconds": 2.0, "prompt_tokens": -5,
               "completion_tokens": 10, "total_tokens": 110}
        records = [
            make_record("T1", make_result("T1")),
            make_record("T2", make_result("T2"), metadata=bad),
        ]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertEqual(report["tokens"]["input"]["count"], 1)
        self.assertEqual(report["tokens"]["input"]["sum"], 3000)
        coverage = report["metadata_coverage"]["metadata"]["prompt_tokens"]
        self.assertEqual(coverage["valid"], 1)
        self.assertEqual(coverage["invalid"], 1)

    def test_boolean_token_excluded(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        bad = {"latency_seconds": 2.0, "prompt_tokens": True,
               "completion_tokens": 10, "total_tokens": 110}
        records = [make_record("T1", make_result("T1"), metadata=bad)]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertEqual(report["tokens"]["input"]["count"], 0)
        coverage = report["metadata_coverage"]["metadata"]["prompt_tokens"]
        self.assertEqual(coverage["invalid"], 1)

    def test_report_is_valid_json_without_nan_or_infinity(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        records = [make_record("T1", make_result("T1"))]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        text = json.dumps(report, allow_nan=False)  # raises on NaN/Infinity
        self.assertIsInstance(json.loads(text), dict)

    # --- 3. batch accounting ----------------------------------------------
    def test_batch_size_greater_than_one_rejected(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        records = [make_record("T1", make_result("T1"), batch_size=5)]
        with self.assertRaises(EvaluationDataError) as ctx:
            evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertIn("batch", str(ctx.exception).lower())
        self.assertIn("4.4", str(ctx.exception))

    def test_batch_size_one_accepted(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        records = [make_record("T1", make_result("T1"), batch_size=1)]
        report = evaluate_predictions(make_bundle(records), reference, self.taxonomy)
        self.assertEqual(report["counts"]["successful_predictions"], 1)

    # --- 4. reference and input validation --------------------------------
    def test_empty_reference_ticket_id_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "labels.csv")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "ticket_id,category,subcategory,sentiment,urgency\r\n"
                    ",Billing,BILL-INVOICE,Neutral,Medium\r\n"
                )
            from evaluation.loader import read_reference_labels

            with self.assertRaises(EvaluationDataError):
                read_reference_labels(path)

    def test_whitespace_reference_ticket_id_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "labels.csv")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "ticket_id,category,subcategory,sentiment,urgency\r\n"
                    "   ,Billing,BILL-INVOICE,Neutral,Medium\r\n"
                )
            from evaluation.loader import read_reference_labels

            with self.assertRaises(EvaluationDataError):
                read_reference_labels(path)

    def test_empty_reference_label_field_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "labels.csv")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "ticket_id,category,subcategory,sentiment,urgency\r\n"
                    "T1,Billing,BILL-INVOICE,,Medium\r\n"
                )
            from evaluation.loader import read_reference_labels

            with self.assertRaises(EvaluationDataError):
                read_reference_labels(path)

    def test_reference_labels_validated_against_taxonomy(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "labels.csv")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "ticket_id,category,subcategory,sentiment,urgency\r\n"
                    "T1,Billing,AUTH-LOGIN,Neutral,Medium\r\n"
                )
            from evaluation.loader import read_reference_labels

            with self.assertRaises(EvaluationDataError):
                read_reference_labels(path, taxonomy=self.taxonomy)

    def test_invalid_reference_sentiment_rejected_against_taxonomy(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "labels.csv")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "ticket_id,category,subcategory,sentiment,urgency\r\n"
                    "T1,Billing,BILL-INVOICE,Furious,Medium\r\n"
                )
            from evaluation.loader import read_reference_labels

            with self.assertRaises(EvaluationDataError):
                read_reference_labels(path, taxonomy=self.taxonomy)

    def test_empty_reference_mapping_rejected(self):
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([]), {}, self.taxonomy)

    def test_explicit_mocked_false_required(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        record = make_record("T1", make_result("T1"))
        del record["mocked"]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([record]), reference, self.taxonomy)

    def test_mocked_true_rejected(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        record = make_record("T1", make_result("T1"))
        record["mocked"] = True
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([record]), reference, self.taxonomy)

    def test_missing_configuration_field_rejected(self):
        record = make_record("T1", make_result("T1"))
        del record["git_commit"]
        with self.assertRaises(EvaluationDataError):
            validate_record_configuration(record, 0)

    def test_consistent_absent_configuration_rejected(self):
        reference = make_reference(
            ["T1", "T2"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")] * 2,
        )
        record_a = make_record("T1", make_result("T1"))
        record_b = make_record("T2", make_result("T2"))
        del record_a["prompt_version"]
        del record_b["prompt_version"]
        # Both are missing the same field; each record is individually invalid.
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([record_a, record_b]), reference, self.taxonomy)

    def test_malformed_record_raises_controlled_error(self):
        reference = make_reference(
            ["T1"],
            [("Billing", "BILL-INVOICE", "Neutral", "Medium")],
        )
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle(["not-an-object"]), reference, self.taxonomy)

    # --- 5. confusion matrix completeness ---------------------------------
    def test_none_prediction_normalized_to_missing(self):
        result = classification_field_metrics(["A", "A"], ["A", None])
        matrix = result["confusion_matrix"]
        self.assertIn(MISSING_LABEL, matrix["column_labels"])
        # Row A total equals support (2): 1 correct + 1 missing.
        row = matrix["row_labels"].index("A")
        self.assertEqual(sum(matrix["counts"][row]), 2)

    def test_every_expected_ticket_contributes_one_entry(self):
        expected = ["A", "B", "A", "B", "A"]
        predicted = ["A", "B", "A", None, FAILED_LABEL]
        result = classification_field_metrics(expected, predicted)
        matrix = result["confusion_matrix"]
        total = sum(sum(row) for row in matrix["counts"])
        self.assertEqual(total, len(expected))

    def test_mismatched_lengths_rejected(self):
        with self.assertRaises(ValueError):
            classification_field_metrics(["A", "B"], ["A"])
        with self.assertRaises(ValueError):
            build_confusion_matrix(["A"], ["A", "B"], ["A"], ["A", "B"])

    def test_normalize_prediction_helper(self):
        self.assertEqual(normalize_prediction("A"), "A")
        self.assertEqual(normalize_prediction(None), MISSING_LABEL)


class BaselineReproductionTests(unittest.TestCase):
    """Reproduce the actual saved development baseline from real evidence."""

    @classmethod
    def setUpClass(cls):
        cls.report = evaluate_files(
            BASELINE_PREDICTIONS, BASELINE_REFERENCE, BASELINE_TAXONOMY
        )

    def test_counts(self):
        counts = self.report["counts"]
        self.assertEqual(counts["total_expected"], 30)
        self.assertEqual(counts["successful_predictions"], 30)
        self.assertEqual(counts["failed_predictions"], 0)
        self.assertEqual(counts["missing_predictions"], 0)

    def test_structural_validity(self):
        self.assertEqual(self.report["structural_validity"]["rate"], 1.0)

    def test_accuracies(self):
        quality = self.report["quality"]
        self.assertEqual(quality["category"]["correct"], 30)
        self.assertEqual(quality["subcategory"]["correct"], 30)
        self.assertEqual(quality["sentiment"]["correct"], 28)
        self.assertEqual(quality["urgency"]["correct"], 30)
        self.assertEqual(quality["overall_label_accuracy"]["correct"], 118)
        self.assertEqual(quality["overall_label_accuracy"]["total"], 120)
        self.assertAlmostEqual(
            quality["overall_label_accuracy"]["accuracy"], 118 / 120
        )
        self.assertEqual(quality["exact_match"]["correct"], 28)
        self.assertEqual(quality["exact_match"]["total"], 30)
        self.assertAlmostEqual(quality["exact_match"]["accuracy"], 28 / 30)

    def test_macro_f1(self):
        quality = self.report["quality"]
        self.assertAlmostEqual(quality["category"]["macro_f1"], 1.0)
        self.assertAlmostEqual(quality["subcategory"]["macro_f1"], 1.0)
        self.assertAlmostEqual(quality["sentiment"]["macro_f1"], 0.9416667, places=7)
        self.assertAlmostEqual(quality["urgency"]["macro_f1"], 1.0)
        self.assertAlmostEqual(quality["mean_task_macro_f1"], 0.9854167, places=7)

    def test_mismatches_are_the_two_sentiment_cases(self):
        mismatches = self.report["mismatches"]
        self.assertEqual(len(mismatches), 2)
        by_id = {m["ticket_id"]: m for m in mismatches}
        self.assertEqual(set(by_id), {"D0007", "D0017"})
        for mismatch in mismatches:
            self.assertEqual(mismatch["field"], "sentiment")
            self.assertEqual(mismatch["expected"], "Neutral")
            self.assertEqual(mismatch["predicted"], "Negative")

    def test_human_review_flags_zero(self):
        self.assertEqual(self.report["human_review"]["flags"], 0)
        self.assertEqual(self.report["human_review"]["rate"], 0.0)

    def test_tokens(self):
        self.assertEqual(self.report["tokens"]["input"]["sum"], 90094)
        self.assertEqual(self.report["tokens"]["output"]["sum"], 2879)
        self.assertEqual(self.report["tokens"]["total"]["sum"], 92973)
        self.assertAlmostEqual(self.report["tokens"]["total"]["mean"], 3099.1)

    def test_latency(self):
        latency = self.report["latency_seconds"]
        self.assertAlmostEqual(latency["sum"], 124.5271, places=4)
        self.assertAlmostEqual(latency["mean"], 4.1509, places=4)
        self.assertAlmostEqual(latency["median"], 3.8646, places=4)
        self.assertAlmostEqual(latency["p95"], 5.6550, places=4)
        self.assertAlmostEqual(latency["min"], 3.1738, places=4)
        self.assertAlmostEqual(latency["max"], 7.9605, places=4)

    def test_monetary_cost_unknown(self):
        self.assertIsNone(self.report["monetary_cost"]["value"])
        self.assertEqual(self.report["monetary_cost"]["status"], "unknown")

    def test_deterministic_reproduction(self):
        second = evaluate_files(BASELINE_PREDICTIONS, BASELINE_REFERENCE, BASELINE_TAXONOMY)
        self.assertEqual(self.report, second)


class EvidenceIntegrityTests(unittest.TestCase):
    def test_baseline_hash_matches_actual_file(self):
        from evaluation.loader import sha256_file

        self.assertEqual(sha256_file(BASELINE_PREDICTIONS), BASELINE_PREDICTIONS_SHA256)

    def test_verify_baseline_integrity_passes(self):
        verified = verify_baseline_integrity(
            BASELINE_PREDICTIONS,
            BASELINE_REFERENCE,
            dataset_path=BASELINE_DATASET,
            taxonomy_path=BASELINE_TAXONOMY,
            client_path=BASELINE_CLIENT,
            expected_predictions_sha256=BASELINE_PREDICTIONS_SHA256,
            expected_ticket_count=30,
        )
        self.assertEqual(
            verified["predictions_sha256"], BASELINE_PREDICTIONS_SHA256
        )
        self.assertEqual(len(verified), 5)

    def test_wrong_expected_hash_rejected(self):
        with self.assertRaises(EvaluationDataError):
            verify_baseline_integrity(
                BASELINE_PREDICTIONS,
                BASELINE_REFERENCE,
                expected_predictions_sha256="0" * 64,
            )

    def test_wrong_expected_ticket_count_rejected(self):
        with self.assertRaises(EvaluationDataError):
            verify_baseline_integrity(
                BASELINE_PREDICTIONS,
                BASELINE_REFERENCE,
                expected_predictions_sha256=BASELINE_PREDICTIONS_SHA256,
                expected_ticket_count=29,
            )

    def test_missing_prediction_file_rejected(self):
        with self.assertRaises(EvaluationDataError):
            verify_baseline_integrity(
                os.path.join(REPO_ROOT, "does_not_exist.json"),
                BASELINE_REFERENCE,
            )

    def test_dataset_hash_mismatch_rejected(self):
        with self.assertRaises(EvaluationDataError):
            verify_baseline_integrity(
                BASELINE_PREDICTIONS,
                BASELINE_REFERENCE,
                dataset_path=BASELINE_REFERENCE,  # wrong file
                expected_predictions_sha256=BASELINE_PREDICTIONS_SHA256,
                expected_ticket_count=30,
            )

    def test_duplicate_reference_ids_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "labels.csv")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "ticket_id,category,subcategory,sentiment,urgency\r\n"
                    "T1,Billing,BILL-INVOICE,Neutral,Medium\r\n"
                    "T1,Billing,BILL-INVOICE,Neutral,Medium\r\n"
                )
            from evaluation.loader import read_reference_labels

            with self.assertRaises(EvaluationDataError):
                read_reference_labels(path)

    def test_invalid_reference_header_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "labels.csv")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("ticket_id,category,subcategory,sentiment\r\n")
            from evaluation.loader import read_reference_labels

            with self.assertRaises(EvaluationDataError):
                read_reference_labels(path)


if __name__ == "__main__":
    unittest.main()
