"""Vercel Python Serverless entrypoint for NILA.edu."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("VERCEL", "1")

_ROOT = Path(__file__).resolve().parent.parent
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

_settings = Settings(
    _env_file=None,
    data_dir=Path("/tmp/nilaedu_data"),
    tts_engine="silent",
    cookie_secure=bool(os.environ.get("VERCEL_URL")),
)

app = create_app(_settings, start_worker=False)
