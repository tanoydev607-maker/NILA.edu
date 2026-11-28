"""Tests for the A07 multi-step video pipeline: checkpoints, retries, rollback, dedup, recovery, cancel."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.models import Lesson, PipelineRun, PipelineStep
from tests.conftest import login


def test_pipeline_happy_retry_fault_resume_dedup_recovery_cancel(make_app):
    app = make_app("pipeline")
    runner = app.state.pipeline_runner

    with TestClient(app) as c:
        login(c, "admin@nila.edu")
        lessons = c.get("/api/lessons").json()["items"]
        lesson_id = lessons[0]["id"]

        # 1. Happy path + dedup
        r1 = c.post(f"/api/lessons/{lesson_id}/render", json={})
        assert r1.status_code == 202
        run1_id = r1.json()["run_id"]
        assert r1.json()["deduplicated"] is False

        r1_dup = c.post(f"/api/lessons/{lesson_id}/render", json={})
        assert r1_dup.status_code == 200
        assert r1_dup.json()["deduplicated"] is True
        assert r1_dup.json()["run_id"] == run1_id

        assert runner.process_one() is True
        run1 = c.get(f"/api/pipeline/runs/{run1_id}").json()
        assert run1["status"] == "succeeded"
        first_vid_id = run1["published_video_id"]
        assert first_vid_id is not None

        # 2. New version + 'once' injection at render_video -> auto-retry succeeds
        detail = c.get(f"/api/lessons/{lesson_id}").json()
        spec = dict(detail["versions"][0]["spec"])
        spec["title"] = spec["title"] + " v2"
        v2 = c.post(f"/api/lessons/{lesson_id}/versions", json={"spec": spec}).json()

        r2 = c.post(
            f"/api/lessons/{lesson_id}/render",
            json={"version_id": v2["id"], "inject_failure": {"step": "render_video", "mode": "once"}},
        )
        assert r2.status_code == 202
        run2_id = r2.json()["run_id"]
        assert runner.process_one() is True

        run2 = c.get(f"/api/pipeline/runs/{run2_id}").json()
        assert run2["status"] == "succeeded"
        render_step = next(s for s in run2["steps"] if s["name"] == "render_video")
        assert render_step["attempt"] == 2
        second_vid_id = run2["published_video_id"]
        assert second_vid_id != first_vid_id

        # 3. New version + 'always' injection -> fails, previous published video stays live!
        spec["title"] = spec["title"] + " v3"
        v3 = c.post(f"/api/lessons/{lesson_id}/versions", json={"spec": spec}).json()
        r3 = c.post(
            f"/api/lessons/{lesson_id}/render",
            json={"version_id": v3["id"], "inject_failure": {"step": "render_video", "mode": "always"}},
        )
        assert r3.status_code == 202
        run3_id = r3.json()["run_id"]
        assert runner.process_one() is True

        run3 = c.get(f"/api/pipeline/runs/{run3_id}").json()
        assert run3["status"] == "failed"
        assert run3["current_step"] == "render_video"
        assert run3["published_video_id"] == second_vid_id

        pre_resume_attempts = {s["name"]: s["attempt"] for s in run3["steps"]}

        # 4. Resume clearing injection -> skips completed checkpoints and publishes new video
        res_resume = c.post(f"/api/pipeline/runs/{run3_id}/resume", json={"clear_injection": True})
        assert res_resume.status_code == 200
        assert runner.process_one() is True

        run3_after = c.get(f"/api/pipeline/runs/{run3_id}").json()
        assert run3_after["status"] == "succeeded"
        post_attempts = {s["name"]: s["attempt"] for s in run3_after["steps"]}
        for skipped_step in ("validate_spec", "synthesize_audio", "build_soundtrack"):
            assert post_attempts[skipped_step] == pre_resume_attempts[skipped_step]
        assert run3_after["published_video_id"] != second_vid_id

        # 5. Interrupted crash recovery
        spec["title"] = spec["title"] + " v4"
        v4 = c.post(f"/api/lessons/{lesson_id}/versions", json={"spec": spec}).json()
        r4 = c.post(f"/api/lessons/{lesson_id}/render", json={"version_id": v4["id"]})
        run4_id = r4.json()["run_id"]
        with app.state.session_factory() as db:
            row = db.get(PipelineRun, run4_id)
            row.status = "running"
            row.heartbeat_at = datetime.now(timezone.utc) - timedelta(seconds=120)
            db.commit()
        recovered = runner.recover_interrupted_runs(stale_after_s=60)
        assert recovered == 1
        assert c.get(f"/api/pipeline/runs/{run4_id}").json()["status"] == "queued"

        # 6. Cancel cleans up workspace
        ws = Path(app.state.settings.data_dir) / "pipeline_work" / str(run4_id)
        ws.mkdir(parents=True, exist_ok=True)
        (ws / "temp.txt").write_text("x")
        c_res = c.post(f"/api/pipeline/runs/{run4_id}/cancel", json={})
        assert c_res.status_code == 200
        assert c_res.json()["status"] == "cancelled"
        assert not ws.exists()
