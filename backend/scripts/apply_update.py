"""Apply the v0.8.2 runtime patch after stopping the backend.

Validates the complete patch before replacing source files. Accepts an archive,
a Git checkout or a pinned public revision. Uses only the standard library and
leaves a backup for rollback or review.
"""

import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

VERSION = '0.8.2'
MANIFEST_NAME = 'runtime-update-v082.json'
MODEL_PATH = 'models-cache/object_detection_yolox_2022nov.onnx'
MODEL_SHA256 = 'c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063'
LEGACY_RUNTIME_FILES = frozenset({
    'app/__init__.py', 'app/answer_policy.py', 'app/arabic_text.py',
    'app/local_models.py', 'app/main.py', 'app/memory.py', 'app/providers.py',
    'web/app.js', 'web/index.html',
    'app/config.py', 'app/schemas.py', 'app/assistance.py', 'app/worker.py',
    'app/telemetry.py', 'app/object_detection.py', 'app/image_processing.py',
    'model-revisions.json', 'scripts/download_models.py', 'scripts/evaluate_visual.py',
    'scripts/summarize_performance.py', 'scripts/apply_update.py',
    'third_party/yolox/LICENSE', 'third_party/yolox/NOTICE.md',
})
RUNTIME_FILES = LEGACY_RUNTIME_FILES | {
    'web/atkinson-next.ttf', 'web/atkinson-license.txt', 'app/cloud_budget.py',
    'app/accounts.py', 'app/audit.py', 'app/azure_read.py', 'app/azure_vision.py',
    'app/chirp_voice.py', 'app/consent.py', 'app/deletion.py', 'app/media.py',
    'app/middleware.py', 'app/models.py', 'app/notices.py', 'app/privacy.py',
    'app/repository.py', 'app/scheduling.py', 'app/schema_upgrade.py',
    'app/sign_straightening.py', 'app/sign_voice.py', 'app/streaming.py',
    'web/dashboard.css', 'web/dashboard.js', 'web/mobile.css', 'web/mobile.html',
    'web/mobile.js', 'web/styles.css', 'web/worldlens.svg', 'web/worldlens.webmanifest',
    'requirements.txt', 'requirements-ai.txt', 'requirements-arabic.txt',
    'scripts/configure_database.py', 'scripts/create_user.py', 'scripts/init_db.py',
}


def download(url):
    with urlopen(url, timeout=60) as response:
        data = response.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise ValueError('Update file exceeds the size limit.')
    return data


def archive_reader(archive):
    """Read only known patch members; never extract archive paths to disk."""
    with ZipFile(archive) as source:
        manifests = [name for name in source.namelist()
                     if name.endswith('backend/' + MANIFEST_NAME)]
        if len(manifests) != 1:
            raise ValueError('Choose one complete WorldLens v0.8.2 patch archive.')
        prefix = manifests[0][:-len(MANIFEST_NAME)]

    def read(relative):
        with ZipFile(archive) as source:
            name = prefix + relative
            if source.namelist().count(name) != 1:
                raise ValueError(f'Missing or duplicate patch member: {relative}')
            maximum = 40_000_000 if relative == MODEL_PATH else 2 * 1024 * 1024
            if source.getinfo(name).file_size > maximum:
                raise ValueError('Update file exceeds the size limit.')
            with source.open(name) as item:
                data = item.read(maximum + 1)
            if len(data) > maximum:
                raise ValueError('Update file exceeds the size limit.')
            return data

    return read


def source_reader(source):
    """Read the runtime allowlist from an authenticated local Git checkout."""
    root = Path(source).resolve(strict=True)
    if not root.is_dir():
        raise ValueError('Choose the source checkout\'s backend directory.')

    def read(relative):
        if relative not in RUNTIME_FILES | {MANIFEST_NAME}:
            raise ValueError('Unexpected source file in the update.')
        path = root / relative
        if path.is_symlink() or root not in path.resolve().parents:
            raise ValueError('Update source escapes the checkout directory.')
        with path.open('rb') as item:
            data = item.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024:
            raise ValueError('Update file exceeds the size limit.')
        return data

    return read


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix='.worldlens-', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, 'wb') as output:
            output.write(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def apply_update(backend, revision=None, fetch=download, archive=None, source=None):
    if sum(value is not None for value in (revision, archive, source)) != 1:
        raise ValueError('Choose exactly one revision, archive or source checkout.')
    if revision is not None and not re.fullmatch(r'[0-9a-f]{40}', revision):
        raise ValueError('Use the full pinned GitHub commit SHA.')
    backend = Path(backend).resolve()
    if not (backend / 'app/main.py').is_file():
        raise ValueError('Choose the backend directory containing app/main.py.')
    if archive is not None:
        fetch = archive_reader(archive)
        base = ''
    elif source is not None:
        fetch = source_reader(source)
        base = ''
    else:
        base = f'https://raw.githubusercontent.com/husse1n10/WorldLens_describe-the-world/{revision}/backend/'
    manifest = json.loads(fetch(base + MANIFEST_NAME))
    files = manifest.get('files', {})
    if (manifest.get('version') != VERSION or not isinstance(files, dict)
            or files.keys() not in (RUNTIME_FILES, LEGACY_RUNTIME_FILES)):
        raise ValueError('The update manifest does not match the v0.8.2 runtime patch.')
    models = manifest.get('models', {})
    if models not in ({}, {MODEL_PATH: MODEL_SHA256}):
        raise ValueError('Unexpected model path or revision in the update.')
    if models and archive is None:
        raise ValueError('Bundled model installation requires a local archive.')
    staged = {}
    for relative, expected in (files | models).items():
        # The fixed allowlist excludes environment, model, media and data paths.
        if not isinstance(expected, str) or not re.fullmatch(r'[0-9a-f]{64}', expected):
            raise ValueError('Invalid update checksum.')
        target = backend / relative
        if target.is_symlink() or backend not in target.resolve().parents:
            raise ValueError('Update target escapes the backend directory.')
        data = fetch(base + relative)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f'Checksum mismatch: {relative}. No source files were changed.')
        if relative.endswith('.py'):
            compile(data, relative, 'exec')  # Syntax-check; do not import or run it.
        if relative == MODEL_PATH and target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            continue  # Do not replace or back up identical cached model weights.
        staged[relative] = data
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S') + '-' + uuid4().hex[:8]
    backup = backend / 'upgrade-backups' / ('v0.8.2-' + stamp)
    originals = {}
    for relative in staged:
        target = backend / relative
        originals[relative] = target.read_bytes() if target.is_file() else None
        if originals[relative] is not None:
            saved = backup / relative
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_bytes(originals[relative])
    applied = []
    try:
        for relative, data in staged.items():
            write_atomic(backend / relative, data)
            applied.append(relative)
    except Exception as error:
        rollback_errors = []
        for relative in reversed(applied):
            try:
                original = originals[relative]
                if original is None:
                    (backend / relative).unlink(missing_ok=True)
                else:
                    write_atomic(backend / relative, original)
            except OSError as rollback_error:
                rollback_errors.append(str(rollback_error))
        if rollback_errors:
            raise RuntimeError(f'Update and rollback failed. Restore source files from {backup}.') from error
        raise RuntimeError(f'Update failed; applied files were restored. Backup: {backup}') from error
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--revision')
    inputs.add_argument('--archive', type=Path)
    inputs.add_argument('--source', type=Path, help='Backend directory in an authenticated Git checkout.')
    parser.add_argument('--backend', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        backup = apply_update(args.backend, args.revision, archive=args.archive, source=args.source)
    except (OSError, ValueError, SyntaxError, RuntimeError, BadZipFile, KeyError) as error:
        parser.exit(1, f'Update not completed: {error}\n')
    print(f'Updated WorldLens runtime files to v{VERSION}. Previous source files: {backup}')
    print('Start the backend with your usual command, then refresh the browser. Check for v0.8.2 in Settings.')


if __name__ == '__main__':
    main()
