#!/usr/bin/env python3
"""Equivalence and regression tests for `dotmatch audit` (exact and fast modes)."""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOTMATCH_BIN = Path(os.environ.get("DOTMATCH_BIN", str(ROOT / "dotmatch")))


def edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if la == 0:
        return lb
    if lb == 0:
        return la
    prev = list(range(lb + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i] + [0] * lb
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[lb]


def edit_distance_leq1(a: str, b: str) -> bool:
    if a == b:
        return True
    la, lb = len(a), len(b)
    if la == lb:
        diffs = 0
        for ca, cb in zip(a, b):
            if ca != cb:
                diffs += 1
                if diffs > 1:
                    return False
        return True
    if la + 1 == lb:
        i = 0
        while i < la and a[i] == b[i]:
            i += 1
        return a[i:] == b[i + 1 :]
    if la == lb + 1:
        i = 0
        while i < lb and a[i] == b[i]:
            i += 1
        return a[i + 1 :] == b[i:]
    return False


def hamming_distance(a: str, b: str) -> int | None:
    if len(a) != len(b):
        return None
    return sum(1 for ca, cb in zip(a, b) if ca != cb)


def k1_variants(seq: str) -> set[str]:
    out = {seq}
    dna = "ACGT"
    n = len(seq)
    for pos in range(n):
        for ch in dna:
            if seq[pos] != ch:
                out.add(seq[:pos] + ch + seq[pos + 1 :])
    if n > 0:
        for pos in range(n):
            out.add(seq[:pos] + seq[pos + 1 :])
    for pos in range(n + 1):
        for ch in dna:
            out.add(seq[:pos] + ch + seq[pos:])
    return out


class UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if ra < rb:
            self.parent[rb] = ra
        else:
            self.parent[ra] = rb


def oracle_audit(targets: list[tuple[str, str]], k: int, mode: str) -> dict[str, str]:
    n = len(targets)
    uf = UnionFind(n)
    nearest_dist = [-1] * n
    nearest_idx = [-1] * n
    near_k1 = [0] * n
    min_dist = -1
    min_hamming = -1
    pairs_d0 = 0
    pairs_d1 = 0
    pairs_d2 = 0
    pairs_within_k = 0
    risk_pairs_k1 = 0
    risk_pairs_k2 = 0
    risk_pairs_h2 = 0
    risk_pairs_h3 = 0

    pair_lines = [
        "target_a\ttarget_b\tsequence_a\tsequence_b\tdistance\trisk_at_k1\trisk_at_k2\texample_ambiguous_query"
    ]
    for i in range(n):
        id_i, seq_i = targets[i]
        for j in range(i + 1, n):
            id_j, seq_j = targets[j]
            d = edit_distance(seq_i, seq_j)
            if mode == "fast" and d > 2:
                continue
            if min_dist < 0 or d < min_dist:
                min_dist = d
            if nearest_dist[i] < 0 or d < nearest_dist[i]:
                nearest_dist[i] = d
                nearest_idx[i] = j
            if nearest_dist[j] < 0 or d < nearest_dist[j]:
                nearest_dist[j] = d
                nearest_idx[j] = i
            if d == 0:
                pairs_d0 += 1
            if d == 1:
                pairs_d1 += 1
            if d == 2:
                pairs_d2 += 1
            if d <= k:
                pairs_within_k += 1
            if d <= 2:
                risk_pairs_k1 += 1
                near_k1[i] += 1
                near_k1[j] += 1
                uf.union(i, j)
            if mode == "exact":
                if d <= 4:
                    risk_pairs_k2 += 1
                hd = hamming_distance(seq_i, seq_j)
                if hd is not None:
                    if min_hamming < 0 or hd < min_hamming:
                        min_hamming = hd
                    if hd <= 4:
                        risk_pairs_h2 += 1
                    if hd <= 6:
                        risk_pairs_h3 += 1
                if d <= 2 or d <= 2 * k:
                    example = seq_i if d == 0 else ""
                    pair_lines.append(
                        f"{id_i}\t{id_j}\t{seq_i}\t{seq_j}\t{d}\t"
                        f"{'yes' if d <= 2 else 'no'}\t{'yes' if d <= 4 else 'no'}\t{example}"
                    )
            else:
                pair_lines.append(
                    f"{id_i}\t{id_j}\t{seq_i}\t{seq_j}\t{d}\t"
                    f"{'yes' if d <= 2 else 'no'}\tnot_computed\t"
                )

    safety_lines = [
        "target_id\tsequence\tnearest_target\tnearest_distance\tsafe_at_k1\tsafe_at_k2\tnum_nearby_k1_risk_targets"
    ]
    for i, (tid, seq) in enumerate(targets):
        near_id = "" if nearest_idx[i] < 0 else targets[nearest_idx[i]][0]
        nd = nearest_dist[i]
        safe_k1 = "yes" if (nd < 0 or nd >= 3) else "no"
        safe_k2 = "not_computed" if mode == "fast" else ("yes" if (nd < 0 or nd >= 5) else "no")
        safety_lines.append(f"{tid}\t{seq}\t{near_id}\t{nd}\t{safe_k1}\t{safe_k2}\t{near_k1[i]}")

    cluster_lines = ["cluster_id\ttarget_id\tsequence"]
    for i, (tid, seq) in enumerate(targets):
        if near_k1[i] == 0:
            continue
        cluster_lines.append(f"{uf.find(i)}\t{tid}\t{seq}")

    all_variants: set[str] = set()
    for _, seq in targets:
        all_variants.update(k1_variants(seq))
    targets_by_len: dict[int, list[str]] = {}
    for _, seq in targets:
        targets_by_len.setdefault(len(seq), []).append(seq)
    ambig_rows: list[tuple[str, int]] = []
    for v in sorted(all_variants):
        lv = len(v)
        within = 0
        for cand_len in (lv - 1, lv, lv + 1):
            for seq in targets_by_len.get(cand_len, ()):
                if edit_distance_leq1(v, seq):
                    within += 1
        if within >= 2:
            ambig_rows.append((v, within))
    ambig_lines = ["query_variant\ttargets_within_k1"] + [f"{v}\t{c}" for v, c in ambig_rows]

    unique_sequences = len({seq for _, seq in targets})
    recommended_k = k if (pairs_d0 == 0 and (k == 0 or risk_pairs_k1 == 0)) else 0

    if mode == "fast":
        min_edit_str = ">=3" if min_dist < 0 else str(min_dist)
        summary_tsv = "\n".join(
            [
                "metric\tvalue",
                "audit_mode\tfast",
                f"targets\t{n}",
                f"unique_sequences\t{unique_sequences}",
                f"duplicate_sequences\t{n - unique_sequences}",
                f"min_edit_distance\t{min_edit_str}",
                f"safe_at_k0\t{'yes' if pairs_d0 == 0 else 'no'}",
                f"safe_at_k1\t{'yes' if risk_pairs_k1 == 0 else 'no'}",
                "safe_at_k2\tnot_computed",
                "safe_at_hamming_k2\tnot_computed",
                "safe_at_hamming_k3\tnot_computed",
                f"pairs_distance_0\t{pairs_d0}",
                f"pairs_distance_1\t{pairs_d1}",
                f"pairs_distance_2\t{pairs_d2}",
                f"pairs_within_requested_k\t{pairs_within_k}",
                f"risk_pairs_for_k1\t{risk_pairs_k1}",
                "risk_pairs_for_k2\tnot_computed",
                "risk_pairs_for_hamming_k2\tnot_computed",
                "risk_pairs_for_hamming_k3\tnot_computed",
                f"ambiguous_query_variants_k1\t{len(ambig_rows)}",
                f"recommended_k\t{recommended_k}",
            ]
        ) + "\n"
        summary_json_obj = {
            "audit_mode": "fast",
            "k": k,
            "targets": n,
            "unique_sequences": unique_sequences,
            "duplicate_sequences": n - unique_sequences,
            "min_edit_distance": ">=3" if min_dist < 0 else min_dist,
            "min_hamming_distance": None,
            "safe_at_k0": pairs_d0 == 0,
            "safe_at_k1": risk_pairs_k1 == 0,
            "safe_at_k2": None,
            "safe_at_hamming_k2": None,
            "safe_at_hamming_k3": None,
            "pairs_distance_0": pairs_d0,
            "pairs_distance_1": pairs_d1,
            "pairs_distance_2": pairs_d2,
            "pairs_within_requested_k": pairs_within_k,
            "risk_pairs_for_k1": risk_pairs_k1,
            "risk_pairs_for_k2": None,
            "risk_pairs_for_hamming_k2": None,
            "risk_pairs_for_hamming_k3": None,
            "ambiguous_query_variants_k1": len(ambig_rows),
            "recommended_k": recommended_k,
        }
    else:
        min_hamming_str = str(min_hamming) if min_hamming >= 0 else "not_computed"
        summary_tsv = "\n".join(
            [
                "metric\tvalue",
                "audit_mode\texact",
                f"targets\t{n}",
                f"unique_sequences\t{unique_sequences}",
                f"duplicate_sequences\t{n - unique_sequences}",
                f"min_edit_distance\t{min_dist}",
                f"min_hamming_distance\t{min_hamming_str}",
                f"safe_at_k0\t{'yes' if pairs_d0 == 0 else 'no'}",
                f"safe_at_k1\t{'yes' if risk_pairs_k1 == 0 else 'no'}",
                f"safe_at_k2\t{'yes' if risk_pairs_k2 == 0 else 'no'}",
                f"safe_at_hamming_k2\t{'yes' if risk_pairs_h2 == 0 else 'no'}",
                f"safe_at_hamming_k3\t{'yes' if risk_pairs_h3 == 0 else 'no'}",
                f"pairs_distance_0\t{pairs_d0}",
                f"pairs_distance_1\t{pairs_d1}",
                f"pairs_distance_2\t{pairs_d2}",
                f"pairs_within_requested_k\t{pairs_within_k}",
                f"risk_pairs_for_k1\t{risk_pairs_k1}",
                f"risk_pairs_for_k2\t{risk_pairs_k2}",
                f"risk_pairs_for_hamming_k2\t{risk_pairs_h2}",
                f"risk_pairs_for_hamming_k3\t{risk_pairs_h3}",
                f"ambiguous_query_variants_k1\t{len(ambig_rows)}",
                f"recommended_k\t{recommended_k}",
            ]
        ) + "\n"
        summary_json_obj = {
            "audit_mode": "exact",
            "k": k,
            "targets": n,
            "unique_sequences": unique_sequences,
            "duplicate_sequences": n - unique_sequences,
            "min_edit_distance": min_dist,
            "min_hamming_distance": min_hamming if min_hamming >= 0 else None,
            "safe_at_k0": pairs_d0 == 0,
            "safe_at_k1": risk_pairs_k1 == 0,
            "safe_at_k2": risk_pairs_k2 == 0,
            "safe_at_hamming_k2": risk_pairs_h2 == 0,
            "safe_at_hamming_k3": risk_pairs_h3 == 0,
            "pairs_distance_0": pairs_d0,
            "pairs_distance_1": pairs_d1,
            "pairs_distance_2": pairs_d2,
            "pairs_within_requested_k": pairs_within_k,
            "risk_pairs_for_k1": risk_pairs_k1,
            "risk_pairs_for_k2": risk_pairs_k2,
            "risk_pairs_for_hamming_k2": risk_pairs_h2,
            "risk_pairs_for_hamming_k3": risk_pairs_h3,
            "ambiguous_query_variants_k1": len(ambig_rows),
            "recommended_k": recommended_k,
        }

    return {
        "collision_pairs.tsv": "\n".join(pair_lines) + "\n",
        "target_safety.tsv": "\n".join(safety_lines) + "\n",
        "collision_clusters.tsv": "\n".join(cluster_lines) + "\n",
        "ambiguous_variants.tsv": "\n".join(ambig_lines) + "\n",
        "audit_summary.tsv": summary_tsv,
        "audit_summary.json": json.dumps(summary_json_obj, indent=2) + "\n",
    }


def run_cli_audit(targets: list[tuple[str, str]], k: int, mode: str) -> dict[str, str]:
    with tempfile.TemporaryDirectory() as td:
        targets_path = Path(td) / "targets.tsv"
        out_dir = Path(td) / "out"
        with targets_path.open("w", encoding="utf-8") as fh:
            fh.write("id\tsequence\n")
            for tid, seq in targets:
                fh.write(f"{tid}\t{seq}\n")
        subprocess.run(
            [
                str(DOTMATCH_BIN),
                "audit",
                "--targets",
                str(targets_path),
                "--k",
                str(k),
                "--audit-mode",
                mode,
                "--out-dir",
                str(out_dir),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        return {
            name: (out_dir / name).read_text(encoding="utf-8")
            for name in (
                "collision_pairs.tsv",
                "target_safety.tsv",
                "collision_clusters.tsv",
                "ambiguous_variants.tsv",
                "audit_summary.tsv",
                "audit_summary.json",
            )
        }


def verify_case(name: str, targets: list[tuple[str, str]], k: int = 1) -> None:
    for mode in ("exact", "fast"):
        expected = oracle_audit(targets, k, mode)
        actual = run_cli_audit(targets, k, mode)
        for fname, exp_text in expected.items():
            act_text = actual[fname]
            if fname == "audit_summary.json":
                assert json.loads(act_text) == json.loads(exp_text), (
                    f"[{name} mode={mode} k={k}] mismatch in {fname}:\n"
                    f"expected:\n{exp_text}\nactual:\n{act_text}"
                )
            else:
                assert act_text == exp_text, (
                    f"[{name} mode={mode} k={k}] mismatch in {fname}:\n"
                    f"expected:\n{exp_text[:1000]}\nactual:\n{act_text[:1000]}"
                )


def test_equivalence_cases() -> None:
    rng = random.Random(12345)

    # 1. Single target
    verify_case("single_target", [("t0", "ACGTACGTACGTACGTACGT")], k=1)

    # 2. Zero-collision library (L=20)
    zero_coll = [(f"z{i}", "".join(rng.choice("ACGT") for _ in range(20))) for i in range(40)]
    verify_case("zero_collision_L20", zero_coll, k=1)
    verify_case("zero_collision_L20_k2", zero_coll, k=2)

    # 3. Duplicate targets (d=0, including 3 identical copies)
    dups = [
        ("d0", "ACGTACGTACGT"),
        ("d1", "ACGTACGTACGT"),
        ("d2", "ACGTACGTACGT"),
        ("d3", "TTTTTTTTTTTT"),
        ("d4", "TTTTTTTTTTTT"),
    ]
    verify_case("duplicates", dups, k=0)
    verify_case("duplicates_k1", dups, k=1)

    # 4. All edit distance 1 & 2 edit types (subs, ins, dels, mixed)
    edit_types = [
        ("base", "ACGTACGTACGT"),
        ("sub1", "ACGTACCTACGT"),
        ("sub2", "ACGAACCTACGT"),
        ("del1", "ACGTAGTACGT"),
        ("del2", "ACGAGTACGT"),
        ("ins1", "ACGTTACGTACGT"),
        ("ins2", "ACGTTACGTAACGT"),
        ("ins_del", "CGTACGTACGTA"),
        ("sub_del", "ACGTCCTACGT"),
        ("far", "GGGGGGGGGGGG"),
    ]
    verify_case("edit_types", edit_types, k=1)
    verify_case("edit_types_k2", edit_types, k=2)

    # 5. Dense collision cluster
    dense = [
        ("c0", "AAAAAAAA"),
        ("c1", "AAAAAAAC"),
        ("c2", "AAAAAAAG"),
        ("c3", "AAAAAACC"),
        ("c4", "AAAAAAA"),
        ("c5", "AAAAAAAAA"),
        ("c6", "AAAAAAAT"),
        ("c7", "AAAAAACG"),
    ]
    verify_case("dense_cluster", dense, k=1)

    # 6. Mixed lengths including tiny (L<3), short (3<=L<9), and normal (L>=9) boundaries
    mixed_lens = [
        ("m1a", "A"),
        ("m1b", "C"),
        ("m2a", "AC"),
        ("m2b", "AG"),
        ("m3a", "ACG"),
        ("m3b", "AGT"),
        ("m4a", "ACGT"),
        ("m4b", "AGGT"),
        ("m7a", "ACGTACG"),
        ("m8a", "ACGTACGT"),
        ("m9a", "ACGTACGTA"),
        ("m9b", "ACGTACGTG"),
        ("m10a", "ACGTACGTAC"),
        ("m12a", "ACGTACGTACGT"),
    ]
    verify_case("mixed_lengths_boundaries", mixed_lens, k=1)

    # 7. High fan-out short targets (> 64 targets with 3 <= L < 9) mixed with L=9..10
    short_rng = random.Random(999)
    short_many: list[tuple[str, str]] = []
    for i in range(80):
        length = short_rng.choice([3, 4, 5, 6, 7, 8])
        seq = "".join(short_rng.choice("ACGT") for _ in range(length))
        short_many.append((f"s{i}", seq))
    # Add boundary L=7,8 paired with L=9,10 (both orderings a < b and a > b)
    short_many.insert(0, ("b_long_first", "ACGTACGTA"))  # L=9
    short_many.append(("b_short_7", "ACGTACG"))  # L=7, d=2 to b_long_first
    short_many.append(("b_short_8", "ACGTACGT"))  # L=8, d=1 to b_long_first
    short_many.append(("b_long_10", "ACGTACGTAC"))  # L=10, d=2 to b_short_8
    verify_case("short_high_fanout_fallback", short_many, k=1)

    # 8. Non-ACGT literal bytes (N and IUPAC symbols)
    non_acgt = [
        ("n0", "ACNTACGTACGT"),
        ("n1", "ACXTACGTACGT"),  # d=1 from n0 (non-ACGT substitution)
        ("n2", "ACNTACNTACGT"),  # d=1 from n0
        ("n3", "ACNTACGTACGR"),  # d=1 from n0
        ("n4", "ACGTACGTACGT"),  # d=1 from n0
        ("n5", "NNNNNNNNNNNN"),
        ("n6", "NNNNNNNNNNNY"),  # d=1 from n5
        ("n7", "NN"),
        ("n8", "XX"),  # d=2 from n7 (pure non-ACGT)
    ]
    verify_case("non_acgt_literal_bytes", non_acgt, k=1)


def test_performance_and_memory_regression_guard() -> None:
    if os.environ.get("ASAN_OPTIONS") or os.environ.get("DOTMATCH_SKIP_PERF_GUARD"):
        return

    with tempfile.TemporaryDirectory() as td:
        # Guard 1: 2,000-target exact-mode audit completes well under time bound
        rng = random.Random(42)
        exact_targets = Path(td) / "exact_2000.tsv"
        exact_out = Path(td) / "exact_out"
        with exact_targets.open("w", encoding="utf-8") as fh:
            fh.write("id\tsequence\n")
            for i in range(2000):
                seq = "".join(rng.choice("ACGT") for _ in range(20))
                fh.write(f"t{i}\t{seq}\n")
        t0 = time.perf_counter()
        p = subprocess.Popen(
            [
                str(DOTMATCH_BIN),
                "audit",
                "--targets",
                str(exact_targets),
                "--k",
                "1",
                "--audit-mode",
                "exact",
                "--out-dir",
                str(exact_out),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        _, status, _ = os.wait4(p.pid, 0)
        exact_elapsed = time.perf_counter() - t0
        assert status == 0, f"exact 2000 failed: {p.stderr.read().decode()}"
        assert exact_elapsed < 5.0, f"exact 2000 regression: {exact_elapsed:.3f}s >= 5.0s"

        # Guard 2: 10,000-target fast-mode audit completes within strict time and RSS bounds
        rng = random.Random(42)
        fast_targets = Path(td) / "fast_10000.tsv"
        fast_out = Path(td) / "fast_out"
        with fast_targets.open("w", encoding="utf-8") as fh:
            fh.write("id\tsequence\n")
            for i in range(10000):
                seq = "".join(rng.choice("ACGT") for _ in range(20))
                fh.write(f"t{i}\t{seq}\n")
        t0 = time.perf_counter()
        p = subprocess.Popen(
            [
                str(DOTMATCH_BIN),
                "audit",
                "--targets",
                str(fast_targets),
                "--k",
                "1",
                "--audit-mode",
                "fast",
                "--out-dir",
                str(fast_out),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        _, status, rusage = os.wait4(p.pid, 0)
        fast_elapsed = time.perf_counter() - t0
        assert status == 0, f"fast 10000 failed: {p.stderr.read().decode()}"
        rss_divisor = 1024.0 * 1024.0 if sys.platform == "darwin" else 1024.0
        fast_rss_mb = rusage.ru_maxrss / rss_divisor
        assert fast_elapsed < 2.0, f"fast 10000 time regression: {fast_elapsed:.3f}s >= 2.0s"
        assert fast_rss_mb < 25.0, f"fast 10000 RSS regression: {fast_rss_mb:.2f} MB >= 25.0 MB"


def main() -> int:
    test_equivalence_cases()
    test_performance_and_memory_regression_guard()
    print("audit equivalence and regression tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
