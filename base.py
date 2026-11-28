"""TTS engine interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path


class TTSEngine(ABC):
    name: str
    degraded: bool = False

    @abstractmethod
    def synthesize(self, text: str, out_wav: Path) -> float:
        """Synthesize text to a WAV file and return duration in seconds."""
