"""Offline updater integrity, preflight and rollback; no real GitHub writes."""

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest


@pytest.fixture
def updater():
    path = Path(__file__).parents[1] / 'scripts/apply_update.py'
    spec = importlib.util.spec_from_file_location('runtime_update_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_update(module, tmp_path):
    old = {}
    new = {}
    for relative in sorted(module.RUNTIME_FILES):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        old[relative] = b'old = True\n' if relative.endswith('.py') else b'old source\n'
        new[relative] = b'new = True\n' if relative.endswith('.py') else b'new source\n'
        path.write_bytes(old[relative])
    (tmp_path / '.env').write_text('PRIVATE SETTINGS')
    (tmp_path / 'models-cache').mkdir()
    (tmp_path / 'models-cache/model.bin').write_bytes(b'model weights')
    manifest = {'version': '0.8.2', 'files': {name: hashlib.sha256(data).hexdigest() for name, data in new.items()}}

    def fetch(url):
        name = url.split('/backend/', 1)[1]
        return json.dumps(manifest).encode() if name == 'runtime-update-v082.json' else new[name]

    return old, new, manifest, fetch


def test_verified_patch_installs_and_keeps_source_backup(updater, tmp_path):
    old, new, _, fetch = fixture_update(updater, tmp_path)
    backup = updater.apply_update(tmp_path, 'a' * 40, fetch)
    for name, data in new.items():
        assert (tmp_path / name).read_bytes() == data
        assert (backup / name).read_bytes() == old[name]
    assert (tmp_path / '.env').read_text() == 'PRIVATE SETTINGS'
    assert (tmp_path / 'models-cache/model.bin').read_bytes() == b'model weights'


@pytest.mark.parametrize('failure', ['hash', 'path', 'syntax', 'revision'])
def test_bad_patch_fails_before_any_source_is_replaced(updater, tmp_path, failure):
    old, new, manifest, fetch = fixture_update(updater, tmp_path)
    if failure == 'hash':
        new['app/main.py'] = b'corrupt'
    elif failure == 'path':
        manifest['files']['../outside.py'] = 'a' * 64
    elif failure == 'syntax':
        new['app/main.py'] = b'def broken(:\n'
        manifest['files']['app/main.py'] = hashlib.sha256(new['app/main.py']).hexdigest()
    with pytest.raises((ValueError, SyntaxError)):
        updater.apply_update(tmp_path, 'main' if failure == 'revision' else 'a' * 40, fetch)
    assert all((tmp_path / name).read_bytes() == data for name, data in old.items())
    assert not (tmp_path / 'upgrade-backups').exists()


def test_copy_failure_restores_already_replaced_sources(updater, tmp_path, monkeypatch):
    old, _, _, fetch = fixture_update(updater, tmp_path)
    original = updater.write_atomic
    calls = []

    def fail_once(path, data):
        calls.append(path)
        if len(calls) == 3:
            raise OSError('Simulated write failure')
        original(path, data)

    monkeypatch.setattr(updater, 'write_atomic', fail_once)
    with pytest.raises(RuntimeError, match='were restored'):
        updater.apply_update(tmp_path, 'a' * 40, fetch)
    assert all((tmp_path / name).read_bytes() == data for name, data in old.items())


@pytest.mark.parametrize('problem', [None, 'duplicate', 'oversize', 'corrupt'])
def test_local_private_repo_archive_needs_no_network_and_validates_before_install(updater, tmp_path, problem):
    old, new, manifest, _ = fixture_update(updater, tmp_path)
    archive = tmp_path / 'downloaded.zip'
    with ZipFile(archive, 'w', ZIP_DEFLATED) as target:
        target.writestr('WorldLens-branch/backend/runtime-update-v082.json', json.dumps(manifest))
        if problem == 'duplicate':
            target.writestr('another/backend/runtime-update-v082.json', json.dumps(manifest))
        for name, data in new.items():
            if name == 'app/main.py' and problem in ('oversize', 'corrupt'):
                data = b'broken' if problem == 'corrupt' else b'x' * (2 * 1024 * 1024 + 1)
            target.writestr('WorldLens-branch/backend/' + name, data)

    def forbidden(*args):
        pytest.fail('Local archive attempted a network request')

    if problem:
        with pytest.raises(ValueError):
            updater.apply_update(tmp_path, fetch=forbidden, archive=archive)
        assert all((tmp_path / name).read_bytes() == data for name, data in old.items())
    else:
        updater.apply_update(tmp_path, fetch=forbidden, archive=archive)
        assert all((tmp_path / name).read_bytes() == data for name, data in new.items())
        assert (tmp_path / '.env').read_text() == 'PRIVATE SETTINGS'


@pytest.mark.parametrize('method', ['archive', 'source'])
def test_patch_runs_in_a_fresh_python_process(updater, tmp_path, method):
    old, _, _, _ = fixture_update(updater, tmp_path)
    root = Path(__file__).parents[2]
    spec = importlib.util.spec_from_file_location('build_patch_test', root / 'scripts/build_runtime_patch.py')
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    backend = root / 'backend'
    app_and_web_files = {path.relative_to(backend).as_posix()
                         for pattern in ('app/*.py', 'web/*')
                         for path in backend.glob(pattern) if path.is_file()}
    assert app_and_web_files <= updater.RUNTIME_FILES
    if method == 'archive':
        archive = builder.build(tmp_path / 'WorldLens_v0.8.2_patch.zip')
        command = [sys.executable, str(archive)]
    else:
        command = [sys.executable, str(root / 'backend/scripts/apply_update.py'),
                   '--source', str(root / 'backend')]
    result = subprocess.run([*command, '--backend', str(tmp_path)],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert 'Updated WorldLens runtime files to v0.8.2' in result.stdout
    for name in old:
        assert (tmp_path / name).read_bytes() == (root / 'backend' / name).read_bytes()
    assert (tmp_path / '.env').read_text() == 'PRIVATE SETTINGS'
    assert (tmp_path / 'models-cache/model.bin').read_bytes() == b'model weights'


def test_latest_updater_can_read_a_previous_v082_package(updater, tmp_path):
    old, new, manifest, _ = fixture_update(updater, tmp_path)
    manifest['files'] = {name: digest for name, digest in manifest['files'].items()
                         if name in updater.LEGACY_RUNTIME_FILES}
    archive = tmp_path / 'previous-v082.zip'
    with ZipFile(archive, 'w', ZIP_DEFLATED) as target:
        target.writestr('backend/' + updater.MANIFEST_NAME, json.dumps(manifest))
        for name in manifest['files']:
            target.writestr('backend/' + name, new[name])

    updater.apply_update(tmp_path, archive=archive)
    for name in updater.RUNTIME_FILES:
        expected = new[name] if name in updater.LEGACY_RUNTIME_FILES else old[name]
        assert (tmp_path / name).read_bytes() == expected


@pytest.mark.parametrize('problem', [None, 'checksum', 'missing', 'escape', 'oversize'])
def test_source_checkout_preflights_all_files_without_network(updater, tmp_path, problem):
    backend = tmp_path / 'installed'
    old, new, manifest, _ = fixture_update(updater, backend)
    checkout = tmp_path / 'checkout/backend'
    checkout.mkdir(parents=True)
    for name, data in new.items():
        path = checkout / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (checkout / updater.MANIFEST_NAME).write_text(json.dumps(manifest))
    (checkout / '.env').write_text('DO NOT INSTALL THIS')
    changed = checkout / 'app/main.py'
    if problem == 'checksum':
        changed.write_bytes(b'corrupt')
    elif problem == 'missing':
        changed.unlink()
    elif problem == 'escape':
        changed.unlink()
        changed.symlink_to(backend / 'app/main.py')
    elif problem == 'oversize':
        changed.write_bytes(b'x' * (2 * 1024 * 1024 + 1))

    def forbidden(*args):
        pytest.fail('Local checkout attempted a network request')

    if problem:
        with pytest.raises((OSError, ValueError)):
            updater.apply_update(backend, fetch=forbidden, source=checkout)
        assert all((backend / name).read_bytes() == data for name, data in old.items())
        assert not (backend / 'upgrade-backups').exists()
    else:
        updater.apply_update(backend, fetch=forbidden, source=checkout)
        assert all((backend / name).read_bytes() == data for name, data in new.items())
    assert (backend / '.env').read_text() == 'PRIVATE SETTINGS'
    assert (backend / 'models-cache/model.bin').read_bytes() == b'model weights'


@pytest.mark.parametrize(('with_attributes', 'forced_eol'), [(False, False), (True, False), (True, True)])
def test_windows_git_checkout_preserves_hashes_and_existing_checkout_recovers(updater, tmp_path, with_attributes, forced_eol):
    git = shutil.which('git')
    if git is None:
        pytest.skip('Git is required to exercise real checkout line-ending conversion.')
    root = Path(__file__).parents[2]
    repository = tmp_path / 'source-repository'
    repository.mkdir()
    checkout = tmp_path / 'checkout'
    installed = tmp_path / 'installed'
    old, _, _, _ = fixture_update(updater, installed)
    canonical = {name: (root / 'backend' / name).read_bytes() for name in updater.RUNTIME_FILES}
    for name, data in canonical.items():
        path = repository / 'backend' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (repository / 'backend' / updater.MANIFEST_NAME).write_bytes(
        (root / 'backend' / updater.MANIFEST_NAME).read_bytes())
    (repository / 'updates').mkdir()
    (repository / 'updates/WorldLens_v0.8.2_patch.zip').write_bytes(
        (root / 'updates/WorldLens_v0.8.2_patch.zip').read_bytes())
    if with_attributes:
        (repository / '.gitattributes').write_bytes((root / '.gitattributes').read_bytes())
    environment = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_ATTR_NOSYSTEM='1')

    def git_command(*args):
        return subprocess.run([git, *args], check=True, capture_output=True,
                              env=environment, timeout=30)

    git_command('init', str(repository))
    git_command('-C', str(repository), '-c', 'core.autocrlf=false', 'add', '.')
    git_command('-C', str(repository), '-c', 'user.name=WorldLens test',
                '-c', 'user.email=worldlens-test@example.invalid', 'commit', '-m', 'Test source')
    git_command('clone', '--config', 'core.autocrlf=true', str(repository), str(checkout))
    if forced_eol:
        # A local attribute has precedence over both core.autocrlf and root attributes.
        (checkout / '.git/info/attributes').write_text('backend/** text eol=crlf\n')
        for name in [*updater.RUNTIME_FILES, updater.MANIFEST_NAME]:
            (checkout / 'backend' / name).unlink()
        git_command('-C', str(checkout), 'checkout-index', '--all', '--force')

    def install(archive=False):
        command = ([sys.executable, str(checkout / 'updates/WorldLens_v0.8.2_patch.zip')]
                   if archive else [sys.executable, str(checkout / 'backend/scripts/apply_update.py'),
                                    '--source', str(checkout / 'backend')])
        return subprocess.run([*command, '--backend', str(installed)],
                              capture_output=True, text=True, env=environment, timeout=30)

    if not with_attributes or forced_eol:
        assert b'\r\n' in (checkout / 'backend/app/__init__.py').read_bytes()
        result = install()
        assert result.returncode == 1
        assert 'Checksum mismatch: app/__init__.py' in result.stderr
        assert all((installed / name).read_bytes() == data for name, data in old.items())
        assert not (installed / 'upgrade-backups').exists()
        # Repair the existing temporary checkout without cloning or fetching again.
        git_command('-C', str(checkout), 'config', 'core.autocrlf', 'false')
        git_command('-C', str(checkout), 'checkout-index', '--all', '--force')

    if forced_eol:
        # Configuration alone cannot repair an explicitly forced checkout format.
        assert install().returncode == 1
        assert all((installed / name).read_bytes() == data for name, data in old.items())
        result = install(archive=True)
    else:
        assert all((checkout / 'backend' / name).read_bytes() == data for name, data in canonical.items())
        result = install()
    assert result.returncode == 0, result.stderr
    assert all((installed / name).read_bytes() == data for name, data in canonical.items())
    assert (installed / '.env').read_text() == 'PRIVATE SETTINGS'
    assert (installed / 'models-cache/model.bin').read_bytes() == b'model weights'


@pytest.mark.parametrize('problem', [None, 'checksum', 'outside', 'missing'])
def test_bundled_model_is_pinned_and_installed_atomically_without_touching_other_weights(updater, tmp_path, monkeypatch, problem):
    old, new, manifest, _ = fixture_update(updater, tmp_path)
    data = b'controlled-test-model-bytes'
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(updater, 'MODEL_SHA256', digest)
    manifest['models'] = {updater.MODEL_PATH if problem != 'outside' else 'models-cache/other.onnx': digest}
    archive = tmp_path / 'offline.zip'
    with ZipFile(archive, 'w', ZIP_DEFLATED) as target:
        target.writestr('backend/' + updater.MANIFEST_NAME, json.dumps(manifest))
        for name, content in new.items():
            target.writestr('backend/' + name, content)
        if problem != 'missing':
            target.writestr('backend/' + updater.MODEL_PATH, b'corrupt' if problem == 'checksum' else data)
    if problem:
        with pytest.raises(ValueError):
            updater.apply_update(tmp_path, archive=archive)
        assert all((tmp_path / name).read_bytes() == content for name, content in old.items())
        assert not (tmp_path / 'upgrade-backups').exists()
    else:
        updater.apply_update(tmp_path, archive=archive)
        assert (tmp_path / updater.MODEL_PATH).read_bytes() == data
    assert (tmp_path / '.env').read_text() == 'PRIVATE SETTINGS'
    assert (tmp_path / 'models-cache/model.bin').read_bytes() == b'model weights'
