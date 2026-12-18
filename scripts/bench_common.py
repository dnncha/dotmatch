"""Shared helpers for DotMatch assay benchmark scripts."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import re
import subprocess
import time
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

STANDARD_CSV_FIELDS = [
    "tool",
    "workflow",
    "status",
    "n_reads",
    "n_targets",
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

DEFAULT_MISSING_SUMMARY_STATS = {
    "n_reads": "0",
    "n_targets": "0",
    "assigned_unique": "0",
    "assigned_exact": "0",
    "corrected_reads": "0",
    "ambiguous_reads": "0",
    "unmatched_reads": "0",
    "candidates_verified": "0",
    "alphabet_policy": "",
}


class Fixture:
    def __init__(self, targets: Path, reads: Path, expected: dict[str, int]) -> None:
        self.targets = targets
        self.reads = reads
        self.expected = expected


def public_text(value: Any) -> str:
    text = str(value)
    root = str(ROOT)
    text = text.replace(root + os.sep, "")
    if text == root:
        text = "."
    var_folders = "/" + "var/folders/"
    private_tmp = "/" + "private/tmp/"
    text = re.sub(re.escape(var_folders) + r"[^,\s\"]*/([^/,\s\"]+)", r"<tmp>/\1", text)
    text = re.sub(re.escape(private_tmp) + r"[^,\s\"]*/([^/,\s\"]+)", r"<tmp>/\1", text)
    return text


def command_text(cmd: Sequence[str]) -> str:
    return " ".join(public_text(arg) for arg in cmd)


def open_text(path: Path):
    if str(path).endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open(encoding="utf-8")


def resolve_repo_metadata_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def write_targets_tsv(
    path: Path,
    rows: Iterable[Sequence[str]],
    header: str = "target_id\ttarget_seq\tgene",
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        fh.write(header + "\n")
        for row in rows:
            fh.write("\t".join(row) + "\n")
    return path


def write_reads_fastq(path: Path, rows: Iterable[tuple[str, str]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for name, seq in rows:
            fh.write(f"@{name}\n{seq}\n+\n{'I' * len(seq)}\n")
    return path


def validation_mismatches(summary_path: Path, expected: dict[str, int]) -> list[str]:
    observed = json.loads(summary_path.read_text(encoding="utf-8"))
    if isinstance(observed.get("samples"), list) and observed["samples"]:
        observed = observed["samples"][0]
    failures = []
    for key, expected_value in expected.items():
        value = int(observed.get(key, 0))
        if value != expected_value:
            failures.append(f"{key} expected {expected_value} observed {value}")
    return failures


def count_summary_stats(summary_path: Path) -> dict[str, str]:
    data = json.loads(summary_path.read_text(encoding="utf-8"))
    sample = data["samples"][0] if isinstance(data.get("samples"), list) and data["samples"] else data
    unmatched = int(sample.get("unmatched", 0)) + int(sample.get("invalid", 0))
    return {
        "n_reads": str(sample.get("total_reads", "")),
        "n_targets": str(data.get("n_targets", "")),
        "assigned_unique": str(sample.get("assigned_unique", "")),
        "assigned_exact": str(sample.get("assigned_exact", "")),
        "corrected_reads": str(sample.get("assigned_corrected", "")),
        "ambiguous_reads": str(sample.get("ambiguous", "")),
        "unmatched_reads": str(unmatched),
        "candidates_verified": str(sample.get("candidates_verified", "")),
        "alphabet_policy": str(data.get("alphabet_policy", "")),
    }


def read_target_sequences(path: Path, label: str = "targets") -> dict[str, str]:
    targets: dict[str, str] = {}
    with open_text(path) as fh:
        first_data = True
        for raw in fh:
            line = raw.rstrip("\n\r")
            if not line:
                continue
            cols = line.split("\t")
            if first_data and {"target_id", "target_seq"} & {col.strip().lower() for col in cols}:
                first_data = False
                continue
            first_data = False
            if len(cols) >= 2:
                targets[cols[1].strip().upper()] = cols[0].strip()
    if not targets:
        raise RuntimeError(f"no {label} found in {path}")
    return targets


def exact_slice_hash_stats(
    targets: Path,
    reads: Path,
    target_start: int,
    target_length: int,
    target_label: str = "targets",
) -> dict[str, str]:
    target_by_seq = read_target_sequences(targets, label=target_label)
    total = 0
    assigned = 0
    with open_text(reads) as fh:
        while True:
            header = fh.readline()
            if not header:
                break
            seq = fh.readline().strip().upper()
            plus = fh.readline()
            qual = fh.readline()
            if not seq or not plus or not qual:
                raise RuntimeError(f"truncated FASTQ record in {reads}")
            if target_start + target_length <= len(seq):
                observed = seq[target_start : target_start + target_length]
                if observed in target_by_seq:
                    assigned += 1
            total += 1
    return {
        "n_reads": str(total),
        "n_targets": str(len(target_by_seq)),
        "assigned_unique": str(assigned),
        "assigned_exact": str(assigned),
        "corrected_reads": "0",
        "ambiguous_reads": "0",
        "unmatched_reads": str(total - assigned),
    }


def public_paths(metadata_path: Path, label: str = "benchmark") -> tuple[dict[str, Any], Path, Path]:
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    if not metadata.get("evidence_ready"):
        raise RuntimeError(f"{label} metadata is not evidence-ready: {metadata_path}")
    targets = resolve_repo_metadata_path(str(metadata["targets"]))
    reads = resolve_repo_metadata_path(str(metadata["local_fastq"]))
    if not targets.is_file():
        raise RuntimeError(f"missing {label} targets: {targets}")
    if not reads.is_file():
        raise RuntimeError(f"missing {label} FASTQ: {reads}")
    return metadata, targets, reads


def _build_count_cmd(
    dotmatch: Path,
    *,
    targets: Path,
    reads: Path,
    sample_label: str,
    target_start: int,
    target_length: int,
    k: int,
    metric: str,
    counts: Path,
    summary: Path,
    assignments: Path,
    sample_qc: Path,
) -> list[str]:
    return [
        str(dotmatch),
        "count",
        "--targets",
        str(targets),
        "--reads",
        str(reads),
        "--sample-label",
        sample_label,
        "--target-start",
        str(target_start),
        "--target-length",
        str(target_length),
        "--k",
        str(k),
        "--metric",
        metric,
        "--format",
        "dotmatch",
        "--out",
        str(counts),
        "--summary",
        str(summary),
        "--assignments",
        str(assignments),
        "--ambiguous",
        "report",
        "--sample-qc",
        str(sample_qc),
    ]


def run_synthetic_dotmatch_count(
    dotmatch: Path,
    fixture: Fixture,
    work: Path,
    *,
    prefix: str,
    sample_label: str,
    workflow: str,
    target_length: int,
    target_start: int = 0,
    k: int = 1,
    metric: str = "hamming",
    include_target_start: bool = True,
    include_artifact_paths: bool = True,
    default_stats_on_missing: bool = False,
    runner: Callable[..., Any] = subprocess.run,
) -> dict[str, str]:
    counts = work / f"{prefix}_counts.tsv"
    summary = work / f"{prefix}_summary.json"
    assignments = work / f"{prefix}_assignments.tsv"
    sample_qc = work / f"{prefix}_sample_qc.tsv"
    cmd = _build_count_cmd(
        dotmatch,
        targets=fixture.targets,
        reads=fixture.reads,
        sample_label=sample_label,
        target_start=target_start,
        target_length=target_length,
        k=k,
        metric=metric,
        counts=counts,
        summary=summary,
        assignments=assignments,
        sample_qc=sample_qc,
    )
    start = time.perf_counter()
    proc = runner(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    seconds = time.perf_counter() - start
    mismatches = validation_mismatches(summary, fixture.expected) if summary.exists() else ["summary missing"]
    row: dict[str, str] = {
        "tool": "dotmatch_count",
        "workflow": workflow,
        "status": "smoke",
        "target_length": str(target_length),
        "k": str(k),
        "metric": metric,
        "seconds": f"{seconds:.6f}",
        "exit_code": str(proc.returncode),
        "validation_mismatches": str(len(mismatches)),
        "validation_notes": "; ".join(mismatches),
        "command": command_text(cmd),
    }
    if include_target_start:
        row["target_start"] = str(target_start)
    if include_artifact_paths:
        row["counts"] = public_text(counts)
        row["summary"] = public_text(summary)
        row["assignments"] = public_text(assignments)
        row["sample_qc"] = public_text(sample_qc)
    if summary.exists():
        row.update(count_summary_stats(summary))
    elif default_stats_on_missing:
        row.update(DEFAULT_MISSING_SUMMARY_STATS)
    return row


def run_public_dotmatch(
    dotmatch: Path,
    metadata_path: Path,
    metadata: dict[str, Any],
    targets: Path,
    reads: Path,
    work: Path,
    k: int,
    *,
    prefix_base: str,
    sample_label: str,
    workflow: str,
    status: str = "supported",
    runner: Callable[..., Any] = subprocess.run,
) -> dict[str, str]:
    work.mkdir(parents=True, exist_ok=True)
    target_start = int(metadata["target_start"])
    target_length = int(metadata["target_length"])
    prefix = f"{prefix_base}_k{k}"
    counts = work / f"{prefix}_counts.tsv"
    summary = work / f"{prefix}_summary.json"
    assignments = work / f"{prefix}_assignments.tsv"
    sample_qc = work / f"{prefix}_sample_qc.tsv"
    cmd = _build_count_cmd(
        dotmatch,
        targets=targets,
        reads=reads,
        sample_label=sample_label,
        target_start=target_start,
        target_length=target_length,
        k=k,
        metric="hamming",
        counts=counts,
        summary=summary,
        assignments=assignments,
        sample_qc=sample_qc,
    )
    start = time.perf_counter()
    proc = runner(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    seconds = time.perf_counter() - start
    ok = proc.returncode == 0 and summary.exists()
    row = {
        "tool": "dotmatch_count",
        "workflow": workflow,
        "status": status,
        "target_start": str(target_start),
        "target_length": str(target_length),
        "k": str(k),
        "metric": "hamming",
        "seconds": f"{seconds:.6f}",
        "exit_code": str(proc.returncode),
        "validation_mismatches": "0" if ok else "1",
        "validation_notes": "" if ok else "summary missing or command failed",
        "command": command_text(cmd),
        "counts": public_text(counts),
        "summary": public_text(summary),
        "assignments": public_text(assignments),
        "sample_qc": public_text(sample_qc),
        "metadata": public_text(metadata_path),
    }
    if summary.exists():
        row.update(count_summary_stats(summary))
    return row


def build_public_exact_baseline(
    *,
    tool: str,
    script_path: str,
    workflow: str,
    status: str,
    validation_notes: str,
    metadata_path: Path,
    target_start: int | str,
    target_length: int | str,
    stats: dict[str, str],
) -> dict[str, str]:
    cmd = [
        "python3",
        script_path,
        "--include-public",
        "--metadata",
        str(metadata_path),
    ]
    return {
        "tool": tool,
        "workflow": workflow,
        "status": status,
        "target_start": str(target_start),
        "target_length": str(target_length),
        "k": "0",
        "metric": "exact",
        "seconds": "0.000000",
        "exit_code": "0",
        "validation_mismatches": "0",
        "validation_notes": validation_notes,
        "command": command_text(cmd),
        "counts": "",
        "summary": "",
        "assignments": "",
        "sample_qc": "",
        "metadata": public_text(metadata_path),
        "alphabet_policy": "",
        "candidates_verified": "",
        **stats,
    }


def write_csv(
    path: Path,
    rows: list[dict[str, str]] | dict[str, str],
    fields: Sequence[str] = STANDARD_CSV_FIELDS,
) -> None:
    if isinstance(rows, dict):
        rows = [rows]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def build_arg_parser(
    description: str | None,
    *,
    work: Path,
    out: Path,
    report: Path,
    metadata: Path,
    dotmatch: Path = ROOT / "dotmatch",
) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--dotmatch", default=str(dotmatch))
    parser.add_argument("--work", default=str(work))
    parser.add_argument("--out", default=str(out))
    parser.add_argument("--report", default=str(report))
    parser.add_argument("--include-public", action="store_true")
    parser.add_argument("--metadata", default=str(metadata))
    return parser
