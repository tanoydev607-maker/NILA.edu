"""Real end-to-end render verification through FastAPI TestClient (Kokoro-82M + ManimGL + ffmpeg)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

# Ensure backend dir is on sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402
from app.models import Video  # noqa: E402
from app.seed import DEMO_PASSWORD  # noqa: E402


def main() -> int:
    app = create_app()
    with TestClient(app) as client:
        login_res = client.post(
            "/api/auth/login",
            json={"email": "teacher@nila.edu", "password": DEMO_PASSWORD},
        )
        assert login_res.status_code == 200, login_res.text
        csrf = login_res.json()["csrf_token"]
        client.headers["X-CSRF-Token"] = csrf

        lessons = client.get("/api/lessons?q=Functions").json()["items"]
        func_lesson = next(l for l in lessons if "Functions" in l["title"])
        lesson_id = func_lesson["id"]

        trig = client.post(f"/api/lessons/{lesson_id}/render", json={})
        assert trig.status_code in (200, 202), trig.text
        run_id = trig.json()["run_id"]
        print(f"Queued real render run_id={run_id} for lesson_id={lesson_id}")

        deadline = time.monotonic() + 900.0
        run_data = None
        while time.monotonic() < deadline:
            r = client.get(f"/api/pipeline/runs/{run_id}")
            assert r.status_code == 200, r.text
            run_data = r.json()
            if run_data["status"] == "succeeded":
                break
            if run_data["status"] in ("failed", "cancelled"):
                raise RuntimeError(f"Pipeline run failed: {run_data}")
            time.sleep(2.0)

        assert run_data and run_data["status"] == "succeeded", "Render timed out"
        vid_id = run_data["published_video_id"]
        assert vid_id is not None

        media_res = client.get(f"/api/media/videos/{vid_id}")
        assert media_res.status_code == 200, media_res.text
        assert len(media_res.content) > 1024, "Video payload unexpectedly small"
        print(f"Streamed video_id={vid_id}: {len(media_res.content)} bytes")

        cap_res = client.get(f"/api/media/videos/{vid_id}/captions")
        assert cap_res.status_code == 200 and "WEBVTT" in cap_res.text

        with app.state.session_factory() as db:
            vid = db.get(Video, vid_id)
            assert vid is not None
            mp4_path = Path(app.state.settings.data_dir) / vid.path

        probe = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,codec_name:format=duration",
                "-of",
                "json",
                str(mp4_path),
            ],
            text=True,
        )
        print("Published file:", mp4_path)
        print("ffprobe output:", probe)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
