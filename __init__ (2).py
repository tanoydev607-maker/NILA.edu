"""TTS engine registry and fallback chain (lazy imports for serverless safety)."""

from __future__ import annotations

from app.pipeline.tts.base import TTSEngine
from app.pipeline.tts.silent_engine import SilentTTSEngine


def build_tts_chain(preferred: str = "kokoro") -> list[TTSEngine]:
    order = {
        "kokoro": ["kokoro", "sapi", "silent"],
        "sapi": ["sapi", "silent"],
        "silent": ["silent"],
    }.get(preferred, ["kokoro", "sapi", "silent"])

    chain: list[TTSEngine] = []
    for name in order:
        if name == "kokoro":
            from app.pipeline.tts.kokoro_engine import KokoroTTSEngine

            chain.append(KokoroTTSEngine())
        elif name == "sapi":
            from app.pipeline.tts.sapi_engine import SapiTTSEngine

            chain.append(SapiTTSEngine())
        else:
            chain.append(SilentTTSEngine())
    return chain


__all__ = ["TTSEngine", "SilentTTSEngine", "build_tts_chain"]
