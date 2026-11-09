"""Export API and model contracts without connecting to a database or AI service."""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.schemas import ScanOptions, SceneResult  # noqa: E402


def export():
    output = Path(__file__).resolve().parents[2] / "contracts"
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        cfg = Settings(
            _env_file=None,
            database_url="mysql+mysqlconnector://schema_only@127.0.0.1/unused",
            app_token="schema-export-only-" + "x" * 32,
            audit_dir=Path(temporary),
        )
        app = create_app(cfg, start_worker=False)
        try:
            values = {
                "openapi.json": app.openapi(),
                "scene-result.schema.json": SceneResult.model_json_schema(),
                "scan-options.schema.json": ScanOptions.model_json_schema(),
            }
            for name, value in values.items():
                (output / name).write_text(
                    json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                )
        finally:
            asyncio.run(app.state.provider.close())
            app.state.engine.dispose()
            app.state.audit.close()
    print("Exported three v0.8.2 contracts without network calls.")


if __name__ == "__main__":
    export()
