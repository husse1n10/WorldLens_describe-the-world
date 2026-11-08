# Arabic evaluation compatibility fix — 8 November 2026

The first Windows/Python 3.13 attempt stopped before OCR because Pillow lacked RAQM. This is a generated-test-image rendering dependency, not an OCR model failure. No model downloads need to be repeated.

`backend/scripts/evaluate_arabic.py` now uses RAQM when available and otherwise shapes generated text using pinned `arabic-reshaper==3.0.1` and existing `python-bidi==0.6.7`, with Pillow BASIC layout. The runtime camera OCR/translation code is unchanged. The optional requirements file includes the fallback dependency. The renderer does not rewrite logical expected OCR strings. The report records the renderer and font names; different renderers/fonts may give different recognition results.

## Update an existing Windows installation

From the existing `backend` directory, update `scripts/evaluate_arabic.py` and `requirements-arabic.txt` from this repository without replacing `.env`, models or the virtual environment. Then run:

```powershell
.venv\Scripts\python -m pip install -r requirements-arabic.txt
.venv\Scripts\python scripts/evaluate_arabic.py --model-cache models-cache --font C:/Windows/Fonts/tahoma.ttf --language en --output arabic-test-en.json
```

The default `--renderer auto` handles missing RAQM. `--renderer basic` can force the fallback on any supported Pillow build. `--renderer raqm` explicitly requires RAQM and reports a useful error when unavailable.

## Verification

36 targeted tests passed on Linux/Python 3.12/Pillow 11.2.1: 7 new evaluation-rendering tests plus the 29 existing Arabic regressions. Tests force RAQM detection off and exercise actual BASIC rendering, not RAQM rendering with a renamed flag. They cover Arabic words, Arabic digits, mixed text, missing dependencies, explicit unsupported RAQM, and the complete 13-image report/temporary-file lifecycle with model inference stubbed. This verifies generator compatibility, not real OCR accuracy. Arabic/digit and mixed-script rendering were also inspected with an Arabic/Latin-capable font.

Windows-native execution and the real-model results from the user's laptop remain pending. Existing real-model reports retain their original fonts/rendering and are not relabeled as new results. The original Noto mixed-line case has a font-coverage confound described in V080_ARABIC_TEXT.md.
