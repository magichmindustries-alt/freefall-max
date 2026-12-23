"""Return in a Windows editor's document runs without asking; in a chat box
it still asks.

The Windows client now reports, with each frame, the app in front (named by
its executable, read from the process) and the element with keyboard focus.
"hit enter" by voice in Notepad's text area starts a new line, as in a Mac
document app; the same Return in a browser's message box, with focus
unknown, or with a focus report older than the last command, asks.

Offline: an in-process brain over a real WebSocket, Drive mode, the instant
path (no model, no key), and every confirmation refused.
"""

from __future__ import annotations

import asyncio
import json
from io import BytesIO

import pytest
from PIL import Image

from brain_host import as_brain_host
from freefall.config import Config
from freefall.server import Hub
from freefall.server.session import HEADER
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection

NOTEPAD = {"role": "document", "title": "Text editor"}


def jpeg():
    buf = BytesIO()
    Image.new("RGB", (128, 72), "white").save(buf, "JPEG")
    return buf.getvalue()


async def send(ws, kind, **data):
    await ws.send(json.dumps(dict(type=kind, data=data)))


async def say(monkeypatch, said, *, app, focus, after_cmd="c_000000000000", platform="windows"):
    """Speak `said` with this client.state; returns (lines run, confirmations asked)."""
    as_brain_host(monkeypatch, platform)
    hub = Hub(
        Config(provider="openai:gpt-6-luna", decider="local", stt="fake:search", app_response_timeout_s=0.5),
        owner_token=APP_OWNER_TOKEN,
    )
    ran, asked = [], []
    with socket_dir() as tmp:
        async with ws_connection(hub.websocket, tmp + "/ws") as ws:
            await send(
                ws,
                "session.create",
                mode="drive",
                modes=["dry-run", "background", "drive"],
                drive_consent=True,
                platform=platform,
                **owner_fields(),
                displays=[dict(id=1, width_pt=128, height_pt=72, scale=1, origin=[0, 0])],
            )
            async with asyncio.timeout(3):
                while not hub.sessions:
                    await asyncio.sleep(0.01)
            s = next(iter(hub.sessions))
            await ws.send(HEADER.pack(1, 1.0, 1) + jpeg())
            await send(ws, "media.frame.meta", seq=1, display=1)
            state = dict(held=[], frontmost_app=app, pointer=dict(x=60, y=30))
            if focus is not None:
                state["ax_focus"] = dict(focus, after_cmd=after_cmd)
            await send(ws, "client.state", **state)
            await s.ring.wait_first()
            await asyncio.sleep(0.05)
            await send(ws, "input.text.append", text=said)
            async with asyncio.timeout(5):
                while True:
                    event = json.loads(await ws.recv())
                    kind, data = event["type"], event["data"]
                    if kind == "computer.commands":
                        for c in data["cmds"]:
                            ran.append(c["line"])
                            result = dict(cmd_id=c["cmd_id"], at=2.0, ok=True, observed={"via": "sendinput"})
                            await send(ws, "computer.command.results", results=[result])
                    elif kind == "confirm.request":
                        asked.append(data["summary"])
                        await send(ws, "confirm.reply", confirm_id=data["confirm_id"], approved=False)
                    elif kind == "task.updated" and data.get("state") in ("done", "failed", "stopped", "cancelled"):
                        return ran, asked


def run(monkeypatch, said, **kw):
    return asyncio.run(say(monkeypatch, said, **kw))


@pytest.mark.parametrize("app", ["notepad", "Notepad.exe", "WINWORD"])
def test_return_in_a_windows_editor_document_runs_at_once(monkeypatch, app):
    ran, asked = run(monkeypatch, "hit enter", app=app, focus=NOTEPAD)
    assert (ran, asked) == (["press return"], [])


@pytest.mark.parametrize(
    "app, focus",
    [
        ("chrome", {"role": "document", "title": "Message"}),  # a browser: Return may send
        ("notepad", {"role": "document", "title": "Chat with Copilot"}),  # reads like a chat
        ("notepad", None),  # focus unknown
        ("code", {"role": "document", "title": "Copilot chat input"}),  # a code editor's chat box
    ],
)
def test_return_that_may_send_still_asks(monkeypatch, app, focus):
    ran, asked = run(monkeypatch, "hit enter", app=app, focus=focus)
    assert ran == [] and len(asked) == 1 and asked[0].startswith("press return"), (ran, asked)


def test_a_focus_report_from_before_the_last_command_is_not_trusted(monkeypatch):
    # after_cmd names a command this session never sent: not a report to trust.
    ran, asked = run(monkeypatch, "hit enter", app="notepad", focus=NOTEPAD, after_cmd="c_000000000009")
    assert ran == [] and asked


def test_a_mac_client_naming_notepad_gets_no_windows_exemption(monkeypatch):
    # The exe: names come only from a Windows client's process names.
    ran, asked = run(monkeypatch, "hit enter", app="notepad", focus=NOTEPAD, platform="macos")
    assert ran == [] and asked
