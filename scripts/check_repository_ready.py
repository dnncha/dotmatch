#!/usr/bin/env python3

import argparse
import hashlib
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MULTI_JOB_READ_ONLY_WORKFLOWS = ("release.yml", "pages.yml")

REQUIRED_FILES = [
    "README.md",
    "CHANGELOG.md",
    "LICENSE",
    "NOTICE",
    "CITATION.cff",
    "codemeta.json",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "SECURITY.md",
    "SUPPORT.md",
    "TRADEMARKS.md",
    "pyproject.toml",
    "package.json",
    "MANIFEST.in",
    "setup.py",
    ".gitignore",
    ".gitattributes",
    ".editorconfig",
    ".github/workflows/ci.yml",
    ".github/workflows/codeql.yml",
    ".github/workflows/pages.yml",
    ".github/workflows/release.yml",
    ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/ISSUE_TEMPLATE/bug_report.yml",
    ".github/ISSUE_TEMPLATE/feature_request.yml",
    ".github/ISSUE_TEMPLATE/benchmark_evidence.yml",
    ".zenodo.json",
    "docs/scientific-claims.md",
    "docs/scientific-readiness.json",
    "docs/assay-evidence.json",
    "docs/distribution-release.json",
    "docs/workflow-adoption.json",
    "docs/release-process.md",
    "docs/methods-and-citation.md",
    "docs/native-comparator-scope.md",
    "docs/packaging.md",
    "docs/schemas.md",
    "docs/commercial-boundary.md",
    "docs/evidence-packet-v1.md",
    "examples/workflows/galaxy/dotmatch_crispr_count.xml",
    "examples/workflows/multiqc/multiqc_config.yaml",
    "examples/workflows/nf-core/README.md",
    "examples/workflows/nf-core/modules/local/dotmatch/crispr_count/main.nf",
    "examples/workflows/nf-core/modules/local/dotmatch/crispr_count/meta.yml",
    "examples/workflows/nextflow/main.nf",
    "examples/workflows/snakemake/Snakefile",
    "packaging/bioconda/meta.yaml",
    "packaging/bioconda/build.sh",
    "scripts/check_assay_evidence.py",
    "scripts/check_scientific_readiness.py",
    "scripts/check_alphabet_policy.py",
    "scripts/check_citation_metadata.py",
    "scripts/check_distribution_channels.py",
    "scripts/check_distribution_record.py",
    "scripts/check_oci_manifest.py",
    "scripts/check_bioconda_recipe.py",
    "scripts/check_native_comparator_scope.py",
    "scripts/check_workflow_adoption.py",
    "src/qdalign.c",
    "include/qdalign.h",
]

GENERATED_PATH_PARTS = {
    ".next",
    ".pytest_cache",
    "__pycache__",
    "assay_out",
    "node_modules",
    "build",
    "dist",
}

LOCAL_ABSOLUTE_PATH_PREFIXES = [
    "/" + "Users/",
    "/" + "private/tmp/",
    "/" + "var/folders/",
    "/" + "tmp/dotmatch",
]
LOCAL_ABSOLUTE_PATH_PATTERNS = [
    re.compile(re.escape(prefix.encode("utf-8")) + rb"[^,\s\"')<]*")
    for prefix in LOCAL_ABSOLUTE_PATH_PREFIXES
]

# The exact reviewed, hand-written nine-read policy fixture is allowed.
# Replacing these bytes requires a new provenance review, not a directory exemption.
APPROVED_SYNTHETIC_RAW_SHA256 = {
    "examples/assignment_sensitivity/reads.fastq":
        "cd775aa791e509ec605a8d543713e43726f6fe0b76255df54f3d46dfd0fa4475",
}

RAW_DATA_SUFFIXES = (".fastq", ".fq", ".fastq.gz", ".fq.gz", ".bam", ".bcl")
ALLOWED_RAW_DATA_PREFIXES = (
    "demo-data/",
    "examples/barcode_autopsy/failure_modes/",
    "examples/perturb_seq_gse146194/fixture/",
    "examples/workflows/fixtures/",
    "examples/workflows/galaxy/test-data/",
    "examples/workflows/nf-core/upstream/modules/nf-core/dotmatch/",
    "benchmarks/real/data/",
)
PRIVATE_DATA_MARKERS = [
    re.compile(rb"\bcustomer\b", re.IGNORECASE),
    re.compile(rb"\bpatient\b", re.IGNORECASE),
    re.compile(rb"\bPHI\b", re.IGNORECASE),
    re.compile(rb"\bproprietary\b", re.IGNORECASE),
]


@dataclass
class AuditResult:
    passed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures


def rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def in_git_worktree(root: Path) -> bool:
    return (
        subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        ).stdout.strip()
        == "true"
    )


def repository_files(root: Path) -> list[Path]:
    if in_git_worktree(root):
        proc = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        return [path for item in proc.stdout.split(b"\0") if item and (path := root / item.decode()).is_file()]

    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        parts = set(path.relative_to(root).parts)
        if parts & GENERATED_PATH_PARTS:
            continue
        files.append(path)
    return files


def check_required_files(root: Path, result: AuditResult) -> None:
    missing = [path for path in REQUIRED_FILES if not (root / path).is_file()]
    if missing:
        result.failures.extend(f"missing required file: {path}" for path in missing)
    else:
        result.passed.append("required files present")


def check_metadata(root: Path, result: AuditResult) -> None:
    try:
        codemeta = json.loads((root / "codemeta.json").read_text(encoding="utf-8"))
    except Exception as exc:
        result.failures.append(f"codemeta.json is invalid JSON: {exc}")
        return

    if codemeta.get("name") != "DotMatch":
        result.failures.append("codemeta.json name must be DotMatch")
    if "Apache-2.0" not in str(codemeta.get("license", "")):
        result.failures.append("codemeta.json must reference Apache-2.0")
    if not codemeta.get("softwareVersion"):
        result.failures.append("codemeta.json must declare softwareVersion")
    if not codemeta.get("keywords"):
        result.failures.append("codemeta.json must include discovery keywords")
    if not result.failures:
        result.passed.append("metadata files parse")


def _pyproject_version(path: Path) -> Optional[str]:
    in_project = False
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_project = line == "[project]"
            continue
        if not in_project or not line.startswith("version"):
            continue
        match = re.match(r'version\s*=\s*["\']([^"\']+)["\']', line)
        if match:
            return match.group(1)
    return None


def _cff_version(path: Path) -> Optional[str]:
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r'\s*version\s*:\s*["\']?([^"\']+)["\']?\s*$', raw_line)
        if match:
            return match.group(1).strip()
    return None


def check_release_versions(root: Path, result: AuditResult) -> None:
    versions: dict[str, Optional[str]] = {}
    try:
        versions["pyproject.toml"] = _pyproject_version(root / "pyproject.toml")
    except Exception as exc:
        result.failures.append(f"pyproject.toml version could not be read: {exc}")
    try:
        versions["package.json"] = json.loads((root / "package.json").read_text(encoding="utf-8")).get("version")
    except Exception as exc:
        result.failures.append(f"package.json version could not be read: {exc}")
    try:
        versions["codemeta.json"] = json.loads((root / "codemeta.json").read_text(encoding="utf-8")).get("version")
    except Exception as exc:
        result.failures.append(f"codemeta.json version could not be read: {exc}")
    try:
        versions["CITATION.cff"] = _cff_version(root / "CITATION.cff")
    except Exception as exc:
        result.failures.append(f"CITATION.cff version could not be read: {exc}")

    missing = [name for name, version in versions.items() if not version]
    result.failures.extend(f"{name} must declare release version" for name in missing)

    declared = {name: version for name, version in versions.items() if version}
    unique_versions = sorted(set(declared.values()))
    if len(unique_versions) > 1:
        detail = ", ".join(f"{name}={version}" for name, version in sorted(declared.items()))
        result.failures.append(f"release version mismatch: {detail}")

    readme = (root / "README.md").read_text(encoding="utf-8")
    if "v0.1.0-dev" in readme or "0.1.0-dev" in readme:
        result.failures.append("README.md must not describe the release version as dev")

    if not any("version" in failure or "README.md must not describe" in failure for failure in result.failures):
        result.passed.append("release versions aligned")


def check_evidence_docs(root: Path, result: AuditResult) -> None:
    evidence_path = root / "docs" / "scientific-claims.md"
    readiness_path = root / "docs" / "scientific-readiness.json"
    native_scope_path = root / "docs" / "native-comparator-scope.md"
    for path in [evidence_path, readiness_path, native_scope_path, root / "docs" / "release-process.md"]:
        if not path.is_file():
            result.failures.append(f"{path.relative_to(root).as_posix()} missing")
        elif not path.read_text(encoding="utf-8").strip():
            result.failures.append(f"{path.relative_to(root).as_posix()} is empty")
    if not any("docs/" in failure for failure in result.failures):
        result.passed.append("evidence and release docs present")


def check_readme_distribution_status(root: Path, result: AuditResult) -> None:
    failures_before = len(result.failures)

    if not (root / "docs" / "packaging.md").is_file():
        result.failures.append("docs/packaging.md missing")
    try:
        json.loads((root / "docs" / "distribution-release.json").read_text(encoding="utf-8"))
    except Exception as exc:
        result.failures.append(f"docs/distribution-release.json could not be parsed: {exc}")

    if len(result.failures) == failures_before:
        result.passed.append("distribution metadata present")


def check_manifest(root: Path, result: AuditResult) -> None:
    manifest = (root / "MANIFEST.in").read_text(encoding="utf-8")
    for required in ["include/qdalign.h", "src/qdalign.c"]:
        if required not in manifest:
            result.failures.append(f"MANIFEST.in must include {required}")
    if "include/qdalign.h" in manifest and "src/qdalign.c" in manifest:
        result.passed.append("sdist native sources listed")


def check_pull_request_template(root: Path, result: AuditResult) -> None:
    template = (root / ".github" / "PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")
    if "make test" not in template:
        result.failures.append("pull request template must require make test evidence")
    if "make cli-test" not in template:
        result.failures.append("pull request template must require make cli-test evidence")
    if "make python-test" not in template:
        result.failures.append("pull request template must require make python-test evidence")
    if "make pretag-ready" not in template:
        result.failures.append("pull request template must mention make pretag-ready for release-surface changes")
    if "make asan" not in template:
        result.failures.append("pull request template must mention make asan for native safety changes")
    if "make scientific-readiness-ready" not in template:
        result.failures.append("pull request template must mention make scientific-readiness-ready for claim/evidence changes")
    if "make repository-ready" not in template:
        result.failures.append(
            "pull request template must mention make repository-ready for governance/security/licensing/trademark/public-doc changes"
        )
    if not any("pull request template" in failure for failure in result.failures):
        result.passed.append("pull request template evidence checklist present")


def check_pages_workflow(root: Path, result: AuditResult) -> None:
    failures_before = len(result.failures)
    path = root / ".github" / "workflows" / "pages.yml"
    try:
        workflow = path.read_text(encoding="utf-8")
    except OSError as exc:
        result.failures.append(f".github/workflows/pages.yml could not be read: {exc}")
        return

    for fragment in [
        "actions/configure-pages@v6",
        "actions/upload-pages-artifact@v5",
        "actions/deploy-pages@v5",
        "pages: write",
        "id-token: write",
    ]:
        if fragment not in workflow:
            result.failures.append(f"pages workflow must include: {fragment}")
    if "repos/${GITHUB_REPOSITORY}/pages/deployments" in workflow:
        result.failures.append("pages workflow must use actions/deploy-pages instead of a custom deployment API call")
    if len(result.failures) == failures_before:
        result.passed.append("GitHub Pages workflow uses the supported deployment action")


def check_release_workflow(root: Path, result: AuditResult) -> None:
    path = root / ".github" / "workflows" / "release.yml"
    try:
        workflow = path.read_text(encoding="utf-8")
    except OSError as exc:
        result.failures.append(f".github/workflows/release.yml could not be read: {exc}")
        return

    if "sha256sum *.whl *.tar.gz > SHA256SUMS.txt" not in workflow:
        result.failures.append(
            "release workflow must checksum only downloadable wheel and source-distribution assets"
        )
        return
    if "sha256sum * > SHA256SUMS.txt" in workflow:
        result.failures.append("release workflow must not checksum internal build records")
        return
    result.passed.append("release checksum manifest contains only downloadable artifacts")


def _top_level_permissions_block(workflow: str) -> Optional[list[str]]:
    lines = workflow.splitlines()
    for idx, raw_line in enumerate(lines):
        match = re.match(r"^permissions\s*:(.*)$", raw_line)
        if not match:
            continue
        block: list[str] = []
        inline = match.group(1).split("#", 1)[0].strip()
        if inline:
            block.append(inline)
        for sub_line in lines[idx + 1 :]:
            stripped = sub_line.split("#", 1)[0].strip()
            if not stripped:
                continue
            if not sub_line[0].isspace():
                break
            block.append(stripped)
        return block
    return None


def check_workflow_permissions(root: Path, result: AuditResult) -> None:
    failures_before = len(result.failures)
    workflows_dir = root / ".github" / "workflows"
    if not workflows_dir.is_dir():
        result.failures.append(".github/workflows directory is missing")
        return

    workflows = sorted(workflows_dir.glob("*.yml"))
    if not workflows:
        result.failures.append(".github/workflows must contain workflow files")
        return

    for path in workflows:
        relative = rel(path, root)
        try:
            workflow = path.read_text(encoding="utf-8")
        except OSError as exc:
            result.failures.append(f"{relative} could not be read: {exc}")
            continue

        block = _top_level_permissions_block(workflow)
        if not block:
            result.failures.append(f"{relative} must declare a top-level permissions block")
            continue

        if path.name in MULTI_JOB_READ_ONLY_WORKFLOWS:
            for entry in block:
                if entry == "write-all" or re.search(r":\s*write\b", entry):
                    result.failures.append(
                        f"{relative} must not declare top-level write permissions ({entry})"
                    )

    if len(result.failures) == failures_before:
        result.passed.append("workflow token permissions are explicitly scoped")


def _strip_yaml_comment(raw_line: str) -> str:
    in_single = False
    in_double = False
    for idx, ch in enumerate(raw_line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or raw_line[idx - 1].isspace():
                return raw_line[:idx]
    return raw_line


def _unquote_yaml_scalar(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ("'", '"'):
        return cleaned[1:-1]
    return cleaned


def _line_indent(raw_line: str) -> int:
    return len(raw_line) - len(raw_line.lstrip(" "))


def _is_block_scalar_header(value: str) -> bool:
    return bool(re.fullmatch(r"[|>][+-]?\d*", value.strip()))


def _top_level_block(workflow: str, key: str) -> Optional[tuple[str, list[str]]]:
    lines = workflow.splitlines()
    pattern = re.compile(rf"^{re.escape(key)}\s*:(.*)$")
    for idx, raw_line in enumerate(lines):
        match = pattern.match(raw_line)
        if not match:
            continue
        inline = _strip_yaml_comment(match.group(1)).strip()
        block: list[str] = []
        for sub_line in lines[idx + 1 :]:
            if sub_line.strip() and not sub_line.lstrip().startswith("#") and not sub_line[0].isspace():
                break
            block.append(sub_line)
        return inline, block
    return None


def _workflow_trigger_events(workflow: str) -> set[str]:
    block = _top_level_block(workflow, "on")
    if block is None:
        return set()
    inline, lines = block
    if inline:
        if inline.startswith("[") and inline.endswith("]"):
            return {
                _unquote_yaml_scalar(item)
                for item in inline[1:-1].split(",")
                if _unquote_yaml_scalar(item)
            }
        return {_unquote_yaml_scalar(inline)}

    events: set[str] = set()
    event_indent: Optional[int] = None
    for raw_line in lines:
        cleaned = _strip_yaml_comment(raw_line)
        if not cleaned.strip():
            continue
        indent = _line_indent(cleaned)
        if event_indent is None:
            event_indent = indent
        if indent == event_indent:
            match = re.match(r"^\s*([A-Za-z0-9_-]+)\s*:", cleaned)
            if match:
                events.add(match.group(1))
    return events


def _top_level_concurrency(workflow: str) -> Optional[dict[str, str]]:
    block = _top_level_block(workflow, "concurrency")
    if block is None:
        return None
    inline, lines = block
    if inline:
        return {"group": _unquote_yaml_scalar(inline)}

    parsed: dict[str, str] = {}
    field_indent: Optional[int] = None
    for raw_line in lines:
        cleaned = _strip_yaml_comment(raw_line)
        if not cleaned.strip():
            continue
        indent = _line_indent(cleaned)
        if field_indent is None:
            field_indent = indent
        if indent == field_indent:
            match = re.match(r"^\s*([A-Za-z0-9_-]+)\s*:\s*(.*)$", cleaned)
            if match:
                parsed[match.group(1)] = _unquote_yaml_scalar(match.group(2))
    return parsed


def _parse_job_steps(step_lines: list[str]) -> tuple[list[dict[str, object]], bool]:
    steps: list[dict[str, object]] = []
    runs_pip = False
    step_indent: Optional[int] = None
    current_chunks: list[list[str]] = []

    idx = 0
    while idx < len(step_lines):
        raw_line = step_lines[idx]
        cleaned = _strip_yaml_comment(raw_line)
        if not cleaned.strip():
            if current_chunks:
                current_chunks[-1].append(raw_line)
            idx += 1
            continue
        indent = _line_indent(cleaned)
        if step_indent is None:
            if cleaned.lstrip().startswith("- "):
                step_indent = indent
            else:
                idx += 1
                continue
        if indent == step_indent and cleaned.lstrip().startswith("- "):
            current_chunks.append([raw_line])
        elif current_chunks:
            current_chunks[-1].append(raw_line)
        idx += 1

    for chunk in current_chunks:
        uses_val: Optional[str] = None
        with_map: dict[str, object] = {}
        first_line = chunk[0]
        item_indent = _line_indent(first_line)
        body_indent = item_indent + 2

        normalized: list[tuple[int, str]] = []
        first_after_dash = first_line[item_indent + 2 :]
        normalized.append((body_indent, " " * body_indent + first_after_dash))
        for line in chunk[1:]:
            normalized.append((_line_indent(line), line))

        i = 0
        while i < len(normalized):
            indent, raw = normalized[i]
            cleaned = _strip_yaml_comment(raw)
            if not cleaned.strip():
                i += 1
                continue
            if indent == body_indent:
                match = re.match(r"^\s*([A-Za-z0-9_-]+)\s*:\s*(.*)$", cleaned)
                if match:
                    key = match.group(1)
                    val = match.group(2).strip()
                    if key == "uses":
                        uses_val = _unquote_yaml_scalar(val)
                        i += 1
                        continue
                    if key == "run":
                        if _is_block_scalar_header(val):
                            i += 1
                            while i < len(normalized):
                                sub_indent, sub_raw = normalized[i]
                                if sub_raw.strip() and sub_indent <= body_indent:
                                    break
                                if "pip install" in sub_raw or "pip wheel" in sub_raw:
                                    runs_pip = True
                                i += 1
                            continue
                        if "pip install" in val or "pip wheel" in val:
                            runs_pip = True
                        i += 1
                        continue
                    if key == "with" and not val:
                        i += 1
                        with_indent: Optional[int] = None
                        while i < len(normalized):
                            sub_indent, sub_raw = normalized[i]
                            sub_cleaned = _strip_yaml_comment(sub_raw)
                            if not sub_cleaned.strip():
                                i += 1
                                continue
                            if sub_indent <= body_indent:
                                break
                            if with_indent is None:
                                with_indent = sub_indent
                            if sub_indent == with_indent:
                                sub_match = re.match(r"^\s*([A-Za-z0-9_-]+)\s*:\s*(.*)$", sub_cleaned)
                                if sub_match:
                                    w_key = sub_match.group(1)
                                    w_val = sub_match.group(2).strip()
                                    if _is_block_scalar_header(w_val):
                                        scalar_lines: list[str] = []
                                        i += 1
                                        while i < len(normalized):
                                            sc_indent, sc_raw = normalized[i]
                                            if sc_raw.strip() and sc_indent <= with_indent:
                                                break
                                            if sc_raw.strip():
                                                scalar_lines.append(sc_raw.strip())
                                            i += 1
                                        with_map[w_key] = scalar_lines
                                        continue
                                    with_map[w_key] = _unquote_yaml_scalar(w_val)
                            i += 1
                        continue
                    if _is_block_scalar_header(val):
                        i += 1
                        while i < len(normalized):
                            sub_indent, sub_raw = normalized[i]
                            if sub_raw.strip() and sub_indent <= body_indent:
                                break
                            i += 1
                        continue
            i += 1

        steps.append({"uses": uses_val, "with": with_map})

    return steps, runs_pip


def _workflow_jobs(workflow: str) -> list[dict[str, object]]:
    block = _top_level_block(workflow, "jobs")
    if block is None:
        return []
    _, lines = block

    job_indent: Optional[int] = None
    raw_jobs: list[tuple[str, list[str]]] = []
    for raw_line in lines:
        cleaned = _strip_yaml_comment(raw_line)
        if not cleaned.strip():
            if raw_jobs:
                raw_jobs[-1][1].append(raw_line)
            continue
        indent = _line_indent(cleaned)
        if job_indent is None:
            job_indent = indent
        if indent == job_indent:
            match = re.match(r"^\s*([A-Za-z0-9_-]+)\s*:", cleaned)
            if match:
                raw_jobs.append((match.group(1), []))
                continue
        if raw_jobs:
            raw_jobs[-1][1].append(raw_line)

    parsed_jobs: list[dict[str, object]] = []
    for job_name, job_lines in raw_jobs:
        prop_indent: Optional[int] = None
        timeout_val: Optional[str] = None
        if_expr: Optional[str] = None
        step_lines: list[str] = []

        idx = 0
        while idx < len(job_lines):
            raw_line = job_lines[idx]
            cleaned = _strip_yaml_comment(raw_line)
            if not cleaned.strip():
                idx += 1
                continue
            indent = _line_indent(cleaned)
            if prop_indent is None:
                prop_indent = indent
            if indent == prop_indent:
                match = re.match(r"^\s*([A-Za-z0-9_-]+)\s*:\s*(.*)$", cleaned)
                if match:
                    key = match.group(1)
                    val = match.group(2).strip()
                    if key == "timeout-minutes":
                        timeout_val = _unquote_yaml_scalar(val)
                        idx += 1
                        continue
                    if key == "if":
                        if_expr = _unquote_yaml_scalar(val)
                        idx += 1
                        continue
                    if key == "steps":
                        idx += 1
                        while idx < len(job_lines):
                            s_raw = job_lines[idx]
                            s_cleaned = _strip_yaml_comment(s_raw)
                            if s_cleaned.strip() and _line_indent(s_cleaned) <= prop_indent:
                                break
                            step_lines.append(s_raw)
                            idx += 1
                        continue
                    if _is_block_scalar_header(val):
                        idx += 1
                        while idx < len(job_lines):
                            sc_raw = job_lines[idx]
                            if sc_raw.strip() and _line_indent(sc_raw) <= prop_indent:
                                break
                            idx += 1
                        continue
            idx += 1

        steps, runs_pip = _parse_job_steps(step_lines)
        parsed_jobs.append(
            {
                "name": job_name,
                "timeout_minutes": timeout_val,
                "if_expr": if_expr,
                "steps": steps,
                "runs_pip": runs_pip,
            }
        )
    return parsed_jobs


def _is_pr_only_cancel_expr(value: str) -> bool:
    return bool(
        re.fullmatch(
            r"\$\{\{\s*github\.event_name\s*==\s*['\"]pull_request['\"]\s*\}\}",
            value.strip(),
        )
    )


def _job_excluded_from_pr(if_expr: Optional[str]) -> bool:
    if not if_expr:
        return False
    compact = re.sub(r"\s+", " ", if_expr)
    if re.search(r"github\.event_name\s*!=\s*['\"]pull_request['\"]", compact):
        return True
    if "pull_request" not in compact and re.search(
        r"github\.event_name\s*==\s*['\"](push|workflow_dispatch|schedule)['\"]",
        compact,
    ):
        return True
    return False


def _cache_dependency_paths(raw_value: object) -> list[str]:
    if isinstance(raw_value, list):
        return [_unquote_yaml_scalar(str(item)) for item in raw_value if str(item).strip()]
    if isinstance(raw_value, str):
        return [item.strip() for item in raw_value.splitlines() if item.strip()]
    return []


def check_workflow_hygiene(root: Path, result: AuditResult) -> None:
    failures_before = len(result.failures)
    workflows_dir = root / ".github" / "workflows"
    if not workflows_dir.is_dir():
        return

    for path in sorted(workflows_dir.glob("*.yml")):
        relative = rel(path, root)
        try:
            workflow = path.read_text(encoding="utf-8")
        except OSError as exc:
            result.failures.append(f"{relative} could not be read: {exc}")
            continue

        events = _workflow_trigger_events(workflow)
        is_pr_workflow = "pull_request" in events
        has_non_pr_trigger = bool(events - {"pull_request"})

        if is_pr_workflow:
            concurrency = _top_level_concurrency(workflow)
            if not concurrency or not concurrency.get("group"):
                result.failures.append(
                    f"{relative} triggers on pull_request and must declare top-level concurrency with a group"
                )
            else:
                cancel_val = concurrency.get("cancel-in-progress", "")
                if has_non_pr_trigger:
                    if not _is_pr_only_cancel_expr(cancel_val):
                        result.failures.append(
                            f"{relative} must set concurrency.cancel-in-progress to "
                            "${{ github.event_name == 'pull_request' }} so PRs cancel without cancelling non-PR runs"
                        )
                elif cancel_val.lower() != "true" and not _is_pr_only_cancel_expr(cancel_val):
                    result.failures.append(
                        f"{relative} must enable concurrency.cancel-in-progress for pull_request runs"
                    )

        for job in _workflow_jobs(workflow):
            job_name = str(job["name"])
            timeout_val = job["timeout_minutes"]
            if not timeout_val:
                result.failures.append(f"{relative} job '{job_name}' must declare an explicit timeout-minutes")
            else:
                timeout_str = str(timeout_val)
                if not timeout_str.startswith("${{") and not re.fullmatch(r"[1-9]\d*", timeout_str):
                    result.failures.append(
                        f"{relative} job '{job_name}' must set timeout-minutes to a positive integer (got {timeout_str!r})"
                    )

            if not is_pr_workflow:
                continue

            if_expr = job["if_expr"]
            runs_on_pr = not _job_excluded_from_pr(if_expr if isinstance(if_expr, str) else None)
            runs_pip = bool(job["runs_pip"])
            steps = job["steps"]
            if not isinstance(steps, list):
                continue

            for step in steps:
                if not isinstance(step, dict):
                    continue
                uses = step.get("uses")
                with_map = step.get("with")
                if not isinstance(uses, str) or not isinstance(with_map, dict):
                    continue

                if uses.startswith("actions/setup-python@") and (runs_on_pr or runs_pip):
                    cache_val = str(with_map.get("cache", "")).strip().lower()
                    if cache_val != "pip":
                        result.failures.append(
                            f"{relative} job '{job_name}' actions/setup-python step must enable cache: pip"
                        )
                    dep_paths = _cache_dependency_paths(with_map.get("cache-dependency-path"))
                    if not dep_paths:
                        result.failures.append(
                            f"{relative} job '{job_name}' actions/setup-python step must set cache-dependency-path"
                        )
                    else:
                        for dep in dep_paths:
                            if any(ch in dep for ch in "*?["):
                                exists = any(root.glob(dep))
                            else:
                                exists = (root / dep).is_file()
                            if not exists:
                                result.failures.append(
                                    f"{relative} job '{job_name}' cache-dependency-path target does not exist: {dep}"
                                )

                if uses.startswith("mamba-org/setup-micromamba@") and runs_on_pr:
                    cache_env = str(with_map.get("cache-environment", "")).strip().lower()
                    if cache_env != "true":
                        result.failures.append(
                            f"{relative} job '{job_name}' mamba-org/setup-micromamba step must enable cache-environment: true"
                        )

    if len(result.failures) == failures_before:
        result.passed.append("workflow concurrency, timeouts, and dependency caching configured")


def _require_text(path: Path, needles: list[str], result: AuditResult) -> None:
    rel_path = path.relative_to(path.parents[1]).as_posix() if path.parent.name == "docs" else path.name
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        result.failures.append(f"{rel_path} could not be read: {exc}")
        return
    for needle in needles:
        if needle not in text:
            result.failures.append(f"{rel_path} must include: {needle}")


def check_open_core_governance(root: Path, result: AuditResult) -> None:
    failures_before = len(result.failures)

    try:
        license_text = (root / "LICENSE").read_text(encoding="utf-8")
        if "Apache License" not in license_text or "Version 2.0" not in license_text:
            result.failures.append("LICENSE must remain Apache License 2.0")
    except OSError as exc:
        result.failures.append(f"LICENSE could not be read: {exc}")

    _require_text(
        root / "CONTRIBUTING.md",
        ["same Apache-2.0 terms", "unless otherwise agreed"],
        result,
    )
    _require_text(
        root / "SECURITY.md",
        [
            "Do not attach real FASTQ, BAM, BCL, customer assay data",
            "Use synthetic or minimized reproductions",
            "Report security and data-leak issues privately",
        ],
        result,
    )
    _require_text(
        root / "TRADEMARKS.md",
        [
            "DotMatch",
            "DotMatch Pro",
            "do not change the Apache-2.0 license",
        ],
        result,
    )
    _require_text(
        root / "NOTICE",
        ["Apache License, Version 2.0", "DotMatch Pro"],
        result,
    )
    _require_text(
        root / "README.md",
        [
            "dotmatch-community",
            "Apache-2.0",
        ],
        result,
    )
    _require_text(
        root / "docs" / "commercial-boundary.md",
        [
            "the deterministic assignment engine and CLI",
            "hosted or team workspaces",
            "run registries",
            "signed reports",
            "private assay registries",
            "enterprise connectors",
            "commercial support",
            "license present and still Apache-2.0",
            "security policy present",
            "no raw customer assay data",
            "docs build passes with `make docs-ready`",
            "tests pass",
        ],
        result,
    )
    _require_text(
        root / "docs" / "evidence-packet-v1.md",
        ["unique", "ambiguous", "none", "invalid", "private customer FASTQ/BAM/BCL"],
        result,
    )

    if len(result.failures) == failures_before:
        result.passed.append("open-core governance files present")


def check_repository_tree(root: Path, result: AuditResult) -> None:
    files = repository_files(root)
    total = 0
    for path in files:
        relative = rel(path, root)
        size = path.stat().st_size
        total += size
        if path.name == ".DS_Store" or "__MACOSX" in path.parts or path.name.startswith("._"):
            result.failures.append(f"generated macOS metadata is tracked: {relative}")
        if size > MAX_FILE_BYTES:
            result.failures.append(f"repository file exceeds {MAX_FILE_BYTES} bytes: {relative}")
        if any(part in GENERATED_PATH_PARTS for part in path.relative_to(root).parts):
            result.failures.append(f"generated path is tracked: {relative}")
    if total > MAX_TOTAL_BYTES:
        result.failures.append(f"repository tree exceeds {MAX_TOTAL_BYTES} bytes")
    if not any("repository file exceeds" in failure or "generated" in failure for failure in result.failures):
        result.passed.append(f"repository tree size ok ({total} bytes)")


def check_no_local_absolute_paths(root: Path, result: AuditResult) -> None:
    offenders: list[str] = []
    for path in repository_files(root):
        relative = rel(path, root)
        try:
            data = path.read_bytes()
        except OSError as exc:
            result.failures.append(f"could not read repository file {relative}: {exc}")
            continue
        for pattern in LOCAL_ABSOLUTE_PATH_PATTERNS:
            if pattern.search(data):
                offenders.append(relative)
                break
    if offenders:
        for relative in offenders[:20]:
            result.failures.append(f"repository file contains local absolute path: {relative}")
        if len(offenders) > 20:
            result.failures.append(f"repository file contains local absolute path: {len(offenders) - 20} more files")
    else:
        result.passed.append("no local absolute paths in repository files")


def _has_raw_data_suffix(relative: str) -> bool:
    return relative.endswith(RAW_DATA_SUFFIXES)


def check_no_private_raw_data(root: Path, result: AuditResult) -> None:
    offenders: list[str] = []
    marker_offenders: list[str] = []
    for path in repository_files(root):
        relative = rel(path, root)
        if not _has_raw_data_suffix(relative):
            continue
        expected = APPROVED_SYNTHETIC_RAW_SHA256.get(relative)
        if expected is not None:
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                offenders.append(relative)
                continue
        elif not relative.startswith(ALLOWED_RAW_DATA_PREFIXES):
            offenders.append(relative)
            continue
        try:
            sample = path.read_bytes()[:4096]
        except OSError as exc:
            result.failures.append(f"could not read raw-data fixture {relative}: {exc}")
            continue
        if any(pattern.search(sample) for pattern in PRIVATE_DATA_MARKERS):
            marker_offenders.append(relative)

    for relative in offenders[:20]:
        result.failures.append(f"raw biological data fixture is outside approved public/synthetic paths: {relative}")
    if len(offenders) > 20:
        result.failures.append(f"raw biological data fixture is outside approved paths: {len(offenders) - 20} more files")
    for relative in marker_offenders[:20]:
        result.failures.append(f"raw-data fixture contains private/customer marker: {relative}")
    if len(marker_offenders) > 20:
        result.failures.append(f"raw-data fixture contains private/customer marker: {len(marker_offenders) - 20} more files")
    if not offenders and not marker_offenders:
        result.passed.append("no private raw-data fixtures detected")


def audit(root: Path) -> AuditResult:
    root = root.resolve()
    result = AuditResult()
    check_required_files(root, result)
    check_metadata(root, result)
    check_release_versions(root, result)
    check_evidence_docs(root, result)
    check_readme_distribution_status(root, result)
    check_manifest(root, result)
    check_pull_request_template(root, result)
    check_pages_workflow(root, result)
    check_release_workflow(root, result)
    check_workflow_permissions(root, result)
    check_workflow_hygiene(root, result)
    check_open_core_governance(root, result)
    check_repository_tree(root, result)
    check_no_local_absolute_paths(root, result)
    check_no_private_raw_data(root, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit DotMatch GitHub repository readiness.")
    parser.add_argument("--root", default=".", help="repository root")
    args = parser.parse_args()

    result = audit(Path(args.root))
    for item in result.passed:
        print(f"PASS: {item}")
    for item in result.warnings:
        print(f"WARN: {item}")
    for item in result.failures:
        print(f"FAIL: {item}")
    if result.ok:
        print("REPOSITORY READINESS: PASS")
        return 0
    print("REPOSITORY READINESS: FAIL")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
