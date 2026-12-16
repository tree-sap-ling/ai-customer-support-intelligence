#!/usr/bin/env python3
"""Controlled batch-size experiment runner.

Standard library only. No network calls unless a live mode is explicitly
approved. Never reads or prints credentials.

Modes:

* ``prepare`` (default) -- deterministic ticket ordering, grouping and planned
  request counts, written to a JSON plan. No API calls, no credentials.
* ``pilot`` -- exactly one batch request over D0001..D0005, using the batch-5
  configuration. Evidence is saved separately. Gated by ``--approve-live`` and
  an explicit ``--git-commit``.
* ``remainder`` -- exactly five batch-5 requests over D0006..D0030, with the
  same configuration as the pilot. Evidence is saved separately. Gated like
  ``pilot``. No automatic resume or retry.
* ``run-live`` -- executes real LongCat requests for a configured batch size
  over the development dataset. Gated like ``pilot``.

Durability model (per request, strictly sequential):

1. generate one request ID;
2. persist and fsync that request's ``started`` entry;
3. call ``classify_tickets`` for that chunk only, with the original configured
   batch size and the supplied request ID;
4. immediately persist and fsync its request and ticket outcomes;
5. only then proceed to the next chunk.

An interruption during request N leaves requests 1..N-1 completed on disk,
request N started, and later requests not started.

Output safety:

- artifacts are reserved exclusively before transport execution using secure
  temporary creation (``O_CREAT | O_EXCL``), never a predictable ``.tmp`` opened
  with mode ``w``;
- existing files and symlinks are rejected;
- the durable journal and the final evidence artifact are separate files; the
  journal is never truncated to write the final bundle, and it is preserved if
  final serialization fails.

Reality and provenance:

- injected test clients produce ``mocked=true``; only the actual live path
  produces ``mocked=false``;
- live CLI execution requires an explicit reviewed ``--git-commit``; the
  historical single-ticket commit is never used as a default;
- experiment provenance (experiment ID, source commit, hashes, configuration,
  planned scope) is persisted before the first API call.

No automatic retries, fallback, resume, concurrency or caching.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import uuid
from typing import List, Optional, Sequence

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from classification.batch_orchestrator import (  # noqa: E402
    SUPPORTED_BATCH_SIZES,
    classify_tickets,
)
from data import read_tickets  # noqa: E402
from evaluation.loader import (  # noqa: E402
    EvaluationDataError,
    sha256_file,
)
from taxonomy import load_taxonomy  # noqa: E402

DEFAULT_TICKETS = os.path.join(REPO_ROOT, "evals", "dev_tickets.csv")
DEFAULT_TAXONOMY = os.path.join(REPO_ROOT, "configs", "taxonomy.json")
DEFAULT_CLIENT = os.path.join(REPO_ROOT, "src", "classification", "longcat_client.py")
DEFAULT_BATCH_PROMPT = os.path.join(
    REPO_ROOT, "src", "classification", "batch_prompt_builder.py"
)

# Committed baseline provenance (from the frozen evidence manifest).
EXPECTED_DATASET_SHA256 = "49576f6e08a999b137b5f1df4e8ac90d2b9eb1542a0aa60fe544816270b90e15"
EXPECTED_TAXONOMY_SHA256 = "46b0a4c2d66eb12afd1fc5c396321bb9c7dee81e7c8c81743b558b54b0c94e25"
BASELINE_SOURCE_COMMIT = "5152da1"

# Planned max_tokens / timeout proposals per batch size. Proposals only;
# provider limits are NOT verified. Documented in docs/EXPERIMENTS.md.
PROPOSED_MAX_TOKENS = {1: 1024, 5: 4096, 10: 8192, 20: 16384}
PROPOSED_TIMEOUT_SECONDS = {1: 30.0, 5: 60.0, 10: 90.0, 20: 120.0}

# The five-ticket pilot uses the batch-5 configuration.
PILOT_BATCH_SIZE = 5
PILOT_TICKET_IDS = ["D0001", "D0002", "D0003", "D0004", "D0005"]
REMAINDER_TICKET_IDS = [f"D{i:04d}" for i in range(6, 31)]

LIVE_MODES = ("pilot", "remainder", "run-live")


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def plan_grouping(ticket_ids: Sequence[str], batch_size: int) -> List[List[str]]:
    """Return deterministic ticket-id groups of at most ``batch_size``."""
    return [
        list(ticket_ids[i : i + batch_size])
        for i in range(0, len(ticket_ids), batch_size)
    ]


def build_plan(ticket_ids: Sequence[str]) -> dict:
    """Build the deterministic experiment plan for all supported batch sizes."""
    return {
        "experiment": "development_batch_size_comparison",
        "dataset": "development",
        "ticket_count": len(ticket_ids),
        "ticket_ids": list(ticket_ids),
        "ordering": "deterministic: development ticket file order",
        "batch_sizes": {
            str(size): {
                "planned_request_count": len(plan_grouping(ticket_ids, size)),
                "final_batch_size": (
                    len(ticket_ids) - (len(plan_grouping(ticket_ids, size)) - 1) * size
                ),
                "groups": plan_grouping(ticket_ids, size),
                "proposed_max_tokens": PROPOSED_MAX_TOKENS[size],
                "proposed_timeout_seconds": PROPOSED_TIMEOUT_SECONDS[size],
                "provider_limits_verified": False,
            }
            for size in SUPPORTED_BATCH_SIZES
        },
        "pilot": {
            "batch_size": PILOT_BATCH_SIZE,
            "ticket_ids": list(PILOT_TICKET_IDS),
            "planned_request_count": 1,
            "same_configuration_as": "batch_5",
        },
        "remainder": {
            "batch_size": PILOT_BATCH_SIZE,
            "ticket_ids": list(REMAINDER_TICKET_IDS),
            "planned_request_count": len(plan_grouping(REMAINDER_TICKET_IDS, PILOT_BATCH_SIZE)),
            "same_configuration_as": "pilot",
        },
        "control": {
            "batch_size": 1,
            "source": "evals/results/dev_baseline_v1_0_0_predictions.json",
            "note": "reuse the frozen 30-ticket batch-1 baseline as control",
        },
        "retries": False,
        "caching": False,
        "concurrency": False,
    }


# --- secure output reservation ---------------------------------------------

def _existing_artifact_error(path: str) -> Optional[str]:
    """Return a controlled reason when ``path`` is unsafe, else ``None``.

    Uses ``O_CREAT | O_EXCL`` so the check and the reservation are atomic and a
    symlink (including a dangling one) can never be followed or replaced.
    """
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return "output path already exists; refusing to overwrite"
    except OSError as exc:
        return f"output path cannot be reserved: {exc.__class__.__name__}"
    os.close(fd)
    return None


def reserve_output(path: str) -> None:
    """Reserve ``path`` exclusively or raise :class:`EvaluationDataError`."""
    if not path:
        raise EvaluationDataError("output path must not be empty")
    reason = _existing_artifact_error(path)
    if reason is not None:
        raise EvaluationDataError(reason)


def _write_json_exclusive(path: str, payload: dict) -> None:
    """Write JSON to an already-reserved path without replacing an artifact."""
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, allow_nan=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())


class DurableJournal:
    """Durable request journal backed by a separate file.

    Each flush rewrites the journal in a secure temporary file in the same
    directory and atomically replaces the journal path. The journal is only
    ever replaced by a complete rewrite; it is never truncated in place to
    build the final evidence bundle. Provenance is part of the journal state
    and is included in every rewrite.
    """

    def __init__(self, path: str):
        self.path = path
        self.entries: List[dict] = []
        self.provenance: dict = {}

    def _fsync_directory(self) -> None:
        """Fsync the parent directory so the rename is durable on Linux."""
        directory = os.path.dirname(os.path.abspath(self.path)) or "."
        try:
            fd = os.open(directory, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)

    def _flush(self) -> None:
        directory = os.path.dirname(os.path.abspath(self.path)) or "."
        fd, tmp = tempfile.mkstemp(prefix=".journal-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(
                    {"entries": self.entries, "provenance": self.provenance},
                    handle,
                    indent=2,
                    allow_nan=False,
                )
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.path)
            self._fsync_directory()
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def start_request(self, request_id: str, requested_ticket_ids: Sequence[str], config: dict) -> None:
        """Persist and fsync the started state before any API call."""
        self.entries.append(
            {
                "request_id": request_id,
                "requested_ticket_ids": list(requested_ticket_ids),
                "state": "started",
                "started_utc": _utc_now(),
                "config": dict(config),
            }
        )
        self._flush()

    def complete_request(self, request_record: dict, ticket_records: Sequence[dict]) -> None:
        """Persist and fsync a completed or failed request and its outcomes."""
        request_id = request_record["request_id"]
        for entry in self.entries:
            if entry["request_id"] == request_id:
                entry["state"] = "completed"
                entry["completed_utc"] = _utc_now()
                entry["request"] = request_record
                entry["tickets"] = list(ticket_records)
                break
        else:
            raise RuntimeError("cannot complete unknown request")
        self._flush()

    def load(self) -> List[dict]:
        with open(self.path, "r", encoding="utf-8") as handle:
            return json.load(handle)["entries"]

    def completed_request_ids(self) -> set:
        return {
            entry["request_id"]
            for entry in self.entries
            if entry.get("state") == "completed"
        }


def _verify_development_provenance(tickets_path: str, taxonomy_path: str) -> dict:
    """Verify dataset and taxonomy hashes against the committed baseline."""
    dataset_sha = sha256_file(tickets_path)
    taxonomy_sha = sha256_file(taxonomy_path)
    if dataset_sha != EXPECTED_DATASET_SHA256:
        raise EvaluationDataError(
            "development dataset SHA-256 does not match the committed baseline"
        )
    if taxonomy_sha != EXPECTED_TAXONOMY_SHA256:
        raise EvaluationDataError(
            "taxonomy SHA-256 does not match the committed baseline"
        )
    return {"dataset_sha256": dataset_sha, "taxonomy_sha256": taxonomy_sha}


def _select_tickets(tickets_path: str, limit_ticket_ids: Sequence[str]) -> list:
    """Return exactly the requested tickets, in the requested order."""
    tickets = read_tickets(tickets_path)
    allowed = set(limit_ticket_ids)
    selected = [ticket for ticket in tickets if ticket.ticket_id in allowed]
    if [ticket.ticket_id for ticket in selected] != list(limit_ticket_ids):
        raise EvaluationDataError(
            "ticket selection does not match the approved ticket IDs"
        )
    return selected


def _journal_path(output_path: str) -> str:
    return output_path + ".journal"


def _run_live_experiment(
    tickets_path: str,
    taxonomy_path: str,
    output_path: str,
    batch_size: int,
    limit_ticket_ids: Optional[Sequence[str]] = None,
    git_commit: Optional[str] = None,
    client=None,
) -> int:
    """Execute a batch experiment strictly sequentially with durable journaling.

    ``client`` may be injected for offline testing; an injected client marks the
    evidence ``mocked=true``. When omitted a real LongCatClient is constructed
    and the evidence is ``mocked=false``.
    """
    injected = client is not None
    journal_path = _journal_path(output_path)

    # Reserve both artifacts exclusively before any transport is constructed.
    reserve_output(output_path)
    reserve_output(journal_path)

    provenance = _verify_development_provenance(tickets_path, taxonomy_path)
    taxonomy = load_taxonomy(taxonomy_path)
    tickets = _select_tickets(tickets_path, limit_ticket_ids) if limit_ticket_ids else read_tickets(tickets_path)

    if client is None:
        from classification.longcat_client import LongCatClient

        client = LongCatClient(
            max_tokens=PROPOSED_MAX_TOKENS[batch_size],
            timeout_seconds=PROPOSED_TIMEOUT_SECONDS[batch_size],
        )

    config = {
        "model": getattr(client, "model", "LongCat-2.0"),
        "batch_size": batch_size,
        "max_tokens": getattr(client, "max_tokens", PROPOSED_MAX_TOKENS[batch_size]),
        "timeout_seconds": getattr(
            client, "timeout_seconds", PROPOSED_TIMEOUT_SECONDS[batch_size]
        ),
        "prompt_version": "1.0.0-batch",
        "taxonomy_version": taxonomy.version,
    }

    ticket_ids = [ticket.ticket_id for ticket in tickets]
    groups = plan_grouping(ticket_ids, batch_size)
    experiment_id = uuid.uuid4().hex
    started_utc = _utc_now()

    journal = DurableJournal(journal_path)
    # Provenance is part of the journal state and is included in every rewrite.
    journal.provenance = {
        "experiment_id": experiment_id,
        "started_utc": started_utc,
        "git_commit": git_commit,
        "dataset_sha256": provenance["dataset_sha256"],
        "taxonomy_sha256": provenance["taxonomy_sha256"],
        "batch_prompt_version": config["prompt_version"],
        "batch_prompt_sha256": sha256_file(DEFAULT_BATCH_PROMPT),
        "client_sha256": sha256_file(DEFAULT_CLIENT),
        "requested_model": config["model"],
        "configured_batch_size": config["batch_size"],
        "max_tokens": config["max_tokens"],
        "timeout_seconds": config["timeout_seconds"],
        "planned_request_count": len(groups),
        "planned_ticket_count": len(tickets),
        "attempted_request_count": 0,
        "attempted_ticket_count": 0,
        "mocked": bool(injected),
    }
    # Persist provenance before the first API call.
    journal._flush()

    # Strictly sequential per-request execution.
    for chunk, group in zip(
        (tickets[i : i + batch_size] for i in range(0, len(tickets), batch_size)),
        groups,
    ):
        request_id = uuid.uuid4().hex
        journal.start_request(request_id, group, config)
        outcome = classify_tickets(
            chunk,
            taxonomy,
            client,
            batch_size=batch_size,
            request_ids=[request_id],
        )
        request = outcome.requests[0]
        ticket_records = [
            prediction.to_dict() for prediction in outcome.predictions
        ]
        journal.complete_request(request.to_dict(), ticket_records)
        # Persist actual attempted scope alongside planned scope.
        journal.provenance["attempted_request_count"] += 1
        journal.provenance["attempted_ticket_count"] += len(group)
        journal._flush()

    # Build the final evidence artifact from the durable journal. The journal is
    # preserved if serialization fails.
    requests = [entry["request"] for entry in journal.entries if "request" in entry]
    tickets_out = []
    for entry in journal.entries:
        tickets_out.extend(entry.get("tickets", []))

    bundle = {
        "schema_version": "1.1.0",
        "experiment": "development_batch_size_comparison",
        **journal.provenance,
        "attempted_ticket_count": journal.provenance["attempted_ticket_count"],
        "requests": requests,
        "tickets": tickets_out,
        "completed_utc": _utc_now(),
    }
    _write_json_exclusive(output_path, bundle)
    print(f"Live evidence written to: {output_path}")
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare, pilot, remainder or run the batch-size experiment."
    )
    parser.add_argument(
        "mode",
        choices=["prepare", "pilot", "remainder", "run-live"],
        default="prepare",
        nargs="?",
    )
    parser.add_argument("--tickets", default=DEFAULT_TICKETS)
    parser.add_argument("--taxonomy", default=DEFAULT_TAXONOMY)
    parser.add_argument("--output", help="Plan or evidence output path.")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=5,
        choices=list(SUPPORTED_BATCH_SIZES),
        help="Batch size for run-live mode.",
    )
    parser.add_argument(
        "--git-commit",
        default=None,
        help="Exact reviewed source Git commit (required for live modes).",
    )
    parser.add_argument(
        "--approve-live",
        action="store_true",
        help="Explicitly approve a real live API experiment.",
    )
    return parser


def main(argv=None) -> int:
    args = _parser().parse_args(argv)

    if args.mode in LIVE_MODES:
        if not args.approve_live:
            print(
                "LIVE MODE REFUSED: pass --approve-live; live experiments require "
                "explicit Product Owner approval.",
                file=sys.stderr,
            )
            return 2
        if not args.output:
            print("LIVE MODE requires --output.", file=sys.stderr)
            return 2
        if not args.git_commit:
            print(
                "LIVE MODE REFUSED: pass --git-commit with the exact reviewed "
                "source commit; the historical commit is never a default.",
                file=sys.stderr,
            )
            return 2

        if args.mode == "pilot":
            batch_size, limit = PILOT_BATCH_SIZE, PILOT_TICKET_IDS
        elif args.mode == "remainder":
            batch_size, limit = PILOT_BATCH_SIZE, REMAINDER_TICKET_IDS
        else:
            batch_size, limit = args.batch_size, None

        try:
            # Reservation happens exclusively inside _run_live_experiment(),
            # the single authoritative location, before any transport is built.
            return _run_live_experiment(
                args.tickets,
                args.taxonomy,
                args.output,
                batch_size,
                limit_ticket_ids=limit,
                git_commit=args.git_commit,
            )
        except EvaluationDataError as exc:
            print(f"LIVE EXPERIMENT REFUSED: {exc}", file=sys.stderr)
            return 2
        except Exception as exc:  # noqa: BLE001 - controlled message, no secrets
            print(f"LIVE EXPERIMENT FAILED: {type(exc).__name__}", file=sys.stderr)
            return 3

    # prepare mode
    tickets = read_tickets(args.tickets)
    ticket_ids = [ticket.ticket_id for ticket in tickets]
    plan = build_plan(ticket_ids)
    if args.output:
        try:
            reserve_output(args.output)
        except EvaluationDataError as exc:
            print(f"OUTPUT UNAVAILABLE: {exc}", file=sys.stderr)
            return 2
        _write_json_exclusive(args.output, plan)
        print(f"Experiment plan written to: {args.output}")
    else:
        print(json.dumps(plan, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
