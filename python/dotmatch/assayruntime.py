"""Experimental streaming runtime for compiled AssayScript v2 plans.

The runtime is deliberately fail-closed: it verifies compiled input
fingerprints, synchronizes all supplied FASTQs by read id, preserves segment
ambiguity, and writes outputs only after a complete successful run.
"""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
import os
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from ._types import AssignmentPolicy
from .assayscript import AssayScriptError, CompiledAssay, CompiledSegment
from .core import (
    MATCH_NONE,
    MATCH_UNIQUE,
    FastqRecord,
    Matcher,
    MatchResult,
    iter_fastq,
    load_targets,
)

STATUSES = {"unique", "ambiguous", "none", "invalid", "missing"}
_DEFAULT_BATCH_SIZE = 4096
_REVERSE_COMPLEMENT_TABLE = str.maketrans("ACGTN", "TGCAN")


@dataclass(frozen=True)
class SegmentCall:
    status: str
    reason: str
    observed: str
    target_id: str | None
    target_sequence: str | None
    best_distance: int | None
    candidates: tuple[str, ...]
    extraction_start: int | None
    orientation: str | None


@dataclass(frozen=True)
class JointCall:
    status: str
    reason: str
    combination: Mapping[str, str] | None
    compatible_combinations: int


@dataclass(frozen=True)
class RuntimeResult:
    output_dir: Path
    assignments: Path
    counts: Path
    events: Path
    summary: Path
    total_reads: int
    status_counts: Mapping[str, int]


@dataclass(frozen=True)
class _RuntimeSegment:
    compiled: CompiledSegment
    target_ids: tuple[str, ...]
    target_sequences: tuple[str, ...]
    target_sequence_by_id: Mapping[str, str]
    matcher: Matcher | None = None
    uniform_target_length: bool = False


@dataclass(frozen=True)
class _AllowedCombinationsIndex:
    rows: Sequence[Mapping[str, str]]
    constrained: tuple[str, ...]
    postings: Mapping[str, Mapping[str, frozenset[int]]]
    all_row_ids: frozenset[int]

    def __len__(self) -> int:
        return len(self.rows)


def load_compiled_plan(path: str | Path) -> CompiledAssay:
    plan_path = Path(path).expanduser().resolve()
    try:
        data = json.loads(plan_path.read_text(encoding="utf-8"))
        if data.get("compiler_schema_version") != 1:
            raise ValueError("unsupported compiler_schema_version")
        segments = []
        for item in data["segments"]:
            normalized = dict(item)
            if "length" not in normalized:
                target_lengths = normalized.get("target_lengths") or []
                if len(target_lengths) != 1:
                    raise ValueError(f"segment {normalized.get('name')} has no executable length")
                normalized["length"] = target_lengths[0]
            segments.append(CompiledSegment(**normalized))
        return CompiledAssay(
            compiler_schema_version=data["compiler_schema_version"],
            source_schema_version=data["source_schema_version"],
            name=data["name"],
            assay_type=data["assay_type"],
            source=data["source"],
            source_sha256=data["source_sha256"],
            segments=segments,
            allowed_combinations=data.get("allowed_combinations"),
            allowed_combinations_sha256=data.get("allowed_combinations_sha256"),
            execution_order=list(data["execution_order"]),
            findings=list(data.get("findings", [])),
        )
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise AssayScriptError(f"invalid compiled AssayScript plan {plan_path}: {exc}") from exc


def verify_plan_inputs(plan: CompiledAssay) -> dict[str, str]:
    fingerprints: dict[str, str] = {}
    _verify_fingerprint(Path(plan.source), plan.source_sha256, "AssayScript source")
    fingerprints[plan.source] = plan.source_sha256
    for segment in plan.segments:
        _verify_fingerprint(Path(segment.library), segment.library_sha256, f"{segment.name} library")
        fingerprints[segment.library] = segment.library_sha256
    if plan.allowed_combinations is not None:
        if not plan.allowed_combinations_sha256:
            raise AssayScriptError("compiled plan omits allowed-combinations fingerprint")
        _verify_fingerprint(
            Path(plan.allowed_combinations),
            plan.allowed_combinations_sha256,
            "allowed combinations",
        )
        fingerprints[plan.allowed_combinations] = plan.allowed_combinations_sha256
    return fingerprints


def run_compiled_plan(
    plan_path: str | Path,
    read_paths: Mapping[str, str | Path],
    output_dir: str | Path,
    *,
    max_reads: int | None = None,
    accept_findings: bool = False,
) -> RuntimeResult:
    plan_file = Path(plan_path).expanduser().resolve()
    plan = load_compiled_plan(plan_file)
    input_fingerprints = verify_plan_inputs(plan)
    if plan.findings and not accept_findings:
        raise AssayScriptError(
            "compiled plan has review findings; inspect them and explicitly accept_findings to execute"
        )
    if max_reads is not None and (
        isinstance(max_reads, bool) or not isinstance(max_reads, int) or max_reads <= 0
    ):
        raise ValueError("max_reads must be a positive integer")

    normalized_reads = {name.upper(): Path(path).expanduser().resolve() for name, path in read_paths.items()}
    unknown = sorted(set(normalized_reads) - {segment.read for segment in plan.segments})
    if unknown:
        raise AssayScriptError(f"read inputs are not used by the plan: {unknown}")
    required_reads = {segment.read for segment in plan.segments if segment.required}
    missing = sorted(required_reads - set(normalized_reads))
    if missing:
        raise AssayScriptError(f"missing FASTQ inputs for required reads: {missing}")
    for read_name, path in normalized_reads.items():
        if not path.is_file():
            raise AssayScriptError(f"{read_name} FASTQ does not exist: {path}")
        input_fingerprints[str(path)] = _sha256(path)

    order = {name: index for index, name in enumerate(plan.execution_order)}
    runtime_segments: list[_RuntimeSegment] = []
    try:
        for segment in sorted(plan.segments, key=lambda segment: order.get(segment.name, len(order))):
            runtime_segments.append(_load_runtime_segment(segment))
        combinations = _load_allowed_combinations(plan, runtime_segments)
        output = Path(output_dir).expanduser().resolve()
        if output.exists():
            if not output.is_dir():
                raise AssayScriptError(f"output path is not a directory: {output}")
            if any(output.iterdir()):
                raise AssayScriptError(f"output directory is not empty: {output}")
        output.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix=f".{output.name}-", dir=output.parent) as temporary:
            temp = Path(temporary)
            assignments_path = temp / "assignments.tsv"
            counts_path = temp / "counts.tsv"
            events_path = temp / "events.jsonl"
            summary_path = temp / "summary.json"
            status_counts: Counter[str] = Counter()
            segment_counts: dict[str, Counter[str]] = {
                segment.compiled.name: Counter() for segment in runtime_segments
            }
            combination_counts: Counter[tuple[tuple[str, str], ...]] = Counter()
            total_reads = 0

            with assignments_path.open("w", encoding="utf-8", newline="") as assignments_handle, events_path.open(
                "w", encoding="utf-8"
            ) as events_handle:
                writer: Any = csv.DictWriter(
                    assignments_handle,
                    fieldnames=_assignment_fields(runtime_segments),
                    delimiter="\t",
                    lineterminator="\n",
                )
                writer.writeheader()
                for batch in _batched_synchronized_records(
                    normalized_reads,
                    batch_size=_DEFAULT_BATCH_SIZE,
                    max_reads=max_reads,
                ):
                    segment_batch_calls = {
                        segment.compiled.name: _call_segment_batch(
                            segment,
                            [records.get(segment.compiled.read) for _read_id, records in batch],
                        )
                        for segment in runtime_segments
                    }
                    for index, (read_id, _records) in enumerate(batch):
                        calls = {
                            segment.compiled.name: segment_batch_calls[segment.compiled.name][index]
                            for segment in runtime_segments
                        }
                        joint = _joint_call(runtime_segments, calls, combinations)
                        total_reads += 1
                        status_counts[joint.status] += 1
                        for name, call in calls.items():
                            segment_counts[name][call.status] += 1
                        key = _combination_key(joint.combination)
                        if joint.status == "unique" and joint.combination is not None:
                            combination_counts[tuple(sorted(joint.combination.items()))] += 1
                        writer.writerow(_assignment_row(read_id, joint, calls, runtime_segments))
                        events_handle.write(
                            json.dumps(
                                {"read_id": read_id, "status": joint.status, "target": key},
                                sort_keys=True,
                            )
                            + "\n"
                        )

            with counts_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
                writer.writerow(["combination", "count"])
                for items, count in sorted(combination_counts.items()):
                    writer.writerow([_combination_key(dict(items)), count])

            summary = {
                "runtime_schema_version": 1,
                "status": "experimental",
                "assay": plan.name,
                "assay_type": plan.assay_type,
                "compiled_plan": str(plan_file),
                "compiled_plan_sha256": _sha256(plan_file),
                "inputs": dict(sorted(input_fingerprints.items())),
                "total_reads": total_reads,
                "status_counts": {status: status_counts.get(status, 0) for status in ("unique", "ambiguous", "none", "invalid")},
                "rates": {
                    status: (status_counts.get(status, 0) / total_reads if total_reads else 0.0)
                    for status in ("unique", "ambiguous", "none", "invalid")
                },
                "segment_status_counts": {
                    name: {status: counter.get(status, 0) for status in sorted(STATUSES)}
                    for name, counter in segment_counts.items()
                },
                "unique_combinations": len(combination_counts),
                "allowed_combinations": len(combinations) if combinations is not None else None,
                "plan_findings": plan.findings,
            }
            summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

            output.mkdir(parents=True, exist_ok=True)
            final_paths = {}
            for name, source in {
                "assignments": assignments_path,
                "counts": counts_path,
                "events": events_path,
                "summary": summary_path,
            }.items():
                destination = output / source.name
                os.replace(source, destination)
                final_paths[name] = destination
    finally:
        for runtime_segment in runtime_segments:
            if runtime_segment.matcher is not None:
                runtime_segment.matcher.close()

    return RuntimeResult(
        output_dir=output,
        assignments=final_paths["assignments"],
        counts=final_paths["counts"],
        events=final_paths["events"],
        summary=final_paths["summary"],
        total_reads=total_reads,
        status_counts=dict(status_counts),
    )


def _load_runtime_segment(segment: CompiledSegment) -> _RuntimeSegment:
    targets = load_targets(segment.library)
    identifiers = tuple(target_id for target_id, _sequence in targets)
    if len(set(identifiers)) != len(identifiers):
        raise AssayScriptError(f"{segment.name} library contains duplicate target identifiers")
    target_sequences = tuple(sequence.upper() for _target_id, sequence in targets)
    target_sequence_by_id = dict(zip(identifiers, target_sequences))
    uniform_target_length = len({len(sequence) for sequence in target_sequences}) == 1
    matcher = Matcher(target_sequences) if target_sequences else None
    return _RuntimeSegment(
        compiled=segment,
        target_ids=identifiers,
        target_sequences=target_sequences,
        target_sequence_by_id=target_sequence_by_id,
        matcher=matcher,
        uniform_target_length=uniform_target_length,
    )


def _batched_synchronized_records(
    read_paths: Mapping[str, Path],
    *,
    batch_size: int = _DEFAULT_BATCH_SIZE,
    max_reads: int | None = None,
) -> Iterator[list[tuple[str, Mapping[str, FastqRecord]]]]:
    batch: list[tuple[str, Mapping[str, FastqRecord]]] = []
    emitted = 0
    for item in _synchronized_records(read_paths):
        batch.append(item)
        emitted += 1
        if max_reads is not None and emitted >= max_reads:
            break
        if len(batch) >= batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


def _synchronized_records(read_paths: Mapping[str, Path]) -> Iterator[tuple[str, Mapping[str, FastqRecord]]]:
    if not read_paths:
        raise AssayScriptError("at least one FASTQ input is required")
    names = sorted(read_paths)
    resolved = [read_paths[name].resolve() for name in names]
    if len(set(resolved)) != len(resolved):
        raise AssayScriptError(f"the same FASTQ file is supplied for more than one read: {dict(zip(names, resolved))}")
    iterators = [iter_fastq(read_paths[name]) for name in names]
    sentinel = object()
    for index, group in enumerate(itertools.zip_longest(*iterators, fillvalue=sentinel), start=1):
        if sentinel in group:
            exhausted = [name for name, record in zip(names, group) if record is sentinel]
            raise AssayScriptError(
                f"FASTQ record counts differ at record {index}; exhausted inputs: {exhausted}"
            )
        records = {name: record for name, record in zip(names, group) if isinstance(record, FastqRecord)}
        canonical = {_canonical_read_id(record.read_id) for record in records.values()}
        mates = [record.read_id[-1] for record in records.values() if record.read_id.endswith(("/1", "/2"))]
        if len(canonical) != 1 or len(mates) != len(set(mates)):
            observed = {name: record.read_id for name, record in records.items()}
            raise AssayScriptError(f"FASTQ read ids are not synchronized at record {index}: {observed}")
        yield next(iter(canonical)), records


def _supports_native_matcher(segment: _RuntimeSegment) -> bool:
    if segment.matcher is None:
        return False
    compiled = segment.compiled
    if compiled.k == 0:
        return True
    if compiled.metric == "hamming":
        return segment.uniform_target_length and 0 < compiled.k <= 3
    return compiled.metric == "levenshtein" and compiled.k >= 0


def _dispatch_native_batch(segment: _RuntimeSegment, windows: list[str]) -> list[MatchResult] | None:
    if not windows or not _supports_native_matcher(segment):
        return None
    matcher = segment.matcher
    assert matcher is not None
    compiled = segment.compiled
    policy = cast(AssignmentPolicy, compiled.ambiguity_policy)
    if compiled.k == 0:
        return matcher.assign_exact(windows, policy=policy)
    if compiled.metric == "hamming":
        return matcher.assign_hamming(windows, k=compiled.k, policy=policy)
    return matcher.assign(windows, k=compiled.k, policy=policy)


def _scan_window_targets(
    segment: _RuntimeSegment,
    window: str,
    start: int,
    orientation: str,
    evidence: dict[str, tuple[int, str, str, int, str]],
) -> None:
    compiled = segment.compiled
    for target_id, target_sequence in zip(segment.target_ids, segment.target_sequences):
        distance = _distance(window, target_sequence, compiled.metric, compiled.k)
        if distance <= compiled.k:
            candidate = (distance, target_id, window, start, orientation)
            previous = evidence.get(target_id)
            if previous is None or candidate < previous:
                evidence[target_id] = candidate


def _finalize_segment_evidence(
    segment: _RuntimeSegment,
    windows: Sequence[tuple[str, int, str]],
    evidence: dict[str, tuple[int, str, str, int, str]],
) -> SegmentCall:
    if not evidence:
        first = windows[0]
        return SegmentCall("none", "no_target_within_radius", first[0], None, None, None, (), first[1], first[2])

    if len(evidence) == 1:
        target_id, best = next(iter(evidence.items()))
        return SegmentCall(
            "unique",
            "single_compatible_target",
            best[2],
            target_id,
            segment.target_sequence_by_id[target_id],
            best[0],
            (target_id,),
            best[3],
            best[4],
        )

    compiled = segment.compiled
    if compiled.ambiguity_policy == "best":
        best_distance = min(item[0] for item in evidence.values())
        candidates = sorted(target for target, item in evidence.items() if item[0] == best_distance)
    else:
        candidates = sorted(evidence)
    ranked = sorted((evidence[target] for target in candidates), key=lambda item: item)
    best = ranked[0]
    if len(candidates) == 1:
        target_id = candidates[0]
        return SegmentCall(
            "unique",
            "single_compatible_target",
            best[2],
            target_id,
            segment.target_sequence_by_id[target_id],
            best[0],
            (target_id,),
            best[3],
            best[4],
        )
    return SegmentCall(
        "ambiguous",
        "multiple_compatible_targets",
        best[2],
        None,
        None,
        best[0],
        tuple(candidates),
        best[3],
        best[4],
    )


def _call_segment_batch(
    segment: _RuntimeSegment,
    records: Sequence[FastqRecord | None],
) -> list[SegmentCall]:
    compiled = segment.compiled
    calls: list[SegmentCall | None] = [None] * len(records)
    active: list[tuple[int, list[tuple[str, int, str]], int]] = []
    flat_window_seqs: list[str] = []

    for index, record in enumerate(records):
        if record is None:
            calls[index] = SegmentCall("missing", "read_not_supplied", "", None, None, None, (), None, None)
            continue
        windows, absent_reason = _candidate_windows(record.seq, compiled)
        if not windows:
            status = "none" if absent_reason == "anchor_not_found" else "invalid"
            calls[index] = SegmentCall(status, absent_reason, "", None, None, None, (), None, None)
            continue
        offset = len(flat_window_seqs)
        active.append((index, windows, offset))
        for window, _start, _orientation in windows:
            flat_window_seqs.append(window)

    native_results = _dispatch_native_batch(segment, flat_window_seqs)
    target_ids = segment.target_ids
    target_sequence_by_id = segment.target_sequence_by_id

    for index, windows, offset in active:
        if len(windows) == 1 and native_results is not None:
            result = native_results[offset]
            window, start, orientation = windows[0]
            if result.status == MATCH_NONE:
                calls[index] = SegmentCall(
                    "none", "no_target_within_radius", window, None, None, None, (), start, orientation
                )
                continue
            if result.status == MATCH_UNIQUE:
                target_id = target_ids[result.target_index]
                calls[index] = SegmentCall(
                    "unique",
                    "single_compatible_target",
                    window,
                    target_id,
                    target_sequence_by_id[target_id],
                    result.best_distance,
                    (target_id,),
                    start,
                    orientation,
                )
                continue

        evidence: dict[str, tuple[int, str, str, int, str]] = {}
        for window_idx, (window, start, orientation) in enumerate(windows):
            result_opt = native_results[offset + window_idx] if native_results is not None else None
            if result_opt is None or result_opt.status not in (MATCH_NONE, MATCH_UNIQUE):
                _scan_window_targets(segment, window, start, orientation, evidence)
            elif result_opt.status == MATCH_UNIQUE:
                target_id = target_ids[result_opt.target_index]
                candidate = (result_opt.best_distance, target_id, window, start, orientation)
                previous = evidence.get(target_id)
                if previous is None or candidate < previous:
                    evidence[target_id] = candidate
        calls[index] = _finalize_segment_evidence(segment, windows, evidence)

    return [call for call in calls if call is not None]


def _call_segment(segment: _RuntimeSegment, record: FastqRecord | None) -> SegmentCall:
    return _call_segment_batch(segment, [record])[0]


def _candidate_windows(sequence: str, segment: CompiledSegment) -> tuple[list[tuple[str, int, str]], str]:
    if segment.anchor is None and segment.jitter == 0 and segment.orientation == "forward":
        assert segment.start is not None
        end = segment.start + segment.length
        if end <= len(sequence):
            return [(sequence[segment.start : end].upper(), segment.start, "forward")], ""
        return [], "window_out_of_bounds"

    oriented = [("forward", sequence.upper())]
    if segment.orientation == "reverse_complement":
        oriented = [("reverse_complement", _reverse_complement(sequence))]
    elif segment.orientation == "auto":
        oriented.append(("reverse_complement", _reverse_complement(sequence)))

    windows: set[tuple[str, int, str]] = set()
    saw_anchor = False
    for orientation, read in oriented:
        bases: list[int] = []
        if segment.anchor is None:
            assert segment.start is not None
            bases = [segment.start]
        else:
            offset = 0
            while True:
                position = read.find(segment.anchor, offset)
                if position < 0:
                    break
                saw_anchor = True
                bases.append(position + len(segment.anchor) + segment.after_anchor)
                offset = position + 1
        for base in bases:
            for start in range(base - segment.jitter, base + segment.jitter + 1):
                end = start + segment.length
                if start >= 0 and end <= len(read):
                    windows.add((read[start:end], start, orientation))
    if windows:
        return sorted(windows, key=lambda item: (item[1], item[2], item[0])), ""
    if segment.anchor is not None and not saw_anchor:
        return [], "anchor_not_found"
    return [], "window_out_of_bounds"


def _build_combinations_index(combinations: Sequence[Mapping[str, str]]) -> _AllowedCombinationsIndex:
    rows = tuple(dict(row) for row in combinations)
    constrained = tuple(rows[0].keys()) if rows else ()
    raw_postings: dict[str, dict[str, set[int]]] = {segment_name: defaultdict(set) for segment_name in constrained}
    for row_index, row in enumerate(rows):
        for segment_name in constrained:
            raw_postings[segment_name][row[segment_name]].add(row_index)
    postings: dict[str, dict[str, frozenset[int]]] = {
        segment_name: {target_id: frozenset(indices) for target_id, indices in target_map.items()}
        for segment_name, target_map in raw_postings.items()
    }
    return _AllowedCombinationsIndex(
        rows=rows,
        constrained=constrained,
        postings=postings,
        all_row_ids=frozenset(range(len(rows))),
    )


def _joint_call(
    segments: Sequence[_RuntimeSegment],
    calls: Mapping[str, SegmentCall],
    combinations: _AllowedCombinationsIndex | Sequence[Mapping[str, str]] | None,
) -> JointCall:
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

    combo_index = (
        combinations
        if isinstance(combinations, _AllowedCombinationsIndex)
        else _build_combinations_index(combinations)
    )
    if not combo_index.rows:
        return JointCall("none", "disallowed_combination", None, 0)

    required_by_name = {segment.compiled.name: segment.compiled.required for segment in segments}
    sets_to_intersect: list[frozenset[int] | set[int]] = []
    for segment_name in combo_index.constrained:
        if segment_name not in calls:
            continue
        call = calls[segment_name]
        if call.status == "missing" and not required_by_name[segment_name]:
            continue
        candidates = call.candidates
        if not candidates:
            return JointCall("none", "disallowed_combination", None, 0)
        seg_postings = combo_index.postings[segment_name]
        if len(candidates) == 1:
            posting = seg_postings.get(candidates[0])
            if not posting:
                return JointCall("none", "disallowed_combination", None, 0)
            sets_to_intersect.append(posting)
        else:
            union_ids: set[int] = set()
            for candidate in candidates:
                posting = seg_postings.get(candidate)
                if posting:
                    union_ids.update(posting)
            if not union_ids:
                return JointCall("none", "disallowed_combination", None, 0)
            sets_to_intersect.append(union_ids)

    compatible_ids: frozenset[int] | set[int]
    if not sets_to_intersect:
        compatible_ids = combo_index.all_row_ids
    elif len(sets_to_intersect) == 1:
        compatible_ids = sets_to_intersect[0]
    else:
        sets_to_intersect.sort(key=len)
        intersected = set(sets_to_intersect[0])
        for other in sets_to_intersect[1:]:
            intersected.intersection_update(other)
            if not intersected:
                return JointCall("none", "disallowed_combination", None, 0)
        compatible_ids = intersected

    if not compatible_ids:
        return JointCall("none", "disallowed_combination", None, 0)
    if len(compatible_ids) > 1:
        return JointCall("ambiguous", "multiple_allowed_combinations", None, len(compatible_ids))

    resolved = dict(combo_index.rows[next(iter(compatible_ids))])
    for segment in segments:
        name = segment.compiled.name
        if name not in resolved and len(calls[name].candidates) == 1:
            resolved[name] = calls[name].candidates[0]
        elif name not in resolved and segment.compiled.required:
            return JointCall("ambiguous", "unconstrained_required_segment_ambiguous", None, 1)
    return JointCall("unique", "allowed_combination_rescue", resolved, 1)


def _load_allowed_combinations(
    plan: CompiledAssay,
    segments: Sequence[_RuntimeSegment],
) -> _AllowedCombinationsIndex | None:
    if plan.allowed_combinations is None:
        return None
    path = Path(plan.allowed_combinations)
    delimiter = "," if path.suffix.lower() == ".csv" else "\t"
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=delimiter)
        if reader.fieldnames is None:
            raise AssayScriptError("allowed combinations have no header")
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise AssayScriptError("allowed combinations contain duplicate segment columns")
        target_ids = {segment.compiled.name: set(segment.target_ids) for segment in segments}
        combinations = []
        for row_index, row in enumerate(reader, start=2):
            normalized = {name: str(value or "").strip() for name, value in row.items()}
            if any(not value for value in normalized.values()):
                raise AssayScriptError(f"allowed combinations row {row_index} contains an empty target")
            for segment_name, target_id in normalized.items():
                if segment_name not in target_ids:
                    raise AssayScriptError(
                        f"allowed combinations row {row_index} references unknown segment {segment_name}"
                    )
                if target_id not in target_ids[segment_name]:
                    raise AssayScriptError(
                        f"allowed combinations row {row_index} references unknown "
                        f"{segment_name} target {target_id}"
                    )
            combinations.append(normalized)
    return _build_combinations_index(combinations)


def _distance(left: str, right: str, metric: str, limit: int) -> int:
    if metric == "hamming":
        if len(left) != len(right):
            return limit + 1
        return sum(a != b for a, b in zip(left, right))
    if abs(len(left) - len(right)) > limit:
        return limit + 1
    previous = list(range(len(right) + 1))
    for i, left_base in enumerate(left, start=1):
        current = [i]
        row_min = i
        for j, right_base in enumerate(right, start=1):
            value = min(current[j - 1] + 1, previous[j] + 1, previous[j - 1] + (left_base != right_base))
            current.append(value)
            row_min = min(row_min, value)
        if row_min > limit:
            return limit + 1
        previous = current
    return previous[-1]


def _assignment_fields(segments: Sequence[_RuntimeSegment]) -> list[str]:
    fields = ["read_id", "status", "reason", "combination", "compatible_combinations"]
    for segment in segments:
        name = segment.compiled.name
        fields.extend(
            [
                f"{name}_status",
                f"{name}_reason",
                f"{name}_target",
                f"{name}_observed",
                f"{name}_distance",
                f"{name}_candidates",
                f"{name}_start",
                f"{name}_orientation",
            ]
        )
    return fields


def _assignment_row(
    read_id: str,
    joint: JointCall,
    calls: Mapping[str, SegmentCall],
    segments: Sequence[_RuntimeSegment],
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "read_id": read_id,
        "status": joint.status,
        "reason": joint.reason,
        "combination": _combination_key(joint.combination),
        "compatible_combinations": joint.compatible_combinations,
    }
    for segment in segments:
        name = segment.compiled.name
        call = calls[name]
        resolved_target = joint.combination.get(name) if joint.combination else call.target_id
        row.update(
            {
                f"{name}_status": call.status,
                f"{name}_reason": call.reason,
                f"{name}_target": resolved_target or "",
                f"{name}_observed": call.observed,
                f"{name}_distance": "" if call.best_distance is None else call.best_distance,
                f"{name}_candidates": ";".join(call.candidates),
                f"{name}_start": "" if call.extraction_start is None else call.extraction_start,
                f"{name}_orientation": call.orientation or "",
            }
        )
    return row


def _combination_key(combination: Mapping[str, str] | None) -> str:
    if not combination:
        return ""
    return "|".join(f"{name}={target}" for name, target in sorted(combination.items()))


def _canonical_read_id(read_id: str) -> str:
    return read_id[:-2] if read_id.endswith(("/1", "/2")) else read_id


def _reverse_complement(sequence: str) -> str:
    return sequence.upper().translate(_REVERSE_COMPLEMENT_TABLE)[::-1]


def _verify_fingerprint(path: Path, expected: str, label: str) -> None:
    if not path.is_file():
        raise AssayScriptError(f"{label} does not exist: {path}")
    observed = _sha256(path)
    if observed != expected:
        raise AssayScriptError(f"{label} fingerprint changed: expected {expected}, observed {observed}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
