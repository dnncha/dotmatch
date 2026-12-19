from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import json
import math
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import time
from urllib.request import Request, urlopen

from bench_guide_counter import SUFFIXES, compare, digest, library_rows, outputs, timed, write_reads

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = "f24de175282064773328e35baf03373e7e3b895d"
BASE = "b8178d04c0f3a901738722861f44d00693bb3bb8"
OLD_SOURCE = "09b8f497cc165bb8ae5eeba936bb1e3cf205dd8378a91344b929c7324b29e21f"
PREFIXES = {
    "ERR376998": "6cd9e309d1a7a23c0e98d69573964dcff574a18bc49b688df097e5643d12bf36",
    "ERR376999": "39ad5225d676b534727d6cc294d49e3333d9b42bf3b76bd68ade362c76a32042",
}
VERSION = "0.9.0"
WORK = Path("benchmarks/work/count-release")
LIBRARY = Path("benchmarks/real/data/yusa_library.csv")
SEED = 20261002 + 1000100
SAMPLES = 500000
MEASURE = WORK / "clock"
ARCHIVE = ROOT / "benchmarks/raw/mageck_yusa_public_reference_spotcheck.json"


def fetch(url, path, sha, length=None):
    if path.exists() and digest(path) == sha:
        return
    for attempt in range(3):
        try:
            headers = {"Range": f"bytes=0-{length - 1}"} if length else {}
            with urlopen(Request(url, headers=headers), timeout=80) as stream:
                path.write_bytes(stream.read(length) if length else stream.read())
            if digest(path) != sha:
                raise ValueError(f"{path.name} has an unexpected digest")
            return
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2)


def public_input(accession, complete=False):
    url = f"https://ftp.sra.ebi.ac.uk/vol1/fastq/ERR376/{accession}/{accession}.fastq.gz"
    path = WORK / f"{accession}.fastq.gz"
    if complete:
        path = WORK / "complete" / path.name
        path.parent.mkdir(parents=True, exist_ok=True)
        expected = json.loads(ARCHIVE.read_bytes())["input_sha256"]
        if expected[LIBRARY.name] != digest(LIBRARY):
            raise ValueError("Reference library differs")
        fetch(url, path, expected[path.name])
        return path
    source = WORK / f"{accession}.gzip-prefix"
    fetch(url, source, PREFIXES[accession], 18 * 1024 * 1024)
    with gzip.open(source, "rb") as stream, path.open("wb") as raw, gzip.GzipFile(
            fileobj=raw, mode="wb", mtime=0, compresslevel=6) as out:
        for i in range(SAMPLES):
            header, sequence, plus, quality = (stream.readline() for _ in range(4))
            if not header.startswith(b"@") or not plus.startswith(b"+") or len(sequence) != len(quality):
                raise ValueError(f"Corrupt record {i + 1} in {accession}")
            out.write(header + sequence + plus + quality)
    return path


def command_line(name, path, mode, k, files, prefix):
    labels = [p.name.split(".")[0] for p in files]
    if mode == "compat":
        start = [path, "count"] if name == "upstream" else [path, "guide-counter", "count"]
        return [*start, "--input", *files, "--samples", *labels, "--library", LIBRARY, "--output", prefix,
                "--offset-sample-size", "100000", "--offset-min-fraction", ".0025"] + (["--exact-match"] if not k else [])
    return [path, "count", "--targets", LIBRARY, *[x for f in files for x in ("--reads", f)],
            "--sample-label", ",".join(labels), "--target-start", "24", "--target-length", "19", "--metric", "hamming",
            "--k", str(k), "--ambiguity-policy", "best", "--auto-offset", "6", "--auto-offset-sample", "100000",
            "--offset-min-fraction", ".0025", "--offset-mode", "multi", "--threads", "1",
            "--out", str(prefix) + ".tsv", "--summary", str(prefix) + ".json"]


def build(upstream):
    old = WORK / "baseline.c"
    fetch(f"https://raw.githubusercontent.com/dnncha/dotmatch/{BASE}/src/qda.c", old, OLD_SOURCE)
    tools = {}
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=upstream, text=True).strip() != UPSTREAM:
        raise ValueError("Wrong comparator checkout")
    if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=upstream):
        raise ValueError("Modified comparator checkout")
    subprocess.run(["cargo", "build", "--release", "--locked"], cwd=upstream, check=True)
    subprocess.run(["bash", "scripts/build_fast_zlib.sh"], stdout=subprocess.DEVNULL, check=True)
    subprocess.run(["cc", "-O2", "-std=c11", "benchmarks/measure_command.c", "-o", MEASURE], check=True)
    for name in ("previous", "system", "release"):
        version = "0.8.0" if name == "previous" else VERSION
        tools[name] = WORK / name
        subprocess.run(["cc", "-O3", "-std=c11", "-Iinclude", "-Isrc", f'-DDOTMATCH_VERSION="{version}"',
                        old if name == "previous" else "src/qda.c", "src/qdalign.c", "src/qdmetal_stub.c", "-o",
                        tools[name], "build/zlib-ng/libz.a" if name == "release" else "-lz", "-pthread"], check=True)
    tools["upstream"] = upstream / "target/release/guide-counter"
    return tools


def standard_counts(prefix):
    payload = json.loads(Path(str(prefix) + ".json").read_text())
    fields = ["sample", "selected_target_starts", "total_reads", "assigned_unique", "assigned_exact",
              "assigned_corrected", "ambiguous", "unmatched", "invalid"]
    samples = [{key: sample[key] for key in fields} for sample in payload["samples"]]
    return {"matrix": digest(Path(str(prefix) + ".tsv")), "samples": samples}


def rotate(names, number):
    start = (number // 2) % len(names)
    order = names[start:] + names[:start]
    return order[::-1] if number % 2 else order


def benchmark(tools, kind, files, mode, k, repeats, total=1000000):
    case = {"workload": kind, "inputs": [str(f.name) for f in files], "mode": mode, "k": k, "measurements": []}
    names = list(tools) if mode == "compat" else list(tools)[:-1]
    expected = None
    checked = {}
    for number in range(repeats + 1):
        for order, name in enumerate(rotate(names, number - 1 if number else 0)):
            prefix = WORK / f"result-{name}"
            command = list(map(str, command_line(name, tools[name], mode, k, files, prefix)))
            for suffix in (*SUFFIXES, "tsv", "json"):
                Path(str(prefix) + "." + suffix).unlink(missing_ok=True)
            seconds, cpu, rss, status = timed(command, WORK / f"{name}.log", MEASURE)
            if status or not all(math.isfinite(x) and x > 0 for x in (seconds, cpu, rss)):
                raise ValueError("Invalid process measurement")
            if mode == "compat":
                hashes = {suffix: digest(Path(str(prefix) + "." + suffix)) for suffix in SUFFIXES}
                if name not in checked:
                    result = outputs(prefix)
                    if sum(int(r["total_reads"]) for r in result["stats"]) != total:
                        raise ValueError("The expected reads were not processed")
                    if expected is not None and any(compare(expected, result)):
                        raise ValueError("Comparator outputs differ")
                    if expected is None:
                        expected = result
                    checked[name] = hashes
                    case["canonical_counts_sha256"] = result["counts_sha256"]
                    case["mapped_by_sample"] = result["mapped_by_sample"]
                elif checked[name] != hashes:
                    raise ValueError(f"Output changed in repeat {number} for {name}")
            else:
                record = standard_counts(prefix)
                if expected is None:
                    expected = record
                    case["matrix_sha256"] = record["matrix"]
                    case["samples"] = record["samples"]
                if expected != record:
                    raise ValueError("The ordinary count command changed its output")
            if number:
                case["measurements"].append({"repeat": number, "order": order, "tool": name,
                    "wall_s": seconds, "cpu_s": cpu, "rss_kib": rss, "exit": status})
        print(kind, mode, k, "warm-up" if not number else number, flush=True)
    case["file_hashes"] = checked
    rows = case["measurements"]
    for name in names:
        times = [r["wall_s"] for r in rows if r["tool"] == name]
        memory = [r["rss_kib"] for r in rows if r["tool"] == name]
        print(f"{kind} {mode} k{k} {name} {median(times):.4f}s {median(memory) / 1024:.2f} MiB", flush=True)
    return case


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", required=True, type=Path)
    parser.add_argument("--repeats", type=int, default=8)
    parser.add_argument("--out", type=Path, default=WORK / "report.json")
    parser.add_argument("--only", choices=["simulated", "archived", "complete"])
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("Linux is required for CPU affinity and peak RSS reporting")
    if args.repeats < 5:
        parser.error("Use at least five measured repeats")
    root = args.upstream.resolve()
    os.chdir(ROOT)
    WORK.mkdir(parents=True, exist_ok=True)
    tools = build(root)
    targets = [row[1].encode() for row in library_rows(LIBRARY)]
    if len(targets) != 87437:
        raise ValueError("Unexpected library size")
    inputs = {}
    total = 1000000
    if args.only == "complete":
        total = json.loads(ARCHIVE.read_bytes())["input_reads"]
        inputs["complete"] = [public_input(accession, True) for accession in PREFIXES]
        tools = {name: tools[name] for name in ("release", "upstream")}
    if args.only in (None, "simulated"):
        simulated = WORK / "simulated.fastq.gz"
        write_reads(simulated, targets, 1000000, SEED)
        inputs["simulated"] = [simulated]
    if args.only in (None, "archived"):
        inputs["archived"] = [public_input(accession) for accession in PREFIXES]
    cpu = Path("/proc/cpuinfo").read_text()
    report = {
        "schema": "dotmatch.count-release.v1", "generated": datetime.now(timezone.utc).isoformat(),
        "baseline": BASE, "upstream": UPSTREAM, "seed": SEED, "targets": len(targets),
        "repeats": args.repeats, "reads_per_workload": total,
        "cpu": next(item.split(":", 1)[1].strip() for item in cpu.splitlines() if item.startswith("model name")),
        "affinity": sorted(os.sched_getaffinity(0)), "platform": platform.platform(),
        "python": platform.python_version(), "cc": subprocess.check_output(["cc", "--version"], text=True).splitlines()[0],
        "rust": subprocess.check_output(["rustc", "--version"], text=True).strip(),
        "source_sha256": {name: digest(ROOT / name) for name in [
            "src/qda.c", "src/target_table.h", "src/qdalign.c", "scripts/bench_count_release.py",
            "scripts/bench_guide_counter.py", "scripts/build_fast_zlib.sh", "benchmarks/measure_command.c"]},
        "binary_sha256": {name: digest(path) for name, path in tools.items()},
        "cargo_lock_sha256": digest(root / "Cargo.lock"),
        "zlib_ng_sha256": Path("build/zlib-ng/source.sha256").read_text().strip(),
        "files": {p.name: digest(p) for p in [LIBRARY, *[f for files in inputs.values() for f in files]]}, "cases": [],
    }
    for kind, files in inputs.items():
        modes = ["compat", "count"] if kind == "simulated" else ["compat"]
        for mode in modes:
            for k in (0, 1):
                report["cases"].append(benchmark(tools, kind, files, mode, k, args.repeats, total))
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Verified {len(report['cases'])} comparisons against all repeats.", flush=True)


if __name__ == "__main__":
    main()
