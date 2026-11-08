"""Package source and evidence, excluding private data and generated caches."""

import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {
    "models-cache",
    "certs",
    ".git",
    ".venv",
    "build",
    ".dart_tool",
    ".gradle",
    ".idea",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "media",
    "logs",
    "coverage",
    "ephemeral",
    "xcuserdata",
}
SKIP_NAMES = {
    "local.properties",
    "key.properties",
    ".flutter-plugins-dependencies",
    ".coverage",
    "Generated.xcconfig",
    "flutter_export_environment.sh",
    "FILE_MANIFEST.json",
}
PRIVATE_SUFFIXES = {
    ".db",
    ".sqlite",
    ".sqlite3",
    ".pyc",
    ".jks",
    ".keystore",
    ".log",
    ".pem",
    ".key",
    ".p12",
    ".pfx",
}


def include(path):
    relative = path.relative_to(ROOT)
    return (
        path.is_file()
        and not path.is_symlink()
        and not any(part in SKIP_DIRS for part in relative.parts)
        and path.name not in SKIP_NAMES
        and path.suffix not in PRIVATE_SUFFIXES
        and not path.name.endswith(("-wal", "-shm", "-journal"))
        and not (path.name.startswith(".env") and path.name != ".env.example")
    )


def package():
    files = [path for path in sorted(ROOT.rglob("*")) if include(path)]
    manifest = {
        "release": "0.8.0",
        "algorithm": "SHA256",
        "files": {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in files
        },
    }
    manifest_path = ROOT / "FILE_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    files.append(manifest_path)
    output = ROOT.parent / "AI_Describes_World_v0.8.0.zip"
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, ROOT.name + "/" + path.relative_to(ROOT).as_posix())
    with ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Archive CRC validation failed")
        for name, digest in manifest["files"].items():
            if (
                hashlib.sha256(archive.read(ROOT.name + "/" + name)).hexdigest()
                != digest
            ):
                raise RuntimeError("Archive content hash mismatch: " + name)
    print(
        json.dumps(
            {
                "file": str(output),
                "bytes": output.stat().st_size,
                "files": len(files),
                "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
            }
        )
    )


if __name__ == "__main__":
    package()
