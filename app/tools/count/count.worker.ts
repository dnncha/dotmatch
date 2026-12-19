import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex } from "@noble/hashes/utils.js";
import { parseLibraryWithMeta, COUNT_LIMITS } from "../../../lib/library-safety";
import { countFile, makeEngine, sampleNames, type CountJob, type Reply, type Sample } from "../../../lib/local-count";

function send(message: Reply, transfer: ArrayBuffer[] = []) {
  self.postMessage(message, { transfer });
}

self.onmessage = async (event: MessageEvent<CountJob>) => {
  const { files, library, engineUrl, engineHash, offset } = event.data;
  try {
    const labels = sampleNames(files);
    if (!library.size) throw new Error("The target file is empty.");
    if (library.size > COUNT_LIMITS.characters) throw new Error("For target files over 16 MiB, use dotmatch count on the command line.");
    const total = files.reduce((sum, file) => sum + file.size, 0);
    const report = (phase: string, done = 0, records = 0) => send({ kind: "progress", progress: { phase, done, records, total } });
    report("Reading targets");
    const bytes = new Uint8Array(await library.arrayBuffer());
    let text: string;
    try {
      text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch {
      throw new Error("Save the target table as an uncompressed UTF-8 CSV or TSV.");
    }
    const { targets, ignoredColumns } = parseLibraryWithMeta(text, { filename: library.name, mode: "count" });
    if (new URL(engineUrl, location.href).origin !== location.origin) throw new Error("The engine must be served from this site.");
    report("Preparing the local index");
    const response = await fetch(engineUrl, { credentials: "omit", redirect: "error", referrerPolicy: "no-referrer" });
    if (!response.ok) throw new Error("Could not load the matching engine. Refresh the page and retry.");
    const engine = await makeEngine(await response.arrayBuffer(), engineHash, targets);
    const samples: Sample[] = [];
    let done = 0;
    let records = 0;
    try {
      for (let i = 0; i < files.length; ++i) {
        const phase = `Counting ${labels[i]} (${i + 1} of ${files.length})`;
        report(phase, done, records);
        try {
          const sample = await countFile(engine, files[i], labels[i], offset, (bytes, reads) =>
            report(phase, done + bytes, records + reads));
          done += sample.bytes;
          records += sample.total;
          samples.push(sample);
        } catch (error) {
          throw new Error(`${files[i].name} — ${error instanceof Error ? error.message : "The file could not be read."}`);
        }
      }
    } finally {
      engine.api.dm_reset();
    }
    send({
      kind: "success",
      report: { targets, ignoredColumns, libraryHash: bytesToHex(sha256(bytes)), engineHash, offset, samples },
    }, samples.map(s => s.counts.buffer as ArrayBuffer));
  } catch (error) {
    send({ kind: "error", message: error instanceof Error ? error.message : "The local count could not finish." });
  }
};
