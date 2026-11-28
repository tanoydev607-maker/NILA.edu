"""Deterministic silent WAV fallback using Python stdlib wave (zero heavy deps)."""

from __future__ import annotations

import wave
from pathlib import Path

from app.pipeline.tts.base import TTSEngine

SAMPLE_RATE = 24000


class SilentTTSEngine(TTSEngine):
    name = "silent"
    degraded = True

    def synthesize(self, text: str, out_wav: Path) -> float:
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        words = max(1, len(text.split()))
        duration_s = max(2.0, round(words / 2.5, 2))
        frame_count = int(duration_s * SAMPLE_RATE)
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(b"\x00\x00" * frame_count)
        return duration_s
