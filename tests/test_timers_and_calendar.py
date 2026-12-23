"""Timers, reminders and calendar entries, off this computer's own clock."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest

from freefall.brain import plans, when
from freefall.config import Config
from freefall.server import session as session_mod
from freefall.server.reminders import Reminders
from freefall.server.session import Session

NOW = datetime(2026, 12, 22, 15, 0)  # a Tuesday


@pytest.mark.parametrize(
    "said, due, what",
    [
        ("set a timer for ten minutes", "Tue 15:10:00", ""),
        ("Set a 5 minute timer.", "Tue 15:05:00", ""),
        ("start a timer for an hour and a half", "Tue 16:30:00", ""),
        ("give me a five minute timer for the pasta", "Tue 15:05:00", "pasta"),
        ("tell me when ten minutes are up", "Tue 15:10:00", ""),
        ("set an alarm for six thirty tomorrow morning", "Wed 06:30:00", ""),
        ("wake me up at seven", "Wed 07:00:00", ""),
        ("wake me up in twenty minutes", "Tue 15:20:00", ""),
        ("remind me to call grandma at six", "Tue 18:00:00", "call grandma"),
        ("Remind me at six to call my grandma, please.", "Tue 18:00:00", "call your grandma"),
        ("remind me in ten minutes to check the oven", "Tue 15:10:00", "check the oven"),
        ("remind me to leave in an hour", "Tue 16:00:00", "leave"),
        ("remind me on Friday at three to buy milk", "Fri 15:00:00", "buy milk"),
        ("don't let me forget to feed the cat at eight tonight", "Tue 20:00:00", "feed the cat"),
    ],
)
def test_a_time_to_ring(said, due, what):
    r = when.reminder(said, NOW)
    assert r is not None and (r.due.strftime("%a %H:%M:%S"), r.what) == (due, what)


@pytest.mark.parametrize("said", ["Alexa, set a timer for ten minutes", "set a timer", "remind me what a metronome is", "remind me to call grandma", "she reminded me at six", "wake me up when it's over", "the timer went off"])
def test_no_time_no_ring(said):
    assert when.reminder(said, NOW) is None


def test_what_is_missing_is_asked_for():
    assert when.when_then("set a timer").startswith("For how long?")
    assert "remind me to call grandma at six" in when.when_then("remind me to call grandma")
    assert when.when_then("set the table") == ""


@pytest.mark.parametrize(
    "said, words, dates",
    [
        ("put soccer practice on my calendar for tomorrow at five", "Soccer practice, tomorrow at 5:00 PM", "20261223T170000/20261223T180000"),
        ("add dentist on friday at three to my calendar", "Dentist, on Friday, December 25 at 3:00 PM", "20261225T150000/20261225T160000"),
        ("add dinner with dana on thursday at seven to my calendar", "Dinner with dana, on Thursday, December 24 at 7:00 PM", "20261224T190000/20261224T200000"),
        ("put mom's birthday on my calendar on january third", "Mom's birthday, on Sunday, January 3", "20270103/20270104"),
        ("put on my calendar that i have piano on wednesday from four to five", "Piano, tomorrow at 4:00 PM", "20261223T160000/20261223T170000"),
        ("schedule a meeting with dana on monday at ten", "Meeting with dana, on Monday, December 28 at 10:00 AM", "20261228T100000/20261228T110000"),
    ],
)
def test_an_entry_for_the_calendar(said, words, dates):
    e = when.event(said, NOW)
    assert e.in_words(NOW) == words and e.address().endswith("&dates=" + dates)


def test_what_is_no_entry():
    assert when.event("add it to my calendar", NOW) == when.Event()  # what is in front of them
    assert when.event("put the library book on my calendar", NOW) == when.Event(about="library book")
    for said in ("put the calendar on the left", "schedule a call", "make a dinner reservation", "add milk to my list"):
        assert when.event(said, NOW) is None


def test_the_entry_is_filled_in_and_saved():
    said = "add lunch with dana and tom on friday at one to my calendar"
    assert plans.parts(said) == [said]
    s = plans.Screen(app="chrome", title="YouTube - Google Chrome")
    first = plans.lines(said, s).split("\n")
    assert first[0] == "press ctrl+t" and "text=Lunch+with+dana+and+tom&dates=" in first[1] and first[2:] == ["press return", "look"]
    s.ran, s.title = [f"{line} (ok)" for line in first[:3]], "Loading"
    assert plans.lines(said, s) == plans.WAIT
    s.title, s.rows = "Google Calendar - Event details - Google Chrome", [("button", "Save", 900, 160), ("field", "Title", 400, 160)]
    assert plans.lines(said, s).startswith('click 900 160 "Save"\ndone "In your calendar: Lunch with dana and tom')
    s.title, s.rows = "Sign in - Google Accounts - Google Chrome", []
    assert plans.lines(said, s).startswith('say "Google wants you to sign in first')


def _said(tmp_path, *texts, capabilities=("hands_free", "say.later"), voice=None):
    """What a session answers to `texts`, and what it starts."""
    events, started = [], []

    async def run():
        s = Session(Config(provider="fake:done", data_dir=str(tmp_path)))
        s.capabilities = set(capabilities)
        if voice is not None:
            s.voice = voice

        async def emit(kind, **data):
            events.append((kind, data))

        s.emit = emit
        await s.ring_again()
        for text in texts:
            left, _ = await s.keep_the_time(text)
            if left:
                started.append(left)
        await s.close()

    asyncio.run(run())
    return events, started


def test_the_app_rings_and_no_model_is_asked(tmp_path):
    events, started = _said(tmp_path, "set a timer for ten minutes", "how long is left on the timer", "cancel the timer")
    kinds = [k for k, _ in events]
    assert kinds == ["say.later", "say", "say", "say.later", "say"] and not started
    later = events[0][1]
    assert later["text"] == "Time's up. 10 minutes are over." and 599_000 <= later["after_ms"] <= 600_000
    assert events[2][1]["text"].startswith("10 minutes left on the timer")
    assert events[3][1] == {"id": later["id"]} and events[4][1]["text"] == "The timer is off."


def test_the_rest_of_the_request_goes_on(tmp_path):
    events, started = _said(tmp_path, "set a timer for ten minutes and search youtube for lofi music")
    assert started == ["search youtube for lofi music"] and events[0][0] == "say.later"


def test_other_words_are_left_alone(tmp_path):
    for said in ("search youtube for lofi music", "delete the email about the reminder", "stop the video"):
        assert _said(tmp_path, said) == ([], [said])


def test_a_restart_does_not_lose_them(tmp_path):
    voice = {}
    first, _ = _said(tmp_path, "remind me in ten minutes to check the oven", voice=voice)
    again, _ = _said(tmp_path, voice={})
    assert [(k, d["id"], d["text"]) for k, d in again] == [("say.later", first[0][1]["id"], "Reminder: check the oven.")]
    assert _said(tmp_path, voice=voice) == ([], [])  # the same brain has told the app already


def test_one_that_was_missed_is_said_late(tmp_path):
    kept = Reminders(tmp_path / "reminders.json")
    kept.add(when.Reminder("reminder", datetime.now() + timedelta(milliseconds=1), "call grandma"), datetime.now())
    import time

    time.sleep(0.01)
    events, _ = _said(tmp_path)
    assert [k for k, _ in events] == ["say"] and events[0][1]["text"].endswith("call grandma.")
    assert _said(tmp_path, voice={}) == ([], [])


def test_one_that_rings_now_is_turned_off(tmp_path):
    kept, now = Reminders(tmp_path / "reminders.json"), datetime.now()
    kept.add(when.Reminder("alarm", now + timedelta(hours=3)), now)
    key = kept.add(when.Reminder("reminder", now + timedelta(milliseconds=1), "call grandma"), now)
    import time

    time.sleep(0.01)
    events, _ = _said(tmp_path, "turn off the alarm", "remind me again in ten minutes", voice={"reminders": kept, "rung": True})
    assert events[0] == ("say.later", {"id": key}) and len(kept.set) == 2  # not the one in three hours
    assert events[1][1]["text"] == "The alarm is off."


def test_again_is_what_it_was(tmp_path):
    kept, now = Reminders(tmp_path / "reminders.json"), datetime.now()
    kept.rang = ("a", when.Reminder("reminder", now, "call grandma"))
    events, _ = _said(tmp_path, "remind me again in ten minutes", voice={"reminders": kept, "rung": True})
    assert events[0][1]["text"] == "Reminder: call grandma."


def test_an_app_that_cannot_ring_is_not_asked_to(monkeypatch, tmp_path):
    s = Session(Config(provider="fake:done", data_dir=str(tmp_path)))
    s.capabilities = {"hands_free"}
    assert not s.rings
    asyncio.run(s.close())


def test_it_is_for_freefall(tmp_path, monkeypatch):
    async def hears(text):
        s = Session(Config(provider="fake:done", data_dir=str(tmp_path)))
        s.capabilities = {"hands_free", "say.later"}
        try:
            return await s.addressed(text)
        finally:
            await s.close()

    assert asyncio.run(hears("set a timer for ten minutes"))
    assert asyncio.run(hears("remind me to call grandma at six"))
    assert session_mod.reminders is not None
