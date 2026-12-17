"use client";
import { useEffect, useMemo, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { auditLibrary, formatTargetsTsv, LIMITS, parseLibraryWithMeta, type Progress, type SafetyReport } from "../../../lib/library-safety";
import styles from "../../research.module.css";

const example = "target_id\tsequence\nsynthetic_a\tACGTACGT\nsynthetic_b\tACGTTCGA\nsynthetic_c\tTGCATGCA";
const PAGE_SIZE = 50;
const LIVE_STATUS_INTERVAL_MS = 2000;
type StatusFilter = "all" | "k0" | "k1" | "substitutions" | "collision_free";

export function LibraryExplorer() {
  const [text, setText] = useState("");
  const [fileName, setFileName] = useState("");
  const [isDragging, setIsDragging] = useState(false);
  const [report, setReport] = useState<SafetyReport | null>(null);
  const [ignoredColumns, setIgnoredColumns] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [liveStatus, setLiveStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [page, setPage] = useState(0);
  const generation = useRef(0);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const submitButtonRef = useRef<HTMLButtonElement | null>(null);
  const cancelButtonRef = useRef<HTMLButtonElement | null>(null);
  const clearButtonRef = useRef<HTMLButtonElement | null>(null);
  const shouldRestoreFocusRef = useRef(false);

  useEffect(() => () => { generation.current++; }, []);

  useEffect(() => {
    if (busy) {
      cancelButtonRef.current?.focus();
      return;
    }
    if (shouldRestoreFocusRef.current) {
      shouldRestoreFocusRef.current = false;
      if (submitButtonRef.current && !submitButtonRef.current.disabled) {
        submitButtonRef.current.focus();
      } else if (clearButtonRef.current && !clearButtonRef.current.disabled) {
        clearButtonRef.current.focus();
      }
    }
  }, [busy]);

  function replaceText(value: string, nextFileName = "") {
    generation.current++;
    shouldRestoreFocusRef.current = false;
    setText(value);
    setFileName(nextFileName);
    setReport(null);
    setIgnoredColumns([]);
    setError("");
    setStatus("");
    setLiveStatus("");
    setBusy(false);
    setSearchQuery("");
    setStatusFilter("all");
    setPage(0);
    if (!nextFileName && fileInputRef.current) fileInputRef.current.value = "";
  }

  function cancel() {
    generation.current++;
    shouldRestoreFocusRef.current = true;
    setBusy(false);
    const canceledMessage = "Audit canceled. No partial result is presented.";
    setStatus(canceledMessage);
    setLiveStatus(canceledMessage);
  }

  async function run(inputText = text, inputFileName = fileName) {
    const id = ++generation.current;
    shouldRestoreFocusRef.current = true;
    setReport(null);
    setIgnoredColumns([]);
    setError("");
    const startMessage = "Checking the complete input…";
    setStatus(startMessage);
    setLiveStatus(startMessage);
    setBusy(true);
    let lastAnnouncedAt = Date.now();
    let lastPhase: Progress["phase"] | null = null;
    try {
      const parsed = parseLibraryWithMeta(inputText, inputFileName ? { filename: inputFileName } : undefined);
      const iterator = auditLibrary(parsed.targets);
      for (;;) {
        if (generation.current !== id) {
          iterator.return(undefined as never);
          return;
        }
        const next = iterator.next();
        if (next.done) {
          setReport(next.value);
          setIgnoredColumns(parsed.ignoredColumns);
          setSearchQuery("");
          setStatusFilter("all");
          setPage(0);
          const completeMessage = `Complete: all ${next.value.target_count.toLocaleString()} targets checked.`;
          setStatus(completeMessage);
          setLiveStatus(completeMessage);
          break;
        }
        const progressMessage = `${next.value.phase === "indexing" ? "Enumerating target neighborhoods" : "Reviewing observations"}: ${next.value.completed.toLocaleString()} / ${next.value.total.toLocaleString()}`;
        setStatus(progressMessage);
        const now = Date.now();
        const phaseChanged = lastPhase !== null && next.value.phase !== lastPhase;
        if (phaseChanged || now - lastAnnouncedAt >= LIVE_STATUS_INTERVAL_MS) {
          setLiveStatus(progressMessage);
          lastAnnouncedAt = now;
        }
        lastPhase = next.value.phase;
        await new Promise<void>(resolve => setTimeout(resolve, 0));
      }
    } catch (cause) {
      if (generation.current === id) {
        setError(cause instanceof Error ? cause.message : "The audit could not complete. No partial result is presented.");
        setStatus("");
        setLiveStatus("Audit stopped due to an error.");
      }
    } finally {
      if (generation.current === id) setBusy(false);
    }
  }

  async function loadLocalFile(file: File | null | undefined) {
    if (!file) return;
    if (file.name.toLowerCase().endsWith(".gz")) {
      replaceText("");
      setError("Gzipped files (.gz) are not supported in the browser checker. Decompress the file locally or run dotmatch audit.");
      return;
    }
    if (file.size > LIMITS.characters * 4) {
      replaceText("");
      setError(`File "${file.name}" is too large for this browser audit (limit ${LIMITS.targets.toLocaleString()} targets / ${LIMITS.characters.toLocaleString()} characters). Use dotmatch audit for larger libraries.`);
      return;
    }
    try {
      const content = await file.text();
      replaceText(content, file.name);
      void run(content, file.name);
    } catch {
      replaceText("");
      setError(`Could not read "${file.name}" locally. Try another .csv, .tsv, or .txt file.`);
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    void loadLocalFile(event.target.files?.[0]);
  }

  function onDragOver(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    if (!isDragging) setIsDragging(true);
  }

  function onDragLeave(event: DragEvent<HTMLElement>) {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIsDragging(false);
  }

  function onDrop(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    setIsDragging(false);
    void loadLocalFile(event.dataTransfer.files?.[0]);
  }

  function downloadJson() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2) + "\n"], { type: "application/json" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "dotmatch-library-audit.json";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const sortedTargets = useMemo(() => {
    if (!report) return [];
    return [...report.targets].sort(
      (a, b) =>
        Number(b.exact_ambiguous_k1) - Number(a.exact_ambiguous_k1) ||
        b.ambiguous_single_substitutions - a.ambiguous_single_substitutions ||
        (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)
    );
  }, [report]);

  const hasGenes = useMemo(() => sortedTargets.some(row => Boolean(row.gene)), [sortedTargets]);

  const filteredRows = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return sortedTargets.filter(row => {
      if (statusFilter === "k0" && !row.exact_ambiguous_k0) return false;
      if (statusFilter === "k1" && !row.exact_ambiguous_k1) return false;
      if (statusFilter === "substitutions" && row.ambiguous_single_substitutions === 0) return false;
      if (statusFilter === "collision_free" && (row.exact_ambiguous_k1 || row.ambiguous_single_substitutions > 0)) return false;
      if (!query) return true;
      return (
        row.id.toLowerCase().includes(query) ||
        (row.gene ? row.gene.toLowerCase().includes(query) : false) ||
        row.sequence.toLowerCase().includes(query)
      );
    });
  }, [sortedTargets, searchQuery, statusFilter]);

  const totalPages = Math.max(1, Math.ceil(filteredRows.length / PAGE_SIZE));
  const currentPage = Math.min(page, totalPages - 1);
  const pageStart = currentPage * PAGE_SIZE;
  const pageRows = filteredRows.slice(pageStart, pageStart + PAGE_SIZE);

  function downloadFilteredTsv() {
    if (!filteredRows.length) return;
    const tsv = formatTargetsTsv(filteredRows);
    const url = URL.createObjectURL(new Blob([tsv], { type: "text/tab-separated-values;charset=utf-8" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "dotmatch-library-audit-filtered.tsv";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function resetFilters() {
    setSearchQuery("");
    setStatusFilter("all");
    setPage(0);
  }

  return <section className={styles.section} aria-labelledby="checker-title">
    <h2 id="checker-title">Check your target library</h2>
    <form className={styles.form} onSubmit={event => { event.preventDefault(); void run(); }} onDragOver={onDragOver} onDragLeave={onDragLeave} onDrop={onDrop}>
      <div className={`${styles.dropzone}${isDragging ? ` ${styles.dropzoneActive}` : ""}`}>
        <div className={styles.dropzoneCopy}>
          <strong>Drop a local CSV, TSV, or TXT file here</strong>
          <span>{fileName ? `Loaded locally: ${fileName} (no network upload).` : "Reads file text directly in your browser with zero network uploads."}</span>
        </div>
        <input ref={fileInputRef} id="library-file" type="file" accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values,text/plain" className={styles.fileInput} onChange={onFileChange} aria-label="Upload local CSV, TSV, or TXT library file" />
        <button type="button" className={styles.secondary} onClick={() => fileInputRef.current?.click()} disabled={busy}>Choose local file</button>
      </div>
      <label htmlFor="library-input">Target sequences</label>
      <textarea id="library-input" className={styles.input} value={text} onChange={event => replaceText(event.target.value)} placeholder={example} spellCheck={false} autoCapitalize="off" autoCorrect="off" aria-describedby={error ? "library-help library-error" : "library-help"} aria-invalid={Boolean(error)} />
      <p id="library-help" className={styles.help}>Upload or drop a .csv, .tsv, or .txt file, or paste one sequence per line, a 2- or 3-column TSV/CSV (target_id, sequence, optional gene), or a quoted CSV/TSV with CLI headers (such as target_id, sgRNA, sequence, guide_seq, and gene in any column order; # comments and extra annotation columns are ignored). Use 8–32 A/C/G/T bases, equal length, at most 2,000 targets. This tool makes no sequence-upload or storage requests.</p>
      <div className={styles.actions}><button ref={submitButtonRef} type="submit" className={styles.primary} disabled={busy}>{busy ? "Checking library…" : "Check complete library"}</button><button type="button" className={styles.secondary} onClick={() => replaceText(example)}>Load synthetic example</button>{busy ? <button ref={cancelButtonRef} type="button" className={styles.secondary} onClick={cancel}>Cancel</button> : <button ref={clearButtonRef} type="button" className={styles.secondary} onClick={() => replaceText("")} disabled={!text}>Clear</button>}</div>
      {error && <p id="library-error" role="alert" className={styles.error}>{error}</p>}
      <p className={styles.status} aria-hidden="true">{status}</p>
      <p className={styles.srOnly} role="status" aria-live="polite" aria-atomic="true">{liveStatus}</p>
    </form>
    {report && <div aria-labelledby="result-title"><h2 id="result-title">Library geometry, not an error-rate estimate.</h2>
      <dl className={styles.stats}><div className={styles.stat}><dt>Targets checked</dt><dd>{report.target_count.toLocaleString()}</dd></div><div className={styles.stat}><dt>Targets with ambiguous exact reads at radius one</dt><dd>{report.targets_with_ambiguous_exact_reads.toLocaleString()}</dd></div><div className={styles.stat}><dt>Distinct ambiguous observations</dt><dd>{report.ambiguous_observations.toLocaleString()}</dd></div></dl>
      <p className={styles.readout}>{report.ambiguous_observations > 0 ? "Some target neighborhoods overlap. Review the affected IDs and matching policy before enabling mismatch correction." : "No overlapping radius-one neighborhoods were found in the supplied library. This checks library geometry only; it does not establish biological accuracy or cover errors outside this model."}</p>
      <p className={styles.help}>Hamming radius 1 · supplied orientation · radius ambiguity policy · {report.sequence_length} bases · {report.distinct_observations.toLocaleString()} distinct exact or one-substitution observations.</p>
      {ignoredColumns.length > 0 && <p className={styles.caption}>Ignored {ignoredColumns.length} extra annotation {ignoredColumns.length === 1 ? "column" : "columns"}: {ignoredColumns.join(", ")}.</p>}
      <div className={styles.actions}><button type="button" className={styles.secondary} onClick={downloadJson}>Save complete JSON report</button><button type="button" className={styles.secondary} onClick={downloadFilteredTsv} disabled={filteredRows.length === 0}>Export filtered TSV</button></div><p className={styles.caption}>The reports include your target IDs and sequences. Review them before sharing. No sequences are sent to DotMatch by this tool.</p>
      <div className={styles.toolbar}>
        <label className={styles.fieldSearch}>Search targets
          <input type="search" className={styles.textInput} value={searchQuery} onChange={event => { setSearchQuery(event.target.value); setPage(0); }} placeholder={hasGenes ? "Target ID, gene, or sequence" : "Target ID or sequence"} autoComplete="off" spellCheck={false} />
        </label>
        <label className={styles.fieldFilter}>Ambiguity filter
          <select className={styles.selectInput} value={statusFilter} onChange={event => { setStatusFilter(event.target.value as StatusFilter); setPage(0); }}>
            <option value="all">All targets ({report.target_count.toLocaleString()})</option>
            <option value="k0">Ambiguous at k=0</option>
            <option value="k1">Ambiguous at k=1</option>
            <option value="substitutions">Ambiguous substitutions</option>
            <option value="collision_free">Collision-free</option>
          </select>
        </label>
        <button type="button" className={styles.secondary} onClick={resetFilters} disabled={!searchQuery && statusFilter === "all"}>Reset filters</button>
      </div>
      <div className={styles.scroll} tabIndex={0} role="region" aria-label="Per-target collision audit"><table className={styles.table}><caption>{filteredRows.length === 0 ? `0 matching targets of ${report.target_count.toLocaleString()} checked targets` : `Showing ${(pageStart + 1).toLocaleString()}–${Math.min(pageStart + PAGE_SIZE, filteredRows.length).toLocaleString()} of ${filteredRows.length.toLocaleString()} matching targets (${report.target_count.toLocaleString()} total), ordered by ambiguity`}</caption><thead><tr><th scope="col">Target</th>{hasGenes && <th scope="col">Gene</th>}<th scope="col">Sequence</th><th scope="col">Exact read ambiguous at k=0</th><th scope="col">Exact read ambiguous at k=1</th><th scope="col">Ambiguous single substitutions</th></tr></thead><tbody>{pageRows.length === 0 ? <tr><td colSpan={hasGenes ? 6 : 5} className={styles.emptyRow}>No targets match the current search and filter. Choose All targets or reset filters.</td></tr> : pageRows.map(row => <tr key={row.id}><th scope="row">{row.id}</th>{hasGenes && <td>{row.gene || "—"}</td>}<td><code>{row.sequence}</code></td><td>{row.exact_ambiguous_k0 ? "Yes" : "No"}</td><td>{row.exact_ambiguous_k1 ? "Yes" : "No"}</td><td>{row.ambiguous_single_substitutions} of {row.possible_single_substitutions}</td></tr>)}</tbody></table></div>
      {filteredRows.length > 0 && <div className={styles.pagination}><p className={styles.pageInfo}>Page {currentPage + 1} of {totalPages} · {filteredRows.length.toLocaleString()} matching {filteredRows.length === 1 ? "target" : "targets"}</p><div className={styles.pageButtons}><button type="button" className={styles.secondary} onClick={() => setPage(p => Math.max(0, p - 1))} disabled={currentPage === 0}>Previous</button><button type="button" className={styles.secondary} onClick={() => setPage(p => Math.min(totalPages - 1, p + 1))} disabled={currentPage + 1 >= totalPages}>Next</button></div></div>}
      {report.witnesses.length > 0 && <details className={styles.detail}><summary>Inspect ambiguous observation examples</summary><p>Each sequence below fits multiple target IDs under the stated radius rule. Up to 12 observation examples and 8 IDs per example are displayed; totals and per-target results are calculated over the complete input.</p><div className={styles.scroll} tabIndex={0} role="region" aria-label="Ambiguous observations"><table className={styles.table}><thead><tr><th scope="col">Observed sequence</th><th scope="col">Candidate targets</th><th scope="col">Target IDs</th></tr></thead><tbody>{report.witnesses.map(witness => <tr key={witness.observation}><td><code>{witness.observation}</code></td><td>{witness.candidate_count}</td><td>{witness.target_ids.join(", ")}{witness.ids_truncated ? " …" : ""}</td></tr>)}</tbody></table></div>{report.witnesses_truncated && <p>Examples are truncated; the aggregate audit is not.</p>}</details>}
    </div>}
  </section>;
}
