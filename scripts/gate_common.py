"""Shared helpers for DotMatch assay gate scripts."""

from __future__ import annotations

import argparse
import csv
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
Row = dict[str, str]
RowCheck = tuple[Callable[[Row], bool], str]
PublicRowsCheck = Callable[[list[Row], list[str]], None]


def read_rows(path: Path) -> list[Row]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def as_int(row: Row, key: str) -> int:
    try:
        return int(row.get(key) or 0)
    except ValueError:
        return 0


def positive_int(key: str, message: str) -> RowCheck:
    return (lambda row: as_int(row, key) > 0, message)


def command_contains(needle: str, message: str) -> RowCheck:
    return (lambda row: needle in row.get("command", ""), message)


@dataclass(frozen=True)
class SmokeGateConfig:
    tool: str
    workflow: str
    missing_message: str
    mismatch_message: str
    checks: tuple[RowCheck, ...]
    require_all_validated: bool = True


@dataclass(frozen=True)
class PublicGateConfig:
    workflow: str
    dataset_label: str
    public_label: str
    baseline_tool: str
    baseline_label: str
    benchmark_script: str
    assigned_unique_message: str
    window_message: str
    allowed_statuses: frozenset[str] = frozenset({"supported"})
    require_metric: bool = False
    check_k1_assigned_unique: bool = False
    expected_window: tuple[str, str] | None = None
    window_check_all_rows: bool = False
    metadata_check_all_rows: bool = False
    pre_checks: tuple[PublicRowsCheck, ...] = ()


@dataclass(frozen=True)
class ReportGateConfig:
    label: str
    required_phrases: tuple[str, ...]


@dataclass(frozen=True)
class GateCliConfig:
    description: str
    smoke_banner: str
    public_banner: str
    always_public: bool = False
    public_help: str | None = None


def run_row_gate(rows: list[Row], failures: list[str], config: SmokeGateConfig) -> None:
    passing = [
        row for row in rows
        if row.get("tool") == config.tool
        and row.get("workflow") == config.workflow
        and row.get("status") == "smoke"
        and row.get("exit_code") == "0"
    ]
    if not passing:
        failures.append(config.missing_message)
        return
    if any(as_int(row, "validation_mismatches") != 0 for row in passing):
        failures.append(config.mismatch_message)
    validated = [row for row in passing if as_int(row, "validation_mismatches") == 0]
    for predicate, message in config.checks:
        ok = (
            bool(validated) and all(predicate(row) for row in validated)
            if config.require_all_validated
            else any(predicate(row) for row in validated)
        )
        if not ok:
            failures.append(message)


def _find_public_row(rows: list[Row], config: PublicGateConfig, tool: str, k: str, metric: str) -> Row | None:
    return next(
        (
            row for row in rows
            if row.get("workflow") == config.workflow
            and row.get("status") in config.allowed_statuses
            and row.get("exit_code") == "0"
            and row.get("tool") == tool
            and row.get("k") == k
            and (not config.require_metric or row.get("metric") == metric)
        ),
        None,
    )


def _window_invalid(row: Row, expected_window: tuple[str, str] | None) -> bool:
    if expected_window is None:
        return not row.get("target_start") or not row.get("target_length")
    start, length = expected_window
    return row.get("target_start") != start or row.get("target_length") != length


def run_public_row_gate(rows: list[Row], failures: list[str], config: PublicGateConfig) -> None:
    k0 = _find_public_row(rows, config, "dotmatch_count", "0", "hamming")
    k1 = _find_public_row(rows, config, "dotmatch_count", "1", "hamming")
    exact = _find_public_row(rows, config, config.baseline_tool, "0", "exact")
    if k0 is None:
        failures.append(f"missing public {config.dataset_label} DotMatch k=0 row")
    if k1 is None:
        failures.append(f"missing public {config.dataset_label} DotMatch k=1 row")
    if exact is None:
        failures.append(f"missing public {config.dataset_label} {config.baseline_label} baseline row")
    if k0 is None or k1 is None or exact is None:
        return

    public_rows = [k0, k1, exact]
    for pre_check in config.pre_checks:
        pre_check(public_rows, failures)

    label, baseline = config.public_label, config.baseline_label
    if any(as_int(row, "validation_mismatches") != 0 for row in public_rows):
        failures.append(f"public {label} rows require zero validation mismatches")
    if any(as_int(row, "assigned_unique") <= 0 for row in (public_rows if config.check_k1_assigned_unique else [k0, exact])):
        failures.append(config.assigned_unique_message)
    if as_int(k0, "assigned_unique") != as_int(exact, "assigned_unique"):
        failures.append(f"public {label} DotMatch k=0 row must agree with the {baseline} baseline")
    if as_int(k0, "assigned_exact") != as_int(exact, "assigned_exact"):
        failures.append(f"public {label} DotMatch k=0 exact count must agree with the {baseline} baseline")
    if as_int(k1, "assigned_unique") < as_int(k0, "assigned_unique"):
        failures.append(f"public {label} k=1 row must not assign fewer reads than k=0")
    if any(_window_invalid(row, config.expected_window) for row in (public_rows if config.window_check_all_rows else [k0])):
        failures.append(config.window_message)
    if any("dotmatch count" not in row.get("command", "") for row in [k0, k1]):
        failures.append(f"public {label} DotMatch rows must record dotmatch count commands")
    if config.benchmark_script not in exact.get("command", ""):
        failures.append(f"public {label} {baseline} baseline must record the benchmark command")
    if any(not row.get("metadata") for row in (public_rows if config.metadata_check_all_rows else [k0])):
        failures.append(f"public {label} rows must record metadata path")


def run_report_gate(report: Path, failures: list[str], config: ReportGateConfig) -> None:
    if not report.exists():
        failures.append(f"missing {config.label} report: {report}")
        return
    text = report.read_text(encoding="utf-8")
    for required in config.required_phrases:
        if required not in text:
            failures.append(f"{config.label} report must retain evidence boundary: {required}")


def run_gate_cli(
    config: GateCliConfig,
    default_csv: Path,
    default_report: Path,
    row_gate_fn: Callable[[list[Row], list[str]], None],
    public_row_gate_fn: Callable[[list[Row], list[str]], None],
    report_gate_fn: Callable[[Path, list[str]], None],
    argv: Sequence[str] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=config.description)
    parser.add_argument("--csv", default=str(default_csv))
    parser.add_argument("--report", default=str(default_report))
    parser.add_argument("--skip-report", action="store_true")
    if not config.always_public:
        parser.add_argument("--public", action="store_true", help=config.public_help)
    args = parser.parse_args(argv)

    run_public = config.always_public or args.public
    failures: list[str] = []
    rows = read_rows(Path(args.csv))
    row_gate_fn(rows, failures)
    if run_public:
        public_row_gate_fn(rows, failures)
    if not args.skip_report:
        report_gate_fn(Path(args.report), failures)

    banner = config.public_banner if run_public else config.smoke_banner
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"{banner}: FAIL")
        return 1
    print(f"{banner}: PASS")
    return 0
