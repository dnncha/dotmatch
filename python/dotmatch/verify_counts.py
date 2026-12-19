from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from . import __version__
from .native import find_native_cli

ENGINE_SHA256 = "4ce97b0ed87dde10f019b0dcb3f9983611eabf8ee771e9d8b159c2d12b320794"
MODES = ((0, "best"), (1, "best"), (1, "radius"))
OUTCOME_KEYS = ("assigned", "ambiguous", "unmatched", "invalid")


def _unique(items: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in items:
        if key in obj:
            raise ValueError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def _fingerprint(path: Path) -> str:
    if not path.is_file():
        raise ValueError(f"expected a regular file for {path.name!r}")
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def _integer(value: object, lower: int, upper: int, field: str) -> int:
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"invalid {field} in run details")
    return value


def _read_receipt(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("expected a run details JSON file under 2 MiB")
    obj = json.loads(path.read_bytes(), object_pairs_hook=_unique)
    if not isinstance(obj, dict) or obj.get("format") != "dotmatch.local-count.v1":
        raise ValueError("expected DotMatch browser run details")
    if obj.get("engine_sha256") != ENGINE_SHA256:
        raise ValueError("unrecognized browser engine checksum for this version of DotMatch")
    if obj.get("metric") != "hamming" or obj.get("policy_order") != ["exact", "best", "radius"]:
        raise ValueError("unexpected metric or rule order")
    k = _integer(obj.get("k"), 0, 1, "k")
    if (k, obj.get("ambiguity_policy")) not in MODES:
        raise ValueError("unexpected rule")
    width = _integer(obj.get("target_length"), 1, 32, "target length")
    _integer(obj.get("target_start_zero_based"), 0, 8191 - width, "start position")
    _integer(obj.get("targets"), 1, 100000, "number of targets")
    samples = obj.get("samples")
    if not isinstance(samples, list) or not 1 <= len(samples) <= 12:
        raise ValueError("expected 1 to 12 samples")
    seen: set[str] = set()
    for sample in samples:
        if not isinstance(sample, dict):
            raise ValueError("missing sample record")
        label = sample.get("label")
        if not isinstance(label, str) or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,119}", label):
            raise ValueError("invalid sample label")
        if label in seen or label.lower() in {"sgrna", "gene"}:
            raise ValueError("ambiguous sample label")
        seen.add(label)
        total = _integer(sample.get("total"), 1, 2**53 - 1, "record count")
        _integer(sample.get("changed"), 0, total, "changed records")
        _integer(sample.get("bytes"), 1, 2**53 - 1, "file size")
        outcomes = sample.get("outcomes")
        if not isinstance(outcomes, list) or len(outcomes) != len(MODES):
            raise ValueError("expected outcomes for three rules")
        for counts in outcomes:
            if not isinstance(counts, dict) or set(counts) != set(OUTCOME_KEYS):
                raise ValueError("missing or unexpected outcome")
            if sum(_integer(counts[key], 0, total, key) for key in OUTCOME_KEYS) != total:
                raise ValueError("outcomes do not add up to the sample total")
    return obj


def _state(path: Path) -> tuple[int, int, int, int, int]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def verify(run: Path, matrix: Path, library: Path, reads: Sequence[Path]) -> dict[str, object]:
    record = _read_receipt(run)
    samples = record["samples"]
    if len(reads) != len(samples):
        raise ValueError("supply one FASTQ per sample in the order shown in the run details")
    inputs = [(library, record["library_sha256"]), (matrix, record["matrix_sha256"])]
    for sample, path in zip(samples, reads):
        if path.stat().st_size != sample["bytes"]:
            raise ValueError(f"file size differs for {sample['label']}")
        inputs.append((path, sample["sha256"]))
    source_state = [_state(path) for path, _ in inputs]
    for path, digest in inputs:
        if _fingerprint(path) != digest:
            raise ValueError(f"SHA-256 differs for {path.name!r}")
    native = find_native_cli()
    selected = (record["k"], record["ambiguity_policy"])
    labels = [sample["label"] for sample in samples]
    totals: list[list[dict[str, int]]] = []
    with tempfile.TemporaryDirectory(prefix="dotmatch-replay-") as workdir:
        for index, (k, policy) in enumerate(MODES):
            out = Path(workdir) / f"{index}.tsv"
            summary = Path(workdir) / f"{index}.json"
            command = [str(native), "count", "--targets", str(library.resolve()),
                       *[arg for path in reads for arg in ("--reads", str(path.resolve()))],
                       "--sample-label", ",".join(labels), "--metric", "hamming", "--k", str(k),
                       "--ambiguity-policy", policy, "--target-start", str(record["target_start_zero_based"]),
                       "--target-length", str(record["target_length"]), "--format", "mageck",
                       "--backend", "cpu", "--threads", "1", "--out", str(out), "--summary", str(summary)]
            process = subprocess.run(command, capture_output=True, check=False)
            if process.returncode:
                raise ValueError(f"native count failed for k={k} and rule {policy}. Check the input formats")
            meta = json.loads(summary.read_bytes())
            stats = meta["samples"]
            if meta["n_targets"] != record["targets"] or [item["sample"] for item in stats] != labels:
                raise ValueError("target or sample dimensions differ")
            if (k, policy) == selected and _fingerprint(out) != record["matrix_sha256"]:
                raise ValueError("native counts differ from the exported matrix")
            for sample, row in zip(samples, stats):
                actual = {name: row[name] for name in ("ambiguous", "unmatched", "invalid")}
                actual["assigned"] = row["assigned_unique"]
                if row["total_reads"] != sample["total"] or actual != sample["outcomes"][index]:
                    raise ValueError(f"outcomes differ for {sample['label']} under k={k} and rule {policy}")
            totals.append(stats)
    for i, sample in enumerate(samples):
        exact, best, radius = (rows[i] for rows in totals)
        changes = exact["unmatched"] - best["unmatched"] + exact["assigned_unique"] - radius["assigned_exact"]
        if sample["changed"] != changes:
            raise ValueError(f"changed-record count differs for {sample['label']}")
    if source_state != [_state(path) for path, _ in inputs]:
        raise ValueError("input files changed during verification")
    return {
        "status": "verified",
        "dotmatch_version": __version__,
        "matrix_sha256": record["matrix_sha256"],
        "samples": len(samples),
        "records": sum(s["total"] for s in samples),
        "targets": record["targets"],
        "rules_replayed": len(MODES),
        "scope": "Input digests, selected matrix, all outcome totals and changed-record counts. No origin authentication.",
    }


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="dotmatch verify-counts",
        description="Recompute a browser count locally and check its matrix, record totals and input checksums.",
    )
    parser.add_argument("--run", required=True, type=Path, help="Downloaded run details JSON")
    parser.add_argument("--counts", required=True, type=Path, help="Downloaded TSV count table")
    parser.add_argument("--library", required=True, type=Path, help="Original target table")
    parser.add_argument("--reads", required=True, type=Path, nargs="+", help="Original FASTQs in sample order")
    args = parser.parse_args(argv)
    try:
        result = verify(args.run, args.counts, args.library, args.reads)
    except (ValueError, KeyError, TypeError, OSError, RecursionError) as error:
        print(f"dotmatch verify-counts failed — {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0
