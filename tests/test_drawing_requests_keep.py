"""Drawings the user asked for stay on the screen until "clear the drawings".

Local models often leave out `keep`, and a drawing without it fades in a
few seconds: "underline the title" would vanish before the user read it.
When the request asks for marks on the screen, the brain adds `keep` to the
drawing lines it sends; the box a model draws before a risky step in any
other task still fades. Offline: a stub planner over a real WebSocket.
"""

from __future__ import annotations

import asyncio
import json
from io import BytesIO

import pytest
from PIL import Image

from brain_host import as_brain_host
from freefall import draw
from freefall.config import Config
from freefall.server import Hub
from freefall.server.session import HEADER
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection


@pytest.mark.parametrize(
    "task, want",
    [
        ("underline the shopping list", True),
        ("Circle the total.", True),
        ("please draw an arrow to the clock", True),
        ("write call Dana in red at the top right of my screen", True),
        ("cross out the second line", True),
        ("write an email to Bob", False),
        ("click the Save button", False),
        ("open notepad", False),
    ],
)
def test_requests_for_marks_on_the_screen(task, want):
    assert draw.asks_to_draw(task) is want


class Planner:
    name = "fake:keep"
    timing = None

    def __init__(self, lines):
        self.lines, self.n = lines, 0

    async def stream(self, messages, *args, **kwargs):
        self.n += 1
        yield ("\n".join(self.lines) + "\n") if self.n == 1 else 'done "ok"\n'


def jpeg(color="white"):
    buf = BytesIO()
    Image.new("RGB", (128, 72), color).save(buf, "JPEG")
    return buf.getvalue()


async def send(ws, kind, **data):
    await ws.send(json.dumps(dict(type=kind, data=data)))


async def sent_lines(monkeypatch, task, lines):
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **k: Planner(lines))
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")  # never used: the stub plans
    hub = Hub(
        Config(provider="openai:gpt-6-luna", decider="local", stt="fake:search", app_response_timeout_s=0.3),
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
                capabilities=["draw"],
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
            await send(ws, "input.text.append", text=task)
            seq = 1
            async with asyncio.timeout(10):
                while True:
                    event = json.loads(await ws.recv())
                    kind, data = event["type"], event["data"]
                    if kind == "computer.commands":
                        for c in data["cmds"]:
                            out.append(c["line"])
                            result = dict(cmd_id=c["cmd_id"], at=2.0, ok=True, observed={"via": "overlay"})
                            await send(ws, "computer.command.results", results=[result])
                        seq += 1
                        await ws.send(HEADER.pack(1, 2.0 + seq, seq) + jpeg("gray" if seq % 2 else "white"))
                        await send(ws, "media.frame.meta", seq=seq, display=1)
                    elif kind == "task.updated" and data.get("state") in ("done", "stopped", "failed", "cancelled"):
                        return out


def run(monkeypatch, task, lines):
    as_brain_host(monkeypatch, "windows")
    return asyncio.run(sent_lines(monkeypatch, task, lines))


def test_a_drawing_the_user_asked_for_stays(monkeypatch):
    out = run(monkeypatch, "underline the title", ["line 10 20 60 20", 'text 70 10 "here" keep', "erase @x"])
    assert out[:3] == ["line 10 20 60 20 keep", 'text 70 10 "here" keep', "erase @x"]


def test_a_marker_before_a_step_in_another_task_still_fades(monkeypatch):
    out = run(monkeypatch, "click the Save button", ['box 10 10 30 20 "Save"'])
    assert out[0] == 'box 10 10 30 20 "Save"'
