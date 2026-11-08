"""Apply the pinned v0.8.1 runtime patch after stopping the backend.

Downloads and validates the complete patch before replacing source files. Uses
only the standard library and leaves a backup for rollback or review.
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

RUNTIME_FILES = frozenset({
    'app/__init__.py', 'app/answer_policy.py', 'app/arabic_text.py',
    'app/local_models.py', 'app/main.py', 'app/memory.py', 'app/providers.py',
    'web/app.js', 'web/index.html',
})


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
                     if name.endswith('backend/runtime-update-v081.json')]
        if len(manifests) != 1:
            raise ValueError('Choose one complete WorldLens v0.8.1 patch archive.')
        prefix = manifests[0][:-len('runtime-update-v081.json')]

    def read(relative):
        with ZipFile(archive) as source:
            name = prefix + relative
            if source.namelist().count(name) != 1:
                raise ValueError(f'Missing or duplicate patch member: {relative}')
            if source.getinfo(name).file_size > 2 * 1024 * 1024:
                raise ValueError('Update file exceeds the size limit.')
            with source.open(name) as item:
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


def apply_update(backend, revision=None, fetch=download, archive=None):
    if archive is None and not re.fullmatch(r'[0-9a-f]{40}', revision or ''):
        raise ValueError('Use the full pinned GitHub commit SHA.')
    backend = Path(backend).resolve()
    if not (backend / 'app/main.py').is_file():
        raise ValueError('Choose the backend directory containing app/main.py.')
    if archive is not None:
        fetch = archive_reader(archive)
        base = ''
    else:
        base = f'https://raw.githubusercontent.com/husse1n10/WorldLens_describe-the-world/{revision}/backend/'
    manifest = json.loads(fetch(base + 'runtime-update-v081.json'))
    files = manifest.get('files', {})
    if manifest.get('version') != '0.8.1' or not isinstance(files, dict) or set(files) != RUNTIME_FILES:
        raise ValueError('The update manifest does not match the v0.8.1 runtime patch.')
    staged = {}
    for relative, expected in files.items():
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
        staged[relative] = data
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S') + '-' + uuid4().hex[:8]
    backup = backend / 'upgrade-backups' / ('v0.8.1-' + stamp)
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
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--revision')
    source.add_argument('--archive', type=Path)
    parser.add_argument('--backend', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        backup = apply_update(args.backend, args.revision, archive=args.archive)
    except (OSError, ValueError, SyntaxError, RuntimeError, BadZipFile, KeyError) as error:
        parser.exit(1, f'Update not completed: {error}\n')
    print(f'Updated 9 runtime files to v0.8.1. Previous source files: {backup}')
    print('Start the backend with your usual command, then refresh the browser. Check for v0.8.1 in Settings.')


if __name__ == '__main__':
    main()
