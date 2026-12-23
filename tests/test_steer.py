"""Changing a task mid-way by voice: what is said while a planner task runs
is added to it ("actually, make it blue"). The model reads it on its next
turn instead of the speech being refused as busy; room talk does not steer,
and "stop" still stops.

Offline: an in-process brain over a real WebSocket, a stub planner, a
Windows client in Drive mode with `hands_free`.
"""

from __future__ import annotations

import asyncio
import json
from io import BytesIO

from PIL import Image

from brain_host import as_brain_host
from freefall.config import Config
from freefall.server import Hub
from freefall.server.session import HEADER
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection


def jpeg(color="white"):
    buf = BytesIO()
    Image.new("RGB", (128, 72), color).save(buf, "JPEG")
    return buf.getvalue()


async def send(ws, kind, **data):
    await ws.send(json.dumps(dict(type=kind, data=data)))


class Planner:
    """Turn 1 waits until `release` is set, then draws a box; turn 2 says done."""

    name = "fake:steer"
    timing = None

    def __init__(self):
        self.told: list[str] = []
        self.release = asyncio.Event()

    async def stream(self, messages, *args, **kwargs):
        self.told.append("\n".join(str(m.content) for m in messages))
        if len(self.told) == 1:
            await self.release.wait()
            yield 'box 10 10 40 20 "here"\n'
        else:
            yield 'done "drawn"\n'


async def steer(monkeypatch, said: list[str]):
    planner = Planner()
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **k: planner)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")  # never used: the stub plans
    hub = Hub(
        Config(provider="openai:gpt-6-luna", decider="local", stt="fake:search", app_response_timeout_s=0.3),
        owner_token=APP_OWNER_TOKEN,
    )
    events = []
    with socket_dir() as tmp:
        async with ws_connection(hub.websocket, tmp + "/ws") as ws:
            await send(
                ws,
                "session.create",
                mode="drive",
                modes=["dry-run", "background", "drive"],
                drive_consent=True,
                platform="windows",
                capabilities=["hands_free", "draw"],
                **owner_fields(),
                displays=[dict(id=1, width_pt=128, height_pt=72, scale=1, origin=[0, 0])],
            )
            async with asyncio.timeout(3):
                while not hub.sessions:
                    await asyncio.sleep(0.01)
            s = next(iter(hub.sessions))
            await ws.send(HEADER.pack(1, 1.0, 1) + jpeg())
            await send(ws, "media.frame.meta", seq=1, display=1)
            await s.ring.wait_first()
            await send(ws, "input.text.append", text="draw a box around the logo", spoken=True)
            seq = 1
            async with asyncio.timeout(5):
                # As the app (run.rs): no screen until the brain names the task it heard.
                while True:
                    event = json.loads(await ws.recv())
                    if event["type"] == "task.updated" and event["data"].get("state") == "active":
                        break
                seq += 1
                await ws.send(HEADER.pack(1, 1.0 + seq, seq) + jpeg("gray"))
                await send(ws, "media.frame.meta", seq=seq, display=1)
                while not planner.told:
                    await asyncio.sleep(0.01)
                for words in said:
                    await send(ws, "input.text.append", text=words, spoken=True)
                await asyncio.sleep(0.2)
                planner.release.set()
                while True:
                    event = json.loads(await ws.recv())
                    kind, data = event["type"], event["data"]
                    if kind == "say":
                        events.append(("say", data["text"]))
                    elif kind == "error":
                        events.append(("error", data.get("code")))
                    elif kind == "computer.commands":
                        for c in data["cmds"]:
                            result = dict(cmd_id=c["cmd_id"], at=2.0, ok=True, observed={"via": "overlay"})
                            await send(ws, "computer.command.results", results=[result])
                        seq += 1
                        await ws.send(HEADER.pack(1, 2.0 + seq, seq) + jpeg("gray" if seq % 2 else "white"))
                        await send(ws, "media.frame.meta", seq=seq, display=1)
                    elif kind == "task.updated" and data.get("state") in ("done", "failed", "stopped", "cancelled"):
                        events.append(("task", data["state"]))
                        return planner.told, events


def run(monkeypatch, said):
    as_brain_host(monkeypatch, "windows")
    return asyncio.run(steer(monkeypatch, said))


def test_what_is_said_during_a_task_changes_it(monkeypatch):
    told, events = run(monkeypatch, ["Actually, make it blue."])
    assert ("say", "Okay.") in events
    assert ("error", "not_addressed") not in events
    assert len(told) >= 2
    assert "Then the user said: Actually, make it blue." in told[1]
    assert 'The user just said: "Actually, make it blue."' in told[1]
    assert "make it blue" not in told[0]
    assert events[-1] == ("task", "done")


def test_room_talk_during_a_task_does_not_steer(monkeypatch):
    told, events = run(monkeypatch, ["I think the meeting went fine yesterday."])
    assert ("error", "not_addressed") in events
    assert all("the meeting" not in t for t in told)


class Scroller(Planner):
    """Never asked: "keep scrolling" needs no model."""

    name = "fake:scroller"

    async def stream(self, messages, *args, **kwargs):
        self.told.append("\n".join(str(m.content) for m in messages))
        yield 'done "Seen."\n'


def test_new_words_end_the_scrolling_at_once():
    from freefall.brain import sites

    assert sites.scrolls_on("Keep scrolling until I say stop.") and sites.scrolls_on("scroll slowly")
    assert not sites.scrolls_on("scroll down") and not sites.scrolls_on("open the second one")
    assert sites.at_a_new_pace("keep scrolling", "a bit slower please") == "keep scrolling slowly"
    assert sites.at_a_new_pace("keep scrolling up", "too slow") == "keep scrolling up faster"
    assert sites.at_a_new_pace("keep scrolling", "open the second one") == "open the second one"


def test_what_is_said_while_it_scrolls_is_a_new_task(monkeypatch):
    """Not a change to the scrolling, which would go on for a minute first."""
    as_brain_host(monkeypatch, "windows")
    asyncio.run(scrolls(monkeypatch))


async def scrolls(monkeypatch):
    planner = Scroller()
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **k: planner)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")  # never used
    hub = Hub(Config(provider="openai:gpt-6-luna", decider="local", stt="fake:search", app_response_timeout_s=0.3), owner_token=APP_OWNER_TOKEN)
    with socket_dir() as tmp:
        async with ws_connection(hub.websocket, tmp + "/ws") as ws:
            await send(
                ws, "session.create", mode="drive", modes=["dry-run", "background", "drive"], drive_consent=True, platform="windows",
                capabilities=["hands_free", "draw"], **owner_fields(), displays=[dict(id=1, width_pt=128, height_pt=72, scale=1, origin=[0, 0])],
            )  # fmt: skip
            async with asyncio.timeout(3):
                while not hub.sessions:
                    await asyncio.sleep(0.01)
            s = next(iter(hub.sessions))
            stopped, started = [], []
            monkeypatch.setattr(s, "stop", lambda notify=True: _note(stopped, notify))
            monkeypatch.setattr(s, "start", lambda text, **k: _note(started, text))
            s.job = asyncio.create_task(asyncio.sleep(30))
            s.planning = type("Going", (), {"task": "keep scrolling until i say stop"})()
            monkeypatch.setattr(s, "turn_busy", lambda: False)
            await s.listen(b"", transcript="Slower.")
            await s.listen(b"", transcript="Open YouTube.")
            assert stopped == [False, False]
            assert started == ["keep scrolling slowly", "Open YouTube."]
            s.job.cancel()
            s.planning = None


async def _note(kept: list, what) -> None:
    kept.append(what)
