"""Offline tests for request-level evaluation evidence.

Standard library only. No network, no credentials, no holdout data.

Covers: request-level format detection, request telemetry accounting,
prediction-to-request links, duplicate request IDs, missing telemetry,
critical urgency recall, tokens-per-ticket, amortized latency, backward
compatibility with the frozen legacy baseline, and the reproduction of the
committed baseline metrics.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from evaluation import EvaluationDataError, evaluate_files, evaluate_predictions  # noqa: E402
from evaluation.request_format import detect_format  # noqa: E402
import classification_fixtures as fx  # noqa: E402

BASELINE_PREDICTIONS = os.path.join(
    REPO_ROOT, "evals", "results", "dev_baseline_v1_0_0_predictions.json"
)
BASELINE_REFERENCE = os.path.join(REPO_ROOT, "evals", "dev_labels.csv")
BASELINE_TAXONOMY = os.path.join(REPO_ROOT, "configs", "taxonomy.json")

CLASSIFICATION_FIELDS = ("category", "subcategory", "sentiment", "urgency")


def make_reference(ticket_ids, field_values=None):
    if field_values is None:
        field_values = [("Billing", "BILL-INVOICE", "Neutral", "Medium")] * len(ticket_ids)
    return {
        ticket_id: dict(zip(CLASSIFICATION_FIELDS, values))
        for ticket_id, values in zip(ticket_ids, field_values)
    }


def make_result(ticket_id, **overrides):
    result = {
        "ticket_id": ticket_id,
        "category": "Billing",
        "subcategory": "BILL-INVOICE",
        "sentiment": "Neutral",
        "urgency": "Medium",
        "summary": "Summary text.",
        "problem": "Problem text.",
        "secondary_issues": [],
        "needs_human_review": False,
        "review_reason": None,
    }
    result.update(overrides)
    return result


def make_request_record(
    request_id,
    ticket_ids,
    *,
    status="success",
    latency=2.0,
    prompt_tokens=100,
    completion_tokens=10,
    total_tokens=110,
    configured_batch_size=5,
    error_category=None,
    model="LongCat-2.0",
    prompt_version="1.0.0-batch",
    taxonomy_version="1.0.0",
    max_tokens=4096,
    timeout_seconds=60.0,
):
    actual = len(ticket_ids)
    return {
        "request_id": request_id,
        "requested_ticket_ids": list(ticket_ids),
        "configured_batch_size": configured_batch_size,
        "actual_batch_size": actual,
        "model": model,
        "prompt_version": prompt_version,
        "taxonomy_version": taxonomy_version,
        "max_tokens": max_tokens,
        "timeout_seconds": timeout_seconds,
        "status": status,
        "latency_seconds": latency,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "error_category": error_category,
        "error_status_code": None,
    }


def make_ticket_prediction(ticket_id, request_id, *, status="success", result=None):
    return {
        "ticket_id": ticket_id,
        "request_id": request_id,
        "status": status,
        "result": result,
        "error_category": None if status == "success" else "validation_error",
    }


def make_request_bundle(requests, tickets, experiment="batch_test", git_commit="abc123", mocked=False):
    return {
        "schema_version": "1.1.0",
        "experiment": experiment,
        "git_commit": git_commit,
        "mocked": mocked,
        "requests": requests,
        "tickets": tickets,
    }


class FormatDetectionTests(unittest.TestCase):
    def test_legacy_detected(self):
        bundle = {"schema_version": "1.0.0", "records": []}
        self.assertEqual(detect_format(bundle), "legacy")

    def test_request_detected(self):
        bundle = {"schema_version": "1.1.0", "requests": []}
        self.assertEqual(detect_format(bundle), "request")

    def test_unsupported_schema_rejected(self):
        with self.assertRaises(EvaluationDataError):
            detect_format({"schema_version": "9.9.9"})

    def test_mixed_shapes_rejected(self):
        with self.assertRaises(EvaluationDataError):
            detect_format({"schema_version": "1.1.0", "records": [], "requests": []})


class RequestEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()
        self.ticket_ids = ["T1", "T2", "T3", "T4", "T5", "T6"]

    def _successful_bundle(self):
        # Two requests: batch of 5 and a final batch of 1.
        req1 = make_request_record("r1", self.ticket_ids[:5], total_tokens=550, latency=3.0)
        req2 = make_request_record(
            "r2", self.ticket_ids[5:], configured_batch_size=5, total_tokens=110, latency=2.0
        )
        tickets = [
            make_ticket_prediction(tid, "r1", result=make_result(tid))
            for tid in self.ticket_ids[:5]
        ] + [
            make_ticket_prediction(self.ticket_ids[5], "r2", result=make_result(self.ticket_ids[5]))
        ]
        return make_request_bundle([req1, req2], tickets)

    def test_request_level_quality_metrics(self):
        reference = make_reference(self.ticket_ids)
        report = evaluate_predictions(self._successful_bundle(), reference, self.taxonomy)
        self.assertEqual(report["evidence_format"], "request_level")
        self.assertEqual(report["counts"]["total_expected"], 6)
        self.assertEqual(report["counts"]["successful_predictions"], 6)
        self.assertEqual(report["quality"]["category"]["accuracy"], 1.0)
        self.assertEqual(report["quality"]["overall_label_accuracy"]["accuracy"], 1.0)
        self.assertEqual(report["quality"]["critical_urgency_recall"]["recall"], None)

    def test_request_counts_and_failures(self):
        reference = make_reference(self.ticket_ids)
        report = evaluate_predictions(self._successful_bundle(), reference, self.taxonomy)
        self.assertEqual(report["requests"]["total_requests"], 2)
        self.assertEqual(report["requests"]["failed_requests"], 0)

    def test_failed_request_recorded(self):
        reference = make_reference(self.ticket_ids)
        req1 = make_request_record("r1", self.ticket_ids[:5], status="failed", error_category="validation_error", total_tokens=None, latency=None)
        req2 = make_request_record("r2", self.ticket_ids[5:], configured_batch_size=5)
        tickets = [
            make_ticket_prediction(tid, "r1", status="failed", result=None)
            for tid in self.ticket_ids[:5]
        ] + [
            make_ticket_prediction(self.ticket_ids[5], "r2", result=make_result(self.ticket_ids[5]))
        ]
        report = evaluate_predictions(make_request_bundle([req1, req2], tickets), reference, self.taxonomy)
        self.assertEqual(report["requests"]["total_requests"], 2)
        self.assertEqual(report["requests"]["failed_requests"], 1)
        self.assertEqual(report["counts"]["failed_predictions"], 5)
        self.assertEqual(report["counts"]["successful_predictions"], 1)

    def test_tokens_counted_once_per_request(self):
        reference = make_reference(self.ticket_ids)
        report = evaluate_predictions(self._successful_bundle(), reference, self.taxonomy)
        # 550 + 110 = 660, not duplicated per ticket.
        self.assertEqual(report["tokens"]["total"], 660)
        self.assertEqual(report["tokens"]["total_measured_requests"], 2)

    def test_tokens_per_ticket(self):
        reference = make_reference(self.ticket_ids)
        report = evaluate_predictions(self._successful_bundle(), reference, self.taxonomy)
        tpt = report["tokens_per_ticket"]
        self.assertAlmostEqual(tpt["per_expected_ticket"], 660 / 6)
        self.assertAlmostEqual(tpt["per_successful_ticket"], 660 / 6)

    def test_amortized_latency_per_ticket(self):
        reference = make_reference(self.ticket_ids)
        report = evaluate_predictions(self._successful_bundle(), reference, self.taxonomy)
        self.assertAlmostEqual(
            report["amortized_latency_per_ticket_seconds"], (3.0 + 2.0) / 6
        )
        self.assertEqual(report["latency_seconds"]["sum"], 5.0)
        self.assertEqual(report["latency_seconds"]["count"], 2)

    def test_latency_p95_at_request_level(self):
        ids = [f"T{i}" for i in range(1, 11)]
        reference = make_reference(ids)
        requests = [
            make_request_record(f"r{i}", [tid], configured_batch_size=1, latency=float(i))
            for i, tid in enumerate(ids, start=1)
        ]
        tickets = [
            make_ticket_prediction(tid, f"r{i}", result=make_result(tid))
            for i, tid in enumerate(ids, start=1)
        ]
        report = evaluate_predictions(make_request_bundle(requests, tickets), reference, self.taxonomy)
        self.assertEqual(report["latency_seconds"]["p95"], 10.0)
        self.assertEqual(report["latency_seconds"]["count"], 10)

    def test_incomplete_token_coverage_not_complete_cost(self):
        reference = make_reference(self.ticket_ids)
        req1 = make_request_record("r1", self.ticket_ids[:5], total_tokens=550, prompt_tokens=500, completion_tokens=50)
        req2 = make_request_record(
            "r2", self.ticket_ids[5:], configured_batch_size=5, total_tokens=None, prompt_tokens=None, completion_tokens=None
        )
        tickets = [
            make_ticket_prediction(tid, "r1", result=make_result(tid))
            for tid in self.ticket_ids[:5]
        ] + [
            make_ticket_prediction(self.ticket_ids[5], "r2", result=make_result(self.ticket_ids[5]))
        ]
        report = evaluate_predictions(make_request_bundle([req1, req2], tickets), reference, self.taxonomy)
        self.assertEqual(report["tokens"]["total"], 550)
        self.assertEqual(report["tokens"]["total_measured_requests"], 1)
        coverage = report["request_telemetry_coverage"]["incomplete_measurement"]
        self.assertFalse(coverage["token_coverage_complete"])

    def test_duplicate_request_id_rejected(self):
        reference = make_reference(["T1", "T2"])
        req = make_request_record("dup", ["T1", "T2"])
        tickets = [
            make_ticket_prediction("T1", "dup", result=make_result("T1")),
            make_ticket_prediction("T2", "dup", result=make_result("T2")),
        ]
        bundle = make_request_bundle([req, dict(req)], tickets)
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(bundle, reference, self.taxonomy)

    def test_invalid_prediction_to_request_link_rejected(self):
        reference = make_reference(["T1", "T2"])
        req = make_request_record("r1", ["T1", "T2"])
        tickets = [
            make_ticket_prediction("T1", "r1", result=make_result("T1")),
            make_ticket_prediction("T2", "unknown_request", result=make_result("T2")),
        ]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_request_bundle([req], tickets), reference, self.taxonomy)

    def test_missing_telemetry_field_coverage(self):
        reference = make_reference(["T1", "T2"])
        req1 = make_request_record("r1", ["T1"])
        req2 = make_request_record("r2", ["T2"], latency=None, total_tokens=None, prompt_tokens=None, completion_tokens=None)
        tickets = [
            make_ticket_prediction("T1", "r1", result=make_result("T1")),
            make_ticket_prediction("T2", "r2", result=make_result("T2")),
        ]
        report = evaluate_predictions(make_request_bundle([req1, req2], tickets), reference, self.taxonomy)
        cov = report["request_telemetry_coverage"]["telemetry"]["latency_seconds"]
        self.assertEqual(cov["valid"], 1)
        self.assertEqual(cov["absent"], 1)
        self.assertEqual(cov["total"], 2)

    def test_inconsistent_request_configuration_rejected(self):
        reference = make_reference(["T1", "T2"])
        req1 = make_request_record("r1", ["T1"], max_tokens=4096)
        req2 = make_request_record("r2", ["T2"], max_tokens=8192)
        tickets = [
            make_ticket_prediction("T1", "r1", result=make_result("T1")),
            make_ticket_prediction("T2", "r2", result=make_result("T2")),
        ]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_request_bundle([req1, req2], tickets), reference, self.taxonomy)

    def test_actual_batch_size_cannot_exceed_configured(self):
        reference = make_reference(["T1", "T2", "T3"])
        req = make_request_record("r1", ["T1", "T2", "T3"], configured_batch_size=2)
        tickets = [make_ticket_prediction(t, "r1", result=make_result(t)) for t in ["T1", "T2", "T3"]]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_request_bundle([req], tickets), reference, self.taxonomy)

    def test_failed_request_requires_error_category(self):
        reference = make_reference(["T1"])
        req = make_request_record("r1", ["T1"], status="failed", error_category=None)
        tickets = [make_ticket_prediction("T1", "r1", status="failed", result=None)]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_request_bundle([req], tickets), reference, self.taxonomy)

    def test_requested_ticket_without_prediction_rejected(self):
        reference = make_reference(["T1", "T2"])
        req = make_request_record("r1", ["T1", "T2"])
        tickets = [make_ticket_prediction("T1", "r1", result=make_result("T1"))]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_request_bundle([req], tickets), reference, self.taxonomy)

    def test_critical_urgency_recall_computed(self):
        ids = ["T1", "T2", "T3"]
        reference = make_reference(
            ids,
            [
                ("Billing", "BILL-INVOICE", "Neutral", "Critical"),
                ("Billing", "BILL-INVOICE", "Neutral", "Critical"),
                ("Billing", "BILL-INVOICE", "Neutral", "Medium"),
            ],
        )
        req = make_request_record("r1", ids)
        tickets = [
            make_ticket_prediction("T1", "r1", result=make_result("T1", urgency="Critical")),
            make_ticket_prediction("T2", "r1", result=make_result("T2", urgency="Low")),
            make_ticket_prediction("T3", "r1", result=make_result("T3", urgency="Medium")),
        ]
        report = evaluate_predictions(make_request_bundle([req], tickets), reference, self.taxonomy)
        recall = report["quality"]["critical_urgency_recall"]
        self.assertEqual(recall["support"], 2)
        self.assertEqual(recall["true_positive"], 1)
        self.assertAlmostEqual(recall["recall"], 0.5)


class BackwardCompatibilityTests(unittest.TestCase):
    def test_legacy_baseline_still_evaluates(self):
        report = evaluate_files(BASELINE_PREDICTIONS, BASELINE_REFERENCE, BASELINE_TAXONOMY)
        self.assertEqual(report["evidence_format"], "legacy_single_ticket")
        self.assertEqual(report["counts"]["total_expected"], 30)
        self.assertEqual(report["counts"]["successful_predictions"], 30)
        self.assertEqual(report["quality"]["overall_label_accuracy"]["correct"], 118)
        self.assertEqual(report["quality"]["overall_label_accuracy"]["total"], 120)
        self.assertEqual(report["quality"]["exact_match"]["correct"], 28)
        self.assertEqual(report["tokens"]["total"]["sum"], 92973)
        self.assertAlmostEqual(report["latency_seconds"]["sum"], 124.5271, places=4)

    def test_legacy_baseline_mean_macro_f1(self):
        report = evaluate_files(BASELINE_PREDICTIONS, BASELINE_REFERENCE, BASELINE_TAXONOMY)
        self.assertAlmostEqual(report["quality"]["mean_task_macro_f1"], 0.9854167, places=7)

    def test_legacy_baseline_critical_recall(self):
        report = evaluate_files(BASELINE_PREDICTIONS, BASELINE_REFERENCE, BASELINE_TAXONOMY)
        self.assertEqual(report["quality"]["critical_urgency_recall"]["recall"], 1.0)

    def test_legacy_baseline_json_serialisable_without_nan(self):
        report = evaluate_files(BASELINE_PREDICTIONS, BASELINE_REFERENCE, BASELINE_TAXONOMY)
        text = json.dumps(report, allow_nan=False)
        self.assertIsInstance(json.loads(text), dict)


if __name__ == "__main__":
    unittest.main()
