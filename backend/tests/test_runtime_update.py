"""Offline updater integrity, preflight and rollback; no real GitHub writes."""

import hashlib
import importlib.util
import json
from pathlib import Path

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
    manifest = {'version': '0.8.1', 'files': {name: hashlib.sha256(data).hexdigest() for name, data in new.items()}}

    def fetch(url):
        name = url.split('/backend/', 1)[1]
        return json.dumps(manifest).encode() if name == 'runtime-update-v081.json' else new[name]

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
