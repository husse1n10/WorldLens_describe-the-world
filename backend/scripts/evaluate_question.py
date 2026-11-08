"""Trace one local question on a controlled test image; no database writes.

Use your own consented test image. The printed trace contains image-derived text;
do not publish traces of private scenes. Temporary protected image bytes are removed.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import Settings  # noqa: E402
from app.local_models import LocalModels  # noqa: E402
from app.media import normalize_image  # noqa: E402
from app.privacy import FaceRedactor  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--question", required=True)
    parser.add_argument("--language", choices=["en", "fr"], default="en")
    args = parser.parse_args()
    settings = Settings()
    if settings.ai_mode != "local":
        parser.error("This diagnostic is local-only. Set AI_MODE=local for this run.")
    protected = FaceRedactor(settings.model_cache).apply(normalize_image(args.image.read_bytes()))
    models = LocalModels(settings)
    trace = {}
    try:
        with tempfile.TemporaryDirectory(prefix="world-question-evaluation-") as directory:
            path = Path(directory) / "protected.jpg"
            path.write_bytes(protected.jpeg)
            started = perf_counter()
            trace["answer"] = models._answer(path, args.question, args.language, trace)
            trace["seconds"] = round(perf_counter() - started, 3)
    finally:
        models.pool.shutdown(wait=True)
    print(json.dumps(trace, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
