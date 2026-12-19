from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import pytest

from dotmatch.verify_counts import ENGINE_SHA256, main


def build_run(folder: Path) -> list[str]:
    rows = ["nAAAA", "nAAAC", "nAAAT", "ntttt", "nTTTN", "nGGGG", "nA"]
    raw = "".join(f"@r{i}\n{value}\n+\n{'I' * len(value)}\n" for i, value in enumerate(rows)).encode()
    fastq = folder / "observations.fq.gz"
    fastq.write_bytes(gzip.compress(raw, mtime=0))
    table = folder / "library.tsv"
    table.write_text("target_id\tsequence\tgene\nx\tAAAA\talpha\na\tAAAC\tbeta\nz\tTTTT\tgamma\n")
    matrix = folder / "counts.tsv"
    matrix.write_text("sgRNA\tGene\tsample\nx\talpha\t1\na\tbeta\t1\nz\tgamma\t2\n")

    def checksum(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    run = folder / "run.json"
    run.write_text(json.dumps({
        "format": "dotmatch.local-count.v1", "engine_sha256": ENGINE_SHA256,
        "targets": 3, "library_sha256": checksum(table), "matrix_sha256": checksum(matrix),
        "metric": "hamming", "k": 1, "ambiguity_policy": "best", "target_start_zero_based": 1,
        "target_length": 4, "policy_order": ["exact", "best", "radius"], "ignored_columns": [],
        "samples": [{"label": "sample", "total": 7, "bytes": fastq.stat().st_size,
                     "sha256": checksum(fastq), "changed": 4, "outcomes": [
                         {"assigned": 3, "ambiguous": 0, "unmatched": 3, "invalid": 1},
                         {"assigned": 4, "ambiguous": 1, "unmatched": 1, "invalid": 1},
                         {"assigned": 2, "ambiguous": 3, "unmatched": 1, "invalid": 1},
                     ]}],
    }))
    return ["--run", str(run), "--counts", str(matrix), "--library", str(table), "--reads", str(fastq)]


def test_replay(tmp_path, capsys):
    argv = build_run(tmp_path)
    assert main(argv) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == "verified" and data["rules_replayed"] == 3 and data["records"] == 7
    assert {p.name for p in tmp_path.iterdir()} == {"observations.fq.gz", "counts.tsv", "library.tsv", "run.json"}


@pytest.mark.parametrize("change", ["reads", "table", "matrix", "forged", "summary", "changed", "engine", "position",
                                     "boolean", "duplicate", "label", "order", "malformed"])
def test_tampering(tmp_path, capsys, change):
    argv = build_run(tmp_path)
    run = Path(argv[1])
    record = json.loads(run.read_text())
    if change in {"reads", "table", "matrix"}:
        path = Path(argv[{"reads": 7, "table": 5, "matrix": 3}[change]])
        path.write_bytes(b"X" + path.read_bytes()[1:])
    if change == "forged":
        path = Path(argv[3])
        path.write_bytes(path.read_bytes().replace(b"alpha\t1", b"alpha\t2"))
        record["matrix_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    if change == "summary":
        record["samples"][0]["outcomes"][2].update({"ambiguous": 2, "assigned": 3})
    if change == "changed":
        record["samples"][0]["changed"] = 0
    if change == "engine":
        record["engine_sha256"] = "0" * 64
    if change == "position":
        record["target_start_zero_based"] = 0
    if change == "boolean":
        record["k"] = True
    if change == "label":
        record["samples"][0]["label"] = "--out"
    if change == "order":
        record["policy_order"].reverse()
    run.write_text(json.dumps(record))
    if change == "duplicate":
        run.write_text('{"k":0,' + run.read_text()[1:])
    if change == "malformed":
        run.write_text('{"format": "dotmatch.local-count.v1", "k":')
    assert main(argv) != 0
    output = capsys.readouterr()
    assert "failed" in output.err and not output.out
