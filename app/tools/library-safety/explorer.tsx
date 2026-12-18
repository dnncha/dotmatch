"use client";
import { useEffect, useMemo, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { auditLibrary, formatTargetsTsv, LIMITS, parseLibraryWithMeta, type Progress, type SafetyReport, type TargetAudit } from "../../../lib/library-safety";
import styles from "../../research.module.css";

const example = "target_id\tsequence\nsynthetic_a\tACGTACGT\nsynthetic_b\tACGTTCGA\nsynthetic_c\tTGCATGCA";
const PAGE_SIZE = 50;
const LIVE_STATUS_INTERVAL_MS = 2000;
const TABLE_STATUS_DEBOUNCE_MS = 300;
type StatusFilter = "all" | "k0" | "k1" | "substitutions" | "collision_free";
type FocusTarget = "textarea" | "search" | "prevPage" | "nextPage" | "tableRegion";

function formatTableStatus(matchCount: number, totalCount: number, pageIndex: number, totalPages: number): string {
  if (matchCount === 0) {
    return `0 matching targets of ${totalCount.toLocaleString()} checked targets.`;
  }
  const start = pageIndex * PAGE_SIZE + 1;
  const end = Math.min((pageIndex + 1) * PAGE_SIZE, matchCount);
  return `Showing ${start.toLocaleString()}–${end.toLocaleString()} of ${matchCount.toLocaleString()} matching ${matchCount === 1 ? "target" : "targets"} (${totalCount.toLocaleString()} total), page ${pageIndex + 1} of ${totalPages}.`;
}

function hammingDistance(a: string, b: string): number {
  let diff = 0;
  const len = Math.min(a.length, b.length);
  for (let i = 0; i < len; i++) if (a[i] !== b[i]) diff++;
  return diff + Math.abs(a.length - b.length);
}

function matchesStatusFilter(row: TargetAudit, filter: StatusFilter): boolean {
  if (filter === "k0") return row.exact_ambiguous_k0;
  if (filter === "k1") return row.exact_ambiguous_k1;
  if (filter === "substitutions") return row.ambiguous_single_substitutions > 0;
  if (filter === "collision_free") return !row.exact_ambiguous_k1 && row.ambiguous_single_substitutions === 0;
  return true;
}

export function LibraryExplorer() {
  const [text, setText] = useState("");
  const [fileName, setFileName] = useState("");
  const [isDragging, setIsDragging] = useState(false);
  const [report, setReport] = useState<SafetyReport | null>(null);
  const [ignoredColumns, setIgnoredColumns] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [liveStatus, setLiveStatus] = useState("");
  const [tableStatus, setTableStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [page, setPage] = useState(0);
  const generation = useRef(0);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const submitButtonRef = useRef<HTMLButtonElement | null>(null);
  const cancelButtonRef = useRef<HTMLButtonElement | null>(null);
  const clearButtonRef = useRef<HTMLButtonElement | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const tableRegionRef = useRef<HTMLDivElement | null>(null);
  const prevPageButtonRef = useRef<HTMLButtonElement | null>(null);
  const nextPageButtonRef = useRef<HTMLButtonElement | null>(null);
  const shouldRestoreFocusRef = useRef(false);
  const pendingFocusRef = useRef<FocusTarget | null>(null);
  const tableStatusModeRef = useRef<"none" | "immediate" | "debounced">("none");
  const tableStatusTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  function clearTableStatusTimer() {
    if (tableStatusTimerRef.current !== null) {
      clearTimeout(tableStatusTimerRef.current);
      tableStatusTimerRef.current = null;
    }
  }

  useEffect(() => () => {
    generation.current++;
    clearTableStatusTimer();
  }, []);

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
    pendingFocusRef.current = null;
    clearTableStatusTimer();
    tableStatusModeRef.current = "none";
    setText(value);
    setFileName(nextFileName);
    setReport(null);
    setIgnoredColumns([]);
    setError("");
    setStatus("");
    setLiveStatus("");
    setTableStatus("");
    setBusy(false);
    setSearchQuery("");
    setStatusFilter("all");
    setPage(0);
    if (!nextFileName && fileInputRef.current) fileInputRef.current.value = "";
  }

  function clearInput() {
    replaceText("");
    pendingFocusRef.current = "textarea";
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
    pendingFocusRef.current = null;
    clearTableStatusTimer();
    tableStatusModeRef.current = "none";
    setReport(null);
    setIgnoredColumns([]);
    setError("");
    const startMessage = "Checking the complete input…";
    setStatus(startMessage);
    setLiveStatus(startMessage);
    setTableStatus("");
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

  const targetById = useMemo(() => {
    const map = new Map<string, TargetAudit>();
    for (const row of sortedTargets) map.set(row.id, row);
    return map;
  }, [sortedTargets]);

  const categoryCounts = useMemo(() => {
    let k0 = 0, k1 = 0, substitutions = 0, collisionFree = 0;
    for (const row of sortedTargets) {
      if (row.exact_ambiguous_k0) k0++;
      if (row.exact_ambiguous_k1) k1++;
      if (row.ambiguous_single_substitutions > 0) substitutions++;
      if (!row.exact_ambiguous_k1 && row.ambiguous_single_substitutions === 0) collisionFree++;
    }
    return { all: sortedTargets.length, k0, k1, substitutions, collisionFree };
  }, [sortedTargets]);

  const filteredRows = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return sortedTargets.filter(row => {
      if (!matchesStatusFilter(row, statusFilter)) return false;
      if (!query) return true;
      return (
        row.id.toLowerCase().includes(query) ||
        (row.gene ? row.gene.toLowerCase().includes(query) : false) ||
        row.sequence.toLowerCase().includes(query) ||
        row.colliding_partner_ids.some(partnerId => partnerId.toLowerCase().includes(query))
      );
    });
  }, [sortedTargets, searchQuery, statusFilter]);

  const isFiltered = Boolean(searchQuery.trim()) || statusFilter !== "all";

  const filteredWitnesses = useMemo(() => {
    if (!report) return [];
    if (!isFiltered) return report.witnesses;
    if (statusFilter === "collision_free") return [];
    const query = searchQuery.trim().toLowerCase();
    const matchingTargetIds = new Set(filteredRows.map(row => row.id));
    return report.witnesses.filter(witness => {
      if (witness.target_ids.some(id => matchingTargetIds.has(id))) return true;
      if (witness.ids_truncated && filteredRows.some(row => witness.target_ids.some(id => row.colliding_partner_ids.includes(id)))) return true;
      if (query && witness.observation.toLowerCase().includes(query)) {
        if (statusFilter === "all") return true;
        return witness.target_ids.some(id => {
          const target = targetById.get(id);
          return target ? matchesStatusFilter(target, statusFilter) : false;
        });
      }
      return false;
    });
  }, [report, isFiltered, statusFilter, searchQuery, filteredRows, targetById]);

  const totalPages = Math.max(1, Math.ceil(filteredRows.length / PAGE_SIZE));
  const currentPage = Math.min(page, totalPages - 1);
  const pageStart = currentPage * PAGE_SIZE;
  const pageRows = filteredRows.slice(pageStart, pageStart + PAGE_SIZE);

  useEffect(() => {
    const target = pendingFocusRef.current;
    if (!target) return;
    pendingFocusRef.current = null;
    if (target === "textarea") {
      textareaRef.current?.focus();
    } else if (target === "search") {
      searchInputRef.current?.focus();
    } else if (target === "nextPage") {
      if (nextPageButtonRef.current && !nextPageButtonRef.current.disabled) {
        nextPageButtonRef.current.focus();
      } else {
        tableRegionRef.current?.focus();
      }
    } else if (target === "prevPage") {
      if (prevPageButtonRef.current && !prevPageButtonRef.current.disabled) {
        prevPageButtonRef.current.focus();
      } else {
        tableRegionRef.current?.focus();
      }
    } else if (target === "tableRegion") {
      tableRegionRef.current?.focus();
    }
  }, [text, searchQuery, statusFilter, currentPage, totalPages, report]);

  useEffect(() => {
    clearTableStatusTimer();
    const mode = tableStatusModeRef.current;
    if (!report || mode === "none") return;
    tableStatusModeRef.current = "none";
    const nextMessage = formatTableStatus(filteredRows.length, report.target_count, currentPage, totalPages);
    if (mode === "immediate") {
      setTableStatus(nextMessage);
      return;
    }
    tableStatusTimerRef.current = setTimeout(() => {
      tableStatusTimerRef.current = null;
      setTableStatus(nextMessage);
    }, TABLE_STATUS_DEBOUNCE_MS);
    return clearTableStatusTimer;
  }, [report, filteredRows.length, currentPage, totalPages, searchQuery, statusFilter]);

  function focusPartner(partnerId: string) {
    tableStatusModeRef.current = "immediate";
    setSearchQuery(partnerId);
    setStatusFilter("all");
    setPage(0);
  }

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
    pendingFocusRef.current = "search";
    tableStatusModeRef.current = "immediate";
    setSearchQuery("");
    setStatusFilter("all");
    setPage(0);
  }

  function goToPreviousPage() {
    const nextPage = Math.max(0, currentPage - 1);
    if (nextPage === 0) {
      pendingFocusRef.current = totalPages > 1 ? "nextPage" : "tableRegion";
    }
    tableStatusModeRef.current = "immediate";
    setPage(nextPage);
  }

  function goToNextPage() {
    const nextPage = Math.min(totalPages - 1, currentPage + 1);
    if (nextPage >= totalPages - 1) {
      pendingFocusRef.current = totalPages > 1 ? "prevPage" : "tableRegion";
    }
    tableStatusModeRef.current = "immediate";
    setPage(nextPage);
  }

  return <section className={styles.section} aria-labelledby="checker-title">
    <h2 id="checker-title">Check your target library</h2>
    <form className={styles.form} onSubmit={event => { event.preventDefault(); void run(); }} onDragOver={onDragOver} onDragLeave={onDragLeave} onDrop={onDrop}>
      <div className={`${styles.dropzone}${isDragging ? ` ${styles.dropzoneActive}` : ""}`}>
        <div className={styles.dropzoneCopy}>
          <strong>Drop a local CSV, TSV, or TXT file here</strong>
          <span>{fileName ? `Loaded locally: ${fileName} (no network upload).` : "Reads file text directly in your browser with zero network uploads."}</span>
        </div>
        <input ref={fileInputRef} id="library-file" type="file" accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values,text/plain" className={styles.fileInput} onChange={onFileChange} tabIndex={-1} aria-hidden="true" disabled={busy} />
        <button type="button" className={styles.secondary} onClick={() => fileInputRef.current?.click()} disabled={busy}>Choose local file</button>
      </div>
      <label htmlFor="library-input">Target sequences</label>
      <textarea ref={textareaRef} id="library-input" className={styles.input} value={text} onChange={event => replaceText(event.target.value)} placeholder={example} spellCheck={false} autoCapitalize="off" autoCorrect="off" aria-describedby={error ? "library-help library-error" : "library-help"} aria-invalid={Boolean(error)} />
      <p id="library-help" className={styles.help}>Choose or drop a .csv, .tsv, or .txt file, or paste one sequence per line, a 2- or 3-column TSV/CSV (target_id, sequence, optional gene), or a quoted CSV/TSV with CLI headers (such as target_id, sgRNA, sequence, guide_seq, and gene in any column order; # comments and extra annotation columns are ignored). Use 8–32 A/C/G/T bases, equal length, at most 2,000 targets. This tool makes no sequence-upload or storage requests.</p>
      <div className={styles.actions}><button ref={submitButtonRef} type="submit" className={styles.primary} disabled={busy}>{busy ? "Checking library…" : "Check complete library"}</button><button type="button" className={styles.secondary} onClick={() => replaceText(example)}>Load synthetic example</button>{busy ? <button ref={cancelButtonRef} type="button" className={styles.secondary} onClick={cancel}>Cancel</button> : <button ref={clearButtonRef} type="button" className={styles.secondary} onClick={clearInput} disabled={!text}>Clear</button>}</div>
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
          <input ref={searchInputRef} type="search" className={styles.textInput} value={searchQuery} onChange={event => { tableStatusModeRef.current = "debounced"; setSearchQuery(event.target.value); setPage(0); }} placeholder={hasGenes ? "Target ID, partner ID, gene, or sequence" : "Target ID, partner ID, or sequence"} autoComplete="off" spellCheck={false} />
        </label>
        <label className={styles.fieldFilter}>Ambiguity filter
          <select className={styles.selectInput} value={statusFilter} onChange={event => { tableStatusModeRef.current = "immediate"; setStatusFilter(event.target.value as StatusFilter); setPage(0); }}>
            <option value="all">All targets ({categoryCounts.all.toLocaleString()})</option>
            <option value="k0">Ambiguous at k=0 ({categoryCounts.k0.toLocaleString()})</option>
            <option value="k1">Ambiguous at k=1 ({categoryCounts.k1.toLocaleString()})</option>
            <option value="substitutions">Ambiguous substitutions ({categoryCounts.substitutions.toLocaleString()})</option>
            <option value="collision_free">Collision-free ({categoryCounts.collisionFree.toLocaleString()})</option>
          </select>
        </label>
        <button type="button" className={styles.secondary} onClick={resetFilters} disabled={!searchQuery && statusFilter === "all"}>Reset filters</button>
      </div>
      <p className={styles.srOnly} role="status" aria-live="polite" aria-atomic="true">{tableStatus}</p>
      <div ref={tableRegionRef} className={styles.scroll} tabIndex={0} role="region" aria-label="Per-target collision audit"><table className={styles.table}><caption>{filteredRows.length === 0 ? `0 matching targets of ${report.target_count.toLocaleString()} checked targets` : `Showing ${(pageStart + 1).toLocaleString()}–${Math.min(pageStart + PAGE_SIZE, filteredRows.length).toLocaleString()} of ${filteredRows.length.toLocaleString()} matching targets (${report.target_count.toLocaleString()} total), ordered by ambiguity`}</caption><thead><tr><th scope="col">Target</th>{hasGenes && <th scope="col">Gene</th>}<th scope="col">Sequence</th><th scope="col">Exact read ambiguous at k=0</th><th scope="col">Exact read ambiguous at k=1</th><th scope="col">Ambiguous single substitutions</th><th scope="col">Colliding partners</th></tr></thead><tbody>{pageRows.length === 0 ? <tr><td colSpan={hasGenes ? 7 : 6} className={styles.emptyRow}>No targets match the current search and filter. Choose All targets or reset filters.</td></tr> : pageRows.map(row => <tr key={row.id}><th scope="row">{row.id}</th>{hasGenes && <td>{row.gene || "—"}</td>}<td><code>{row.sequence}</code></td><td>{row.exact_ambiguous_k0 ? "Yes" : "No"}</td><td>{row.exact_ambiguous_k1 ? "Yes" : "No"}</td><td>{row.ambiguous_single_substitutions} of {row.possible_single_substitutions}</td><td>{row.colliding_partner_count === 0 ? "—" : <div className={styles.partnerList}>{row.colliding_partner_ids.map(partnerId => { const partner = targetById.get(partnerId); const dist = partner ? hammingDistance(row.sequence, partner.sequence) : row.min_collision_distance; const badgeClass = dist === 0 ? styles.distanceZero : dist === 1 ? styles.distanceOne : styles.distanceTwo; return <button key={partnerId} type="button" className={styles.partnerChip} onClick={() => focusPartner(partnerId)} title={`Filter table to ${partnerId} and its colliding partners`}><span>{partnerId}</span>{dist !== null && <span className={`${styles.distanceBadge} ${badgeClass}`}>d={dist}</span>}</button>; })}{row.partners_truncated && <span className={styles.partnerOverflow}>+{(row.colliding_partner_count - row.colliding_partner_ids.length).toLocaleString()} more ({row.colliding_partner_count.toLocaleString()} total)</span>}</div>}</td></tr>)}</tbody></table></div>
      {filteredRows.length > 0 && <div className={styles.pagination}><p className={styles.pageInfo}>Page {currentPage + 1} of {totalPages} · {filteredRows.length.toLocaleString()} matching {filteredRows.length === 1 ? "target" : "targets"}</p><div className={styles.pageButtons}><button ref={prevPageButtonRef} type="button" className={styles.secondary} onClick={goToPreviousPage} disabled={currentPage === 0}>Previous</button><button ref={nextPageButtonRef} type="button" className={styles.secondary} onClick={goToNextPage} disabled={currentPage + 1 >= totalPages}>Next</button></div></div>}
      {report.witnesses.length > 0 && <details className={styles.detail}><summary>{isFiltered ? `Inspect ambiguous observation examples (${filteredWitnesses.length} of ${report.witnesses.length} matching current filter)` : `Inspect ambiguous observation examples (${report.witnesses.length})`}</summary><p>Each sequence below fits multiple target IDs under the stated radius rule. Up to 12 diversified observation examples (covering distinct colliding target sets before filling remaining slots) and 8 IDs per example are displayed; totals and per-target results are calculated over the complete input.</p><div className={styles.scroll} tabIndex={0} role="region" aria-label="Ambiguous observations"><table className={styles.table}><thead><tr><th scope="col">Observed sequence</th><th scope="col">Candidate targets</th><th scope="col">Target IDs</th></tr></thead><tbody>{filteredWitnesses.length === 0 ? <tr><td colSpan={3} className={styles.emptyRow}>No witness examples match the current search and filter.</td></tr> : filteredWitnesses.map(witness => <tr key={witness.observation}><td><code>{witness.observation}</code></td><td>{witness.candidate_count}</td><td>{witness.target_ids.join(", ")}{witness.ids_truncated ? " …" : ""}</td></tr>)}</tbody></table></div>{report.witnesses_truncated && <p>Examples are truncated; the aggregate audit is not.</p>}</details>}
    </div>}
  </section>;
}
