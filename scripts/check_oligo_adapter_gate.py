#!/usr/bin/env python3
"""Gate oligo/adapter fixed-window smoke and public assignment evidence."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate_common as gc

ROOT = gc.ROOT
RAW = ROOT / "benchmarks" / "raw" / "oligo_adapter.csv"
REPORT = ROOT / "docs" / "benchmarks" / "oligo_adapter" / "README.md"
WORKFLOW = "synthetic_oligo_adapter_fixture"
PUBLIC_WORKFLOW = "public_fast_adapter_truseq_r1"

SMOKE_CONFIG = gc.SmokeGateConfig(
    tool="dotmatch_count",
    workflow=WORKFLOW,
    missing_message="missing successful synthetic oligo/adapter smoke row",
    mismatch_message="oligo/adapter smoke row requires zero validation mismatches",
    checks=(
        gc.positive_int("assigned_unique", "oligo/adapter smoke row must assign at least one oligo"),
        gc.positive_int("corrected_reads", "oligo/adapter smoke row must include a corrected one-substitution diagnostic"),
        gc.positive_int("ambiguous_reads", "oligo/adapter smoke row must include an ambiguous-read diagnostic"),
        gc.positive_int("unmatched_reads", "oligo/adapter smoke row must include an unmatched-read diagnostic"),
        (
            lambda row: row.get("target_start") == "0" and gc.as_int(row, "target_length") > 0,
            "oligo/adapter smoke row must record a fixed target window",
        ),
        (
            lambda row: row.get("k") == "1" and row.get("metric") == "hamming",
            "oligo/adapter smoke row must use the hamming k=1 diagnostic lane",
        ),
        gc.command_contains("dotmatch count", "oligo/adapter smoke row must record the dotmatch count command"),
    ),
)

PUBLIC_CONFIG = gc.PublicGateConfig(
    workflow=PUBLIC_WORKFLOW,
    dataset_label="adapter-prefix",
    public_label="adapter-prefix",
    baseline_tool="exact_slice_hash",
    baseline_label="exact-slice",
    benchmark_script="bench_oligo_adapter.py",
    assigned_unique_message="public adapter-prefix rows must assign at least one read",
    window_message="public adapter-prefix rows must use the fixed R1 window start 229 length 20",
    require_metric=True,
    expected_window=("229", "20"),
    window_check_all_rows=True,
)

REPORT_CONFIG = gc.ReportGateConfig(
    label="oligo/adapter",
    required_phrases=(
        "Fixed window: DotMatch uses `--target-start 229 --target-length 20` on R1.",
        "validates fixed-window assignment semantics, not trimming correctness",
        "fixed-window known-oligo/adapter assignment",
        "The public lane checks adapter-prefix assignment for the recorded R1 window.",
        "Primer removal, UMI grouping, read merging, and adapter-trimming workflows need separate comparator records.",
    ),
)

CLI_CONFIG = gc.GateCliConfig(
    description=__doc__ or "",
    smoke_banner="OLIGO/ADAPTER GATE",
    public_banner="OLIGO/ADAPTER GATE",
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
