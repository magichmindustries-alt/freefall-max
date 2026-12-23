"""An always-listening app: it answers to its name, does not cut people off,
starts a short command in the pause after it, and knows its own voice."""

import asyncio
import json

import pytest
from test_ptt_overlay_fits import VOICED, _Says

from freefall.audio import attention
from freefall.config import Config
from freefall.decide.local import LocalDecider
from freefall.server import session as session_mod
from freefall.server.session import HANGING_PAUSE_MS, Session


class _Early:
    """An early transcript that is ready."""

    def __init__(self, text):
        self.text = text

    def ready(self):
        return self.text

    def cancel(self):
        pass


def _session(monkeypatch, act, *, capabilities=("hands_free", "speech.pause")):
    """Run `act(session)`; returns the tasks started and the events sent."""
    monkeypatch.setattr(session_mod, "get_decider", lambda spec, cfg: LocalDecider())
    said, events = [], []

    async def run():
        s = Session(Config(stt="openai:gpt-4o-mini-transcribe", provider="fake:done"))
        s.capabilities = set(capabilities)

        async def emit(kind, **data):
            events.append((kind, data))

        async def start(text, user=False):
            said.append(text)

        s.emit, s.start = emit, start
        await act(s)
        for _ in range(3):
            await asyncio.sleep(0)
        if s.transcription:
            await s.transcription
        await s.close()

    asyncio.run(run())
    return said, events


def test_its_name_is_answered_and_what_comes_next_is_for_it(monkeypatch):
    async def act(s):
        await s.listen(b"", transcript="Freefall?")
        await s.listen(b"", transcript="the blue one on the left")

    said, events = _session(monkeypatch, act)
    assert events == [("error", {"code": "called", "message": attention.LISTENING})]
    assert said == ["the blue one on the left"]


def test_a_request_with_its_name_starts_without_it(monkeypatch):
    async def act(s):
        await s.listen(b"", transcript="Hey Freefall, the blue one on the left.")

    said, events = _session(monkeypatch, act)
    assert said == ["The blue one on the left."] and not events


def test_a_sentence_that_hangs_asks_for_more_time_in_each_pause(monkeypatch):
    async def act(s):
        for text in ("Search for", "Search for", None, "Search for"):
            s.early = _Early(text)
            s.watch_pause()
            await asyncio.sleep(0)

    said, events = _session(monkeypatch, act)
    assert events == [("speech.pause", {"wait_ms": HANGING_PAUSE_MS})] * 2 and not said


def test_a_short_whole_command_starts_before_the_utterance_ends(monkeypatch):
    async def act(s):
        s.audio.extend(VOICED)
        s.early = _Early("Mute it.")
        s.watch_pause()
        assert s.early is None and s.ended_early and not s.audio

    said, events = _session(monkeypatch, act)
    assert said == ["Mute it."] and not events


@pytest.mark.parametrize("text", ["Click the channel", "Open notepad and write hello", None])
def test_anything_else_waits_for_the_end(monkeypatch, text):
    async def act(s):
        s.early = _Early(text)
        s.watch_pause()

    assert _session(monkeypatch, act) == ([], [])


def test_an_app_that_cannot_wait_is_not_asked_to(monkeypatch):
    async def act(s):
        s.early = _Early("Search for")
        s.watch_pause()

    assert _session(monkeypatch, act, capabilities=("hands_free",)) == ([], [])


def test_words_after_a_command_in_the_same_breath_are_for_it_too(monkeypatch):
    async def act(s):
        await s.listen(b"", transcript="the red one", same_breath=True)

    assert _session(monkeypatch, act)[0] == ["the red one"]


def test_its_own_voice_starts_nothing_and_a_user_who_says_the_same_does(monkeypatch):
    reply = "Do you want me to open the first video?"

    async def act(s):
        s.voice["spoken"] = [(session_mod.time.monotonic(), reply)]
        s.over_voice = True  # recorded while it was read aloud
        await s.listen(b"", transcript="want me to open the first video")
        s.over_voice = False
        await s.listen(b"", transcript="open the first video")

    said, events = _session(monkeypatch, act)
    assert said == ["open the first video"]
    assert [e[1]["code"] for e in events] == ["not_addressed"]


def test_the_end_of_speech_says_whether_a_reply_was_read_meanwhile(monkeypatch):
    monkeypatch.setattr(session_mod, "make_stt", lambda spec, cfg: _Says("open the first video"))

    async def act(s):
        for over in (True, False):
            s.audio.extend(VOICED)
            data = {"over_voice": True} if over else {}
            await s.receive(json.dumps({"type": "input.audio.end", "data": data}))
            assert s.over_voice is over
            await s.transcription

    said, _ = _session(monkeypatch, act)
    assert said == ["open the first video"] * 2


def test_the_front_windows_list_is_read_with_care(monkeypatch):
    rows = [
        {"role": "button", "name": 'Say "hi"', "x": 10, "y": 20},
        {"role": "link", "name": "   ", "x": 1, "y": 2},
        {"role": "link", "name": "No place", "x": "1", "y": 2},
        "not a row",
    ]
    got = []

    async def act(s):
        async def request(key, kind, timeout, **data):
            assert kind == "ax.query" and data["seen"] is True
            return {"seen": rows}

        s.request = request
        got.append(await s.seen())
        s.capabilities.discard("ax.seen")
        got.append(await s.seen())

    _session(monkeypatch, act, capabilities=("hands_free", "ax.seen"))
    assert got == [[("button", "Say 'hi'", 10, 20)], []]


def test_every_utterance_is_answered_once_after_the_task_it_starts(monkeypatch):
    monkeypatch.setattr(session_mod, "make_stt", lambda spec, cfg: _Says("the red one"))

    async def act(s):
        s.audio.extend(VOICED)
        await s.receive(json.dumps({"type": "input.audio.end", "data": {}}))
        await s.receive(json.dumps({"type": "input.audio.end", "data": {}}))  # nothing in it
        await s.transcription
        for _ in range(5):
            await asyncio.sleep(0)

    said, events = _session(monkeypatch, act, capabilities=("hands_free", "speech.pause", "speech.done"))
    assert [k for k, _ in events].count("speech.done") == 2
    assert events[-1][0] == "speech.done"
    # A client that does not know it is not sent it.
    assert "speech.done" not in [k for k, _ in _session(monkeypatch, act)[1]]


def test_what_is_said_while_a_short_command_runs_is_done_next(monkeypatch):
    async def act(s):
        s.job = asyncio.ensure_future(asyncio.sleep(0.06))
        await s.listen(b"", transcript="Scroll down")
        assert s._next_up is not None and not s._next_up.done()
        await s._next_up

    said, events = _session(monkeypatch, act)
    assert said == ["Scroll down"] and not events


def test_room_talk_neither_answers_a_question_nor_calls_a_task_off(monkeypatch):
    async def act(s):
        s.stopped_it = 0

        async def stop(notify=True):
            s.stopped_it += 1

        s.stop = stop
        await s.listen(b"", transcript="Did you see my keys? Oh, never mind.")
        assert s.stopped_it == 0
        await s.listen(b"", transcript="Search for dogs. Actually, never mind.")
        assert s.stopped_it == 1
        s.resolve = lambda cid, ok: answers.append(ok)
        s.confirming = "c1"
        s.voice["spoken"] = [(session_mod.time.monotonic(), "Okay.")]
        s.over_voice = True
        await s.listen(b"", transcript="Okay.")  # its own voice
        s.over_voice = False
        await s.listen(b"", transcript="Yes.")
        s.confirming = None

    answers = []
    _session(monkeypatch, act)
    assert answers == [True]


def test_close_the_tab_may_go_on(monkeypatch):
    async def act(s):
        s.early = _Early("Close the tab")
        s.audio.extend(VOICED)
        s.watch_pause(960)
        assert s.transcription is None, "close the tab ... with the recipe"
        for _ in range(session_mod.SOON_BYTES // 960):
            s.watch_pause(960)
        assert s.ended_early

    assert _session(monkeypatch, act)[0] == ["Close the tab"]
