"""The always-listening Windows app connects anew for each request
(clients/windows-gui run.rs), so what a spoken request turns on must
outlive its connection: "start dictation" types the next utterances, said
on new connections, until "stop dictation"; "again" repeats a scroll from
the connection before. Only the app that started the brain (the owner)
shares this state.

Offline: an in-process brain, one real WebSocket per utterance, a fake app
that captures the screen once the brain names the task it heard.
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


def state(after_cmd):
    """client.state as the Windows app sends it: Notepad's text area has focus;
    `after_cmd` is the last command this connection ran (none yet: absent)."""
    focus = dict(role="document", title="Text editor", **({"after_cmd": after_cmd} if after_cmd else {}))
    return dict(held=[], frontmost_app="Notepad", pointer=dict(x=60, y=30), ax_focus=focus)


async def say(hub, tmp, words, *, owner=True):
    """One request as the app makes it: connect, speak, run until it ends.
    Returns ("ran", line) / ("label", label) / ("not_addressed",) events."""
    out = []
    async with ws_connection(hub.websocket, tmp + "/ws") as ws:
        await send(
            ws,
            "session.create",
            mode="drive" if owner else "dry-run",
            modes=["dry-run", "background", "drive"] if owner else ["dry-run"],
            **({"drive_consent": True} if owner else {}),
            platform="windows",
            capabilities=["hands_free", "draw"],
            **(owner_fields() if owner else {}),
            displays=[dict(id=1, width_pt=128, height_pt=72, scale=1, origin=[0, 0])],
        )
        await send(ws, "input.text.append", text=words, spoken=True)
        seq, last = 0, None
        async with asyncio.timeout(8):
            while True:
                event = json.loads(await ws.recv())
                kind, data = event["type"], event["data"]
                if kind == "computer.label.updated":
                    out.append(("label", data["label"]))
                elif kind == "task.updated" and data.get("state") == "active":
                    seq += 1  # heard: now the screen, then focus (core session.rs capture_once)
                    await ws.send(HEADER.pack(1, 1.0 + seq, seq) + jpeg("white" if seq % 2 else "gray"))
                    await send(ws, "media.frame.meta", seq=seq, display=1)
                    await send(ws, "client.state", **state(last))
                elif kind == "computer.commands":
                    for c in data["cmds"]:
                        out.append(("ran", c["line"]))
                        result = dict(cmd_id=c["cmd_id"], at=9.0, ok=True, observed={"via": "sendinput"})
                        await send(ws, "computer.command.results", results=[result])
                        last = c["cmd_id"]
                    seq += 1  # the scroll shows on the next frame
                    await ws.send(HEADER.pack(1, 1.0 + seq, seq) + jpeg("white" if seq % 2 else "gray"))
                    await send(ws, "media.frame.meta", seq=seq, display=1)
                    await send(ws, "client.state", **state(last))
                elif kind == "error" and data.get("code") == "not_addressed":
                    out.append(("not_addressed",))
                    return out
                elif kind == "error" and not owner and data.get("code") == "instant":
                    out.append(("error", data.get("message")))
                elif kind == "task.updated" and data.get("state") in ("done", "stopped", "failed", "cancelled"):
                    return out


async def conversation(utterances, owner=True):
    hub = Hub(
        Config(provider="openai:gpt-6-luna", decider="local", stt="fake:search", app_response_timeout_s=0.5),
        owner_token=APP_OWNER_TOKEN if owner else None,
    )
    with socket_dir() as tmp:
        return [await say(hub, tmp, words, owner=owner) for words in utterances]


def run(monkeypatch, utterances, owner=True):
    as_brain_host(monkeypatch, "windows")
    monkeypatch.setattr("freefall.server.dispatch.FOCUS_REPORT_LAG_S", 0.0)
    return asyncio.run(conversation(utterances, owner))


def ran(events):
    return [e[1] for e in events if e[0] == "ran"]


def test_dictation_stays_on_across_the_apps_connections(monkeypatch):
    on, typed, off, after = run(monkeypatch, ["Start dictation.", "see you at noon", "Stop dictation.", "see you at noon"])
    assert ("label", "Dictating") in on
    # A new connection says dictation is still on, then types what is said.
    assert typed[0] == ("label", "Dictating")
    assert ran(typed) == ['type "see you at noon "']
    assert ("label", "Listening") in off
    assert after[0] == ("label", "Listening")
    assert ("not_addressed",) in after and ran(after) == []


def test_again_repeats_the_scroll_of_the_connection_before(monkeypatch):
    first, again = run(monkeypatch, ["scroll down", "again"])
    assert ran(first) and ran(first)[0].startswith("scroll ")
    assert ran(again) == ran(first)


def test_a_brain_without_an_owner_app_keeps_nothing_between_connections(monkeypatch):
    on, typed = run(monkeypatch, ["Start dictation.", "see you at noon"], owner=False)
    assert ("label", "Dictating") in on
    assert ran(typed) == []


def test_a_spoken_web_address_goes_to_the_model_and_room_talk_does_not(monkeypatch):
    """The Windows app has a mouse and a keyboard and no launcher: a site or an
    app is opened with those, by the model, never with an `open` line."""

    class Mouse:
        name, timing = "fake:mouse", None

        async def stream(self, messages, images=None, max_tokens=0):
            asked.append(messages[1].content)
            yield 'click 60 30\ndone "clicked the browser"\n'

    asked = []
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **k: Mouse())
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    site, app, room = run(monkeypatch, ["Open wikipedia dot org in my browser.", "Open Notepad.", "I think it went well."])
    assert ran(site)[0] == ran(app)[0] == "click 60 30"
    assert not any(line.startswith("open") for line in ran(site) + ran(app))
    assert "wikipedia dot org" in asked[0] and "Open Notepad" in asked[1]
    assert ("not_addressed",) in room and ran(room) == []
