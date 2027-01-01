"use client";

import { useState } from "react";
import type { Performance } from "../lib/count-evidence";
import { repoUrl, siteAsset } from "./site-metadata";
import s from "./count-evidence.module.css";

const format = new Intl.NumberFormat("en-US").format;
const labels: Record<string, string> = {
  release: "DotMatch", upstream: "guide-counter 0.1.3", previous: "Earlier DotMatch", system: "DotMatch + system zlib",
};
const datasets: Record<string, string> = {
  "complete.compat": "Full archive · 20.4M",
  "archived.compat": "Archive subset · 1M",
  "simulated.compat": "Simulated · 1M",
  "simulated.count": "Standard command · 1M",
};
const command = "dotmatch guide-counter count";

function Scale({ trial, metric }: { trial: Performance; metric: "wall" | "memory" }) {
  const time = metric === "wall";
  const first = trial.tools.find(tool => tool.name === "release")!;
  const second = trial.tools.find(tool => tool.name === (trial.mode === "compat" ? "upstream" : "previous"))!;
  const maximum = Math.max(first[metric].high, second[metric].high);
  const position = (x: number) => `${100 * x / maximum}%`;
  const number = (n: number) => n.toFixed(time ? 3 : 1);
  return (
    <div>
      <h3>{time ? "Elapsed time" : "Peak memory"} <span>{time ? "seconds" : "MiB"}</span></h3>
      {[first, second].map(tool => {
        const { median, low, high } = tool[metric];
        return (
          <div className={s.item} key={tool.name} data-tool={tool.name}>
            <div><span>{labels[tool.name]}</span><b>{number(median)}</b></div>
            <div className={s.track} aria-hidden="true">
              <div className={s.bar} style={{width: position(median)}} />
              <div className={s.range} style={{left: position(low), width: position(high - low)}} />
            </div>
            <span className={s.sr}>Range {number(low)} to {number(high)}</span>
          </div>
        );
      })}
    </div>
  );
}

function PairedRuns({ trial }: { trial: Performance }) {
  const name = trial.mode === "compat" ? "guide-counter" : "Earlier build";
  return (
    <details className={s.repeats}>
      <summary>Inspect all {trial.paired.length} pairs and build variants</summary>
      <div className={s.scroll} role="region" aria-label="Time and memory by repeat" tabIndex={0}>
        <table>
          <caption>Elapsed seconds and peak MiB per process. Timing ratios use unrounded values.</caption>
          <thead>
            <tr>{["Run", "DotMatch (s)", name + " (s)", "Time ratio", "DotMatch (MiB)", name + " (MiB)"].map(text =>
              <th key={text} scope="col">{text}</th>)}</tr>
          </thead>
          <tbody>{trial.paired.map((p, i) => <tr key={i}>
            <th scope="row">{i + 1}</th>
            <td>{p.dotmatch.toFixed(3)}</td><td>{p.reference.toFixed(3)}</td>
            <td>{(p.reference / p.dotmatch).toFixed(2)}×</td>
            <td>{p.dotmatchRSS.toFixed(1)}</td><td>{p.referenceRSS.toFixed(1)}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <p>The time ratio divides {name} time by DotMatch time within each pair. A ratio above 1 favors DotMatch. The median of those ratios can differ from the ratio of the two medians.</p>
      <div className={s.variants}>
        {trial.tools.map(tool => (
          <div key={tool.name}><b>{labels[tool.name]}</b>
            <span>{tool.wall.median.toFixed(3)} s</span><span>{tool.memory.median.toFixed(1)} MiB</span>
          </div>
        ))}
      </div>
      <p>DotMatch includes zlib-ng 2.3.3 for gzip. {trial.workload !== "complete" && <>The system zlib build isolates that difference. Earlier DotMatch uses the source at <a href={`${repoUrl}/tree/b8178d04c0f3a901738722861f44d00693bb3bb8`}>b8178d0</a>.</>} The selected comparison includes process startup, indexing, offset detection, gzip decoding and file output.</p>
    </details>
  );
}

export function CountEvidence({ trials }: { trials: Performance[] }) {
  const options = Array.from(new Set(trials.map(t => t.workload + "." + t.mode)));
  const [dataset, setDataset] = useState(options[0]);
  const [k, setK] = useState(1);
  const trial = trials.find(t => dataset === t.workload + "." + t.mode && t.k === k)!;
  const { workload, mode, records, ratio } = trial;
  const complete = workload === "complete";
  const reportName = complete ? "count-complete-v0.9" : "count-v0.9";
  const competitor = mode === "compat" ? "guide-counter" : "earlier DotMatch";
  return (
    <div className={s.block}>
      <div className={s.controls}>
        <label>Comparison
          <select value={dataset} onChange={event => setDataset(event.target.value)}>
            {Object.entries(datasets).filter(([id]) => options.includes(id)).map(([id, name]) =>
              <option key={id} value={id}>{name}</option>)}
          </select>
        </label>
        <div role="group" aria-label="Allowed mismatches">
          {["Exact only", "One mismatch"].map((text, i) =>
            <button type="button" key={text} aria-pressed={i === k} onClick={() => setK(i)}>{text}</button>)}
        </div>
      </div>
      <div className={s.summary} aria-live="polite" aria-atomic="true">
        <p>
          {ratio.median >= 1 ? (
            <>DotMatch ran <strong>{ratio.median.toFixed(2)}×</strong> faster at the median vs {competitor} <span>({ratio.low.toFixed(2)}–{ratio.high.toFixed(2)}×)</span></>
          ) : (
            <>{mode === "compat" ? "guide-counter" : "The earlier build"} ran <strong>{(1 / ratio.median).toFixed(2)}×</strong> faster at the median vs DotMatch <span>({ratio.low.toFixed(2)}–{ratio.high.toFixed(2)}× ratio)</span></>
          )}
        </p>
        <p><strong>0</strong> differences in {format(trial.cells)} count cells</p>
      </div>
      <div className={s.measures}>
        <Scale trial={trial} metric="wall" />
        <Scale trial={trial} metric="memory" />
      </div>
      <p className={s.legend}>Bars show medians. Lines show the observed range across eight runs. Lower is better for both measures.</p>
      <p>{format(records)} {workload === "simulated" ? "simulated records in one file" : complete ?
        "records from two complete public files, ERR376998 and ERR376999" :
        "public records, the first 500,000 each from ERR376998 and ERR376999"}, {format(trial.targets)} targets. {mode === "compat" ?
          <>The <code>{command}</code> and <a href="https://github.com/fulcrumgenomics/guide-counter/tree/f24de175282064773328e35baf03373e7e3b895d">guide-counter 0.1.3</a> count and extended count files matched byte for byte. Statistics agreed within 0.000001.</> :
          <>The standard <code>dotmatch count</code> command matched the earlier build’s count matrix and read classifications in the summary.</>}</p>
      <p>Each ratio compares {competitor} with DotMatch in the same round on {complete ? "a Google Colab Linux CPU" : "one shared x86-64 Linux host"}. Results depend on the machine, library and read distribution. Agreement between programs cannot establish read origin.</p>
      <PairedRuns trial={trial} />
      <div className={s.links}>
        <a href={siteAsset(`benchmarks/${reportName}.json`)} download>Download measurements (JSON)</a>
        <a href={`${repoUrl}/blob/main/docs/benchmarks/count-release.md`}>Reproduce the benchmark</a>
      </div>
    </div>
  );
}
