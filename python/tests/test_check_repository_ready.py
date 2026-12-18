import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECKER = ROOT / "scripts" / "check_repository_ready.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_repository_ready", CHECKER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_minimal_repo(root: Path) -> None:
    files = {
        "README.md": (
            "# DotMatch\n\n"
            "`v0.1.0` includes stable release artifacts.\n\n"
            "## DotMatch Pro\n\n"
            "DotMatch Pro is the commercial assay reliability workbench for teams that need "
            "run registries, signed reports, private assay specs, audit trails, and support.\n"
            "The open-source DotMatch engine remains available under Apache-2.0.\n\n"
            "The desktop app is maintained in dotmatch-community.\n\n"
            "See the docs directory for packaging, release, and benchmark notes.\n"
        ),
        "CHANGELOG.md": "# Changelog\n\n## 0.1.0\n\n- Initial release.\n",
        "LICENSE": "Apache License\nVersion 2.0\n",
        "NOTICE": "DotMatch\n\nApache License, Version 2.0\nDotMatch Pro\n",
        "CITATION.cff": "cff-version: 1.2.0\ntitle: DotMatch\nversion: \"0.1.0\"\n",
        "codemeta.json": (
            '{"name": "DotMatch", "license": "https://spdx.org/licenses/Apache-2.0", '
            '"version": "0.1.0", "softwareVersion": "0.1.0", "keywords": ["bioinformatics"]}\n'
        ),
        "CONTRIBUTING.md": "# Contributing\n\nNormal contributions use the same Apache-2.0 terms unless otherwise agreed.\n",
        "CODE_OF_CONDUCT.md": "# Code of Conduct\n",
        "SECURITY.md": (
            "# Security\n\n"
            "Do not attach real FASTQ, BAM, BCL, customer assay data to public issues.\n"
            "Use synthetic or minimized reproductions.\n"
            "Report security and data-leak issues privately.\n"
        ),
        "SUPPORT.md": "# Support\n",
        "TRADEMARKS.md": "# Trademarks\n\nDotMatch and DotMatch Pro branding do not change the Apache-2.0 license.\n",
        "pyproject.toml": "[project]\nname = \"dotmatch\"\nversion = \"0.1.0\"\nlicense = \"Apache-2.0\"\n",
        "package.json": '{"version": "0.1.0", "license": "Apache-2.0"}\n',
        "MANIFEST.in": "include src/qdalign.c\ninclude include/qdalign.h\n",
        "setup.py": "from setuptools import setup\nsetup()\n",
        ".gitignore": "build/\n.DS_Store\n*.tsbuildinfo\n",
        ".gitattributes": "* text=auto eol=lf\n",
        ".editorconfig": "root = true\n",
        ".zenodo.json": (
            '{"title": "DotMatch", "upload_type": "software", "version": "0.1.0", '
            '"license": "Apache-2.0", "keywords": ["bioinformatics"]}\n'
        ),
        ".github/workflows/ci.yml": "name: ci\npermissions:\n  contents: read\n",
        ".github/workflows/codeql.yml": (
            "name: codeql\npermissions:\n  contents: read\njobs:\n  analyze:\n"
            "    timeout-minutes: 45\n"
            "    permissions:\n      actions: read\n      contents: read\n"
            "      packages: read\n      security-events: write\n"
        ),
        ".github/workflows/pages.yml": (
            "name: pages\npermissions:\n  contents: read\njobs:\n"
            "  build:\n    timeout-minutes: 20\n    steps:\n"
            "      - uses: actions/configure-pages@v6\n"
            "      - uses: actions/upload-pages-artifact@v5\n"
            "  deploy:\n    timeout-minutes: 15\n    permissions:\n      pages: write\n      id-token: write\n"
            "    steps:\n"
            "      - uses: actions/deploy-pages@v5\n"
        ),
        ".github/workflows/release.yml": (
            "name: release\npermissions:\n  contents: read\njobs:\n  github-release:\n"
            "    timeout-minutes: 15\n"
            "    permissions:\n      contents: write\n"
            "    steps:\n      - name: Generate checksums\n        run: |\n"
            "          cd dist\n          sha256sum *.whl *.tar.gz > SHA256SUMS.txt\n"
        ),
        ".github/PULL_REQUEST_TEMPLATE.md": (
            "## Evidence\n\n"
            "- [ ] `make test`\n"
            "- [ ] `make cli-test`\n"
            "- [ ] `make python-test`\n"
            "- [ ] `make repository-ready`\n"
            "- [ ] `make pretag-ready` if release surfaces changed.\n"
            "- [ ] `make asan` if native C code changed.\n"
            "- [ ] `make scientific-readiness-ready` if claims or evidence changed.\n"
        ),
        ".github/ISSUE_TEMPLATE/bug_report.yml": "name: Bug report\n",
        ".github/ISSUE_TEMPLATE/feature_request.yml": "name: Feature request\n",
        ".github/ISSUE_TEMPLATE/benchmark_evidence.yml": "name: Benchmark\n",
        "docs/scientific-claims.md": (
            "# Evidence Notes\n\n"
            "`docs/assay-evidence.json` tracks assay lanes.\n"
        ),
        "docs/scientific-readiness.json": '{"schema_version": 1, "status": "evidence_bounded", "controls": []}\n',
        "docs/assay-evidence.json": '{"schema_version": 1, "assays": []}\n',
        "docs/distribution-release.json": '{"schema_version": 1, "status": "not_released", "channels": []}\n',
        "docs/workflow-adoption.json": '{"schema_version": 1, "status": "not_ready", "integrations": []}\n',
        "docs/release-process.md": "# Release Process\n",
        "docs/methods-and-citation.md": "# Methods\n",
        "docs/packaging.md": "# Packaging\n",
        "docs/native-comparator-scope.md": (
            "# Native Comparator Scope\n\n"
            "Current native comparator: Edlib exhaustive global edit-distance assignment.\n"
        ),
        "docs/schemas.md": "# Schemas\n",
        "docs/commercial-boundary.md": (
            "# Commercial Boundary\n\n"
            "Open source includes the deterministic assignment engine and CLI.\n"
            "Pro includes hosted or team workspaces, run registries, signed reports, "
            "private assay registries, enterprise connectors, and commercial support.\n"
            "Checklist: license present and still Apache-2.0; security policy present; "
            "no raw customer assay data; docs build passes with `make docs-ready`; tests pass.\n"
        ),
        "docs/evidence-packet-v1.md": "# Evidence Packet v1\n\nunique ambiguous none invalid private customer FASTQ/BAM/BCL\n",
        "examples/workflows/galaxy/dotmatch_crispr_count.xml": "<tool id=\"dotmatch_crispr_count\" />\n",
        "examples/workflows/multiqc/multiqc_config.yaml": "custom_data:\n  dotmatch_sample_qc:\n",
        "examples/workflows/nf-core/README.md": "# nf-core-style Module Candidate\n",
        "examples/workflows/nf-core/modules/local/dotmatch/crispr_count/main.nf": "process DOTMATCH_CRISPR_COUNT\n",
        "examples/workflows/nf-core/modules/local/dotmatch/crispr_count/meta.yml": "name: dotmatch_crispr_count\n",
        "examples/workflows/nextflow/main.nf": "nextflow.enable.dsl=2\n",
        "examples/workflows/snakemake/Snakefile": "rule all:\n",
        "packaging/bioconda/meta.yaml": "package:\n  name: dotmatch\n",
        "packaging/bioconda/build.sh": "#!/usr/bin/env bash\n",
        "scripts/check_assay_evidence.py": "#!/usr/bin/env python3\n",
        "scripts/check_scientific_readiness.py": "#!/usr/bin/env python3\n",
        "scripts/check_alphabet_policy.py": "#!/usr/bin/env python3\n",
        "scripts/check_citation_metadata.py": "#!/usr/bin/env python3\n",
        "scripts/check_distribution_channels.py": "#!/usr/bin/env python3\n",
        "scripts/check_distribution_record.py": "#!/usr/bin/env python3\n",
        "scripts/check_oci_manifest.py": "#!/usr/bin/env python3\n",
        "scripts/check_bioconda_recipe.py": "#!/usr/bin/env python3\n",
        "scripts/check_native_comparator_scope.py": "#!/usr/bin/env python3\n",
        "scripts/check_workflow_adoption.py": "#!/usr/bin/env python3\n",
        "src/qdalign.c": "int x;\n",
        "include/qdalign.h": "int x;\n",
    }
    for path, text in files.items():
        full = root / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text, encoding="utf-8")


def test_repository_ready_accepts_minimal_valid_repo(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)

    result = checker.audit(tmp_path)

    assert result.failures == []
    assert any("required files" in item for item in result.passed)


def test_repository_ready_reports_missing_evidence_notes(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "docs" / "scientific-claims.md").unlink()

    result = checker.audit(tmp_path)

    assert any("docs/scientific-claims.md" in failure for failure in result.failures)


def test_repository_ready_reports_missing_release_workflow(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "release.yml").unlink()

    result = checker.audit(tmp_path)

    assert any(".github/workflows/release.yml" in failure for failure in result.failures)


def test_repository_ready_rejects_checksum_manifest_with_internal_build_records(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "release.yml").write_text(
        "name: release\nsteps:\n  - name: Generate checksums\n    run: |\n"
        "      cd dist\n      sha256sum * > SHA256SUMS.txt\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("downloadable wheel and source-distribution assets" in failure for failure in result.failures)


def test_repository_ready_reports_missing_codeql_workflow(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "codeql.yml").unlink()

    result = checker.audit(tmp_path)

    assert any(".github/workflows/codeql.yml" in failure for failure in result.failures)


def test_repository_ready_rejects_custom_pages_deployment(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "pages.yml").write_text(
        "name: pages\npermissions:\n  pages: write\n  id-token: write\nsteps:\n"
        "  - uses: actions/configure-pages@v6\n"
        "  - uses: actions/upload-pages-artifact@v5\n"
        "  - run: gh api repos/${GITHUB_REPOSITORY}/pages/deployments\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("actions/deploy-pages@v5" in failure for failure in result.failures)
    assert any("custom deployment API call" in failure for failure in result.failures)


def test_repository_ready_reports_incomplete_pull_request_template(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "PULL_REQUEST_TEMPLATE.md").write_text(
        "## Evidence\n\n- [ ] `make test`\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("make cli-test" in failure for failure in result.failures)
    assert any("make pretag-ready" in failure for failure in result.failures)
    assert any("make asan" in failure for failure in result.failures)
    assert any("make scientific-readiness-ready" in failure for failure in result.failures)
    assert any("make repository-ready" in failure for failure in result.failures)


def test_repository_ready_reports_missing_changelog(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "CHANGELOG.md").unlink()

    result = checker.audit(tmp_path)

    assert any("CHANGELOG.md" in failure for failure in result.failures)


def test_repository_ready_reports_missing_zenodo_metadata(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".zenodo.json").unlink()

    result = checker.audit(tmp_path)

    assert any(".zenodo.json" in failure for failure in result.failures)


def test_repository_ready_rejects_codemeta_without_software_version(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "codemeta.json").write_text(
        '{"name": "DotMatch", "license": "https://spdx.org/licenses/Apache-2.0", '
        '"version": "0.1.0", "keywords": ["bioinformatics"]}\n',
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("softwareVersion" in failure for failure in result.failures)


def test_repository_ready_reports_missing_workflow_and_bioconda_artifacts(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "examples" / "workflows" / "nf-core" / "modules" / "local" / "dotmatch" / "crispr_count" / "main.nf").unlink()
    (tmp_path / "examples" / "workflows" / "nextflow" / "main.nf").unlink()
    (tmp_path / "packaging" / "bioconda" / "meta.yaml").unlink()

    result = checker.audit(tmp_path)

    assert any("examples/workflows/nf-core/modules/local/dotmatch/crispr_count/main.nf" in failure for failure in result.failures)
    assert any("examples/workflows/nextflow/main.nf" in failure for failure in result.failures)
    assert any("packaging/bioconda/meta.yaml" in failure for failure in result.failures)


def test_repository_ready_reports_missing_distribution_channel_verifier(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "scripts" / "check_distribution_channels.py").unlink()

    result = checker.audit(tmp_path)

    assert any("scripts/check_distribution_channels.py" in failure for failure in result.failures)


def test_repository_ready_reports_missing_oci_manifest_verifier(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "scripts" / "check_oci_manifest.py").unlink()

    result = checker.audit(tmp_path)

    assert any("scripts/check_oci_manifest.py" in failure for failure in result.failures)


def test_repository_ready_reports_missing_alphabet_policy_verifier(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "scripts" / "check_alphabet_policy.py").unlink()

    result = checker.audit(tmp_path)

    assert any("scripts/check_alphabet_policy.py" in failure for failure in result.failures)


def test_repository_ready_reports_missing_citation_metadata_verifier(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "scripts" / "check_citation_metadata.py").unlink()

    result = checker.audit(tmp_path)

    assert any("scripts/check_citation_metadata.py" in failure for failure in result.failures)


def test_repository_ready_reports_missing_distribution_release_record(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "docs" / "distribution-release.json").unlink()
    (tmp_path / "scripts" / "check_distribution_record.py").unlink()

    result = checker.audit(tmp_path)

    assert any("docs/distribution-release.json" in failure for failure in result.failures)
    assert any("scripts/check_distribution_record.py" in failure for failure in result.failures)


def test_repository_ready_reports_missing_bioconda_recipe_verifier(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "scripts" / "check_bioconda_recipe.py").unlink()

    result = checker.audit(tmp_path)

    assert any("scripts/check_bioconda_recipe.py" in failure for failure in result.failures)


def test_repository_ready_reports_missing_native_comparator_scope(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "docs" / "native-comparator-scope.md").unlink()
    (tmp_path / "scripts" / "check_native_comparator_scope.py").unlink()

    result = checker.audit(tmp_path)

    assert any("docs/native-comparator-scope.md" in failure for failure in result.failures)
    assert any("scripts/check_native_comparator_scope.py" in failure for failure in result.failures)


def test_repository_ready_reports_missing_workflow_adoption_artifacts(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "docs" / "workflow-adoption.json").unlink()
    (tmp_path / "scripts" / "check_workflow_adoption.py").unlink()

    result = checker.audit(tmp_path)

    assert any("docs/workflow-adoption.json" in failure for failure in result.failures)
    assert any("scripts/check_workflow_adoption.py" in failure for failure in result.failures)


def test_repository_ready_rejects_unignored_large_or_macos_files(tmp_path, monkeypatch):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".DS_Store").write_text("metadata", encoding="utf-8")
    large = tmp_path / "benchmarks" / "raw" / "too_large.csv"
    large.parent.mkdir(parents=True, exist_ok=True)
    large.write_bytes(b"x" * 6)
    monkeypatch.setattr(checker, "MAX_FILE_BYTES", 5)

    result = checker.audit(tmp_path)

    assert any(".DS_Store" in failure for failure in result.failures)
    assert any("too_large.csv" in failure for failure in result.failures)


def test_repository_ready_rejects_mismatched_release_versions(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "CITATION.cff").write_text(
        "cff-version: 1.2.0\ntitle: DotMatch\nversion: \"0.1.0-dev\"\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("version mismatch" in failure for failure in result.failures)


def test_repository_ready_rejects_dev_readme_status(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    (tmp_path / "README.md").write_text(readme.replace("v0.1.0", "v0.1.0-dev"), encoding="utf-8")

    result = checker.audit(tmp_path)

    assert any("README.md must not describe the release version as dev" in failure for failure in result.failures)


def test_repository_ready_rejects_local_absolute_paths(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    raw = tmp_path / "benchmarks" / "raw" / "example.csv"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text("tool,command\nx,/" + "Users/alice/projects/dotmatch/dotmatch count\n", encoding="utf-8")

    result = checker.audit(tmp_path)

    assert any("local absolute path" in failure and "example.csv" in failure for failure in result.failures)


def test_repository_ready_reports_missing_open_core_governance(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "TRADEMARKS.md").unlink()
    (tmp_path / "docs" / "commercial-boundary.md").unlink()

    result = checker.audit(tmp_path)

    assert any("TRADEMARKS.md" in failure for failure in result.failures)
    assert any("docs/commercial-boundary.md" in failure for failure in result.failures)


def test_repository_ready_rejects_security_policy_without_raw_data_warning(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / "SECURITY.md").write_text("# Security\n\nReport bugs.\n", encoding="utf-8")

    result = checker.audit(tmp_path)

    assert any("Do not attach real FASTQ, BAM, BCL, customer assay data" in failure for failure in result.failures)
    assert any("Use synthetic or minimized reproductions" in failure for failure in result.failures)
    assert any("Report security and data-leak issues privately" in failure for failure in result.failures)


def test_repository_ready_rejects_unapproved_raw_data_paths(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    raw = tmp_path / "private_runs" / "customer.fastq"
    raw.parent.mkdir(parents=True)
    raw.write_text("@r1\nACGT\n+\nIIII\n", encoding="utf-8")

    result = checker.audit(tmp_path)

    assert any("raw biological data fixture is outside approved public/synthetic paths" in failure for failure in result.failures)


def test_repository_ready_allows_public_synthetic_raw_data_paths(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    raw = tmp_path / "examples" / "workflows" / "fixtures" / "sample_a.fastq"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text("@r1\nACGT\n+\nIIII\n", encoding="utf-8")

    result = checker.audit(tmp_path)

    assert not any("raw biological data fixture" in failure for failure in result.failures)


def test_repository_ready_allows_perturb_seq_contract_fixture(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    raw = (
        tmp_path
        / "examples"
        / "perturb_seq_gse146194"
        / "fixture"
        / "reads.fastq"
    )
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text("@synthetic_exact\nACGT\n+\nIIII\n", encoding="utf-8")

    result = checker.audit(tmp_path)

    assert not any("raw biological data fixture" in failure for failure in result.failures)


def test_repository_ready_rejects_workflow_missing_permissions(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\njobs:\n  test:\n    runs-on: ubuntu-latest\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any(
        ".github/workflows/ci.yml" in failure and "permissions" in failure
        for failure in result.failures
    )


def test_repository_ready_rejects_top_level_write_permissions_in_release_workflow(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "release.yml").write_text(
        "name: release\npermissions:\n  contents: write\n  id-token: write\n  packages: write\n"
        "jobs:\n  github-release:\n    steps:\n      - name: Generate checksums\n        run: |\n"
        "          cd dist\n          sha256sum *.whl *.tar.gz > SHA256SUMS.txt\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any(
        ".github/workflows/release.yml" in failure and "top-level write permissions" in failure
        for failure in result.failures
    )


def test_repository_ready_rejects_top_level_write_permissions_in_pages_workflow(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "pages.yml").write_text(
        "name: pages\npermissions:\n  contents: read\n  pages: write\n  id-token: write\n"
        "jobs:\n  build:\n    steps:\n"
        "      - uses: actions/configure-pages@v6\n"
        "      - uses: actions/upload-pages-artifact@v5\n"
        "      - uses: actions/deploy-pages@v5\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any(
        ".github/workflows/pages.yml" in failure and "top-level write permissions" in failure
        for failure in result.failures
    )


def test_repository_ready_rejects_single_job_workflow_top_level_write_permissions(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "release-notes.yml").write_text(
        "name: release-notes\npermissions:\n  contents: write\njobs:\n  notes:\n"
        "    runs-on: ubuntu-latest\n    timeout-minutes: 20\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any(
        ".github/workflows/release-notes.yml" in failure and "top-level write permissions" in failure
        for failure in result.failures
    )


def test_repository_ready_rejects_workflow_write_all_top_level_permissions(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "download-metrics.yml").write_text(
        "name: download-metrics\npermissions: write-all\njobs:\n  refresh:\n    runs-on: ubuntu-latest\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any(
        ".github/workflows/download-metrics.yml" in failure
        and "top-level write permissions" in failure
        for failure in result.failures
    )


def test_repository_ready_allows_job_scoped_write_permissions(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "release-notes.yml").write_text(
        "name: release-notes\npermissions:\n  contents: read\njobs:\n  notes:\n"
        "    runs-on: ubuntu-latest\n    timeout-minutes: 20\n"
        "    permissions:\n      contents: write\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert result.failures == []


def test_repository_ready_rejects_pr_workflow_missing_concurrency(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\non:\n  push:\n  pull_request:\npermissions:\n  contents: read\n"
        "jobs:\n  test:\n    runs-on: ubuntu-latest\n    timeout-minutes: 15\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any(
        ".github/workflows/ci.yml" in failure and "concurrency" in failure
        for failure in result.failures
    )


def test_repository_ready_rejects_misconfigured_pr_concurrency_cancel(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    for cancel_value in ("true", "false"):
        (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
            "name: ci\non:\n  push:\n    branches: [main]\n  pull_request:\n"
            "permissions:\n  contents: read\n"
            f"concurrency:\n  group: ci-${{{{ github.ref }}}}\n  cancel-in-progress: {cancel_value}\n"
            "jobs:\n  test:\n    runs-on: ubuntu-latest\n    timeout-minutes: 15\n",
            encoding="utf-8",
        )

        result = checker.audit(tmp_path)

        assert any(
            ".github/workflows/ci.yml" in failure and "cancel-in-progress" in failure
            for failure in result.failures
        )


def test_repository_ready_rejects_workflow_job_missing_timeout(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\non:\n  push:\n  pull_request:\n"
        "permissions:\n  contents: read\n"
        "concurrency:\n  group: ${{ github.workflow }}-${{ github.ref }}\n"
        "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n"
        "jobs:\n  test:\n    runs-on: ubuntu-latest\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any(
        ".github/workflows/ci.yml" in failure and "timeout-minutes" in failure
        for failure in result.failures
    )


def test_repository_ready_rejects_pr_workflow_missing_pip_or_micromamba_cache(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\non:\n  push:\n  pull_request:\n"
        "permissions:\n  contents: read\n"
        "concurrency:\n  group: ${{ github.workflow }}-${{ github.ref }}\n"
        "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n"
        "jobs:\n  test:\n    runs-on: ubuntu-latest\n    timeout-minutes: 15\n"
        "    steps:\n"
        "      - uses: actions/setup-python@v7\n"
        "        with:\n"
        "          python-version: '3.11'\n"
        "      - uses: mamba-org/setup-micromamba@v3\n"
        "        with:\n"
        "          environment-name: test-env\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("cache: pip" in failure for failure in result.failures)
    assert any("cache-dependency-path" in failure for failure in result.failures)
    assert any("cache-environment: true" in failure for failure in result.failures)


def test_repository_ready_rejects_nonexistent_cache_dependency_path(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\non:\n  push:\n  pull_request:\n"
        "permissions:\n  contents: read\n"
        "concurrency:\n  group: ${{ github.workflow }}-${{ github.ref }}\n"
        "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n"
        "jobs:\n  test:\n    runs-on: ubuntu-latest\n    timeout-minutes: 15\n"
        "    steps:\n"
        "      - uses: actions/setup-python@v7\n"
        "        with:\n"
        "          python-version: '3.11'\n"
        "          cache: pip\n"
        "          cache-dependency-path: does/not/exist.txt\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any(
        "cache-dependency-path target does not exist: does/not/exist.txt" in failure
        for failure in result.failures
    )


def test_repository_ready_accepts_compliant_pr_workflow_and_repo_root(tmp_path):
    checker = _load_checker()
    _write_minimal_repo(tmp_path)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\non:\n  push:\n  pull_request:\n"
        "permissions:\n  contents: read\n"
        "concurrency:\n  group: ${{ github.workflow }}-${{ github.ref }}\n"
        "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n"
        "jobs:\n  test:\n    runs-on: ubuntu-latest\n    timeout-minutes: 15\n"
        "    steps:\n"
        "      - uses: actions/setup-python@v7\n"
        "        with:\n"
        "          python-version: '3.11'\n"
        "          cache: pip\n"
        "          cache-dependency-path: |\n"
        "            pyproject.toml\n"
        "            .github/workflows/ci.yml\n"
        "      - uses: mamba-org/setup-micromamba@v3\n"
        "        with:\n"
        "          environment-name: test-env\n"
        "          cache-environment: true\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)
    assert result.failures == []

    root_result = checker.audit(ROOT)
    assert root_result.failures == []

