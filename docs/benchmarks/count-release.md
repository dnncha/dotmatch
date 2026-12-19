# How fast is a complete count?

A faster counter is useful only if you know what changed in the output. We ran two programs with the same files, target order and counting conventions. We checked every cell of each table, then compared the cost of the whole command. The first comparison uses two archived files. The second uses known simulated inputs.

[Explore the measurements](https://dnncha.github.io/dotmatch/#guide-counter-benchmark) or [download the per-process JSON](https://dnncha.github.io/dotmatch/benchmarks/count-v0.9.json). The report contains 176 measured processes in six comparisons. The SHA-256 of that file is `c21e4f5f6dfc2955dc05ea12e77a0f4e0434c7ca68cae83a7bedbf2ceeab9efa`.

## One million records per comparison

We tested `dotmatch guide-counter count` against unmodified [guide-counter 0.1.3](https://github.com/fulcrumgenomics/guide-counter/tree/f24de175282064773328e35baf03373e7e3b895d). Every time and peak resident memory figure is a median across eight timed commands. The ratio is the median of the eight paired ratios of guide-counter time to DotMatch time. Parentheses show the smallest and largest paired ratios.

| Input | Allowed differences | DotMatch seconds | guide-counter seconds | Time ratio | DotMatch MiB | guide-counter MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Public subset | 0 | 0.544 | 0.730 | 1.34× (1.25–1.59) | 24.9 | 64.1 |
| Public subset | 1 | 0.628 | 2.614 | 4.11× (3.51–4.31) | 33.5 | 537.5 |
| Simulated | 0 | 0.571 | 0.850 | 1.32× (1.09–1.86) | 24.5 | 62.0 |
| Simulated | 1 | 0.727 | 2.827 | 3.95× (3.62–4.96) | 32.8 | 537.9 |

**No count cells differed.** Each public comparison includes 174,874 cells and each simulated comparison includes 87,437. The `counts.txt` and `extended-counts.txt` files also had identical SHA-256 hashes. The statistics files used different formatting. We compared the sample and file labels literally and each numeric field with an absolute tolerance of 0.000001. Each tool had to reproduce its own three hashes on every run.

The compatibility command follows guide-counter's offset and counting conventions. Multiple selected windows in a single record can contribute counts. For example, 523,300 and 520,945 windows were counted in the two 500,000-record subsets with one mismatch allowed. Dividing those window totals by records would give a misleading assignment rate. The [compatibility rules](guide_counter/README.md) describe the differences from the standard command.

### Standard DotMatch command

We separately compared `dotmatch count` with the [earlier DotMatch checkout](https://github.com/dnncha/dotmatch/tree/b8178d04c0f3a901738722861f44d00693bb3bb8) on the same simulated file. This command makes one decision per record. We required an identical matrix hash, sample order, selected offsets and totals for exact, corrected, ambiguous, unmatched and invalid records.

| Allowed differences | Earlier seconds | New seconds | Earlier MiB | New MiB | Assigned | Ambiguous | Unmatched |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 0.739 | 0.589 | 33.1 | 31.5 | 685,798 | 14,464 | 299,738 |
| 1 | 1.184 | 0.807 | 161.8 | 39.6 | 881,072 | 19,068 | 99,860 |

Both runs selected offsets 22–26 and had no invalid records. With one difference allowed, 195,274 additional records received a unique assignment. An increase in assignments alone cannot tell us whether the extra calls are right.

## What was measured

- We used the [87,437-entry Yusa table](https://github.com/dnncha/dotmatch/blob/9387cc29e32cd2d6b8859e3de38e2bf4521edfa5/benchmarks/real/data/yusa_library.csv). Each archived prefix contains the first 500,000 records of [ERR376998](https://www.ebi.ac.uk/ena/browser/view/ERR376998) or [ERR376999](https://www.ebi.ac.uk/ena/browser/view/ERR376999). The harness verifies a fixed 18 MiB compressed prefix of each source, extracts whole records and recompresses with gzip level 6 and timestamp zero.
- The [simulator](https://github.com/dnncha/dotmatch/blob/9387cc29e32cd2d6b8859e3de38e2bf4521edfa5/scripts/bench_guide_counter.py) uses seed 21261102. It places 19-base strings at offsets 23, 24 and 25 in 50-base records. Construction probabilities are 70% exact, 20% one substitution, 5% two substitutions and 5% independent random strings.
- Every run included process startup, library loading and indexing, offset detection, gzip I/O, counting and writing output files. Input generation, compilation and comparison were outside the timed interval. Each command used a new process. One untimed warm-up preceded eight rounds with rotating and reversed order. The files could be in the OS cache. The intervals in the table are observed ranges. We did not estimate confidence intervals.
- The host ran x86-64 Linux under gVisor with four logical CPUs visible. The runtime did not expose a CPU model. We recorded monotonic elapsed time and per-child CPU time and peak RSS via `wait4`. The shared host and scheduler may affect the results. Values below one second are particularly sensitive to startup costs.
- The harness compiled the earlier and current C executables using GCC 12.2.0 with `-O3` and no host-specific architecture flag. It built the upstream program with Rust 1.95.0 and its locked release profile. The new Linux build includes [zlib-ng 2.3.3](https://github.com/zlib-ng/zlib-ng/releases/tag/2.3.3). The JSON also includes the new code with system zlib to separate decoding costs. On the one-mismatch public subset the earlier build took 1.334 seconds, the new code with system zlib took 0.746 seconds and the zlib-ng build took 0.628 seconds.
- These are project-run measurements of the linked source. They do not predict performance on another host, a different library, different error rates or the browser. Output agreement measures software compatibility. It cannot verify the true origin of a read or a downstream biological conclusion.

## Repeat the measurement

Use Linux with a C compiler, zlib development files, Make, Git, Python 3.11 and Rust 1.95.0. The harness verifies the comparator checkout and fetches checksum-pinned inputs. The pinned checkout below contains the measured code.

```bash
git clone https://github.com/dnncha/dotmatch.git
cd dotmatch
git checkout 9387cc29e32cd2d6b8859e3de38e2bf4521edfa5
git clone https://github.com/fulcrumgenomics/guide-counter.git ../guide-counter
git -C ../guide-counter checkout f24de175282064773328e35baf03373e7e3b895d
python3 scripts/bench_count_release.py --upstream ../guide-counter --repeats 8 --out report.json
```

Compare source, input and output checksums before interpreting times. Compiler and runtime versions can affect compressed bytes or executable hashes. The web build checks the published report digest, complete run pairing, output agreement and record conservation. A fresh measurement should be kept separate from that pinned report.
