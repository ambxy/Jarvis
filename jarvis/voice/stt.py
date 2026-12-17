"""Local microphone capture and faster-whisper transcription."""

from __future__ import annotations

import os
import sys
import time
from typing import Any

_WHISPER_MODEL: Any = None


def get_whisper_model(model_size: str = "base.en") -> Any:
    global _WHISPER_MODEL
    if _WHISPER_MODEL is None:
        from faster_whisper import WhisperModel

        # Try CUDA on GPU first (e.g. RTX 4060), fall back to cpu int8
        try:
            _WHISPER_MODEL = WhisperModel(
                model_size, device="cuda", compute_type="float16"
            )
        except Exception:
            _WHISPER_MODEL = WhisperModel(
                model_size, device="cpu", compute_type="int8"
            )
    return _WHISPER_MODEL


class MicListener:
    """Records mic audio and transcribes it locally."""

    def __init__(
        self,
        *,
        model_size: str | None = None,
        sample_rate: int = 16000,
        energy_threshold: float = 0.015,
        silence_duration: float = 1.4,
        max_duration: float = 30.0,
    ) -> None:
        self.model_size = model_size or os.environ.get(
            "JARVIS_WHISPER_MODEL", "base.en"
        )
        self.sample_rate = sample_rate
        self.energy_threshold = energy_threshold
        self.silence_duration = silence_duration
        self.max_duration = max_duration

    @staticmethod
    def is_available() -> bool:
        try:
            import numpy  # noqa: F401
            import sounddevice as sd

            devices = sd.query_devices()
            # Must have at least one input channel
            return any(d.get("max_input_channels", 0) > 0 for d in devices)
        except Exception:
            return False

    def listen(self, *, prompt: str = "Listening (speak now)...") -> str:
        """Record audio from default mic until pause or max duration, then transcribe."""
        import numpy as np
        import sounddevice as sd

        if not self.is_available():
            raise RuntimeError(
                "Microphone or audio driver not available. "
                "Check audio input devices or run with typed text."
            )

        print(f"\n[mic] {prompt} (or press Ctrl+C to cancel)", file=sys.stderr)

        chunks: list[np.ndarray] = []
        started_talking = False
        silence_start: float | None = None
        t_start = time.perf_counter()

        chunk_size = int(self.sample_rate * 0.1)  # 100ms frames

        def callback(indata, frames, time_info, status):
            nonlocal started_talking, silence_start
            audio = indata[:, 0].copy()
            chunks.append(audio)
            rms = float(np.sqrt(np.mean(audio**2)))
            if rms > self.energy_threshold:
                started_talking = True
                silence_start = None
            elif started_talking:
                if silence_start is None:
                    silence_start = time.perf_counter()

        with sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=chunk_size,
            callback=callback,
        ):
            try:
                while True:
                    time.sleep(0.05)
                    elapsed = time.perf_counter() - t_start
                    if elapsed > self.max_duration:
                        break
                    if started_talking and silence_start is not None:
                        if (
                            time.perf_counter() - silence_start
                            >= self.silence_duration
                        ):
                            break
            except KeyboardInterrupt:
                pass

        if not chunks or not started_talking:
            return ""

        audio_full = np.concatenate(chunks)
        if len(audio_full) < int(self.sample_rate * 0.4):
            return ""

        print("[mic] Transcribing...", end="", flush=True, file=sys.stderr)
        model = get_whisper_model(self.model_size)
        segments, _ = model.transcribe(
            audio_full, beam_size=2, language="en", vad_filter=True
        )
        text = " ".join(s.text for s in segments).strip()
        print("\r" + " " * 30 + "\r", end="", flush=True, file=sys.stderr)
        return text
