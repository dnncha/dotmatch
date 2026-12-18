import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECKER = ROOT / "scripts" / "check_release_readiness.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_release_readiness", CHECKER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_release_repo(root: Path) -> None:
    files = {
        "pyproject.toml": (
            '[project]\nname = "dotmatch"\nversion = "0.1.0"\nlicense = "Apache-2.0"\n'
            "[tool.cibuildwheel]\n"
            'build = "cp39-manylinux_aarch64 cp312-manylinux_aarch64 cp39-musllinux_aarch64 cp312-musllinux_aarch64"\n'
            'test-command = "dotmatch leq 1 ACGT AGGT"\n'
        ),
        "package.json": '{"version": "0.1.0", "license": "Apache-2.0"}\n',
        "CITATION.cff": (
            'cff-version: 1.2.0\n'
            'title: "DotMatch"\n'
            'version: "0.1.0"\n'
            'repository-code: "https://github.com/dnncha/dotmatch"\n'
            "license: Apache-2.0\n"
        ),
        "codemeta.json": (
            '{"name": "DotMatch", "version": "0.1.0", "softwareVersion": "0.1.0", '
            '"license": "https://spdx.org/licenses/Apache-2.0", '
            '"codeRepository": "https://github.com/dnncha/dotmatch", '
            '"keywords": ["bioinformatics", "known-target assignment"]}\n'
        ),
        ".zenodo.json": (
            '{"title": "DotMatch", "upload_type": "software", "version": "0.1.0", '
            '"license": "Apache-2.0", "access_right": "open", '
            '"keywords": ["known-target assignment"]}\n'
        ),
        "MANIFEST.in": (
            "include CITATION.cff\n"
            "include codemeta.json\n"
            "include docs/assay-evidence.json\n"
            "include src/qdalign.c\n"
            "include src/qdmetal_stub.c\n"
            "include include/qdalign.h\n"
            "include include/qdmetal.h\n"
        ),
        "include/qdalign.h": '#define QDALN_VERSION "0.1.0"\n',
        "scripts/check_python_wheel.py": (
            'required_suffixes = ["/CITATION.cff", "/codemeta.json", '
            '"/docs/assay-evidence.json", "/src/qdalign.c", "/src/qdmetal_stub.c", '
            '"/include/qdalign.h", "/include/qdmetal.h"]\n'
            'wheel_members = ["dotmatch/data/assay-evidence.json"]\n'
            'assert "evidence_boundary"\n'
        ),
        "Dockerfile": (
            'FROM debian:bookworm-slim\n'
            'LABEL org.opencontainers.image.title="DotMatch" \\\n'
            '      org.opencontainers.image.source="https://github.com/dnncha/dotmatch" \\\n'
            '      org.opencontainers.image.url="https://dotmatch.readthedocs.io/" \\\n'
            '      org.opencontainers.image.version="0.1.0" \\\n'
            '      org.opencontainers.image.licenses="Apache-2.0"\n'
        ),
        "README.md": (
            "# DotMatch\n\n"
            "The Bioconda recipe opts into osx-arm64 builds for Apple Silicon, "
            "but only claim platform availability after metadata and install smoke tests pass.\n"
        ),
        "packaging/bioconda/meta.yaml": (
            '{% set name = "dotmatch" %}\n'
            '{% set version = "0.1.0" %}\n'
            "source:\n"
            "  url: https://github.com/dnncha/dotmatch/archive/refs/tags/v{{ version }}.tar.gz\n"
            "  sha256: REPLACE_WITH_RELEASE_TARBALL_SHA256\n"
            "test:\n"
            "  commands:\n"
            "    - dotmatch dist ACGT AGGT | grep '^1$'\n"
            "extra:\n"
            "  additional-platforms:\n"
            "    - osx-arm64\n"
        ),
        "packaging/bioconda/build.sh": "#!/usr/bin/env bash\nmake dotmatch libdotmatch.a shared\n",
        ".github/workflows/release.yml": (
            "permissions:\n"
            "  contents: read\n"
            "jobs:\n"
            "  preflight:\n"
            "    name: Release preflight gates\n"
            "    steps:\n"
            "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7\n"
            "      - run: python -m pip install build pytest\n"
            "      - run: python -m pip install -r docs/requirements.txt\n"
            "      - run: make test\n"
            "      - run: make cli-test\n"
            "      - run: make asan\n"
            "      - run: make python-test\n"
            "      - run: make repository-ready\n"
            "      - run: make release-ready\n"
            "      - run: make python-package-test\n"
            "  container:\n"
            "    needs: [preflight]\n"
            "    permissions:\n"
            "      contents: read\n"
            "      packages: write\n"
            "      id-token: write\n"
            "      attestations: write\n"
            "    steps:\n"
            "      - uses: docker/setup-qemu-action@99012661954931238ded8c8b007157a8430204e1 # v4\n"
            "      - run: docker buildx build --platform linux/arm64 --load -t dotmatch:ci-arm64 .\n"
            "      - uses: docker/metadata-action@dc802804100637a589fabce1cb79ff13a1411302 # v6\n"
            "        with:\n"
            "          images: ghcr.io/dnncha/dotmatch\n"
            "          labels: |\n"
            "            org.opencontainers.image.title=DotMatch\n"
            "            org.opencontainers.image.source=https://github.com/dnncha/dotmatch\n"
            "            org.opencontainers.image.url=https://dotmatch.readthedocs.io/\n"
            "            org.opencontainers.image.documentation=https://dotmatch.readthedocs.io/\n"
            "            org.opencontainers.image.licenses=Apache-2.0\n"
            "            org.opencontainers.image.authors=Donncha O'Toole\n"
            "      - uses: docker/login-action@8aa5831fb8d48d8f76594c7ddde61ae58019f550 # v4\n"
            "        if: startsWith(github.ref, 'refs/tags/')\n"
            "        with:\n"
            "          registry: ghcr.io\n"
            "          username: ${{ github.actor }}\n"
            "          password: ${{ secrets.GITHUB_TOKEN }}\n"
            "      - uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7\n"
            "        id: push\n"
            "        with:\n"
            "          platforms: linux/amd64,linux/arm64\n"
            "      - uses: actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8 # v4\n"
            "        if: startsWith(github.ref, 'refs/tags/')\n"
            "        with:\n"
            "          subject-name: ghcr.io/dnncha/dotmatch\n"
            "          subject-digest: ${{ steps.push.outputs.digest }}\n"
            "          push-to-registry: true\n"
            "      - run: docker buildx imagetools inspect ghcr.io/dnncha/dotmatch:v0.1.0 --raw > ghcr-manifest.json\n"
            "      - run: python scripts/check_oci_manifest.py ghcr-manifest.json --require-platform linux/amd64 --require-platform linux/arm64\n"
            "      - run: docker image inspect dotmatch:ci --format '{{ index .Config.Labels \"org.opencontainers.image.version\" }}'\n"
            "  sdist:\n"
            "    steps:\n"
            "      - run: python scripts/check_python_wheel.py --sdist-only --out-dir dist\n"
            "      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7\n"
            "        with:\n"
            "          name: dotmatch-sdist\n"
            "          path: dist/*.tar.gz\n"
            "  wheel:\n"
            "    needs: [preflight]\n"
            "    steps:\n"
            "      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7\n"
            "        with:\n"
            "          name: dotmatch-wheel-macos\n"
            "          path: dist/*.whl\n"
            "  linux-repaired-wheels:\n"
            "    needs: [preflight]\n"
            "    steps:\n"
            "      - uses: docker/setup-qemu-action@99012661954931238ded8c8b007157a8430204e1 # v4\n"
            "      - uses: pypa/cibuildwheel@c00fd09edf27d24e38c7ca523f71e198115bee93 # v4.4.0\n"
            "        env:\n"
            "          CIBW_ARCHS_LINUX: \"x86_64 aarch64\"\n"
            "      - run: python scripts/check_python_wheel.py --wheel-only --out-dir dist-linux --require-repaired-linux-architectures x86_64 aarch64\n"
            "      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7\n"
            "        with:\n"
            "          name: dotmatch-linux-repaired-wheels\n"
            "          path: dist-linux/*.whl\n"
            "  pypi-sdist:\n"
            "    name: Publish PyPI sdist, macOS wheel, and repaired Linux wheels\n"
            "    needs: [preflight, sdist, wheel, linux-repaired-wheels]\n"
            "    permissions:\n"
            "      id-token: write\n"
            "    steps:\n"
            "      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8\n"
            "        with:\n"
            "          name: dotmatch-sdist\n"
            "          path: dist-pypi\n"
            "      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8\n"
            "        with:\n"
            "          name: dotmatch-wheel-macos\n"
            "          path: dist-pypi\n"
            "      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8\n"
            "        with:\n"
            "          name: dotmatch-linux-repaired-wheels\n"
            "          path: dist-pypi\n"
            "      - uses: pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086 # release/v1\n"
            "        with:\n"
            "          packages-dir: dist-pypi\n"
            "  github-release:\n"
            "    needs: [preflight, wheel, sdist, linux-repaired-wheels]\n"
            "    permissions:\n"
            "      contents: write\n"
            "      id-token: write\n"
            "      attestations: write\n"
            "    steps:\n"
            "      - run: sha256sum *.whl *.tar.gz > SHA256SUMS.txt\n"
            "      - uses: actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8 # v4\n"
            "        with:\n"
            "          subject-path: |\n"
            "            dist/*.whl\n"
            "            dist/*.tar.gz\n"
        ),
        ".github/workflows/approved-release.yml": (
            "permissions:\n"
            "  contents: read\n"
            "jobs:\n"
            "  candidate:\n"
            "    steps:\n"
            "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7\n"
            "      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7\n"
        ),
        ".github/workflows/release-retry.yml": (
            "permissions:\n"
            "  contents: read\n"
            "  actions: write\n"
            "jobs:\n"
            "  retry:\n"
            "    steps:\n"
            "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7\n"
            "      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7\n"
        ),
        "docs/packaging.md": (
            "# Packaging\n\n"
            "The release workflow uses trusted publishing and publishes the source distribution, the native macOS wheel, and repaired manylinux/musllinux Linux wheels.\n"
            "Raw `linux_x86_64` wheels are not uploaded to PyPI.\n"
            "Images are pushed to ghcr.io/dnncha/dotmatch with OCI labels.\n"
            "BioContainers images are checked at quay.io/biocontainers/dotmatch after Bioconda publication.\n"
            "The Bioconda recipe opts into osx-arm64 builds so Apple Silicon packages are tested by Bioconda CI.\n"
            "Run make bioconda-recipe-ready before copying the recipe to bioconda-recipes.\n"
            "docs/distribution-release.json records the prepared public package channels before publication.\n"
        ),
        "docs/release-process.md": (
            "# Release Process\n\n"
            "Run `make pretag-ready`, `make release-ready`, `make docs-ready`, `make assay-evidence-ready`, "
            "`make scientific-readiness-ready`, `make distribution-record-ready`, `make alphabet-policy-ready`, "
            "`make bioconda-recipe-ready`, "
            "`make citation-metadata-ready`, `make native-comparator-scope-ready`, "
            "`make native-exact-gate`, "
            "`make public-crispr-evidence-gate`, `make crispr-comparison-gate`, and "
            "`make barcode-comparison-gate`, `make feature-barcode-public-gate`, and "
            "`make perturb-seq-public-gate`, `make amplicon-panel-public-gate`, and "
            "`make bcl-tiny-public-gate`, `make oligo-adapter-public-gate`, and "
            "`make workflow-examples-ready` before tagging.\n"
            "Keep `make distribution-channels`, `make workflow-adoption-status`, and "
            "`make bcl-comparison-gate` separate because they require external evidence.\n"
            "Publish the PyPI source distribution and repaired manylinux/musllinux wheels through trusted publishing.\n"
            "The release preflight includes `make asan`.\n"
        ),
        "Makefile": (
            "repository-ready:\n"
            "\t$(MAKE) docs-ready\n"
            "release-ready: python-test python-package-test docs-ready native-exact-gate\n"
            "\tpython3 scripts/check_release_readiness.py\n"
            "crispr-comparison-gate:\n"
            "\tpython3 scripts/check_crispr_comparison_gate.py --require-hamming-k23-comparator 2 --require-hamming-k23-comparator 3\n"
            "docs-ready:\n"
            "\tpython3 -m sphinx -W -b html docs docs/_build/html\n"
            "pretag-ready:\n"
            "\t$(MAKE) test\n"
            "\t$(MAKE) cli-test\n"
            "\t$(MAKE) asan\n"
            "\t$(MAKE) python-test\n"
            "\t$(MAKE) python-package-test\n"
            "\t$(MAKE) repository-ready\n"
            "\t$(MAKE) release-ready\n"
            "\t$(MAKE) coverage\n"
            "\tnpm run lint\n"
            "\tnpm audit --audit-level=moderate\n"
            "\tnpm run build\n"
            "\tNEXT_OUTPUT=export NEXT_PUBLIC_BASE_PATH=/dotmatch NEXT_PUBLIC_SITE_URL=https://dnncha.github.io/dotmatch npm run build\n"
        ),
    }
    for path, text in files.items():
        full = root / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text, encoding="utf-8")


def test_release_readiness_accepts_minimal_release_repo(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)

    result = checker.audit(tmp_path)

    assert result.failures == []
    assert any("versions aligned" in item for item in result.passed)
    assert any("distribution surfaces" in item for item in result.passed)


def test_release_readiness_rejects_doi_field_before_minted_release(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    (tmp_path / "CITATION.cff").write_text(
        'cff-version: 1.2.0\ntitle: "DotMatch"\nversion: "0.1.0"\ndoi: 10.5281/zenodo.123\n',
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("DOI" in failure for failure in result.failures)


def test_doi_resolution_retries_head_then_falls_back_to_get(monkeypatch):
    checker = _load_checker()
    methods = []

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def urlopen(request, timeout):
        assert timeout == 10
        methods.append(request.get_method())
        if request.get_method() == "HEAD":
            raise TimeoutError("simulated HEAD timeout")
        return Response()

    monkeypatch.setattr(checker.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(checker.time, "sleep", lambda _seconds: None)

    assert checker._doi_resolves("10.5281/zenodo.20541628")
    assert methods == ["HEAD", "HEAD", "GET"]


def test_release_readiness_rejects_unaligned_container_label(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    dockerfile = (tmp_path / "Dockerfile").read_text(encoding="utf-8").replace(
        'org.opencontainers.image.version="0.1.0"',
        'org.opencontainers.image.version="0.2.0"',
    )
    (tmp_path / "Dockerfile").write_text(dockerfile, encoding="utf-8")

    result = checker.audit(tmp_path)

    assert any("Dockerfile" in failure and "version" in failure for failure in result.failures)


def test_release_readiness_requires_linux_arm64_distribution_configuration(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    workflow_path = tmp_path / ".github" / "workflows" / "release.yml"
    workflow_path.write_text(
        workflow_path.read_text(encoding="utf-8").replace("platforms: linux/amd64,linux/arm64", "platforms: linux/amd64"),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("platforms: linux/amd64,linux/arm64" in failure for failure in result.failures)


def test_release_readiness_rejects_stale_container_smoke_version(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    workflow = (tmp_path / ".github/workflows/release.yml").read_text(encoding="utf-8")
    workflow += (
        "\n      - run: docker image inspect dotmatch:ci --format "
        "'{{ index .Config.Labels \\\"org.opencontainers.image.version\\\" }}' "
        "| grep '^0.2.0$'\n"
    )
    (tmp_path / ".github/workflows/release.yml").write_text(workflow, encoding="utf-8")

    result = checker.audit(tmp_path)

    assert any("container version smoke test" in failure for failure in result.failures)


def test_release_readiness_rejects_unaligned_c_header_version(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    (tmp_path / "include" / "qdalign.h").write_text('#define QDALN_VERSION "0.1.0-dev"\n', encoding="utf-8")

    result = checker.audit(tmp_path)

    assert any("include/qdalign.h" in failure and "version" in failure for failure in result.failures)


def test_release_readiness_rejects_missing_sdist_metadata(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    (tmp_path / "MANIFEST.in").write_text("include src/qdalign.c\n", encoding="utf-8")

    result = checker.audit(tmp_path)

    assert any("MANIFEST.in" in failure and "codemeta.json" in failure for failure in result.failures)


def test_release_readiness_requires_pretag_ready_target(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    (tmp_path / "Makefile").write_text(
        "pretag-ready:\n"
        "\t$(MAKE) test\n"
        "\t$(MAKE) python-test\n"
        "\tnpm run build\n",
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("pretag-ready target must include $(MAKE) cli-test" in failure for failure in result.failures)
    assert any("pretag-ready target must include $(MAKE) asan" in failure for failure in result.failures)
    assert any("pretag-ready target must include npm run lint" in failure for failure in result.failures)
    assert any("pretag-ready target must include NEXT_OUTPUT=export" in failure for failure in result.failures)


def test_release_readiness_requires_docs_ready_targets(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    makefile = (tmp_path / "Makefile").read_text(encoding="utf-8")
    (tmp_path / "Makefile").write_text(
        makefile
        .replace("repository-ready:\n\t$(MAKE) docs-ready\n", "repository-ready:\n\tpython3 scripts/check_evidence_gallery.py\n")
        .replace("release-ready: python-test python-package-test docs-ready native-exact-gate\n", "release-ready: python-test python-package-test native-exact-gate\n")
        .replace("docs-ready:\n\tpython3 -m sphinx -W -b html docs docs/_build/html\n", ""),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("Makefile must include docs-ready target" in failure for failure in result.failures)
    assert any("Makefile release-ready target must include docs-ready" in failure for failure in result.failures)
    assert any("Makefile repository-ready target must include $(MAKE) docs-ready" in failure for failure in result.failures)


def test_release_readiness_requires_release_ready_to_run_native_exact_gate(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    makefile = (tmp_path / "Makefile").read_text(encoding="utf-8")
    (tmp_path / "Makefile").write_text(
        makefile.replace("release-ready: python-test python-package-test docs-ready native-exact-gate\n", "release-ready: python-test python-package-test docs-ready\n"),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("Makefile release-ready target must include native-exact-gate" in failure for failure in result.failures)


def test_release_readiness_requires_crispr_gate_to_include_k23_comparators(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    makefile = (tmp_path / "Makefile").read_text(encoding="utf-8")
    (tmp_path / "Makefile").write_text(
        makefile.replace(" --require-hamming-k23-comparator 3", ""),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("crispr-comparison-gate target must include --require-hamming-k23-comparator 3" in failure for failure in result.failures)


def test_release_readiness_requires_docs_ready_to_treat_warnings_as_errors(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    makefile = (tmp_path / "Makefile").read_text(encoding="utf-8")
    (tmp_path / "Makefile").write_text(
        makefile.replace(
            "python3 -m sphinx -W -b html docs docs/_build/html",
            "python3 -m sphinx -b html docs docs/_build/html",
        ),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("docs-ready target must build public docs with Sphinx warnings as errors" in failure for failure in result.failures)


def test_release_readiness_rejects_post_release_gates_in_pretag_ready(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    makefile = (tmp_path / "Makefile").read_text(encoding="utf-8")
    (tmp_path / "Makefile").write_text(
        makefile.replace("pretag-ready:\n", "pretag-ready:\n\t$(MAKE) distribution-channels\n"),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("pretag-ready target must not include distribution-channels" in failure for failure in result.failures)


def test_release_readiness_requires_verified_sdist_job(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    workflow = (tmp_path / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    (tmp_path / ".github" / "workflows" / "release.yml").write_text(
        workflow.replace(
            "      - run: python scripts/check_python_wheel.py --sdist-only --out-dir dist\n",
            "      - run: python -m build --sdist --outdir dist\n",
        ),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("sdist job must verify the PyPI source distribution artifact" in failure for failure in result.failures)


def test_release_readiness_requires_bioconda_osx_arm64_opt_in(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    meta = (tmp_path / "packaging" / "bioconda" / "meta.yaml").read_text(encoding="utf-8")
    (tmp_path / "packaging" / "bioconda" / "meta.yaml").write_text(
        meta.replace("extra:\n  additional-platforms:\n    - osx-arm64\n", ""),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("osx-arm64" in failure for failure in result.failures)


def test_release_readiness_requires_packaging_docs_to_describe_bioconda_osx_arm64(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    packaging = (tmp_path / "docs" / "packaging.md").read_text(encoding="utf-8")
    (tmp_path / "docs" / "packaging.md").write_text(
        packaging.replace(
            "The Bioconda recipe opts into osx-arm64 builds so Apple Silicon packages are tested by Bioconda CI.\n",
            "",
        ),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("docs/packaging.md" in failure and "osx-arm64" in failure for failure in result.failures)


def test_release_readiness_requires_readme_to_describe_bioconda_osx_arm64(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    (tmp_path / "README.md").write_text("# DotMatch\n", encoding="utf-8")

    result = checker.audit(tmp_path)

    assert any("README.md" in failure and "osx-arm64" in failure for failure in result.failures)


def test_release_readiness_requires_release_process_to_describe_safety_gates(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    release_process = (tmp_path / "docs" / "release-process.md").read_text(encoding="utf-8")
    (tmp_path / "docs" / "release-process.md").write_text(
        release_process
        .replace("`make docs-ready`, ", "")
        .replace("`make scientific-readiness-ready`, ", "")
        .replace("`make native-exact-gate`, ", "")
        .replace("The release preflight includes `make asan`.\n", ""),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("docs/release-process.md" in failure and "make scientific-readiness-ready" in failure for failure in result.failures)
    assert any("docs/release-process.md" in failure and "make docs-ready" in failure for failure in result.failures)
    assert any("docs/release-process.md" in failure and "make native-exact-gate" in failure for failure in result.failures)
    assert any("docs/release-process.md" in failure and "make asan" in failure for failure in result.failures)


def test_release_readiness_requires_preflight_before_publish_jobs(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    workflow = (tmp_path / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    (tmp_path / ".github" / "workflows" / "release.yml").write_text(
        workflow
        .replace("  preflight:\n", "  missing-preflight:\n")
        .replace("    needs: [preflight]\n", "")
        .replace("    needs: [preflight, sdist, wheel, linux-repaired-wheels]\n", "    needs: [sdist, wheel, linux-repaired-wheels]\n")
        .replace("    needs: [preflight, wheel, sdist, linux-repaired-wheels]\n", "    needs: [wheel, sdist, linux-repaired-wheels]\n"),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("release workflow missing preflight job" in failure for failure in result.failures)
    assert any("container publish job must depend on preflight" in failure for failure in result.failures)
    assert any("PyPI publish job must depend on preflight, sdist, macOS wheel, and repaired Linux wheels" in failure for failure in result.failures)
    assert any("GitHub release job must depend on preflight, wheels, sdist, and repaired Linux wheels" in failure for failure in result.failures)


def test_release_readiness_requires_repository_ready_in_preflight(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    workflow = (tmp_path / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    (tmp_path / ".github" / "workflows" / "release.yml").write_text(
        workflow.replace("      - run: make repository-ready\n", ""),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("preflight job must run make repository-ready" in failure for failure in result.failures)


def test_release_readiness_requires_tests_in_preflight(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    workflow = (tmp_path / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    (tmp_path / ".github" / "workflows" / "release.yml").write_text(
        workflow
        .replace("      - run: make test\n", "")
        .replace("      - run: make cli-test\n", "")
        .replace("      - run: make asan\n", "")
        .replace("      - run: make python-test\n", "")
        .replace("      - run: python -m pip install build pytest\n", "      - run: python -m pip install build\n"),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("preflight job must install pytest" in failure for failure in result.failures)
    assert any("preflight job must run make test" in failure for failure in result.failures)
    assert any("preflight job must run make cli-test" in failure for failure in result.failures)
    assert any("preflight job must run make asan" in failure for failure in result.failures)
    assert any("preflight job must run make python-test" in failure for failure in result.failures)


def test_release_readiness_requires_docs_tooling_in_preflight(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    workflow = (tmp_path / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    (tmp_path / ".github" / "workflows" / "release.yml").write_text(
        workflow.replace("      - run: python -m pip install -r docs/requirements.txt\n", ""),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("preflight job must install documentation tooling" in failure for failure in result.failures)


def test_release_readiness_rejects_mutable_action_refs_in_release_workflows(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    release_wf = tmp_path / ".github" / "workflows" / "release.yml"
    release_wf.write_text(
        release_wf.read_text(encoding="utf-8").replace(
            "pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086 # release/v1",
            "pypa/gh-action-pypi-publish@release/v1",
        ),
        encoding="utf-8",
    )
    approved_wf = tmp_path / ".github" / "workflows" / "approved-release.yml"
    approved_wf.write_text(
        approved_wf.read_text(encoding="utf-8").replace(
            "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7",
            "actions/checkout@v7",
        ),
        encoding="utf-8",
    )
    retry_wf = tmp_path / ".github" / "workflows" / "release-retry.yml"
    retry_wf.write_text(
        retry_wf.read_text(encoding="utf-8").replace(
            "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7",
            "actions/setup-python@v7",
        ),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("release.yml" in failure and "40-character commit SHA" in failure for failure in result.failures)
    assert any("approved-release.yml" in failure and "40-character commit SHA" in failure for failure in result.failures)
    assert any("release-retry.yml" in failure and "40-character commit SHA" in failure for failure in result.failures)


def test_release_readiness_requires_provenance_attestations_and_permissions(tmp_path):
    checker = _load_checker()
    _write_release_repo(tmp_path)
    release_wf = tmp_path / ".github" / "workflows" / "release.yml"
    release_wf.write_text(
        release_wf.read_text(encoding="utf-8")
        .replace("      attestations: write\n", "")
        .replace("      - uses: actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8 # v4\n", ""),
        encoding="utf-8",
    )

    result = checker.audit(tmp_path)

    assert any("container job must request attestations: write" in failure for failure in result.failures)
    assert any("container job must attest container image build provenance" in failure for failure in result.failures)
    assert any("github-release job must request attestations: write" in failure for failure in result.failures)
    assert any("github-release job must attest release artifact build provenance" in failure for failure in result.failures)

