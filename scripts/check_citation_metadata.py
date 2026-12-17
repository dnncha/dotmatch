#!/usr/bin/env python3
"""Audit citation and discovery metadata for release consistency."""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from pathlib import Path


REQUIRED_KEYWORDS = [
    "bioinformatics",
    "computational biology",
    "CRISPR",
    "FASTQ",
    "known-target assignment",
]
REPOSITORY_URL = "https://github.com/dnncha/dotmatch"
AUTHOR_GIVEN = "Donncha"
AUTHOR_FAMILY = "O'Toole"
AUTHOR_ORCID = "0009-0003-5012-7229"


class AuditResult:
    def __init__(self) -> None:
        self.passed: list[str] = []
        self.failures: list[str] = []

    @property
    def ok(self) -> bool:
        return not self.failures


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _read_json(path: Path) -> dict:
    return json.loads(_read(path))


def _project_version(root: Path) -> str:
    text = _read(root / "pyproject.toml")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, flags=re.M)
    return match.group(1) if match else ""


def _project_license(root: Path) -> str:
    text = _read(root / "pyproject.toml")
    match = re.search(r'^license\s*=\s*"([^"]+)"', text, flags=re.M)
    return match.group(1) if match else ""


def _toml_section(text: str, section: str) -> str:
    match = re.search(rf"^\[{re.escape(section)}\]\s*$", text, flags=re.M)
    if not match:
        return ""
    start = match.end()
    next_section = re.search(r"^\[[^\]]+\]\s*$", text[start:], flags=re.M)
    end = start + next_section.start() if next_section else len(text)
    return text[start:end]


def _toml_scalar(section: str, key: str) -> str:
    match = re.search(rf'^{re.escape(key)}\s*=\s*"([^"]*)"', section, flags=re.M)
    return match.group(1) if match else ""


def _toml_array(section: str, key: str) -> list[str]:
    match = re.search(rf"^{re.escape(key)}\s*=\s*\[(.*?)\]", section, flags=re.M | re.S)
    if not match:
        return []
    return re.findall(r'"([^"]+)"', match.group(1))


def _toml_table(section: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in re.findall(r'^([A-Za-z0-9_-]+)\s*=\s*"([^"]*)"', section, flags=re.M):
        values[key] = value
    return values


def _unquote(value: str) -> str:
    text = value.strip()
    if len(text) >= 2 and text[0] in {"'", '"'} and text[-1] == text[0]:
        return text[1:-1]
    return text


def _cff_scalar(text: str, key: str) -> str:
    match = re.search(rf"^{re.escape(key)}:\s*(.+)$", text, flags=re.M)
    return _unquote(match.group(1)) if match else ""


def _cff_keywords(text: str) -> list[str]:
    match = re.search(r"^keywords:\s*$((?:\n\s+-\s+.+)+)", text, flags=re.M)
    if not match:
        return []
    values = []
    for line in match.group(1).splitlines():
        item = line.strip()
        if item.startswith("- "):
            values.append(_unquote(item[2:]))
    return values


def _has_release_doi_field(path: Path) -> bool:
    if path.name == "CITATION.cff":
        return re.search(r"^\s*doi\s*:", _read(path), flags=re.I | re.M) is not None
    if path.suffix == ".json":
        data = _read_json(path)
        return any(key in data for key in {"doi", "conceptdoi"})
    return False


def _doi_values(path: Path) -> list[str]:
    if path.name == "CITATION.cff":
        doi = _cff_scalar(_read(path), "doi")
        return [doi] if doi else []
    if path.suffix == ".json":
        data = _read_json(path)
        values = []
        for key in ["doi", "conceptdoi"]:
            if data.get(key):
                values.append(str(data[key]))
        return values
    return []


def _zenodo_record_status(doi: str) -> bool | None:
    match = re.fullmatch(r"10\.5281/zenodo\.(\d+)", doi, flags=re.I)
    if not match:
        return None
    url = f"https://zenodo.org/api/records/{match.group(1)}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (compatible; DotMatch citation-metadata verifier; "
            "+https://github.com/dnncha/dotmatch)"
        ),
        "Accept": "application/json",
    }
    for attempt in range(2):
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                if not 200 <= int(response.status) < 300:
                    continue
                record = json.load(response)
                return doi.lower() in {
                    str(record.get("doi") or "").lower(),
                    str(record.get("conceptdoi") or "").lower(),
                }
        except Exception:
            if attempt == 0:
                time.sleep(1)
    return None


def _zenodo_record_confirms_doi(doi: str) -> bool:
    return _zenodo_record_status(doi) is True


def _doi_handle_api_confirms_doi(doi: str) -> bool:
    url = f"https://doi.org/api/handles/{doi}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (compatible; DotMatch citation-metadata verifier; "
            "+https://github.com/dnncha/dotmatch)"
        ),
        "Accept": "application/json",
    }
    for attempt in range(2):
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                if not 200 <= int(response.status) < 300:
                    continue
                payload = json.load(response)
                if payload.get("responseCode") != 1:
                    return False
                if str(payload.get("handle") or "").lower() != doi.lower():
                    return False
                values = payload.get("values") or []
                return any(
                    isinstance(item, dict)
                    and item.get("type") == "URL"
                    and isinstance(item.get("data"), dict)
                    and bool(str(item["data"].get("value") or "").strip())
                    for item in values
                )
        except Exception:
            if attempt == 0:
                time.sleep(1)
    return False


def _doi_resolves(doi: str) -> bool:
    url = f"https://doi.org/{doi}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (compatible; DotMatch citation-metadata verifier; "
            "+https://github.com/dnncha/dotmatch)"
        ),
        "Accept": "text/html,application/xhtml+xml",
    }
    for method in ("HEAD", "GET"):
        for attempt in range(2):
            request = urllib.request.Request(url, headers=headers, method=method)
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    if 200 <= int(response.status) < 400:
                        return True
            except Exception:
                if attempt == 0:
                    time.sleep(1)
    zenodo_status = _zenodo_record_status(doi)
    if zenodo_status is not None:
        return zenodo_status
    return _doi_handle_api_confirms_doi(doi)


def _check_keywords(source: str, keywords: list[str], result: AuditResult) -> None:
    observed = {keyword.lower() for keyword in keywords}
    for keyword in REQUIRED_KEYWORDS:
        if keyword.lower() not in observed:
            result.failures.append(f"{source} missing discovery keyword: {keyword}")


def _check_pyproject_discovery(root: Path, result: AuditResult) -> None:
    text = _read(root / "pyproject.toml")
    project = _toml_section(text, "project")
    urls = _toml_table(_toml_section(text, "project.urls"))
    description = _toml_scalar(project, "description")
    keywords = _toml_array(project, "keywords")
    classifiers = _toml_array(project, "classifiers")

    _check_keywords("pyproject.toml", keywords, result)
    description_lc = description.lower()
    for fragment, label in [
        ("known-target short-dna assignment", "known-target short-DNA assignment"),
        ("crispr", "CRISPR"),
        ("barcode", "barcode"),
        ("fastq", "FASTQ"),
    ]:
        if fragment not in description_lc:
            result.failures.append(f"pyproject.toml description must mention {label}")
    if "Topic :: Scientific/Engineering :: Bio-Informatics" not in classifiers:
        result.failures.append("pyproject.toml classifiers must include Topic :: Scientific/Engineering :: Bio-Informatics")
    if "Intended Audience :: Science/Research" not in classifiers:
        result.failures.append("pyproject.toml classifiers must include Intended Audience :: Science/Research")
    if urls.get("Homepage") != "https://dnncha.github.io/dotmatch/":
        result.failures.append("pyproject.toml Homepage must point to the DotMatch site")
    if urls.get("Repository") != REPOSITORY_URL:
        result.failures.append("pyproject.toml Repository must point to GitHub")
    if urls.get("Issues") != f"{REPOSITORY_URL}/issues":
        result.failures.append("pyproject.toml project URLs must include Issues")
    if urls.get("Documentation") != "https://dotmatch.readthedocs.io/en/latest/":
        result.failures.append("pyproject.toml project URLs must include Documentation")


def _check_user_citation_surface(root: Path, version: str, title: str, result: AuditResult) -> None:
    readme = _read(root / "README.md")
    methods = _read(root / "docs" / "methods-and-citation.md")
    docs_index = _read(root / "docs" / "index.md")
    getting_started = _read(root / "docs" / "getting-started.md")
    trust_scope = _read(root / "docs" / "trust-and-scope.md")
    citation_text = f"O'Toole D. {title}. Software release v{version}. {REPOSITORY_URL}"
    for source, text in [("README.md", readme), ("docs/methods-and-citation.md", methods)]:
        if "CITATION.cff" not in text:
            result.failures.append(f"{source} must point users to CITATION.cff")
        if "dotmatch citation" not in text:
            result.failures.append(f"{source} must mention the dotmatch citation command")
    for source, text in [
        ("docs/index.md", docs_index),
        ("docs/getting-started.md", getting_started),
        ("docs/trust-and-scope.md", trust_scope),
    ]:
        if "methods-and-citation" not in text:
            result.failures.append(f"{source} must link to Methods and Citation")
    if "dotmatch citation" not in getting_started:
        result.failures.append("docs/getting-started.md must mention the dotmatch citation command")
    if "CITATION.cff" not in getting_started:
        result.failures.append("docs/getting-started.md must point users to CITATION.cff")
    if citation_text not in methods:
        result.failures.append("docs/methods-and-citation.md must include the current suggested citation")


def _check_versions(root: Path, citation: dict, codemeta: dict, zenodo: dict, result: AuditResult) -> None:
    versions = {
        "pyproject.toml": _project_version(root),
        "CITATION.cff": str(citation.get("version") or ""),
        "codemeta.json version": str(codemeta.get("version") or ""),
        "codemeta.json softwareVersion": str(codemeta.get("softwareVersion") or ""),
        ".zenodo.json": str(zenodo.get("version") or ""),
    }
    missing = [name for name, version in versions.items() if not version]
    for name in missing:
        result.failures.append(f"{name} must declare version")
    unique = sorted({version for version in versions.values() if version})
    if len(unique) > 1:
        detail = ", ".join(f"{name}={version}" for name, version in sorted(versions.items()) if version)
        result.failures.append(f"citation metadata version mismatch: {detail}")


def audit(root: Path) -> AuditResult:
    root = root.resolve()
    result = AuditResult()
    try:
        citation_text = _read(root / "CITATION.cff")
        citation = {
            "title": _cff_scalar(citation_text, "title"),
            "version": _cff_scalar(citation_text, "version"),
            "repository-code": _cff_scalar(citation_text, "repository-code"),
            "license": _cff_scalar(citation_text, "license"),
            "abstract": _cff_scalar(citation_text, "abstract"),
            "keywords": _cff_keywords(citation_text),
        }
        codemeta = _read_json(root / "codemeta.json")
        zenodo = _read_json(root / ".zenodo.json")
    except Exception as exc:
        result.failures.append(f"citation metadata could not be read: {exc}")
        return result

    _check_versions(root, citation, codemeta, zenodo, result)

    cff_title = str(citation.get("title") or "")
    zenodo_title = str(zenodo.get("title") or "")
    if not cff_title or not zenodo_title or cff_title != zenodo_title:
        result.failures.append(f"citation metadata title mismatch: CITATION.cff={cff_title!r}, .zenodo.json={zenodo_title!r}")

    pyproject_license = _project_license(root)
    if pyproject_license != "Apache-2.0":
        result.failures.append("pyproject.toml license must be Apache-2.0")
    if citation.get("license") != "Apache-2.0":
        result.failures.append("CITATION.cff license must be Apache-2.0")
    if str(codemeta.get("license") or "").find("Apache-2.0") == -1:
        result.failures.append("codemeta.json license must reference Apache-2.0")
    if zenodo.get("license") != "Apache-2.0":
        result.failures.append(".zenodo.json license must be Apache-2.0")

    if citation.get("repository-code") != REPOSITORY_URL:
        result.failures.append("CITATION.cff repository-code must point to the canonical repository")
    if codemeta.get("codeRepository") != REPOSITORY_URL or codemeta.get("url") != REPOSITORY_URL:
        result.failures.append("codemeta.json repository URLs must point to the canonical repository")
    related_urls = [item.get("identifier") for item in zenodo.get("related_identifiers", []) if isinstance(item, dict)]
    if REPOSITORY_URL not in related_urls:
        result.failures.append(".zenodo.json related_identifiers must include the canonical repository")

    if AUTHOR_GIVEN not in citation_text or AUTHOR_FAMILY not in citation_text:
        result.failures.append("CITATION.cff must include the release author")
    if AUTHOR_ORCID not in citation_text:
        result.failures.append("CITATION.cff must include the release author ORCID")
    authors = codemeta.get("author") or []
    if not any(item.get("givenName") == AUTHOR_GIVEN and item.get("familyName") == AUTHOR_FAMILY for item in authors if isinstance(item, dict)):
        result.failures.append("codemeta.json must include the release author")
    if not any(AUTHOR_ORCID in str(item.get("@id") or item.get("identifier") or "") for item in authors if isinstance(item, dict)):
        result.failures.append("codemeta.json must include the release author ORCID")
    creators = zenodo.get("creators") or []
    if not any(AUTHOR_FAMILY in str(item.get("name") or "") and AUTHOR_GIVEN in str(item.get("name") or "") for item in creators if isinstance(item, dict)):
        result.failures.append(".zenodo.json must include the release creator")
    if not any(str(item.get("orcid") or "") == AUTHOR_ORCID for item in creators if isinstance(item, dict)):
        result.failures.append(".zenodo.json must include the release creator ORCID")

    _check_keywords("CITATION.cff", list(citation.get("keywords") or []), result)
    _check_keywords("codemeta.json", [str(value) for value in codemeta.get("keywords") or []], result)
    _check_keywords(".zenodo.json", [str(value) for value in zenodo.get("keywords") or []], result)
    _check_pyproject_discovery(root, result)
    _check_user_citation_surface(root, _project_version(root), cff_title, result)

    doi_paths = [root / "CITATION.cff", root / "codemeta.json", root / ".zenodo.json"]
    doi_values = [doi for path in doi_paths for doi in _doi_values(path)]
    if doi_values:
        for doi in doi_values:
            if not _doi_resolves(doi):
                result.failures.append(f"DOI does not resolve through doi.org: {doi}")
    else:
        result.passed.append("DOI fields deferred until Zenodo release")

    if result.ok:
        result.passed.append("citation metadata aligned")
        result.passed.append("citation discovery metadata complete")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="repository root")
    args = parser.parse_args()

    result = audit(Path(args.root))
    for item in result.passed:
        print(f"PASS: {item}")
    for item in result.failures:
        print(f"FAIL: {item}")
    if result.ok:
        print("CITATION METADATA: PASS")
        return 0
    print("CITATION METADATA: FAIL")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
