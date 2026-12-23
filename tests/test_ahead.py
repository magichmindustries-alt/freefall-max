"""Thinking while the user finishes (brain/ahead.py): the model is asked in
the quiet after the last word, and nothing it says runs before the end."""

from __future__ import annotations

import asyncio

import pytest

from freefall.config import Config
from freefall.brain.ahead import Ahead, AheadProvider
from freefall.providers.base import Message
from freefall.server import session as session_mod
from freefall.server.session import Session
from test_live_screen_and_email_only import Planner
from test_steps_end_to_end import Desk, ask


class Slow:
    """A model that writes one line every 10 ms, and how often it was asked."""

    name = "slow"

    def __init__(self, *lines):
        self.lines, self.asked, self.stopped = lines, 0, 0

    async def stream(self, messages, images=None, max_tokens=0, **_):
        self.asked += 1
        try:
            for line in self.lines:
                await asyncio.sleep(0.01)
                yield line + "\n"
        except (asyncio.CancelledError, GeneratorExit):
            self.stopped += 1
            raise


def asks(text):
    return [Message("system", "rules"), Message("user", text)]


async def read(provider, text):
    return "".join([chunk async for chunk in provider.stream(asks(text), images=[], max_tokens=9)])


def test_the_early_reply_is_used_once_and_only_for_the_same_question():
    async def go():
        early, now = Slow("a", "b", "c"), Slow("x")
        provider = AheadProvider(now, Ahead(early, asks("one"), [], 9))
        await asyncio.sleep(0.015)  # half of it is there
        assert await read(provider, "one") == "a\nb\nc\n" and early.asked == 1 and now.asked == 0
        early2, now = Slow("a"), Slow("x")
        provider = AheadProvider(now, Ahead(early2, asks("one"), [], 9))
        assert await read(provider, "two") == "x\n", "the screen reads otherwise: asked anew"
        assert await read(provider, "two") == "x\n" and now.asked == 2

    asyncio.run(go())


def test_a_dropped_question_frees_the_model():
    async def go():
        slow = Slow(*"abcdefgh")
        ahead = Ahead(slow, asks("one"), [], 9)
        await asyncio.sleep(0.03)
        await ahead.drop()
        assert slow.stopped == 1

    asyncio.run(go())


def test_a_reply_that_failed_is_not_used():
    class Broken(Slow):
        async def stream(self, *a, **k):
            raise RuntimeError("no")
            yield

    async def go():
        now = Slow("x")
        provider = AheadProvider(now, Ahead(Broken(), asks("one"), [], 9))
        await asyncio.sleep(0.01)
        assert await read(provider, "one") == "x\n"

    asyncio.run(go())


def ahead_first(monkeypatch, said, wait=0.6):
    """Every spoken request is thought about early, as `said` was heard, and
    `ran` tells what had run by the time the utterance was over."""
    listen, seen = Session.listen, []

    async def later(self, pcm, early=None, transcript=None, same_breath=False):
        self._think_ahead(said)
        await asyncio.sleep(wait)
        seen.append(self.serial)
        await listen(self, pcm, early, transcript, same_breath)

    monkeypatch.setattr(Session, "listen", later)
    monkeypatch.setattr(session_mod.egress, "is_local", lambda *a, **k: True)
    return seen


@pytest.mark.parametrize("early, asked", [("show me what they are saying", 1), ("click the thing by the", 2)])
def test_the_model_is_asked_once_when_they_said_just_that(monkeypatch, early, asked):
    seen = ahead_first(monkeypatch, early)
    planner = Planner(*['click 900 650 "Subtitles/closed captions (c)"\ndone "ok"\n'] * 3)
    ran, _ = ask(monkeypatch, planner, "show me what they are saying", Desk("chrome", "A video - YouTube - Google Chrome"))
    assert seen == [0], "nothing ran before they were done"
    assert [r for r in ran if r.startswith("click")] == ["click 900 650 left"]
    assert len([a for a in planner.asked if "Task:" in a]) == asked


def test_what_was_not_for_it_is_not_thought_about(monkeypatch):
    async def no(self, text, before):
        return False

    ahead_first(monkeypatch, "I think it rained all day yesterday", wait=0.2)
    monkeypatch.setattr(Session, "model_hears_a_request", no)
    planner = Planner('done "ok"\n')
    _, said = ask(monkeypatch, planner, "I think it rained all day yesterday", Desk("chrome", "A video - Google Chrome"))
    assert said == ["not_addressed"] and planner.asked == []


def test_a_command_that_needs_no_model_knows_what_was_asked(monkeypatch):
    """"Close this tab" ran as an instant command, with no planner to ask
    what the request was, and was refused as closing something unasked."""
    monkeypatch.setattr(session_mod.egress, "is_local", lambda *a, **k: True)
    ran, said = ask(monkeypatch, Planner(), "close this tab", Desk("chrome", "A video - YouTube - Google Chrome"))
    assert any("w" in line and "press" in line for line in ran), (ran, said)


def wants(monkeypatch, provider, decider="local", capabilities=("hands_free", "screen.early")):
    """What a session asks its app for, to tell whether words were for it."""
    sent = []

    async def go():
        s = Session(Config(stt="fake:x", provider=provider, decider=decider))
        s.capabilities = set(capabilities)

        async def emit(kind, **data):
            sent.append(kind)

        async def hears(self, text, before):
            return False

        s.emit = emit
        monkeypatch.setattr(Session, "model_hears_a_request", hears)
        monkeypatch.setattr(session_mod, "EARLY_SCREEN_S", 0.01)
        await s.addressed("what does Dana want")
        await s.close()

    asyncio.run(go())
    return sent.count("screen.want")


def test_the_screen_is_looked_at_early_only_when_nothing_leaves_this_computer(monkeypatch):
    assert wants(monkeypatch, "ollama:qwen") == 1
    assert wants(monkeypatch, "anthropic:claude-opus-5-5") == 0
    assert wants(monkeypatch, "ollama:qwen", capabilities=("hands_free",)) == 0
