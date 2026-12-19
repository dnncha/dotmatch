const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { execFileSync } = require("node:child_process");
const { gzipSync } = require("node:zlib");
const { chromium } = require("playwright");

const route = process.argv[2] || "http://127.0.0.1:8123/dotmatch/";
const folder = fs.mkdtempSync(path.join(require("node:os").tmpdir(), "count-browser-"));
const library = Buffer.from("target_id\tsequence\tgene\nx\tAAAA\talpha\na\tAAAC\tbeta\nz\tTTTT\tgamma\n");
const raw = Buffer.from(["nAAAA", "nAAAC", "nAAAT", "ntttt", "nTTTN", "nGGGG", "nA"]
  .map((r, i) => `@r${i}\n${r}\n+\n${"!".repeat(r.length)}\n`).join(""));
const payload = gzipSync(Buffer.concat(Array(1500).fill(raw)));
const digest = data => crypto.createHash("sha256").update(data).digest("hex");

async function download(page, label) {
  const wait = page.waitForEvent("download");
  await page.getByRole("button", { name: label }).click();
  const file = await wait;
  return fs.readFileSync(await file.path());
}

async function exercise(browser, width) {
  const page = await browser.newPage({ viewport: { width, height: 920 } });
  page.setDefaultTimeout(10000);
  const errors = [];
  const requests = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => {
    if (m.type() === "error") console.log("console", m.text().slice(0, 170));
  });
  page.on("request", r => requests.push([r.method(), r.url()]));
  await page.goto(route);
  const benchmark = page.locator("#guide-counter-benchmark");
  const selector = benchmark.getByRole("combobox", { name: "Comparison" });
  await selector.selectOption("archived.compat");
  await benchmark.getByText(/174,874 count cells/).waitFor();
  await benchmark.getByText(/Inspect all 8 pairs/).click();
  assert.equal(await benchmark.locator("tbody tr").count(), 8);
  const before = await benchmark.locator("tbody").innerText();
  await benchmark.getByRole("button", {name: "Exact only"}).click();
  await benchmark.getByRole("button", {name: "Exact only", pressed: true}).waitFor();
  assert.notEqual(await benchmark.locator("tbody").innerText(), before);
  await selector.selectOption("simulated.count");
  await benchmark.getByText(/87,437 count cells/).waitFor();
  assert(!(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)));
  await selector.selectOption("archived.compat");
  await benchmark.getByRole("button", {name: "One mismatch"}).click();
  await benchmark.getByText(/Inspect all 8 pairs/).click();
  if (process.env.DOTMATCH_SCREENSHOTS) {
    await benchmark.evaluate(el => window.scrollTo({top: el.getBoundingClientRect().top + scrollY - 75, behavior: "instant"}));
    await page.screenshot({path: path.join(process.env.DOTMATCH_SCREENSHOTS, `counter-benchmark-${width}.png`)});
  }
  await page.getByRole("link", { name: "Count FASTQ reads", exact: true }).click();
  await page.getByRole("heading", { name: "Count FASTQ reads" }).waitFor();
  await page.keyboard.press("Tab");
  await page.getByRole("heading", { name: "Target counts" }).waitFor().catch(async error => {
    console.error((await page.locator("body").innerText()).slice(0, 1400), errors);
    throw error;
  });
  if (process.env.DOTMATCH_SCREENSHOTS) {
    await page.evaluate(() => { document.activeElement.blur(); window.scrollTo({ top: 0, behavior: "instant" }); });
    await page.screenshot({path: path.join(process.env.DOTMATCH_SCREENSHOTS, `counter-${width}.png`), fullPage: true});
  }
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
  assert(await page.getByRole("region", {name: "Scrollable counts by rule"}).evaluate(el => el.scrollWidth <= el.clientWidth));
  if (width < 760) {
    await page.getByRole("button", {name: /Show example files/}).click();
    assert(await page.getByLabel("Start position").isVisible());
    await page.getByRole("button", {name: /Hide example files/}).click();
  }
  await page.getByRole("combobox", {name: "Sample"}).selectOption("1");
  await page.getByRole("checkbox", { name: "Changed only" }).check();
  await page.getByRole("searchbox").fill("tag-3");
  assert.equal(await page.locator("tbody").first().locator("tr").count(), 1);
  await page.getByRole("button", {name: "Use my files"}).click();
  assert.equal(await page.locator("table").count(), 0);
  await page.getByLabel("Target library", {exact: true}).setInputFiles(path.join(folder, "targets.tsv"));
  await page.getByLabel("Reads", {exact: true}).setInputFiles([path.join(folder, "A.fastq.gz"), path.join(folder, "B.fq")]);
  await page.getByLabel("Start position").fill("1");
  await page.getByRole("button", {name: "Count reads", exact: true}).click();
  await page.getByRole("heading", { name: "Target counts" }).waitFor();
  await page.getByRole("radio", { name: /^Unique best/ }).focus();
  await page.keyboard.press("ArrowRight");
  assert(await page.getByRole("radio", { name: /^Unique in radius/ }).isChecked());
  for (const [label, k, policy] of [["Exact only", 0, "best"], ["Unique best", 1, "best"], ["Unique in radius", 1, "radius"]]) {
    await page.getByRole("radio", {name: new RegExp("^" + label)}).check();
    await page.getByText("Reproduce on the command line").click();
    const slug = k ? policy : "exact";
    assert.equal(await page.locator("details pre code").innerText(),
      `dotmatch verify-counts --run dotmatch-${slug}.json --counts dotmatch-${slug}.tsv --library './targets.tsv' --reads './A.fastq.gz' './B.fq'`);
    await page.getByText("Reproduce on the command line").click();
    const matrix = await download(page, "Download counts");
    const details = JSON.parse((await download(page, "Save run details")).toString());
    const bin = path.resolve("./dotmatch");
    execFileSync(bin, ["count", "--targets", "targets.tsv", "--reads", "A.fastq.gz", "--reads", "B.fq",
      "--sample-label", "A,B", "--target-start", "1", "--target-length", "4", "--metric", "hamming",
      "--k", String(k), "--ambiguity-policy", policy, "--format", "mageck", "--out", "matrix.tsv", "--summary", "summary.json"],
      { cwd: folder, stdio: "pipe" });
    assert.equal(matrix.toString(), fs.readFileSync(path.join(folder, "matrix.tsv"), "utf8"));
    assert.equal(digest(matrix), details.matrix_sha256);
    assert.equal(details.library_sha256, digest(library));
    assert.deepEqual(details.samples.map(s => s.sha256), [digest(payload), digest(raw)]);
    assert.equal(details.ambiguity_policy, policy);
    assert.equal(details.k, k);
    fs.writeFileSync(path.join(folder, "browser.tsv"), matrix);
    fs.writeFileSync(path.join(folder, "browser.json"), JSON.stringify(details));
    const replay = execFileSync("python3", ["-m", "dotmatch", "verify-counts", "--run", "browser.json",
      "--counts", "browser.tsv", "--library", "targets.tsv", "--reads", "A.fastq.gz", "B.fq"],
      { cwd: folder, env: {...process.env, PYTHONPATH: path.resolve("python"), DOTMATCH_NATIVE_CLI: bin},
        stdio: "pipe", encoding: "utf8" });
    assert.equal(JSON.parse(replay).status, "verified");
    const summaries = JSON.parse(fs.readFileSync(path.join(folder, "summary.json"), "utf8")).samples;
    for (let i = 0; i < summaries.length; i++) {
      const row = summaries[i];
      assert.deepEqual(details.samples[i].outcomes[k === 0 ? 0 : policy === "best" ? 1 : 2],
        {assigned: row.assigned_unique, ambiguous: row.ambiguous, unmatched: row.unmatched, invalid: row.invalid});
    }
  }
  await page.getByText(/^Inspect the first/).click();
  await page.getByRole("region", {name: "Scrollable read decisions"}).waitFor();
  if (process.env.DOTMATCH_AXE) {
    await page.addScriptTag({path: require.resolve("axe-core/axe.min.js")});
    const results = await page.evaluate(async () => (await window.axe.run(document, {runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]})).violations
      .map(v => [v.id, v.nodes.slice(0, 3).map(n => [n.target, n.failureSummary])]));
    console.log("ACCESSIBILITY", width, JSON.stringify(results));
    assert.deepEqual(results, []);
  }
  await page.getByLabel("Reads", { exact: true }).setInputFiles({ name: "broken.fq", mimeType: "text/plain", buffer: Buffer.from("@id\nAAA\n+\n!\n") });
  assert.equal(await page.locator("table").count(), 0);
  await page.getByRole("button", {name: "Count reads", exact: true}).click();
  await page.getByRole("alert").getByText(/lengths differ/).waitFor();
  assert.equal(await page.getByRole("button", {name: "Download counts"}).count(), 0);
  const bad = requests.filter(([method, url]) => !["GET","HEAD"].includes(method) ||
    !url.startsWith(route) || /A\.fastq|B\.fq|targets\.tsv|broken\.fq|nAAAT|nGGGG/.test(url));
  assert.deepEqual(bad, []);
  assert.deepEqual(errors, []);
  console.log("PASS", width, "three native matrices, QC, hashes, keyboard, input change, corrupt file, network");
  await page.close();
}

async function main() {
  fs.writeFileSync(path.join(folder, "targets.tsv"), library);
  fs.writeFileSync(path.join(folder, "A.fastq.gz"), payload);
  fs.writeFileSync(path.join(folder, "B.fq"), raw);
  const binary = process.env.DOTMATCH_LAMBDA_CHROMIUM
    ? await (await import(require.resolve("@sparticuz/chromium"))).default.executablePath()
    : undefined;
  const browser = await chromium.launch({executablePath: binary, args: ["--disable-gpu"]});
  try {
    for (const width of [1280, 375]) await exercise(browser, width);
  } finally {
    await browser.close();
    fs.rmSync(folder, {recursive: true, force: true});
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
