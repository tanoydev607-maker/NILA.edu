"""DB-backed A07 video pipeline runner with atomic claiming, checkpoints, retries, recovery, and cancellation."""

from __future__ import annotations

import logging
import shutil
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.audit import record_audit
from app.models import Lesson, LessonVersion, PipelineRun, PipelineStep, User, utcnow
from app.pipeline.steps import (
    STEP_FUNCTIONS,
    STEP_MAX_ATTEMPTS,
    STEP_ORDER,
    PipelineContext,
    stable_hash,
)
from app.pipeline.tts import TTSEngine

log = logging.getLogger("nilaedu.pipeline")


def compute_settings_hash(lesson_version_id: int, tts_engine: str, resolution: str, fps: int) -> str:
    return stable_hash(
        {
            "lesson_version_id": lesson_version_id,
            "tts_engine": tts_engine,
            "resolution": resolution,
            "fps": fps,
        }
    )


def _artifacts_exist_on_disk(step_name: str, artifact: dict[str, Any]) -> bool:
    for k, v in artifact.items():
        if k.endswith("_path") and isinstance(v, str) and not Path(v).exists():
            return False
    if step_name == "synthesize_audio":
        for blk in artifact.get("blocks", []):
            wp = blk.get("wav_path")
            if isinstance(wp, str) and not Path(wp).exists():
                return False
    return True


def _step_input_hash(step_name: str, ctx: PipelineContext) -> str:
    if step_name == "validate_spec":
        return stable_hash({"spec": ctx.spec_raw})
    if step_name == "synthesize_audio":
        return stable_hash({"spec": ctx.artifacts["validate_spec"]["spec"], "tts": ctx.tts_engine})
    if step_name == "build_soundtrack":
        return stable_hash({"audio": ctx.artifacts["synthesize_audio"]["blocks"]})
    if step_name == "render_video":
        return stable_hash(
            {
                "spec": ctx.artifacts["validate_spec"]["spec"],
                "timings": ctx.artifacts["build_soundtrack"]["timings"],
                "res": ctx.resolution,
                "fps": ctx.fps,
                "font": ctx.scene_font,
            }
        )
    if step_name == "mux":
        return stable_hash(
            {
                "video": ctx.artifacts["render_video"]["video_path"],
                "soundtrack": ctx.artifacts["build_soundtrack"]["soundtrack_path"],
            }
        )
    if step_name == "captions":
        return stable_hash(
            {
                "spec": ctx.artifacts["validate_spec"]["spec"],
                "timings": ctx.artifacts["build_soundtrack"]["timings"],
            }
        )
    if step_name == "publish":
        return stable_hash(
            {
                "muxed": ctx.artifacts["mux"]["muxed_path"],
                "captions": ctx.artifacts["captions"]["captions_path"],
            }
        )
    return stable_hash({"step": step_name})


class PipelineRunner:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        data_dir: Path,
        tts_engine: str = "kokoro",
        resolution: str = "1280x720",
        fps: int = 30,
        scene_font: str = "Segoe UI",
        manim_timeout_s: int = 0,
        tts_engines_override: Optional[list[TTSEngine]] = None,
        renderer_fn: Optional[Callable[..., tuple[Path, str]]] = None,
        mux_fn: Optional[Callable[[Path, Path, Path], None]] = None,
        retry_backoff_s: float = 0.4,
    ) -> None:
        self.session_factory = session_factory
        self.data_dir = Path(data_dir)
        self.tts_engine = tts_engine
        self.resolution = resolution
        self.fps = fps
        self.scene_font = scene_font
        self.manim_timeout_s = manim_timeout_s
        self.tts_engines_override = tts_engines_override
        self.renderer_fn = renderer_fn
        self.mux_fn = mux_fn
        self.retry_backoff_s = retry_backoff_s

        self._stop_event = threading.Event()
        self._wakeup = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._cancelled_runs: set[int] = set()
        self._lock = threading.Lock()

    def start(self) -> None:
        self.recover_interrupted_runs()
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._worker_loop, name="nilaedu-pipeline", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        self._wakeup.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def notify(self) -> None:
        self._wakeup.set()

    def enqueue_render(
        self,
        db: Session,
        *,
        lesson_version: LessonVersion,
        actor: User,
        inject_failure: Optional[dict[str, Any]] = None,
    ) -> tuple[PipelineRun, bool]:
        s_hash = compute_settings_hash(lesson_version.id, self.tts_engine, self.resolution, self.fps)
        existing = db.scalar(
            select(PipelineRun).where(
                PipelineRun.lesson_version_id == lesson_version.id,
                PipelineRun.settings_hash == s_hash,
                PipelineRun.status.in_(["queued", "running"]),
            )
        )
        if existing:
            return existing, True

        run = PipelineRun(
            lesson_version_id=lesson_version.id,
            settings_hash=s_hash,
            status="queued",
            current_step=STEP_ORDER[0],
            inject_failure_json=inject_failure,
            created_by=actor.id,
        )
        db.add(run)
        db.flush()

        for step_name in STEP_ORDER:
            db.add(PipelineStep(run_id=run.id, name=step_name, status="pending", attempt=0))

        if inject_failure:
            record_audit(
                db,
                actor=actor,
                action="pipeline_fault_injected",
                entity="pipeline_run",
                entity_id=run.id,
                detail=inject_failure,
            )
        db.commit()
        self.notify()
        return run, False

    def resume_run(self, db: Session, run: PipelineRun, *, clear_injection: bool = True) -> PipelineRun:
        if run.status not in ("failed", "interrupted", "cancelled"):
            return run
        run.status = "queued"
        run.error = None
        if clear_injection:
            run.inject_failure_json = None
        run.updated_at = utcnow()
        db.commit()
        self.notify()
        return run

    def cancel_run(self, db: Session, run: PipelineRun) -> PipelineRun:
        with self._lock:
            self._cancelled_runs.add(run.id)
        if run.status in ("queued", "failed", "interrupted"):
            run.status = "cancelled"
            run.updated_at = utcnow()
            db.commit()
            self._cleanup_workspace(run.id)
        else:
            run.status = "cancelled"
            run.updated_at = utcnow()
            db.commit()
        return run

    def recover_interrupted_runs(self, stale_after_s: int = 60) -> int:
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=stale_after_s)
        recovered = 0
        with self.session_factory() as db:
            stale_runs = db.scalars(
                select(PipelineRun).where(
                    PipelineRun.status == "running",
                )
            ).all()
            for r in stale_runs:
                hb = r.heartbeat_at
                if hb is not None and hb.tzinfo is None:
                    hb = hb.replace(tzinfo=timezone.utc)
                if hb is None or hb < cutoff:
                    r.status = "interrupted"
                    r.updated_at = utcnow()
                    r.logs_text = (r.logs_text or "") + "\n[recovery] Marked interrupted; re-queueing from checkpoint."
                    r.status = "queued"
                    recovered += 1
            if recovered:
                db.commit()
        if recovered:
            self.notify()
        return recovered

    def process_one(self) -> bool:
        """Atomically claim and execute one queued run. Returns True if a run was processed."""
        run_id = self._claim_next_run()
        if run_id is None:
            return False
        self._execute_run(run_id)
        return True

    def _claim_next_run(self) -> Optional[int]:
        with self.session_factory() as db:
            candidate_id = db.scalar(
                select(PipelineRun.id)
                .where(PipelineRun.status == "queued")
                .order_by(PipelineRun.created_at.asc(), PipelineRun.id.asc())
            )
            if candidate_id is None:
                return None
            now = utcnow()
            res = db.execute(
                update(PipelineRun)
                .where(PipelineRun.id == candidate_id, PipelineRun.status == "queued")
                .values(
                    status="running",
                    heartbeat_at=now,
                    attempts=PipelineRun.attempts + 1,
                    updated_at=now,
                )
            )
            db.commit()
            if res.rowcount == 1:
                return int(candidate_id)
        return None

    def _is_cancelled(self, run_id: int) -> bool:
        with self._lock:
            if run_id in self._cancelled_runs:
                return True
        with self.session_factory() as db:
            st = db.scalar(select(PipelineRun.status).where(PipelineRun.id == run_id))
            return st == "cancelled"

    def _cleanup_workspace(self, run_id: int) -> None:
        ws = self.data_dir / "pipeline_work" / str(run_id)
        if ws.exists():
            shutil.rmtree(ws, ignore_errors=True)

    def _heartbeat_loop(self, run_id: int, done_evt: threading.Event) -> None:
        while not done_evt.wait(5.0):
            try:
                with self.session_factory() as db:
                    db.execute(
                        update(PipelineRun)
                        .where(PipelineRun.id == run_id, PipelineRun.status == "running")
                        .values(heartbeat_at=utcnow())
                    )
                    db.commit()
            except Exception:
                pass

    def _execute_run(self, run_id: int) -> None:
        work_dir = self.data_dir / "pipeline_work" / str(run_id)
        work_dir.mkdir(parents=True, exist_ok=True)

        with self.session_factory() as db:
            run = db.get(PipelineRun, run_id)
            if not run:
                return
            lv = db.get(LessonVersion, run.lesson_version_id)
            if not lv:
                run.status = "failed"
                run.error = "LessonVersion not found."
                db.commit()
                return
            lesson = db.get(Lesson, lv.lesson_id)
            if not lesson:
                run.status = "failed"
                run.error = "Lesson not found."
                db.commit()
                return

            ctx = PipelineContext(
                run_id=run.id,
                lesson_id=lesson.id,
                lesson_version_id=lv.id,
                spec_raw=lv.spec_json,
                data_dir=self.data_dir,
                work_dir=work_dir,
                tts_engine=self.tts_engine,
                resolution=self.resolution,
                fps=self.fps,
                scene_font=self.scene_font,
                manim_timeout_s=self.manim_timeout_s,
                inject_failure=run.inject_failure_json,
                tts_engines_override=self.tts_engines_override,
                renderer_fn=self.renderer_fn,
                mux_fn=self.mux_fn,
                db_factory=self.session_factory,
                retry_backoff_s=self.retry_backoff_s,
            )

        done_hb = threading.Event()
        hb_thread = threading.Thread(target=self._heartbeat_loop, args=(run_id, done_hb), daemon=True)
        hb_thread.start()

        try:
            for step_name in STEP_ORDER:
                if self._is_cancelled(run_id):
                    self._cleanup_workspace(run_id)
                    return

                in_hash = _step_input_hash(step_name, ctx)
                with self.session_factory() as db:
                    step_row = db.scalar(
                        select(PipelineStep).where(PipelineStep.run_id == run_id, PipelineStep.name == step_name)
                    )
                    if (
                        step_row
                        and step_row.status == "succeeded"
                        and step_row.input_hash == in_hash
                        and step_row.artifact_json is not None
                        and _artifacts_exist_on_disk(step_name, step_row.artifact_json)
                    ):
                        ctx.artifacts[step_name] = step_row.artifact_json
                        ctx.log(f"[checkpoint] Skipped '{step_name}' (unchanged input_hash).")
                        continue

                max_attempts = STEP_MAX_ATTEMPTS.get(step_name, 1)
                last_err: Optional[str] = None
                succeeded = False

                for attempt in range(1, max_attempts + 1):
                    if self._is_cancelled(run_id):
                        self._cleanup_workspace(run_id)
                        return

                    with self.session_factory() as db:
                        db.execute(
                            update(PipelineRun)
                            .where(PipelineRun.id == run_id)
                            .values(current_step=step_name, heartbeat_at=utcnow(), updated_at=utcnow())
                        )
                        step_row = db.scalar(
                            select(PipelineStep).where(PipelineStep.run_id == run_id, PipelineStep.name == step_name)
                        )
                        if step_row:
                            step_row.status = "running"
                            step_row.attempt += 1
                            step_row.input_hash = in_hash
                            step_row.started_at = step_row.started_at or utcnow()
                            step_row.error = None
                        db.commit()

                    try:
                        artifact = STEP_FUNCTIONS[step_name](ctx, attempt)
                        ctx.artifacts[step_name] = artifact
                        with self.session_factory() as db:
                            step_row = db.scalar(
                                select(PipelineStep).where(
                                    PipelineStep.run_id == run_id, PipelineStep.name == step_name
                                )
                            )
                            if step_row:
                                step_row.status = "succeeded"
                                step_row.artifact_json = artifact
                                step_row.finished_at = utcnow()
                                step_row.error = None
                            r_row = db.get(PipelineRun, run_id)
                            if r_row:
                                r_row.logs_text = "\n".join(ctx.logs[-80:])
                                r_row.updated_at = utcnow()
                            db.commit()
                        succeeded = True
                        break
                    except Exception as exc:
                        last_err = str(exc)
                        ctx.log(f"[{step_name}] Attempt {attempt}/{max_attempts} failed: {last_err}")
                        if attempt < max_attempts:
                            time.sleep(ctx.retry_backoff_s * (2 ** (attempt - 1)))

                if not succeeded:
                    with self.session_factory() as db:
                        step_row = db.scalar(
                            select(PipelineStep).where(PipelineStep.run_id == run_id, PipelineStep.name == step_name)
                        )
                        if step_row:
                            step_row.status = "failed"
                            step_row.finished_at = utcnow()
                            step_row.error = last_err
                        r_row = db.get(PipelineRun, run_id)
                        if r_row:
                            r_row.status = "failed"
                            r_row.current_step = step_name
                            r_row.error = last_err
                            r_row.logs_text = "\n".join(ctx.logs[-80:])
                            r_row.updated_at = utcnow()
                        db.commit()
                    return

            # All steps succeeded
            with self.session_factory() as db:
                r_row = db.get(PipelineRun, run_id)
                if r_row and r_row.status != "cancelled":
                    r_row.status = "succeeded"
                    r_row.current_step = "publish"
                    r_row.error = None
                    r_row.logs_text = "\n".join(ctx.logs[-80:])
                    r_row.updated_at = utcnow()
                    db.commit()
        finally:
            done_hb.set()
            hb_thread.join(timeout=1.0)

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                did = self.process_one()
                if not did:
                    self._wakeup.wait(timeout=1.0)
                    self._wakeup.clear()
            except Exception as exc:
                log.exception("Pipeline worker loop error: %s", exc)
                self._wakeup.wait(timeout=1.0)
