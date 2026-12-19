export const LIMITS = Object.freeze({ targets: 2000, minLength: 8, maxLength: 32, characters: 400000 });
export const PARTNER_LIMIT = 16;
const WITNESS_LIMIT = 12;
const WITNESS_ID_LIMIT = 8;
export const ID_COLUMNS = Object.freeze(["target_id", "guide_id", "barcode_id", "id", "name", "sgrna", "guide", "sgrnaid", "sgrna_id"] as const);
export const SEQ_COLUMNS = Object.freeze(["target_seq", "guide_seq", "barcode_seq", "sequence", "seq", "grna.sequence", "bases", "sgrna.sequence", "sgrna_sequence", "sgrna_seq", "guide_sequence", "guidesequence"] as const);
export const GENE_COLUMNS = Object.freeze(["gene", "gene_id", "gene_symbol", "gene.symbol", "target_gene"] as const);
const ID_COLUMN_SET = new Set<string>(ID_COLUMNS);
const SEQ_COLUMN_SET = new Set<string>(SEQ_COLUMNS);
const GENE_COLUMN_SET = new Set<string>(GENE_COLUMNS);
export type Target = { id: string; sequence: string; gene?: string };
export const COUNT_LIMITS = Object.freeze({ targets: 100000, minLength: 1, maxLength: 32, characters: 16 * 1024 * 1024 });
export type ParseOptions = { filename?: string; mode?: "count" };
export type ParsedLibrary = { targets: Target[]; ignoredColumns: string[]; delimiter: "," | "\t" };
export type Progress = { phase: "indexing" | "reviewing"; completed: number; total: number };
export type TargetAudit = Target & {
  exact_ambiguous_k0: boolean;
  exact_ambiguous_k1: boolean;
  ambiguous_single_substitutions: number;
  possible_single_substitutions: number;
  colliding_partner_ids: string[];
  colliding_partner_count: number;
  min_collision_distance: 0 | 1 | 2 | null;
  partners_truncated: boolean;
};
export type SafetyReport = {
  schema_version: "dotmatch.library-safety.v1"; algorithm_version: "1.0.0"; evidence_level: "exact_combinatorial_audit";
  metric: "hamming"; radius: 1; ambiguity_policy: "radius"; orientation: "as_supplied";
  target_count: number; sequence_length: number; distinct_observations: number; ambiguous_observations: number;
  targets_with_ambiguous_exact_reads: number; targets_with_ambiguous_substitutions: number; targets: TargetAudit[];
  witnesses: { observation: string; candidate_count: number; target_ids: string[]; ids_truncated: boolean }[];
  witnesses_truncated: boolean; limitations: string[];
};
function validatedTargets(input: readonly Target[], lineNumbers?: readonly number[], limits: typeof LIMITS | typeof COUNT_LIMITS = LIMITS): Target[] {
  if (!input.length) throw new Error("Add at least one target sequence.");
  if (limits === COUNT_LIMITS && input.length > limits.targets) throw new Error("Use dotmatch count on the command line for more than 100,000 targets.");
  if (input.length > limits.targets) throw new Error(`This browser audit accepts at most ${LIMITS.targets.toLocaleString("en-US")} targets. Use dotmatch audit for a larger library; do not sample it to claim library-wide safety.`);
  const ids = new Set<string>();
  const length = input[0].sequence.length;
  const targets = input.map(({ id, sequence, gene }, index) => {
    const line = lineNumbers?.[index];
    const location = line !== undefined ? `Line ${line}` : `Target ${index + 1}`;
    const label = line !== undefined ? `Line ${line} (${id})` : id;
    if (!id || id.length > 120 || !/^[\x20-\x7e]+$/.test(id)) {
      const detail = id ? ` (${JSON.stringify(id.slice(0, 40))})` : "";
      throw new Error(`${location}${detail}: target IDs must contain 1–120 printable ASCII characters.`);
    }
    if (ids.has(id)) throw new Error(`${line !== undefined ? `Line ${line}: ` : ""}Duplicate target ID: ${id}. Give each row a distinct ID; duplicate sequences may remain for review.`);
    ids.add(id);
    if (!/^[ACGT]+$/.test(sequence)) throw new Error(`${label}: use A, C, G and T only. N and other ambiguity codes are not silently discarded.`);
    if (sequence.length < limits.minLength || sequence.length > limits.maxLength) throw new Error(`${label}: sequence is ${sequence.length} bases; sequences must be ${limits.minLength}–${limits.maxLength} bases long.`);
    if (sequence.length !== length) throw new Error(`${label}: sequence length is ${sequence.length}, expected ${length}. All sequences must have the same length for this Hamming audit. Use the native workflow for other matching rules.`);
    if (gene !== undefined && gene.length > 0) {
      if (gene.length > 120 || /[\x00-\x1f\x7f]/.test(gene)) throw new Error(`${label}: gene labels must contain at most 120 characters without control characters.`);
      return { id, sequence, gene };
    }
    return { id, sequence };
  });
  if (limits === COUNT_LIMITS) return targets;
  return targets.sort((a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
}
function detectDelimiter(text: string, filename?: string): "," | "\t" {
  if (filename && filename.toLowerCase().endsWith(".csv")) return ",";
  const firstLine = text.split(/\r\n|\n|\r/).find(line => {
    const trimmed = line.replace(/^[ \t]+/, "");
    return trimmed.length > 0 && !trimmed.startsWith("#");
  }) ?? "";
  return firstLine.includes(",") && !firstLine.includes("\t") ? "," : "\t";
}
function parseDelimitedRecords(text: string, delimiter: "," | "\t"): { rowNumber: number; cells: string[] }[] {
  const rows: { rowNumber: number; cells: string[] }[] = [];
  let row: string[] = [];
  let value = "";
  let quoted = false;
  let closed = false;
  let atStart = true;
  let lineNumber = 1;
  let recordStartLine = 1;
  for (let i = 0; i < text.length; i++) {
    if (atStart && row.length === 0 && !quoted && !closed && value === "") {
      let j = i;
      while (j < text.length && (text[j] === " " || (delimiter !== "\t" && text[j] === "\t"))) j++;
      if (j < text.length && text[j] === "#") {
        while (j < text.length && text[j] !== "\n" && text[j] !== "\r") j++;
        if (j < text.length && text[j] === "\r" && text[j + 1] === "\n") j++;
        i = j;
        lineNumber++;
        recordStartLine = lineNumber;
        continue;
      }
    }
    const ch = text[i];
    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          value += '"';
          i++;
        } else {
          quoted = false;
          closed = true;
        }
      } else if (ch === "\r") {
        if (text[i + 1] === "\n") {
          value += "\r\n";
          i++;
        } else {
          value += "\r";
        }
        lineNumber++;
      } else if (ch === "\n") {
        value += "\n";
        lineNumber++;
      } else {
        value += ch;
      }
    } else if (ch === '"' && atStart) {
      quoted = true;
      atStart = false;
    } else if (ch === delimiter) {
      row.push(value.trim());
      value = "";
      closed = false;
      atStart = true;
    } else if (ch === "\r" || ch === "\n") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(value.trim());
      if (row.some(cell => cell.length > 0)) rows.push({ rowNumber: recordStartLine, cells: row });
      row = [];
      value = "";
      closed = false;
      atStart = true;
      lineNumber++;
      recordStartLine = lineNumber;
    } else if (closed || ch === '"') {
      throw new Error(`Line ${recordStartLine}: malformed quoted field. Ensure quotes surround the entire field and escape internal quotes as "".`);
    } else {
      value += ch;
      atStart = false;
    }
  }
  if (quoted) throw new Error(`Line ${recordStartLine}: unclosed quoted field. Check that every opening double quote has a matching closing quote.`);
  if (value !== "" || closed || row.length > 0) {
    row.push(value.trim());
    if (row.some(cell => cell.length > 0)) rows.push({ rowNumber: recordStartLine, cells: row });
  }
  return rows;
}
export function parseLibraryWithMeta(text: string, options?: ParseOptions): ParsedLibrary {
  const limits = options?.mode === "count" ? COUNT_LIMITS : LIMITS;
  if (limits === COUNT_LIMITS && text.length > limits.characters) throw new Error("Use dotmatch count on the command line for libraries over 16 MiB.");
  if (text.length > limits.characters) throw new Error(`Input exceeds the ${LIMITS.characters.toLocaleString("en-US")}-character browser audit limit. Use dotmatch audit for larger libraries.`);
  const stripped = text.replace(/^\uFEFF/, "");
  const delimiter = detectDelimiter(stripped, options?.filename);
  const records = parseDelimitedRecords(stripped, delimiter);
  if (!records.length) throw new Error("Paste a library, choose a local CSV, TSV, or TXT file, or load the synthetic example.");
  const width = records[0].cells.length;
  for (const record of records) {
    if (record.cells.length !== width) throw new Error(`Line ${record.rowNumber}: expected ${width} columns to match the first row, but found ${record.cells.length}.`);
  }
  const headerLine = records[0].rowNumber;
  const firstCells = records[0].cells;
  const header = firstCells.map(cell => cell.toLowerCase());
  const sequenceOnlyHeader = header.length === 1 && SEQ_COLUMN_SET.has(header[0]);
  const hasId = header.some(c => ID_COLUMN_SET.has(c));
  const hasSeq = header.some(c => SEQ_COLUMN_SET.has(c));
  const named = sequenceOnlyHeader || (hasId && hasSeq);
  if (!named && (hasId || hasSeq)) {
    const matched = hasId
      ? firstCells.filter((_, i) => ID_COLUMN_SET.has(header[i]))
      : firstCells.filter((_, i) => SEQ_COLUMN_SET.has(header[i]));
    const foundRole = hasId ? "ID" : "sequence";
    const missingRole = hasId ? "sequence" : "ID";
    const missingArticle = hasId ? "a" : "an";
    throw new Error(`Line ${headerLine}: header matches ${foundRole} ${matched.length === 1 ? "column" : "columns"} (${matched.join(", ")}), but is missing ${missingArticle} ${missingRole} column. Add ${missingArticle} ${missingRole} column header.`);
  }
  let idCol = 0, seqCol = 1, geneCol = -1;
  let sequenceOnly = false;
  const ignoredColumns: string[] = [];
  let startIndex = 0;
  if (named) {
    const idCols = firstCells.filter((_, i) => ID_COLUMN_SET.has(header[i]));
    const seqCols = firstCells.filter((_, i) => SEQ_COLUMN_SET.has(header[i]));
    const geneCols = firstCells.filter((_, i) => GENE_COLUMN_SET.has(header[i]));
    const ambiguousRoles: string[] = [];
    if (idCols.length > 1) ambiguousRoles.push(`ID (${idCols.join(", ")})`);
    if (seqCols.length > 1) ambiguousRoles.push(`sequence (${seqCols.join(", ")})`);
    if (geneCols.length > 1) ambiguousRoles.push(`gene (${geneCols.join(", ")})`);
    if (ambiguousRoles.length > 0) {
      throw new Error(`Line ${headerLine}: header contains multiple ${ambiguousRoles.join("; ")} columns. Use unambiguous column names.`);
    }
    const seen = new Set<string>();
    const duplicateNames: string[] = [];
    const duplicateKeys = new Set<string>();
    const emptyPositions: number[] = [];
    for (let i = 0; i < header.length; i++) {
      const key = header[i];
      if (!key) {
        emptyPositions.push(i + 1);
      } else if (seen.has(key)) {
        if (!duplicateKeys.has(key)) {
          duplicateKeys.add(key);
          duplicateNames.push(firstCells[i]);
        }
      } else {
        seen.add(key);
      }
    }
    if (duplicateNames.length > 0 || emptyPositions.length > 0) {
      const issues: string[] = [];
      if (duplicateNames.length > 0) issues.push(`duplicate column ${duplicateNames.length === 1 ? "name" : "names"} (${duplicateNames.join(", ")})`);
      if (emptyPositions.length > 0) issues.push(`empty header ${emptyPositions.length === 1 ? "cell at column" : "cells at columns"} ${emptyPositions.join(", ")}`);
      throw new Error(`Line ${headerLine}: header contains ${issues.join(" and ")}.`);
    }
    if (sequenceOnlyHeader) {
      sequenceOnly = true;
      idCol = -1;
      seqCol = 0;
      geneCol = -1;
    } else {
      idCol = header.findIndex(c => ID_COLUMN_SET.has(c));
      seqCol = header.findIndex(c => SEQ_COLUMN_SET.has(c));
      geneCol = header.findIndex(c => GENE_COLUMN_SET.has(c));
      for (let i = 0; i < firstCells.length; i++) {
        if (i !== idCol && i !== seqCol && i !== geneCol) ignoredColumns.push(firstCells[i]);
      }
    }
    startIndex = 1;
  } else {
    if (width > 3) {
      throw new Error(`Line ${records[0].rowNumber}: headerless tables support 1 (sequence), 2 (target_id, sequence), or 3 (target_id, sequence, gene) columns. Add a header row for tables with additional columns.`);
    }
    sequenceOnly = width === 1;
    idCol = sequenceOnly ? -1 : 0;
    seqCol = sequenceOnly ? 0 : 1;
    geneCol = width === 3 ? 2 : -1;
  }
  const targets: Target[] = [];
  const lineNumbers: number[] = [];
  for (let idx = startIndex; idx < records.length; idx++) {
    const { rowNumber, cells } = records[idx];
    if (sequenceOnly) {
      targets.push({ id: `target_${limits === COUNT_LIMITS ? targets.length : String(targets.length + 1).padStart(4, "0")}`, sequence: cells[0].toUpperCase() });
    } else {
      const id = cells[idCol];
      const sequence = cells[seqCol].toUpperCase();
      const gene = geneCol >= 0 ? cells[geneCol] : "";
      targets.push(gene ? { id, sequence, gene } : { id, sequence });
    }
    lineNumbers.push(rowNumber);
    if (limits === COUNT_LIMITS && targets.length > limits.targets) throw new Error("Use dotmatch count on the command line for more than 100,000 targets.");
    if (targets.length > limits.targets) throw new Error(`Line ${rowNumber}: this browser audit accepts at most ${LIMITS.targets.toLocaleString("en-US")} targets. Use dotmatch audit for the complete library.`);
  }
  return { targets: validatedTargets(targets, lineNumbers, limits), ignoredColumns, delimiter };
}
export function parseLibrary(text: string, options?: ParseOptions): Target[] {
  return parseLibraryWithMeta(text, options).targets;
}
export function formatTargetsTsv(rows: readonly TargetAudit[]): string {
  const hasGenes = rows.some(row => Boolean(row.gene));
  const escapeCell = (value: string, isText = false) => {
    let v = value;
    if (isText && /^[\s]*[=+@-]/.test(v)) v = "'" + v;
    return /[\t\r\n"]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
  };
  const header = hasGenes
    ? ["target_id", "gene", "sequence", "exact_ambiguous_k0", "exact_ambiguous_k1", "ambiguous_single_substitutions", "possible_single_substitutions", "colliding_partner_count", "min_collision_distance", "colliding_partner_ids"]
    : ["target_id", "sequence", "exact_ambiguous_k0", "exact_ambiguous_k1", "ambiguous_single_substitutions", "possible_single_substitutions", "colliding_partner_count", "min_collision_distance", "colliding_partner_ids"];
  const lines = [header.join("\t")];
  for (const row of rows) {
    const partnerCols = [
      String(row.colliding_partner_count),
      row.min_collision_distance === null ? "" : String(row.min_collision_distance),
      escapeCell(row.colliding_partner_ids.join(", "), true),
    ];
    const cols = hasGenes
      ? [escapeCell(row.id, true), escapeCell(row.gene ?? "", true), row.sequence, String(row.exact_ambiguous_k0), String(row.exact_ambiguous_k1), String(row.ambiguous_single_substitutions), String(row.possible_single_substitutions), ...partnerCols]
      : [escapeCell(row.id, true), row.sequence, String(row.exact_ambiguous_k0), String(row.exact_ambiguous_k1), String(row.ambiguous_single_substitutions), String(row.possible_single_substitutions), ...partnerCols];
    lines.push(cols.join("\t"));
  }
  return lines.join("\n") + "\n";
}
export function* auditLibrary(input: readonly Target[]): Generator<Progress, SafetyReport, unknown> {
  const targets = validatedTargets(input), length = targets[0].sequence.length;
  const groups: { sequence: string; memberIndices: number[] }[] = [];
  const seqToGroup = new Map<string, number>();
  const seqOwners = new Map<string, number[]>();
  const addGroup = (sequence: string, groupIdx: number) => {
    const previous = seqOwners.get(sequence);
    if (previous) previous.push(groupIdx);
    else seqOwners.set(sequence, [groupIdx]);
  };
  yield { phase: "indexing", completed: 0, total: targets.length };
  for (let i = 0; i < targets.length; i++) {
    const { sequence } = targets[i];
    const existingGroup = seqToGroup.get(sequence);
    if (existingGroup !== undefined) {
      groups[existingGroup].memberIndices.push(i);
    } else {
      const groupIdx = groups.length;
      seqToGroup.set(sequence, groupIdx);
      groups.push({ sequence, memberIndices: [i] });
      addGroup(sequence, groupIdx);
      for (let position = 0; position < length; position++) {
        for (const base of "ACGT") {
          if (base !== sequence[position]) {
            addGroup(sequence.slice(0, position) + base + sequence.slice(position + 1), groupIdx);
          }
        }
      }
    }
    if ((i + 1) % 32 === 0) yield { phase: "indexing", completed: i + 1, total: targets.length };
  }
  const groupAmbiguousSubs = new Int32Array(groups.length);
  const partnerGroups: Set<number>[] = Array.from({ length: groups.length }, () => new Set<number>());
  let reviewed = 0, ambiguous = 0;
  const primaryWitnesses: SafetyReport["witnesses"] = [];
  const fallbackWitnesses: SafetyReport["witnesses"] = [];
  const seenWitnessSets = new Set<string>();
  const buildWitness = (observation: string, groupIndices: number[], candidateCount: number): SafetyReport["witnesses"][number] => {
    const topIndices: number[] = [];
    for (const g of groupIndices) {
      const members = groups[g].memberIndices;
      const limit = Math.min(members.length, WITNESS_ID_LIMIT);
      for (let k = 0; k < limit; k++) topIndices.push(members[k]);
    }
    topIndices.sort((a, b) => a - b);
    return {
      observation,
      candidate_count: candidateCount,
      target_ids: topIndices.slice(0, WITNESS_ID_LIMIT).map(idx => targets[idx].id),
      ids_truncated: candidateCount > WITNESS_ID_LIMIT,
    };
  };
  yield { phase: "reviewing", completed: 0, total: seqOwners.size };
  for (const [observation, groupIndices] of seqOwners) {
    let candidateCount = 0;
    for (const g of groupIndices) candidateCount += groups[g].memberIndices.length;
    if (candidateCount > 1) {
      ambiguous++;
      for (const g of groupIndices) {
        if (observation !== groups[g].sequence) groupAmbiguousSubs[g]++;
      }
      if (groupIndices.length > 1) {
        for (let a = 0; a < groupIndices.length; a++) {
          const ga = groupIndices[a];
          const setA = partnerGroups[ga];
          for (let b = 0; b < groupIndices.length; b++) {
            if (a !== b) setA.add(groupIndices[b]);
          }
        }
      }
      if (primaryWitnesses.length < WITNESS_LIMIT) {
        const setKey = groupIndices.join(",");
        if (!seenWitnessSets.has(setKey)) {
          seenWitnessSets.add(setKey);
          primaryWitnesses.push(buildWitness(observation, groupIndices, candidateCount));
        } else if (fallbackWitnesses.length < WITNESS_LIMIT - 1) {
          fallbackWitnesses.push(buildWitness(observation, groupIndices, candidateCount));
        }
      }
    }
    if (++reviewed % 4096 === 0) yield { phase: "reviewing", completed: reviewed, total: seqOwners.size };
  }
  const witnesses = primaryWitnesses.length < WITNESS_LIMIT
    ? [...primaryWitnesses, ...fallbackWitnesses.slice(0, WITNESS_LIMIT - primaryWitnesses.length)]
    : primaryWitnesses;
  const rows: TargetAudit[] = new Array(targets.length);
  const topCandidateLimit = PARTNER_LIMIT + 1;
  for (let g = 0; g < groups.length; g++) {
    const group = groups[g];
    const members = group.memberIndices;
    const exactK0 = members.length > 1;
    const exactK1 = exactK0 || (seqOwners.get(group.sequence)?.length ?? 0) > 1;
    const ambSubs = groupAmbiguousSubs[g];
    const minDistance: 0 | 1 | 2 | null = exactK0 ? 0 : exactK1 ? 1 : ambSubs > 0 ? 2 : null;
    let totalGroupCandidates = members.length;
    const topIndices: number[] = members.slice(0, topCandidateLimit);
    for (const otherGroup of partnerGroups[g]) {
      const otherMembers = groups[otherGroup].memberIndices;
      totalGroupCandidates += otherMembers.length;
      const limit = Math.min(otherMembers.length, topCandidateLimit);
      for (let k = 0; k < limit; k++) topIndices.push(otherMembers[k]);
    }
    topIndices.sort((a, b) => a - b);
    const boundedTop = topIndices.slice(0, topCandidateLimit);
    const partnerCount = totalGroupCandidates - 1;
    const truncated = partnerCount > PARTNER_LIMIT;
    for (const idx of members) {
      const partnerIds: string[] = [];
      for (const candidateIdx of boundedTop) {
        if (candidateIdx !== idx && partnerIds.length < PARTNER_LIMIT) {
          partnerIds.push(targets[candidateIdx].id);
        }
      }
      rows[idx] = {
        ...targets[idx],
        exact_ambiguous_k0: exactK0,
        exact_ambiguous_k1: exactK1,
        ambiguous_single_substitutions: ambSubs,
        possible_single_substitutions: 3 * length,
        colliding_partner_ids: partnerIds,
        colliding_partner_count: partnerCount,
        min_collision_distance: minDistance,
        partners_truncated: truncated,
      };
    }
  }
  return {
    schema_version: "dotmatch.library-safety.v1", algorithm_version: "1.0.0", evidence_level: "exact_combinatorial_audit", metric: "hamming", radius: 1, ambiguity_policy: "radius", orientation: "as_supplied",
    target_count: targets.length, sequence_length: length, distinct_observations: seqOwners.size, ambiguous_observations: ambiguous,
    targets_with_ambiguous_exact_reads: rows.filter(row => row.exact_ambiguous_k1).length,
    targets_with_ambiguous_substitutions: rows.filter(row => row.ambiguous_single_substitutions > 0).length,
    targets: rows, witnesses, witnesses_truncated: ambiguous > witnesses.length,
    limitations: [
      "Library geometry only: these counts are not observed sequencing error rates, probabilities, FDR, or biological validation.",
      "Hamming radius 1, same-length ACGT sequences, supplied orientation, all supplied target rows; no indels, reverse-complement search, quality weighting, or best-distance policy.",
      "Duplicate sequences under different IDs remain separate candidates. No automatic deduplication or library repair is performed.",
      "A unique assignment can still be biologically wrong because of contamination, errors outside the model, or an incomplete target library.",
      "This standalone exhaustive implementation is not a native DotMatch benchmark or a certificate for an entire assay."
    ]
  };
}
