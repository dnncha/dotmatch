import type { LocalReport } from "../../../lib/local-count";
import exampleReportData from "./example-report.json" with { type: "json" };

const sequences = ["ACGTACGT", "ACGTACGA", "GGCAATTT", "CTCTCTCT", "TAGGCTAG", "TTTTCCCC", "GATGATGA", "ACCCTTTG"];

export function exampleReport(): LocalReport {
  return {
    ...exampleReportData,
    samples: exampleReportData.samples.map(sample => ({
      ...sample,
      counts: new Float64Array(sample.counts),
    })),
  };
}

export function exampleFiles() {
  const table = ["id\tsequence\tgene", ...sequences.map((s, i) => `tag-${i + 1}\t${s}\tGroup_${1 + Math.floor(i / 2)}`)].join("\n") + "\n";
  const library = new File([table], "example.tsv", { type: "text/tab-separated-values" });
  const files = [
    [258, 124, 311, 205, 132, 119, 90, 104, 173, 120, 33, 176, 75],
    [149, 210, 170, 390, 142, 113, 56, 117, 92, 82, 71, 162, 46],
  ].map((sizes, i) => {
    const reads = [...sequences, "GGCAATTA", "CTCTCTCG", "ACGTACGG", "NNNNNNNN", "TT"];
    const parts = sizes.map((n, k) => {
      const seq = reads[k];
      return Array.from({ length: n }, (_, j) => `@example_${k}_${j}\n${seq}\n+\n${"I".repeat(seq.length)}\n`).join("");
    });
    return new File(parts, `sample_${i ? "B" : "A"}.fastq`, { type: "text/plain" });
  });
  return { library, files };
}
