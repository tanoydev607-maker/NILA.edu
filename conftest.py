"""Shared pytest fixtures for NILA.edu backend tests."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.pipeline.tts.silent_engine import SilentTTSEngine
from app.seed import DEMO_PASSWORD


def fake_renderer(*, plan_data, work_dir: Path, file_name: str, **_kwargs) -> tuple[Path, str]:
    out = work_dir / "manim_out"
    out.mkdir(parents=True, exist_ok=True)
    mp4 = out / f"{file_name}.mp4"
    mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
    return mp4, "fake manim render ok"


def fake_mux(video_path: Path, _audio_path: Path, out_mp4: Path) -> None:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(video_path, out_mp4)


@pytest.fixture()
def make_app(tmp_path: Path) -> Callable[[], object]:
    def _factory(subdir: str = "app"):
        data_dir = tmp_path / subdir
        cfg = Settings(
            _env_file=None,
            data_dir=data_dir,
            tts_engine="silent",
            secret_key="test-secret-key",
            cookie_secure=False,
        )
        return create_app(
            cfg,
            start_worker=False,
            runner_overrides={
                "tts_engines_override": [SilentTTSEngine()],
                "renderer_fn": fake_renderer,
                "mux_fn": fake_mux,
                "retry_backoff_s": 0.0,
            },
        )

    return _factory


@pytest.fixture()
def app(make_app):
    return make_app("default")


@pytest.fixture()
def client(app) -> TestClient:
    with TestClient(app) as c:
        yield c


def login(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> str:
    client.headers.pop("X-CSRF-Token", None)
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    csrf = resp.json()["csrf_token"]
    client.headers["X-CSRF-Token"] = csrf
    return csrf
