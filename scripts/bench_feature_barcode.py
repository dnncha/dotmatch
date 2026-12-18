#!/usr/bin/env python3
"""Generate feature-barcode assignment benchmark evidence.

The fixture models whitelist-style feature assignment for cell hashing or ADT
barcodes. The optional public lane checks per-read 10x TotalSeq-B antibody
Feature Barcode assignment, not Cell Ranger UMI/cell-level quantification.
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

RAW = ROOT / "benchmarks" / "raw" / "feature_barcode.csv"
WORK = ROOT / "benchmarks" / "work" / "feature_barcode"
REPORT = ROOT / "docs" / "benchmarks" / "feature_barcode" / "README.md"
PUBLIC_METADATA = ROOT / "examples" / "feature_barcode" / "data" / "metadata.json"
PUBLIC_WORKFLOW = "public_10x_totalseq_b_feature_barcode"


def make_fixture(work: Path) -> Fixture:
    work.mkdir(parents=True, exist_ok=True)
    targets = bench_common.write_targets_tsv(
        work / "feature_barcodes.tsv",
        [
            ("HTO_A", "ACGTACGTAA", "cell_hash_A"),
            ("HTO_B", "TTTTCCCCGG", "cell_hash_B"),
            ("ADT_CD3", "GGGGAAAACC", "CD3"),
            ("HTO_D", "ACGTACGTAT", "cell_hash_D"),
        ],
    )
    reads = bench_common.write_reads_fastq(
        work / "feature_reads.fastq",
        [
            ("exact_hto_a", "ACGTACGTAA"),
            ("exact_hto_b", "TTTTCCCCGG"),
            ("exact_adt_cd3", "GGGGAAAACC"),
            ("exact_hto_d", "ACGTACGTAT"),
            ("ambiguous_hto_ad", "ACGTACGTAC"),
            ("unmatched", "CCCCCCCCCC"),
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
    return bench_common.read_target_sequences(path, label="feature barcode targets")


def exact_slice_hash_stats(targets: Path, reads: Path, target_start: int, target_length: int) -> dict[str, str]:
    return bench_common.exact_slice_hash_stats(
        targets,
        reads,
        target_start,
        target_length,
        target_label="feature barcode targets",
    )


def write_report(rows: list[dict[str, str]], report: Path) -> None:
    report.parent.mkdir(parents=True, exist_ok=True)
    synthetic = [row for row in rows if row.get("workflow") == "synthetic_feature_barcode_fixture"]
    public = [row for row in rows if row.get("workflow") == PUBLIC_WORKFLOW]
    lines = [
        "# Feature Barcode Assignment Evidence",
        "",
        "This report covers feature-barcode assignment evidence for DotMatch's known-target counting layer.",
        "",
        "The synthetic lane checks exact, ambiguous, and unmatched feature IDs. The public lane uses a 10x Genomics TotalSeq-B antibody Feature Barcode R2 subsample and validates DotMatch k=0 against a transparent exact-slice hash baseline over the documented feature-reference window.",
        "",
        "## Synthetic Command",
        "",
        "```bash",
        synthetic[0]["command"] if synthetic else "",
        "```",
        "",
        "## Raw Rows",
        "",
        "| tool | workflow | status | features | reads | start | length | k | metric | assigned | exact | corrected | ambiguous | unmatched | validation mismatches |",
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
                "## Public Feature-Barcode Lane",
                "",
                "- Dataset: 10x Genomics 1k Human PBMCs with TotalSeq-B Human TBNK Antibody Cocktail, 3' v3.1.",
                "- Source page: https://www.10xgenomics.com/datasets/1-k-human-pbm-cs-with-total-seq-b-human-tbnk-antibody-cocktail-3-v-3-1-3-1-standard-6-0-0",
                "- Feature reference pattern: `^NNNNNNNNNN(BC)NNNNNNNNN`, so DotMatch uses `--target-start 10 --target-length 15` on antibody R2.",
                "- Comparator semantics: the exact-slice baseline counts reads whose fixed R2 substring exactly matches a feature-reference sequence. It validates per-read assignment semantics, not Cell Ranger cell/UMI quantification.",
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
            "Use these lanes to verify fixed-window feature-barcode whitelist counting and explicit ambiguity handling. The public 10x lane supports only per-read assignment against the documented Feature Barcode reference window. Broader CITE-seq, cell-hashing, or cell-level quantification comparisons require public comparator output, UMI/cell aggregation validation, exact commands, and a passing gate.",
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
        prefix="feature",
        sample_label="feature_barcode_fixture",
        workflow="synthetic_feature_barcode_fixture",
        target_length=10,
        runner=subprocess.run,
    )


def public_paths(metadata_path: Path) -> tuple[dict, Path, Path]:
    return bench_common.public_paths(metadata_path, label="feature-barcode")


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
        prefix_base="public_10x_totalseq_b",
        sample_label="10x_totalseq_b_antibody_L001_R2",
        workflow=PUBLIC_WORKFLOW,
        status="supported",
        runner=subprocess.run,
    )


def run_public_exact_baseline(metadata_path: Path, metadata: dict, targets: Path, reads: Path) -> dict[str, str]:
    target_start = int(metadata["target_start"])
    target_length = int(metadata["target_length"])
    stats = exact_slice_hash_stats(targets, reads, target_start, target_length)
    return bench_common.build_public_exact_baseline(
        tool="exact_slice_hash",
        script_path="scripts/bench_feature_barcode.py",
        workflow=PUBLIC_WORKFLOW,
        status="supported",
        validation_notes="transparent exact substring baseline over the fixed Feature Barcode window",
        metadata_path=metadata_path,
        target_start=target_start,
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


def write_csv(path: Path, rows: list[dict[str, str]] | dict[str, str]) -> None:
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
