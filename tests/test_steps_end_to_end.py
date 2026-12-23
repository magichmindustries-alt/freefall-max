"""Spoken requests from end to end, with a client that says what is on the
screen (`ax.seen`): certain steps run without a model, one after the other,
each once, and nothing is done after the last one.

Offline: an in-process brain over a real WebSocket, a small pretend desktop.
"""

from __future__ import annotations

import asyncio
import json
import re
import time

import pytest

from brain_host import as_brain_host
from freefall.brain import restraint
from freefall.server import Hub
from freefall.server.session import HEADER
from test_live_screen_and_email_only import H, W, Planner, config, jpeg
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection

BAR = [("taskbar", "Google Chrome - 1 running window pinned", 500, 700), ("taskbar", "Notepad pinned", 540, 700)]
PAGE = [
    ("field", "Address and search bar", 600, 60),
    ("combobox", "Search", 640, 104),
    ("button", "Subscribe to Studio Kwix.", 330, 600),
    ("link", "Studio Kwix", 120, 600),
    ("button", "like this video along with 2,318 other people", 700, 600),
    ("button", "Subtitles/closed captions (c)", 900, 650),
]


class Desk:
    """What the pretend desktop shows, and what a line does to it."""

    def __init__(self, app="", title="", on=None, text=None, rows=()):
        self.app, self.title, self.on, self.colour = app, title, on or {}, 40
        self.text, self.more = text, list(rows)  # the text with the focus, and what else shows

    def find(self, words):
        """As the real client: places of whole words, ten pixels a letter."""
        if self.text is None:
            return {}
        hits = [m.start() for m in re.finditer(rf"\b{re.escape(words)}\b", self.text, re.I)]
        ends = [(i, i + len(words)) for i in hits]
        return {
            "found": [
                dict(x1=10 * i, y1=300, x2=10 * j, y2=300, before=self.text[i - 1 : i] == " ", after=self.text[j : j + 1] == " ") for i, j in ends
            ]
        }

    tells = False  # as the real client: what is at a point, and which field has the focus

    def under(self, asked):
        at, there = asked.get("at"), self.focus if asked.get("focus") else None
        if at:
            there = next((r for r in self.rows() if abs(r[2] - at[0]) < 12 and abs(r[3] - at[1]) < 12), None)
        role, name = there[:2] if there else ("document" if not at else "group", "")
        return dict(role=role, name=name, window=self.title, app=self.app)

    focus = None

    def rows(self):
        return [*BAR, *(PAGE if self.app == "chrome" else []), *self.more]

    def run(self, line):
        self.colour = (self.colour + 60) % 250
        if line.startswith("click"):
            x, y = map(int, line.split()[1:3])
            self.focus = next((r for r in self.rows() if r[2:] == (x, y) and r[0] in ("field", "combobox")), None)
        if line.startswith("click 500 700"):
            self.app, self.title = "chrome", "New Tab - Google Chrome"
        elif line.startswith("click 540 700"):
            self.app, self.title = "notepad", "Untitled - Notepad"
        elif line == "press return" and self.app == "chrome":
            self.title = "YouTube - Google Chrome"


def ask(monkeypatch, planner, text, desk, later=()):
    """The lines run for one spoken request; `later` = what is said while it runs."""
    as_brain_host(monkeypatch, "windows")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **k: planner)
    hub = Hub(config(), owner_token=APP_OWNER_TOKEN)
    ran, said, more = [], [], list(later)

    async def go(tmp):
        seq = 0
        async with ws_connection(hub.websocket, tmp + "/ws") as ws:

            async def send(kind, **data):
                await ws.send(json.dumps(dict(type=kind, data=data)))

            async def stream():
                nonlocal seq
                while True:
                    seq += 1
                    await ws.send(HEADER.pack(1, float(seq), seq) + jpeg((desk.colour, 90, 90)))
                    await send("media.frame.meta", seq=seq, display=1, width=W, height=H, captured=float(seq))
                    focus = {} if desk.text is None else {"focus": {"role": "document", "title": "Text editor"}}
                    await send(
                        "client.state", held=[], pointer={"x": 5, "y": 5}, frontmost_app=desk.app, window_title=desk.title, windows=[], **focus
                    )
                    await asyncio.sleep(0.05)

            await send(
                "session.create",
                mode="drive",
                modes=["dry-run", "background", "drive"],
                drive_consent=True,
                platform="windows",
                capabilities=["hands_free", "ax.at", "ax.seen", "ax.find", "screen.early"],
                **owner_fields(),
                displays=[dict(id=1, width_pt=W, height_pt=H, scale=1, origin=[0, 0])],
            )
            await send("input.text.append", text=text, spoken=True)
            live = asyncio.create_task(stream())
            try:
                async with asyncio.timeout(20):
                    while True:
                        event = json.loads(await ws.recv())
                        kind, data = event["type"], event["data"]
                        if kind == "ax.query" and data.get("seen"):
                            rows = [
                                dict(role=r, name=n, x=x, y=y) | ({"on": desk.on[n]} if n in desk.on else {}) for r, n, x, y in desk.rows()
                            ]
                            await send("ax.result", query_id=data["query_id"], elements=[], seen=rows)
                        elif kind == "ax.query" and data.get("find"):
                            await send("ax.result", query_id=data["query_id"], elements=[], **desk.find(data["find"]))
                        elif kind == "ax.query" and data.get("focus") and desk.text is not None:
                            under = dict(role="document", name="Text editor", window=desk.title, app=desk.app)
                            await send("ax.result", query_id=data["query_id"], elements=[], under=under)
                        elif kind == "ax.query" and desk.tells:
                            await send("ax.result", query_id=data["query_id"], elements=[], under=desk.under(data))
                        elif kind == "error":
                            said.append(data["code"])
                            if data["code"] == "not_addressed":
                                return
                        elif kind == "ax.query":
                            await send("ax.result", query_id=data["query_id"], elements=[])
                        elif kind == "say":
                            said.append(data["text"])
                        elif kind == "computer.commands":
                            for c in data["cmds"]:
                                if not c["line"].startswith("done"):
                                    ran.append(c["line"])
                                    desk.run(c["line"])
                                result = dict(cmd_id=c["cmd_id"], at=float(seq), ok=True, observed={"via": "pid-events"})
                                await send("computer.command.results", results=[result])
                                if more:
                                    await send("input.text.append", text=more.pop(0), spoken=True)
                        elif kind == "task.updated" and data.get("state") in ("done", "stopped", "failed"):
                            return
            finally:
                live.cancel()

    async def main():
        with socket_dir() as tmp:
            await go(tmp)

    asyncio.run(main())
    return ran, said


def test_three_steps_run_in_order_without_a_model(monkeypatch):
    planner = Planner()
    ran, _ = ask(monkeypatch, planner, "Open Chrome, go to YouTube and search for llt videos.", Desk())
    assert [r.split('"')[0].strip() for r in ran if not r.startswith("wait")] == [
        "click 500 700 left",
        "press ctrl+l",
        "type",
        "press return",
        "click 640 104 left",
        "type",
        "press return",
    ]
    assert 'type "youtube.com"' in ran and 'type "llt videos"' in ran
    assert planner.asked == []


def test_one_click_is_one_click(monkeypatch):
    """The user's own complaint: the channel was opened, and subscribed to."""
    watch = Desk("chrome", "A video - YouTube - Google Chrome")
    planner = Planner(*['click 120 600 "Studio Kwix"\nclick 330 600 "Subscribe to Studio Kwix."\nclick 700 600 "like"\n'] * 6)
    ran, _ = ask(monkeypatch, planner, "click the channel logo", watch)
    assert ran == ["click 120 600 left"]


def test_a_switch_that_is_on_is_left_on(monkeypatch):
    name = "Subtitles/closed captions (c)"
    ran, _ = ask(monkeypatch, Planner(), "turn on the captions", Desk("chrome", "A video - YouTube - Google Chrome", {name: True}))
    assert ran == []
    ran, _ = ask(monkeypatch, Planner(), "turn on the captions", Desk("chrome", "A video - YouTube - Google Chrome", {name: False}))
    assert len(ran) == 1 and ran[0].startswith("click 900 650")


@pytest.mark.parametrize("model", ['answer "Neil Armstrong."\ndone "ok"\n', 'type "who was first on the moon"\npress return\n'])
def test_a_question_is_answered_not_typed(monkeypatch, model):
    planner = Planner(model, 'answer "Neil Armstrong."\ndone "ok"\n')
    ran, said = ask(monkeypatch, planner, "who was the first person on the moon?", Desk("chrome", "YouTube - Google Chrome"))
    assert not [r for r in ran if r.split()[0] in ("click", "type", "press")]


def test_a_word_is_changed_where_the_client_says_it_stands(monkeypatch):
    note = Desk("notepad", "Untitled - Notepad", text="the cat sat on the category")
    planner = Planner()
    ran, _ = ask(monkeypatch, planner, "change cat to dog", note)
    assert [r.replace("delete", "backspace") for r in ran] == ["click 68 300", *["press backspace"] * 3, 'type "dog"', "press ctrl+end"]
    assert planner.asked == [], "no letter is guessed from a picture"


def test_a_word_that_is_not_there_changes_nothing(monkeypatch):
    note = Desk("notepad", "Untitled - Notepad", text="I like bread")
    planner = Planner('press ctrl+a\ntype "I like"\ndone "ok"\n')
    ran, _ = ask(monkeypatch, planner, "delete the word banana", note)
    assert not [r for r in ran if r.split()[0] in ("click", "type", "press")] and planner.asked == []


def test_a_question_about_who_is_on_the_screen_is_for_it(monkeypatch):
    """The answer about the screen comes in where the words came in: waiting
    for it there cost 1.8 s, and then the question was dropped."""

    async def no(self, text, before):
        return False

    monkeypatch.setattr("freefall.server.session.Session.model_hears_a_request", no)
    mail = Desk("chrome", "A video - Google Chrome", rows=[("link", "Dana Levi, Thursday meeting", 600, 300)])
    _, said = ask(monkeypatch, Planner('answer "To meet."\ndone "ok"\n'), "What does Dana want?", mail)
    assert "not_addressed" not in said
    _, said = ask(monkeypatch, Planner(), "What does Peter want?", mail)
    assert said == ["not_addressed"]


SUBSCRIBES = 'click 330 600 "Subscribe to Studio Kwix."\ndone "Clicked Subscribe."\n'


@pytest.mark.parametrize("said", ["show me who made it", "mute the video and then show me who made it"])
def test_a_refused_press_is_not_a_task_that_is_done(monkeypatch, said):
    """The model pressed Subscribe for a request that never said so, wrote
    done, and the task counted as finished with nothing done."""
    planner = Planner(SUBSCRIBES, 'click 120 600 "Studio Kwix"\ndone "Opened the channel."\n')
    desk = Desk("chrome", "A video - YouTube - Google Chrome", rows=[("button", "Mute (m)", 200, 650)])
    ran, _ = ask(monkeypatch, planner, said, desk)
    assert [r for r in ran if r.startswith("click")][-1] == "click 120 600 left", ran
    assert not any("330 600" in r for r in ran)


def test_the_fifth_video_is_counted_on_down_the_page(monkeypatch):
    """Ads and playlists do not count, and the ones further down do."""

    class Results(Desk):
        at = 0

        def rows(self):
            every = [("link", f"Song number {i} by Someone 3 minutes, {i + 10} seconds", 700, 150 + 200 * i) for i in range(1, 9)]
            shown = [(r, n, x, y - self.at) for r, n, x, y in every if 130 <= y - self.at <= 690]
            return [*super().rows()[:4], ("link", "Get Songs Free - Tap to Play", 700, 200 - self.at), *shown]

        def run(self, line):
            super().run(line)
            if line.startswith("scroll"):
                self.at += int(line.split()[4])

    planner = Planner()
    ran, _ = ask(monkeypatch, planner, "play the fifth video", Results("chrome", "songs - YouTube - Google Chrome"))
    assert ran[-1].startswith("click 700") and planner.asked == []
    assert int(ran[-1].split()[2]) + sum(int(r.split()[4]) for r in ran[:-1]) == 150 + 200 * 5


def test_a_page_that_checks_for_a_person_is_left_to_the_user(monkeypatch):
    planner = Planner('click 640 400 "Submit"\ndone "Submitted."\n', f'answer "{restraint.A_PERSON}"\ndone "ok"\n')
    desk = Desk("chrome", "Security check - Google Chrome", rows=[("checkbox", "I'm not a robot", 640, 300), ("button", "Submit", 640, 400)])
    ran, _ = ask(monkeypatch, planner, "get me past this page", desk)
    assert not any(r.startswith("click") for r in ran), ran


def test_a_named_link_further_down_is_scrolled_to(monkeypatch):
    """The model clicked "Glossary" at a place it made up: it stood below the
    part of the page that shows."""

    class Long(Desk):
        at, tells = 0, True

        def rows(self):
            more = [("link", "Glossary", 300, 1500 - self.at)] if self.at >= 900 else []
            return [*super().rows()[:4], ("link", "Tutorial", 300, 300), *more]

        def run(self, line):
            super().run(line)
            if line.startswith("scroll"):
                self.at += int(line.split()[4])

    ran, _ = ask(monkeypatch, Planner('click 200 640 "glossary"\ndone "ok"\n'), "click on glossary", Long("chrome", "Docs - Google Chrome"))
    assert [r.split()[0] for r in ran] == ["scroll", "scroll", "click"], ran
    assert ran[-1].startswith("click 300")


class SlowPage(Desk):
    """A page whose links work only from the second press on."""

    presses, tells = 0, True

    def rows(self):
        first = [("link", "A song by Someone 3 minutes, 2 seconds", 700, 300), ("link", "B song by Someone 3 minutes, 1 second", 700, 400)]
        return [*super().rows()[:4], *(first if "results" in self.title else PAGE[2:] if "video" in self.title else [])]

    def run(self, line):
        super().run(line)
        if line.startswith("click 700"):
            self.title = "A video - YouTube - Google Chrome"
        elif line.startswith("click 120 600"):
            self.presses += 1
            if self.presses == 2:
                self.title = "Studio Kwix - Google Chrome"


def test_a_link_pressed_before_the_page_was_ready_is_pressed_again(monkeypatch):
    desk = SlowPage("chrome", "results - YouTube - Google Chrome")
    ran, _ = ask(monkeypatch, Planner(), "open the first video and open the channel", desk)
    assert ran == ["click 700 300 left", "click 120 600 left", "click 120 600 left"]


def test_what_is_so_already_is_not_pressed(monkeypatch):
    planner = Planner()
    desk = Desk("chrome", "A video - YouTube - Google Chrome", rows=[("button", "Unmute (m)", 200, 650)])
    ran, _ = ask(monkeypatch, planner, "mute the video", desk)
    assert ran == [] and planner.asked == []


def test_a_request_about_this_page_never_becomes_a_web_search(monkeypatch):
    planner = Planner('click 600 60 "Address and search bar"\ntype "jazz for late nights"\npress return\n', 'done "ok"\n', 'done "ok"\n')
    desk = Desk("chrome", "songs - YouTube - Google Chrome")
    desk.tells = True
    ran, _ = ask(monkeypatch, planner, "play the video with the red cover", desk)
    assert not any(r.startswith(("type", "press return")) for r in ran), ran


def test_a_text_that_was_put_right_is_what_the_app_gets(monkeypatch):
    """The list was put on lines, and the model's one line was sent all the same."""
    desk = Desk("notepad", "Untitled - Notepad", text="")
    desk.focus = ("document", "Text editor", 600, 400)
    desk.tells = True
    ran, _ = ask(monkeypatch, Planner('type "apple, banana, cherry"\ndone "ok"\n'), "write a list of three fruits", desk)
    assert ran == ['type "apple\\nbanana\\ncherry"'], ran


class SlowSettings(Desk):
    """The Start menu closes and shows the empty desktop again; the window it
    was asked for comes half a second later."""

    tells = True
    due = 0.0

    def rows(self):
        if self.due and time.monotonic() > self.due:
            self.app, self.title, self.due = "systemsettings", "Settings", 0.0
            self.colour = 200
        return [*BAR, *([("switch", "Dark mode", 700, 300)] if self.app == "systemsettings" else [])]

    def under(self, asked):
        self.rows()
        if asked.get("focus"):
            return dict(role="field" if self.app == "searchhost" else "document", name="", window=self.title, app=self.app)
        return super().under(asked)

    def run(self, line):
        super().run(line)
        if line == "press win":
            self.app, self.title = "searchhost", "Search"
        elif line == "press return" and self.app == "searchhost":
            self.app, self.title, self.due = "", "", time.monotonic() + 0.5


def test_an_app_that_is_on_its_way_is_not_opened_twice(monkeypatch):
    """The user's own complaint: it opened Chrome, and then tried to again."""
    desk = SlowSettings(on={"Dark mode": False})
    planner = Planner(*['press win\ntype "settings"\npress return\n'] * 6)
    ran, _ = ask(monkeypatch, planner, "turn on dark mode", desk)
    assert ran.count("press win") == 1
    assert ran[-1].startswith("click 700 300") and planner.asked == []


def test_a_tab_is_closed_not_the_browser(monkeypatch):
    rows = [("tab", "One - Google", 100, 12), ("tab", "Two - Wikipedia", 260, 12), ("button", "Minimize", 1100, 12), ("button", "Restore", 1150, 12), ("button", "Close", 1200, 12)]
    planner = Planner('click 1200 12 "Close"\npress ctrl+w\ndone "Closed it."\n', *['press ctrl+w\ndone "Closed it."\n'] * 3)
    ran, _ = ask(monkeypatch, planner, "that tab with the encyclopedia is one I do not need", Desk("chrome", "Two - Wikipedia - Google Chrome", rows=rows))
    assert not any(line.startswith("click 1200 12") for line in ran)


def test_the_button_and_then_its_key_would_take_it_back(monkeypatch):
    planner = Planner('click 900 650 "Subtitles/closed captions (c)"\npress c\ndone "ok"\n', 'done "ok"\n')
    ran, _ = ask(monkeypatch, planner, "show me the words they say under the picture", Desk("chrome", "A video - YouTube - Google Chrome"))
    assert [line for line in ran if line.startswith(("click", "press"))] == ["click 900 650 left"]
