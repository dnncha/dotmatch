import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import { gzipSync } from "node:zlib";
import { parseLibraryWithMeta } from "../../lib/library-safety.ts";
import { countFile, makeEngine, matrixText, receipt, sampleNames } from "../../lib/local-count.ts";
import { exampleFiles, exampleReport } from "../../app/tools/count/example.ts";

const digest = value => createHash("sha256").update(value).digest("hex");
const binary = readFileSync("public/engine/count.wasm");
const hash = digest(binary);
const table = "target_id\tsequence\tgene\nx\tAAAA\talpha\na\tAAAC\tbeta\nz\tTTTT\tgamma\n";
const { targets } = parseLibraryWithMeta(table, { mode: "count" });
const engine = () => makeEngine(Uint8Array.from(binary).buffer, hash, targets);
const fastq = reads => reads.map((r, i) => `@r${i} description\n${r}\n+r${i}\n${"!".repeat(r.length)}\n`).join("");
const run = async (file, offset = 0) => {
  const index = await engine();
  try {
    return await countFile(index, file, "sample", offset, () => {});
  } finally {
    index.api.dm_reset();
  }
};

test("all three rules count the whole stream and retain the original table order", async () => {
  const data = fastq(["nAAAA", "nAAAC", "nAAAT", "ntttt", "nTTTN", "nGGGG", "nA"]).trimEnd().replaceAll("\n", "\r\n");
  const encoded = gzipSync(data);
  const a = await run(new File([data], "test.fq"), 1);
  const b = await run(new File([encoded], "test.fastq.gz"), 1);
  assert.deepEqual(a.counts, b.counts);
  assert.deepEqual(a.outcomes, b.outcomes);
  assert.equal(b.sha256, digest(encoded));
  assert.equal(a.sha256, digest(data));
  assert.equal(a.total, 7);
  assert.equal(a.changed, 4);
  assert.deepEqual(a.outcomes, [
    { assigned: 3, ambiguous: 0, unmatched: 3, invalid: 1 },
    { assigned: 4, ambiguous: 1, unmatched: 1, invalid: 1 },
    { assigned: 2, ambiguous: 3, unmatched: 1, invalid: 1 },
  ]);
  assert.deepEqual(a.examples.map(x => x.record), [1, 2, 3, 5]);
  const report = { targets, samples: [a], ignoredColumns: [], engineHash: hash, offset: 1, libraryHash: digest(table) };
  const matrix = matrixText(report, 1);
  assert.equal(matrix, "sgRNA\tGene\tsample\nx\talpha\t1\na\tbeta\t1\nz\tgamma\t2\n");
  const info = JSON.parse(receipt(report, 1, matrix));
  assert.equal(info.matrix_sha256, digest(matrix));
  assert.equal(info.samples[0].sha256, digest(data));
  assert.equal(info.ambiguity_policy, "best");
  assert.equal(info.target_start_zero_based, 1);
});

test("split UTF-8, FASTQ lines, batch boundaries and sequence-only IDs", async () => {
  const data = fastq(Array(8215).fill("TTTT")).replaceAll("description", "naïve");
  const bytes = new TextEncoder().encode(data);
  const chunked = new File([bytes], "test.fastq");
  chunked.stream = () => new ReadableStream({
    start(controller) {
      for (let i = 0; i < bytes.length; i += 29) controller.enqueue(bytes.subarray(i, i + 29));
      controller.close();
    },
  });
  const result = await run(chunked);
  assert.equal(result.total, 8215);
  assert.deepEqual([...result.counts.slice(6)], [8215, 8215, 8215]);
  assert.equal(result.sha256, digest(bytes));
  assert.equal(parseLibraryWithMeta("ACGT\nTGCA\n", {mode: "count"}).targets[0].id, "target_0");
  assert.throws(() => parseLibraryWithMeta("ACGT\nTGCA\n"), /8–32/);
});

test("rejects malformed, truncated and corrupt input even after a complete batch", async () => {
  const lead = fastq(Array(4097).fill("AAAA"));
  for (const [invalid, detail] of [
    ["@x\nAAAA\n+\nII\n", /lengths differ/],
    ["@x\nAAAA\n+y\nIIII\n", /different read ID/],
    ["@x\nAAAA\n+\n II!\n", /printable ASCII/],
    ["@x\nAA A\n+\nIIII\n", /sequence/],
    ["@x\nA\n+\n", /incomplete/],
    ["@\nA\n+\n!\n", /header/],
    ["@x\nA\n \n!\n", /separator/],
  ]) await assert.rejects(run(new File([lead, invalid], "test.fq")), detail);
  await assert.rejects(run(new File([gzipSync(lead).subarray(0, -4)], "truncated.gz")), /gzip/);
  await assert.rejects(run(new File([lead], "bad.gz")), /gzip/);
  await assert.rejects(run(new File([], "empty.fq")), /No records/);
  await assert.rejects(run(new File([lead], "ok.fq"), -1), /starting position/);
  await assert.rejects(makeEngine(binary.buffer, "wrong", targets), /checksum/);
});

test("invalid labels never leak into a matrix", async () => {
  assert.deepEqual(sampleNames([new File([], "x.fq.gz"), new File([], "y.fastq")]), ["x", "y"]);
  for (const name of ["=formula.fq", "-1.fq", "Gene.fq", "sgRNA.fq", "a\tb.fq", "   "])
    assert.throws(() => sampleNames([new File([], name)]), /Rename FASTQ/);
  assert.throws(() => sampleNames([new File([], "x.fq"), new File([], "x.fastq.gz")]), /different sample name/);
  await assert.rejects(makeEngine(Uint8Array.from(binary).buffer, hash, [{id: "=SUM(A1)", sequence: "AAAA"}]), /formula/);
});

test("checked example report fixture matches count.wasm output for exampleFiles()", async () => {
  const build = JSON.parse(readFileSync("public/engine/build.json", "utf8"));
  const fixture = JSON.parse(readFileSync("app/tools/count/example-report.json", "utf8"));
  const { library, files } = exampleFiles();
  const labels = sampleNames(files);
  const libraryBytes = new Uint8Array(await library.arrayBuffer());
  const libraryText = new TextDecoder("utf-8", { fatal: true }).decode(libraryBytes);
  const { targets: exampleTargets, ignoredColumns } = parseLibraryWithMeta(libraryText, { filename: library.name, mode: "count" });
  const index = await makeEngine(Uint8Array.from(binary).buffer, build["public/engine/count.wasm"], exampleTargets);
  const samples = [];
  try {
    for (let i = 0; i < files.length; ++i) {
      samples.push(await countFile(index, files[i], labels[i], 0, () => {}));
    }
  } finally {
    index.api.dm_reset();
  }
  const actual = {
    targets: exampleTargets,
    ignoredColumns,
    libraryHash: digest(libraryBytes),
    engineHash: hash,
    offset: 0,
    samples,
  };
  assert.equal(fixture.engineHash, build["public/engine/count.wasm"]);
  assert.deepEqual(fixture, {
    ...actual,
    samples: actual.samples.map(sample => ({ ...sample, counts: Array.from(sample.counts) })),
  });
  const hydrated = exampleReport();
  assert.deepEqual(hydrated, actual);
  for (const sample of hydrated.samples) assert(sample.counts instanceof Float64Array);
});
