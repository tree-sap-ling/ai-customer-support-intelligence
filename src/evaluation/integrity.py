"""Evidence integrity verification for the development baseline.

This module is the gatekeeper for experimental evidence. It verifies that a
saved prediction bundle is complete, internally consistent and consistent with
the reference labels, the dataset, the taxonomy and the source client used to
produce it. It fails explicitly and loudly on any violation.

It is used by the offline evaluator and by tests. It never fabricates a
result: every claim is derived from the files on disk or rejected.

The expected SHA-256 of the frozen baseline evidence file is recorded here as
a verification constant. It is a checksum of the evidence artifact, not a
metric, and it is never used to compute any quality metric.
"""

from __future__ import annotations

import os
from typing import Dict, Optional

from .loader import (
    CLASSIFICATION_FIELDS,
    CONFIG_FIELDS,
    EvaluationDataError,
    read_prediction_bundle,
    read_reference_labels,
    sha256_file,
    validate_record_configuration,
)

# SHA-256 of the frozen baseline evidence file
# evals/results/dev_baseline_v1_0_0_predictions.json. This is an integrity
# constant for verification only; it is not a quality metric.
BASELINE_PREDICTIONS_SHA256 = (
    "b73f7c3d0d2883a91b7b745986d9a5b8b876716ade680ac716ec18bf9586909e"
)

# Historical provenance anchor: the source commit of the baseline evidence.
# Recorded so that historical source-client verification survives even if the
# current client changes. It is never used to replace the baseline's expected
# hashes.
BASELINE_SOURCE_COMMIT = "5152da1"

# SHA-256 of src/classification/longcat_client.py at the baseline source
# commit 5152da1. This is the historical client hash the baseline evidence was
# produced with; it is preserved even if the current client file changes.
BASELINE_CLIENT_SHA256 = (
    "e2c7eb59b6c33c6f3b9c4ba770084faaa5206c0cefb9e92800a69e84f68ad619"
)


def verify_baseline_integrity(
    predictions_path: str,
    reference_labels_path: str,
    *,
    dataset_path: Optional[str] = None,
    taxonomy_path: Optional[str] = None,
    client_path: Optional[str] = None,
    expected_predictions_sha256: Optional[str] = None,
    expected_dataset_sha256: Optional[str] = None,
    expected_reference_labels_sha256: Optional[str] = None,
    expected_taxonomy_sha256: Optional[str] = None,
    expected_client_sha256: Optional[str] = None,
    expected_ticket_count: Optional[int] = None,
) -> Dict[str, str]:
    """Verify the integrity of a saved prediction bundle and return its hashes.

    Every check is explicit and every violation raises
    :class:`EvaluationDataError`. The checks performed are:

    - the predictions file SHA-256 matches ``expected_predictions_sha256``
      when supplied;
    - the reference label file SHA-256 matches the bundle's declared
      ``reference_labels_sha256`` and ``expected_reference_labels_sha256``;
    - exactly ``expected_ticket_count`` unique ticket IDs are present when a
      count is supplied;
    - every prediction ticket ID exists in the reference labels and the sets
      are equal (no missing IDs, no unexpected IDs);
    - the bundle's recorded dataset, taxonomy and client hashes match the
      supplied expected values, and the on-disk files match the bundle when
      paths are supplied;
    - model, prompt version, taxonomy version, git commit, batch size and
      ``max_tokens`` are consistent across all records;
    - no record is mocked and no record failed;
    - the recorded ``git_commit`` matches the historical baseline source commit
      ``5152da1`` (provenance anchor);
    - the recorded source-client hash matches the historical client hash at the
      baseline source commit, preserved as :data:`BASELINE_CLIENT_SHA256`, so
      historical source-client verification survives a current-client change.

    Returns a dict of the verified hashes.
    """
    if not os.path.exists(predictions_path):
        raise EvaluationDataError(f"prediction bundle not found: {predictions_path}")
    if not os.path.exists(reference_labels_path):
        raise EvaluationDataError(
            f"reference label file not found: {reference_labels_path}"
        )

    predictions_sha = sha256_file(predictions_path)
    if (
        expected_predictions_sha256 is not None
        and predictions_sha != expected_predictions_sha256
    ):
        raise EvaluationDataError(
            "prediction bundle SHA-256 does not match the expected evidence hash"
        )

    bundle = read_prediction_bundle(predictions_path)
    records = bundle.get("records")
    if not isinstance(records, list) or not records:
        raise EvaluationDataError("prediction bundle contains no records")

    # --- reference labels -----------------------------------------------------
    reference = read_reference_labels(reference_labels_path)
    reference_labels_sha = sha256_file(reference_labels_path)

    declared_reference = bundle.get("reference_labels_sha256")
    if declared_reference is not None and declared_reference != reference_labels_sha:
        raise EvaluationDataError(
            "bundle reference_labels_sha256 does not match the reference label file"
        )
    if (
        expected_reference_labels_sha256 is not None
        and reference_labels_sha != expected_reference_labels_sha256
    ):
        raise EvaluationDataError(
            "reference label file SHA-256 does not match the expected hash"
        )

    # --- ticket identity and alignment ---------------------------------------
    prediction_ids = [record.get("ticket_id") for record in records]
    if any(not isinstance(ticket_id, str) or not ticket_id for ticket_id in prediction_ids):
        raise EvaluationDataError("a prediction record has an invalid ticket_id")
    if len(set(prediction_ids)) != len(prediction_ids):
        raise EvaluationDataError("prediction bundle contains duplicate ticket IDs")
    if expected_ticket_count is not None and len(prediction_ids) != expected_ticket_count:
        raise EvaluationDataError(
            f"expected {expected_ticket_count} prediction records, "
            f"found {len(prediction_ids)}"
        )

    missing = sorted(set(reference) - set(prediction_ids))
    unexpected = sorted(set(prediction_ids) - set(reference))
    if missing:
        raise EvaluationDataError(
            f"prediction bundle is missing {len(missing)} reference ticket(s): "
            f"{', '.join(missing[:5])}"
        )
    if unexpected:
        raise EvaluationDataError(
            f"prediction bundle contains {len(unexpected)} unexpected ticket(s): "
            f"{', '.join(unexpected[:5])}"
        )

    # --- experiment consistency and reality ----------------------------------
    for index, record in enumerate(records):
        # Validates required configuration presence, explicit mocked=false and
        # supported single-ticket batch size.
        validate_record_configuration(record, index)
        if record.get("status") != "success":
            raise EvaluationDataError(
                f"record {index} ({prediction_ids[index]}) is not a successful "
                "classification"
            )

    # Cross-record configuration consistency (standalone integrity check).
    baseline = records[0]
    for index, record in enumerate(records):
        for field in CONFIG_FIELDS:
            if record.get(field) != baseline.get(field):
                raise EvaluationDataError(
                    f"inconsistent experiment field {field!r} across records"
                )

    # --- historical provenance anchor ---------------------------------------
    recorded_commit = bundle.get("git_commit")
    if recorded_commit != BASELINE_SOURCE_COMMIT:
        raise EvaluationDataError(
            "bundle git_commit does not match the historical baseline source "
            f"commit {BASELINE_SOURCE_COMMIT}"
        )
    declared_client = bundle.get("client_sha256")
    if declared_client != BASELINE_CLIENT_SHA256:
        raise EvaluationDataError(
            "bundle client_sha256 does not match the historical baseline source "
            "client hash"
        )

    # --- hashes against the manifest / files ---------------------------------
    verified: Dict[str, str] = {
        "predictions_sha256": predictions_sha,
        "reference_labels_sha256": reference_labels_sha,
    }

    dataset_sha = _verify_external_hash(
        bundle,
        "dataset_sha256",
        dataset_path,
        expected_dataset_sha256,
        "dataset",
    )
    if dataset_sha is not None:
        verified["dataset_sha256"] = dataset_sha

    taxonomy_sha = _verify_external_hash(
        bundle,
        "taxonomy_sha256",
        taxonomy_path,
        expected_taxonomy_sha256,
        "taxonomy",
    )
    if taxonomy_sha is not None:
        verified["taxonomy_sha256"] = taxonomy_sha

    client_sha = _verify_external_hash(
        bundle,
        "client_sha256",
        client_path,
        expected_client_sha256,
        "source client",
    )
    if client_sha is not None:
        verified["client_sha256"] = client_sha

    return verified


def _verify_external_hash(
    bundle: dict,
    key: str,
    path: Optional[str],
    expected: Optional[str],
    label: str,
) -> Optional[str]:
    declared = bundle.get(key)
    if declared is None:
        raise EvaluationDataError(f"bundle is missing {key}")
    if expected is not None and declared != expected:
        raise EvaluationDataError(
            f"bundle {key} does not match the expected {label} hash"
        )
    if path is not None:
        if not os.path.exists(path):
            raise EvaluationDataError(f"{label} file not found: {path}")
        actual = sha256_file(path)
        if actual != declared:
            raise EvaluationDataError(
                f"{label} file hash does not match the bundle's {key}"
            )
        return actual
    return declared


__all__ = [
    "BASELINE_PREDICTIONS_SHA256",
    "BASELINE_SOURCE_COMMIT",
    "BASELINE_CLIENT_SHA256",
    "verify_baseline_integrity",
]
