import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import { gzipSync } from "node:zlib";
import { parseLibraryWithMeta } from "../../lib/library-safety.ts";
import { countFile, makeEngine, matrixText, receipt, sampleNames } from "../../lib/local-count.ts";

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

const chunkedFile = (bytes, name, cuts) => {
  const file = new File([bytes], name);
  file.stream = () => new ReadableStream({
    start(controller) {
      let prev = 0;
      for (const cut of cuts) {
        if (cut > prev && cut < bytes.length) {
          controller.enqueue(bytes.subarray(prev, cut));
          prev = cut;
        }
      }
      if (prev < bytes.length) controller.enqueue(bytes.subarray(prev));
      controller.close();
    },
  });
  return file;
};

test("rejects invalid UTF-8 bytes in headers, + lines, sequences and quality lines", async () => {
  const enc = s => new TextEncoder().encode(s);
  const concat = (...parts) => {
    const total = parts.reduce((n, p) => n + p.length, 0);
    const out = new Uint8Array(total);
    let at = 0;
    for (const p of parts) { out.set(p, at); at += p.length; }
    return out;
  };
  const cases = [
    concat(enc("@r0 "), new Uint8Array([0xff]), enc("\nAAAA\n+\nIIII\n")),
    concat(enc("@"), new Uint8Array([0xc3, 0x28]), enc("r0\nAAAA\n+\nIIII\n")),
    concat(enc("@r0"), new Uint8Array([0xff]), enc("\nAAAA\n+\nIIII\n")),
    concat(enc("@r0\nAAAA\n+r0 "), new Uint8Array([0xfe]), enc("\nIIII\n")),
    concat(enc("@r0\nAAAA\n+"), new Uint8Array([0x80]), enc("\nIIII\n")),
    concat(enc("@r0\nAA"), new Uint8Array([0xff]), enc("A\n+\nIIII\n")),
    concat(enc("@r0\nAAAA\n+\nII"), new Uint8Array([0xff]), enc("I\n")),
    // Invalid UTF-8 on final line without trailing newline
    concat(enc("@r0\nAAAA\n+\nIII"), new Uint8Array([0xff])),
  ];
  for (const bytes of cases) {
    await assert.rejects(run(new File([bytes], "bad-utf8.fq")), /Could not decode this FASTQ/);
  }
  await assert.rejects(run(new File([gzipSync(cases[0])], "bad-utf8.fq.gz")), /gzip/);
});

test("handles non-ASCII Unicode whitespace in @ headers and + lines", async () => {
  const data = [
    "@\u00a0r0\u00a0desc\nAAAA\n+\u00a0r0\u3000comment\nIIII\n",
    "@\u3000r1 desc\nTTTT\n+\u00a0\nIIII\n",
    "@r2\u00a0naïve\nAAAC\n+r2\u00a0naïve\nIIII\n",
  ].join("");
  const bytes = new TextEncoder().encode(data);
  // Split right through multi-byte UTF-8 sequences
  const result = await run(chunkedFile(bytes, "unicode-ws.fq", [2, 7, 15, 23, 35, 50, 70]));
  assert.equal(result.total, 3);
  assert.deepEqual(result.outcomes[0], { assigned: 3, ambiguous: 0, unmatched: 0, invalid: 0 });
  // Non-whitespace non-ASCII immediately after read ID must still be rejected
  await assert.rejects(run(new File(["@r0é\nAAAA\n+\nIIII\n"], "bad-id.fq")), /header/);
  await assert.rejects(run(new File(["@r0\nAAAA\n+r0é\nIIII\n"], "bad-plus.fq")), /different read ID/);
});

test("enforces 1 MiB line limits on single-chunk and cross-chunk carry-over", async () => {
  const limit = 1048576;
  const maxHeader = `@r0 ${"a".repeat(limit - 4)}\r\nAAAA\r\n+\r\nIIII\r\n`;
  const maxBytes = new TextEncoder().encode(maxHeader);
  // Split right between \r and \n at the 1 MiB boundary
  const ok = await run(chunkedFile(maxBytes, "max-1mib.fq", [limit + 1]));
  assert.equal(ok.total, 1);
  assert.deepEqual(ok.outcomes[0], { assigned: 1, ambiguous: 0, unmatched: 0, invalid: 0 });

  const overLine = `@r0 ${"a".repeat(limit - 3)}\nAAAA\n+\nIIII\n`;
  await assert.rejects(run(new File([overLine], "over-single.fq")), /exceeds 1 MiB/);
  const overBytes = new TextEncoder().encode(overLine);
  await assert.rejects(run(chunkedFile(overBytes, "over-split.fq", [500000, 1000000, 1048577])), /exceeds 1 MiB/);

  const overSeq = `@r0\n${"A".repeat(8192)}\n+\n${"I".repeat(8192)}\n`;
  await assert.rejects(run(new File([overSeq], "over-seq.fq")), /8,191 bases/);
});

test("validates bare +, whitespace-only +, repeated IDs, and CRLF split across chunks", async () => {
  const data = [
    "@r0 desc\r\nAAAA\r\n+\r\nIIII\r\n",
    "@r1 desc\r\nAAAC\r\n+   \r\nIIII\r\n",
    "@r2 desc\r\nTTTT\r\n+r2\r\nIIII\r\n",
    "@r3 desc\r\nAAAA\r\n+  r3 trailing comment\r\nIIII\r\n",
  ].join("");
  const bytes = new TextEncoder().encode(data);
  // Place chunk cuts right between every \r and \n
  const cuts = [];
  for (let i = 0; i < bytes.length - 1; ++i) {
    if (bytes[i] === 0x0d && bytes[i + 1] === 0x0a) cuts.push(i + 1);
  }
  const splitRes = await run(chunkedFile(bytes, "crlf-split.fq", cuts));
  const lfRes = await run(new File([data.replaceAll("\r\n", "\n")], "lf.fq"));
  assert.equal(splitRes.total, 4);
  assert.deepEqual(splitRes.counts, lfRes.counts);
  assert.deepEqual(splitRes.outcomes, lfRes.outcomes);
  assert.equal(splitRes.sha256, digest(bytes));

  // Also test \r\n together at the start of a new chunk
  const cutsBeforeCr = cuts.map(c => c - 1);
  const splitBeforeCr = await run(chunkedFile(bytes, "crlf-before-cr.fq", cutsBeforeCr));
  assert.deepEqual(splitBeforeCr.counts, lfRes.counts);
  assert.deepEqual(splitBeforeCr.outcomes, lfRes.outcomes);

  await assert.rejects(run(new File(["@r0\nAAAA\n+r0extra\nIIII\n"], "mismatch.fq")), /different read ID/);
});

test("counts offset + width > seqLen reads as invalid without corrupting valid batches", async () => {
  const reads = [];
  for (let i = 0; i < 4105; ++i) {
    if (i % 5 === 0) reads.push("nAA"); // length 3 < offset(1) + width(4) = 5 -> invalid
    else if (i % 5 === 1) reads.push("naaaa"); // lowercase exact match to x (AAAA)
    else if (i % 5 === 2) reads.push("nAAAT"); // 1-mismatch ambiguous (x & a)
    else reads.push("nTTTT"); // exact match to z (TTTT)
  }
  const data = reads.map((r, i) => `@r${i}\n${r}\n+\n${"I".repeat(r.length)}\n`).join("");
  const res = await run(new File([data], "mixed-invalid.fq"), 1);
  assert.equal(res.total, 4105);
  assert.deepEqual(res.outcomes[0], { assigned: 2463, ambiguous: 0, unmatched: 821, invalid: 821 });
  assert.deepEqual(res.outcomes[1], { assigned: 2463, ambiguous: 821, unmatched: 0, invalid: 821 });
  assert.deepEqual(res.outcomes[2], { assigned: 1642, ambiguous: 1642, unmatched: 0, invalid: 821 });
  assert.equal(res.counts[0], 821); // x exact
  assert.equal(res.counts[6], 1642); // z exact
  assert.equal(res.examples[0].record, 2); // first discordant record is 1-based record 2 ("naaaa" -> exact x, radius ambiguous with a)
});
