import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import { verifyBenchmark } from "../../lib/count-evidence.ts";

const bytes = readFileSync(new URL("../../public/benchmarks/count-v0.9.json", import.meta.url));
const report = JSON.parse(bytes);

test("paired evidence is pinned, complete and derives medians from matched runs", () => {
  assert.equal(createHash("sha256").update(bytes).digest("hex"), "c21e4f5f6dfc2955dc05ea12e77a0f4e0434c7ca68cae83a7bedbf2ceeab9efa");
  const trials = verifyBenchmark(report);
  assert.equal(trials.length, 6);
  const protocol = readFileSync(new URL("../../docs/benchmarks/count-release.md", import.meta.url), "utf8");
  for (const trial of trials.filter(t => t.mode === "compat")) {
    const dot = trial.tools.find(t => t.name === "release");
    const other = trial.tools.find(t => t.name === "upstream");
    const ratio = trial.ratio;
    const row = [trial.workload === "archived" ? "Public subset" : "Simulated", trial.k,
      dot.wall.median.toFixed(3), other.wall.median.toFixed(3),
      `${ratio.median.toFixed(2)}× (${ratio.low.toFixed(2)}–${ratio.high.toFixed(2)})`,
      dot.memory.median.toFixed(1), other.memory.median.toFixed(1)];
    assert(protocol.includes(row.join(" | ")), row.join(" | "));
  }
  assert.equal(report.cases.flatMap(c => c.measurements).length, 176);
  const archived = trials.find(t => t.workload === "archived" && t.k === 1);
  assert.equal(archived.cells, 174874);
  const ratios = archived.paired.map(p => p.reference / p.dotmatch).sort((a, b) => a - b);
  assert.equal(archived.ratio.median, (ratios[3] + ratios[4]) / 2);
  assert.equal(archived.ratio.low, ratios[0]);
  assert.equal(archived.ratio.high, ratios[7]);
  const times = archived.paired.map(p => p.dotmatch).sort((a, b) => a - b);
  assert.equal(archived.tools.find(t => t.name === "release").wall.median, (times[3] + times[4]) / 2);
});

test("incomplete or inconsistent evidence cannot reach a chart", () => {
  for (const change of [
    r => r.cases.pop(),
    r => r.cases.push(r.cases[0]),
    r => r.cases[0].measurements.pop(),
    r => r.cases[1].measurements[5].repeat++,
    r => r.cases[1].measurements[0].exit++,
    r => r.cases[1].measurements[0].rss_kib = -1,
    r => r.cases[1].measurements[0].wall_s = Infinity,
    r => r.cases[1].measurements[1].tool = "previous",
    r => r.cases[1].file_hashes.release["extended-counts.txt"] = "0".repeat(64),
    r => r.cases[1].file_hashes.upstream["counts.txt"] = "0".repeat(64),
    r => r.cases[3].samples[0].ambiguous++,
    r => r.cases[4].inputs.reverse(),
    r => delete r.binary_sha256.release,
    r => r.targets++,
  ]) {
    const broken = structuredClone(report);
    change(broken);
    assert.throws(() => verifyBenchmark(broken), /failed verification/);
  }
});
