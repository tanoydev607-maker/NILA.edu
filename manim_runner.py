"""Subprocess wrapper invoking 3b1b/manim (manimlib) with timeout and log capture."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional


def render_manim_video(
    *,
    plan_data: dict[str, Any],
    work_dir: Path,
    file_name: str,
    resolution: str = "1280x720",
    fps: int = 30,
    timeout_s: Optional[int] = None,
) -> tuple[Path, str]:
    """Render LessonScene headlessly to an MP4 and return (mp4_path, log_output)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    video_dir = work_dir / "manim_out"
    video_dir.mkdir(parents=True, exist_ok=True)
    mpl_dir = work_dir / "mplconfig"
    mpl_dir.mkdir(parents=True, exist_ok=True)

    plan_file = work_dir / "render_plan.json"
    plan_file.write_text(json.dumps(plan_data, indent=2), encoding="utf-8")

    scenes_py = Path(__file__).resolve().parent / "scenes.py"
    backend_dir = Path(__file__).resolve().parent.parent.parent

    env = os.environ.copy()
    env["NILAEDU_RENDER_PLAN"] = str(plan_file.resolve())
    env["MPLCONFIGDIR"] = str(mpl_dir.resolve())
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{backend_dir}{os.pathsep}{existing_pp}" if existing_pp else str(backend_dir)

    cmd = [
        sys.executable,
        "-m",
        "manimlib",
        str(scenes_py),
        "LessonScene",
        "-w",
        "--video_dir",
        str(video_dir),
        "--file_name",
        file_name,
        "-r",
        resolution,
        "--fps",
        str(fps),
        "-c",
        "#0B1020",
        "--log-level",
        "INFO",
    ]

    proc = subprocess.run(
        cmd,
        cwd=str(work_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=(timeout_s if (timeout_s is not None and timeout_s > 0) else None),
    )
    logs = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    if proc.returncode != 0:
        raise RuntimeError(f"ManimGL failed (exit {proc.returncode}):\n{logs[-2000:]}")

    expected = video_dir / f"{file_name}.mp4"
    if not expected.exists():
        matches = sorted(video_dir.rglob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not matches:
            raise RuntimeError(f"ManimGL exited 0 but no MP4 was produced in {video_dir}.\n{logs[-1500:]}")
        expected = matches[0]
    return expected, logs
