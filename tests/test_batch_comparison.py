"""Offline tests for the batch-size experiment comparison.

Standard library only. No network, no credentials, no holdout data.

Covers manifest integrity, provenance consistency, request-ticket links,
pilot/remainder merge, metric reproduction, relative changes, output-overwrite
protection and determinism.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from evaluation import EvaluationDataError, evaluate_files  # noqa: E402
from evaluation.loader import ensure_output_available  # noqa: E402

RESULTS_DIR = os.path.join(
    REPO_ROOT, "evals", "results", "batch_size_v1_0_0"
)
BASELINE_PREDICTIONS = os.path.join(
    REPO_ROOT, "evals", "results", "dev_baseline_v1_0_0_predictions.json"
)
BASELINE_METRICS = os.path.join(
    REPO_ROOT, "evals", "results", "dev_baseline_v1_0_0_metrics.json"
)
REFERENCE = os.path.join(REPO_ROOT, "evals", "dev_labels.csv")
TAXONOMY = os.path.join(REPO_ROOT, "configs", "taxonomy.json")

EXPECTED_BASELINE_PREDICTIONS_SHA256 = (
    "b73f7c3d0d2883a91b7b745986d9a5b8b876716ade680ac716ec18bf9586909e"
)
EXPECTED_BASELINE_METRICS_SHA256 = (
    "6b62cb60eb38337daeed03df4c60a6fa06adf6690276f7fa2703e983b206992d"
)


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "compare_batch_experiments",
        os.path.join(REPO_ROOT, "scripts", "compare_batch_experiments.py"),
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_json(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


class ManifestIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compare = _load_module()

    def test_manifest_verification_passes(self):
        manifest = _load_json(os.path.join(RESULTS_DIR, "manifest.json"))
        result = self.compare.verify_manifest(RESULTS_DIR, manifest)
        self.assertEqual(result["artifacts_verified"], 14)
        self.assertEqual(result["baseline_hashes_verified"], 2)
        self.assertEqual(
            result["manifest_source_commit"],
            "7eb16d7439e68a9470f46729b60a34b37f6e9d65",
        )

    def test_missing_artifact_rejected(self):
        manifest = _load_json(os.path.join(RESULTS_DIR, "manifest.json"))
        with tempfile.TemporaryDirectory() as tmp:
            # Copy nothing: every artifact is missing.
            with self.assertRaises(self.compare.ComparisonError):
                self.compare.verify_manifest(tmp, manifest)

    def test_hash_mismatch_rejected(self):
        manifest = _load_json(os.path.join(RESULTS_DIR, "manifest.json"))
        with tempfile.TemporaryDirectory() as tmp:
            for name in self.compare.ARTIFACT_NAMES:
                with open(os.path.join(tmp, name), "w", encoding="utf-8") as handle:
                    handle.write("{}")
            with self.assertRaises(self.compare.ComparisonError):
                self.compare.verify_manifest(tmp, manifest)

    def test_baseline_files_unchanged(self):
        from evaluation.loader import sha256_file

        self.assertEqual(
            sha256_file(BASELINE_PREDICTIONS), EXPECTED_BASELINE_PREDICTIONS_SHA256
        )
        self.assertEqual(
            sha256_file(BASELINE_METRICS), EXPECTED_BASELINE_METRICS_SHA256
        )


class ProvenanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compare = _load_module()

    def test_provenance_consistent(self):
        manifest = _load_json(os.path.join(RESULTS_DIR, "manifest.json"))
        result = self.compare.verify_provenance(RESULTS_DIR, manifest)
        self.assertEqual(
            result["source_commit"],
            "7eb16d7439e68a9470f46729b60a34b37f6e9d65",
        )
        self.assertEqual(len(result["artifacts_checked"]), 5)
        for record in result["provenance"].values():
            self.assertEqual(record["mocked"], False)
            self.assertTrue(record["batch_prompt_sha256"])
            self.assertTrue(record["client_sha256"])

    def test_inconsistent_commit_rejected(self):
        manifest = _load_json(os.path.join(RESULTS_DIR, "manifest.json"))
        with tempfile.TemporaryDirectory() as tmp:
            for name in self.compare.ARTIFACT_NAMES:
                if name.endswith("_predictions.json"):
                    bundle = _load_json(os.path.join(RESULTS_DIR, name))
                    bundle["git_commit"] = "deadbeef"
                    with open(
                        os.path.join(tmp, name), "w", encoding="utf-8"
                    ) as handle:
                        json.dump(bundle, handle)
                else:
                    with open(os.path.join(RESULTS_DIR, name), "rb") as src:
                        data = src.read()
                    with open(os.path.join(tmp, name), "wb") as dst:
                        dst.write(data)
            with self.assertRaises(self.compare.ComparisonError):
                self.compare.verify_provenance(tmp, manifest)

    def test_mocked_evidence_rejected(self):
        manifest = _load_json(os.path.join(RESULTS_DIR, "manifest.json"))
        with tempfile.TemporaryDirectory() as tmp:
            for name in self.compare.ARTIFACT_NAMES:
                if name.endswith("_predictions.json"):
                    bundle = _load_json(os.path.join(RESULTS_DIR, name))
                    bundle["mocked"] = True
                    with open(
                        os.path.join(tmp, name), "w", encoding="utf-8"
                    ) as handle:
                        json.dump(bundle, handle)
                else:
                    with open(os.path.join(RESULTS_DIR, name), "rb") as src:
                        data = src.read()
                    with open(os.path.join(tmp, name), "wb") as dst:
                        dst.write(data)
            with self.assertRaises(self.compare.ComparisonError):
                self.compare.verify_provenance(tmp, manifest)


class RequestLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compare = _load_module()

    def test_links_valid_for_all_variants(self):
        for name in (
            "batch_5_predictions.json",
            "batch_10_predictions.json",
            "batch_20_predictions.json",
        ):
            bundle = _load_json(os.path.join(RESULTS_DIR, name))
            result = self.compare.verify_request_links(bundle, name)
            self.assertTrue(result["token_coverage_complete"])
            self.assertTrue(result["latency_coverage_complete"])
            self.assertEqual(result["attempted_ticket_count"], 30)

    def test_wrong_request_link_rejected(self):
        bundle = _load_json(os.path.join(RESULTS_DIR, "batch_5_predictions.json"))
        bundle["tickets"][0]["request_id"] = "nonexistent"
        with self.assertRaises(EvaluationDataError):
            self.compare.verify_request_links(bundle, "batch_5")

    def test_duplicate_ticket_rejected(self):
        bundle = _load_json(os.path.join(RESULTS_DIR, "batch_5_predictions.json"))
        bundle["tickets"][1]["ticket_id"] = bundle["tickets"][0]["ticket_id"]
        with self.assertRaises(EvaluationDataError):
            self.compare.verify_request_links(bundle, "batch_5")


class PilotRemainderMergeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compare = _load_module()

    def test_merge_consistent(self):
        result = self.compare.verify_pilot_remainder_merge(RESULTS_DIR)
        self.assertTrue(result["merge_consistent"])
        self.assertEqual(result["pilot_requests"], 1)
        self.assertEqual(result["remainder_requests"], 5)
        self.assertEqual(result["merged_requests"], 6)
        self.assertEqual(result["pilot_tickets"], 5)
        self.assertEqual(result["remainder_tickets"], 25)
        self.assertEqual(result["merged_tickets"], 30)

    def test_pilot_plus_remainder_matches_merged(self):
        pilot = _load_json(
            os.path.join(RESULTS_DIR, "batch_5_pilot_predictions.json")
        )
        remainder = _load_json(
            os.path.join(RESULTS_DIR, "batch_5_remainder_predictions.json")
        )
        merged = _load_json(
            os.path.join(RESULTS_DIR, "batch_5_predictions.json")
        )
        merged_tickets = {t["ticket_id"]: t for t in merged["tickets"]}
        for source in (pilot, remainder):
            for ticket in source["tickets"]:
                self.assertEqual(
                    json.dumps(merged_tickets[ticket["ticket_id"]], sort_keys=True),
                    json.dumps(ticket, sort_keys=True),
                )


class ComparisonBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compare = _load_module()
        cls.report = cls.compare.build_comparison(RESULTS_DIR, REFERENCE, TAXONOMY)

    def test_schema_and_commit(self):
        self.assertEqual(self.report["schema_version"], "1.0.0")
        self.assertEqual(
            self.report["source_commit"],
            "7eb16d7439e68a9470f46729b60a34b37f6e9d65",
        )
        self.assertTrue(self.report["deterministic"])

    def test_integrity_block(self):
        integrity = self.report["integrity"]
        self.assertEqual(integrity["artifacts_verified"], 14)
        self.assertEqual(integrity["baseline_hashes_verified"], 2)
        self.assertTrue(integrity["all_telemetry_complete"])
        self.assertEqual(integrity["merge"]["merged_requests"], 6)

    def test_baseline_reproduced(self):
        base = self.report["baseline_batch_1"]
        self.assertEqual(base["quality"]["overall_label_accuracy"], 118 / 120)
        self.assertEqual(base["quality"]["exact_match"], 28 / 30)
        self.assertAlmostEqual(base["quality"]["mean_task_macro_f1"], 0.9854167, places=7)
        self.assertEqual(base["tokens"]["total"], 92973)
        self.assertAlmostEqual(base["latency_seconds"]["sum"], 124.5271, places=4)

    def test_variant_metrics_match_saved_metrics(self):
        expected = {
            "5": ("batch_5_metrics.json", 6, 23332, 54.02747488800014),
            "10": ("batch_10_metrics.json", 3, 13980, 45.29157701099757),
            "20": ("batch_20_metrics.json", 2, 10729, 39.921709063997696),
        }
        for key, (filename, requests, tokens, latency) in expected.items():
            saved = _load_json(os.path.join(RESULTS_DIR, filename))
            block = self.report["variants"][key]
            self.assertEqual(block["request_count"], requests)
            self.assertEqual(block["tokens"]["total"], tokens)
            self.assertAlmostEqual(block["latency_seconds"]["sum"], latency, places=4)
            self.assertEqual(
                block["quality"]["overall_label_accuracy"],
                saved["quality"]["overall_label_accuracy"]["accuracy"],
            )

    def test_batch_20_is_best_tested_variant(self):
        variants = self.report["variants"]
        best = max(variants.values(), key=lambda b: b["quality"]["overall_label_accuracy"])
        self.assertEqual(best["batch_size"], 20)
        self.assertEqual(best["quality"]["overall_label_accuracy"], 116 / 120)
        self.assertEqual(best["tokens"]["total"], 10729)
        self.assertEqual(best["request_count"], 2)

    def test_critical_urgency_perfect(self):
        for key in ("1", "5", "10", "20"):
            block = (
                self.report["baseline_batch_1"]
                if key == "1"
                else self.report["variants"][key]
            )
            critical = block["quality"]["critical_urgency"]
            self.assertEqual(critical["recall"], 1.0)
            self.assertEqual(critical["support"], 4)
            self.assertEqual(critical["true_positive"], 4)

    def test_relative_changes(self):
        rel = self.report["relative_to_baseline"]
        self.assertAlmostEqual(rel["20"]["tokens_total_vs_baseline"], 10729 / 92973)
        self.assertAlmostEqual(
            rel["20"]["latency_total_vs_baseline"], 39.921709063997696 / 124.5270762199998
        )
        self.assertAlmostEqual(rel["20"]["requests_vs_baseline"], 2 / 30)

    def test_amortized_latency_is_not_per_ticket_latency(self):
        for key in ("5", "10", "20"):
            block = self.report["variants"][key]
            self.assertLess(
                block["amortized_latency_per_ticket_seconds"],
                block["latency_seconds"]["p95"],
            )

    def test_monetary_cost_unknown(self):
        self.assertIsNone(self.report["monetary_cost"]["value"])
        self.assertEqual(self.report["monetary_cost"]["status"], "unknown")

    def test_deterministic_reproduction(self):
        second = self.compare.build_comparison(RESULTS_DIR, REFERENCE, TAXONOMY)
        self.assertEqual(self.report, second)

    def test_json_serialisable_without_nan(self):
        text = json.dumps(self.report, allow_nan=False)
        self.assertIsInstance(json.loads(text), dict)


class OutputProtectionTests(unittest.TestCase):
    def test_existing_output_refused(self):
        compare = _load_module()
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "comparison.json")
            with open(out, "w", encoding="utf-8") as handle:
                handle.write("{}")
            rc = compare.main(["--results-dir", RESULTS_DIR, "--output", out])
            self.assertEqual(rc, 2)

    def test_output_written_to_fresh_path(self):
        compare = _load_module()
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "comparison.json")
            rc = compare.main(["--results-dir", RESULTS_DIR, "--output", out])
            self.assertEqual(rc, 0)
            report = _load_json(out)
            self.assertEqual(report["schema_version"], "1.0.0")
            self.assertEqual(len(report["variants"]), 3)

    def test_evidence_not_modified(self):
        from evaluation.loader import sha256_file

        manifest = _load_json(os.path.join(RESULTS_DIR, "manifest.json"))
        for name, expected in manifest["artifacts_sha256"].items():
            self.assertEqual(
                sha256_file(os.path.join(RESULTS_DIR, name)), expected, name
            )


if __name__ == "__main__":
    unittest.main()
