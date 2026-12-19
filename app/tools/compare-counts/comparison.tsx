"use client";

import { useState, useRef } from "react";
import { compareTables, maxBytes } from "../../../lib/table-diff";
import s from "./compare.module.css";

type Report = ReturnType<typeof compareTables>;
const labels = ["Baseline", "Candidate"];
const size = 25;

export function Comparison({ example }: { example: string[] }) {
  const [files, setFiles] = useState<(File | null)[]>([null, null]);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  function clear() {
    setReport(null);
    setError("");
    form.current?.reset();
    setFiles([null, null]);
  }
  async function run(demo: boolean) {
    if (demo) clear();
    setBusy(true);
    setError("");
    setReport(null);
    try {
      const pair = demo
        ? example
        : await Promise.all(
            files.map(async (file, i) => {
              if (!file || file.size > maxBytes)
                throw Error(labels[i] + " needs a file up to 8 MiB.");
              return file.text();
            }),
          );
      setReport(compareTables(pair[0], pair[1]));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <form
        className={s.panel}
        ref={form}
        onSubmit={(e) => {
          e.preventDefault();
          void run(false);
        }}
      >
        <div className={s.pair}>
          {labels.map((label, i) => (
            <label key={label}>
              {label}
              <input
                type="file"
                disabled={busy}
                onChange={(e) => {
                  const file = e.target.files?.[0] ?? null;
                  setReport(null);
                  setError("");
                  setFiles(files.map((old, j) => (j === i ? file : old)));
                }}
              />
            </label>
          ))}
        </div>
        <div className={s.actions}>
          <button disabled={busy || files.includes(null)}>Compare files</button>
          <button type="button" disabled={busy} onClick={() => run(true)}>
            Try the example
          </button>
          {(files.some(Boolean) || report || error) && (
            <button type="button" disabled={busy} onClick={clear}>
              Clear
            </button>
          )}
          <small>Files stay in this tab. No uploads.</small>
        </div>
      </form>
      <div role="status">
        {busy ? (
          "Reading tables…"
        ) : error ? (
          <p className={s.error}>{error}</p>
        ) : (
          report && (
            <p className={s.status}>
              {files[0] ? "Your files" : "Synthetic example"} ·{" "}
              {report.changes.length.toLocaleString()} of{" "}
              {(report.rows * report.samples.length).toLocaleString()} counts
              changed across {report.changedRows.toLocaleString()} of{" "}
              {report.rows.toLocaleString()} rows.
            </p>
          )
        )}
      </div>
      {report && (
        <Results
          key={files[0] ? "files" : "example"}
          report={report}
          sources={files.map(
            (f, i) => f?.name ?? labels[i].toLowerCase() + ".tsv",
          )}
        />
      )}
    </>
  );
}

function Results({ report, sources }: { report: Report; sources: string[] }) {
  const [query, setQuery] = useState("");
  const [sample, setSample] = useState("");
  const [page, setPage] = useState(0);
  const { changes, samples } = report;
  const term = query.toLowerCase();
  const visible = changes.filter(
    (c) =>
      (!sample || c.sample === sample) && c.id.toLowerCase().includes(term),
  );
  function download() {
    const url = URL.createObjectURL(
      new Blob(
        [
          JSON.stringify({
            format: "dotmatch-table-diff-v1",
            baseline: sources[0],
            candidate: sources[1],
            ...report,
          }),
        ],
        { type: "application/json" },
      ),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "dotmatch-comparison.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <section className={s.panel}>
      <div className={s.actions}>
        <h2>
          {!changes.length
            ? "All counts agree"
            : samples.every((c) => c.before === c.after)
              ? "Same totals, different counts"
              : "Sample totals changed"}
        </h2>
        <button type="button" onClick={download}>
          Save full report (JSON)
        </button>
      </div>
      <div
        className={s.scroll}
        tabIndex={0}
        role="region"
        aria-label="Sample totals"
      >
        <table>
          <thead>
            <tr>
              <th>Sample</th>
              <th>Baseline</th>
              <th>Candidate</th>
              <th>Changed rows</th>
            </tr>
          </thead>
          <tbody>
            {samples.map((c) => (
              <tr key={c.sample}>
                <th scope="row">{c.sample}</th>
                <td>{c.before}</td>
                <td>{c.after}</td>
                <td>
                  {c.changed} / {report.rows}
                  <meter
                    aria-label="Changed rows"
                    min={0}
                    max={report.rows}
                    value={c.changed}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!!changes.length && (
        <>
          <h3>Changed counts</h3>
          <div className={s.pair}>
            <label>
              Find a row
              <input
                type="search"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setPage(0);
                }}
              />
            </label>
            <label>
              Sample
              <select
                value={sample}
                onChange={(e) => {
                  setSample(e.target.value);
                  setPage(0);
                }}
              >
                <option value="">All samples</option>
                {samples.map((c) => (
                  <option key={c.sample}>{c.sample}</option>
                ))}
              </select>
            </label>
          </div>
          <p role="status">
            {visible.length
              ? `${page * size + 1}–${Math.min((page + 1) * size, visible.length)} of ${visible.length} · Largest differences first`
              : "No changes match these filters."}
          </p>
          {visible.length > 0 && (
            <div
              className={s.scroll}
              tabIndex={0}
              role="region"
              aria-label="Changed counts"
            >
              <table>
                <thead>
                  <tr>
                    <th>Row ID</th>
                    <th>Sample</th>
                    <th>Baseline</th>
                    <th>Candidate</th>
                    <th>Change</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.slice(page * size, (page + 1) * size).map((c) => (
                    <tr key={JSON.stringify([c.id, c.sample])}>
                      <th scope="row">{c.id}</th>
                      <td>{c.sample}</td>
                      <td>{c.before}</td>
                      <td>{c.after}</td>
                      <td className={c.delta.startsWith("-") ? s.loss : s.gain}>
                        {c.delta.startsWith("-") ? "" : "+"}
                        {c.delta}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {visible.length > size && (
            <div className={s.actions}>
              <button disabled={!page} onClick={() => setPage(page - 1)}>
                Previous
              </button>
              <button
                disabled={(page + 1) * size >= visible.length}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
