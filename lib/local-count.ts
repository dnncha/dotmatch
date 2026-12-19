import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex } from "@noble/hashes/utils.js";
import type { Target } from "./library-safety";

export type Policy = 0 | 1 | 2;
export const policies = ["Exact only", "Unique best", "Unique in radius"] as const;
export const modes = ["exact", "best", "radius"] as const;
export type Outcome = { assigned: number; ambiguous: number; unmatched: number; invalid: number };
export type Example = { record: number; calls: number[] };
export type Sample = {
  label: string;
  sha256: string;
  bytes: number;
  total: number;
  changed: number;
  outcomes: Outcome[];
  counts: Float64Array;
  examples: Example[];
};
export type LocalReport = {
  targets: Target[];
  libraryHash: string;
  engineHash: string;
  ignoredColumns: string[];
  offset: number;
  samples: Sample[];
};
export type CountJob = {
  library: File;
  files: File[];
  offset: number;
  engineUrl: string;
  engineHash: string;
};
export type Progress = { phase: string; done: number; total: number; records: number };
export type Reply =
  | { kind: "progress"; progress: Progress }
  | { kind: "success"; report: LocalReport }
  | { kind: "error"; message: string };

type Native = {
  memory: WebAssembly.Memory;
  _initialize(): void;
  dm_targets(count: number, width: number): number;
  dm_build(): number;
  dm_assign(count: number): number;
  dm_reset(): void;
};

const batchSize = 4096;
const recordLimit = 8191;
const encoder = new TextEncoder();
const hash = (bytes: Uint8Array) => bytesToHex(sha256(bytes));

export function sampleNames(files: readonly File[]) {
  if (files.length < 1 || files.length > 12) throw new Error("Choose 1 to 12 FASTQ files, one per sample.");
  const names = files.map(file => file.name.replace(/(?:\.fastq|\.fq)(?:\.gz)?$/i, ""));
  for (const name of names) {
    if (!/^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,119}$/.test(name) || /^(sgrna|gene)$/i.test(name))
      throw new Error("Rename FASTQ files with simple sample names such as sample_1.fastq.gz. Use letters, numbers, underscores, dots or hyphens. Start with a letter, number or underscore.");
  }
  if (new Set(names).size !== names.length) throw new Error("Each FASTQ needs a different sample name. Rename the files before counting.");
  return names;
}

function safeField(text: string) {
  return !/^\s*[=+@"-]|[\t\r\n]/u.test(text);
}

export async function makeEngine(binary: ArrayBuffer, expected: string, targets: Target[]) {
  if (hash(new Uint8Array(binary)) !== expected) throw new Error("The engine download failed its checksum. Refresh this page and try again.");
  for (const row of targets) {
    if (!safeField(row.id) || !safeField(row.gene ?? ""))
      throw new Error("An ID or gene starts with a spreadsheet formula character or quote. Rename the field before exporting a table.");
  }
  const module = await WebAssembly.compile(binary);
  let api: Native;
  const instance = new WebAssembly.Instance(module, {
    wasi_snapshot_preview1: {
      random_get(ptr: number, count: number) {
        crypto.getRandomValues(new Uint8Array(api.memory.buffer, ptr, count));
        return 0;
      },
    },
  });
  api = instance.exports as unknown as Native;
  api._initialize();
  const width = targets[0].sequence.length;
  const library = api.dm_targets(targets.length, width);
  const failure = "The index did not fit in browser memory. Use the command line for this library.";
  if (!library) throw new Error(failure);
  const packed = encoder.encode(targets.map(t => t.sequence).join(""));
  if (packed.length !== width * targets.length) throw new Error("Target lengths differ.");
  new Uint8Array(api.memory.buffer, library, packed.length).set(packed);
  const input = api.dm_build();
  if (!input) throw new Error(failure);
  return { api, width, input, length: targets.length };
}

type Engine = Awaited<ReturnType<typeof makeEngine>>;

function validateLine(record: number, message: string): never {
  throw new Error(`Record ${record.toLocaleString("en-US")} — ${message}`);
}

export async function countFile(
  engine: Engine,
  file: File,
  label: string,
  offset: number,
  tick: (bytes: number, records: number) => void,
): Promise<Sample> {
  if (!Number.isInteger(offset) || offset < 0 || offset > recordLimit - engine.width)
    throw new Error(`Use a whole-number starting position between 0 and ${recordLimit - engine.width}.`);
  const { api, input, width, length } = engine;
  const counts = new Float64Array(3 * length);
  const outcomes = policies.map(() => ({ assigned: 0, ambiguous: 0, unmatched: 0, invalid: 0 }));
  const examples: Example[] = [];
  const ordinals = new Float64Array(batchSize);
  let total = 0;
  let changed = 0;
  let remaining = 0;
  let buffer = new Uint8Array(api.memory.buffer, input, width * batchSize);
  function flush() {
    if (!remaining) return;
    const ptr = api.dm_assign(remaining);
    if (!ptr) throw new Error("The local engine could not finish this batch. No partial counts were saved.");
    const results = new Int32Array(api.memory.buffer, ptr, remaining * 3);
    for (let i = 0; i < remaining; ++i) {
      const base = 3 * i;
      for (let policy = 0; policy < 3; policy++) {
        const row = results[base + policy];
        if (row === -1) outcomes[policy].unmatched++;
        else if (row === -2) outcomes[policy].ambiguous++;
        else if (row >= 0 && row < length) {
          counts[row * 3 + policy]++;
          outcomes[policy].assigned++;
        } else throw new Error("The engine returned an unknown assignment.");
      }
      if (results[base] !== results[base + 1] || results[base] !== results[base + 2]) {
        changed++;
        if (examples.length < 12)
          examples.push({ record: ordinals[i], calls: Array.from(results.subarray(base, base + 3)) });
      }
    }
    remaining = 0;
    buffer = new Uint8Array(api.memory.buffer, input, width * batchSize);
  }

  let id = "";
  let sequence = "";
  let phase = 0;
  function line(text: string) {
    if (text.endsWith("\r")) text = text.slice(0, -1);
    const record = total + 1;
    if (text.length > 1048576) validateLine(record, "A line exceeds 1 MiB.");
    if (phase === 0) {
      const match = /^@\s*([!-~]+)(?:\s|$)/.exec(text);
      if (!match) validateLine(record, "Expected an @ header with a read ID.");
      id = match[1];
    } else if (phase === 1) {
      if (!/^[!-~]+$/.test(text)) validateLine(record, "Expected a non-empty sequence without spaces.");
      if (text.length > recordLimit) validateLine(record, "The sequence exceeds 8,191 bases.");
      sequence = text;
    } else if (phase === 2) {
      if (!text.startsWith("+")) validateLine(record, "Expected a + separator on line three.");
      const repeated = text.slice(1).trim().split(/\s+/, 1)[0];
      if (repeated && repeated !== id) validateLine(record, "The + line repeats a different read ID.");
    } else {
      if (text.length !== sequence.length) validateLine(record, "The sequence and quality lengths differ.");
      if (!/^[!-~]+$/.test(text)) validateLine(record, "Quality characters must be printable ASCII from ! through ~.");
      total++;
      if (offset + width > sequence.length) {
        for (const status of outcomes) status.invalid++;
      } else {
        const pos = remaining * width;
        for (let k = 0; k < width; ++k) {
          const code = sequence.charCodeAt(offset + k);
          buffer[pos + k] = code >= 97 && code <= 122 ? code - 32 : code;
        }
        ordinals[remaining++] = record;
        if (remaining === batchSize) flush();
      }
    }
    phase = (phase + 1) % 4;
  }

  const fingerprint = sha256.create();
  let bytes = 0;
  const header = new Uint8Array(await file.slice(0, 2).arrayBuffer());
  const gzip = header[0] === 31 && header[1] === 139;
  if (!gzip && /\.gz$/i.test(file.name)) throw new Error("This file has a .gz extension but no gzip header.");
  const raw = file.stream().pipeThrough(new TransformStream<Uint8Array<ArrayBuffer>, Uint8Array<ArrayBuffer>>({
    transform(chunk, controller) {
      fingerprint.update(chunk);
      bytes += chunk.length;
      controller.enqueue(chunk);
    },
  }));
  if (gzip && typeof DecompressionStream === "undefined")
    throw new Error("This browser cannot decompress gzip. Choose an uncompressed FASTQ or use a current browser.");
  const source = gzip ? raw.pipeThrough(new DecompressionStream("gzip")) : raw;
  const reader = source.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });
  let pending = "";
  let last = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      const chunk = pending + decoder.decode(value, { stream: !done });
      let start = 0;
      for (let end = chunk.indexOf("\n"); end !== -1; end = chunk.indexOf("\n", start)) {
        line(chunk.slice(start, end));
        start = end + 1;
      }
      pending = chunk.slice(start);
      if (pending.length > 1048576) validateLine(total + 1, "A line exceeds 1 MiB.");
      if (performance.now() - last >= 100) {
        tick(bytes, total);
        last = performance.now();
      }
      if (done) break;
    }
  } catch (error) {
    await reader.cancel().catch(() => undefined);
    if (error instanceof Error && error.message.startsWith("Record ")) throw error;
    if (error instanceof TypeError || error instanceof DOMException) {
      throw new Error(gzip ? "Could not read the entire gzip stream. Check the file for damage or decompress it first." : "Could not decode this FASTQ. Check its encoding and file access.");
    }
    throw error;
  } finally {
    reader.releaseLock();
  }
  if (pending) line(pending);
  if (phase !== 0) validateLine(total + 1, "The last FASTQ record is incomplete.");
  if (!total) throw new Error("No records found. Choose a non-empty FASTQ file.");
  flush();
  if (bytes !== file.size || outcomes.some(s => s.assigned + s.ambiguous + s.unmatched + s.invalid !== total))
    throw new Error("Some records could not be accounted for. No table was saved.");
  tick(bytes, total);
  return { label, sha256: bytesToHex(fingerprint.digest()), bytes, total, changed, outcomes, counts, examples };
}

export function matrixText(report: LocalReport, policy: Policy) {
  const lines = [["sgRNA", "Gene", ...report.samples.map(s => s.label)].join("\t")];
  for (let i = 0; i < report.targets.length; ++i) {
    const t = report.targets[i];
    lines.push([t.id, t.gene ?? "", ...report.samples.map(s => s.counts[3 * i + policy])].join("\t"));
  }
  return lines.join("\n") + "\n";
}

export function receipt(report: LocalReport, policy: Policy, output: string) {
  return JSON.stringify({
    format: "dotmatch.local-count.v1",
    engine_sha256: report.engineHash,
    library_sha256: report.libraryHash,
    targets: report.targets.length,
    ignored_columns: report.ignoredColumns,
    target_start_zero_based: report.offset,
    target_length: report.targets[0].sequence.length,
    metric: "hamming",
    k: policy === 0 ? 0 : 1,
    ambiguity_policy: policy === 2 ? "radius" : "best",
    policy_order: modes,
    samples: report.samples.map(({ label, sha256, bytes, total, outcomes, changed }) =>
      ({ label, sha256, bytes, total, outcomes, changed })),
    matrix_sha256: hash(encoder.encode(output)),
  }, null, 2) + "\n";
}
