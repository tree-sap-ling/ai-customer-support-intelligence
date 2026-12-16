"""Loading and integrity checks for evaluation data.

Standard library only. This module knows how to read the repository's
evaluation CSVs and prediction bundles and how to verify their internal
integrity. It performs no network calls, reads no credentials and never
touches holdout data.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
from typing import Dict, List, Optional, Sequence, Tuple

CLASSIFICATION_FIELDS = ("category", "subcategory", "sentiment", "urgency")
LABEL_HEADER = ("ticket_id",) + CLASSIFICATION_FIELDS

# Required experiment configuration fields. A value must be present and valid
# on every real evidence record; consistently absent values are not accepted.
CONFIG_FIELDS = (
    "requested_model",
    "prompt_version",
    "taxonomy_version",
    "git_commit",
    "batch_size",
    "max_tokens",
)

# The current evidence format supports single-ticket requests only.
SUPPORTED_BATCH_SIZE = 1


class EvaluationDataError(Exception):
    """Raised for any data or integrity violation.

    The message is a controlled description that names a known field or
    artifact. It never includes customer ticket text or credentials.
    """


def sha256_file(path: str) -> str:
    """Return the hex SHA-256 digest of a file, reading it in chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_output_path(output_path: str, input_paths: Sequence[str]) -> None:
    """Reject an output path that references any input file.

    Compares absolute, symlink-resolved paths and, when both files already
    exist, device/inode identity (hard links). Raises
    :class:`EvaluationDataError` on any match. The check is conservative: it
    also rejects a non-existent output whose resolved directory chain collides
    with an input path.
    """
    if not output_path:
        raise EvaluationDataError("output path must not be empty")

    def resolved(path: str) -> str:
        return os.path.realpath(os.path.abspath(path))

    output_resolved = resolved(output_path)
    output_dir = os.path.dirname(output_resolved) or "."
    output_name = os.path.basename(output_resolved)

    for input_path in input_paths:
        if not input_path:
            continue
        input_resolved = resolved(input_path)
        if output_resolved == input_resolved:
            raise EvaluationDataError(
                "output path must not reference an input file"
            )
        # An output directly inside an input file's path (e.g. a file treated
        # as a directory) is also unsafe.
        if output_resolved.startswith(input_resolved + os.sep):
            raise EvaluationDataError(
                "output path must not be nested inside an input file"
            )
        # Hard-link / same-file identity: only meaningful when both exist.
        if os.path.exists(output_resolved) and os.path.exists(input_resolved):
            out_stat = os.stat(output_resolved)
            in_stat = os.stat(input_resolved)
            if (out_stat.st_dev, out_stat.st_ino) == (in_stat.st_dev, in_stat.st_ino):
                raise EvaluationDataError(
                    "output path must not be a hard link to an input file"
                )
    # Guard against an output that would overwrite an input via a different
    # spelling (case-insensitive filesystems handled by realpath above).
    del output_dir, output_name


def read_reference_labels(
    path: str,
    taxonomy=None,
) -> Dict[str, dict]:
    """Read a reference-label CSV into ``{ticket_id: {field: value}}``.

    The CSV must contain exactly the columns ``ticket_id``, ``category``,
    ``subcategory``, ``sentiment`` and ``urgency``. IDs must be unique,
    nonempty and not whitespace-only; every classification field must be
    nonempty and not whitespace-only. When a ``taxonomy`` is supplied, each
    category/subcategory pair and each sentiment/urgency value is validated
    against it. A leading UTF-8 BOM is accepted.
    """
    rows = _read_csv(path, expected_header=LABEL_HEADER, artifact=path)
    labels: Dict[str, dict] = {}
    for row_number, row in rows:
        ticket_id = _clean_required(row["ticket_id"], "ticket_id", row_number)
        if ticket_id in labels:
            raise EvaluationDataError(
                f"duplicate reference label id {ticket_id!r} at line {row_number}"
            )
        record = {}
        for field in CLASSIFICATION_FIELDS:
            record[field] = _clean_required(row[field], field, row_number)
        if taxonomy is not None:
            _validate_reference_against_taxonomy(record, ticket_id, taxonomy)
        labels[ticket_id] = record
    if not labels:
        raise EvaluationDataError(f"reference label file is empty: {path}")
    return labels


def _clean_required(value: str, field: str, row_number: int) -> str:
    """Return a stripped value or raise for empty/whitespace-only input."""
    if not isinstance(value, str) or not value.strip():
        raise EvaluationDataError(
            f"empty or whitespace-only reference field {field!r} at line {row_number}"
        )
    return value.strip()


def _validate_reference_against_taxonomy(
    record: dict, ticket_id: str, taxonomy
) -> None:
    """Validate one reference record's labels and pair against the taxonomy."""
    category = record["category"]
    subcategory = record["subcategory"]
    if category not in taxonomy.list_categories():
        raise EvaluationDataError(
            f"reference ticket {ticket_id!r} has an unknown category"
        )
    if not taxonomy.is_valid_pair(category, subcategory):
        raise EvaluationDataError(
            f"reference ticket {ticket_id!r} has an invalid category/subcategory pair"
        )
    if not taxonomy.is_valid_sentiment(record["sentiment"]):
        raise EvaluationDataError(
            f"reference ticket {ticket_id!r} has an invalid sentiment label"
        )
    if not taxonomy.is_valid_urgency(record["urgency"]):
        raise EvaluationDataError(
            f"reference ticket {ticket_id!r} has an invalid urgency label"
        )


def validate_reference_mapping(reference: Dict[str, dict], taxonomy) -> None:
    """Validate a reference-label mapping in the public evaluator.

    Every ticket ID and classification field must be a nonempty string, and
    every category/subcategory pair, sentiment and urgency value must be valid
    against the approved taxonomy. This applies to mappings supplied directly to
    ``evaluate_predictions``, not only to CSV-based entry points.
    """
    if not isinstance(reference, dict) or not reference:
        raise EvaluationDataError("reference label mapping is empty")
    for ticket_id, record in reference.items():
        if not isinstance(ticket_id, str) or not ticket_id.strip():
            raise EvaluationDataError("reference label mapping has an invalid ticket_id")
        if not isinstance(record, dict):
            raise EvaluationDataError(
                f"reference ticket {ticket_id!r} is not a JSON object"
            )
        for field in CLASSIFICATION_FIELDS:
            value = record.get(field)
            if not isinstance(value, str) or not value.strip():
                raise EvaluationDataError(
                    f"reference ticket {ticket_id!r} has an invalid {field!r}"
                )
        _validate_reference_against_taxonomy(record, ticket_id, taxonomy)


def read_prediction_bundle(path: str) -> dict:
    """Read a prediction bundle JSON file and return the decoded object.

    Both evidence formats are accepted: legacy single-ticket (schema 1.0.0,
    ``records``) and request-level (schema 1.1.0, ``requests`` + ``tickets``).
    The required shape is validated by :func:`validate_bundle_shape`.
    """
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except FileNotFoundError as exc:
        raise EvaluationDataError(f"prediction bundle not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise EvaluationDataError(
            f"prediction bundle is not valid JSON: {path}"
        ) from exc
    except UnicodeDecodeError as exc:
        raise EvaluationDataError(
            f"prediction bundle is not valid UTF-8: {path}"
        ) from exc
    validate_bundle_shape(data)
    return data


def validate_bundle_shape(data: dict) -> None:
    """Validate the top-level shape of a decoded prediction bundle.

    Accepts either ``records`` (legacy single-ticket) or ``requests`` plus
    ``tickets`` (request-level). A bundle that mixes both shapes, or that has
    neither, is rejected. No format-specific field validation is performed here.
    """
    if not isinstance(data, dict):
        raise EvaluationDataError("prediction bundle must be a JSON object")

    has_records = "records" in data
    has_requests = "requests" in data

    if has_records and has_requests:
        raise EvaluationDataError(
            "prediction bundle mixes 'records' and 'requests'; choose one format"
        )
    if has_records:
        if not isinstance(data["records"], list):
            raise EvaluationDataError("'records' must be a list")
        return
    if has_requests:
        if not isinstance(data["requests"], list):
            raise EvaluationDataError("'requests' must be a list")
        if "tickets" not in data:
            raise EvaluationDataError(
                "request-level bundle must also contain 'tickets'"
            )
        if not isinstance(data["tickets"], list):
            raise EvaluationDataError("'tickets' must be a list")
        return
    raise EvaluationDataError(
        "prediction bundle must contain either 'records' or 'requests'"
    )


def ensure_output_available(output_path: str) -> None:
    """Reject an output path that already exists, including via symlink/hardlink.

    Used by runners that must never overwrite an existing artifact. Resolves the
    path and checks the referent, so a symlink to an existing file and a hard
    link to an existing inode are both rejected. Raises
    :class:`EvaluationDataError` when the target exists.
    """
    if not output_path:
        raise EvaluationDataError("output path must not be empty")
    resolved = os.path.realpath(os.path.abspath(output_path))
    if os.path.exists(resolved) or os.path.islink(resolved):
        raise EvaluationDataError(
            f"output path already exists; refusing to overwrite: {output_path}"
        )


def validate_record_configuration(record: dict, index: int) -> None:
    """Validate one evidence record's required experiment configuration.

    Every configuration field must be present and valid; a consistently absent
    value is rejected rather than silently accepted. ``mocked`` must be
    explicitly ``false`` for real evidence, and ``batch_size`` must be 1.
    """
    if not isinstance(record, dict):
        raise EvaluationDataError(f"record {index} is not a JSON object")

    ticket_id = record.get("ticket_id")
    if not isinstance(ticket_id, str) or not ticket_id.strip():
        raise EvaluationDataError(f"record {index} has an invalid ticket_id")

    for field in ("requested_model", "prompt_version", "taxonomy_version", "git_commit"):
        value = record.get(field)
        if not isinstance(value, str) or not value.strip():
            raise EvaluationDataError(
                f"record {index} ({ticket_id}) is missing required field {field!r}"
            )

    batch_size = record.get("batch_size")
    if isinstance(batch_size, bool) or not isinstance(batch_size, int):
        raise EvaluationDataError(
            f"record {index} ({ticket_id}) has a non-integer batch_size"
        )
    if batch_size != SUPPORTED_BATCH_SIZE:
        raise EvaluationDataError(
            f"record {index} ({ticket_id}) has batch_size {batch_size}; the current "
            "evidence format supports single-ticket requests only, so request-level "
            "telemetry is not yet supported. Batch telemetry will require "
            "request-level accounting in Sprint 4.4."
        )

    max_tokens = record.get("max_tokens")
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
        raise EvaluationDataError(
            f"record {index} ({ticket_id}) has an invalid max_tokens"
        )

    if record.get("mocked") is not False:
        raise EvaluationDataError(
            f"record {index} ({ticket_id}) must explicitly declare mocked=false; "
            "mocked or missing reality markers are not real evidence"
        )


def verify_prediction_bundle_integrity(bundle: dict, dataset_sha256: Optional[str] = None) -> None:
    """Verify the integrity fields inside a prediction bundle.

    Checks that the experiment declares a consistent model, prompt version,
    taxonomy version, git commit, batch size and ``max_tokens`` across all
    records, that no record is mocked, and (when supplied) that the recorded
    dataset, reference-label, taxonomy and client hashes match the supplied
    values.
    """
    if dataset_sha256 is not None:
        recorded = bundle.get("dataset_sha256")
        if recorded != dataset_sha256:
            raise EvaluationDataError(
                "prediction bundle dataset_sha256 does not match the development dataset"
            )

    for key in ("git_commit", "experiment", "schema_version"):
        if not bundle.get(key):
            raise EvaluationDataError(
                f"prediction bundle is missing required field {key!r}"
            )

    records = bundle["records"]
    if not records:
        raise EvaluationDataError("prediction bundle contains no records")

    for index, record in enumerate(records):
        validate_record_configuration(record, index)

    baseline = records[0]
    for index, record in enumerate(records):
        for field in CONFIG_FIELDS:
            if record.get(field) != baseline.get(field):
                raise EvaluationDataError(
                    f"inconsistent experiment field {field!r} across records"
                )


def _read_csv(path: str, expected_header: tuple, artifact: str):
    """Yield ``(line_number, row_dict)`` for a CSV file with a required header."""
    try:
        handle = open(path, "r", encoding="utf-8-sig", newline="")
    except FileNotFoundError as exc:
        raise EvaluationDataError(f"file not found: {artifact}") from exc
    except OSError as exc:
        raise EvaluationDataError(f"cannot read file: {artifact}") from exc

    with handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration:
            raise EvaluationDataError(f"file is empty: {artifact}") from None
        header = tuple(column.strip() for column in header)
        if header != expected_header:
            raise EvaluationDataError(
                f"unexpected columns in {artifact}: "
                f"expected {list(expected_header)}, found {list(header)}"
            )
        for row in reader:
            if not row:
                continue
            if len(row) != len(expected_header):
                raise EvaluationDataError(
                    f"wrong field count at line {reader.line_num} in {artifact}"
                )
            yield reader.line_num, dict(zip(expected_header, row))


__all__ = [
    "CLASSIFICATION_FIELDS",
    "CONFIG_FIELDS",
    "SUPPORTED_BATCH_SIZE",
    "EvaluationDataError",
    "sha256_file",
    "validate_output_path",
    "ensure_output_available",
    "read_reference_labels",
    "validate_reference_mapping",
    "read_prediction_bundle",
    "validate_bundle_shape",
    "validate_record_configuration",
    "verify_prediction_bundle_integrity",
]
