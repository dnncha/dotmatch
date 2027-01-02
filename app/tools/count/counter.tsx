"use client";

import { useEffect, useRef, useState } from "react";
import build from "../../../public/engine/build.json";
import { type CountJob, type LocalReport, type Progress, type Reply } from "../../../lib/local-count";
import { siteAsset } from "../../site-metadata";
import { exampleFiles, exampleReport } from "./example";
import { Results, save } from "./results";
import s from "./counter.module.css";

type Inputs = { library: File | null; files: File[]; offset: string; example: boolean };
const empty: Inputs = { library: null, files: [], offset: "0", example: false };
const fmt = new Intl.NumberFormat("en-US");

function FileControl({ title, files, hint, multiple, onFiles }: {
  title: string; files: File[]; hint: string; multiple: boolean; onFiles: (files: File[]) => void;
}) {
  const [drag, setDrag] = useState(false);
  return (
    <label className={s.field}>
      <strong>{title}</strong>
      <span className={s.drop} data-drag={drag} onDragOver={event => {
        event.preventDefault();
        event.dataTransfer.dropEffect = "copy";
        setDrag(true);
      }} onDragLeave={() => setDrag(false)} onDrop={event => {
        event.preventDefault();
        setDrag(false);
        onFiles(Array.from(event.dataTransfer.files));
      }}>
        <input type="file" multiple={multiple} aria-label={title} accept={multiple ? ".fq,.fastq,.gz" : ".tsv,.csv,.txt"} onChange={event => {
          const selected = Array.from(event.currentTarget.files ?? []);
          event.currentTarget.value = "";
          if (selected.length) onFiles(selected);
        }} />
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" width="21" height="21" aria-hidden="true">
          {files.length ? <path d="M5 3h10l4 4v14H5z M14 3v6h5 M8 13h8 M8 17h6"/> : <path d="M12 16V4 M6 10l6-6 6 6 M4 15v5h16v-5"/>}
        </svg>
        <span>
          <b>{files.length > 1 ? `${files.length} files selected` : files[0]?.name || (multiple ? "Choose FASTQ files" : "Choose a table")}</b>
          <small>{hint}</small>
        </span>
      </span>
    </label>
  );
}

export function Counter() {
  const [input, setInput] = useState<Inputs>(() => ({ ...exampleFiles(), offset: "0", example: true }));
  const [progress, setProgress] = useState<Progress | null>(null);
  const [report, setReport] = useState<LocalReport | null>(() => exampleReport());
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [notice, setNotice] = useState("");
  const active = useRef<Worker | null>(null);
  const output = useRef<HTMLDivElement>(null);

  function stop() {
    active.current?.terminate();
    active.current = null;
    setProgress(null);
  }

  function edit(next: Inputs) {
    stop();
    setInput(next);
    setError("");
    setNotice("");
    setReport(null);
  }

  function start(next: Inputs, focus = true) {
    edit(next);
    const { library, files, offset } = next;
    if (!library || !files.length) {
      setError("Choose a target table and at least one FASTQ file.");
      return;
    }
    if (!/^\d+$/.test(offset) || Number(offset) > 8190) {
      setError("Enter a whole number from 0 through 8190 for the starting position.");
      return;
    }
    const engineHash = build["public/engine/count.wasm"];
    const job: CountJob = {
      library, files, offset: Number(offset), engineHash,
      engineUrl: new URL(siteAsset(`engine/count.wasm?v=${engineHash.slice(0, 12)}`), location.href).href,
    };
    setProgress({ phase: "Starting local engine", done: 0, total: 0, records: 0 });
    try {
      const worker = new Worker(new URL("./count.worker.ts", import.meta.url), { type: "module" });
      active.current = worker;
      worker.onmessage = ({ data }: MessageEvent<Reply>) => {
        if (active.current !== worker) return;
        if (data.kind === "progress") {
          setProgress(data.progress);
          return;
        }
        stop();
        if (data.kind === "error") setError(data.message);
        else {
          setReport(data.report);
          if (focus) requestAnimationFrame(() => output.current?.focus());
        }
      };
      worker.onerror = () => {
        if (active.current !== worker) return;
        setError("The background worker stopped. Refresh this page or try the command line for a large library.");
        stop();
      };
      worker.postMessage(job);
    } catch {
      stop();
      setError("A local WebAssembly worker could not start. Use a current browser with workers enabled.");
    }
  }

  function example(focus = true) {
    setExpanded(false);
    start({ ...exampleFiles(), offset: "0", example: true }, focus);
  }

  useEffect(() => {
    return () => {
      active.current?.terminate();
      active.current = null;
    };
  }, []);

  function select(files: File[], reads: boolean) {
    if (!files.length) return;
    const base = input.example ? empty : input;
    if (!reads && files.length !== 1) {
      edit({ ...base, library: null });
      setError("Choose one target table for all samples.");
      return;
    }
    edit(reads ? { ...base, files } : { ...base, library: files[0] });
  }

  return (
    <div className={s.workspace}>
      <div>
        <form className={s.setup} onSubmit={event => { event.preventDefault(); start(input); }}>
          <div className={s.formHead}>
            <h2>{input.example ? "Example inputs" : "Your inputs"}</h2>
            {!input.example && (input.library || input.files.length > 0) && (
              <button type="button" className={s.link} onClick={() => edit(empty)}>Clear files</button>
            )}
          </div>
          <div className={s.modeSwitch} role="group" aria-label="Input source">
            <button type="button" aria-pressed={input.example} onClick={() => { if (!input.example) example(); }}>Example</button>
            <button type="button" aria-pressed={!input.example} onClick={() => { if (input.example) edit(empty); }}>Your files</button>
          </div>
          {input.example && <button className={s.mobileToggle} type="button" aria-expanded={expanded} aria-controls="count-inputs"
            onClick={() => setExpanded(!expanded)}>{expanded ? "Hide example files" : "Show example files and settings"} <span aria-hidden="true">{expanded ? "−" : "+"}</span></button>}
          <div className={s.fields} id="count-inputs" data-compact={input.example && !expanded}>
          <FileControl title="Target library" files={input.library ? [input.library] : []} hint="CSV or TSV · ID and sequence" multiple={false} onFiles={files => select(files, false)} />
          <FileControl title="Reads" files={input.files} hint="FASTQ or .gz · One file per sample" multiple onFiles={files => select(files, true)} />
          {input.files.length > 1 && <div className={s.fileList}>{input.files.map((file, i) => <span key={i}>{file.name}</span>)}</div>}
          <label className={s.field}>
            <strong>Start position</strong>
            <span className={s.position}>
              <input aria-label="Start position" type="text" inputMode="numeric" pattern="[0-9]+" maxLength={4} value={input.offset}
                onChange={event => edit({ ...input, offset: event.target.value })} />
              <small>0 starts at the first base. Width comes from the library.</small>
            </span>
          </label>
          {progress ? <button className={s.secondary} type="button" onClick={() => { stop(); setNotice("Count cancelled. No partial table was saved."); }}>Cancel count</button> :
          <button type="submit" className={s.primary}>{input.example ? "Run example" : report ? "Count again" : "Count reads"}</button>}
          {input.example && <details className={s.files}>
            <summary>Download example inputs</summary>
            {[input.library, ...input.files].map(file => file && <button key={file.name} className={s.link} type="button" onClick={() => save(file, file.name)}>{file.name}</button>)}
          </details>}
          </div>
        </form>
        <details className={s.spec}>
          <summary>File format and limits</summary>
          <p>Use an uncompressed UTF-8 table up to 16 MiB with unique IDs. Gene is optional. Include up to 100,000 A, C, G or T sequences, all the same length, from 1 to 32 bases.</p>
          <pre>id{"\t"}sequence{"\t"}gene{"\n"}tag-1{"\t"}ACGTACGT{"\t"}Group_1</pre>
          <p>Select 1 to 12 four-line FASTQ files, up to 8,191 bases per read. Give each sample a distinct filename such as sample_1.fq.gz. Reads are processed in batches. Compressed files require browser gzip support.</p>
        </details>
      </div>
      <div className={s.output} tabIndex={-1} ref={output} aria-label="Count results" role="region">
        <p className={s.sr} role="status">{notice || progress?.phase || (report ? `Count complete for ${report.samples.length} samples and ${report.targets.length} targets.` : "")}</p>
        {report && input.library ? <Results report={report} example={input.example} library={input.library.name} reads={input.files.map(file => file.name)} /> :
          <div className={s.empty}>
            {error ? <div role="alert"><h2>Count stopped</h2><p>{error}</p></div> :
              progress ? <>
                <h2>{progress.phase}</h2>
                <progress aria-label="Input bytes processed" max={progress.total || 1} value={progress.total ? progress.done : undefined} />
                <p>{fmt.format(progress.records)} records checked</p>
              </> : <>
                <h2>{notice ? "Count cancelled" : "Compare three rules"}</h2>
                <p>{notice || "Choose a library and the FASTQ files you want to count. The report will show which targets gain or lose reads."}</p>
                <div className={s.ruleKey}>
                  <b>Exact only</b><span>One identical target.</span>
                  <b>Unique best</b><span>One closest target, at most one difference.</span>
                  <b>Unique in radius</b><span>Only one target within one difference.</span>
                </div>
              </>}
          </div>}
      </div>
    </div>
  );
}
