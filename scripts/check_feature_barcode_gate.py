#!/usr/bin/env python3
"""Gate feature-barcode smoke and public assignment evidence lanes."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate_common as gc

ROOT = gc.ROOT
RAW = ROOT / "benchmarks" / "raw" / "feature_barcode.csv"
REPORT = ROOT / "docs" / "benchmarks" / "feature_barcode" / "README.md"

SMOKE_CONFIG = gc.SmokeGateConfig(
    tool="dotmatch_count",
    workflow="synthetic_feature_barcode_fixture",
    missing_message="missing successful synthetic feature-barcode smoke row",
    mismatch_message="feature-barcode smoke row requires zero validation mismatches",
    checks=(
        gc.positive_int("assigned_unique", "feature-barcode smoke row must assign at least one feature barcode"),
        gc.positive_int("ambiguous_reads", "feature-barcode smoke row must include an ambiguous-read diagnostic"),
        gc.positive_int("unmatched_reads", "feature-barcode smoke row must include an unmatched-read diagnostic"),
        gc.command_contains("dotmatch count", "feature-barcode smoke row must record the dotmatch count command"),
    ),
)

PUBLIC_CONFIG = gc.PublicGateConfig(
    workflow="public_10x_totalseq_b_feature_barcode",
    dataset_label="10x feature-barcode",
    public_label="feature-barcode",
    baseline_tool="exact_slice_hash",
    baseline_label="exact-slice",
    benchmark_script="bench_feature_barcode.py",
    assigned_unique_message="public feature-barcode rows must assign at least one read",
    window_message="public feature-barcode rows must use the 10x fixed window start 10 length 15",
    require_metric=True,
    expected_window=("10", "15"),
)

REPORT_CONFIG = gc.ReportGateConfig(
    label="feature-barcode",
    required_phrases=(
        "Feature reference pattern: `^NNNNNNNNNN(BC)NNNNNNNNN`",
        "DotMatch uses `--target-start 10 --target-length 15`",
        "validates per-read assignment semantics, not Cell Ranger cell/UMI quantification",
        "public 10x lane supports only per-read assignment against the documented Feature Barcode reference window",
        "Broader CITE-seq, cell-hashing, or cell-level quantification comparisons require public comparator output",
        "UMI/cell aggregation validation",
    ),
)

CLI_CONFIG = gc.GateCliConfig(
    description=__doc__ or "",
    smoke_banner="FEATURE BARCODE GATE",
    public_banner="FEATURE BARCODE GATE",
    always_public=True,
)


def row_gate(rows: list[dict[str, str]], failures: list[str]) -> None:
    gc.run_row_gate(rows, failures, SMOKE_CONFIG)


def public_row_gate(rows: list[dict[str, str]], failures: list[str]) -> None:
    gc.run_public_row_gate(rows, failures, PUBLIC_CONFIG)


def report_gate(report: Path, failures: list[str]) -> None:
    gc.run_report_gate(report, failures, REPORT_CONFIG)


def main(argv: Sequence[str] | None = None) -> int:
    return gc.run_gate_cli(CLI_CONFIG, RAW, REPORT, row_gate, public_row_gate, report_gate, argv)


if __name__ == "__main__":
    raise SystemExit(main())
