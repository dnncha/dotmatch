import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { compareTables } from "../../lib/table-diff.ts";

const fixture = (name) =>
    readFileSync(
        new URL(
            "../../examples/count_comparison/" + name + ".tsv",
            import.meta.url,
        ),
        "utf8",
    );

test("equal sample totals conceal four changes in the reordered fixture", () => {
    const result = compareTables(fixture("baseline"), fixture("candidate"));
    assert.equal(result.changedRows, 2);
    assert.deepEqual(
        result.samples.map((s) => [s.before, s.after, s.changed]),
        [
            ["128", "128", 2],
            ["138", "138", 2],
        ],
    );
    assert.deepEqual(
        result.changes.map((c) => c.delta),
        ["-10", "10", "5", "-5"],
    );
});

const table = "ID\tA\tB\nx\t0\t1\ny\t3\t4";
test("matches IDs, accepts BOM and CRLF, and preserves integer precision", () => {
    assert.deepEqual(
        compareTables(table, "\ufeffID\tB\tA\r\ny\t4\t3\r\nx\t1\t0\r\n")
            .changes,
        [],
    );
    const n = "ID\tA\nx\t900719925474099";
    assert.equal(compareTables(n + "2", n + "3").changes[0].delta, "1");
});
test("rejects ambiguous, partial and malformed inputs", () => {
    for (const [from, to] of [
        ["y", "x"],
        ["A", "B"],
        ["B", "C"],
        ["x", "z"],
        ["0", ""],
        ["0", "1.5"],
        ["0", "-1"],
        ["0", "1e3"],
        ["0", "\t0"],
        ["x", " x"],
    ]) {
        assert.throws(() => compareTables(table, table.replace(from, to)));
    }
    assert.throws(
        () =>
            compareTables(
                fixture("baseline"),
                fixture("candidate").replace("GENE_A", "GENE_Z"),
            ),
        /labels disagree/,
    );
});
