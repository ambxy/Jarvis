"""Token counting — tiktoken when available, whitespace heuristic otherwise."""

from __future__ import annotations

_enc = None
_tried = False


def _encoder():
    global _enc, _tried
    if _tried:
        return _enc
    _tried = True
    try:
        import tiktoken

        _enc = tiktoken.get_encoding("cl100k_base")
    except Exception:
        _enc = None
    return _enc


def count_tokens(text: str) -> int:
    enc = _encoder()
    if enc is not None:
        return len(enc.encode(text))
    # Rough heuristic ~4 chars/token
    return max(1, len(text) // 4) if text else 0
