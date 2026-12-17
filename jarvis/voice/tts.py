"""Non-blocking local TTS worker queue (Windows SAPI5 via pyttsx3)."""

from __future__ import annotations

import queue
import re
import threading
from typing import Callable

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
_CODE_BLOCK = re.compile(r"```[\s\S]*?```")
_INLINE_CODE = re.compile(r"`([^`]+)`")
_MD_SYMBOLS = re.compile(r"[*_#>~]+")


def clean_for_speech(text: str) -> str:
    out = _CODE_BLOCK.sub(" code block omitted. ", text)
    out = _INLINE_CODE.sub(r"\1", out)
    out = _MD_SYMBOLS.sub(" ", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


class SentenceBuffer:
    def __init__(self, min_chars: int = 10) -> None:
        self._buf = ""
        self._min_chars = min_chars

    def feed(self, chunk: str) -> list[str]:
        self._buf += chunk
        ready: list[str] = []
        while True:
            m = _SENTENCE_END.search(self._buf)
            if not m:
                break
            head = self._buf[: m.end()].strip()
            tail = self._buf[m.end() :]
            if len(head) >= self._min_chars or "\n" in self._buf[: m.end()]:
                if head:
                    ready.append(head)
                self._buf = tail
            else:
                break
        return ready

    def flush(self) -> str:
        rem = self._buf.strip()
        self._buf = ""
        return rem


class SpeechQueue:
    def __init__(
        self,
        *,
        enabled: bool = True,
        rate: int = 190,
        speaker_fn: Callable[[str], None] | None = None,
    ) -> None:
        self.enabled = enabled
        self.rate = rate
        self._speaker_fn = speaker_fn
        self._q: queue.Queue[tuple[int, str] | None] = queue.Queue()
        self._gen = 0
        self._lock = threading.Lock()
        self._available = True
        self._error: str | None = None
        self._thread: threading.Thread | None = None
        if enabled:
            self._start_worker()

    @property
    def available(self) -> bool:
        return self._available

    @property
    def error(self) -> str | None:
        return self._error

    def _start_worker(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._worker, name="jarvis-tts", daemon=True
        )
        self._thread.start()

    def _worker(self) -> None:
        engine = None
        if self._speaker_fn is None:
            try:
                import pyttsx3

                engine = pyttsx3.init()
                engine.setProperty("rate", self.rate)
            except Exception as exc:
                self._available = False
                self._error = f"TTS unavailable: {exc}"
                return

        while True:
            item = self._q.get()
            if item is None:
                self._q.task_done()
                break
            gen, text = item
            with self._lock:
                current_gen = self._gen
            if gen != current_gen or not self.enabled:
                self._q.task_done()
                continue
            spoken = clean_for_speech(text)
            if not spoken:
                self._q.task_done()
                continue
            try:
                if self._speaker_fn is not None:
                    self._speaker_fn(spoken)
                elif engine is not None:
                    engine.say(spoken)
                    engine.runAndWait()
            except Exception as exc:
                self._error = f"TTS error: {exc}"
            finally:
                self._q.task_done()

    def speak(self, text: str) -> None:
        if not self.enabled or not self._available or not text.strip():
            return
        self._start_worker()
        with self._lock:
            gen = self._gen
        self._q.put((gen, text))

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if not enabled:
            self.clear()
        else:
            self._start_worker()

    def clear(self) -> None:
        with self._lock:
            self._gen += 1
        while True:
            try:
                self._q.get_nowait()
                self._q.task_done()
            except queue.Empty:
                break

    def wait(self, timeout: float | None = None) -> None:
        if timeout is None:
            self._q.join()
            return
        done = threading.Event()

        def _join() -> None:
            self._q.join()
            done.set()

        t = threading.Thread(target=_join, daemon=True)
        t.start()
        done.wait(timeout=timeout)

    def close(self) -> None:
        self.clear()
        if self._thread is not None and self._thread.is_alive():
            self._q.put(None)
            self._thread.join(timeout=2.0)
