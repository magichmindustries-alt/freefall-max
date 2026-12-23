"""Dictation by voice: "start dictation", then everything said is typed where
the cursor is (no model, no "was that said to me?" check) until "stop
dictation" or "stop". "new line", "new paragraph" and "scratch that" are
keys. Each typed line still goes through the safety gate.

Offline: an in-process brain over a real WebSocket, a Windows client in
Drive mode that listens all the time (`hands_free`), transcripts sent as the
app's spoken text, and focus in Notepad's text area.
"""

from __future__ import annotations

import asyncio
import json
from io import BytesIO

import pytest
from PIL import Image

from brain_host import as_brain_host
from freefall import instant
from freefall.config import Config
from freefall.server import Hub
from freefall.server.session import HEADER, Session
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection


def jpeg():
    buf = BytesIO()
    Image.new("RGB", (128, 72), "white").save(buf, "JPEG")
    return buf.getvalue()


async def send(ws, kind, **data):
    await ws.send(json.dumps(dict(type=kind, data=data)))


def state(after_cmd="c_000000000000"):
    focus = dict(role="document", title="Text editor", after_cmd=after_cmd)
    return dict(held=[], frontmost_app="notepad", pointer=dict(x=60, y=30), ax_focus=focus)


async def dictate(said: list[str], status: list | None = None):
    """Speak each of `said` in turn; returns what happened, in order:
    ("ran", line), ("say", text), ("asked", summary), ("not_addressed", text)."""
    hub = Hub(
        Config(provider="openai:gpt-6-luna", decider="local", stt="fake:search", app_response_timeout_s=0.5),
        owner_token=APP_OWNER_TOKEN,
    )
    out = []
    with socket_dir() as tmp:
        async with ws_connection(hub.websocket, tmp + "/ws") as ws:
            await send(
                ws,
                "session.create",
                mode="drive",
                modes=["dry-run", "background", "drive"],
                drive_consent=True,
                platform="windows",
                capabilities=["hands_free"],
                **owner_fields(),
                displays=[dict(id=1, width_pt=128, height_pt=72, scale=1, origin=[0, 0])],
            )
            async with asyncio.timeout(3):
                while not hub.sessions:
                    await asyncio.sleep(0.01)
            s = next(iter(hub.sessions))
            await ws.send(HEADER.pack(1, 1.0, 1) + jpeg())
            await send(ws, "media.frame.meta", seq=1, display=1)
            await send(ws, "client.state", **state())
            await s.ring.wait_first()
            seq, last = 1, "c_000000000000"
            for words in said:
                await asyncio.sleep(0.05)
                await send(ws, "input.text.append", text=words, spoken=True)
                # Until this utterance has done all it will: the brain idle
                # again and nothing more arriving.
                quiet = 0
                async with asyncio.timeout(5):
                    while quiet < 4:
                        try:
                            event = json.loads(await asyncio.wait_for(ws.recv(), 0.05))
                        except TimeoutError:
                            quiet = quiet + 1 if not s.turn_busy() else 0
                            continue
                        quiet = 0
                        kind, data = event["type"], event["data"]
                        if status is not None and kind == "computer.label.updated":
                            status.append(("label", data["label"]))
                        elif status is not None and kind == "task.updated" and data.get("state") == "done":
                            status.append(("done", data.get("title")))
                        if kind == "task.updated" and data.get("title") and data.get("state") == "active":
                            # As the app (run.rs): heard, now the screen and its state.
                            seq += 1
                            await ws.send(HEADER.pack(1, 1.0 + seq, seq) + jpeg())
                            await send(ws, "media.frame.meta", seq=seq, display=1)
                            await send(ws, "client.state", **state(after_cmd=last))
                        elif kind == "computer.commands":
                            for c in data["cmds"]:
                                out.append(("ran", c["line"]))
                                result = dict(cmd_id=c["cmd_id"], at=2.0, ok=True, observed={"via": "sendinput"})
                                await send(ws, "computer.command.results", results=[result])
                                last = c["cmd_id"]
                                await send(ws, "client.state", **state(after_cmd=last))
                        elif kind == "agent.say" or kind == "say":
                            out.append(("say", data["text"]))
                        elif kind == "confirm.request":
                            out.append(("asked", data["summary"]))
                            await send(ws, "confirm.reply", confirm_id=data["confirm_id"], approved=False)
                        elif kind == "error" and data.get("code") == "not_addressed":
                            out.append(("not_addressed", words))
    return out


def run(monkeypatch, said, status=None):
    as_brain_host(monkeypatch, "windows")
    # The app reports focus with each frame, a second or more after the words
    # before it were typed (people take that long to say the next ones); a
    # report counts only that long after a line that may move focus.
    monkeypatch.setattr("freefall.server.dispatch.FOCUS_REPORT_LAG_S", 0.0)
    return asyncio.run(dictate(said, status))


def test_dictation_types_what_is_said_until_stop_dictation(monkeypatch):
    out = run(
        monkeypatch,
        [
            "Start dictation.",
            "Dear Sam, thanks for the notes.",
            "I think the second part works fine.",  # room-talk shaped: still typed
            "new paragraph",
            "See you Friday.",
            "scratch that",
            "Stop dictation.",
            "I think the second part works fine.",  # dictation off: room talk again
        ],
    )
    assert out == [
        ("say", Session.DICTATION_ON),
        ("ran", 'type "Dear Sam, thanks for the notes. "'),
        ("ran", 'type "I think the second part works fine. "'),
        ("ran", "press return"),
        ("ran", "press return"),
        ("ran", 'type "See you Friday. "'),
        # "scratch that" deletes just that sentence: an app's undo can take
        # back more (Windows 11 Notepad undoes all of it in one step).
        *[("ran", "press backspace")] * len("See you Friday. "),
        ("say", Session.DICTATION_OFF),
        ("not_addressed", "I think the second part works fine."),
    ]


def test_each_scratch_that_takes_back_one_more_and_then_undoes(monkeypatch):
    out = run(
        monkeypatch,
        ["Start dictation.", "One.", "new line", "Two.", "scratch that", "scratch that", "scratch that", "scratch that"],
    )
    ran = [line for kind, line in out if kind == "ran"]
    assert ran == [
        'type "One. "',
        "press return",
        'type "Two. "',
        *["press backspace"] * len("Two. "),
        "press backspace",  # the new line
        *["press backspace"] * len("One. "),
        "press control+z",  # nothing dictated is left to delete: the app's undo
    ]


def test_scratch_that_only_deletes_what_was_typed_since_dictation_began(monkeypatch):
    out = run(monkeypatch, ["Start dictation.", "Hello.", "Stop dictation.", "Start dictation.", "scratch that"])
    assert [line for kind, line in out if kind == "ran"] == ['type "Hello. "', "press control+z"]


@pytest.mark.parametrize(
    "said, last, lines",
    [
        ("scratch that", 5, ("press backspace",) * 5),
        ("Delete that.", 2, ("press backspace",) * 2),
        ("scratch that", 0, ("press control+z",)),
        ("scratch that", instant.MAX_SCRATCH_CHARS + 1, ("press control+z",)),
    ],
)
def test_scratch_that_deletes_the_last_utterance(said, last, lines):
    intent = instant.dictated(said, "windows", last=last)
    assert intent.lines == lines and intent.scratch


def test_what_each_dictated_utterance_typed_is_counted():
    assert instant.dictated("Hi there.").typed == len("Hi there. ")
    assert instant.dictated("new paragraph").typed == 2
    assert instant.dictated("backspace").typed == -1  # a deleted character cannot be typed back


def test_stop_ends_dictation_too(monkeypatch):
    out = run(monkeypatch, ["dictation on", "hello", "stop", "hello there"])
    assert out[:3] == [("say", Session.DICTATION_ON), ("ran", 'type "hello "'), ("say", Session.DICTATION_OFF)]
    assert ("ran", 'type "hello there "') not in out


@pytest.mark.parametrize(
    "text, on",
    [
        ("Start dictation.", True),
        ("please start dictating", True),
        ("dictation mode on", True),
        ("take dictation", True),
        ("Stop dictation!", False),
        ("dictation off", False),
        ("stop typing", False),
        ("open the dictation settings", None),
        ("start the timer", None),
    ],
)
def test_dictation_phrases(text, on):
    assert instant.dictation(text) is on


def test_long_dictation_is_typed_in_pieces_the_gate_accepts():
    intent = instant.dictated("word " * 900)
    assert len(intent.lines) == 3 and all(len(line) <= 2_010 for line in intent.lines)


def test_the_app_hears_each_spoken_control_end_and_sees_dictating(monkeypatch):
    """The always-listening app waits for a spoken request to start or end a
    task (run.rs): "start dictation", "stop dictation" and "stop" with
    nothing running end as finished tasks at once, and the idle status reads
    "Dictating" in between."""
    status = []
    run(monkeypatch, ["Start dictation.", "hello", "Stop dictation.", "stop"], status)
    done = [title for kind, title in status if kind == "done"]
    assert done == ["Start dictation.", "hello", "Stop dictation.", "stop"]
    # Each status comes before its task ends, while the app still reads events.
    assert status.index(("label", "Dictating")) < status.index(("done", "Start dictation."))
    on, off = status.index(("done", "Start dictation.")), status.index(("done", "Stop dictation."))
    idle = [label for kind, label in status[on:off] if kind == "label" and label in ("Listening", "Dictating")]
    assert idle == ["Dictating", "Listening"]  # after "hello" is typed; then "Stop dictation."
    assert status[off - 1] == ("label", "Listening")

