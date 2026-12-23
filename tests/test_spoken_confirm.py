"""A spoken "yes" or "no" answers the confirmation on screen.

Always listening has no keyboard: when the safety gate asks before a line
(here typed text while the focused element is unknown), saying "yes" / "go
ahead" runs it and "no" / "never mind" refuses it, at once instead of after
the countdown. A longer sentence is not an answer.

Offline: an in-process brain over a real WebSocket, a Windows client in
Drive mode with `hands_free`, transcripts sent as the app's spoken text.
"""

from __future__ import annotations

import asyncio
import json
from io import BytesIO

import pytest
from PIL import Image

from brain_host import as_brain_host
from freefall.audio.utterance import spoken_answer
from freefall.config import Config
from freefall.server import Hub
from freefall.server.session import HEADER
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection


def jpeg():
    buf = BytesIO()
    Image.new("RGB", (128, 72), "white").save(buf, "JPEG")
    return buf.getvalue()


async def send(ws, kind, **data):
    await ws.send(json.dumps(dict(type=kind, data=data)))


async def answer(said: str):
    """Ask to type with focus unknown, answer the confirmation by voice with
    `said`; returns (lines run, labels after the ask)."""
    hub = Hub(
        Config(provider="openai:gpt-6-luna", decider="local", stt="fake:search", app_response_timeout_s=0.5),
        owner_token=APP_OWNER_TOKEN,
    )
    ran, labels = [], []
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
            await s.ring.wait_first()
            await send(ws, "input.text.append", text="type hello world", spoken=True)
            asked, seq = False, 1
            async with asyncio.timeout(5):
                while True:
                    event = json.loads(await ws.recv())
                    kind, data = event["type"], event["data"]
                    if kind == "task.updated" and data.get("state") == "active" and seq == 1:
                        # As the app (run.rs): heard, now the screen.
                        seq += 1
                        await ws.send(HEADER.pack(1, 1.0 + seq, seq) + jpeg())
                        await send(ws, "media.frame.meta", seq=seq, display=1)
                    elif kind == "confirm.request" and not asked:
                        asked = True
                        await send(ws, "input.text.append", text=said, spoken=True)
                    elif kind == "computer.label.updated" and asked:
                        labels.append(data["label"])
                    elif kind == "computer.commands":
                        for c in data["cmds"]:
                            ran.append(c["line"])
                            result = dict(cmd_id=c["cmd_id"], at=2.0, ok=True, observed={"via": "sendinput"})
                            await send(ws, "computer.command.results", results=[result])
                    elif kind == "task.updated" and data.get("state") in ("done", "failed", "stopped", "cancelled"):
                        return ran, labels


def run(monkeypatch, said):
    as_brain_host(monkeypatch, "windows")
    return asyncio.run(answer(said))


@pytest.mark.parametrize("said", ["Yes.", "Okay, go ahead", "do it"])
def test_a_spoken_yes_runs_the_line_at_once(monkeypatch, said):
    ran, labels = run(monkeypatch, said)
    assert ran == ['type "hello world"']
    # The app drops its confirmation once the label leaves "Waiting for you".
    assert labels and labels[0] == "Working"


@pytest.mark.parametrize("said", ["No.", "never mind", "Cancel"])
def test_a_spoken_no_refuses_it(monkeypatch, said):
    ran, _ = run(monkeypatch, said)
    assert ran == []


@pytest.mark.parametrize(
    "text, want",
    [
        ("yes", True),
        ("Yeah.", True),
        ("go ahead please", True),
        ("no", False),
        ("Nope!", False),
        ("not now", False),
        ("yes, and then send it to Bob", None),
        ("I think so", None),
        ("know what I mean", None),
    ],
)
def test_spoken_answers(text, want):
    assert spoken_answer(text) is want
