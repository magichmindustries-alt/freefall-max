"""The voice app on Windows, as its user asked for it: it sees the screen move,
knows which windows are open, remembers the request before, and asks only
before an email goes out (a payment and deleting for good ask too).

Offline: an in-process brain over a real WebSocket, a Windows client in Drive
mode that connects anew for each request, a scripted planner.
"""

from __future__ import annotations

import asyncio
import json
from io import BytesIO

import pytest
from PIL import Image

from brain_host import as_brain_host
from freefall.audio.utterance import is_short_command
from freefall.commands import Command, model_space, split_name
from freefall.config import Config, ConfigError, load_config
from freefall.safety import email_only
from freefall.safety.gate import SafetyGate
from freefall.server import Hub
from freefall.server.session import HEADER
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection

W, H = 1280, 720


def jpeg(color):
    buf = BytesIO()
    Image.new("RGB", (W, H), color).save(buf, "JPEG")
    return buf.getvalue()


class Planner:
    """Answers each turn with the next of `turns`; keeps what it was shown."""

    name, timing = "fake:planner", None

    def __init__(self, *turns):
        self.turns, self.asked, self.images = list(turns), [], []

    async def stream(self, messages, images=None, max_tokens=0):
        self.asked.append(messages[1].content)
        self.images.append(images or messages[1].images)
        yield (self.turns.pop(0) if self.turns else 'done "ok"\n')


def config(**kw):
    kw = {"confirm_for": "email", "earlier_frames": 2, "ring_size": 60} | kw
    return Config(provider="openai:gpt-6-luna", decider="local", stt="fake:x", app_response_timeout_s=0.4, **kw)


async def one_request(hub, tmp, text, *, under=None, state=None, answer=False, caps=("hands_free", "ax.at"), owner=True):
    """One connection, one spoken request. Returns (lines run, questions asked)."""
    ran, asked, seq = [], [], 0
    state = {"frontmost_app": "chrome", "window_title": "YouTube - Google Chrome", "windows": []} | (state or {})

    async with ws_connection(hub.websocket, tmp + "/ws") as ws:

        async def send(kind, **data):
            await ws.send(json.dumps(dict(type=kind, data=data)))

        async def frame():
            nonlocal seq
            seq += 1
            await ws.send(HEADER.pack(1, float(seq), seq) + jpeg((seq * 40 % 250, 90, 90)))
            await send("media.frame.meta", seq=seq, display=1, width=W, height=H, captured=float(seq))
            await send("client.state", held=[], pointer={"x": 5, "y": 5}, **state)

        await send(
            "session.create",
            mode="drive",
            modes=["dry-run", "background", "drive"],
            drive_consent=True,
            platform="windows",
            capabilities=list(caps),
            **(owner_fields() if owner else {}),
            displays=[dict(id=1, width_pt=W, height_pt=H, scale=1, origin=[0, 0])],
        )
        await send("input.text.append", text=text, spoken=True)
        live = None
        try:
            async with asyncio.timeout(15):
                while True:
                    event = json.loads(await ws.recv())
                    kind, data = event["type"], event["data"]
                    if kind == "task.updated" and data.get("state") == "active" and live is None:

                        async def stream():
                            while True:
                                await frame()
                                await asyncio.sleep(0.1)

                        live = asyncio.create_task(stream())
                    elif kind == "ax.query":
                        reply = {"under": under} if under else {}
                        await send("ax.result", query_id=data["query_id"], elements=[], **reply)
                    elif kind == "confirm.request":
                        asked.append(data["summary"])
                        await send("confirm.reply", confirm_id=data["confirm_id"], approved=answer)
                    elif kind == "computer.commands":
                        for c in data["cmds"]:
                            if not c["line"].startswith("done"):
                                ran.append(c["line"])
                            result = dict(cmd_id=c["cmd_id"], at=float(seq), ok=True, observed={"via": "pid-events"})
                            await send("computer.command.results", results=[result])
                    elif kind == "task.updated" and data.get("state") in ("done", "stopped"):
                        return ran, asked
        finally:
            if live is not None:
                live.cancel()


def talk(monkeypatch, planner, *requests, cfg=None):
    as_brain_host(monkeypatch, "windows")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **k: planner)
    hub = Hub(cfg or config(), owner_token=APP_OWNER_TOKEN)

    async def go():
        with socket_dir() as tmp:
            return [await one_request(hub, tmp, text, **kw) for text, kw in requests]

    return asyncio.run(go())


SEND = {"role": "button", "name": "Send \u202a(Ctrl-Enter)\u202c", "window": "New message - Gmail - Google Chrome", "app": "chrome"}
MAIL = {"frontmost_app": "chrome", "window_title": "New message - Gmail - Google Chrome"}


# ---------------------------------------------------------------- asking


def test_only_the_click_that_sends_the_email_asks(monkeypatch):
    click = 'click 100 100\npress return\ndone "ok"\n'
    save = {"role": "button", "name": "Delete draft", "window": "Files", "app": "explorer"}
    [(ran, asked)] = talk(monkeypatch, Planner(click), ("delete the draft in this app", dict(under=save)))
    # Return on the button just clicked would press it again: it is left out.
    assert ran == ["click 100 100"] and asked == []
    [(ran, asked)] = talk(monkeypatch, Planner(click), ("send it", dict(under=SEND, state=MAIL)))
    assert ran == [] and asked == ["Send this email? (New message - Gmail - Google Chrome)"]
    [(ran, _)] = talk(monkeypatch, Planner('click 100 100\ndone "ok"\n'), ("send it", dict(under=SEND, answer=True)))
    assert ran == ["click 100 100"]


def test_a_send_shortcut_asks_in_a_mail_window_only(monkeypatch):
    line = 'press ctrl+return\ndone "ok"\n'
    assert talk(monkeypatch, Planner(line), ("run it", {})) == [(["press ctrl+return"], [])]
    [(ran, asked)] = talk(monkeypatch, Planner(line), ("reply yes", dict(state=MAIL)))
    assert ran == [] and asked and asked[0].startswith(email_only.SEND)


def test_it_closes_only_what_the_user_asked_to_close(monkeypatch):
    line = 'press alt+f4\ndone "ok"\n'
    assert talk(monkeypatch, Planner(line), ("close this window", {})) == [(["press alt+f4"], [])]
    assert talk(monkeypatch, Planner(line), ("click the blue button", {})) == [([], [])]


def test_the_words_the_model_reads_decide_where_a_click_lands(monkeypatch):
    """It wrote a point one button off: the client says where the words are."""
    videos = {"role": "button", "name": "Videos", "window": "cooking - YouTube", "app": "chrome", "at": [639, 163]}
    planner = Planner('click 700 163 "Videos"\n', 'done "ok"\n')
    [(ran, asked)] = talk(monkeypatch, planner, ("show me only videos", dict(under=videos)))
    assert ran == ["click 639 163 left"] and asked == []
    assert len(planner.asked) == 1, "one thing was asked for, and it is done"
    planner = Planner('click 700 163 "Videos"\nlook\n', 'done "ok"\n')
    [(ran, asked)] = talk(monkeypatch, planner, ("show only videos and open the first", dict(under=videos)))
    assert ran == ["click 639 163 left"] and asked == []
    assert 'click 700 163 "Videos" (ok, on button "Videos")' in planner.asked[1]
    # Off the screen, or none: the model's own point.
    for at in ([5000, 10], None):
        under = {k: v for k, v in videos.items() if k != "at"} | ({"at": at} if at else {})
        [(ran, _)] = talk(monkeypatch, Planner('click 700 163 "Videos"\ndone "ok"\n'), ("show me only videos", dict(under=under)))
        assert ran == ["click 700 163"]
    # The model says Send in a mail window the client cannot read: it asks.
    blank = {"role": "", "name": "", "window": "", "app": ""}
    line = 'click 700 163 "Send"\ndone "ok"\n'
    [(ran, asked)] = talk(monkeypatch, Planner(line), ("click the blue button", dict(under=blank, state=MAIL)))
    assert ran == [] and asked[0].startswith(email_only.SEND)


@pytest.mark.parametrize(
    "line, want",
    [
        ('click 10 20 "Search"', ("click 10 20", "Search")),
        ("click 10 20 minimize", ("click 10 20", "minimize")),
        ('click 10 20 right "File"', ("click 10 20 right", "File")),
        ("click 10 20 right", ("click 10 20 right", "")),
        ("click 10 20 x3", ("click 10 20 x3", "")),
        ('double 10, 20 "Home work"', ("double 10, 20", "Home work")),
        ("clicks 10 20 50", ("clicks 10 20 50", "")),
        ('type "click 1 2 x"', ('type "click 1 2 x"', "")),
    ],
)
def test_a_click_may_name_its_target(line, want):
    assert split_name(line) == want


def test_a_client_that_cannot_name_the_spot_asks_as_before(monkeypatch):
    line = 'type "hello world"\ndone "ok"\n'
    old = dict(caps=("hands_free",))
    [(ran, asked)] = talk(monkeypatch, Planner(line), ("type hello world", old))
    assert asked  # the focused element is unknown: the full gate
    [(ran, asked)] = talk(monkeypatch, Planner(line), ("type hello world", {}))
    assert ran == ['type "hello world"'] and asked == []


@pytest.mark.parametrize(
    "name, window, want",
    [
        ("Send", "Inbox - Outlook", email_only.SEND),
        ("Send", "Slack", ""),
        ("Reply all", "Inbox - Gmail", ""),
        ("Send feedback to Google", "Inbox - Gmail", ""),
        ("Undo", "Inbox - Gmail", ""),
        ("Pay $12.50", "Checkout - Shop", email_only.PAY),
        ("Place your order", "Checkout", email_only.PAY),
        ("Empty Recycle Bin", "Recycle Bin", email_only.DELETE),
        ("Delete forever", "Trash - Gmail", email_only.DELETE),
        ("Pay attention: a talk", "YouTube", ""),
        ("Delete", "Files", ""),
        ("Close", "Notepad", ""),
    ],
)
def test_what_a_press_asks(name, window, want):
    assert email_only.asks_for({"role": "button", "name": name, "window": window, "app": "chrome"}, "", "") == want


def test_a_mail_page_that_names_nothing_asks_when_the_task_is_an_email():
    blank = {"role": "document", "name": "", "window": "Inbox - Gmail", "app": "chrome"}
    assert email_only.asks_for(blank, "", "", "reply to Dana") == email_only.SEND
    assert email_only.asks_for(None, "chrome", "Inbox - Gmail", "send it") == email_only.SEND
    assert email_only.asks_for(blank, "", "", "open the first one") == ""
    assert email_only.asks_for({"role": "field", "name": "Send to"}, "olk", "Mail") == ""


def test_deny_rules_and_the_run_box_stay_shut(monkeypatch):
    as_brain_host(monkeypatch, "windows")
    gate = SafetyGate(None, live=True, platform="windows", confirm_for="email")

    def verdict(verb, **args):
        cmd = Command(verb, args, verb)
        return gate.ordered_verdict(cmd, asyncio.run(gate.assess(cmd))).action

    assert verdict("press", keys=["cmd", "r"]) == "deny"
    assert verdict("type", text="format c: /y") == "deny"
    assert verdict("press", keys=["control", "w"]) == "allow"
    assert verdict("press", keys=["return"]) == "allow"


def test_the_setting_is_the_users(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_CONFIRM_FOR", "email")
    assert load_config().confirm_for == "email"
    monkeypatch.setenv("FREEFALL_CONFIRM_FOR", "nothing")
    with pytest.raises(ConfigError):
        load_config()
    monkeypatch.delenv("FREEFALL_CONFIRM_FOR")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "freefall.toml").write_text('confirm_for = "email"\n')
    assert load_config().confirm_for == "all"  # never from a folder's own file


# -------------------------------------------------------------- the live view


def test_every_turn_sees_the_last_seconds_and_the_window_in_front(monkeypatch):
    planner = Planner("click 100 100\nwait 900\nlook\n", 'done "ok"\n')
    state = {"windows": [{"app": "notepad", "title": 'My "notes" - Notepad'}]}
    under = {"role": "field", "name": "Search", "window": "YouTube - Google Chrome", "app": "chrome"}
    talk(monkeypatch, planner, ("click there and open the first one", dict(state=state, under=under)))
    now = planner.asked[1]
    assert 'In front NOW: chrome "YouTube - Google Chrome"' in now
    assert "Other open windows: notepad \"My 'notes' - Notepad\"" in now
    assert 'click 100 100 (ok, on field "Search")' in now
    *earlier, newest = planner.images[1]
    assert len(earlier) == 2 and "The last picture is NOW. The 2 small one(s) before it" in now
    assert newest.width == W and all(f.width == 512 for f in earlier)
    assert earlier[0].t < earlier[1].t < newest.t
    assert newest.t - earlier[1].t >= 0.4


def test_without_the_setting_a_turn_has_the_one_picture(monkeypatch):
    planner = Planner("click 100 100\nwait 900\nlook\n", 'done "ok"\n')
    talk(monkeypatch, planner, ("find the one about trains", {}), cfg=config(earlier_frames=0))
    assert [len(i) for i in planner.images] == [1, 1]
    assert "small one(s)" not in planner.asked[1]


# ------------------------------------------------------------- the request before


def test_the_next_request_knows_the_one_before(monkeypatch):
    planner = Planner('click 9 9\ndone "opened the train page"\n', 'done "searched"\n')
    talk(monkeypatch, planner, ("find the page about trains", {}), ("show me an older one", {}))
    assert "trains" not in planner.asked[0].lower().replace("find the page about trains", "")
    assert "find the page about trains" in planner.asked[1] and "opened the train page" in planner.asked[1]


def test_a_client_that_did_not_start_the_brain_is_told_nothing_of_it(monkeypatch):
    planner = Planner('done "opened YouTube"\n', 'done "x"\n')
    as_brain_host(monkeypatch, "windows")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **k: planner)
    hub = Hub(config(), owner_token=APP_OWNER_TOKEN)
    hub.voice["history"] = [(0.0, "drive", "go to youtube", "opened", True)]

    async def go():
        async with asyncio.timeout(10):
            with socket_dir() as tmp:
                await one_request(hub, tmp, "search for cats", owner=False)

    with pytest.raises(Exception):
        asyncio.run(go())
    assert not any("go to youtube" in a for a in planner.asked)


@pytest.mark.parametrize(
    "model, space",
    [
        ("freefall-qwen3.5-4b-64k", "norm1000"),
        ("qwen3.5:4b", "norm1000"),
        ("freefall-qwen4-16k", None),
        ("my-qwen3.5", None),
    ],
)
def test_the_launchers_copy_points_like_the_model_it_is(model, space):
    got = model_space(model)
    assert got == space or (space is None and got != "norm1000")


@pytest.mark.parametrize(
    "said, alone, after",
    [
        ("Next.", True, True),
        ("skip the ad", True, True),
        ("full screen", True, True),
        ("a little louder", True, True),
        ("The second one.", False, True),
        ("no, the other one", False, True),
        ("only videos", False, True),
        ("from last week", False, True),
        ("that was funny", False, False),
        ("the food is ready", False, False),
        ("no way", False, False),
        ("in the morning I have to call her", False, False),
        ("yeah", False, False),
    ],
)
def test_a_few_words_go_on_with_the_request_before(said, alone, after):
    assert is_short_command(said) is alone
    assert is_short_command(said, 5.0) is after
    assert is_short_command(said, 300.0) is alone
