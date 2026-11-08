"""Build an executable evaluation ZIP; no app update or model weights included."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def build(output):
    entries = {
        '__main__.py': b'from worldlens_eval.evaluate_app import entry\nentry()\n',
        'worldlens_eval/__init__.py': b'',
        'worldlens_eval/evaluate_app.py': (ROOT / 'backend/scripts/evaluate_app.py').read_bytes(),
        'worldlens_eval/generated-signs.json': (ROOT / 'docs/evaluation/generated-signs.json').read_bytes(),
    }
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        for name, data in sorted(entries.items()):
            archive.writestr(name, data)
    with ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise ValueError('Evaluation archive integrity check failed.')
    return output


if __name__ == '__main__':
    print(build(ROOT / 'updates/WorldLens_test_tools.zip'))
