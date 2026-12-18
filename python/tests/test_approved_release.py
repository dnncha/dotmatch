"""Release guards are tested without publishing or contacting external services."""
import hashlib
import importlib.util
import inspect
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('approved_release', ROOT / 'scripts/approved_release.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def request(**changes):
    return dict({'version': '0.5.0', 'tag': 'v0.5.0', 'authorized': True}, **changes)


def test_authorized_request_is_limited_to_canonical_stable_release():
    assert release.validate_request(request(), '0.5.0', 'dnncha/dotmatch') == 'v0.5.0'
    for value, version, repository in [
        (request(authorized=False), '0.5.0', 'dnncha/dotmatch'),
        (request(authorized=1), '0.5.0', 'dnncha/dotmatch'),
        (request(), '0.5.1', 'dnncha/dotmatch'),
        (request(tag='v0.4.1'), '0.5.0', 'dnncha/dotmatch'),
        (request(), '0.5.0', 'another/dotmatch'),
        (request(version='0.5.0rc1', tag='v0.5.0rc1'), '0.5.0rc1', 'dnncha/dotmatch'),
    ]:
        with pytest.raises(RuntimeError):
            release.validate_request(value, version, repository)


def completed(sha='abc'):
    return [dict(id=index, path=path, head_sha=sha, status='completed', conclusion='success') for index, path in enumerate(sorted(release.REQUIRED_WORKFLOWS), 1)]


def test_every_required_check_must_pass_for_the_exact_commit():
    assert release.workflow_verdict(completed(), 'abc')
    assert not release.workflow_verdict(completed('other'), 'abc')
    assert not release.workflow_verdict(completed()[:-1], 'abc')
    rows = completed()
    rows[0].update(status='in_progress', conclusion=None)
    assert not release.workflow_verdict(rows, 'abc')


@pytest.mark.parametrize('conclusion', ['failure', 'cancelled', 'timed_out', 'skipped'])
def test_failed_or_skipped_checks_cannot_release(conclusion):
    rows = completed()
    rows[0]['conclusion'] = conclusion
    with pytest.raises(RuntimeError, match='Required workflow failed'):
        release.workflow_verdict(rows, 'abc')


def test_latest_run_wins_and_unrelated_runs_do_not_satisfy_the_gate():
    rows = completed()
    old = dict(rows[0], id=0, conclusion='failure')
    assert release.workflow_verdict(rows + [old], 'abc')
    newer = dict(rows[0], id=100, status='in_progress', conclusion=None)
    assert not release.workflow_verdict(rows + [newer], 'abc')
    assert not release.workflow_verdict([dict(id=1, head_sha='abc', path='unrelated.yml', status='completed', conclusion='success')], 'abc')


def test_release_manifest_checks_every_listed_file(tmp_path):
    data = b'release artifact'
    path = tmp_path / 'dotmatch-0.5.0.tar.gz'
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    (tmp_path / 'SHA256SUMS.txt').write_text(digest + '  ' + path.name + '\n')
    assert release.checksum_manifest(tmp_path) == {path.name: digest}
    path.write_bytes(b'changed bytes')
    with pytest.raises(RuntimeError, match='hash mismatch'):
        release.checksum_manifest(tmp_path)


@pytest.mark.parametrize('entry', ['../escape.whl', '/absolute.whl', 'nested/file.whl'])
def test_release_manifest_rejects_paths_outside_asset_directory(tmp_path, entry):
    (tmp_path / 'SHA256SUMS.txt').write_text('a' * 64 + '  ' + entry + '\n')
    with pytest.raises(RuntimeError, match='Unsafe'):
        release.checksum_manifest(tmp_path)


def test_release_manifest_rejects_duplicate_missing_or_empty_artifacts(tmp_path):
    manifest = tmp_path / 'SHA256SUMS.txt'
    manifest.write_text('')
    with pytest.raises(RuntimeError, match='No release artifacts'):
        release.checksum_manifest(tmp_path)
    manifest.write_text('a' * 64 + '  missing.whl\n')
    with pytest.raises(RuntimeError, match='missing'):
        release.checksum_manifest(tmp_path)
    file = tmp_path / 'artifact.whl'
    file.write_bytes(b'x')
    line = hashlib.sha256(b'x').hexdigest() + '  artifact.whl\n'
    manifest.write_text(line + line)
    with pytest.raises(RuntimeError, match='duplicate'):
        release.checksum_manifest(tmp_path)


def test_publication_gate_checks_the_installed_evaluation_packet_command():
    source = inspect.getsource(release.verify_publication)
    assert "'evaluation-packet', 'template'" in source
    assert "'evaluation_packet_template': True" in source


def test_container_release_smoke_matches_the_evaluator_help_text():
    workflow = (ROOT / '.github/workflows/release.yml').read_text()
    help_source = (ROOT / 'python/dotmatch/evaluation_packet.py').read_text()
    assertion = "grep -F 'independent-evaluation packets'"
    assert workflow.count(assertion) == 2
    assert 'independent-evaluation packets' in help_source.splitlines()[0]

def test_existing_release_turns_future_main_change_into_validated_maintenance(monkeypatch, capsys):
    monkeypatch.setenv('GITHUB_REF', 'refs/heads/main')
    monkeypatch.setattr(release, 'context', lambda: ('0.6.3', 'v0.6.3', 'maintenance-sha', {}))
    monkeypatch.setattr(release, 'existing_tag_commit', lambda tag: 'released-sha')
    monkeypatch.setattr(release, 'github', lambda path: pytest.fail(f'unexpected GitHub poll: {path}'))

    release.tag_release()

    output = capsys.readouterr().out
    assert 'v0.6.3 already immutably records released commit released-sha' in output
    assert 'validated maintenance commit maintenance-sha will not be tagged or published' in output



def test_release_request_triggers_every_path_filtered_required_workflow():
    import re

    for workflow in release.REQUIRED_WORKFLOWS:
        text = (ROOT / workflow).read_text()
        match = re.search(r"^  push:\n(.*?)(?=^  [a-z_]+:|^permissions:|^jobs:)", text, re.M | re.S)
        if match and "paths:" in match.group(1):
            assert ".github/release-request.json" in match.group(1), workflow


def test_verify_attestations_checks_every_release_artifact_and_ghcr_digest(tmp_path, monkeypatch):
    wheel = tmp_path / 'dotmatch-0.7.0-cp311-cp311-manylinux_2_17_x86_64.whl'
    sdist = tmp_path / 'dotmatch-0.7.0.tar.gz'
    wheel.write_bytes(b'wheel')
    sdist.write_bytes(b'sdist')
    expected = {wheel.name: 'a' * 64, sdist.name: 'b' * 64}
    digest = 'sha256:' + 'c' * 64
    calls = []

    def fake_command(*args, **_kwargs):
        calls.append(args)
        return 'Verification succeeded!'

    monkeypatch.setattr(release, 'command', fake_command)

    outcome = release.verify_attestations(tmp_path, expected, digest)

    assert outcome == {
        'verified': True,
        'artifacts': [wheel.name, sdist.name],
        'ghcr_digest': digest,
    }
    assert calls == [
        ('gh', 'attestation', 'verify', str(wheel), '--repo', release.REPOSITORY),
        ('gh', 'attestation', 'verify', str(sdist), '--repo', release.REPOSITORY),
        ('gh', 'attestation', 'verify', f'oci://ghcr.io/{release.REPOSITORY}@{digest}', '--repo', release.REPOSITORY),
    ]


def test_verify_attestations_raises_when_artifact_or_container_attestation_fails(tmp_path, monkeypatch):
    import subprocess

    wheel = tmp_path / 'dotmatch-0.7.0-cp311-cp311-macosx_14_0_arm64.whl'
    wheel.write_bytes(b'wheel')
    expected = {wheel.name: 'a' * 64}
    digest = 'sha256:' + 'd' * 64

    def fail_on_wheel(*args, **_kwargs):
        raise subprocess.CalledProcessError(1, list(args))

    monkeypatch.setattr(release, 'command', fail_on_wheel)
    with pytest.raises(RuntimeError, match='Build provenance attestation verification failed for ' + wheel.name):
        release.verify_attestations(tmp_path, expected, digest)

    def fail_on_oci(*args, **_kwargs):
        if str(args[3]).startswith('oci://'):
            raise subprocess.CalledProcessError(1, list(args))
        return 'ok'

    monkeypatch.setattr(release, 'command', fail_on_oci)
    with pytest.raises(RuntimeError, match='oci://ghcr.io/dnncha/dotmatch@' + digest):
        release.verify_attestations(tmp_path, expected, digest)


def test_publication_gate_verifies_and_records_attestations():
    source = inspect.getsource(release.verify_publication)
    assert 'verify_attestations(assets, expected, digest)' in source
    assert "'attestations_verified': True" in source
    assert "'attestations': attestations" in source

