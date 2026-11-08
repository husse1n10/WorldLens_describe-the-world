"""Repeatable real-OCR smoke set using generated text, never private photos.

Run from backend: python scripts/evaluate_ocr.py --output ocr-results.json
This is a small development comparison, not a camera or banknote benchmark.
"""

import argparse
import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.local_models import LocalModels  # noqa: E402

CASES = [
    ("clear_ten", "10", 90, 0, 0),
    ("clear_twenty", "20", 90, 0, 0),
    ("total_decimal", "TOTAL 27.5$", 90, 0, 0),
    ("exit_number", "EXIT 204", 90, 0, 0),
    ("brand_label", "AQUAFINA", 90, 0, 0),
    ("french_label", "EAU", 90, 0, 0),
    ("plain_sign", "STOP", 90, 0, 0),
    ("small_digits", "10", 40, 0, 0),
    ("rotated_total", "TOTAL 27.5$", 90, 90, 0),
    ("blurred_digits", "10", 90, 0, 2),
    ("blank", "", 90, 0, 0),
]


def evaluate(engine="rapidocr-onnxruntime"):
    models = LocalModels(SimpleNamespace(ocr_engine=engine))
    cases = []
    try:
        for identifier, expected, size, rotation, blur in CASES:
            image = Image.new("RGB", (950, 230), "white")
            ImageDraw.Draw(image).text((40, 50), expected, fill="black", font=ImageFont.load_default(size=size))
            if rotation:
                image = image.rotate(rotation, expand=True)
            if blur:
                image = image.filter(ImageFilter.GaussianBlur(blur))
            started = perf_counter()
            evidence = models._ocr(image)
            actual = [r.text for r in evidence]
            cases.append({
                "id": identifier, "expected": expected, "actual": actual,
                "exact_match": " ".join(actual).casefold() == expected.casefold(),
                "abstained": bool(expected) and not actual,
                "seconds": round(perf_counter() - started, 3),
                "evidence": [r.model_dump() for r in evidence],
            })
    finally:
        models.pool.shutdown(wait=True)
    return {
        "scope": "Generated text development cases, not original camera images; no VLM or translation.",
        "python": platform.python_version(), "pillow": version("pillow"),
        "ocr_engine": engine, "ocr_version": version(engine), "onnxruntime": version("onnxruntime"),
        "exact_matches": sum(c["exact_match"] for c in cases), "case_count": len(cases),
        "abstentions": sum(c["abstained"] for c in cases), "cases": cases,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--engine", choices=["rapidocr-onnxruntime", "rapidocr"], default="rapidocr-onnxruntime")
    args = parser.parse_args()
    result = evaluate(args.engine)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
        print(json.dumps({key: result[key] for key in ("ocr_version", "exact_matches", "case_count", "abstentions")}))
    else:
        print(text)
