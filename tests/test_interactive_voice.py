from jarvis.voice.stt import MicListener
from jarvis.voice.tts import SentenceBuffer, SpeechQueue, clean_for_speech


def test_clean_for_speech():
    raw = "Here is `some code` and ```python\nprint(1)\n``` with **bold** text."
    cleaned = clean_for_speech(raw)
    assert "print(1)" not in cleaned
    assert "code block omitted" in cleaned
    assert "some code" in cleaned
    assert "**" not in cleaned


def test_sentence_buffer():
    buf = SentenceBuffer(min_chars=10)
    res1 = buf.feed("Hello there! How ")
    assert res1 == ["Hello there!"]

    res2 = buf.feed("are you doing today? I am fine.")
    assert res2 == ["How are you doing today?"]

    rem = buf.flush()
    assert rem == "I am fine."


def test_speech_queue_custom_speaker():
    spoken = []

    def mock_speak(text: str):
        spoken.append(text)

    q = SpeechQueue(enabled=True, speaker_fn=mock_speak)
    q.speak("First sentence.")
    q.speak("Second sentence.")
    q.wait(timeout=2.0)
    assert "First sentence." in spoken
    assert "Second sentence." in spoken
    q.close()


def test_mic_availability_check():
    # Should run without crashing even if headless or no mic
    avail = MicListener.is_available()
    assert isinstance(avail, bool)


def test_ollama_provider_think_false_and_friendly_error(monkeypatch):
    import httpx
    import pytest
    from jarvis.stage2.providers import OllamaError, OllamaProvider

    captured_payloads = []

    class FakeResponse:
        status_code = 200
        text = "{}"

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "message": {
                    "content": '{"goal":"Fix bug","scope":[],"constraints":[],"verification":[],"context":[],"inferred":[]}'
                }
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None):
            captured_payloads.append(json)
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    p = OllamaProvider(model="gemma4:e4b")
    ir = p.compile("fix bug")
    assert ir.goal == "Fix bug"
    assert captured_payloads[0]["think"] is False

    class FailingClient(FakeClient):
        def post(self, url, json=None):
            raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(httpx, "Client", FailingClient)
    with pytest.raises(OllamaError, match="ollama serve"):
        p.compile("fix bug")


def test_interactive_loop_mocked_voice_and_stream(monkeypatch, capsys):
    import builtins
    import jarvis.interactive as interactive_mod

    spoken: list[str] = []

    class FakeTTS:
        def __init__(self, enabled=True, **kwargs):
            self.enabled = enabled

        def set_enabled(self, val: bool):
            self.enabled = val

        def speak(self, text: str):
            if self.enabled:
                spoken.append(text)

        def wait(self, timeout=None):
            pass

        def clear(self):
            pass

        def close(self):
            pass

    class FakeMic:
        def __init__(self, **kwargs):
            pass

        def is_available(self):
            return True

        def listen(self, prompt=""):
            return "Hello Jarvis, tell me a joke."

    class FakeOllama:
        def __init__(self, model=None, **kwargs):
            self.model = model or "gemma4:e4b"

        def chat_stream(self, messages, **kwargs):
            yield "Here is a quick joke. "
            yield "Why do programmers prefer dark mode? Because light attracts bugs!"

    inputs = iter(["/voice", "/mute", "/exit"])
    monkeypatch.setattr(interactive_mod, "SpeechQueue", FakeTTS)
    monkeypatch.setattr(interactive_mod, "MicListener", FakeMic)
    monkeypatch.setattr(interactive_mod, "OllamaProvider", FakeOllama)
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(inputs))

    interactive_mod.run_interactive(model="gemma4:e4b", tts_enabled=True)
    out = capsys.readouterr().out
    assert "jarvis (voice)> Hello Jarvis, tell me a joke." in out
    assert "Because light attracts bugs!" in out
    assert any("quick joke" in s for s in spoken)
    assert any("attracts bugs" in s for s in spoken)
    assert "Voice output muted" in out
