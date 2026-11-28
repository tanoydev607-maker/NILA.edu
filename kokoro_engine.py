"""Kokoro-82M offline neural TTS engine."""

from __future__ import annotations

import os
import threading
from pathlib import Path

from app.pipeline.tts.base import TTSEngine

SAMPLE_RATE = 24000
_LOCK = threading.Lock()
_PIPELINE = None


def _get_kokoro_pipeline():
    global _PIPELINE
    if _PIPELINE is not None:
        return _PIPELINE
    with _LOCK:
        if _PIPELINE is None:
            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            from kokoro import KPipeline

            _PIPELINE = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
    return _PIPELINE


class KokoroTTSEngine(TTSEngine):
    name = "kokoro"
    degraded = False

    def __init__(self, voice: str = "af_heart") -> None:
        self.voice = voice

    def synthesize(self, text: str, out_wav: Path) -> float:
        import numpy as np
        import soundfile as sf

        out_wav.parent.mkdir(parents=True, exist_ok=True)
        pipeline = _get_kokoro_pipeline()
        chunks = []
        for _gs, _ps, audio in pipeline(text, voice=self.voice, speed=1.0):
            if audio is not None and len(audio) > 0:
                chunks.append(np.asarray(audio, dtype=np.float32))
        if not chunks:
            raise RuntimeError("Kokoro produced empty audio")
        full = np.concatenate(chunks)
        sf.write(str(out_wav), full, SAMPLE_RATE, subtype="PCM_16")
        return round(len(full) / float(SAMPLE_RATE), 3)
