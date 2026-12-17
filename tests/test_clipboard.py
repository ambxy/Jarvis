"""Tests for clipboard read/write helpers used by hotkey flow."""

from jarvis.clipboard import read_clipboard, write_clipboard


def test_clipboard_roundtrip(monkeypatch):
    store = {"text": ""}

    def fake_read() -> str:
        return store["text"]

    def fake_write(text: str) -> None:
        store["text"] = text

    monkeypatch.setattr("jarvis.clipboard._backend_read", fake_read)
    monkeypatch.setattr("jarvis.clipboard._backend_write", fake_write)

    write_clipboard("compile me")
    assert read_clipboard() == "compile me"


def test_clipboard_write_rejects_empty(monkeypatch):
    called = {"n": 0}

    def fake_write(text: str) -> None:
        called["n"] += 1

    monkeypatch.setattr("jarvis.clipboard._backend_write", fake_write)
    try:
        write_clipboard("   ")
        assert False, "expected ValueError"
    except ValueError:
        pass
    assert called["n"] == 0
