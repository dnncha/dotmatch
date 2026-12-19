import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";

const names = ["wasm/count.c", "src/qdalign.c", "include/qdalign.h", "scripts/build_browser_engine.sh", "public/engine/count.wasm"];
const hashes = Object.fromEntries(names.map(name => [name, createHash("sha256").update(readFileSync(name)).digest("hex")]));
const module = new WebAssembly.Module(readFileSync(names.at(-1)));
assert.deepEqual(WebAssembly.Module.imports(module), [{ module: "wasi_snapshot_preview1", name: "random_get", kind: "function" }]);
const api = new WebAssembly.Instance(module, {
  wasi_snapshot_preview1: {
    random_get(ptr, count) {
      crypto.getRandomValues(new Uint8Array(api.memory.buffer, ptr, count));
      return 0;
    },
  },
}).exports;
api._initialize();
assert.equal(api.dm_targets(100001, 4), 0);
assert.equal(api.dm_targets(1, 33), 0);
assert.equal(api.dm_assign(1), 0);
function verify(targets, reads) {
  const size = targets[0].length;
  const buffer = api.dm_targets(targets.length, size);
  assert(buffer);
  new Uint8Array(api.memory.buffer, buffer, targets.length * size).set(Buffer.from(targets.join("")));
  const input = api.dm_build();
  assert(input);
  assert.equal(api.dm_assign(4097), 0);
  for (let i = 0; i < reads.length; i += 4096) {
    const group = reads.slice(i, i + 4096);
    new Uint8Array(api.memory.buffer, input, group.length * size).set(Buffer.from(group.join("")));
    const out = api.dm_assign(group.length);
    assert(out);
    const results = new Int32Array(api.memory.buffer, out, group.length * 3);
    group.forEach((read, j) => {
      const distances = targets.map(t => [...t].filter((c, n) => c !== read[n]).length);
      const best = Math.min(...distances);
      const expected = [0, Math.min(1, best), 1].map(limit => {
        const eligible = distances.filter(d => d <= limit).length;
        return eligible > 1 ? -2 : eligible ? distances.indexOf(best) : -1;
      });
      assert.deepEqual([...results.slice(j * 3, j * 3 + 3)], expected, read);
    });
  }
  api.dm_reset();
}
const words = n => n ? words(n - 1).flatMap(w => [..."ACGTN"].map(c => w + c)) : [""];
verify(["AAAA", "AAAA", "AAAC", "TTTT", "CAAG"], words(4));
verify(["ATTTAC", "TTTTTT", "TTTTTA", "GGCCCC", "GCCCCC"], words(6));
for (const length of [1, 15, 16, 17, 19, 20, 32]) {
  const near = "A".repeat(length - 1);
  verify([near + "A", near + "G"], [near + "A", near + "T", near + "N", "C".repeat(length)]);
}
const path = "public/engine/build.json";
if (process.argv.includes("--write")) writeFileSync(path, JSON.stringify(hashes, null, 2) + "\n");
assert.deepEqual(JSON.parse(readFileSync(path, "utf8")), hashes, "Rebuild with scripts/build_browser_engine.sh");
const replayHash = readFileSync("python/dotmatch/verify_counts.py", "utf8").match(/^ENGINE_SHA256 = "([a-f0-9]{64})"$/m)?.[1];
assert.equal(replayHash, hashes["public/engine/count.wasm"], "Check native replay compatibility with the new browser engine");
console.log("WebAssembly module imports only browser randomness and agrees with direct byte comparisons.");
