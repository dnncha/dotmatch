#!/usr/bin/env python3
"""Generate a small perturb-seq-style guide plus feature smoke benchmark.

The fixture checks fixed-window guide/feature pair assignment through
`dotmatch pair-count`. It is not expression processing and not public
Perturb-seq benchmark evidence.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_common
from bench_common import ROOT

public_text = bench_common.public_text
command_text = bench_common.command_text
open_text = bench_common.open_text
resolve_repo_metadata_path = bench_common.resolve_repo_metadata_path
validation_mismatches = bench_common.validation_mismatches
count_summary_stats = bench_common.count_summary_stats

RAW = ROOT / "benchmarks" / "raw" / "perturb_seq.csv"
WORK = ROOT / "benchmarks" / "work" / "perturb_seq"
REPORT = ROOT / "docs" / "benchmarks" / "perturb_seq" / "README.md"
PUBLIC_METADATA = ROOT / "examples" / "perturb_seq" / "data" / "metadata.json"
PUBLIC_WORKFLOW = "public_10x_crispr_guide_capture"

CSV_FIELDS = [
    "tool",
    "workflow",
    "status",
    "n_reads",
    "n_targets",
    "n_left_targets",
    "n_right_targets",
    "target_start",
    "target_length",
    "left_length",
    "right_length",
    "k",
    "metric",
    "assigned_unique",
    "assigned_exact",
    "corrected_reads",
    "ambiguous_reads",
    "unmatched_reads",
    "assigned_pairs",
    "pair_ambiguous",
    "left_unmatched",
    "right_unmatched",
    "invalid_reads",
    "candidates_verified",
    "validation_mismatches",
    "validation_notes",
    "seconds",
    "exit_code",
    "alphabet_policy",
    "command",
    "counts",
    "summary",
    "assignments",
    "sample_qc",
    "metadata",
]


class Fixture:
    def __init__(self, left_targets: Path, right_targets: Path, reads: Path, expected: dict[str, int]) -> None:
        self.left_targets = left_targets
        self.right_targets = right_targets
        self.reads = reads
        self.expected = expected


def make_fixture(work: Path) -> Fixture:
    work.mkdir(parents=True, exist_ok=True)
    guides = bench_common.write_targets_tsv(
        work / "perturb_guides.tsv",
        [
            ("GUIDE_A", "ACGTAC", "GENE_A"),
            ("GUIDE_B", "TTTTCC", "GENE_B"),
            ("GUIDE_D", "ACGTAT", "GENE_D"),
        ],
    )
    features = bench_common.write_targets_tsv(
        work / "perturb_features.tsv",
        [
            ("HTO_A", "GGAACC", "cell_hash_A"),
            ("ADT_CD3", "CCTTAA", "CD3"),
        ],
    )
    reads = bench_common.write_reads_fastq(
        work / "perturb_reads.fastq",
        [
            ("exact_a_hto", "ACGTACGGAACC"),
            ("exact_b_adt", "TTTTCCCCTTAA"),
            ("exact_d_hto", "ACGTATGGAACC"),
            ("ambiguous_guide_ad", "ACGTAGGGAACC"),
            ("right_unmatched", "ACGTACAAAAAA"),
            ("left_unmatched", "GGGGGGGGAACC"),
            ("invalid_short", "ACGT"),
        ],
    )
    return Fixture(
        left_targets=guides,
        right_targets=features,
        reads=reads,
        expected={
            "total_reads": 7,
            "assigned_pairs": 1,
            "pair_ambiguous": 4,
            "left_unmatched": 1,
            "right_unmatched": 1,
            "invalid": 1,
        },
    )


def summary_stats(summary_path: Path) -> dict[str, str]:
    data = json.loads(summary_path.read_text(encoding="utf-8"))
    return {
        "n_reads": str(data.get("total_reads", "")),
        "n_left_targets": str(data.get("n_left_targets", "")),
        "n_right_targets": str(data.get("n_right_targets", "")),
        "assigned_pairs": str(data.get("assigned_pairs", "")),
        "pair_ambiguous": str(data.get("pair_ambiguous", "")),
        "left_unmatched": str(data.get("left_unmatched", "")),
        "right_unmatched": str(data.get("right_unmatched", "")),
        "invalid_reads": str(data.get("invalid", "")),
        "candidates_verified": str(data.get("candidates_verified", "")),
        "alphabet_policy": str(data.get("alphabet_policy", "")),
    }


def read_target_sequences(path: Path) -> dict[str, str]:
    return bench_common.read_target_sequences(path, label="CRISPR guide targets")


def exact_slice_hash_stats(targets: Path, reads: Path, target_start: int, target_length: int) -> dict[str, str]:
    return bench_common.exact_slice_hash_stats(
        targets,
        reads,
        target_start,
        target_length,
        target_label="CRISPR guide targets",
    )


def public_paths(metadata_path: Path) -> tuple[dict, Path, Path]:
    return bench_common.public_paths(metadata_path, label="perturb-seq")


def write_report(rows, report: Path) -> None:
    if isinstance(rows, dict):
        rows = [rows]
    report.parent.mkdir(parents=True, exist_ok=True)
    synthetic = [row for row in rows if row.get("workflow") == "synthetic_perturb_seq_fixture"]
    public = [row for row in rows if row.get("workflow") == PUBLIC_WORKFLOW]
    lines = [
        "# Perturb-Seq And CRISPR Guide-Capture Assignment Evidence",
        "",
        "This report covers perturb-seq-adjacent guide assignment evidence for DotMatch's known-target counting layer.",
        "",
        "The synthetic lane checks fixed-window guide plus feature-barcode pair assignment through `pair-count`. The public lane uses a 10x Genomics CRISPR Guide Capture R2 subsample and validates DotMatch k=0 against a transparent exact-slice hash baseline over the observed fixed guide window.",
        "",
        "Current status: public single-guide guide-capture extraction evidence only. The public target set has one observed guide, so it validates fixed-window extraction and exact-slice counting, not useful multi-guide assignment, single-cell expression quantification, or Cell Ranger perturbation-effect validation.",
        "",
        "## Synthetic Command",
        "",
        "```bash",
        synthetic[0]["command"] if synthetic else "",
        "```",
        "",
        "## Synthetic Raw Row",
        "",
        "| tool | workflow | guides | features | reads | k | metric | assigned pairs | ambiguous | left unmatched | right unmatched | invalid | validation mismatches |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in synthetic:
        lines.append(
            "| {tool} | {workflow} | {n_left_targets} | {n_right_targets} | {n_reads} | {k} | {metric} | {assigned_pairs} | {pair_ambiguous} | {left_unmatched} | {right_unmatched} | {invalid_reads} | {validation_mismatches} |".format(**row)
        )
    if public:
        lines.extend(
            [
                "",
                "## Public CRISPR Guide-Capture Rows",
                "",
                "| tool | workflow | status | guides | reads | start | length | k | metric | assigned | exact | corrected | unmatched | validation mismatches |",
                "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in public:
            lines.append(
                "| {tool} | {workflow} | {status} | {n_targets} | {n_reads} | {target_start} | {target_length} | {k} | {metric} | {assigned_unique} | {assigned_exact} | {corrected_reads} | {unmatched_reads} | {validation_mismatches} |".format(**row)
            )
        lines.extend(
            [
                "",
                "## Public Dataset",
                "",
                "- Dataset: 10x Genomics 1k A375 Cells Transduced with Non-Target and Target sgRNA, Chromium GEM-X Single Cell 5'.",
                "- Source page: https://www.10xgenomics.com/datasets/1k-CRISPR-5p-gemx",
                "- Fixture semantics: the fetcher selects the observed fixed-window CRISPR Guide Capture group with the most exact assignments in the copied R2 prefix.",
                "- Comparator semantics: the exact-slice baseline counts reads whose fixed R2 substring exactly matches the selected guide sequence. It validates per-read guide assignment semantics, not Cell Ranger cell/UMI quantification or perturbation effects.",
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
            "Use these lanes to verify fixed-window guide/feature pair assignment, side-level diagnostics, and narrow public CRISPR guide-capture fixed-window extraction. Broader Perturb-seq comparisons require a multi-guide public target set, public cell barcode and UMI handling, guide-per-cell calls, expression or perturbation-effect comparator output, exact commands, validation artifacts, and a passing gate.",
            "",
        ]
    )
    report.write_text("\n".join(lines), encoding="utf-8")


def run_benchmark(dotmatch: Path, work: Path) -> dict[str, str]:
    fixture = make_fixture(work)
    counts = work / "perturb_pair_counts.tsv"
    summary = work / "perturb_summary.json"
    assignments = work / "perturb_assignments.tsv"
    cmd = [
        str(dotmatch),
        "pair-count",
        "--left-targets",
        str(fixture.left_targets),
        "--right-targets",
        str(fixture.right_targets),
        "--reads",
        str(fixture.reads),
        "--left-start",
        "0",
        "--left-length",
        "6",
        "--right-start",
        "6",
        "--right-length",
        "6",
        "--k",
        "1",
        "--metric",
        "hamming",
        "--out",
        str(counts),
        "--summary",
        str(summary),
        "--assignments",
        str(assignments),
    ]
    start = time.perf_counter()
    proc = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    seconds = time.perf_counter() - start
    mismatches = validation_mismatches(summary, fixture.expected) if summary.exists() else ["summary missing"]
    row = {
        "tool": "dotmatch_pair_count",
        "workflow": "synthetic_perturb_seq_fixture",
        "status": "smoke",
        "left_length": "6",
        "right_length": "6",
        "k": "1",
        "metric": "hamming",
        "seconds": f"{seconds:.6f}",
        "exit_code": str(proc.returncode),
        "validation_mismatches": str(len(mismatches)),
        "validation_notes": "; ".join(mismatches),
        "command": command_text(cmd),
        "counts": public_text(counts),
        "summary": public_text(summary),
        "assignments": public_text(assignments),
    }
    if summary.exists():
        row.update(summary_stats(summary))
    return row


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
        prefix_base="public_10x_crispr",
        sample_label="10x_crispr_guide_capture_L001_R2",
        workflow=PUBLIC_WORKFLOW,
        status="gated",
        runner=subprocess.run,
    )


def run_public_exact_baseline(metadata_path: Path, metadata: dict, targets: Path, reads: Path) -> dict[str, str]:
    target_start = int(metadata["target_start"])
    target_length = int(metadata["target_length"])
    stats = exact_slice_hash_stats(targets, reads, target_start, target_length)
    return bench_common.build_public_exact_baseline(
        tool="exact_slice_hash",
        script_path="scripts/bench_perturb_seq.py",
        workflow=PUBLIC_WORKFLOW,
        status="gated",
        validation_notes="transparent exact substring baseline over the observed fixed CRISPR guide window",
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


def write_csv(path: Path, rows) -> None:
    bench_common.write_csv(path, rows, fields=CSV_FIELDS)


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
