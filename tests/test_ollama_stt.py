"""Speech-to-text by a model in Ollama that hears audio (`ollama:lfm3-omni:2b`).

Ollama answers OpenAI's /v1/audio/transcriptions for such a model, so the
brain uses the same loopback-only client as whisper-local: the audio never
leaves the computer. Runs against the fake loopback server of
test_voice_local, with everything but loopback blocked.
"""

import asyncio

import pytest
from test_voice_local import FakeWhisper, offline  # noqa: F401 (fixture)

from freefall.audio.local_speech import LocalSpeechError
from freefall.audio.stt import LocalURLError, OllamaTranscription, make_stt, ollama_stt_url, voice_stays_local
from freefall.cli import serve_notes
from freefall.config import Config
from freefall.safety.egress import stt_is_local

PCM = b"\x00\x10" * 24000  # one second at 24 kHz


@pytest.fixture
def ollama(monkeypatch):
    fake = FakeWhisper(text="Open Notepad and type a haiku.")
    monkeypatch.setenv("FREEFALL_OLLAMA_BASE_URL", fake.url)
    yield fake
    fake.close()


def test_ollama_hears_the_audio_on_this_computer(ollama, offline):  # noqa: F811
    cfg = Config(stt="ollama:lfm3-omni:2b")
    stt = make_stt(cfg.stt, cfg)
    assert isinstance(stt, OllamaTranscription)
    assert asyncio.run(stt.transcribe(PCM, 24000)) == "Open Notepad and type a haiku."
    (post,) = ollama.posts()
    assert post["path"] == "/v1/audio/transcriptions"
    assert post["fields"]["model"] == "lfm3-omni:2b"
    assert post["audio"]["rate"] == 16000 and abs(post["audio"]["seconds"] - 1.0) < 0.01
    assert post["auth"] is None, "no key goes to Ollama"
    assert voice_stays_local(cfg) and stt_is_local(cfg.stt, cfg)
    assert any("audio stays on this computer" in n for n in serve_notes(cfg))


def test_the_ollama_default_url_is_loopback_by_address(monkeypatch):
    monkeypatch.delenv("FREEFALL_OLLAMA_BASE_URL", raising=False)
    assert ollama_stt_url(Config()) == "http://127.0.0.1:11434/v1"
    monkeypatch.setenv("FREEFALL_OLLAMA_BASE_URL", "http://localhost:11500/v1")
    assert ollama_stt_url(Config()) == "http://127.0.0.1:11500/v1"


def test_a_remote_ollama_never_gets_the_voice(monkeypatch):
    monkeypatch.setenv("FREEFALL_OLLAMA_BASE_URL", "http://10.0.0.5:11434/v1")
    with pytest.raises(LocalURLError):
        make_stt("ollama:lfm3-omni:2b", Config())
    with pytest.raises(ValueError, match="needs a model"):
        make_stt("ollama", Config())


def test_no_ollama_says_so_in_plain_words(monkeypatch, offline):  # noqa: F811
    monkeypatch.setenv("FREEFALL_OLLAMA_BASE_URL", "http://127.0.0.1:9/v1")
    stt = make_stt("ollama:lfm3-omni:2b", Config())
    with pytest.raises(LocalSpeechError) as e:
        asyncio.run(stt.transcribe(PCM, 24000))
    assert str(e.value) == "No local Ollama. See Settings."
    assert "Start Ollama" in e.value.detail
