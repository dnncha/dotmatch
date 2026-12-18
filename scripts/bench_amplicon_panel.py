#!/usr/bin/env python3
"""Generate a small amplicon/panel target-assignment smoke benchmark.

The fixture is deterministic and intended for CI, report plumbing, and claim
discipline. It is not public clinical, diagnostic, or wet-lab benchmark
evidence.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_common
from bench_common import ROOT, Fixture

public_text = bench_common.public_text
command_text = bench_common.command_text
open_text = bench_common.open_text
resolve_repo_metadata_path = bench_common.resolve_repo_metadata_path
validation_mismatches = bench_common.validation_mismatches
summary_stats = bench_common.count_summary_stats

RAW = ROOT / "benchmarks" / "raw" / "amplicon_panel.csv"
WORK = ROOT / "benchmarks" / "work" / "amplicon_panel"
REPORT = ROOT / "docs" / "benchmarks" / "amplicon_panel" / "README.md"
PUBLIC_METADATA = ROOT / "examples" / "amplicon_panel" / "data" / "metadata.json"
PUBLIC_WORKFLOW = "public_nfcore_artic_v3_amplicon_primer"


def make_fixture(work: Path) -> Fixture:
    work.mkdir(parents=True, exist_ok=True)
    targets = bench_common.write_targets_tsv(
        work / "panel_targets.tsv",
        [
            ("AMP_A", "ACGTACGTACGT", "GENE_A"),
            ("AMP_B", "TTTTCCCCAAAA", "GENE_B"),
            ("AMP_C", "GGGGAAAACCCC", "GENE_C"),
            ("AMP_D", "ACGTACGTACGA", "GENE_D"),
        ],
    )
    reads = bench_common.write_reads_fastq(
        work / "panel_reads.fastq",
        [
            ("exact_a", "ACGTACGTACGT"),
            ("exact_b", "TTTTCCCCAAAA"),
            ("exact_c", "GGGGAAAACCCC"),
            ("exact_d", "ACGTACGTACGA"),
            ("ambiguous_ad", "ACGTACGTACGG"),
            ("unmatched", "CCCCCCCCCCCC"),
        ],
    )
    return Fixture(
        targets=targets,
        reads=reads,
        expected={
            "total_reads": 6,
            "assigned_unique": 2,
            "assigned_exact": 2,
            "ambiguous": 3,
            "unmatched": 1,
        },
    )


def read_target_sequences(path: Path) -> dict[str, str]:
    return bench_common.read_target_sequences(path, label="amplicon/panel targets")


def exact_prefix_hash_stats(targets: Path, reads: Path, target_length: int) -> dict[str, str]:
    return bench_common.exact_slice_hash_stats(
        targets,
        reads,
        0,
        target_length,
        target_label="amplicon/panel targets",
    )


def public_paths(metadata_path: Path) -> tuple[dict, Path, Path]:
    return bench_common.public_paths(metadata_path, label="amplicon/panel")


def write_report(rows, report: Path) -> None:
    if isinstance(rows, dict):
        rows = [rows]
    report.parent.mkdir(parents=True, exist_ok=True)
    synthetic = [row for row in rows if row.get("workflow") == "synthetic_amplicon_panel_fixture"]
    public = [row for row in rows if row.get("workflow") == PUBLIC_WORKFLOW]
    lines = [
        "# Amplicon/Panel Assignment Evidence",
        "",
        "This report covers panel-style target assignment evidence for DotMatch's known-target counting layer.",
        "",
        "The synthetic lane checks exact, ambiguous, and unmatched fixed-window target assignment. The public lane uses nf-core viralrecon Illumina ARTIC V3 amplicon sample R1 and validates DotMatch k=0 against a transparent exact-prefix hash baseline over the selected full-primer length group.",
        "",
        "Current status: public primer-start assignment evidence only. This is not amplicon consensus, variant calling, primer trimming, or clinical validation evidence.",
        "",
        "## Synthetic Command",
        "",
        "```bash",
        synthetic[0]["command"] if synthetic else "",
        "```",
        "",
        "## Raw Rows",
        "",
        "| tool | workflow | status | targets | reads | start | length | k | metric | assigned | exact | corrected | ambiguous | unmatched | validation mismatches |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        display = {"target_start": row.get("target_start", "0"), **row}
        lines.append(
            "| {tool} | {workflow} | {status} | {n_targets} | {n_reads} | {target_start} | {target_length} | {k} | {metric} | {assigned_unique} | {assigned_exact} | {corrected_reads} | {ambiguous_reads} | {unmatched_reads} | {validation_mismatches} |".format(**display)
        )
    if public:
        lines.extend(
            [
                "",
                "## Public Amplicon/Panel Lane",
                "",
                "- Dataset: nf-core/test-datasets viralrecon Illumina amplicon `sample1_R1.fastq.gz`.",
                "- Primer panel: ARTIC V3 SARS-CoV-2 primer FASTA from the same nf-core/test-datasets branch.",
                "- Fixture semantics: the fetcher selects the full-primer length group with the most exact R1 prefix assignments, then counts fixed-position primer starts.",
                "- Comparator semantics: the exact-prefix baseline counts reads whose R1 prefix exactly matches the selected primer sequence. It validates per-read known-primer assignment semantics, not consensus generation, primer trimming, variant calling, or clinical interpretation.",
                "",
                "## Public Commands",
                "",
            ]
        )
        for row in public:
            lines.extend(["```bash", row["command"], "```", ""])
    lines.extend(
        [
            "",
            "## Evidence Boundary",
            "",
            "Use these lanes to verify fixed-window known-target panel assignment plumbing, explicit ambiguity handling, and narrow public ARTIC primer-start per-read assignment. Broader amplicon/panel benchmarks require public full-assay comparator semantics, consensus or variant-call validation where relevant, exact commands, validation artifacts, and a passing gate.",
            "",
        ]
    )
    report.write_text("\n".join(lines), encoding="utf-8")


def run_benchmark(dotmatch: Path, work: Path) -> dict[str, str]:
    fixture = make_fixture(work)
    return bench_common.run_synthetic_dotmatch_count(
        dotmatch,
        fixture,
        work,
        prefix="panel",
        sample_label="amplicon_panel_fixture",
        workflow="synthetic_amplicon_panel_fixture",
        target_length=12,
        include_target_start=False,
        runner=subprocess.run,
    )


def run_public_dotmatch(
    dotmatch: Path,
    metadata_path: Path,
    metadata: dict,
    targets: Path,
    reads: Path,
    work: Path,
    k: int,
) -> dict[str, str]:
    return bench_common.run_public_dotmatch(
        dotmatch,
        metadata_path,
        metadata,
        targets,
        reads,
        work,
        k,
        prefix_base="public_nfcore_amplicon",
        sample_label="nfcore_viralrecon_artic_v3_sample1_R1",
        workflow=PUBLIC_WORKFLOW,
        status="supported",
        runner=subprocess.run,
    )


def run_public_exact_baseline(metadata_path: Path, metadata: dict, targets: Path, reads: Path) -> dict[str, str]:
    target_length = int(metadata["target_length"])
    stats = exact_prefix_hash_stats(targets, reads, target_length)
    return bench_common.build_public_exact_baseline(
        tool="exact_prefix_hash",
        script_path="scripts/bench_amplicon_panel.py",
        workflow=PUBLIC_WORKFLOW,
        status="supported",
        validation_notes="transparent exact prefix baseline over the selected ARTIC primer start window",
        metadata_path=metadata_path,
        target_start=metadata["target_start"],
        target_length=target_length,
        stats=stats,
    )


def run_public_benchmark(dotmatch: Path, metadata_path: Path, work: Path) -> list[dict[str, str]]:
    metadata, targets, reads = public_paths(metadata_path)
    return [
        run_public_dotmatch(dotmatch, metadata_path, metadata, targets, reads, work, k=0),
        run_public_dotmatch(dotmatch, metadata_path, metadata, targets, reads, work, k=1),
        run_public_exact_baseline(metadata_path, metadata, targets, reads),
    ]


def write_csv(path: Path, rows) -> None:
    bench_common.write_csv(path, rows)


def main() -> int:
    parser = bench_common.build_arg_parser(
        __doc__,
        work=WORK,
        out=RAW,
        report=REPORT,
        metadata=PUBLIC_METADATA,
    )
    args = parser.parse_args()

    rows = [run_benchmark(Path(args.dotmatch), Path(args.work))]
    if args.include_public:
        rows.extend(run_public_benchmark(Path(args.dotmatch), Path(args.metadata), Path(args.work)))
    write_csv(Path(args.out), rows)
    write_report(rows, Path(args.report))
    print(args.out)
    print(args.report)
    return 0 if all(row.get("exit_code") == "0" and row.get("validation_mismatches") == "0" for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
