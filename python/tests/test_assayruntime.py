from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from assaycode import cli
from dotmatch.assayruntime import run_compiled_plan
from dotmatch.assayscript import AssayScriptError, load_and_compile, write_compiled_plan


def _library(path: Path, rows: list[tuple[str, str]]) -> Path:
    path.write_text(
        "target_id\ttarget_seq\n" + "".join(f"{name}\t{sequence}\n" for name, sequence in rows),
        encoding="utf-8",
    )
    return path


def _fastq(path: Path, records: list[tuple[str, str]]) -> Path:
    path.write_text(
        "".join(f"@{read_id}\n{sequence}\n+\n{'I' * len(sequence)}\n" for read_id, sequence in records),
        encoding="utf-8",
    )
    return path


def _compiled_fixture(tmp_path: Path, *, combinations: str | None = None) -> Path:
    _library(tmp_path / "samples.tsv", [("s1", "AAAA"), ("s2", "CCCC")])
    _library(tmp_path / "guides.tsv", [("g1", "ACGT"), ("g2", "ACGA")])
    constraint = ""
    if combinations is not None:
        (tmp_path / "pairs.tsv").write_text(combinations, encoding="utf-8")
        constraint = '\n[constraints]\nallowed_combinations = "pairs.tsv"\n'
    spec = tmp_path / "assay.toml"
    spec.write_text(
        """
schema_version = 2
name = "joint-screen"
assay_type = "crispr"

[[segments]]
name = "sample"
read = "I1"
library = "samples.tsv"
start = 0
length = 4
metric = "hamming"
k = 0

[[segments]]
name = "guide"
read = "R2"
library = "guides.tsv"
start = 0
length = 4
metric = "hamming"
k = 1
""".lstrip()
        + constraint,
        encoding="utf-8",
    )
    return write_compiled_plan(load_and_compile(spec), tmp_path / "assay.plan.json")


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def test_allowed_tuple_resolves_ambiguous_segment_calls(tmp_path: Path) -> None:
    plan = _compiled_fixture(tmp_path, combinations="sample\tguide\ns1\tg1\ns2\tg2\n")
    i1 = _fastq(tmp_path / "I1.fastq", [("r1/1", "AAAA"), ("r2/1", "CCCC")])
    r2 = _fastq(tmp_path / "R2.fastq", [("r1/2", "ACGT"), ("r2/2", "ACGA")])

    result = run_compiled_plan(
        plan, {"I1": i1, "R2": r2}, tmp_path / "out", accept_findings=True
    )

    rows = _rows(result.assignments)
    assert [row["status"] for row in rows] == ["unique", "unique"]
    assert [row["reason"] for row in rows] == ["allowed_combination_rescue"] * 2
    assert rows[0]["guide_status"] == "ambiguous"
    assert rows[0]["guide_candidates"] == "g1;g2"
    assert rows[0]["guide_target"] == "g1"
    assert rows[1]["guide_target"] == "g2"
    assert _rows(result.counts) == [
        {"combination": "guide=g1|sample=s1", "count": "1"},
        {"combination": "guide=g2|sample=s2", "count": "1"},
    ]


def test_disallowed_tuple_is_not_forced(tmp_path: Path) -> None:
    plan = _compiled_fixture(tmp_path, combinations="sample\tguide\ns1\tg1\n")
    i1 = _fastq(tmp_path / "I1.fastq", [("r1", "CCCC")])
    r2 = _fastq(tmp_path / "R2.fastq", [("r1", "ACGT")])

    result = run_compiled_plan(
        plan, {"I1": i1, "R2": r2}, tmp_path / "out", accept_findings=True
    )

    row = _rows(result.assignments)[0]
    assert row["status"] == "none"
    assert row["reason"] == "disallowed_combination"
    assert _rows(result.counts) == []


def test_runtime_preserves_ambiguity_without_constraints(tmp_path: Path) -> None:
    plan = _compiled_fixture(tmp_path)
    i1 = _fastq(tmp_path / "I1.fastq", [("r1", "AAAA")])
    r2 = _fastq(tmp_path / "R2.fastq", [("r1", "ACGT")])

    result = run_compiled_plan(
        plan, {"I1": i1, "R2": r2}, tmp_path / "out", accept_findings=True
    )

    assert _rows(result.assignments)[0]["status"] == "ambiguous"
    summary = json.loads(result.summary.read_text(encoding="utf-8"))
    assert summary["status_counts"]["ambiguous"] == 1
    assert summary["rates"]["ambiguous"] == 1.0


def test_runtime_fails_before_outputs_when_fastqs_desynchronize(tmp_path: Path) -> None:
    plan = _compiled_fixture(tmp_path)
    i1 = _fastq(tmp_path / "I1.fastq", [("r1", "AAAA"), ("r2", "AAAA")])
    r2 = _fastq(tmp_path / "R2.fastq", [("r1", "ACGT")])
    output = tmp_path / "out"

    with pytest.raises(AssayScriptError, match="record counts differ"):
        run_compiled_plan(plan, {"I1": i1, "R2": r2}, output, accept_findings=True)

    assert not output.exists()


def test_runtime_rejects_changed_library_fingerprint(tmp_path: Path) -> None:
    plan = _compiled_fixture(tmp_path)
    (tmp_path / "guides.tsv").write_text("target_id\ttarget_seq\ng1\tTTTT\n", encoding="utf-8")

    with pytest.raises(AssayScriptError, match="fingerprint changed"):
        run_compiled_plan(plan, {}, tmp_path / "out")


def test_runtime_rejects_unknown_allowed_target(tmp_path: Path) -> None:
    plan = _compiled_fixture(tmp_path, combinations="sample\tguide\ns1\tmissing\n")
    i1 = _fastq(tmp_path / "I1.fastq", [("r1", "AAAA")])
    r2 = _fastq(tmp_path / "R2.fastq", [("r1", "ACGT")])

    with pytest.raises(AssayScriptError, match="unknown guide target missing"):
        run_compiled_plan(
            plan, {"I1": i1, "R2": r2}, tmp_path / "out", accept_findings=True
        )


def test_anchor_jitter_and_reverse_complement_extraction(tmp_path: Path) -> None:
    _library(tmp_path / "targets.tsv", [("t1", "ACGT")])
    spec = tmp_path / "anchor.toml"
    spec.write_text(
        """
schema_version = 2
name = "anchor"
assay_type = "panel"

[[segments]]
name = "target"
read = "R1"
library = "targets.tsv"
anchor = "GGGG"
after_anchor = 0
jitter = 1
length = 4
orientation = "reverse_complement"
metric = "hamming"
k = 0
""".lstrip(),
        encoding="utf-8",
    )
    plan = write_compiled_plan(load_and_compile(spec), tmp_path / "anchor.plan.json")
    # Reverse complement is GGGGTACGT; jitter finds ACGT one base after the anchor.
    r1 = _fastq(tmp_path / "R1.fastq", [("r1", "ACGTACCCC")])

    result = run_compiled_plan(plan, {"R1": r1}, tmp_path / "out", accept_findings=True)

    row = _rows(result.assignments)[0]
    assert row["status"] == "unique"
    assert row["target_target"] == "t1"
    assert row["target_start"] == "5"
    assert row["target_orientation"] == "reverse_complement"


def test_max_reads_is_recorded_and_events_are_watch_compatible(tmp_path: Path) -> None:
    plan = _compiled_fixture(tmp_path, combinations="sample\tguide\ns1\tg1\n")
    i1 = _fastq(tmp_path / "I1.fastq", [("r1", "AAAA"), ("r2", "AAAA")])
    r2 = _fastq(tmp_path / "R2.fastq", [("r1", "ACGT"), ("r2", "ACGT")])

    result = run_compiled_plan(
        plan,
        {"I1": i1, "R2": r2},
        tmp_path / "out",
        max_reads=1,
        accept_findings=True,
    )

    assert result.total_reads == 1
    event = json.loads(result.events.read_text(encoding="utf-8"))
    assert event == {
        "read_id": "r1",
        "status": "unique",
        "target": "guide=g1|sample=s1",
    }


def test_assaycode_execute_cli_runs_compiled_plan(tmp_path: Path, capsys) -> None:
    plan = _compiled_fixture(tmp_path, combinations="sample\tguide\ns1\tg1\n")
    i1 = _fastq(tmp_path / "I1.fastq", [("r1", "AAAA")])
    r2 = _fastq(tmp_path / "R2.fastq", [("r1", "ACGT")])

    assert cli.main(
        [
            "execute",
            str(plan),
            "--i1",
            str(i1),
            "--r2",
            str(r2),
            "--out",
            str(tmp_path / "run"),
            "--accept-findings",
        ]
    ) == 0

    summary = json.loads(capsys.readouterr().out)
    assert summary["status"] == "experimental"
    assert summary["total_reads"] == 1
    assert summary["status_counts"] == {"unique": 1}
    assert Path(summary["assignments"]).is_file()


def test_runtime_requires_explicit_acceptance_of_compiler_findings(tmp_path: Path) -> None:
    plan = _compiled_fixture(tmp_path)

    with pytest.raises(AssayScriptError, match="explicitly accept_findings"):
        run_compiled_plan(plan, {}, tmp_path / "out")


def test_runtime_rejects_non_integer_max_reads(tmp_path: Path) -> None:
    plan = _compiled_fixture(tmp_path)

    with pytest.raises(ValueError, match="positive integer"):
        run_compiled_plan(plan, {}, tmp_path / "out", max_reads=1.5, accept_findings=True)


def test_synchronized_records_reject_swapped_or_repeated_mates(tmp_path: Path) -> None:
    from dotmatch.assayruntime import _synchronized_records

    first = tmp_path / "r1.fastq"
    second = tmp_path / "r2.fastq"
    first.write_text("@frag/1\nACGT\n+\nIIII\n", encoding="utf-8")
    second.write_text("@frag/1\nACGT\n+\nIIII\n", encoding="utf-8")
    with pytest.raises(AssayScriptError, match="not synchronized"):
        list(_synchronized_records({"R1": first, "R2": second}))
    with pytest.raises(AssayScriptError, match="same FASTQ file"):
        list(_synchronized_records({"R1": first, "R2": first}))
    second.write_text("@frag/2\nACGT\n+\nIIII\n", encoding="utf-8")
    assert [read_id for read_id, _ in _synchronized_records({"R1": first, "R2": second})] == ["frag"]


class _NoIterSequence:
    """Sequence wrapper that allows indexing and len() but fails on iteration."""

    def __init__(self, items: tuple[dict[str, str], ...]) -> None:
        self._items = items

    def __len__(self) -> int:
        return len(self._items)

    def __getitem__(self, index: int) -> dict[str, str]:
        return self._items[index]

    def __iter__(self):
        raise AssertionError("_joint_call must not linearly scan all combinations")


def _reference_joint_call(segments, calls, combinations):
    from dotmatch.assayruntime import JointCall

    required = [segment.compiled for segment in segments if segment.compiled.required]
    if any(calls[segment.name].status == "invalid" for segment in required):
        return JointCall("invalid", "required_segment_invalid", None, 0)
    if any(not calls[segment.name].candidates for segment in required):
        return JointCall("none", "required_segment_unassigned", None, 0)
    if combinations is None:
        if any(len(calls[segment.name].candidates) > 1 for segment in required):
            return JointCall("ambiguous", "required_segment_ambiguous", None, 0)
        combination = {
            segment.compiled.name: calls[segment.compiled.name].candidates[0]
            for segment in segments
            if len(calls[segment.compiled.name].candidates) == 1
        }
        return JointCall("unique", "all_required_segments_unique", combination, 1)

    rows = list(combinations.rows)
    constrained = set(rows[0]) if rows else set()
    required_by_name = {segment.compiled.name: segment.compiled.required for segment in segments}
    compatible = [
        combination
        for combination in rows
        if all(
            segment_name not in calls
            or (calls[segment_name].status == "missing" and not required_by_name[segment_name])
            or combination[segment_name] in calls[segment_name].candidates
            for segment_name in constrained
        )
    ]
    if not compatible:
        return JointCall("none", "disallowed_combination", None, 0)
    if len(compatible) > 1:
        return JointCall("ambiguous", "multiple_allowed_combinations", None, len(compatible))

    resolved = dict(compatible[0])
    for segment in segments:
        name = segment.compiled.name
        if name not in resolved and len(calls[name].candidates) == 1:
            resolved[name] = calls[name].candidates[0]
        elif name not in resolved and segment.compiled.required:
            return JointCall("ambiguous", "unconstrained_required_segment_ambiguous", None, 1)
    return JointCall("unique", "allowed_combination_rescue", resolved, 1)


@pytest.mark.parametrize("policy", ["radius", "best"])
def test_batched_native_matches_pure_python_reference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, policy: str
) -> None:
    import dotmatch.assayruntime as runtime

    _library(tmp_path / "samples.tsv", [("s1", "AAAA"), ("s2", "CCCC"), ("s3", "GGGG")])
    _library(
        tmp_path / "guides.tsv",
        [
            ("g1", "ACGTAC"),
            ("g2", "ACGTAT"),
            ("g3", "TTTTTT"),
            ("g4", "GGGGGG"),
            ("g5", "GGGGGG"),  # Duplicate sequence with distinct target_id
        ],
    )
    (tmp_path / "pairs.tsv").write_text(
        "sample\tguide\ns1\tg1\ns2\tg2\ns3\tg1\ns3\tg2\ns1\tg3\n",
        encoding="utf-8",
    )
    spec = tmp_path / f"assay_{policy}.toml"
    spec.write_text(
        f"""
schema_version = 2
name = "diff-{policy}"
assay_type = "crispr"

[[segments]]
name = "sample"
read = "I1"
library = "samples.tsv"
start = 0
length = 4
metric = "hamming"
k = 0
ambiguity_policy = "{policy}"
required = false

[[segments]]
name = "guide"
read = "R2"
library = "guides.tsv"
anchor = "CGCG"
after_anchor = 0
jitter = 1
length = 6
orientation = "auto"
metric = "levenshtein"
k = 1
ambiguity_policy = "{policy}"

[constraints]
allowed_combinations = "pairs.tsv"
""".lstrip(),
        encoding="utf-8",
    )
    plan = write_compiled_plan(load_and_compile(spec), tmp_path / f"assay_{policy}.plan.json")

    i1 = _fastq(
        tmp_path / f"I1_{policy}.fastq",
        [
            ("r_rescue/1", "AAAA"),
            ("r_multi_combo/1", "GGGG"),
            ("r_disallowed/1", "CCCC"),
            ("r_unique_rc/1", "AAAA"),
            ("r_dup_seq/1", "AAAA"),
            ("r_unmatched/1", "AAAA"),
            ("r_no_anchor/1", "AAAA"),
            ("r_oob/1", "AAAA"),
        ],
    )
    r2 = _fastq(
        tmp_path / f"R2_{policy}.fastq",
        [
            ("r_rescue/2", "CGCGACGTAC"),  # g1 at d=0, g2 at d=1
            ("r_multi_combo/2", "CGCGACGTAA"),  # g1 at d=1, g2 at d=1 -> 2 allowed combos for s3
            ("r_disallowed/2", "CGCGTTTTTT"),  # g3 unique, disallowed with s2
            ("r_unique_rc/2", "AAAAAACGCG"),  # RC is CGCGTTTTTT -> g3 unique on RC
            ("r_dup_seq/2", "CGCGGGGGGG"),  # g4 & g5 both at d=0
            ("r_unmatched/2", "CGCGCATCAT"),  # no target within k=1
            ("r_no_anchor/2", "ACACACACAC"),  # anchor_not_found
            ("r_oob/2", "CGCGAC"),  # window_out_of_bounds
        ],
    )

    # Run with small batch size to exercise multi-batch boundaries
    monkeypatch.setattr(runtime, "_DEFAULT_BATCH_SIZE", 3)
    native_result = run_compiled_plan(
        plan, {"I1": i1, "R2": r2}, tmp_path / f"out_native_{policy}", accept_findings=True
    )

    # Run pure-Python reference (native matcher disabled + linear joint scan)
    monkeypatch.setattr(runtime, "_supports_native_matcher", lambda _segment: False)
    monkeypatch.setattr(runtime, "_joint_call", _reference_joint_call)
    ref_result = run_compiled_plan(
        plan, {"I1": i1, "R2": r2}, tmp_path / f"out_ref_{policy}", accept_findings=True
    )

    for artifact in ("assignments.tsv", "counts.tsv", "events.jsonl", "summary.json"):
        assert (native_result.output_dir / artifact).read_text(encoding="utf-8") == (
            ref_result.output_dir / artifact
        ).read_text(encoding="utf-8"), f"mismatch in {artifact} for policy={policy}"

    # Also verify missing optional constrained segment (omit I1 completely)
    monkeypatch.undo()
    monkeypatch.setattr(runtime, "_DEFAULT_BATCH_SIZE", 3)
    native_opt = run_compiled_plan(
        plan, {"R2": r2}, tmp_path / f"out_native_opt_{policy}", accept_findings=True
    )
    monkeypatch.setattr(runtime, "_supports_native_matcher", lambda _segment: False)
    monkeypatch.setattr(runtime, "_joint_call", _reference_joint_call)
    ref_opt = run_compiled_plan(
        plan, {"R2": r2}, tmp_path / f"out_ref_opt_{policy}", accept_findings=True
    )
    for artifact in ("assignments.tsv", "counts.tsv", "events.jsonl", "summary.json"):
        assert (native_opt.output_dir / artifact).read_text(encoding="utf-8") == (
            ref_opt.output_dir / artifact
        ).read_text(encoding="utf-8"), f"mismatch in optional-missing {artifact} for policy={policy}"


@pytest.mark.parametrize("metric,k", [("hamming", 0), ("hamming", 1), ("levenshtein", 1)])
def test_call_segment_uses_native_fast_path_without_python_target_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, metric: str, k: int
) -> None:
    import dotmatch.assayruntime as runtime
    from dotmatch.core import FastqRecord

    _library(tmp_path / "guides.tsv", [("g1", "ACGTACGT"), ("g2", "TTTTTTTT")])
    spec = tmp_path / f"fast_{metric}_{k}.toml"
    spec.write_text(
        f"""
schema_version = 2
name = "fast-path"
assay_type = "crispr"

[[segments]]
name = "guide"
read = "R1"
library = "guides.tsv"
start = 0
length = 8
metric = "{metric}"
k = {k}
""".lstrip(),
        encoding="utf-8",
    )
    plan_path = write_compiled_plan(load_and_compile(spec), tmp_path / f"fast_{metric}_{k}.plan.json")
    compiled = runtime.load_compiled_plan(plan_path)
    segment = runtime._load_runtime_segment(compiled.segments[0])

    def _fail_distance(*_args, **_kwargs):
        raise AssertionError("pure-Python _distance scan must not run on unique or unmatched reads")

    monkeypatch.setattr(runtime, "_distance", _fail_distance)
    try:
        query_unique = "ACGTACGT" if k == 0 else "ACGTACGA"
        call_unique = runtime._call_segment(segment, FastqRecord("r1", query_unique, "I" * 8))
        assert call_unique.status == "unique"
        assert call_unique.target_id == "g1"
        assert call_unique.target_sequence == "ACGTACGT"

        call_none = runtime._call_segment(segment, FastqRecord("r2", "CCCCCCCC", "I" * 8))
        assert call_none.status == "none"

        r1 = _fastq(tmp_path / f"R1_{metric}_{k}.fastq", [("r1", query_unique), ("r2", "CCCCCCCC")])
        result = run_compiled_plan(plan_path, {"R1": r1}, tmp_path / f"out_{metric}_{k}", accept_findings=True)
        assert result.status_counts == {"unique": 1, "none": 1}
    finally:
        if segment.matcher is not None:
            segment.matcher.close()


def test_joint_call_uses_posting_index_without_scanning_combinations(tmp_path: Path) -> None:
    import dotmatch.assayruntime as runtime

    plan_path = _compiled_fixture(tmp_path, combinations="sample\tguide\ns1\tg1\ns2\tg2\n")
    compiled = runtime.load_compiled_plan(plan_path)
    segments = [runtime._load_runtime_segment(seg) for seg in compiled.segments]
    try:
        base_index = runtime._load_allowed_combinations(compiled, segments)
        assert base_index is not None
        guarded_index = runtime._AllowedCombinationsIndex(
            rows=_NoIterSequence(tuple(dict(row) for row in base_index.rows)),
            constrained=base_index.constrained,
            postings=base_index.postings,
            all_row_ids=base_index.all_row_ids,
        )

        # Unique rescue of ambiguous guide
        calls_rescue = {
            "sample": runtime.SegmentCall("unique", "single_compatible_target", "AAAA", "s1", "AAAA", 0, ("s1",), 0, "forward"),
            "guide": runtime.SegmentCall("ambiguous", "multiple_compatible_targets", "ACGT", None, None, 0, ("g1", "g2"), 0, "forward"),
        }
        joint = runtime._joint_call(segments, calls_rescue, guarded_index)
        assert joint.status == "unique"
        assert joint.reason == "allowed_combination_rescue"
        assert joint.combination == {"sample": "s1", "guide": "g1"}

        # Disallowed combination
        calls_disallowed = {
            "sample": runtime.SegmentCall("unique", "single_compatible_target", "AAAA", "s1", "AAAA", 0, ("s1",), 0, "forward"),
            "guide": runtime.SegmentCall("unique", "single_compatible_target", "ACGA", "g2", "ACGA", 0, ("g2",), 0, "forward"),
        }
        joint_none = runtime._joint_call(segments, calls_disallowed, guarded_index)
        assert joint_none.status == "none"
        assert joint_none.reason == "disallowed_combination"

        # Multiple allowed combinations
        calls_ambig = {
            "sample": runtime.SegmentCall("ambiguous", "multiple_compatible_targets", "AAAA", None, None, 0, ("s1", "s2"), 0, "forward"),
            "guide": runtime.SegmentCall("ambiguous", "multiple_compatible_targets", "ACGT", None, None, 0, ("g1", "g2"), 0, "forward"),
        }
        joint_ambig = runtime._joint_call(segments, calls_ambig, guarded_index)
        assert joint_ambig.status == "ambiguous"
        assert joint_ambig.compatible_combinations == 2
    finally:
        for seg in segments:
            if seg.matcher is not None:
                seg.matcher.close()


def test_runtime_closes_matchers_on_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import dotmatch.assayruntime as runtime

    plan = _compiled_fixture(tmp_path)
    i1 = _fastq(tmp_path / "I1.fastq", [("r1", "AAAA"), ("r2", "AAAA")])
    r2 = _fastq(tmp_path / "R2.fastq", [("r1", "ACGT")])

    closed_count = 0
    original_close = runtime.Matcher.close

    def _tracking_close(self) -> None:
        nonlocal closed_count
        if not self._closed:
            closed_count += 1
        original_close(self)

    monkeypatch.setattr(runtime.Matcher, "close", _tracking_close)
    with pytest.raises(AssayScriptError, match="record counts differ"):
        run_compiled_plan(plan, {"I1": i1, "R2": r2}, tmp_path / "out", accept_findings=True)

    assert closed_count == 2

