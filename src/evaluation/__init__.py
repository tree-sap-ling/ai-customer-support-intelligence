"""Reusable, deterministic, offline evaluation harness.

Public interface:

- :func:`evaluate_predictions` — evaluate a decoded prediction bundle against
  reference labels and an approved taxonomy (legacy or request-level format).
- :func:`evaluate_files` — load the evidence files and evaluate them.
- :func:`format_terminal_summary` — concise human-readable summary.
- :func:`write_report` — write the machine-readable JSON report.
- :func:`verify_baseline_integrity` — verify evidence integrity before use.
- :func:`validate_output_path` — reject unsafe report output paths.

Standard library only. Independent of the LongCat client, the network and any
credentials.
"""

from __future__ import annotations

from .evaluator import (
    REPORT_SCHEMA_VERSION,
    evaluate_files,
    evaluate_predictions,
    format_terminal_summary,
    write_report,
)
from .integrity import (
    BASELINE_CLIENT_SHA256,
    BASELINE_PREDICTIONS_SHA256,
    BASELINE_SOURCE_COMMIT,
    verify_baseline_integrity,
)
from .loader import (
    EvaluationDataError,
    validate_output_path,
)

__all__ = [
    "REPORT_SCHEMA_VERSION",
    "BASELINE_PREDICTIONS_SHA256",
    "BASELINE_SOURCE_COMMIT",
    "BASELINE_CLIENT_SHA256",
    "EvaluationDataError",
    "evaluate_predictions",
    "evaluate_files",
    "format_terminal_summary",
    "write_report",
    "verify_baseline_integrity",
    "validate_output_path",
]
