"""Clipboard helpers for the hotkey / selection compile flow."""

from __future__ import annotations

import subprocess
import sys


def read_clipboard() -> str:
    return _backend_read()


def write_clipboard(text: str) -> None:
    cleaned = text.strip("\ufeff")
    if not cleaned.strip():
        raise ValueError("clipboard text is empty")
    _backend_write(cleaned)


def _backend_read() -> str:
    if sys.platform == "win32":
        return _win_read()
    if sys.platform == "darwin":
        return subprocess.check_output(["pbpaste"], text=True)
    # Linux / other: prefer wl-paste, then xclip
    for cmd in (["wl-paste", "-n"], ["xclip", "-selection", "clipboard", "-o"]):
        try:
            return subprocess.check_output(cmd, text=True)
        except (FileNotFoundError, subprocess.CalledProcessError):
            continue
    raise OSError("no clipboard read backend available")


def _backend_write(text: str) -> None:
    if sys.platform == "win32":
        _win_write(text)
        return
    if sys.platform == "darwin":
        subprocess.run(["pbcopy"], input=text, text=True, check=True)
        return
    for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"]):
        try:
            subprocess.run(cmd, input=text, text=True, check=True)
            return
        except (FileNotFoundError, subprocess.CalledProcessError):
            continue
    raise OSError("no clipboard write backend available")


def _win_read() -> str:
    # PowerShell is reliable for Unicode clipboard text on Windows.
    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "Get-Clipboard -Raw",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise OSError(completed.stderr.strip() or "Get-Clipboard failed")
    return completed.stdout


def _win_write(text: str) -> None:
    # `clip` expects the console encoding; PowerShell Set-Clipboard handles Unicode.
    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "Set-Clipboard -Value $input",
        ],
        input=text,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise OSError(completed.stderr.strip() or "Set-Clipboard failed")
