"""Build a small self-contained Python ZIP patch for private-repository installs."""

import hashlib
import json
import runpy
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def build(output):
    backend = ROOT / 'backend'
    manifest_bytes = (backend / 'runtime-update-v081.json').read_bytes()
    manifest = json.loads(manifest_bytes)
    allowed = runpy.run_path(str(backend / 'scripts/apply_update.py'))['RUNTIME_FILES']
    if manifest.get('version') != '0.8.1' or set(manifest.get('files', {})) != allowed:
        raise ValueError('Unexpected runtime files in the patch manifest.')
    entries = {
        '__main__.py': b'''import sys
from pathlib import Path
from apply_update import main
sys.argv[1:1] = ['--archive', str(Path(sys.argv[0]).resolve())]
if '--backend' not in sys.argv:
    sys.argv.extend(['--backend', str(Path.cwd())])
main()
''',
        'apply_update.py': (backend / 'scripts/apply_update.py').read_bytes(),
        'backend/runtime-update-v081.json': manifest_bytes,
    }
    for relative, expected in manifest['files'].items():
        data = (backend / relative).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f'Regenerate runtime-update-v081.json for {relative}.')
        entries['backend/' + relative] = data
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, 'w', compression=ZIP_DEFLATED) as archive:
        for name, data in sorted(entries.items()):
            info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    with ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise ValueError('Patch archive failed CRC verification.')
    return output


if __name__ == '__main__':
    result = build(ROOT / 'updates/WorldLens_v0.8.1_patch.zip')
    print(json.dumps({'file': str(result), 'bytes': result.stat().st_size,
                      'sha256': hashlib.sha256(result.read_bytes()).hexdigest()}))
