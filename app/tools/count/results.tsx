"use client";

import { useMemo, useState } from "react";
import { matrixText, modes, policies, receipt, type LocalReport, type Policy, type Sample } from "../../../lib/local-count";
import s from "./counter.module.css";

const format = new Intl.NumberFormat("en-US").format;
const labels = ["Assigned", "Ambiguous", "No match", "Too short"];
const reasons = [
  "Count a read only when exactly one target matches every base.",
  "Count a read when one target is closest, with at most one difference. An exact match wins over a nearby target.",
  "Count a read only when a single target lies within one difference. A second target excludes the read, even if the first matches exactly.",
];

export function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

function Breakdown({ sample, policy, onSelect }: {
  sample: Sample; policy: Policy; onSelect: (n: Policy) => void;
}) {
  return (
    <fieldset className={s.breakdown}>
      <legend className={s.sr}>Choose a rule for the count table</legend>
      {policies.map((label, index) => {
        const outcome = sample.outcomes[index];
        const values = [outcome.assigned, outcome.ambiguous, outcome.unmatched, outcome.invalid];
        return (
          <label key={label} className={s.rule} data-current={policy === index}>
            <span className={s.choice}>
              <input type="radio" name="policy" value={index} checked={policy === index}
                onChange={() => onSelect(index as Policy)} />
              {label}
            </span>
            <span className={s.bars} aria-hidden="true">
              {values.map((n, k) => <span key={k} className={s[`tone${k}`]} style={{ width: `${100 * n / sample.total}%` }} />)}
            </span>
            <strong>{format(outcome.assigned)}<span className={s.sr}> assigned</span></strong>
            <span className={s.sr}>{values.slice(1).map((v, k) => `${labels[k + 1]} ${format(v)}`).join(", ")}</span>
          </label>
        );
      })}
      <div className={s.legend} aria-live="polite">
        {Object.values(sample.outcomes[policy]).map((n, i) => <span key={labels[i]}>
          <i className={s[`tone${i}`]} />{labels[i]} <b>{format(n)}</b>
        </span>)}
      </div>
      <p className={s.explain}>{reasons[policy]}</p>
    </fieldset>
  );
}

function SummaryTable({ report, sample, policy }: { report: LocalReport; sample: Sample; policy: Policy }) {
  const [query, setQuery] = useState("");
  const [onlyChanged, setOnlyChanged] = useState(false);
  const [page, setPage] = useState(0);
  const perPage = 10;
  const { counts } = sample;
  const indices = useMemo(() => {
    const span = (n: number) => counts[n * 3 + 1] - Math.min(counts[n * 3], counts[n * 3 + 2]);
    return report.targets.map((_, n) => n).sort((a, b) => span(b) - span(a) || a - b);
  }, [report, counts]);
  const visible = useMemo(() => {
    const text = query.trim().toLowerCase();
    return indices.filter(i => {
      const t = report.targets[i];
      if (onlyChanged && counts[i * 3] === counts[i * 3 + 1] && counts[i * 3 + 1] === counts[i * 3 + 2]) return false;
      return !text || t.id.toLowerCase().includes(text) || t.gene?.toLowerCase().includes(text) ||
              t.sequence.toLowerCase().includes(text);
    });
  }, [query, onlyChanged, counts, indices, report]);

  const start = page * perPage;
  const call = (row: number) => row === -1 ? "No match" : row === -2 ? "Ambiguous" : report.targets[row].id;
  return (
    <section className={s.tableBlock} aria-label="Target counts">
      <div className={s.tableHead}>
        <h3>Target counts</h3>
        <span>Largest differences first</span>
      </div>
      <div className={s.tools}>
        <input aria-label="Find a target" type="search" placeholder="Find an ID, gene or sequence" value={query} onChange={event => {
          setPage(0);
          setQuery(event.target.value);
        }} />
        <label><input type="checkbox" checked={onlyChanged} onChange={event => {
          setPage(0);
          setOnlyChanged(event.target.checked);
        }} /> Changed only</label>
      </div>
      <div className={s.scroll} role="region" aria-label="Scrollable counts by rule" tabIndex={0}>
        <table className={s.table}>
          <caption className={s.sr}>{sample.label} counts by rule. The highlighted column is selected for export.</caption>
          <thead><tr><th scope="col">Target</th>{policies.map((p, i) =>
            <th key={p} scope="col" data-current={policy === i} aria-label={p}><span className={s.fullName}>{p}</span><span className={s.shortName}>{["Exact", "Best", "Radius"][i]}</span></th>)}<th scope="col">Max shift</th></tr></thead>
          <tbody>{visible.slice(start, start + perPage).map(i => {
            const t = report.targets[i];
            const spread = counts[i * 3 + 1] - Math.min(counts[i * 3], counts[i * 3 + 2]);
            return (
              <tr key={t.id}>
                <th scope="row">{t.id} {t.gene && <small>{t.gene}</small>}</th>
                {policies.map((p, j) => <td data-current={j === policy} key={p}>{format(counts[i * 3 + j])}</td>)}
                <td className={spread > 0 ? s.shiftActive : s.shiftZero}>{format(spread)}</td>
              </tr>
            );
          })}</tbody>
        </table>
      </div>
      <div className={s.pager}>
        <span role="status">{visible.length ? `${format(start + 1)}–${format(Math.min(start + perPage, visible.length))} of ${format(visible.length)} targets` : "No targets match the filters."}</span>
        {visible.length > perPage && <div>
          <button type="button" className={s.link} disabled={!page} onClick={() => setPage(n => n - 1)}>Previous</button>
          <button type="button" className={s.link} disabled={start + perPage >= visible.length} onClick={() => setPage(n => n + 1)}>Next</button>
        </div>}
      </div>
      {sample.examples.length > 0 && <details className={s.examples}>
        <summary>Inspect the first {sample.examples.length} differing {sample.examples.length === 1 ? "read" : "reads"}</summary>
        <p>Record numbers start at 1 in the original file. These examples show where the rules disagree.</p>
        <div className={s.scroll} role="region" aria-label="Scrollable read decisions" tabIndex={0}>
          <table className={s.table}>
            <thead><tr><th scope="col">Record</th>{policies.map(p => <th key={p} scope="col" aria-label={p}><span className={s.fullName}>{p}</span><span className={s.shortName}>{["Exact", "Best", "Radius"][policies.indexOf(p)]}</span></th>)}</tr></thead>
            <tbody>{sample.examples.map(e => <tr key={e.record}>
              <th scope="row">{format(e.record)}</th>
              {e.calls.map((row, i) => <td key={i} data-current={policy === i}>{call(row)}</td>)}
            </tr>)}</tbody>
          </table>
        </div>
      </details>}
    </section>
  );
}

function Replay({ policy, library, reads, example }: { policy: Policy; library: string; reads: string[]; example: boolean }) {
  const [message, setMessage] = useState("");
  const prefix = "dotmatch-" + modes[policy];
  const path = (file: string) => "'./" + file.replaceAll("'", "'\\''") + "'";
  const command = [library, ...reads].some(file => /[\p{Cc}\p{Cf}/]/u.test(file)) ? "" :
    `dotmatch verify-counts --run ${prefix}.json --counts ${prefix}.tsv --library ${path(library)} --reads ${reads.map(path).join(" ")}`;

  async function copy() {
    try {
      await navigator.clipboard.writeText(command);
      setMessage("Copied");
    } catch {
      setMessage("Select the command above and copy it manually.");
    }
  }

  return (
    <details className={s.examples}>
      <summary>Reproduce on the command line</summary>
      <p>Save the counts and run details together with {example ? "the three example files from Example inputs" : "your original files"}. Install the <a href="https://github.com/dnncha/dotmatch#try-it-with-no-installation">source build with verification</a>. Run this command in that folder to check each checksum, repeat all three rules and compare the selected table byte for byte.</p>
      {command ? <>
        <pre className={s.command}><code>{command}</code></pre>
        <button type="button" className={s.link} onClick={copy}>Copy command</button>
        <span className={s.copied} role="status">{message}</span>
      </> : <p>A filename contains a control character. Rename the file and count again to generate a shell command.</p>}
    </details>
  );
}

export function Results({ report, example, library, reads }: { report: LocalReport; example: boolean; library: string; reads: string[] }) {
  const [sampleIndex, setSample] = useState(0);
  const [policy, setPolicy] = useState<Policy>(1);
  const sample = report.samples[sampleIndex];
  const count = report.samples.length;
  const allShort = sample.outcomes[0].invalid === sample.total;
  function download(info: boolean) {
    const tsv = matrixText(report, policy);
    const prefix = `dotmatch-${modes[policy]}`;
    if (info) save(new Blob([receipt(report, policy, tsv)], { type: "application/json" }), `${prefix}.json`);
    else save(new Blob([tsv], { type: "text/tab-separated-values;charset=utf-8" }), `${prefix}.tsv`);
  }

  return (
    <>
      <div className={s.results}>
        <div className={s.resultTop}>
          <span>{example ? "Synthetic example" : "Count complete"} · {format(report.targets.length)} targets · {report.targets[0].sequence.length} bases</span>
          <label>Sample
            <select aria-label="Sample" value={sampleIndex} onChange={event => setSample(Number(event.target.value))}>
              {report.samples.map((item, i) => <option key={item.label} value={i}>{item.label}</option>)}
            </select>
          </label>
        </div>
        <h2>{format(sample.changed)} of {format(sample.total)} {sample.total === 1 ? "read" : "reads"} {sample.changed === 1 ? "changes" : "change"} outcome</h2>
        <p className={s.detail}>Select a rule to see the breakdown and choose which counts to export.</p>
        {allShort ? <p className={s.warning} role="alert">Every read is too short for this window. Check the start position and target length before using these counts.</p> :
          sample.outcomes[1].assigned === 0 && <p className={s.warning} role="alert">No read has a unique best match. Check the library, strand and start position.</p>}
        <Breakdown sample={sample} policy={policy} onSelect={setPolicy} />
        <div className={s.download}>
          <button type="button" className={s.primary} onClick={() => download(false)}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
              <path d="M12 3v12 M6 10l6 6 6-6 M4 16v5h16v-5" />
            </svg>
            Download {policies[policy]} TSV
          </button>
          <button className={s.secondary} type="button" onClick={() => download(true)}>Save run details (JSON)</button>
        </div>
        <p className={s.exportScope}>TSV · {policies[policy]} · {count === 1 ? "1 sample" : `${count} samples`} · All targets. Run details include SHA-256 checksums.</p>
        {report.ignoredColumns.length > 0 && <p className={s.exportScope}>Unused columns include {report.ignoredColumns.join(", ")}.</p>}
        <Replay key={policy} policy={policy} library={library} reads={reads} example={example} />
      </div>
      <SummaryTable key={sample.label} report={report} sample={sample} policy={policy} />
    </>
  );
}
