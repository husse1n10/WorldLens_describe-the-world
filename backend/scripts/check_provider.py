"""Local-only smoke test on a consented test image. No paid API or training."""

import argparse
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.assistance import enrich_scene  # noqa: E402
from app.config import Settings  # noqa: E402
from app.media import normalize_image  # noqa: E402
from app.privacy import FaceRedactor  # noqa: E402
from app.providers import InferenceProvider, ProviderError  # noqa: E402
from app.repository import model_identity  # noqa: E402
from app.schemas import ScanOptions  # noqa: E402


async def check(path, options):
    cfg = Settings()
    if cfg.ai_mode != "local":
        raise SystemExit("This test requires AI_MODE=local. It does not send an image to a cloud provider.")
    if path.stat().st_size > 6 * 1024 * 1024:
        raise SystemExit("Use an image below 6 MB.")
    data = FaceRedactor(cfg.model_cache).apply(normalize_image(path.read_bytes())).jpeg
    provider = InferenceProvider(cfg)
    try:
        with tempfile.TemporaryDirectory() as d:
            image = Path(d) / "frame.jpg"
            image.write_bytes(data)
            started = time.monotonic()
            result = await provider.analyze(image, options)
            print(
                json.dumps(
                    {
                        "model": cfg.local_vision_model,
                        "revision": model_identity(cfg)[2],
                        "latency_seconds": round(time.monotonic() - started, 2),
                        "result": enrich_scene(result, options),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
    except ProviderError as exc:
        raise SystemExit(str(exc)) from None
    finally:
        await provider.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--mode", choices=["describe", "read", "find"], default="describe")
    parser.add_argument("--language", choices=["en", "fr"], default="en")
    parser.add_argument("--target", default="")
    parser.add_argument("--traffic-signals", action="store_true")
    args = parser.parse_args()
    try:
        options = ScanOptions(
            mode=args.mode,
            language=args.language,
            target=args.target,
            traffic_signals=args.traffic_signals,
        )
    except ValueError:
        parser.error("Find needs --target; other modes must not include --target.")
    asyncio.run(check(args.image, options))
