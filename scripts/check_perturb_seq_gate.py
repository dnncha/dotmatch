#!/usr/bin/env python3
"""Gate the perturb-seq-style pair-assignment smoke evidence lane."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate_common as gc

ROOT = gc.ROOT
RAW = ROOT / "benchmarks" / "raw" / "perturb_seq.csv"
REPORT = ROOT / "docs" / "benchmarks" / "perturb_seq" / "README.md"
PUBLIC_WORKFLOW = "public_10x_crispr_guide_capture"
PUBLIC_STATUSES = {"supported", "gated"}


def _check_single_guide_gated(public_rows: list[dict[str, str]], failures: list[str]) -> None:
    if any(gc.as_int(row, "n_targets") < 2 and row.get("status") == "supported" for row in public_rows):
        failures.append("single-guide public perturb-seq rows must be gated, not supported")


SMOKE_CONFIG = gc.SmokeGateConfig(
    tool="dotmatch_pair_count",
    workflow="synthetic_perturb_seq_fixture",
    missing_message="missing successful synthetic perturb-seq smoke row",
    mismatch_message="perturb-seq smoke row requires zero validation mismatches",
    checks=(
        gc.positive_int("assigned_pairs", "perturb-seq smoke row must assign at least one guide-feature pair"),
        gc.positive_int("pair_ambiguous", "perturb-seq smoke row must include an ambiguous pair diagnostic"),
        gc.positive_int("left_unmatched", "perturb-seq smoke row must include a left-unmatched diagnostic"),
        gc.positive_int("right_unmatched", "perturb-seq smoke row must include a right-unmatched diagnostic"),
        gc.positive_int("invalid_reads", "perturb-seq smoke row must include an invalid-read diagnostic"),
        gc.command_contains("dotmatch pair-count", "perturb-seq smoke row must record the dotmatch pair-count command"),
    ),
)

PUBLIC_CONFIG = gc.PublicGateConfig(
    workflow=PUBLIC_WORKFLOW,
    dataset_label="10x CRISPR guide-capture",
    public_label="perturb-seq",
    baseline_tool="exact_slice_hash",
    baseline_label="exact-slice",
    benchmark_script="bench_perturb_seq.py",
    assigned_unique_message="public perturb-seq rows must assign at least one CRISPR guide read",
    window_message="public perturb-seq rows must record the observed fixed guide window",
    allowed_statuses=frozenset(PUBLIC_STATUSES),
    check_k1_assigned_unique=True,
    metadata_check_all_rows=True,
    pre_checks=(_check_single_guide_gated,),
)

REPORT_CONFIG = gc.ReportGateConfig(
    label="perturb-seq",
    required_phrases=(
        "Current status: public single-guide guide-capture extraction evidence only.",
        "not useful multi-guide assignment",
        "not Cell Ranger cell/UMI quantification or perturbation effects",
        "Broader Perturb-seq comparisons require a multi-guide public target set",
        "guide-per-cell calls",
        "expression or perturbation-effect comparator output",
    ),
)

CLI_CONFIG = gc.GateCliConfig(
    description=__doc__ or "",
    smoke_banner="PERTURB-SEQ SMOKE",
    public_banner="PERTURB-SEQ PUBLIC",
    public_help="require public 10x CRISPR guide-capture rows",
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
