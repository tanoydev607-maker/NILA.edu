"""Windows SAPI / pyttsx3 offline TTS fallback engine."""

from __future__ import annotations

import wave
from pathlib import Path

from app.pipeline.tts.base import TTSEngine


class SapiTTSEngine(TTSEngine):
    name = "sapi"
    degraded = True

    def synthesize(self, text: str, out_wav: Path) -> float:
        import pyttsx3

        out_wav.parent.mkdir(parents=True, exist_ok=True)
        engine = pyttsx3.init()
        engine.setProperty("rate", 165)
        engine.save_to_file(text, str(out_wav))
        engine.runAndWait()
        engine.stop()

        if not out_wav.exists() or out_wav.stat().st_size == 0:
            raise RuntimeError("pyttsx3 did not write a WAV file")
        with wave.open(str(out_wav), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            return round(frames / float(rate), 3)
