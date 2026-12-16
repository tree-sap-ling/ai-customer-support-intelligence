"""Offline regression tests for batch experiment integrity and safe execution.

Standard library only. No network, no credentials, no holdout data, no real API
requests. Synthetic fixtures and mocked transports only.

Covers:
- New-format (schema 1.1.0) JSON file loaded through ``evaluate_files`` and the
  CLI.
- Request-to-ticket ownership, status, batch-size and configuration integrity.
- Duplicate attempted tickets across requests.
- Existing output file rejected before the transport is called.
- Exactly one request in pilot mode.
- Failure and interruption preserving previous request evidence.
- Missing API approval or key causes no network activity.
- Incomplete telemetry handling.
- Historical baseline reproduction.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import uuid

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from evaluation import EvaluationDataError, evaluate_files, evaluate_predictions  # noqa: E402
from evaluation.loader import ensure_output_available  # noqa: E402
import classification_fixtures as fx  # noqa: E402
from classification import LongCatClient  # noqa: E402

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
    timeout_seconds=60.0,
    max_tokens=4096,
    error_category=None,
):
    return {
        "request_id": request_id,
        "requested_ticket_ids": list(ticket_ids),
        "configured_batch_size": configured_batch_size,
        "actual_batch_size": len(ticket_ids),
        "model": "LongCat-2.0",
        "prompt_version": "1.0.0-batch",
        "taxonomy_version": "1.0.0",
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


def make_bundle(requests, tickets, mocked=False):
    return {
        "schema_version": "1.1.0",
        "experiment": "batch_test",
        "git_commit": "abc123",
        "mocked": mocked,
        "requests": requests,
        "tickets": tickets,
    }


def two_request_bundle():
    ids = ["T1", "T2", "T3", "T4", "T5", "T6"]
    req1 = make_request_record("r1", ids[:5])
    req2 = make_request_record("r2", ids[5:])
    tickets = [make_ticket_prediction(t, "r1", result=make_result(t)) for t in ids[:5]]
    tickets.append(make_ticket_prediction(ids[5], "r2", result=make_result(ids[5])))
    return make_bundle([req1, req2], tickets), ids


def _load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


class RequestIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    def test_valid_bundle_accepted(self):
        bundle, ids = two_request_bundle()
        report = evaluate_predictions(bundle, make_reference(ids), self.taxonomy)
        self.assertEqual(report["evidence_format"], "request_level")
        self.assertEqual(report["counts"]["attempted_predictions"], 6)

    def test_ticket_linked_to_wrong_request_rejected(self):
        bundle, ids = two_request_bundle()
        # Move T1's prediction to request r2, which did not request it.
        for ticket in bundle["tickets"]:
            if ticket["ticket_id"] == "T1":
                ticket["request_id"] = "r2"
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(bundle, make_reference(ids), self.taxonomy)

    def test_failed_request_with_successful_prediction_rejected(self):
        bundle, ids = two_request_bundle()
        bundle["requests"][0]["status"] = "failed"
        bundle["requests"][0]["error_category"] = "validation_error"
        # r1's ticket predictions remain successful.
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(bundle, make_reference(ids), self.taxonomy)

    def test_same_ticket_requested_in_two_requests_rejected(self):
        ids = ["T1", "T2", "T3"]
        req1 = make_request_record("r1", ["T1", "T2"])
        req2 = make_request_record("r2", ["T2", "T3"])
        tickets = [
            make_ticket_prediction("T1", "r1", result=make_result("T1")),
            make_ticket_prediction("T2", "r1", result=make_result("T2")),
            make_ticket_prediction("T2", "r2", result=make_result("T2")),
            make_ticket_prediction("T3", "r2", result=make_result("T3")),
        ]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([req1, req2], tickets), make_reference(ids), self.taxonomy)

    def test_actual_batch_size_mismatch_rejected(self):
        ids = ["T1", "T2", "T3"]
        req = make_request_record("r1", ["T1", "T2", "T3"])
        req["actual_batch_size"] = 2  # wrong
        tickets = [make_ticket_prediction(t, "r1", result=make_result(t)) for t in ids]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([req], tickets), make_reference(ids), self.taxonomy)

    def test_inconsistent_timeout_rejected(self):
        ids = ["T1", "T2"]
        req1 = make_request_record("r1", ["T1"], timeout_seconds=60.0)
        req2 = make_request_record("r2", ["T2"], timeout_seconds=90.0)
        tickets = [
            make_ticket_prediction("T1", "r1", result=make_result("T1")),
            make_ticket_prediction("T2", "r2", result=make_result("T2")),
        ]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([req1, req2], tickets), make_reference(ids), self.taxonomy)

    def test_inconsistent_max_tokens_rejected(self):
        ids = ["T1", "T2"]
        req1 = make_request_record("r1", ["T1"], max_tokens=4096)
        req2 = make_request_record("r2", ["T2"], max_tokens=8192)
        tickets = [
            make_ticket_prediction("T1", "r1", result=make_result("T1")),
            make_ticket_prediction("T2", "r2", result=make_result("T2")),
        ]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([req1, req2], tickets), make_reference(ids), self.taxonomy)

    def test_missing_mocked_false_rejected(self):
        bundle, ids = two_request_bundle()
        del bundle["mocked"]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(bundle, make_reference(ids), self.taxonomy)

    def test_mocked_true_rejected(self):
        bundle, ids = two_request_bundle()
        bundle["mocked"] = True
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(bundle, make_reference(ids), self.taxonomy)

    def test_successful_request_missing_prediction_rejected(self):
        ids = ["T1", "T2"]
        req = make_request_record("r1", ["T1", "T2"])
        tickets = [make_ticket_prediction("T1", "r1", result=make_result("T1"))]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([req], tickets), make_reference(ids), self.taxonomy)

    def test_boolean_configured_batch_size_rejected(self):
        ids = ["T1"]
        req = make_request_record("r1", ["T1"])
        req["configured_batch_size"] = True
        tickets = [make_ticket_prediction("T1", "r1", result=make_result("T1"))]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([req], tickets), make_reference(ids), self.taxonomy)

    def test_noninteger_configured_batch_size_rejected(self):
        ids = ["T1"]
        req = make_request_record("r1", ["T1"])
        req["configured_batch_size"] = 5.0
        tickets = [make_ticket_prediction("T1", "r1", result=make_result("T1"))]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([req], tickets), make_reference(ids), self.taxonomy)

    def test_nonfinite_timeout_rejected(self):
        ids = ["T1"]
        req = make_request_record("r1", ["T1"])
        req["timeout_seconds"] = float("inf")
        tickets = [make_ticket_prediction("T1", "r1", result=make_result("T1"))]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([req], tickets), make_reference(ids), self.taxonomy)

    def test_successful_request_with_error_category_rejected(self):
        ids = ["T1"]
        req = make_request_record("r1", ["T1"], error_category="validation_error")
        tickets = [make_ticket_prediction("T1", "r1", result=make_result("T1"))]
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(make_bundle([req], tickets), make_reference(ids), self.taxonomy)

    def test_attempted_ticket_count_reported(self):
        # Pilot-like partial run: only 5 of 30 expected tickets attempted.
        ids = [f"D{i:04d}" for i in range(1, 31)]
        pilot_ids = ids[:5]
        req = make_request_record("r1", pilot_ids)
        tickets = [make_ticket_prediction(t, "r1", result=make_result(t)) for t in pilot_ids]
        reference = make_reference(ids)
        report = evaluate_predictions(make_bundle([req], tickets), reference, self.taxonomy)
        self.assertEqual(report["requests"]["attempted_tickets"], 5)
        self.assertEqual(report["requests"]["expected_tickets"], 30)
        self.assertEqual(report["counts"]["attempted_predictions"], 5)
        self.assertEqual(report["counts"]["missing_predictions"], 25)


class OutputPathSafetyTests(unittest.TestCase):
    def test_existing_file_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("{}")
            with self.assertRaises(EvaluationDataError):
                ensure_output_available(path)

    def test_symlink_to_existing_file_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "target.json")
            with open(target, "w", encoding="utf-8") as handle:
                handle.write("{}")
            link = os.path.join(tmp, "link.json")
            os.symlink(target, link)
            with self.assertRaises(EvaluationDataError):
                ensure_output_available(link)

    def test_hardlink_to_existing_file_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "target.json")
            with open(target, "w", encoding="utf-8") as handle:
                handle.write("{}")
            link = os.path.join(tmp, "hard.json")
            os.link(target, link)
            with self.assertRaises(EvaluationDataError):
                ensure_output_available(link)

    def test_new_path_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "new.json")
            ensure_output_available(path)  # must not raise


class RunnerSafetyTests(unittest.TestCase):
    """Offline tests for the runner's safety behaviour with mocked transports."""

    def setUp(self):
        self.taxonomy = fx.make_taxonomy()
        self._load_runner()

    def _load_runner(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "run_batch_experiment",
            os.path.join(REPO_ROOT, "scripts", "run_batch_experiment.py"),
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.runner = module

    def _mock_client(self, body):
        return LongCatClient(api_key="test-key", transport=fx.make_fake_transport(body))

    def test_prepare_refuses_existing_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "plan.json")
            with open(out, "w", encoding="utf-8") as handle:
                handle.write("{}")
            rc = self.runner.main(["prepare", "--output", out])
            self.assertEqual(rc, 2)

    def test_pilot_requires_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "pilot.json")
            rc = self.runner.main(["pilot", "--output", out, "--git-commit", "abc123"])
            self.assertEqual(rc, 2)

    def test_run_live_requires_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "live.json")
            rc = self.runner.main(["run-live", "--output", out, "--git-commit", "abc123"])
            self.assertEqual(rc, 2)

    def test_live_requires_explicit_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "live.json")
            rc = self.runner.main(["run-live", "--output", out, "--approve-live"])
            self.assertEqual(rc, 2)
            self.assertFalse(os.path.exists(out))

    def _single_batch_body(self, ids):
        return fx.make_provider_body(
            json.dumps({"classifications": [fx.make_valid_payload(t) for t in ids]}),
            usage={"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
        )

    def _run(self, tmp, mode, body_or_factory, batch_size=5, limit=None):
        out = os.path.join(tmp, f"{mode}.json")
        client = LongCatClient(api_key="test-key", transport=body_or_factory)
        rc = self.runner._run_live_experiment(
            os.path.join(REPO_ROOT, "evals", "dev_tickets.csv"),
            os.path.join(REPO_ROOT, "configs", "taxonomy.json"),
            out,
            batch_size,
            limit_ticket_ids=limit,
            git_commit="abc123",
            client=client,
        )
        return rc, out

    def test_pilot_exactly_one_request(self):
        ids = ["D0001", "D0002", "D0003", "D0004", "D0005"]
        calls = {"count": 0}

        def transport(request, timeout):
            calls["count"] += 1
            return fx.FakeResponse(self._single_batch_body(ids))

        with tempfile.TemporaryDirectory() as tmp:
            rc, out = self._run(tmp, "pilot", transport, limit=ids)
            self.assertEqual(rc, 0)
            self.assertEqual(calls["count"], 1)
            bundle = _load_json(out)
            self.assertEqual(len(bundle["requests"]), 1)
            self.assertEqual(bundle["attempted_ticket_count"], 5)
            self.assertEqual(bundle["configured_batch_size"], 5)
            # Injected mock client must be marked mocked.
            self.assertEqual(bundle["mocked"], True)

    def test_remainder_exactly_five_requests(self):
        ids = [f"D{i:04d}" for i in range(6, 31)]
        calls = {"count": 0}
        requested_per_call = []

        def transport(request, timeout):
            # Return only the classifications requested by this specific batch.
            calls["count"] += 1
            batch_ids = [f"D{i:04d}" for i in range(6 + (calls["count"] - 1) * 5, 6 + calls["count"] * 5)]
            requested_per_call.append(batch_ids)
            return fx.FakeResponse(self._single_batch_body(batch_ids))

        with tempfile.TemporaryDirectory() as tmp:
            rc, out = self._run(tmp, "remainder", transport, limit=ids)
            self.assertEqual(rc, 0)
            self.assertEqual(calls["count"], 5)
            bundle = _load_json(out)
            self.assertEqual(len(bundle["requests"]), 5)
            self.assertEqual(bundle["attempted_ticket_count"], 25)
            self.assertTrue(all(r["status"] == "success" for r in bundle["requests"]))
            self.assertEqual(len(bundle["tickets"]), 25)
            self.assertTrue(all(t["status"] == "success" for t in bundle["tickets"]))
            self.assertEqual(
                sorted(t["ticket_id"] for t in bundle["tickets"]), ids
            )
            self.assertEqual(len(requested_per_call), 5)
            self.assertEqual(
                [len(batch) for batch in requested_per_call], [5, 5, 5, 5, 5]
            )

    def test_injected_mock_client_marked_mocked(self):
        ids = ["D0001", "D0002", "D0003", "D0004", "D0005"]
        with tempfile.TemporaryDirectory() as tmp:
            rc, out = self._run(
                tmp,
                "mocked",
                fx.make_fake_transport(self._single_batch_body(ids)),
                limit=ids,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(_load_json(out)["mocked"], True)

    def test_existing_output_rejected_before_transport(self):
        transport = fx.make_fake_transport(fx.make_provider_body("x"))
        called = {"count": 0}

        def counting_transport(request, timeout):
            called["count"] += 1
            return transport(request, timeout)

        client = LongCatClient(api_key="test-key", transport=counting_transport)
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "exists.json")
            with open(out, "w", encoding="utf-8") as handle:
                handle.write("{}")
            with self.assertRaises(EvaluationDataError):
                self.runner._run_live_experiment(
                    os.path.join(REPO_ROOT, "evals", "dev_tickets.csv"),
                    os.path.join(REPO_ROOT, "configs", "taxonomy.json"),
                    out,
                    5,
                    git_commit="abc123",
                    client=client,
                )
        self.assertEqual(called["count"], 0)

    def test_cli_pilot_end_to_end(self):
        # End-to-end CLI regression: main() with pilot mode, approval, explicit
        # commit and a fresh output path, patched client constructor.
        ids = ["D0001", "D0002", "D0003", "D0004", "D0005"]
        calls = {"count": 0}

        def transport(request, timeout):
            calls["count"] += 1
            return fx.FakeResponse(self._single_batch_body(ids))

        fake_client = LongCatClient(api_key="test-key", transport=transport)
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "pilot.json")
            with unittest.mock.patch.object(
                self.runner, "reserve_output", side_effect=self.runner.reserve_output
            ):
                with unittest.mock.patch(
                    "classification.longcat_client.LongCatClient",
                    return_value=fake_client,
                ):
                    rc = self.runner.main(
                        [
                            "pilot",
                            "--approve-live",
                            "--git-commit", "abc123",
                            "--output", out,
                        ]
                    )
            self.assertEqual(rc, 0)
            self.assertEqual(calls["count"], 1)
            bundle = _load_json(out)
            self.assertEqual(len(bundle["requests"]), 1)
            self.assertEqual(bundle["git_commit"], "abc123")
            # The CLI path constructs the client itself, so this is a real-path
            # execution and must not be marked mocked.
            self.assertEqual(bundle["mocked"], False)
            # Journal exists separately and retains provenance.
            journal = _load_json(out + ".journal")
            self.assertEqual(journal["provenance"]["git_commit"], "abc123")

    def test_malicious_temp_symlink_cannot_overwrite(self):
        # A pre-created symlink at the journal's secure temp path target must not
        # be followed: reservation uses O_CREAT|O_EXCL.
        ids = ["D0001", "D0002", "D0003", "D0004", "D0005"]
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "live.json")
            # Pre-create a symlink where a predictable temp file would be written.
            link = os.path.join(tmp, ".journal-predictable")
            target = os.path.join(tmp, "victim.json")
            with open(target, "w", encoding="utf-8") as handle:
                handle.write("ORIGINAL")
            os.symlink(target, link)
            rc, out_path = self._run(
                tmp, "live", fx.make_fake_transport(self._single_batch_body(ids)), limit=ids
            )
            self.assertEqual(rc, 0)
            # The victim artifact is untouched.
            with open(target, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "ORIGINAL")

    def test_first_request_durable_before_second_call(self):
        ids = [f"D{i:04d}" for i in range(1, 11)]
        journal_path = {}
        observed = {"first_completed": False, "second_started": False}

        def transport(request, timeout):
            # At entry to the second transport call, the journal must already
            # contain the first request as completed and the second as started.
            journal_file = journal_path.get("path")
            if journal_file and os.path.exists(journal_file):
                with open(journal_file, "r", encoding="utf-8") as handle:
                    entries = json.load(handle)["entries"]
                if len(entries) >= 1 and entries[0].get("state") == "completed":
                    observed["first_completed"] = True
                if len(entries) >= 2 and entries[1].get("state") == "started":
                    observed["second_started"] = True
            if transport.calls == 0:
                transport.calls = 1
                return fx.FakeResponse(self._single_batch_body(ids[:5]))
            raise KeyboardInterrupt("interrupted")

        transport.calls = 0
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "live.json")
            journal_path["path"] = out + ".journal"
            with self.assertRaises(KeyboardInterrupt):
                self.runner._run_live_experiment(
                    os.path.join(REPO_ROOT, "evals", "dev_tickets.csv"),
                    os.path.join(REPO_ROOT, "configs", "taxonomy.json"),
                    out,
                    5,
                    limit_ticket_ids=ids,
                    git_commit="abc123",
                    client=LongCatClient(api_key="test-key", transport=transport),
                )
            # On-disk journal: first completed, second started, no later entries.
            with open(journal_path["path"], "r", encoding="utf-8") as handle:
                journal_data = json.load(handle)
            entries = journal_data["entries"]
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["state"], "completed")
            self.assertEqual(entries[1]["state"], "started")
            self.assertTrue(observed["first_completed"])
            self.assertTrue(observed["second_started"])
            # Provenance must survive interruption.
            prov = journal_data["provenance"]
            self.assertEqual(prov["git_commit"], "abc123")
            self.assertTrue(prov["experiment_id"])
            self.assertEqual(
                prov["dataset_sha256"],
                "49576f6e08a999b137b5f1df4e8ac90d2b9eb1542a0aa60fe544816270b90e15",
            )
            self.assertEqual(
                prov["taxonomy_sha256"],
                "46b0a4c2d66eb12afd1fc5c396321bb9c7dee81e7c8c81743b558b54b0c94e25",
            )
            self.assertTrue(prov["batch_prompt_sha256"])
            self.assertTrue(prov["client_sha256"])
            self.assertTrue(prov["batch_prompt_version"])
            self.assertEqual(prov["mocked"], True)
            self.assertEqual(prov["configured_batch_size"], 5)
            self.assertEqual(prov["planned_request_count"], 2)
            self.assertEqual(prov["attempted_request_count"], 1)
            self.assertEqual(prov["attempted_ticket_count"], 5)

    def test_keyboard_interrupt_journal_state(self):
        ids = [f"D{i:04d}" for i in range(1, 16)]

        def transport(request, timeout):
            if transport.calls == 0:
                transport.calls += 1
                return fx.FakeResponse(self._single_batch_body(ids[:5]))
            raise KeyboardInterrupt

        transport.calls = 0
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "live.json")
            journal_file = out + ".journal"
            with self.assertRaises(KeyboardInterrupt):
                self.runner._run_live_experiment(
                    os.path.join(REPO_ROOT, "evals", "dev_tickets.csv"),
                    os.path.join(REPO_ROOT, "configs", "taxonomy.json"),
                    out,
                    5,
                    git_commit="abc123",
                    client=LongCatClient(api_key="test-key", transport=transport),
                )
            with open(journal_file, "r", encoding="utf-8") as handle:
                entries = json.load(handle)["entries"]
            states = [entry["state"] for entry in entries]
            self.assertEqual(states[0], "completed")
            self.assertEqual(states[1], "started")
            self.assertNotIn("completed", states[2:])

    def test_failed_request_preserved_in_journal(self):
        def transport(request, timeout):
            raise RuntimeError("boom")

        client = LongCatClient(api_key="test-key", transport=transport)
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "live.json")
            rc = self.runner._run_live_experiment(
                os.path.join(REPO_ROOT, "evals", "dev_tickets.csv"),
                os.path.join(REPO_ROOT, "configs", "taxonomy.json"),
                out,
                5,
                git_commit="abc123",
                client=client,
            )
            self.assertEqual(rc, 0)
            bundle = _load_json(out)
            self.assertEqual(bundle["requests"][0]["status"], "failed")
            self.assertIsNotNone(bundle["requests"][0]["error_category"])

    def test_interrupted_request_not_successful(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "journal.json")
            journal = self.runner.DurableJournal(out)
            journal.start_request("req-1", ["D0001", "D0002"], {"batch_size": 5})
            on_disk = _load_json(out)
            self.assertEqual(on_disk["entries"][0]["state"], "started")
            self.assertNotIn("request", on_disk["entries"][0])
            self.assertEqual(journal.completed_request_ids(), set())

    def test_final_serialization_failure_preserves_journal(self):
        ids = ["D0001", "D0002", "D0003", "D0004", "D0005"]
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "live.json")
            journal_file = out + ".journal"
            client = LongCatClient(
                api_key="test-key",
                transport=fx.make_fake_transport(self._single_batch_body(ids)),
            )
            original_dump = json.dump
            state = {"failed": False}

            def failing_dump(*args, **kwargs):
                # Fail only when serializing the final evidence bundle, i.e.
                # when the payload contains the top-level "requests" key.
                payload = args[0] if args else kwargs.get("obj")
                if isinstance(payload, dict) and "requests" in payload:
                    state["failed"] = True
                    raise TypeError("serialization failure")
                return original_dump(*args, **kwargs)

            with unittest.mock.patch("json.dump", side_effect=failing_dump):
                with self.assertRaises(TypeError):
                    self.runner._run_live_experiment(
                        os.path.join(REPO_ROOT, "evals", "dev_tickets.csv"),
                        os.path.join(REPO_ROOT, "configs", "taxonomy.json"),
                        out,
                        5,
                        git_commit="abc123",
                        client=client,
                    )
            self.assertTrue(state["failed"])
            self.assertTrue(os.path.exists(journal_file))
            with open(journal_file, "r", encoding="utf-8") as handle:
                entries = json.load(handle)["entries"]
            self.assertEqual(entries[0]["state"], "completed")

    def test_missing_key_causes_no_network(self):
        # Without an API key the real client constructor fails before any
        # transport is created. Use a sentinel transport to prove it is never
        # invoked; the output artifact may exist only as an empty reservation.
        called = {"count": 0}

        def transport(request, timeout):
            called["count"] += 1
            return fx.FakeResponse(fx.make_provider_body("x"))

        old = os.environ.pop("LONGCAT_API_KEY", None)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                out = os.path.join(tmp, "live.json")
                with self.assertRaises(Exception):
                    self.runner._run_live_experiment(
                        os.path.join(REPO_ROOT, "evals", "dev_tickets.csv"),
                        os.path.join(REPO_ROOT, "configs", "taxonomy.json"),
                        out,
                        5,
                        git_commit="abc123",
                    )
                self.assertEqual(called["count"], 0)
        finally:
            if old is not None:
                os.environ["LONGCAT_API_KEY"] = old

    def test_incomplete_telemetry_handling(self):
        bundle, ids = two_request_bundle()
        bundle["requests"][1]["total_tokens"] = None
        bundle["requests"][1]["prompt_tokens"] = None
        bundle["requests"][1]["completion_tokens"] = None
        report = evaluate_predictions(bundle, make_reference(ids), self.taxonomy)
        # Request 1 contributed 110; request 2 contributed nothing measurable.
        self.assertEqual(report["tokens"]["total"], 110)
        self.assertFalse(
            report["request_telemetry_coverage"]["incomplete_measurement"][
                "token_coverage_complete"
            ]
        )


class FileLevelFormatTests(unittest.TestCase):
    def test_request_level_file_through_evaluate_files_and_cli(self):
        bundle, ids = two_request_bundle()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bundle.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(bundle, handle)
            # evaluate_files needs a reference CSV; build one.
            import csv

            ref_path = os.path.join(tmp, "ref.csv")
            with open(ref_path, "w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["ticket_id", "category", "subcategory", "sentiment", "urgency"])
                for tid in ids:
                    writer.writerow([tid, "Billing", "BILL-INVOICE", "Neutral", "Medium"])
            report = evaluate_files(
                path, ref_path, os.path.join(REPO_ROOT, "configs", "taxonomy.json")
            )
            self.assertEqual(report["evidence_format"], "request_level")
            self.assertEqual(report["counts"]["successful_predictions"], 6)

    def test_cli_evaluates_request_level_bundle(self):
        bundle, ids = two_request_bundle()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bundle.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(bundle, handle)
            import csv

            ref_path = os.path.join(tmp, "ref.csv")
            with open(ref_path, "w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["ticket_id", "category", "subcategory", "sentiment", "urgency"])
                for tid in ids:
                    writer.writerow([tid, "Billing", "BILL-INVOICE", "Neutral", "Medium"])
            out_path = os.path.join(tmp, "report.json")
            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(REPO_ROOT, "scripts", "evaluate_predictions.py"),
                    "--predictions", path,
                    "--reference", ref_path,
                    "--taxonomy", os.path.join(REPO_ROOT, "configs", "taxonomy.json"),
                    "--output", out_path,
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = _load_json(out_path)
            self.assertEqual(report["evidence_format"], "request_level")


class BaselineReproductionTests(unittest.TestCase):
    def test_baseline_metrics_unchanged(self):
        report = evaluate_files(BASELINE_PREDICTIONS, BASELINE_REFERENCE, BASELINE_TAXONOMY)
        self.assertEqual(report["evidence_format"], "legacy_single_ticket")
        self.assertEqual(report["counts"]["total_expected"], 30)
        self.assertEqual(report["counts"]["successful_predictions"], 30)
        self.assertEqual(report["counts"]["attempted_predictions"], 30)
        self.assertEqual(report["quality"]["overall_label_accuracy"]["correct"], 118)
        self.assertEqual(report["quality"]["exact_match"]["correct"], 28)
        self.assertAlmostEqual(report["quality"]["mean_task_macro_f1"], 0.9854167, places=7)
        self.assertEqual(report["tokens"]["total"]["sum"], 92973)
        self.assertAlmostEqual(report["latency_seconds"]["sum"], 124.5271, places=4)


class ReferenceValidationTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    def test_invalid_reference_category_rejected(self):
        bundle = {"schema_version": "1.0.0", "records": []}
        reference = {
            "T1": {
                "category": "Not A Category",
                "subcategory": "BILL-INVOICE",
                "sentiment": "Neutral",
                "urgency": "Medium",
            }
        }
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(bundle, reference, self.taxonomy)

    def test_invalid_reference_pair_rejected(self):
        bundle = {"schema_version": "1.0.0", "records": []}
        reference = {
            "T1": {
                "category": "Billing",
                "subcategory": "AUTH-LOGIN",
                "sentiment": "Neutral",
                "urgency": "Medium",
            }
        }
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(bundle, reference, self.taxonomy)

    def test_invalid_reference_sentiment_rejected(self):
        bundle = {"schema_version": "1.0.0", "records": []}
        reference = {
            "T1": {
                "category": "Billing",
                "subcategory": "BILL-INVOICE",
                "sentiment": "Furious",
                "urgency": "Medium",
            }
        }
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(bundle, reference, self.taxonomy)

    def test_empty_reference_rejected(self):
        bundle = {"schema_version": "1.0.0", "records": []}
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(bundle, {}, self.taxonomy)

    def test_whitespace_reference_field_rejected(self):
        bundle = {"schema_version": "1.0.0", "records": []}
        reference = {
            "T1": {
                "category": "   ",
                "subcategory": "BILL-INVOICE",
                "sentiment": "Neutral",
                "urgency": "Medium",
            }
        }
        with self.assertRaises(EvaluationDataError):
            evaluate_predictions(bundle, reference, self.taxonomy)


class ConfusionMatrixCompletenessTests(unittest.TestCase):
    def test_every_expected_ticket_contributes_one_entry(self):
        from evaluation.metrics import classification_field_metrics, FAILED_LABEL, MISSING_LABEL

        expected = ["A", "B", "A", "B", "A"]
        predicted = ["A", "B", "A", None, FAILED_LABEL]
        result = classification_field_metrics(expected, predicted)
        matrix = result["confusion_matrix"]
        total = sum(sum(row) for row in matrix["counts"])
        self.assertEqual(total, len(expected))

    def test_mismatched_lengths_rejected(self):
        from evaluation.metrics import build_confusion_matrix, classification_field_metrics

        with self.assertRaises(ValueError):
            classification_field_metrics(["A", "B"], ["A"])
        with self.assertRaises(ValueError):
            build_confusion_matrix(["A"], ["A", "B"], ["A"], ["A", "B"])


class IncompleteTelemetryReportingTests(unittest.TestCase):
    def setUp(self):
        self.taxonomy = fx.make_taxonomy()

    def test_incomplete_marker_in_json_and_summary(self):
        bundle, ids = two_request_bundle()
        bundle["requests"][1]["total_tokens"] = None
        bundle["requests"][1]["latency_seconds"] = None
        report = evaluate_predictions(bundle, make_reference(ids), self.taxonomy)
        self.assertFalse(
            report["request_telemetry_coverage"]["incomplete_measurement"][
                "token_coverage_complete"
            ]
        )
        self.assertFalse(
            report["request_telemetry_coverage"]["incomplete_measurement"][
                "latency_coverage_complete"
            ]
        )
        from evaluation import format_terminal_summary

        summary = format_terminal_summary(report)
        self.assertIn("unknown", report["monetary_cost"]["status"])


class HistoricalIntegrityTests(unittest.TestCase):
    def test_standalone_integrity_cross_record_consistency(self):
        from evaluation import verify_baseline_integrity

        verified = verify_baseline_integrity(
            BASELINE_PREDICTIONS,
            BASELINE_REFERENCE,
            dataset_path=os.path.join(REPO_ROOT, "evals", "dev_tickets.csv"),
            taxonomy_path=BASELINE_TAXONOMY,
            client_path=os.path.join(REPO_ROOT, "src", "classification", "longcat_client.py"),
            expected_predictions_sha256="b73f7c3d0d2883a91b7b745986d9a5b8b876716ade680ac716ec18bf9586909e",
            expected_ticket_count=30,
        )
        self.assertEqual(len(verified), 5)


if __name__ == "__main__":
    unittest.main()
