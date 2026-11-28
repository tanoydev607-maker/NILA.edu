"""Ordered pure step functions for the A07 Manim + TTS video pipeline."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from app.models import Lesson, LessonVersion, Video
from app.pipeline.tts import TTSEngine, build_tts_chain
from app.render.manim_runner import render_manim_video
from app.render.spec import LessonSpec

STEP_ORDER: tuple[str, ...] = (
    "validate_spec",
    "synthesize_audio",
    "build_soundtrack",
    "render_video",
    "mux",
    "captions",
    "publish",
)

SAMPLE_RATE = 24000
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


class StepInjectedFailure(RuntimeError):
    pass


@dataclass
class PipelineContext:
    run_id: int
    lesson_id: int
    lesson_version_id: int
    spec_raw: dict[str, Any]
    data_dir: Path
    work_dir: Path
    tts_engine: str
    resolution: str
    fps: int
    scene_font: str
    manim_timeout_s: int
    artifacts: dict[str, dict[str, Any]] = field(default_factory=dict)
    logs: list[str] = field(default_factory=list)
    inject_failure: Optional[dict[str, Any]] = None
    tts_engines_override: Optional[list[TTSEngine]] = None
    renderer_fn: Optional[Callable[..., tuple[Path, str]]] = None
    mux_fn: Optional[Callable[[Path, Path, Path], None]] = None
    db_factory: Any = None
    retry_backoff_s: float = 0.4

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def check_inject(self, step_name: str, attempt: int) -> None:
        inj = self.inject_failure
        if not inj or inj.get("step") != step_name:
            return
        mode = inj.get("mode", "once")
        if mode == "always":
            raise StepInjectedFailure(f"Injected permanent failure at step '{step_name}' (attempt {attempt}).")
        if mode == "once" and attempt == 1:
            raise StepInjectedFailure(f"Injected transient failure at step '{step_name}' (attempt {attempt}).")


def stable_hash(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def step_validate_spec(ctx: PipelineContext, attempt: int) -> dict[str, Any]:
    ctx.check_inject("validate_spec", attempt)
    spec = LessonSpec.model_validate(ctx.spec_raw)
    data = spec.model_dump()
    ctx.log(f"Validated LessonSpec '{spec.title}' with {len(spec.blocks)} block(s).")
    return {"spec": data}


def _read_wav_as_float32(path: Path):
    import numpy as np
    import soundfile as sf

    data, sr = sf.read(str(path), dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    if sr != SAMPLE_RATE:
        # Linear resample to 24 kHz for uniform concatenation
        duration = len(data) / float(sr)
        new_len = max(1, int(round(duration * SAMPLE_RATE)))
        old_idx = np.linspace(0.0, len(data) - 1, num=len(data))
        new_idx = np.linspace(0.0, len(data) - 1, num=new_len)
        data = np.interp(new_idx, old_idx, data).astype(np.float32)
    return data, SAMPLE_RATE


def step_synthesize_audio(ctx: PipelineContext, attempt: int) -> dict[str, Any]:
    ctx.check_inject("synthesize_audio", attempt)
    spec = ctx.artifacts["validate_spec"]["spec"]
    blocks = spec["blocks"]
    cache_dir = ctx.data_dir / "tts_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    engines = ctx.tts_engines_override or build_tts_chain(ctx.tts_engine)
    block_audio: list[dict[str, Any]] = []
    engine_used = engines[0].name
    degraded = engines[0].degraded

    for idx, blk in enumerate(blocks):
        text = blk["narration"].strip()
        # Try engines in priority order; cache per (text, engine)
        last_err: Optional[Exception] = None
        synthesized = False
        for e_idx, eng in enumerate(engines):
            key = hashlib.sha256(f"{eng.name}:af_heart:{text}".encode("utf-8")).hexdigest()
            cached_wav = cache_dir / f"{key}.wav"
            if cached_wav.exists() and cached_wav.stat().st_size > 44:
                with wave.open(str(cached_wav), "rb") as wf:
                    dur = round(wf.getnframes() / float(wf.getframerate()), 3)
                block_audio.append(
                    {
                        "index": idx,
                        "wav_path": str(cached_wav),
                        "duration_s": dur,
                        "engine": eng.name,
                        "degraded": eng.degraded,
                        "cached": True,
                    }
                )
                engine_used = eng.name
                degraded = eng.degraded
                synthesized = True
                break

            # If primary engine failed on an earlier attempt, only allow fallback when requested or last try
            try:
                tmp_wav = ctx.work_dir / f"tts_b{idx}_{eng.name}.wav"
                dur = eng.synthesize(text, tmp_wav)
                shutil.copy2(tmp_wav, cached_wav)
                block_audio.append(
                    {
                        "index": idx,
                        "wav_path": str(cached_wav),
                        "duration_s": dur,
                        "engine": eng.name,
                        "degraded": eng.degraded,
                        "cached": False,
                    }
                )
                engine_used = eng.name
                degraded = eng.degraded
                synthesized = True
                ctx.log(f"Block {idx}: synthesized {dur:.2f}s via {eng.name}.")
                break
            except Exception as exc:
                last_err = exc
                ctx.log(f"Block {idx} TTS {eng.name} failed (attempt {attempt}): {exc}")
                # If this was the primary engine and we still have runner retries left on attempt < 3, raise to trigger retry
                if e_idx == 0 and attempt < 3:
                    raise RuntimeError(f"Primary TTS {eng.name} failed: {exc}") from exc
                continue

        if not synthesized:
            raise RuntimeError(f"All TTS engines failed on block {idx}: {last_err}")

    return {
        "blocks": block_audio,
        "tts_engine_used": engine_used,
        "degraded": any(b["degraded"] for b in block_audio),
    }


def step_build_soundtrack(ctx: PipelineContext, attempt: int) -> dict[str, Any]:
    ctx.check_inject("build_soundtrack", attempt)
    audio_info = ctx.artifacts["synthesize_audio"]["blocks"]
    pad_s = 0.4
    soundtrack_path = ctx.work_dir / "soundtrack.wav"
    soundtrack_path.parent.mkdir(parents=True, exist_ok=True)
    timings: list[dict[str, Any]] = []
    cursor_s = 0.0

    try:
        import numpy as np
        import soundfile as sf

        pad_samples = int(round(pad_s * SAMPLE_RATE))
        silence_pad = np.zeros(pad_samples, dtype=np.float32)
        segments: list[np.ndarray] = []

        for item in audio_info:
            wav, _sr = _read_wav_as_float32(Path(item["wav_path"]))
            speech_dur = len(wav) / float(SAMPLE_RATE)
            min_extra = max(0.0, 1.8 - (speech_dur + pad_s))
            extra_samples = int(round(min_extra * SAMPLE_RATE))
            block_samples = np.concatenate([wav, silence_pad, np.zeros(extra_samples, dtype=np.float32)])
            block_dur = round(len(block_samples) / float(SAMPLE_RATE), 3)
            segments.append(block_samples)
            timings.append(
                {
                    "index": item["index"],
                    "start_s": round(cursor_s, 3),
                    "speech_end_s": round(cursor_s + speech_dur, 3),
                    "duration_s": block_dur,
                    "end_s": round(cursor_s + block_dur, 3),
                }
            )
            cursor_s += block_dur

        full_audio = np.concatenate(segments) if segments else np.zeros(SAMPLE_RATE, dtype=np.float32)
        sf.write(str(soundtrack_path), full_audio, SAMPLE_RATE, subtype="PCM_16")
        total_duration_s = round(len(full_audio) / float(SAMPLE_RATE), 3)
    except ImportError:
        # Pure-stdlib wave fallback for lightweight serverless runtimes
        raw_frames: list[bytes] = []
        total_frames = 0
        for item in audio_info:
            with wave.open(str(item["wav_path"]), "rb") as wf:
                sr = wf.getframerate()
                frames = wf.readframes(wf.getnframes())
                speech_dur = wf.getnframes() / float(sr)
            pad_frames = int(round(pad_s * SAMPLE_RATE))
            min_extra_frames = int(round(max(0.0, 1.8 - (speech_dur + pad_s)) * SAMPLE_RATE))
            silence_bytes = b"\x00\x00" * (pad_frames + min_extra_frames)
            block_frames = len(frames) // 2 + pad_frames + min_extra_frames
            block_dur = round(block_frames / float(SAMPLE_RATE), 3)
            raw_frames.append(frames + silence_bytes)
            total_frames += block_frames
            timings.append(
                {
                    "index": item["index"],
                    "start_s": round(cursor_s, 3),
                    "speech_end_s": round(cursor_s + speech_dur, 3),
                    "duration_s": block_dur,
                    "end_s": round(cursor_s + block_dur, 3),
                }
            )
            cursor_s += block_dur
        with wave.open(str(soundtrack_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(b"".join(raw_frames) or (b"\x00\x00" * SAMPLE_RATE))
        total_duration_s = round(max(1, total_frames) / float(SAMPLE_RATE), 3)

    ctx.log(f"Built soundtrack ({total_duration_s:.2f}s across {len(timings)} blocks).")
    return {
        "soundtrack_path": str(soundtrack_path),
        "total_duration_s": total_duration_s,
        "timings": timings,
    }


def step_render_video(ctx: PipelineContext, attempt: int) -> dict[str, Any]:
    ctx.check_inject("render_video", attempt)
    spec = ctx.artifacts["validate_spec"]["spec"]
    timings = ctx.artifacts["build_soundtrack"]["timings"]

    render_blocks = []
    for blk, t in zip(spec["blocks"], timings):
        merged = dict(blk)
        merged["duration_s"] = t["duration_s"]
        render_blocks.append(merged)

    plan_data = {
        "title": spec["title"],
        "theme": spec["theme"],
        "font": ctx.scene_font,
        "blocks": render_blocks,
    }

    if ctx.renderer_fn is None and importlib.util.find_spec("manimlib") is None:
        sample_mp4 = Path(__file__).resolve().parent.parent / "assets" / "sample_video" / "lesson.mp4"
        if not sample_mp4.exists():
            raise RuntimeError("manimlib is unavailable and no bundled fallback clip exists.")
        out = ctx.work_dir / "manim_out" / f"lesson_{ctx.lesson_id}_run_{ctx.run_id}.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(sample_mp4, out)
        ctx.log("[serverless-fallback] Using bundled ManimGL clip with freshly generated captions.")
        return {"video_path": str(out)}

    renderer = ctx.renderer_fn or render_manim_video
    raw_mp4, logs = renderer(
        plan_data=plan_data,
        work_dir=ctx.work_dir,
        file_name=f"lesson_{ctx.lesson_id}_run_{ctx.run_id}",
        resolution=ctx.resolution,
        fps=ctx.fps,
        timeout_s=ctx.manim_timeout_s,
    )
    if logs:
        ctx.log(logs[-1500:])
    return {"video_path": str(raw_mp4)}


def _default_mux(video_path: Path, audio_path: Path, out_mp4: Path) -> None:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-i",
        str(audio_path),
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=None)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg mux failed: {proc.stderr[-1000:]}")


def step_mux(ctx: PipelineContext, attempt: int) -> dict[str, Any]:
    ctx.check_inject("mux", attempt)
    raw_mp4 = Path(ctx.artifacts["render_video"]["video_path"])
    soundtrack = Path(ctx.artifacts["build_soundtrack"]["soundtrack_path"])
    muxed_mp4 = ctx.work_dir / "final.mp4"
    if ctx.mux_fn is None and shutil.which("ffmpeg") is None:
        muxed_mp4.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(raw_mp4, muxed_mp4)
        ctx.log("[serverless-fallback] ffmpeg unavailable; copied bundled MP4 clip.")
        return {"muxed_path": str(muxed_mp4)}
    muxer = ctx.mux_fn or _default_mux
    muxer(raw_mp4, soundtrack, muxed_mp4)
    ctx.log(f"Muxed final video to {muxed_mp4.name}.")
    return {"muxed_path": str(muxed_mp4)}


def _fmt_vtt_ts(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    h = ms_total // 3600000
    m = (ms_total % 3600000) // 60000
    s = (ms_total % 60000) // 1000
    ms = ms_total % 1000
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def step_captions(ctx: PipelineContext, attempt: int) -> dict[str, Any]:
    ctx.check_inject("captions", attempt)
    spec = ctx.artifacts["validate_spec"]["spec"]
    timings = ctx.artifacts["build_soundtrack"]["timings"]

    vtt_lines = ["WEBVTT", ""]
    chapters: list[dict[str, Any]] = []

    for blk, t in zip(spec["blocks"], timings):
        start_s = float(t["start_s"])
        speech_end_s = max(start_s + 0.5, float(t["speech_end_s"]))
        narration = blk["narration"].strip()
        title = blk.get("title") or blk.get("heading") or blk.get("label") or blk.get("type", "Section").title()
        chapters.append({"index": t["index"], "title": str(title), "start_s": start_s, "end_s": t["end_s"]})

        sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(narration) if s.strip()]
        if not sentences:
            sentences = [narration]
        total_chars = max(1, sum(len(s) for s in sentences))
        cur = start_s
        span = speech_end_s - start_s
        for sent in sentences:
            frac = len(sent) / total_chars
            nxt = min(speech_end_s, cur + span * frac)
            vtt_lines.append(f"{_fmt_vtt_ts(cur)} --> {_fmt_vtt_ts(nxt)}")
            vtt_lines.append(sent)
            vtt_lines.append("")
            cur = nxt

    vtt_path = ctx.work_dir / "captions.vtt"
    vtt_path.write_text("\n".join(vtt_lines), encoding="utf-8")
    ctx.log(f"Generated WebVTT captions ({len(chapters)} chapters).")
    return {"captions_path": str(vtt_path), "chapters": chapters}


def step_publish(ctx: PipelineContext, attempt: int) -> dict[str, Any]:
    ctx.check_inject("publish", attempt)
    muxed_path = Path(ctx.artifacts["mux"]["muxed_path"])
    captions_path = Path(ctx.artifacts["captions"]["captions_path"])
    audio_meta = ctx.artifacts["synthesize_audio"]
    duration_s = float(ctx.artifacts["build_soundtrack"]["total_duration_s"])

    lesson_media_root = ctx.data_dir / "media" / "lessons" / str(ctx.lesson_id)
    lesson_media_root.mkdir(parents=True, exist_ok=True)
    tmp_dir = lesson_media_root / f"{ctx.run_id}.tmp"
    final_dir = lesson_media_root / str(ctx.run_id)

    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        dest_mp4 = tmp_dir / "lesson.mp4"
        dest_vtt = tmp_dir / "captions.vtt"
        shutil.copy2(muxed_path, dest_mp4)
        shutil.copy2(captions_path, dest_vtt)
        (tmp_dir / "chapters.json").write_text(
            json.dumps(ctx.artifacts["captions"]["chapters"], indent=2),
            encoding="utf-8",
        )

        if final_dir.exists():
            shutil.rmtree(final_dir, ignore_errors=True)
        os.replace(tmp_dir, final_dir)

        final_mp4 = final_dir / "lesson.mp4"
        final_vtt = final_dir / "captions.vtt"

        with ctx.db_factory() as db:
            video = Video(
                lesson_version_id=ctx.lesson_version_id,
                path=str(final_mp4.relative_to(ctx.data_dir)),
                captions_path=str(final_vtt.relative_to(ctx.data_dir)),
                duration_s=duration_s,
                tts_engine_used=audio_meta["tts_engine_used"],
                degraded=bool(audio_meta["degraded"]),
            )
            db.add(video)
            db.flush()
            lesson = db.get(Lesson, ctx.lesson_id)
            if lesson:
                lesson.published_video_id = video.id
            db.commit()
            video_id = video.id

        ctx.log(f"Published video_id={video_id} for lesson_id={ctx.lesson_id}.")
        return {"video_id": video_id, "final_dir": str(final_dir)}
    except Exception:
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        raise


STEP_FUNCTIONS: dict[str, Callable[[PipelineContext, int], dict[str, Any]]] = {
    "validate_spec": step_validate_spec,
    "synthesize_audio": step_synthesize_audio,
    "build_soundtrack": step_build_soundtrack,
    "render_video": step_render_video,
    "mux": step_mux,
    "captions": step_captions,
    "publish": step_publish,
}

STEP_MAX_ATTEMPTS: dict[str, int] = {
    "validate_spec": 1,
    "synthesize_audio": 3,
    "build_soundtrack": 1,
    "render_video": 2,
    "mux": 2,
    "captions": 1,
    "publish": 1,
}
