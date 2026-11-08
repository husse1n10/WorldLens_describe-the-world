"""Start the single-process app. --lan requires trusted HTTPS certificates."""

import argparse
import os
import sys
from pathlib import Path

import uvicorn

root = Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0, str(root))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--lan", action="store_true")
parser.add_argument("--port", type=int, default=8000)
args = parser.parse_args()
options = {}
if args.lan:
    if not (root / "certs/server.crt").exists() or not (root / "certs/server.key").exists():
        raise SystemExit(
            "Run scripts/create_dev_certificate.py --host YOUR_LAPTOP_IP and trust its CA on your devices first."
        )
    options = {"ssl_certfile": str(root / "certs/server.crt"), "ssl_keyfile": str(root / "certs/server.key")}
uvicorn.run(
    "app.main:create_app",
    factory=True,
    host="0.0.0.0" if args.lan else "127.0.0.1",
    port=args.port,
    workers=1,
    access_log=False,
    **options,
)
