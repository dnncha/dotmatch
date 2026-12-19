export const maxBytes = 8 * 1024 * 1024;
const maxCells = 500000;

function unique(names: string[], kind: string) {
  const seen = new Set<string>();
  for (const name of names) {
    if (!name || name !== name.trim())
      throw Error(`Blank or padded ${kind}. Remove surrounding spaces.`);
    if (seen.has(name)) throw Error(`Duplicate ${kind} “${name}”.`);
    seen.add(name);
  }
}

function parse(text: string) {
  if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffd]/.test(text))
    throw Error("Use a UTF-8 text file.");
  const lines = text
    .replace(/^\uFEFF/, "")
    .replace(/\r?\n$/, "")
    .split(/\r?\n/);
  const header = lines[0].split("\t");
  unique(header, "column");
  const offset = header[1]?.toLowerCase() === "gene" ? 2 : 1;
  const samples = header.slice(offset);
  if (!samples.length || lines.length < 2)
    throw Error(
      "Expected a tab-separated header and at least one data row with counts.",
    );
  if (samples.length > 256)
    throw Error("Over 256 samples. Use the command line for wider tables.");
  if (samples.length * (lines.length - 1) > maxCells)
    throw Error("Over 500,000 counts. Use the command line for larger tables.");
  const rows = new Map<string, string[]>();
  for (let i = 1; i < lines.length; i++) {
    const fields = lines[i].split("\t");
    const id = fields[0];
    if (fields.length !== header.length)
      throw Error(
        `Line ${i + 1} has ${fields.length} fields. Expected ${header.length}.`,
      );
    if (!id || id.trim() !== id)
      throw Error(`Blank or padded ID on line ${i + 1}.`);
    if (rows.has(id)) throw Error(`Duplicate ID “${id}” on line ${i + 1}.`);
    for (let j = offset; j < fields.length; j++) {
      if (!/^\d{1,20}$/.test(fields[j]))
        throw Error(
          `Expected a whole count (1–20 digits) on line ${i + 1} in “${header[j]}”.`,
        );
    }
    rows.set(id, fields);
  }
  return { rows, samples, offset };
}

function read(text: string, label: string) {
  try {
    return parse(text);
  } catch (error) {
    throw Error(`${label} · ${(error as Error).message}`);
  }
}

function align(left: string[], right: string[], kind: string) {
  const a = new Set(left),
    b = new Set(right);
  const missing = left.filter((id) => !b.has(id)),
    extra = right.filter((id) => !a.has(id));
  if (missing.length || extra.length) {
    const list = (items: string[]) =>
      items.length
        ? items.slice(0, 3).join(", ") + (items.length > 3 ? "…" : "")
        : "none";
    throw Error(
      `Different ${kind}. Only in baseline (${missing.length}) – ${list(missing)}. Only in candidate (${extra.length}) – ${list(extra)}. No values compared.`,
    );
  }
}

export function compareTables(left: string, right: string) {
  const a = read(left, "Baseline"),
    b = read(right, "Candidate");
  if (a.offset !== b.offset)
    throw Error("Only one table includes a Gene column. Use matching layouts.");
  align(a.samples, b.samples, "sample names");
  align([...a.rows.keys()], [...b.rows.keys()], "row IDs");
  const columns = new Map(b.samples.map((name, i) => [name, i + b.offset]));
  const summaries = a.samples.map((sample) => ({
    sample,
    before: BigInt(0),
    after: BigInt(0),
    changed: 0,
  }));
  const changes: {
    id: string;
    sample: string;
    before: string;
    after: string;
    delta: string;
  }[] = [];
  let changedRows = 0,
    labelSize = 0;
  for (const [id, row] of a.rows) {
    const other = b.rows.get(id)!;
    if (a.offset === 2 && row[1] !== other[1])
      throw Error(`Gene labels disagree for “${id}”. Check the source tables.`);
    const start = changes.length;
    summaries.forEach((s, i) => {
      const before = BigInt(row[i + a.offset]),
        after = BigInt(other[columns.get(s.sample)!]);
      s.before += before;
      s.after += after;
      if (before === after) return;
      labelSize += id.length + s.sample.length;
      if (labelSize > 32000000)
        throw Error(
          "Report labels are too large for this tab. Use the command line.",
        );
      s.changed++;
      changes.push({
        id,
        sample: s.sample,
        before: String(before),
        after: String(after),
        delta: String(after - before),
      });
    });
    if (start !== changes.length) changedRows++;
  }
  changes.sort((a, b) => {
    const x = a.delta.replace("-", ""),
      y = b.delta.replace("-", "");
    return y.length - x.length || (y > x ? 1 : y < x ? -1 : 0);
  });
  return {
    rows: a.rows.size,
    changedRows,
    changes,
    samples: summaries.map((s) => ({
      ...s,
      before: String(s.before),
      after: String(s.after),
    })),
  };
}
