"""Download public pretrained weights once. No training or paid inference.

Run from backend: python scripts/download_models.py
Use --only privacy for streaming/privacy setup without AI weights.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    "clip": "openai/clip-vit-base-patch32",
    "vision": "HuggingFaceTB/SmolVLM-500M-Instruct",
    "whisper": "Systran/faster-whisper-base",
    "en-fr": "Helsinki-NLP/opus-mt-en-fr",
    "fr-en": "Helsinki-NLP/opus-mt-fr-en",
    "ar-en": "Helsinki-NLP/opus-mt-ar-en",
}


def download_verified(path, entry, maximum=40_000_000):
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == entry['sha256']:
        return
    with urlopen(entry['source'], timeout=90) as response:
        data = response.read(maximum + 1)
    if (len(data) > maximum or hashlib.sha256(data).hexdigest() != entry['sha256']
            or ('size' in entry and len(data) != entry['size'])):
        raise RuntimeError('Model checksum/size mismatch; existing model was not replaced.')
    temporary = path.with_suffix('.download')
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def download_arabic_ocr(cache, pins):
    directory = cache / 'arabic-ocr'
    directory.mkdir(parents=True, exist_ok=True)
    for name, entry in pins.items():
        path = directory / (name + '.onnx')
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == entry['sha256']:
            continue
        print(f'Downloading Arabic OCR {name}…', flush=True)
        with urlopen(entry['source'], timeout=90) as response:
            data = response.read(25_000_001)
        if len(data) > 25_000_000 or hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise RuntimeError('Arabic OCR checksum mismatch; existing model was not replaced.')
        temporary = path.with_suffix('.download')
        try:
            temporary.write_bytes(data)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / "models-cache")
    parser.add_argument("--only", nargs="+", choices=["privacy", "objects", "arabic-ocr", *MODELS])
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(args.cache / ".hf"))
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

    pinned = json.loads((ROOT / "model-revisions.json").read_text(encoding="utf-8"))
    manifest_path = args.cache / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    chosen = args.only or ["privacy", "objects", *(name for name in MODELS if name != "ar-en")]
    if 'objects' in chosen:
        print('Checking/downloading the local object detector…', flush=True)
        download_verified(args.cache / 'object_detection_yolox_2022nov.onnx', pinned['objects'])
        manifest['objects'] = pinned['objects']
        manifest_path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    if "arabic-ocr" in chosen:
        download_arabic_ocr(args.cache, pinned["arabic-ocr"])
        manifest["arabic-ocr"] = pinned["arabic-ocr"]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    if "privacy" in chosen:
        url = pinned['privacy']['source']
        path = args.cache / "face_detection_yunet.onnx"
        download_verified(path, pinned['privacy'], maximum=5_000_000)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != pinned["privacy"]["sha256"]:
            raise RuntimeError("The privacy detector checksum does not match the tested model revision.")
        manifest["privacy"] = {"source": url, "sha256": digest}
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if any(folder in MODELS for folder in chosen):
        from huggingface_hub import HfApi, snapshot_download
        api = HfApi()
    for folder in chosen:
        if folder in ("privacy", "objects", "arabic-ocr"):
            continue
        repository = MODELS[folder]
        previous = manifest.get(folder, {})
        revision = previous.get("revision") if previous.get("repository") == repository else None
        revision = pinned[folder]["revision"] if folder == "ar-en" else revision or pinned[folder]["revision"]
        info = api.model_info(repository, revision=revision)
        files = [f.rfilename for f in info.siblings if "/" not in f.rfilename]
        safetensors = any(f.endswith(".safetensors") for f in files)
        patterns = ["*.json", "*.txt", "*.model", "*.spm", "*.jinja", "README.md", "LICENSE*"]
        patterns += ["*.safetensors"] if safetensors else ["pytorch_model*.bin", "model.bin"]
        manifest[folder] = {"repository": repository, "revision": info.sha}
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Downloading {repository} at {info.sha}…", flush=True)
        snapshot_download(
            repository,
            revision=info.sha,
            local_dir=args.cache / folder,
            allow_patterns=patterns,
            ignore_patterns=["onnx/*", "coreml/*", "tf_model*", "flax_model*"],
            max_workers=2,
        )
    print(f"Ready: {args.cache}. Model revisions are recorded in manifest.json.")


if __name__ == "__main__":
    main()
