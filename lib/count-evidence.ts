type Process = {
  repeat: number; order: number; tool: string; wall_s: number; rss_kib: number; cpu_s: number; exit: number;
};
type Trial = {
  workload: string; mode: string; k: number; measurements: Process[]; inputs: string[];
  canonical_counts_sha256?: string; matrix_sha256?: string; mapped_by_sample?: number[];
  file_hashes: Record<string, Record<string, string> | undefined>;
  samples?: { total_reads: number; assigned_unique: number; assigned_exact: number; assigned_corrected: number;
    unmatched: number; ambiguous: number; invalid: number }[];
};
type Report = {
  schema: string; targets: number; upstream: string; reads_per_workload: number;
  repeats: number; cases: Trial[]; files: Record<string, string>; source_sha256: Record<string, string>;
  binary_sha256: Record<string, string>;
};
type Metric = { median: number; low: number; high: number };
export type Performance = {
  workload: string; mode: string; k: number; records: number; targets: number; cells: number;
  tools: { name: string; wall: Metric; memory: Metric }[];
  ratio: Metric; paired: { dotmatch: number; reference: number; dotmatchRSS: number; referenceRSS: number }[];
};

function requireEvidence(ok: unknown, detail: string): asserts ok {
  if (!ok) throw new Error("Count benchmark failed verification — " + detail);
}

function stats(numbers: number[]): Metric {
  const values = numbers.toSorted((a, b) => a - b);
  const mid = Math.floor(values.length / 2);
  return { low: values[0], high: values[values.length - 1], median: (values[mid] + values[values.length - mid - 1]) / 2 };
}

const digest = (s?: string) => typeof s === "string" && /^[0-9a-f]{64}$/.test(s);
const counts = (n: number) => Number.isSafeInteger(n) && n >= 0;

export function verifyBenchmark(report: Report, complete = false): Performance[] {
  const groups = complete ? ["complete.compat"] : ["archived.compat", "simulated.compat", "simulated.count"];
  const expected = new Set(groups.flatMap(group => [group + ".0", group + ".1"]));
  requireEvidence(report.schema === "dotmatch.count-release.v1" && report.targets === 87437 &&
    report.upstream === "f24de175282064773328e35baf03373e7e3b895d", "unknown protocol, targets or comparator");
  requireEvidence(report.reads_per_workload === (complete ? 20394663 : 1000000) && report.repeats === 8, "wrong sample size");
  requireEvidence(report.files["yusa_library.csv"] === "d41a4122a46fdedb47deca61081dde9037d461a1fce1e6f9744522e21005ceba" &&
    digest(report.source_sha256["src/qda.c"]) && digest(report.source_sha256["scripts/bench_count_release.py"]), "missing provenance");
  const results = report.cases.map(trial => {
    const { workload, mode, k, measurements } = trial;
    const comparison = mode === "compat";
    requireEvidence(expected.delete([workload, mode, k].join(".")), "unknown or duplicate workload");
    const inputs = workload === "simulated" ? ["simulated.fastq.gz"] : ["ERR376998.fastq.gz", "ERR376999.fastq.gz"];
    requireEvidence(JSON.stringify(trial.inputs) === JSON.stringify(inputs) && inputs.every(i => digest(report.files[i])), "unexpected input files");
    const names = complete ? ["release", "upstream"] : comparison ?
      ["previous", "system", "release", "upstream"] : ["previous", "system", "release"];
    requireEvidence(measurements.length === names.length * report.repeats, "incomplete measurements");
    requireEvidence(names.every(n => digest(report.binary_sha256[n])), "missing binary hash");
    const byTool = new Map<string, Process[]>(names.map(name => [name, []]));
    for (let i = 0; i < report.repeats; i++) {
      const start = Math.floor(i / 2) % names.length;
      const order = [...names.slice(start), ...names.slice(0, start)];
      if (i % 2) order.reverse();
      for (const [j, name] of order.entries()) {
        const row = measurements[i * names.length + j];
        requireEvidence(row.repeat === i + 1 && row.tool === name && row.order === j, "broken pairing or run order");
        requireEvidence(row.exit === 0 && Number.isSafeInteger(row.rss_kib) &&
          [row.wall_s, row.cpu_s, row.rss_kib].every(n => Number.isFinite(n) && n > 0), "invalid process measurement");
        byTool.get(name)!.push(row);
      }
    }
    if (comparison) {
      requireEvidence(digest(trial.canonical_counts_sha256) && trial.mapped_by_sample?.length === inputs.length &&
        trial.mapped_by_sample.every(counts), "incomplete count record");
      for (const tool of names) {
        const files = trial.file_hashes[tool];
        requireEvidence(files && digest(files["stats.txt"]), "missing statistics");
        for (const suffix of ["counts.txt", "extended-counts.txt"]) {
          requireEvidence(digest(files[suffix]) && files[suffix] === trial.file_hashes.upstream?.[suffix], "outputs disagree");
        }
      }
    } else {
      const sample = trial.samples?.[0];
      requireEvidence(digest(trial.matrix_sha256) && trial.samples?.length === 1 && sample &&
        [sample.assigned_unique, sample.assigned_exact, sample.assigned_corrected, sample.ambiguous, sample.invalid, sample.unmatched].every(counts) &&
        sample.total_reads === report.reads_per_workload && sample.assigned_unique === sample.assigned_exact + sample.assigned_corrected &&
        sample.assigned_unique + sample.ambiguous + sample.invalid + sample.unmatched === sample.total_reads, "unbalanced read outcomes");
    }
    const reference = byTool.get(comparison ? "upstream" : "previous")!;
    const paired = byTool.get("release")!.map((row, i) => ({
      dotmatch: row.wall_s, reference: reference[i].wall_s,
      dotmatchRSS: row.rss_kib / 1024, referenceRSS: reference[i].rss_kib / 1024,
    }));
    return {
      workload, mode, k, records: report.reads_per_workload, targets: report.targets, cells: report.targets * inputs.length,
      tools: names.map(name => {
        const rows = byTool.get(name)!;
        return { name, wall: stats(rows.map(r => r.wall_s)), memory: stats(rows.map(r => r.rss_kib / 1024)) };
      }),
      ratio: stats(paired.map(row => row.reference / row.dotmatch)), paired,
    };
  });
  requireEvidence(!expected.size, "incomplete workload coverage");
  return results;
}
