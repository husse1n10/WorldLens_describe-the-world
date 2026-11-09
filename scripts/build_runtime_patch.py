"""Build a small self-contained Python ZIP patch for private-repository installs."""

import argparse
import hashlib
import json
import runpy
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def build(output, include_object_model=False):
    backend = ROOT / 'backend'
    module = runpy.run_path(str(backend / 'scripts/apply_update.py'))
    manifest_name = module['MANIFEST_NAME']
    manifest_bytes = (backend / manifest_name).read_bytes()
    manifest = json.loads(manifest_bytes)
    allowed = module['RUNTIME_FILES']
    if manifest.get('version') != module['VERSION'] or set(manifest.get('files', {})) != allowed:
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
        'backend/' + manifest_name: manifest_bytes,
    }
    for relative, expected in manifest['files'].items():
        data = (backend / relative).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f'Regenerate {manifest_name} for {relative}.')
        entries['backend/' + relative] = data
    if include_object_model:
        relative = module['MODEL_PATH']
        data = (backend / relative).read_bytes()
        if hashlib.sha256(data).hexdigest() != module['MODEL_SHA256']:
            raise ValueError('The bundled object model does not match the tested revision.')
        entries['backend/' + relative] = data
        manifest['models'] = {relative: module['MODEL_SHA256']}
        entries['backend/' + manifest_name] = (json.dumps(manifest, indent=2) + '\n').encode()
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'updates/WorldLens_v0.8.2_patch.zip')
    parser.add_argument('--include-object-model', action='store_true')
    parser.add_argument('--refresh-manifest', action='store_true')
    args = parser.parse_args()
    if args.refresh_manifest:
        module = runpy.run_path(str(ROOT / 'backend/scripts/apply_update.py'))
        manifest = {'version': module['VERSION'], 'files': {
            relative: hashlib.sha256((ROOT / 'backend' / relative).read_bytes()).hexdigest()
            for relative in sorted(module['RUNTIME_FILES'])}}
        (ROOT / 'backend' / module['MANIFEST_NAME']).write_text(json.dumps(manifest, indent=2) + '\n')
    result = build(args.output, args.include_object_model)
    print(json.dumps({'file': str(result), 'bytes': result.stat().st_size,
                      'sha256': hashlib.sha256(result.read_bytes()).hexdigest()}))
