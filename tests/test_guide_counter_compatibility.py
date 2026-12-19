#!/usr/bin/env python3

import csv
import gzip
import itertools
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get('DOTMATCH_BIN', ROOT / 'dotmatch')).resolve()


def oracle(targets, reads, k, sample_size, fraction):
    targets = [seq.upper() for seq in targets]
    def match(window):
        if set(window) - set('ACGT'):
            return None
        distances = [sum(a != b for a, b in zip(window, target)) for target in targets]
        best = min(distances)
        hits = [i for i, distance in enumerate(distances) if distance == best]
        return hits[0] if best <= k and len(hits) == 1 else None
    length = len(targets[0])
    scores = {}
    for read in reads[:sample_size]:
        for offset in range(min(500, len(read) - length + 1)):
            if match(read[offset:offset + length]) is not None:
                scores[offset] = scores.get(offset, 0) + 1
    matched = sum(scores.values())
    offsets = [offset for offset, n in scores.items() if n / matched >= fraction]
    counts = [0] * len(targets)
    for read in reads:
        for offset in offsets:
            if offset + length <= len(read):
                target = match(read[offset:offset + length])
                if target is not None:
                    counts[target] += 1
    return counts


class Compatibility(unittest.TestCase):
    def check_counts(self, targets, reads, *, k=1, sample_size=100000, fraction=.0025):
        expected = oracle(targets, reads, k, sample_size, fraction)
        for compressed in (False, True):
            with self.subTest(compressed=compressed), tempfile.TemporaryDirectory() as temporary:
                folder = Path(temporary)
                library = folder / 'library.tsv'
                library.write_text('guide\tsequence\tgene\n' + ''.join(
                    f'g{i}\t{target}\tGENE{i}\n' for i, target in enumerate(targets)))
                fastq = folder / ('reads.fastq.gz' if compressed else 'reads.fastq')
                payload = ''.join(f'@r{i}\n{seq}\n+\n{"I" * len(seq)}\n' for i, seq in enumerate(reads))
                if compressed:
                    with gzip.open(fastq, 'wt') as stream:
                        stream.write(payload)
                else:
                    fastq.write_text(payload)
                command = [str(BIN), 'guide-counter', 'count', '--input', str(fastq),
                           '--samples', 'sample', '--library', str(library), '--output', str(folder / 'out'),
                           '--offset-sample-size', str(sample_size), '--offset-min-fraction', str(fraction)]
                if k == 0:
                    command.append('--exact-match')
                subprocess.run(command, capture_output=True, text=True, check=True)
                with (folder / 'out.counts.txt').open() as stream:
                    actual = [int(row['sample']) for row in csv.DictReader(stream, delimiter='\t')]
                self.assertEqual(actual, expected)
                with (folder / 'out.stats.txt').open() as stream:
                    stats = next(csv.DictReader(stream, delimiter='\t'))
                self.assertEqual(int(stats['total_reads']), len(reads))
                self.assertEqual(int(stats['mapped_reads']), sum(expected))
                self.assertEqual(int(stats['zero_read_guides']), expected.count(0))

    def test_one_mismatch_can_establish_an_offset(self):
        self.check_counts(['ACGTCAGT'], ['NNACGTCAGA', 'NNACGTCAGT'], sample_size=1)

    def test_n_and_lowercase_windows_are_rejected(self):
        self.check_counts(['acgtcagt'], ['ACGTCAGT', 'ACGTCAGN', 'acgtcagt'])

    def test_each_selected_window_is_counted_even_for_the_same_guide(self):
        self.check_counts(['ACGTCAGT', 'TTAACCGG'],
                          ['ACGTCAGTNNACGTCAGT', 'ACGTCAGTNN TTAACCGG'.replace(' ', '')])

    def test_offsets_use_the_matched_window_denominator(self):
        self.check_counts(['ACGTCAGT', 'TTAACCGG'],
                          ['ACGTCAGTNNNNNNNN', 'NNNNNNNNTTAACCGG'] + ['N' * 16] * 8,
                          fraction=.4)

    def test_no_fallback_when_no_offset_passes_the_threshold(self):
        self.check_counts(['ACGTCAGT', 'TTAACCGG'],
                          ['ACGTCAGTNNNNNNNN', 'NNNNNNNNTTAACCGG'], fraction=.6)

    def test_fraction_precision_at_offset_selection_boundary(self):
        for fraction in (math.nextafter(.5, 0.), .5, math.nextafter(.5, 1.), .5000000001):
            for k in (0, 1):
                with self.subTest(fraction=fraction, k=k):
                    self.check_counts(['ACGTCAGT', 'TTAACCGG'],
                                      ['ACGTCAGTNNNNNNNN', 'NNNNNNNNTTAACCGG'],
                                      fraction=fraction, k=k)

    def test_no_fallback_when_the_sample_has_no_matches(self):
        self.check_counts(['ACGTCAGT'], ['N' * 8, 'ACGTCAGT'], sample_size=1)

    def test_exact_priority_and_equal_distance_ties(self):
        self.check_counts(['ACGTCAGT', 'ACGTCAGC'], ['ACGTCAGT', 'ACGTCAGC', 'ACGTCAGA'])

    def test_exact_mode_does_not_use_mismatches_for_offset_detection(self):
        self.check_counts(['ACGTCAGT'], ['NNACGTCAGA', 'NNACGTCAGT'], k=0, sample_size=1)

    def test_packed_length_boundaries_and_truncated_reads(self):
        for length in (1, 19, 20, 32):
            target = ('ACGT' * 8)[:length]
            with self.subTest(length=length):
                self.check_counts([target], ['NN' + target, target[:-1] or 'N', 'N' * (length + 2)])

    def test_dense_prefix_and_mixed_lengths_after_the_sample(self):
        for k in (0, 1):
            with self.subTest(k=k):
                self.check_counts(['AAAA', 'TTTT', 'CCCC'],
                                  ['A' * 64] * 4 + ['T' * 32, 'C' * 48, 'A', 'a' * 60, 'N' * 80],
                                  k=k, sample_size=5, fraction=.001)

    def test_compact_collisions_and_one_symbol_ties(self):
        targets = [''.join(t) for i, t in enumerate(itertools.product('ACGT', repeat=4)) if i % 17 in (0, 1)]
        reads = [''.join(w) for w in itertools.product('ACGTN', repeat=5)]
        for k in (0, 1):
            self.check_counts(targets, reads, k=k, sample_size=512)

    def test_overfull_bucket_falls_back(self):
        targets = ['AAAA' + ''.join(t) for t in itertools.islice(itertools.product('ACGT', repeat=4), 70)]
        reads = targets + ['AAAATTTT', 'TAAAAAAC', 'NNAAAAAATA', 'A']
        for k in (0, 1):
            self.check_counts(targets, reads, k=k, sample_size=47)

    def test_all_lanes_validate_case_and_bytes(self):
        for length in (15, 16, 17, 19, 20, 31, 32):
            a = ('ACGT' * 8)[:length]
            reads = [a] + [a[:i] + marker + a[i + 1:] for marker in ('N', 'a', '!', '~') for i in range(length)]
            self.check_counts([a], reads, sample_size=1)

    def test_empty_fastq(self):
        self.check_counts(['ACGTCAGT'], [])

    def test_duplicate_sequences_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            library = folder / 'library.tsv'
            library.write_text('guide\tsequence\tgene\ng0\tACGT\tG0\ng1\tacgt\tG1\n')
            fastq = folder / 'reads.fastq'
            fastq.write_text('@r\nACGT\n+\nIIII\n')
            completed = subprocess.run([str(BIN), 'guide-counter', 'count', '--input', str(fastq),
                                        '--library', str(library), '--output', str(folder / 'out')],
                                       capture_output=True, text=True)
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn('unique guide sequences', completed.stderr)
            self.assertFalse((folder / 'out.counts.txt').exists())


class CountMatrix(unittest.TestCase):
    def assert_count(self, targets, reads, starts, k, policy, threads=1, engine=None):
        width = len(targets[0])
        totals = [[0, 0] for _ in targets]
        states = dict(ambiguous=0, unmatched=0, invalid=0, assigned_unique=0, assigned_exact=0, assigned_corrected=0)
        for read in reads:
            windows = [read[s:s + width].upper() for s in starts if s + width <= len(read)]
            if not windows:
                states["invalid"] += 1
                continue
            distances = [min(sum(a != b for a, b in zip(t, w)) for w in windows) for t in targets]
            best = min(distances)
            if best > k:
                states["unmatched"] += 1
            elif sum(d <= (best if policy == "best" else k) for d in distances) > 1:
                states["ambiguous"] += 1
            else:
                totals[distances.index(best)][best] += 1
                states["assigned_unique"] += 1
                states["assigned_exact" if best == 0 else "assigned_corrected"] += 1
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            library = folder / 'library.tsv'
            library.write_text('id\tseq\tgene\n' + ''.join(
                f'g{i}\t{t}\tG{i}\n' for i, t in enumerate(targets)))
            fastq = folder / 'reads.fastq'
            fastq.write_text(''.join(f'@r{i}\n{r}\n+\n{"I" * len(r)}\n' for i, r in enumerate(reads)))
            matrix = folder / "matrix.tsv"
            summary = folder / "summary.json"
            command = [str(BIN), "count", "--targets", str(library), "--reads", str(fastq),
                       "--sample-label", "audit", "--target-start", str(starts[0]), "--target-length", str(width),
                       "--metric", "hamming", "--k", str(k), "--ambiguity-policy", policy, "--threads", str(threads),
                       "--backend", "cpu", "--out", str(matrix), "--summary", str(summary)]
            if len(starts) > 1:
                command += ["--offset-mode", "multi", "--auto-offset", str(starts[-1]),
                            "--offset-min-fraction", "0", "--auto-offset-sample", "1024"]
            subprocess.run(command, check=True)
            data = json.loads(summary.read_text())
            if engine:
                self.assertEqual(data["hamming_index"], engine)
            sample = data["samples"][0]
            self.assertEqual(sample["selected_target_starts"], starts)
            self.assertEqual(sample["total_reads"], len(reads))
            self.assertEqual({key: sample[key] for key in states}, states)
            with matrix.open() as stream:
                rows = list(csv.DictReader(stream, delimiter="\t"))
            self.assertEqual(len(rows), len(targets))
            for i, row in enumerate(rows):
                self.assertEqual(row["target_id"], f"g{i}")
                self.assertEqual([int(row["audit_count_exact"]), int(row["audit_count_corrected_substitution"])], totals[i])
                self.assertEqual(int(row["audit_count_total"]), sum(totals[i]))
                near = any(i != j and sum(a != b for a, b in zip(targets[i], t)) <= k for j, t in enumerate(targets))
                self.assertEqual(int(row["ambiguous_nearby"]), int(near))

    def test_exhaustive_fixed_and_shifting_windows(self):
        targets = ["AAAA", "AAAC", "AACC", "AGTG", "TGTG", "TTTT", "CACG", "GTGC"]
        reads = [''.join(w) for w in itertools.product('ACGTN', repeat=5)]
        reads.extend(['cAcGt', 'AaAAC', 'tgaXg', 'TT', 'AAA', 'NNNN', 'XAAAA'])
        for k, policy, starts in itertools.product((0, 1), ('radius', 'best'), ([1], [0, 1])):
            with self.subTest(k=k, policy=policy, starts=starts):
                self.assert_count(targets, reads, starts, k, policy, threads=2, engine="compact" if k else "exact")

    def test_a_later_exact_breaks_a_tie_only_in_best_mode(self):
        targets = ["AAAA", "AAAC", "GTGT", "GGGT", "TTTT"]
        reads = ["AAATGTGT", "AAANAAAA", "AAACTTTT", "AAANGGGT", "TAGCGTGT", "CATCATGC",
                 "AAAA", "AAAAA", "gTgtgTgt", "TTtTTtTT", "NN", "TTTTNAAA", "NAAGGTTT"]
        for policy in ("best", "radius"):
            self.assert_count(targets, reads, list(range(5)), 1, policy, engine="compact")

    def test_duplicate_targets_stay_ambiguous(self):
        for policy in ("best", "radius"):
            self.assert_count(["AAAA", "AAAA", "ACGT"], ["AAAA", "AAAT", "ACGT", "NAAA"], [0], 1, policy)

    def test_case_folding_and_invalid_bytes_at_packing_boundaries(self):
        for length in (1, 15, 16, 17, 19, 20, 31, 32):
            a = ('ACGT' * 8)[:length]
            b = ('TGCA' * 8)[:length]
            reads = [a, b.lower()] + [a[:i] + c + a[i + 1:] for c in ('N', 'a', '!', '~') for i in range(length)]
            for k in (0, 1):
                self.assert_count([a, b], reads, [0], k, 'best')


if __name__ == '__main__':
    unittest.main()
