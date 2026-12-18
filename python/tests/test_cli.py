import csv
import gzip
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEGACY_ENV = {**os.environ, "DOTMATCH_PYTHON_NO_DELEGATE": "1"}


def _pyproject_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, flags=re.MULTILINE)
    assert match is not None
    return match.group(1)


def test_cli_reports_package_version():
    rc = subprocess.run(
        [sys.executable, "-m", "dotmatch.cli", "--version"],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    assert rc.stdout.strip() == f"dotmatch {_pyproject_version()}"
    assert rc.stderr == ""


def test_cli_top_level_help_lists_python_namespaces():
    rc = subprocess.run(
        [sys.executable, "-m", "dotmatch.cli", "--help"],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    assert rc.stderr == ""
    assert f"DotMatch {_pyproject_version()}" in rc.stdout
    assert "Workflow namespaces:" in rc.stdout
    assert "  assay" in rc.stdout
    assert "  barcode" in rc.stdout
    assert "  panel" in rc.stdout
    assert "dotmatch citation" in rc.stdout
    assert "dotmatch manual" in rc.stdout
    assert "Choose by task:" in rc.stdout
    assert "CRISPR guide counting" in rc.stdout
    assert "Inline barcode demultiplexing" in rc.stdout
    assert "Feature-barcode assignment" in rc.stdout
    assert "Perturb-seq guide capture" in rc.stdout
    assert "Barcode panel design or checking" in rc.stdout
    assert "Known-target FASTQ matching" in rc.stdout
    assert "dotmatch capabilities --json" in rc.stdout
    assert "Hamming k=2/k=3 safety" in rc.stdout
    assert "Packaging note:" not in rc.stdout


def test_cli_manual_prints_terminal_reference():
    rc = subprocess.run(
        [sys.executable, "-m", "dotmatch.cli", "manual"],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    assert rc.stderr == ""
    assert "DotMatch Manual" in rc.stdout
    assert f"Version: {_pyproject_version()}" in rc.stdout
    assert "SYNOPSIS" in rc.stdout
    assert "COMMAND GROUPS" in rc.stdout
    assert "ASSIGNMENT MODEL" in rc.stdout
    assert "barcode autopsy" in rc.stdout
    assert "dotmatch <command> --help" in rc.stdout


def test_cli_manual_rejects_extra_args():
    rc = subprocess.run(
        [sys.executable, "-m", "dotmatch.cli", "manual", "count"],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 2
    assert rc.stdout == ""
    assert rc.stderr.strip() == "usage: dotmatch manual"


def test_cli_capabilities_json_routes_supported_intents():
    rc = subprocess.run(
        [sys.executable, "-m", "dotmatch.cli", "capabilities", "--json"],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    assert rc.stderr == ""
    payload = json.loads(rc.stdout)
    assert payload["generated_for_version"] == _pyproject_version()
    intents = {intent["id"]: intent for intent in payload["intents"]}
    assert {
        "crispr-guide-counting",
        "inline-barcode-demultiplexing",
        "feature-barcode-assignment",
        "perturb-seq-guide-capture",
        "barcode-panel-design",
        "known-target-fastq-matching",
    } <= set(intents)
    for intent in intents.values():
        assert intent["command"].startswith(intent["entrypoint"])
        assert intent["inputs"]
        assert intent["outputs"]
        assert intent["limitations"]


def test_cli_capabilities_human_output_is_concise():
    rc = subprocess.run(
        [sys.executable, "-m", "dotmatch.cli", "capabilities"],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    assert "capability routes" in rc.stdout
    assert "crispr-guide-counting" in rc.stdout
    assert "Start: dotmatch crispr-count" in rc.stdout
    assert "Machine-readable form: dotmatch capabilities --json" in rc.stdout


def test_cli_capabilities_rejects_unknown_option():
    rc = subprocess.run(
        [sys.executable, "-m", "dotmatch.cli", "capabilities", "--yaml"],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 2
    assert rc.stdout == ""
    assert rc.stderr.strip() == "usage: dotmatch capabilities [--json]"


def test_cli_reports_citation_text():
    rc = subprocess.run(
        [sys.executable, "-m", "dotmatch.cli", "citation"],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    assert rc.stderr == ""
    assert f"Software release: v{_pyproject_version()}" in rc.stdout
    assert "O'Toole D. DotMatch: deterministic known-target short-DNA assignment for sequencing workflows." in rc.stdout
    assert "Citation metadata: CITATION.cff" in rc.stdout
    assert "DOI: 10.5281/zenodo.20541628" in rc.stdout
    assert "https://doi.org/10.5281/zenodo.20541628" in rc.stdout


def _write_fixture_files(tmp_path: Path):
    targets = tmp_path / "targets.tsv"
    targets.write_text(
        "target_id\ttarget_seq\tgene\n"
        "guide_1\tACGT\tTP53\n"
        "guide_2\tTTTT\tBRCA1\n"
        "guide_3\tGGGG\tMYC\n",
        encoding="utf-8",
    )
    reads = tmp_path / "reads.fastq"
    reads.write_text(
        "@exact\n"
        "ACGT\n"
        "+\n"
        "IIII\n"
        "@sub\n"
        "ACGA\n"
        "+\n"
        "IIII\n"
        "@none\n"
        "CCCC\n"
        "+\n"
        "IIII\n",
        encoding="utf-8",
    )
    return targets, reads


def test_count_writes_counts_assignments_and_summary(tmp_path):
    targets, reads = _write_fixture_files(tmp_path)
    counts = tmp_path / "counts.tsv"
    assignments = tmp_path / "assignments.tsv"
    summary = tmp_path / "summary.json"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "count",
            "--targets",
            str(targets),
            "--reads",
            str(reads),
            "--target-start",
            "0",
            "--target-length",
            "4",
            "--k",
            "1",
            "--out",
            str(counts),
            "--assignments",
            str(assignments),
            "--summary",
            str(summary),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    count_lines = counts.read_text(encoding="utf-8").splitlines()
    assert count_lines[0].startswith("target_id\ttarget_seq\tgene")
    assert "guide_1\tACGT\tTP53\t1\t1\t0\t0\t0\t2\t0" in count_lines

    assignment_text = assignments.read_text(encoding="utf-8")
    assert "exact\tACGT\tguide_1\tACGT\t0\tunique" in assignment_text
    assert "sub\tACGA\tguide_1\tACGT\t1\tunique" in assignment_text

    summary_data = json.loads(summary.read_text(encoding="utf-8"))
    assert summary_data["total_reads"] == 3
    assert summary_data["assigned_unique"] == 2
    assert summary_data["unmatched"] == 1


def test_count_reads_gzipped_fastq(tmp_path):
    targets, reads = _write_fixture_files(tmp_path)
    gz_reads = tmp_path / "reads.fastq.gz"
    with gzip.open(gz_reads, "wt", encoding="utf-8") as fh:
        fh.write(reads.read_text(encoding="utf-8"))
    counts = tmp_path / "counts.tsv"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "count",
            "--targets",
            str(targets),
            "--reads",
            str(gz_reads),
            "--target-length",
            "4",
            "--out",
            str(counts),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    assert "guide_1\tACGT\tTP53\t1\t1" in counts.read_text(encoding="utf-8")


def test_count_reads_csv_targets(tmp_path):
    targets = tmp_path / "targets.csv"
    targets.write_text("target_id,target_seq,gene\nguide_1,ACGT,TP53\nguide_2,TTTT,BRCA1\n", encoding="utf-8")
    reads = tmp_path / "reads.fastq"
    reads.write_text("@r1\nACGT\n+\nIIII\n@r2\nTTTT\n+\nIIII\n", encoding="utf-8")
    counts = tmp_path / "counts.tsv"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "count",
            "--targets",
            str(targets),
            "--reads",
            str(reads),
            "--target-length",
            "4",
            "--out",
            str(counts),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    text = counts.read_text(encoding="utf-8")
    assert "guide_1\tACGT\tTP53\t1\t0\t0\t0\t0\t1\t0" in text
    assert "guide_2\tTTTT\tBRCA1\t1\t0\t0\t0\t0\t1\t0" in text


def test_count_can_filter_low_quality_posterior_calls(tmp_path):
    targets = tmp_path / "targets.tsv"
    targets.write_text(
        "target_id\ttarget_seq\tgene\n"
        "guide_1\tACGT\tTP53\n"
        "guide_2\tACGA\tBRCA1\n",
        encoding="utf-8",
    )
    reads = tmp_path / "reads.fastq"
    reads.write_text("@weak\nACGT\n+\nIII#\n", encoding="utf-8")
    counts = tmp_path / "counts.tsv"
    assignments = tmp_path / "assignments.tsv"
    summary = tmp_path / "summary.json"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "count",
            "--targets",
            str(targets),
            "--reads",
            str(reads),
            "--target-length",
            "4",
            "--k",
            "0",
            "--out",
            str(counts),
            "--assignments",
            str(assignments),
            "--summary",
            str(summary),
            "--ambiguous",
            "report",
            "--posterior-min",
            "0.95",
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    summary_data = json.loads(summary.read_text(encoding="utf-8"))
    assert summary_data["assigned_unique"] == 0
    assert summary_data["ambiguous"] == 1
    assert summary_data["posterior_filtered"] == 1
    assignment_lines = assignments.read_text(encoding="utf-8").splitlines()
    assert assignment_lines[0].endswith("\tposterior\tsecond_posterior")
    assert "\tposterior_ambiguous\t" in assignment_lines[1]


def test_count_rejects_fastq_quality_length_mismatch(tmp_path):
    targets, _reads = _write_fixture_files(tmp_path)
    reads = tmp_path / "bad.fastq"
    reads.write_text("@r1\nACGT\n+\nIII\n", encoding="utf-8")
    counts = tmp_path / "counts.tsv"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "count",
            "--targets",
            str(targets),
            "--reads",
            str(reads),
            "--target-length",
            "4",
            "--out",
            str(counts),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 2
    assert "sequence and quality lengths differ" in rc.stderr
    assert not counts.exists()


def test_count_rejects_invalid_window_and_batch_options(tmp_path):
    targets, reads = _write_fixture_files(tmp_path)
    cases = [
        ["--target-start", "-1", "--target-length", "4"],
        ["--target-length", "0"],
        ["--target-length", "4", "--batch-size", "0"],
    ]

    for index, extra in enumerate(cases):
        rc = subprocess.run(
            [
                sys.executable,
                "-m",
                "dotmatch.cli",
                "count",
                "--targets",
                str(targets),
                "--reads",
                str(reads),
                "--out",
                str(tmp_path / f"counts_{index}.tsv"),
                *extra,
            ],
            check=False,
            env=LEGACY_ENV,
            text=True,
            capture_output=True,
        )

        assert rc.returncode == 2


def test_audit_targets_reports_k1_unsafe_pairs(tmp_path):
    targets = tmp_path / "targets.tsv"
    targets.write_text("a\tACGT\nb\tACGA\nc\tTTTT\n", encoding="utf-8")
    pairs = tmp_path / "pairs.tsv"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "audit-targets",
            "--targets",
            str(targets),
            "--k",
            "1",
            "--out",
            str(pairs),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    summary = json.loads(rc.stdout)
    assert summary["unsafe_for_k"] is True
    assert summary["pairs_within_k"] == 1
    assert "a\tACGT\tb\tACGA\t1" in pairs.read_text(encoding="utf-8")


def _write_barcode_fixture(tmp_path: Path):
    barcodes = tmp_path / "barcodes.tsv"
    barcodes.write_text("barcode_id\tbarcode_seq\ns1\tACGT\ns2\tTTTT\n", encoding="utf-8")
    reads = tmp_path / "reads.fastq"
    reads.write_text(
        "@r1\nNACGTAAAA\n+\nIIIIIIIII\n"
        "@r2\nNTTTTAAAA\n+\nIIIIIIIII\n"
        "@r3\nNGGGGAAAA\n+\nIIIIIIIII\n",
        encoding="utf-8",
    )
    return barcodes, reads


def test_barcode_infer_reports_best_offset(tmp_path):
    barcodes, reads = _write_barcode_fixture(tmp_path)
    out = tmp_path / "offset_scan.tsv"
    summary = tmp_path / "infer.json"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "barcode",
            "infer",
            "--barcodes",
            str(barcodes),
            "--reads",
            str(reads),
            "--scan-starts",
            "0:3",
            "--barcode-length",
            "4",
            "--sample-reads",
            "100",
            "--out",
            str(out),
            "--summary",
            str(summary),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    rows = list(csv.DictReader(out.open(encoding="utf-8"), delimiter="\t"))
    assert rows[0]["start"] == "1"
    assert rows[0]["assignment_rate"] == "0.66666667"
    data = json.loads(summary.read_text(encoding="utf-8"))
    assert data["recommended_start"] == 1
    assert data["warnings"] == []


def test_barcode_wrappers_reject_invalid_numeric_options_before_native(tmp_path):
    barcodes, reads = _write_barcode_fixture(tmp_path)
    fake_native = tmp_path / "dotmatch-native"
    native_log = tmp_path / "native.log"
    fake_native.write_text(
        "#!/bin/sh\n"
        "printf '%s\\n' \"$*\" >> '" + str(native_log) + "'\n"
        "exit 0\n",
        encoding="utf-8",
    )
    fake_native.chmod(0o755)
    env = {**LEGACY_ENV, "DOTMATCH_NATIVE_CLI": str(fake_native)}
    cases = [
        [
            "barcode",
            "audit",
            "--barcodes",
            str(barcodes),
            "--k",
            "-1",
            "--out-dir",
            str(tmp_path / "audit"),
        ],
        [
            "barcode",
            "demux",
            "--barcodes",
            str(barcodes),
            "--reads",
            str(reads),
            "--barcode-start",
            "-1",
            "--barcode-length",
            "4",
            "--out-dir",
            str(tmp_path / "demux_start"),
        ],
        [
            "barcode",
            "demux",
            "--barcodes",
            str(barcodes),
            "--reads",
            str(reads),
            "--barcode-start",
            "0",
            "--barcode-length",
            "0",
            "--out-dir",
            str(tmp_path / "demux_length"),
        ],
        [
            "barcode",
            "count",
            "--barcodes",
            str(barcodes),
            "--reads",
            str(reads),
            "--barcode-start",
            "-1",
            "--barcode-length",
            "4",
            "--out",
            str(tmp_path / "count_start.tsv"),
        ],
        [
            "barcode",
            "count",
            "--barcodes",
            str(barcodes),
            "--reads",
            str(reads),
            "--barcode-start",
            "0",
            "--barcode-length",
            "0",
            "--out",
            str(tmp_path / "count_length.tsv"),
        ],
    ]

    for argv in cases:
        rc = subprocess.run(
            [sys.executable, "-m", "dotmatch.cli", *argv],
            check=False,
            env=env,
            text=True,
            capture_output=True,
        )

        assert rc.returncode == 2

    assert not native_log.exists()


def test_barcode_autopsy_writes_report_and_provenance(tmp_path):
    barcodes, reads = _write_barcode_fixture(tmp_path)
    fake_native = tmp_path / "dotmatch-native"
    fake_native.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        "cmd=$1; shift\n"
        "if [ \"$cmd\" = audit ]; then\n"
        "  out=''\n"
        "  while [ $# -gt 0 ]; do [ \"$1\" = --out-dir ] && { out=$2; shift 2; } || shift; done\n"
        "  mkdir -p \"$out\"\n"
        "  printf 'metric\\tvalue\\nsafe_at_k1\\tno\\nrisk_pairs_for_k1\\t1\\n' > \"$out/audit_summary.tsv\"\n"
        "  printf '{\"safe_at_k1\": false, \"risk_pairs_for_k1\": 1}\\n' > \"$out/audit_summary.json\"\n"
        "  printf 'target_a\\ttarget_b\\tsequence_a\\tsequence_b\\tdistance\\n' > \"$out/collision_pairs.tsv\"\n"
        "  printf 'target_id\\tsequence\\tsafe_at_k1\\n' > \"$out/target_safety.tsv\"\n"
        "elif [ \"$cmd\" = demux ]; then\n"
        "  out=''; summary=''; assignments=''; ambiguous=''; unmatched=''\n"
        "  while [ $# -gt 0 ]; do\n"
        "    case \"$1\" in\n"
        "      --out-dir) out=$2; shift 2 ;;\n"
        "      --summary) summary=$2; shift 2 ;;\n"
        "      --assignments) assignments=$2; shift 2 ;;\n"
        "      --ambiguous-out) ambiguous=$2; shift 2 ;;\n"
        "      --unmatched-out) unmatched=$2; shift 2 ;;\n"
        "      *) shift ;;\n"
        "    esac\n"
        "  done\n"
        "  mkdir -p \"$out\"\n"
        "  printf '{\"total_reads\": 3, \"assigned_unique\": 2, \"assigned_exact\": 2, \"assigned_corrected\": 0, \"ambiguous\": 0, \"unmatched\": 1, \"invalid\": 0}\\n' > \"$summary\"\n"
        "  printf 'read_id\\tobserved_barcode\\tstatus\\n' > \"$assignments\"\n"
        "  printf '' > \"$ambiguous\"\n"
        "  printf '@r3\\nNGGGGAAAA\\n+\\nIIIIIIIII\\n' > \"$unmatched\"\n"
        "  printf '@r1\\nNACGTAAAA\\n+\\nIIIIIIIII\\n' > \"$out/s1.fastq\"\n"
        "elif [ \"$cmd\" = inspect-unmatched ]; then\n"
        "  out=''\n"
        "  while [ $# -gt 0 ]; do [ \"$1\" = --out ] && { out=$2; shift 2; } || shift; done\n"
        "  printf 'sequence\\tcount\\toffset_hint\\tlow_quality_count\\tadapter_hint\\treverse_complement_nearest\\tnearest_target\\tnearest_distance\\tdiagnosis\\nGGGG\\t1\\t0\\t0\\t\\t\\ts1\\t4\\tno_match\\n' > \"$out\"\n"
        "fi\n",
        encoding="utf-8",
    )
    fake_native.chmod(0o755)
    out_dir = tmp_path / "autopsy"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "barcode",
            "autopsy",
            "--barcodes",
            str(barcodes),
            "--reads",
            str(reads),
            "--scan-starts",
            "0:3",
            "--barcode-length",
            "4",
            "--k-values",
            "0,1",
            "--out-dir",
            str(out_dir),
        ],
        check=False,
        env={**LEGACY_ENV, "DOTMATCH_NATIVE_CLI": str(fake_native)},
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    assert (out_dir / "report.html").exists()
    assert (out_dir / "report.md").exists()
    assert (out_dir / "offset_scan.tsv").exists()
    assert (out_dir / "collision_graph.tsv").exists()
    assert (out_dir / "correction_safety.tsv").exists()
    assert (out_dir / "findings.tsv").exists()
    assert (out_dir / "provenance.json").exists()
    finding_rows = list(csv.DictReader((out_dir / "findings.tsv").open(encoding="utf-8"), delimiter="\t"))
    assert finding_rows
    assert {"finding", "severity", "evidence", "meaning", "next_action"} <= set(finding_rows[0])
    assert {row["finding"] for row in finding_rows} >= {"high_no_match_rate", "unsafe_one_edit_correction"}
    report = (out_dir / "report.md").read_text(encoding="utf-8")
    assert "Barcode Troubleshooting Report" in report
    assert "Speed is reported only after the comparator settings are documented." in report
    assert "Decision Summary" in report
    assert "QC Checklist" in report
    assert "Exact command provenance is recorded in `provenance.json`." in report
    assert "Findings" in report
    assert "What this means" in report
    assert "Next action" in report
    assert "Do not rescue ambiguous reads into either sample without changing the barcode design or assignment policy." in report


def test_barcode_autopsy_uses_inferred_numeric_length_for_auto(tmp_path):
    barcodes = tmp_path / "barcodes.tsv"
    barcodes.write_text("barcode_id\tbarcode_seq\ns1\tACGT\ns2\tTTTT\nlong\tACGTAA\n", encoding="utf-8")
    reads = tmp_path / "reads.fastq"
    reads.write_text("@r1\nNACGTAAAA\n+\nIIIIIIIII\n@r2\nNTTTTAAAA\n+\nIIIIIIIII\n", encoding="utf-8")
    fake_native = tmp_path / "dotmatch-native"
    args_log = tmp_path / "args.log"
    fake_native.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        "printf '%s\\n' \"$*\" >> '" + str(args_log) + "'\n"
        "cmd=$1; shift\n"
        "if [ \"$cmd\" = audit ]; then\n"
        "  out=''\n"
        "  while [ $# -gt 0 ]; do [ \"$1\" = --out-dir ] && { out=$2; shift 2; } || shift; done\n"
        "  mkdir -p \"$out\"\n"
        "  printf '{\"safe_at_k1\": true, \"risk_pairs_for_k1\": 0}\\n' > \"$out/audit_summary.json\"\n"
        "elif [ \"$cmd\" = demux ]; then\n"
        "  out=''; summary=''; assignments=''; ambiguous=''; unmatched=''\n"
        "  while [ $# -gt 0 ]; do\n"
        "    case \"$1\" in\n"
        "      --out-dir) out=$2; shift 2 ;;\n"
        "      --summary) summary=$2; shift 2 ;;\n"
        "      --assignments) assignments=$2; shift 2 ;;\n"
        "      --ambiguous-out) ambiguous=$2; shift 2 ;;\n"
        "      --unmatched-out) unmatched=$2; shift 2 ;;\n"
        "      *) shift ;;\n"
        "    esac\n"
        "  done\n"
        "  mkdir -p \"$out\"\n"
        "  printf '{\"total_reads\": 2, \"assigned_unique\": 2, \"assigned_exact\": 2, \"assigned_corrected\": 0, \"ambiguous\": 0, \"unmatched\": 0, \"invalid\": 0}\\n' > \"$summary\"\n"
        "  printf 'read_id\\tobserved_barcode\\tstatus\\n' > \"$assignments\"\n"
        "  printf '' > \"$ambiguous\"\n"
        "  printf '' > \"$unmatched\"\n"
        "elif [ \"$cmd\" = inspect-unmatched ]; then\n"
        "  out=''\n"
        "  while [ $# -gt 0 ]; do [ \"$1\" = --out ] && { out=$2; shift 2; } || shift; done\n"
        "  printf 'sequence\\tcount\\toffset_hint\\tlow_quality_count\\tadapter_hint\\treverse_complement_nearest\\tnearest_target\\tnearest_distance\\tdiagnosis\\n' > \"$out\"\n"
        "fi\n",
        encoding="utf-8",
    )
    fake_native.chmod(0o755)

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "barcode",
            "autopsy",
            "--barcodes",
            str(barcodes),
            "--reads",
            str(reads),
            "--scan-starts",
            "0:2",
            "--barcode-length",
            "auto",
            "--k-values",
            "0",
            "--out-dir",
            str(tmp_path / "autopsy"),
        ],
        check=False,
        env={**LEGACY_ENV, "DOTMATCH_NATIVE_CLI": str(fake_native)},
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    demux_line = next(line for line in args_log.read_text(encoding="utf-8").splitlines() if line.startswith("demux "))
    assert "--barcode-length 4 " in f"{demux_line} "
    assert "--barcode-length auto" not in demux_line


def test_validate_compares_indexed_to_scan(tmp_path):
    targets, reads = _write_fixture_files(tmp_path)
    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "validate",
            "--targets",
            str(targets),
            "--reads",
            str(reads),
            "--target-length",
            "4",
            "--k",
            "1",
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    summary = json.loads(rc.stdout)
    assert summary["oracle"] == "native_scan"
    assert summary["checked_reads"] == 3
    assert summary["mismatches"] == 0


def test_crispr_qc_writes_count_qc_report(tmp_path):
    out_json = tmp_path / "crispr_qc.json"
    out_tsv = tmp_path / "crispr_qc.tsv"
    out_html = tmp_path / "crispr_qc.html"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "crispr-qc",
            "--counts",
            str(ROOT / "examples/workflows/fixtures/expected_counts.mageck.tsv"),
            "--sample-qc",
            str(ROOT / "examples/workflows/fixtures/expected_sample_qc.tsv"),
            "--library",
            str(ROOT / "examples/workflows/fixtures/crispr_library.csv"),
            "--out",
            str(out_json),
            "--summary-tsv",
            str(out_tsv),
            "--report",
            str(out_html),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["schema_version"] == 1
    assert report["guide_count"] == 3
    assert report["sample_count"] == 2
    assert report["library"]["one_edit_collision_pairs"] == 1
    assert report["library"]["collision_radius_audited"] == 1
    assert report["library"]["safe_for_audited_radius"] is False
    assert report["library"]["safe_for_k"] is False
    assert report["samples"]["sample_a"]["assignment_rate"] == 0.0
    assert report["samples"]["sample_a"]["invalid_rate"] == 0.25
    assert report["samples"]["sample_a"]["zero_count_fraction"] == 1.0
    assert report["samples"]["sample_a"]["gini_index"] >= 0
    assert report["samples"]["sample_a"]["qc_status"] == "review"
    assert report["sample_correlations"][0]["sample_a"] == "sample_a"
    assert report["sample_correlations"][0]["sample_b"] == "sample_b"
    assert report["replicates"][0]["sample_a"] == "sample_a"
    assert report["replicates"][0]["sample_b"] == "sample_b"
    warning_codes = {warning["code"] for warning in report["warnings"]}
    assert "low_assignment_rate" in warning_codes
    assert "high_invalid_rate" in warning_codes
    assert out_tsv.read_text(encoding="utf-8").splitlines()[0].startswith("sample_id\tqc_status\t")
    html = out_html.read_text(encoding="utf-8")
    assert "<title>DotMatch CRISPR QC Report</title>" in html
    assert "Guide Library Audit" in html


def test_crispr_qc_rejects_scientifically_invalid_count_matrices(tmp_path):
    from dotmatch.cli import _read_crispr_count_matrix

    cases = [
        (
            "duplicate_sample.tsv",
            "sgRNA\tGene\tsample\tsample\nguide_a\tGENEA\t1\t2\n",
            "columns must be unique",
        ),
        (
            "duplicate_guide.tsv",
            "sgRNA\tGene\tsample\nguide_a\tGENEA\t1\nguide_a\tGENEA\t2\n",
            "duplicate guide id",
        ),
        (
            "fractional_count.tsv",
            "sgRNA\tGene\tsample\nguide_a\tGENEA\t1.5\n",
            "non-integer count",
        ),
        (
            "nonfinite_count.tsv",
            "sgRNA\tGene\tsample\nguide_a\tGENEA\tinf\n",
            "non-finite count",
        ),
        (
            "nonnumeric_count.tsv",
            "sgRNA\tGene\tsample\nguide_a\tGENEA\tNA\n",
            "non-numeric count",
        ),
    ]

    for name, text, message in cases:
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        try:
            _read_crispr_count_matrix(path)
        except ValueError as exc:
            assert message in str(exc)
        else:
            raise AssertionError(f"{name} should have been rejected")


def test_crispr_qc_rejects_scientifically_invalid_sample_qc(tmp_path):
    from dotmatch.cli import _read_sample_qc

    cases = [
        (
            "duplicate_column.tsv",
            "sample_id\tassignment_rate\tassignment_rate\nsample_a\t0.9\t0.8\n",
            "columns must be unique",
        ),
        (
            "duplicate_sample.tsv",
            "sample_id\tassignment_rate\nsample_a\t0.9\nsample_a\t0.8\n",
            "duplicate sample_id",
        ),
        (
            "negative_rate.tsv",
            "sample_id\tassignment_rate\nsample_a\t-0.1\n",
            "between 0 and 1",
        ),
        (
            "over_one_rate.tsv",
            "sample_id\tassignment_rate\nsample_a\t1.1\n",
            "between 0 and 1",
        ),
        (
            "nonfinite_rate.tsv",
            "sample_id\tassignment_rate\nsample_a\tinf\n",
            "non-finite value",
        ),
    ]

    for name, text, message in cases:
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        try:
            _read_sample_qc(path)
        except ValueError as exc:
            assert message in str(exc)
        else:
            raise AssertionError(f"{name} should have been rejected")


def test_crispr_qc_derives_assignment_rates_from_read_counts(tmp_path):
    counts = tmp_path / "counts.tsv"
    sample_qc = tmp_path / "sample_qc.tsv"
    out_json = tmp_path / "qc.json"
    counts.write_text(
        "sgRNA\tGene\tsample_a\n"
        "guide_a\tGENEA\t50\n"
        "guide_b\tGENEB\t0\n",
        encoding="utf-8",
    )
    sample_qc.write_text(
        "sample_id\ttotal_reads\tassigned_reads\tambiguous_reads\tno_match_reads\tinvalid_reads\n"
        "sample_a\t100\t75\t5\t15\t5\n",
        encoding="utf-8",
    )

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "crispr-qc",
            "--counts",
            str(counts),
            "--sample-qc",
            str(sample_qc),
            "--out",
            str(out_json),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    metrics = json.loads(out_json.read_text(encoding="utf-8"))["samples"]["sample_a"]
    assert metrics["assignment_rate"] == 0.75
    assert metrics["ambiguous_rate"] == 0.05
    assert metrics["no_match_rate"] == 0.15
    assert metrics["invalid_rate"] == 0.05


def test_crispr_qc_rejects_negative_collision_radius(tmp_path):
    out_json = tmp_path / "qc.json"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "crispr-qc",
            "--counts",
            str(ROOT / "examples/workflows/fixtures/expected_counts.mageck.tsv"),
            "--k",
            "-1",
            "--out",
            str(out_json),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 2
    assert "--k must be non-negative" in rc.stderr
    assert not out_json.exists()


def test_crispr_library_duplicate_counts_report_extra_records():
    from dotmatch.cli import Target, _crispr_library_report

    library = [
        Target("guide_a", "ACGT", "GENEA"),
        Target("guide_a", "ACGT", "GENEA"),
        Target("guide_a", "ACGT", "GENEA"),
    ]

    report = _crispr_library_report(library, 0)

    assert report["duplicate_ids"] == 2
    assert report["duplicate_sequences"] == 2


def test_crispr_library_reader_accepts_common_header_aliases(tmp_path):
    from dotmatch.cli import _read_crispr_library

    library = tmp_path / "library.csv"
    library.write_text(
        "sgRNA,sgRNA_sequence,gene_symbol\n"
        "guide_a,ACGT,GENEA\n",
        encoding="utf-8",
    )

    targets = _read_crispr_library(library)

    assert targets[0].target_id == "guide_a"
    assert targets[0].seq == "ACGT"
    assert targets[0].gene == "GENEA"


def test_crispr_qc_k2_library_safety_is_not_overclaimed(tmp_path):
    out_json = tmp_path / "crispr_qc_k2.json"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "crispr-qc",
            "--counts",
            str(ROOT / "examples/workflows/fixtures/expected_counts.mageck.tsv"),
            "--library",
            str(ROOT / "examples/workflows/fixtures/crispr_library.csv"),
            "--k",
            "2",
            "--out",
            str(out_json),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["library"]["collision_radius_audited"] == 1
    assert report["library"]["safe_for_k"] is None
    warning_codes = {warning["code"] for warning in report["warnings"]}
    assert "library_collision_audit_radius" in warning_codes


def test_crispr_qc_without_library_does_not_claim_library_safety(tmp_path):
    out_json = tmp_path / "crispr_qc_no_library.json"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "crispr-qc",
            "--counts",
            str(ROOT / "examples/workflows/fixtures/expected_counts.mageck.tsv"),
            "--out",
            str(out_json),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["status"] == "review"
    assert report["library"]["provided"] is False
    assert report["library"]["safe_for_audited_radius"] is None
    assert report["library"]["safe_for_k"] is None
    warning_codes = {warning["code"] for warning in report["warnings"]}
    assert "sample_qc_not_provided" in warning_codes
    assert "library_not_provided" in warning_codes


def test_crispr_qc_escapes_report_values(tmp_path):
    counts = tmp_path / "counts.tsv"
    sample_qc = tmp_path / "sample_qc.tsv"
    library = tmp_path / "library.csv"
    out_html = tmp_path / "qc.html"
    counts.write_text("sgRNA\tGene\tbad<script>\nguide_a\tGENEA\t1\n", encoding="utf-8")
    sample_qc.write_text(
        "sample_id\tassignment_rate\tambiguous_rate\tno_match_rate\tinvalid_rate\n"
        "bad<script>\t1\t0\t0\t0\n",
        encoding="utf-8",
    )
    library.write_text("id,gRNA.sequence,Gene\nguide_a,ACGT,GENEA\n", encoding="utf-8")

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "crispr-qc",
            "--counts",
            str(counts),
            "--sample-qc",
            str(sample_qc),
            "--library",
            str(library),
            "--report",
            str(out_html),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    html = out_html.read_text(encoding="utf-8")
    assert "bad<script>" not in html
    assert "bad&lt;script&gt;" in html


def test_crispr_namespace_qc_matches_crispr_qc_command(tmp_path):
    out_json = tmp_path / "crispr_qc.json"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "crispr",
            "qc",
            "--counts",
            str(ROOT / "examples/workflows/fixtures/expected_counts.mageck.tsv"),
            "--sample-qc",
            str(ROOT / "examples/workflows/fixtures/expected_sample_qc.tsv"),
            "--library",
            str(ROOT / "examples/workflows/fixtures/crispr_library.csv"),
            "--out",
            str(out_json),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["assay"] == "crispr_count_qc"
    assert report["library"]["one_edit_collision_pairs"] == 1


def test_crispr_namespace_infer_writes_crispr_assayspec(tmp_path):
    targets = tmp_path / "guides.tsv"
    reads = tmp_path / "reads.fastq"
    spec = tmp_path / "assay.toml"
    report = tmp_path / "inference_report.json"
    targets.write_text("guide_a\tACGT\tGENEA\nguide_b\tTTTT\tGENEB\n", encoding="utf-8")
    reads.write_text(
        "@r0\nNNACGTAAAA\n+\nIIIIIIIIII\n"
        "@r1\nNNTTTTAAAA\n+\nIIIIIIIIII\n",
        encoding="utf-8",
    )

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "crispr",
            "infer",
            "--library",
            str(targets),
            "--reads",
            str(reads),
            "--out",
            str(spec),
            "--report",
            str(report),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )

    assert rc.returncode == 0, rc.stderr
    text = spec.read_text(encoding="utf-8")
    assert 'mode = "count"' in text
    assert 'assay_type = "crispr"' in text
    assert 'start = 2' in text
    inference = json.loads(report.read_text(encoding="utf-8"))
    assert inference["status"] == "draft"
    assert inference["chosen"]["orientation"] == "forward"
    assert any("review orientation" in warning for warning in inference["warnings"])


def test_ambiguity_flags_cover_non_acgt_neighbours_and_every_k2_pair():
    from dotmatch.cli import Target, _near_target_pairs, _target_ambiguity_flags

    def targets(*seqs):
        return [Target(f"t{i}", seq) for i, seq in enumerate(seqs)]

    assert _target_ambiguity_flags(targets("ACGTACGT", "ACGTACGN"), 1) == [1, 1]
    assert _target_ambiguity_flags(targets("AAAAAAAA", "AAAAAACC", "CCAAAAAA"), 2) == [1, 1, 1]
    assert list(_near_target_pairs(targets("ACGN", "ACGR"), 1)) == [(0, 1, 1)]


def test_crispr_namespace_help_and_approve_forwarding(monkeypatch):
    from dotmatch import cli

    help_rc = subprocess.run(
        [sys.executable, "-m", "dotmatch.cli", "crispr", "--help"],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )
    assert help_rc.returncode == 0, help_rc.stderr
    assert "approve" in help_rc.stdout
    assert "--link-reads" in help_rc.stdout

    qs_help_rc = subprocess.run(
        [sys.executable, "-m", "dotmatch.cli", "crispr", "quickstart", "--help"],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )
    assert qs_help_rc.returncode == 0, qs_help_rc.stderr
    assert "--link-reads" in qs_help_rc.stdout

    calls: list[list[str]] = []
    monkeypatch.setattr(cli, "command_assay", lambda argv: calls.append(list(argv)) or 0)
    assert cli.command_crispr_namespace(["approve", "proj/assay.toml", "--show", "--force"]) == 0
    assert calls == [["approve", "proj/assay.toml", "--show", "--force"]]
    calls.clear()
    assert cli.command_crispr_namespace(["approve", "proj/assay.toml", "--start"]) == 0
    assert calls == [["approve", "proj/assay.toml", "--start"]]


def test_crispr_qc_and_barcode_html_reports_use_shared_shell_and_scroll(tmp_path):
    from dotmatch._html_report import STATIC_REPORT_CSP
    from dotmatch.cli import _write_barcode_autopsy_reports, _write_crispr_qc_html

    qc_html_path = tmp_path / "crispr_qc.html"
    _write_crispr_qc_html(
        {
            "status": "warning",
            "interpretation": "One sample has low coverage.",
            "samples": {
                "sample_1": {
                    "qc_status": "warning",
                    "assignment_rate": 0.91,
                    "coverage_fraction": 0.72,
                    "zero_count_fraction": 0.28,
                    "gini_index": 0.41,
                    "top_1pct_fraction": 0.08,
                }
            },
            "library": {"guide_count": 100},
            "warnings": [{"code": "low_coverage", "message": "Coverage below threshold."}],
        },
        qc_html_path,
    )
    qc_html = qc_html_path.read_text(encoding="utf-8")
    assert '<html lang="en">' in qc_html
    assert '<meta name="viewport" content="width=device-width,initial-scale=1">' in qc_html
    assert f'<meta http-equiv="Content-Security-Policy" content="{STATIC_REPORT_CSP}">' in qc_html
    assert '<div class="scroll"' in qc_html
    assert '<span class="pill warn">warning</span>' in qc_html

    barcode_dir = tmp_path / "barcode_report"
    barcode_dir.mkdir()
    (barcode_dir / "summary.json").write_text(
        json.dumps(
            {
                "total_reads": 100,
                "assigned_unique": 95,
                "assigned_exact": 90,
                "assigned_corrected": 5,
                "ambiguous": 1,
                "unmatched": 4,
                "invalid": 0,
            }
        ),
        encoding="utf-8",
    )
    _write_barcode_autopsy_reports(
        barcode_dir,
        {
            "inference": {
                "status": "ready",
                "recommended_start": 0,
                "recommended_length": 8,
                "assignment_rate": 0.95,
                "warnings": [],
            },
            "commands": [{"argv": ["dotmatch", "demux", "--k", "0"]}],
            "artifacts": ["report.html"],
        },
    )
    barcode_html = (barcode_dir / "report.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in barcode_html
    assert '<meta name="viewport" content="width=device-width,initial-scale=1">' in barcode_html
    assert f'<meta http-equiv="Content-Security-Policy" content="{STATIC_REPORT_CSP}">' in barcode_html
    assert "Barcode Troubleshooting Report" in barcode_html


def test_python_fallback_count_and_validate_reverse_complement(tmp_path):
    targets = tmp_path / "targets.tsv"
    targets.write_text("target_id\ttarget_seq\tgene\nt0\tAACCGGTA\tG0\nt1\tCCGTAAGC\tG1\n", encoding="utf-8")
    # rc(AACCGGTA)=TACCGGTT, rc(CCGTAAGC)=GCTTACGG
    reads = tmp_path / "reads.fastq"
    reads.write_text(
        "@r0\nTTACCGGTTGGG\n+\nIIIIIIIIIIII\n"
        "@r1\nTGCTAACGGGGG\n+\nIIIIIIIIIIII\n",
        encoding="utf-8",
    )
    out = tmp_path / "counts.tsv"
    assignments = tmp_path / "assignments.tsv"
    summary_path = tmp_path / "summary.json"

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "count",
            "--targets",
            str(targets),
            "--reads",
            str(reads),
            "--target-start",
            "1",
            "--target-length",
            "8",
            "--k",
            "1",
            "--reverse-complement",
            "--out",
            str(out),
            "--assignments",
            str(assignments),
            "--summary",
            str(summary_path),
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )
    assert rc.returncode == 0, rc.stderr
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["reverse_complement"] is True
    assert summary["assigned_exact"] == 1
    assert summary["assigned_corrected"] == 1
    count_lines = out.read_text(encoding="utf-8").splitlines()
    assert count_lines[1].startswith("t0\tAACCGGTA\tG0\t1\t0\t0\t0\t0\t1\t")
    assert count_lines[2].startswith("t1\tCCGTAAGC\tG1\t0\t1\t0\t0\t0\t1\t")
    assign_lines = assignments.read_text(encoding="utf-8").splitlines()
    assert "\tt0\tAACCGGTA\t0\tunique\t" in assign_lines[1]
    assert "\tt1\tCCGTAAGC\t1\tunique\t" in assign_lines[2]

    val_rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "validate",
            "--targets",
            str(targets),
            "--reads",
            str(reads),
            "--target-start",
            "1",
            "--target-length",
            "8",
            "--k",
            "1",
            "--reverse-complement",
        ],
        check=False,
        env=LEGACY_ENV,
        text=True,
        capture_output=True,
    )
    assert val_rc.returncode == 0, val_rc.stderr
    val_summary = json.loads(val_rc.stdout)
    assert val_summary["reverse_complement"] is True
    assert val_summary["mismatches"] == 0
    assert val_summary["checked_reads"] == 2


def test_barcode_count_forwards_reverse_complement_to_native_cli(tmp_path):
    barcodes = tmp_path / "barcodes.tsv"
    barcodes.write_text("b0\tAACCGGTA\n", encoding="utf-8")
    reads = tmp_path / "reads.fastq"
    reads.write_text("@r0\nTTACCGGTTGGG\n+\nIIIIIIIIIIII\n", encoding="utf-8")
    out = tmp_path / "counts.tsv"
    args_log = tmp_path / "native_args.log"
    fake_native = tmp_path / "fake_dotmatch"
    fake_native.write_text(
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >> "{args_log}"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    fake_native.chmod(0o755)
    env = dict(LEGACY_ENV)
    env["DOTMATCH_NATIVE_CLI"] = str(fake_native)

    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotmatch.cli",
            "barcode",
            "count",
            "--barcodes",
            str(barcodes),
            "--reads",
            str(reads),
            "--barcode-start",
            "1",
            "--barcode-length",
            "8",
            "--k",
            "1",
            "--reverse-complement",
            "--out",
            str(out),
        ],
        check=False,
        env=env,
        text=True,
        capture_output=True,
    )
    assert rc.returncode == 0, rc.stderr
    logged = args_log.read_text(encoding="utf-8")
    assert "--reverse-complement" in logged

