"""An always-listening app sends the screen only once the brain names the
task it heard (clients/windows-gui run.rs: no frame until a task.updated
with a title, then one capture). A spoken request must

- name its task before it needs a frame: the first instant command after
  launch ran nothing and failed after 5 s ("No screen frame yet");
- act on the frame captured after the request, not on the last task's
  frame left in the ring: a scroll or click aimed at an old screen.

Offline: an in-process brain over a real WebSocket, a fake app that
captures as run.rs does, a stub planner.
"""

from __future__ import annotations

import asyncio
import json
import time
from io import BytesIO

import pytest
from PIL import Image

from brain_host import as_brain_host
from freefall.config import Config
from freefall.server import Hub
from freefall.server.session import HEADER
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection


def jpeg(color):
    buf = BytesIO()
    Image.new("RGB", (128, 72), color).save(buf, "JPEG")
    return buf.getvalue()


async def send(ws, kind, **data):
    await ws.send(json.dumps(dict(type=kind, data=data)))


class Planner:
    name = "fake:first-frame"
    timing = None

    def __init__(self):
        self.turns = 0

    async def stream(self, messages, *args, **kwargs):
        self.turns += 1
        yield 'box 10 10 40 20 "here"\n' if self.turns == 1 else 'done "drawn"\n'


async def heard(monkeypatch, said, old_frame):
    """Returns (frame_seq of the first command, seconds to it, errors)."""
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **k: Planner())
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")  # never used: the stub plans
    hub = Hub(
        Config(provider="openai:gpt-6-luna", decider="local", stt="fake:search", app_response_timeout_s=0.3),
        owner_token=APP_OWNER_TOKEN,
    )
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
            seq = 0
            if old_frame:
                seq += 1  # the last task's screen
                await ws.send(HEADER.pack(1, 1.0, seq) + jpeg("red"))
                await send(ws, "media.frame.meta", seq=seq, display=1)
                await s.ring.wait_first()
            t0 = time.perf_counter()
            await send(ws, "input.text.append", text=said, spoken=True)
            capturing, first, errors = False, None, []
            async with asyncio.timeout(8):
                while True:
                    event = json.loads(await ws.recv())
                    kind, data = event["type"], event["data"]
                    if kind == "task.updated":
                        if not capturing and data.get("title") and data.get("state") not in ("done", "stopped"):
                            capturing = True  # run.rs: heard, now the screen
                        if data.get("state") in ("done", "stopped", "failed", "cancelled"):
                            return first, errors
                    elif kind == "computer.commands":
                        for c in data["cmds"]:
                            if first is None:
                                first = (c.get("frame_seq"), time.perf_counter() - t0)
                            result = dict(cmd_id=c["cmd_id"], at=9.0, ok=True, observed={"via": "sendinput"})
                            await send(ws, "computer.command.results", results=[result])
                    elif kind == "error":
                        errors.append(data.get("message"))
                    if capturing:
                        # The app keeps capturing while the task runs.
                        seq += 1
                        await ws.send(HEADER.pack(1, 2.0 + seq, seq) + jpeg("blue" if seq % 2 else "white"))
                        await send(ws, "media.frame.meta", seq=seq, display=1)


def run(monkeypatch, said, old_frame):
    as_brain_host(monkeypatch, "windows")
    return asyncio.run(heard(monkeypatch, said, old_frame))


@pytest.mark.parametrize("old_frame", [False, True], ids=["first-after-launch", "after-a-task"])
def test_a_spoken_instant_command_runs_on_the_screen_captured_after_it(monkeypatch, old_frame):
    first, errors = run(monkeypatch, "copy", old_frame)
    assert errors == []
    assert first is not None, "nothing ran"
    frame_seq, seconds = first
    assert frame_seq == (2 if old_frame else 1)
    assert seconds < 2.0


def test_a_spoken_task_plans_on_the_screen_captured_after_it(monkeypatch):
    first, errors = run(monkeypatch, "draw a box around the logo", True)
    assert first is not None, f"nothing ran: {errors}"
    assert first[0] >= 2  # never the last task's frame 1
