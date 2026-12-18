#!/usr/bin/env python3
"""Generate oligo/adapter fixed-window assignment evidence.

This benchmark exercises DotMatch's known-target counting layer on short
adapter-like oligos and an optional public adapter-prefix fixture. It is not
adapter trimming, read merging, or UMI grouping evidence.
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

RAW = ROOT / "benchmarks" / "raw" / "oligo_adapter.csv"
WORK = ROOT / "benchmarks" / "work" / "oligo_adapter"
REPORT = ROOT / "docs" / "benchmarks" / "oligo_adapter" / "README.md"
WORKFLOW = "synthetic_oligo_adapter_fixture"
PUBLIC_METADATA = ROOT / "examples" / "oligo_adapter" / "data" / "metadata.json"
PUBLIC_WORKFLOW = "public_fast_adapter_truseq_r1"

CSV_FIELDS = [
    "tool",
    "workflow",
    "status",
    "n_targets",
    "n_reads",
    "target_start",
    "target_length",
    "k",
    "metric",
    "assigned_unique",
    "assigned_exact",
    "corrected_reads",
    "ambiguous_reads",
    "unmatched_reads",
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


def make_fixture(work: Path) -> Fixture:
    work.mkdir(parents=True, exist_ok=True)
    targets = bench_common.write_targets_tsv(
        work / "adapter_oligos.tsv",
        [
            ("ADAPTER_A", "ACGTACGTACGT", "adapter_A"),
            ("ADAPTER_B", "TTTTCCCCAAAA", "adapter_B"),
            ("ADAPTER_D", "ACGTACGTACGA", "adapter_D"),
        ],
    )
    reads = bench_common.write_reads_fastq(
        work / "adapter_reads.fastq",
        [
            ("exact_adapter_a", "ACGTACGTACGT"),
            ("exact_adapter_b", "TTTTCCCCAAAA"),
            ("exact_adapter_d", "ACGTACGTACGA"),
            ("corrected_adapter_b", "TTTTCCCCAAAT"),
            ("ambiguous_adapter_ad", "ACGTACGTACGC"),
            ("unmatched", "CCCCCCCCCCCC"),
        ],
    )
    return Fixture(
        targets=targets,
        reads=reads,
        expected={
            "total_reads": 6,
            "assigned_unique": 2,
            "assigned_exact": 1,
            "assigned_corrected": 1,
            "ambiguous": 3,
            "unmatched": 1,
        },
    )


def read_target_sequences(path: Path) -> dict[str, str]:
    return bench_common.read_target_sequences(path, label="adapter targets")


def exact_slice_hash_stats(targets: Path, reads: Path, target_start: int, target_length: int) -> dict[str, str]:
    return bench_common.exact_slice_hash_stats(
        targets,
        reads,
        target_start,
        target_length,
        target_label="adapter targets",
    )


def run_benchmark(dotmatch: Path, work: Path) -> list[dict[str, str]]:
    fixture = make_fixture(work)
    return [
        bench_common.run_synthetic_dotmatch_count(
            dotmatch,
            fixture,
            work,
            prefix="adapter",
            sample_label="oligo_adapter_fixture",
            workflow=WORKFLOW,
            target_length=12,
            include_artifact_paths=False,
            default_stats_on_missing=True,
            runner=subprocess.run,
        )
    ]


def public_paths(metadata_path: Path) -> tuple[dict, Path, Path]:
    return bench_common.public_paths(metadata_path, label="oligo/adapter")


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
        prefix_base="public_fast_adapter_truseq_r1",
        sample_label="fast_adapter_truseq_r1",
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
        script_path="scripts/bench_oligo_adapter.py",
        workflow=PUBLIC_WORKFLOW,
        status="supported",
        validation_notes="transparent exact substring baseline over the fixed public adapter-prefix window",
        metadata_path=metadata_path,
        target_start=target_start,
        target_length=target_length,
        stats=stats,
    )


def _set_public_validation(dotmatch_k0: dict[str, str], dotmatch_k1: dict[str, str], baseline: dict[str, str]) -> None:
    notes: list[str] = []
    if dotmatch_k0.get("assigned_unique") != baseline.get("assigned_unique"):
        notes.append("DotMatch k=0 assigned_unique differs from exact-slice baseline")
    if dotmatch_k0.get("assigned_exact") != baseline.get("assigned_exact"):
        notes.append("DotMatch k=0 assigned_exact differs from exact-slice baseline")
    try:
        if int(dotmatch_k1.get("assigned_unique") or 0) < int(dotmatch_k0.get("assigned_unique") or 0):
            notes.append("DotMatch k=1 assigned fewer reads than k=0")
    except ValueError:
        notes.append("could not parse public assigned_unique counts")
    if notes:
        dotmatch_k0["validation_mismatches"] = str(int(dotmatch_k0.get("validation_mismatches") or 0) + len(notes))
        dotmatch_k0["validation_notes"] = "; ".join(filter(None, [dotmatch_k0.get("validation_notes", ""), *notes]))


def run_public_benchmark(dotmatch: Path, metadata_path: Path, work: Path) -> list[dict[str, str]]:
    metadata, targets, reads = public_paths(metadata_path)
    k0 = run_public_dotmatch(dotmatch, metadata_path, metadata, targets, reads, work, k=0)
    k1 = run_public_dotmatch(dotmatch, metadata_path, metadata, targets, reads, work, k=1)
    baseline = run_public_exact_baseline(metadata_path, metadata, targets, reads)
    _set_public_validation(k0, k1, baseline)
    return [k0, k1, baseline]


def write_csv(rows: list[dict[str, str]], path: Path) -> None:
    bench_common.write_csv(path, rows, fields=CSV_FIELDS)


def write_report(rows: list[dict[str, str]], report: Path) -> None:
    report.parent.mkdir(parents=True, exist_ok=True)
    synthetic = [row for row in rows if row.get("workflow") == WORKFLOW]
    public = [row for row in rows if row.get("workflow") == PUBLIC_WORKFLOW]
    lines = [
        "# Oligo/Adapter Assignment Evidence",
        "",
        "This report covers fixed-window assignment of short adapter-like oligos with DotMatch's known-target counting layer.",
        "",
        "The synthetic lane checks exact, one-substitution, ambiguous, and unmatched adapter-like oligos. The public lane uses the fast-adapter-trimming TruSeq R1 fixture and validates DotMatch k=0 against a transparent exact-slice hash baseline over the documented fixed window.",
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
        lines.append(
            "| {tool} | {workflow} | {status} | {n_targets} | {n_reads} | {target_start} | {target_length} | {k} | {metric} | {assigned_unique} | {assigned_exact} | {corrected_reads} | {ambiguous_reads} | {unmatched_reads} | {validation_mismatches} |".format(**row)
        )
    if public:
        lines.extend(
            [
                "",
                "## Public Adapter-Prefix Lane",
                "",
                "- Dataset: fast-adapter-trimming `788707_20180313_S_R1.small.fastq.gz` with `adapters/truseq.fa` target prefixes.",
                "- Source repository: https://github.com/linsalrob/fast-adapter-trimming",
                "- Source license: MIT, as reported by the upstream GitHub repository metadata.",
                "- Fixed window: DotMatch uses `--target-start 229 --target-length 20` on R1.",
                "- Comparator semantics: the exact-slice hash baseline counts reads whose fixed R1 substring exactly matches a deduplicated TruSeq adapter-prefix target. It validates fixed-window assignment semantics, not trimming correctness.",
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
            "## Scope",
            "",
            "These lanes verify fixed-window known-oligo/adapter assignment, one-substitution rescue, and explicit ambiguous/unmatched diagnostics. Run `make oligo-adapter-smoke-gate` for smoke evidence and `make oligo-adapter-public-gate` for the public lane. The public lane checks adapter-prefix assignment for the recorded R1 window. Primer removal, UMI grouping, read merging, and adapter-trimming workflows need separate comparator records.",
            "",
        ]
    )
    report.write_text("\n".join(lines), encoding="utf-8")


def main(argv=None) -> int:
    parser = bench_common.build_arg_parser(
        __doc__,
        work=WORK,
        out=RAW,
        report=REPORT,
        metadata=PUBLIC_METADATA,
    )
    args = parser.parse_args(argv)

    rows = run_benchmark(Path(args.dotmatch), Path(args.work))
    if args.include_public:
        rows.extend(run_public_benchmark(Path(args.dotmatch), Path(args.metadata), Path(args.work)))
    write_csv(rows, Path(args.out))
    write_report(rows, Path(args.report))
    print(args.out)
    print(args.report)
    return 0 if all(row.get("exit_code") == "0" and row.get("validation_mismatches") == "0" for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
