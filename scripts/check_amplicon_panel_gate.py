#!/usr/bin/env python3
"""Gate the amplicon/panel smoke evidence lane."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate_common as gc

ROOT = gc.ROOT
RAW = ROOT / "benchmarks" / "raw" / "amplicon_panel.csv"
REPORT = ROOT / "docs" / "benchmarks" / "amplicon_panel" / "README.md"
PUBLIC_WORKFLOW = "public_nfcore_artic_v3_amplicon_primer"

SMOKE_CONFIG = gc.SmokeGateConfig(
    tool="dotmatch_count",
    workflow="synthetic_amplicon_panel_fixture",
    missing_message="missing successful synthetic amplicon/panel smoke row",
    mismatch_message="amplicon/panel smoke row requires zero validation mismatches",
    require_all_validated=False,
    checks=(
        gc.positive_int("assigned_unique", "amplicon/panel smoke row must assign at least one target"),
        gc.positive_int("ambiguous_reads", "amplicon/panel smoke row must include an ambiguous-read diagnostic"),
        gc.positive_int("unmatched_reads", "amplicon/panel smoke row must include an unmatched-read diagnostic"),
        gc.command_contains("dotmatch count", "amplicon/panel smoke row must record the dotmatch count command"),
    ),
)

PUBLIC_CONFIG = gc.PublicGateConfig(
    workflow=PUBLIC_WORKFLOW,
    dataset_label="nf-core ARTIC amplicon",
    public_label="amplicon/panel",
    baseline_tool="exact_prefix_hash",
    baseline_label="exact-prefix",
    benchmark_script="bench_amplicon_panel.py",
    assigned_unique_message="public amplicon/panel rows must assign at least one primer-start read",
    window_message="public amplicon/panel rows must record the primer-start window",
    check_k1_assigned_unique=True,
    metadata_check_all_rows=True,
)

REPORT_CONFIG = gc.ReportGateConfig(
    label="amplicon/panel",
    required_phrases=(
        "Current status: public primer-start assignment evidence only.",
        "not amplicon consensus, variant calling, primer trimming, or clinical validation evidence",
        "validates per-read known-primer assignment semantics",
        "not consensus generation, primer trimming, variant calling, or clinical interpretation",
        "narrow public ARTIC primer-start per-read assignment",
        "Broader amplicon/panel benchmarks require public full-assay comparator semantics",
        "consensus or variant-call validation where relevant",
    ),
)

CLI_CONFIG = gc.GateCliConfig(
    description=__doc__ or "",
    smoke_banner="AMPLICON/PANEL SMOKE",
    public_banner="AMPLICON/PANEL PUBLIC",
    public_help="require public nf-core ARTIC amplicon rows",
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
