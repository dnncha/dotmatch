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
const lineLimit = 1048576;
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

  const lineDecoder = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });
  let idBuf = new Uint8Array(256);
  let idLen = 0;
  let seqLen = 0;
  let phase = 0;
  function storeIdBytes(buf: Uint8Array, start: number, end: number) {
    const len = end - start;
    if (len > idBuf.length) {
      let cap = idBuf.length;
      while (cap < len) cap *= 2;
      idBuf = new Uint8Array(cap);
    }
    for (let k = 0; k < len; ++k) idBuf[k] = buf[start + k];
    idLen = len;
  }
  function storeIdString(text: string) {
    const len = text.length;
    if (len > idBuf.length) {
      let cap = idBuf.length;
      while (cap < len) cap *= 2;
      idBuf = new Uint8Array(cap);
    }
    for (let k = 0; k < len; ++k) idBuf[k] = text.charCodeAt(k);
    idLen = len;
  }
  function checkUtf8(buf: Uint8Array, start: number, end: number) {
    for (let i = start; i < end; ++i) {
      if (buf[i] >= 0x80) {
        lineDecoder.decode(buf.subarray(i, end));
        return;
      }
    }
  }
  function parseHeaderUtf8(buf: Uint8Array, start: number, end: number, record: number) {
    const text = lineDecoder.decode(buf.subarray(start, end));
    const match = /^@\s*([!-~]+)(?:\s|$)/.exec(text);
    if (!match) validateLine(record, "Expected an @ header with a read ID.");
    storeIdString(match[1]);
  }
  function validatePlusUtf8(buf: Uint8Array, start: number, end: number, record: number) {
    const text = lineDecoder.decode(buf.subarray(start, end));
    const repeated = text.slice(1).trim().split(/\s+/, 1)[0];
    if (repeated) {
      if (repeated.length !== idLen) validateLine(record, "The + line repeats a different read ID.");
      for (let k = 0; k < idLen; ++k) {
        if (repeated.charCodeAt(k) !== idBuf[k]) validateLine(record, "The + line repeats a different read ID.");
      }
    }
  }
  function processLine(buf: Uint8Array, start: number, end: number) {
    if (end > start && buf[end - 1] === 0x0d) end--;
    const len = end - start;
    const record = total + 1;
    if (len > lineLimit) validateLine(record, "A line exceeds 1 MiB.");
    if (phase === 0) {
      if (len === 0 || buf[start] !== 0x40) {
        checkUtf8(buf, start, end);
        validateLine(record, "Expected an @ header with a read ID.");
      }
      let i = start + 1;
      let fallback = false;
      while (i < end) {
        const b = buf[i];
        if (b === 0x20 || (b >= 0x09 && b <= 0x0d)) {
          i++;
        } else if (b >= 0x80) {
          fallback = true;
          break;
        } else {
          break;
        }
      }
      if (fallback) {
        parseHeaderUtf8(buf, start, end, record);
      } else {
        const idStart = i;
        while (i < end) {
          const b = buf[i];
          if (b >= 0x21 && b <= 0x7e) i++;
          else break;
        }
        const idEnd = i;
        if (idEnd === idStart) {
          checkUtf8(buf, start, end);
          validateLine(record, "Expected an @ header with a read ID.");
        }
        if (i < end) {
          const b = buf[i];
          if (b >= 0x80) {
            parseHeaderUtf8(buf, start, end, record);
            phase = 1;
            return;
          }
          if (!(b === 0x20 || (b >= 0x09 && b <= 0x0d))) {
            checkUtf8(buf, start, end);
            validateLine(record, "Expected an @ header with a read ID.");
          }
          i++;
          let hi = 0;
          for (let j = i; j < end; ++j) hi |= buf[j];
          if (hi >= 0x80) checkUtf8(buf, i, end);
        }
        storeIdBytes(buf, idStart, idEnd);
      }
      phase = 1;
    } else if (phase === 1) {
      if (len === 0) validateLine(record, "Expected a non-empty sequence without spaces.");
      for (let i = start; i < end; ++i) {
        const b = buf[i];
        if (((b - 0x21) >>> 0) > 0x5d) {
          if (b >= 0x80) lineDecoder.decode(buf.subarray(i, end));
          else checkUtf8(buf, i + 1, end);
          validateLine(record, "Expected a non-empty sequence without spaces.");
        }
      }
      if (len > recordLimit) validateLine(record, "The sequence exceeds 8,191 bases.");
      seqLen = len;
      if (offset + width <= len) {
        const pos = remaining * width;
        const seqOffset = start + offset;
        for (let k = 0; k < width; ++k) {
          const code = buf[seqOffset + k];
          buffer[pos + k] = code >= 97 && code <= 122 ? code - 32 : code;
        }
      }
      phase = 2;
    } else if (phase === 2) {
      if (len === 1 && buf[start] === 0x2b) {
        phase = 3;
        return;
      }
      if (len === 0 || buf[start] !== 0x2b) {
        checkUtf8(buf, start, end);
        validateLine(record, "Expected a + separator on line three.");
      }
      let i = start + 1;
      let fallback = false;
      while (i < end) {
        const b = buf[i];
        if (b === 0x20 || (b >= 0x09 && b <= 0x0d)) {
          i++;
        } else if (b >= 0x80) {
          fallback = true;
          break;
        } else {
          break;
        }
      }
      if (fallback) {
        validatePlusUtf8(buf, start, end, record);
      } else if (i < end) {
        const repStart = i;
        while (i < end) {
          const b = buf[i];
          if (b === 0x20 || (b >= 0x09 && b <= 0x0d)) break;
          if (b >= 0x80) {
            validatePlusUtf8(buf, start, end, record);
            phase = 3;
            return;
          }
          i++;
        }
        const repEnd = i;
        let hi = 0;
        for (let j = i; j < end; ++j) hi |= buf[j];
        if (hi >= 0x80) checkUtf8(buf, i, end);
        if (repEnd - repStart !== idLen) validateLine(record, "The + line repeats a different read ID.");
        for (let k = 0; k < idLen; ++k) {
          if (buf[repStart + k] !== idBuf[k]) validateLine(record, "The + line repeats a different read ID.");
        }
      }
      phase = 3;
    } else {
      if (len !== seqLen) {
        checkUtf8(buf, start, end);
        validateLine(record, "The sequence and quality lengths differ.");
      }
      for (let i = start; i < end; ++i) {
        const b = buf[i];
        if (((b - 0x21) >>> 0) > 0x5d) {
          if (b >= 0x80) lineDecoder.decode(buf.subarray(i, end));
          else checkUtf8(buf, i + 1, end);
          validateLine(record, "Quality characters must be printable ASCII from ! through ~.");
        }
      }
      total++;
      if (offset + width > seqLen) {
        for (const status of outcomes) status.invalid++;
      } else {
        ordinals[remaining++] = record;
        if (remaining === batchSize) flush();
      }
      phase = 0;
    }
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
  let carry = new Uint8Array(1024);
  let carryLen = 0;
  function appendCarry(chunk: Uint8Array, start: number, end: number) {
    const addLen = end - start;
    if (addLen === 0) return;
    const nextLen = carryLen + addLen;
    if (nextLen > lineLimit + 1 || (nextLen === lineLimit + 1 && chunk[end - 1] !== 0x0d)) {
      validateLine(total + 1, "A line exceeds 1 MiB.");
    }
    if (nextLen > carry.length) {
      let cap = carry.length;
      while (cap < nextLen) cap = Math.min(lineLimit + 1, cap * 2);
      const next = new Uint8Array(cap);
      next.set(carry.subarray(0, carryLen));
      carry = next;
    }
    carry.set(chunk.subarray(start, end), carryLen);
    carryLen = nextLen;
  }
  let last = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (value && value.length > 0) {
        const n = value.length;
        let start = 0;
        if (carryLen > 0) {
          const nl = value.indexOf(0x0a);
          if (nl === -1) {
            appendCarry(value, 0, n);
            start = n;
          } else {
            if (nl > 0) appendCarry(value, 0, nl);
            processLine(carry, 0, carryLen);
            carryLen = 0;
            start = nl + 1;
          }
        }
        while (start < n) {
          if (phase === 0) {
            let i = start;
            if (value[i] === 0x40) {
              i++;
              const idStart = i;
              while (i < n && value[i] >= 0x21 && value[i] <= 0x7e) i++;
              const curIdLen = i - idStart;
              if (curIdLen > 0 && i < n) {
                let headerOk = false;
                const sep = value[i];
                if (sep === 0x0a) {
                  headerOk = i - start <= lineLimit;
                  i++;
                } else if (sep === 0x20) {
                  i++;
                  let hi = 0;
                  while (i < n) {
                    const b = value[i];
                    if (b === 0x0a) break;
                    hi |= b;
                    i++;
                  }
                  if (i < n && hi < 0x80 && i - start <= lineLimit) {
                    headerOk = true;
                    i++;
                  }
                }
                if (headerOk) {
                  const seqStart = i;
                  while (i < n && value[i] >= 0x21 && value[i] <= 0x7e) i++;
                  const curSeqLen = i - seqStart;
                  if (curSeqLen > 0 && curSeqLen <= recordLimit && i < n && value[i] === 0x0a) {
                    i++;
                    let plusOk = false;
                    if (i + 1 < n && value[i] === 0x2b && value[i + 1] === 0x0a) {
                      i += 2;
                      plusOk = true;
                    } else if (i + 1 + curIdLen < n && value[i] === 0x2b && value[i + 1 + curIdLen] === 0x0a) {
                      let same = true;
                      for (let k = 0; k < curIdLen; ++k) {
                        if (value[i + 1 + k] !== value[idStart + k]) {
                          same = false;
                          break;
                        }
                      }
                      if (same) {
                        i += 2 + curIdLen;
                        plusOk = true;
                      }
                    }
                    if (plusOk) {
                      const qEnd = i + curSeqLen;
                      if (qEnd < n && value[qEnd] === 0x0a) {
                        let qualOk = true;
                        for (let j = i; j < qEnd; ++j) {
                          const b = value[j];
                          if (b < 0x21 || b > 0x7e) {
                            qualOk = false;
                            break;
                          }
                        }
                        if (qualOk) {
                          total++;
                          if (offset + width > curSeqLen) {
                            for (const status of outcomes) status.invalid++;
                          } else {
                            const pos = remaining * width;
                            const seqOff = seqStart + offset;
                            for (let k = 0; k < width; ++k) {
                              const code = value[seqOff + k];
                              buffer[pos + k] = code >= 97 && code <= 122 ? code - 32 : code;
                            }
                            ordinals[remaining++] = total;
                            if (remaining === batchSize) flush();
                          }
                          start = qEnd + 1;
                          continue;
                        }
                      }
                    }
                  }
                }
              }
            }
          }
          const nl = value.indexOf(0x0a, start);
          if (nl === -1) {
            appendCarry(value, start, n);
            break;
          }
          processLine(value, start, nl);
          start = nl + 1;
        }
      }
      if (performance.now() - last >= 100) {
        tick(bytes, total);
        last = performance.now();
      }
      if (done) break;
    }
    if (carryLen > 0) processLine(carry, 0, carryLen);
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
