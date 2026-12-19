from __future__ import annotations

import argparse
import csv
import ctypes
import gzip
import hashlib
import itertools
import json
from pathlib import Path
import platform
import subprocess
import tempfile

import numpy as np

from bench_guide_counter import digest, library_rows, outputs

ROOT = Path(__file__).resolve().parents[1]
INPUTS = [
    ("ERR376998", "ERR376998", 100000, 350000),
    ("ERR376999", "ERR376999", 100000, 350000),
    ("SRR8297997", "plasmid", 25000, 75000),
    ("SRR8297837", "RepA", 25000, 75000),
    ("SRR8297839", "RepB", 25000, 75000),
    ("SRR8297841", "RepC", 25000, 75000),
]
BRUNELLO = "broadgpp-brunello-library-corrected.txt"
YUSA = ROOT / "benchmarks/real/data/yusa_library.csv"


def build_probe(work):
    out = work / "probe.so"
    subprocess.run(["cc", "-O3", "-std=c11", "-fPIC", "-shared", "-Iinclude", "tests/check_counter_windows.c",
                    "src/qdalign.c", "src/qdmetal_stub.c", "-lz", "-pthread", "-o", str(out)], cwd=ROOT, check=True)
    lib = ctypes.CDLL(str(out))
    lib.verify_windows.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_size_t,
                                   ctypes.c_int, ctypes.c_void_p]
    lib.verify_windows.restype = ctypes.c_int
    return lib


def records(source, skip, count, fastq):
    strings = []
    sha = hashlib.sha256()
    with gzip.open(source, "rb") as stream, fastq.open("wb") as out:
        for _ in range(skip * 4):
            if not stream.readline():
                raise ValueError(f"{source.name}: missing prefix")
        for _ in range(count):
            header, sequence, plus, quality = (stream.readline() for _ in range(4))
            seq = sequence.rstrip(b"\r\n")
            if not header.startswith(b"@") or not plus.startswith(b"+") or len(quality.rstrip(b"\r\n")) != len(seq):
                raise ValueError(f"{source.name}: malformed record")
            block = header + sequence + plus + quality
            sha.update(block)
            out.write(block)
            strings.append(seq)
    if len(set(map(len, strings))) != 1:
        raise ValueError("This verification corpus requires constant record width")
    return np.frombuffer(b"".join(strings), dtype=np.uint8).reshape(count, -1), sha.hexdigest()


def gpu_truth(targets, windows, batch):
    import torch

    alphabet = torch.tensor(list(b"ACGT"), device="cuda", dtype=torch.uint8)
    dictionary = torch.as_tensor(targets, device="cuda")
    encoded = (dictionary[:, :, None] == alphabet).flatten(1).half().T.contiguous()
    width = windows.shape[1]
    result = np.empty((len(windows), 3), dtype=np.int32)
    for start in range(0, len(windows), batch):
        x = torch.as_tensor(windows[start:start + batch], device="cuda")
        matches = (x[:, :, None] == alphabet).flatten(1)
        valid = matches.sum(1) == width
        scores, ids = (matches.half() @ encoded).topk(2, 1)
        best = width - scores[:, 0].int()
        tied = scores[:, 0] == scores[:, 1]
        accepted = valid & ~tied
        exact = torch.where(accepted & (best == 0), ids[:, 0].int(), -1)
        within = torch.where(accepted & (best <= 1), ids[:, 0].int(), -1)
        state = torch.where(~valid, -1, torch.where(best > 1, 0, torch.where(tied, 2, 1)))
        result[start:start + len(x)] = torch.stack([exact, within, state], 1).cpu().numpy()
    return result


def scalar_truth(targets, windows):
    results = []
    for query in windows:
        if set(query.tobytes()) - set(b"ACGT"):
            results.append((-1, -1, -1))
            continue
        distances = np.count_nonzero(targets != query, axis=1)
        nearest = np.flatnonzero(distances == distances.min())
        best = distances[nearest[0]]
        state = 0 if best > 1 else (1 if len(nearest) == 1 else 2)
        results.append((nearest[0] if best == 0 else -1, nearest[0] if state == 1 else -1, state))
    return np.array(results, dtype=np.int32)


def check_cli(work, library, fastq, names, expected, k):
    prefix = work / f"result-{k}"
    command = [str(ROOT / "dotmatch"), "guide-counter", "count", "--input", str(fastq), "--library", str(library),
               "--samples", "audit", "--offset-sample-size", "100000", "--offset-min-fraction", ".0025",
               "--output", str(prefix)]
    if not k:
        command.append("--exact-match")
    subprocess.run(command, check=True)
    actual = outputs(prefix)
    hits = np.count_nonzero(expected[:100000] >= 0, axis=0)
    selected = np.flatnonzero((hits > 0) & (hits * 400 >= hits.sum()))
    rows = expected[:, selected].ravel()
    counts = np.bincount(rows[rows >= 0], minlength=len(names))
    if set(actual["matrix"]) != set(names) or int(actual["stats"][0]["total_reads"]) != len(expected):
        raise AssertionError("Wrong result dimensions")
    errors = sum(actual["matrix"][name][0] != value for name, value in zip(names, counts))
    if errors:
        raise AssertionError(f"{errors} row totals differ")
    return {"selected_offsets": selected.tolist(), "count_mismatches": int(errors),
            "count_matrix_sha256": actual["counts_sha256"], "counted": int(counts.sum())}


def verify(work, lib, library, matrix, fastq, gpu, batch):
    rows = library_rows(library)
    targets = np.array([list(r[1].encode("ascii")) for r in rows], dtype=np.uint8)
    if not np.isin(targets, list(b"ACGT")).all():
        raise ValueError("Unexpected dictionary alphabet")
    length = targets.shape[1]
    windows = np.lib.stride_tricks.sliding_window_view(matrix, length, axis=1).reshape(-1, length).copy()
    truth = gpu_truth(targets, windows, batch) if gpu else scalar_truth(targets, windows)
    if gpu:
        subset = np.linspace(0, len(windows) - 1, 64, dtype=int)
        np.testing.assert_array_equal(scalar_truth(targets, windows[subset]), truth[subset])
    summary = {"targets": len(targets), "width": length, "records": len(matrix), "windows": len(windows),
               "comparisons": len(windows) * len(targets), "library_sha256": digest(library),
               "outcomes_k1": {name: int((truth[:, 2] == code).sum()) for code, name in
                               [(-1, "invalid"), (0, "none"), (1, "unique"), (2, "ambiguous")]}}
    for k in (0, 1):
        actual = np.empty(len(windows), dtype=np.int32)
        if lib.verify_windows(bytes(library), matrix.tobytes(), len(matrix), matrix.shape[1], k, actual.ctypes.data):
            raise AssertionError("The compact implementation did not run")
        expected = truth[:, k].copy()
        expected[truth[:, 2] == -1] = -3
        if k:
            expected[truth[:, 2] == 2] = -2
        errors = int(np.count_nonzero(actual != expected))
        if errors:
            raise AssertionError(f"k={k}: {errors} per-window decisions differ")
        summary[f"k{k}"] = {"window_mismatches": errors, "decisions_sha256": hashlib.sha256(actual.tobytes()).hexdigest(),
                            **check_cli(work, library, fastq, [r[0] for r in rows], truth[:, k].reshape(len(matrix), -1), k)}
    return summary


def fixture(work, lib, gpu, batch):
    library = work / "fixture.tsv"
    with library.open("w") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["guide", "sequence", "gene"])
        for i, t in enumerate(itertools.product("ACGT", repeat=4)):
            if i % 17 in (0, 1):
                writer.writerow([f"row{i}", "".join(t), f"tag{i}"])
    reads = ["".join(w) for w in itertools.product("ACGTN", repeat=5)]
    fastq = work / "fixture.fastq"
    fastq.write_text("".join(f"@r{i}\n{seq}\n+\nIIIII\n" for i, seq in enumerate(reads)))
    matrix = np.frombuffer("".join(reads).encode(), dtype=np.uint8).reshape(-1, 5)
    result = verify(work, lib, library, matrix, fastq, gpu, batch)
    if not all(result["outcomes_k1"].values()):
        raise AssertionError(f"Missing state in control {result}")
    print("Exhaustive five-symbol control passed", result["outcomes_k1"], flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--size", choices=["control", "smoke", "full"], default="control")
    parser.add_argument("--batch", type=int, default=2048)
    args = parser.parse_args()
    gpu = args.size != "control"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        lib = build_probe(work)
        fixture(work, lib, gpu, args.batch)
        if not gpu:
            return
        import torch

        if not args.data or not args.out:
            parser.error("--data and --out are required for public data verification")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        report = {"scope": args.size, "torch": torch.__version__, "device": torch.cuda.get_device_name(),
                  "python": platform.python_version(), "numpy": np.__version__, "batch": args.batch,
                  "hashes": {name: digest(ROOT / name) for name in
                             ["scripts/verify_count_dictionary.py", "tests/check_counter_windows.c", "src/qda.c", "src/qdalign.c", "src/target_table.h", "dotmatch"]},
                  "samples": []}
        for accession, label, skip, count in INPUTS:
            source = args.data / (f"{label}.fastq.gz" if label.startswith("ERR") else f"{label}.subsample100000.fastq.gz")
            if not source.exists() and label.startswith("ERR"):
                source = args.data / f"{label}.gzip-prefix"
            library = YUSA if label.startswith("ERR") else args.data / BRUNELLO
            fastq = work / "public.fastq"
            n = 256 if args.size == "smoke" else count
            matrix, checksum = records(source, skip, n, fastq)
            result = verify(work, lib, library, matrix, fastq, True, args.batch)
            report["samples"].append({"accession": accession, "skip": skip, "records_sha256": checksum, **result})
            output = args.out.with_suffix(".partial")
            output.write_text(json.dumps(report, indent=2) + "\n")
            output.replace(args.out)
            print(accession, n, result["windows"], result["outcomes_k1"], flush=True)


if __name__ == "__main__":
    main()
