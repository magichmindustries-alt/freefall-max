"""Per-run bridge from the streaming planner to an acknowledging client."""

import dataclasses
import asyncio
import base64
import datetime
import math
import os
import re
import time
import uuid
from contextlib import suppress
from decimal import Decimal
from functools import lru_cache
from io import BytesIO

from PIL import Image
from .. import draw, instant
from ..act.quartz import DryRunBackend
from ..act.executor import Executor, ExecResult
from ..brain import buttons, chords, game, keep, model3d, outcome, plainly, plans, restraint, rewrite, scrolling, shapes, sites, slides, splitting, terminal, when
from ..brain.ahead import Ahead
from . import icons
from ..brain.loop import ARRIVE_MAX_S, STOPPED_BEFORE_SEND, Brain
from ..clock import ActionTiming
from ..decide.local import starts_a_command
from ..commands import (
    COORD_VERBS,
    ELEMENT_REF_VERBS,
    GUIDE_VERBS,
    MUTATING,
    Command,
    describe_command,
    format_command,
    parse_line,
    quote,
)
from ..elements import _clean_text
from ..platforms import resolve_platform
from ..providers import Message
from ..act.keys import normalize_key
from ..safety import egress, email_only
from ..safety.gate import MODIFIER_KEYS, SafetyGate, Verdict, _unside, presses_focus, windows_asks, windows_deny
from ..tasks.routines import Recording


def target(cmd, frame):
    if cmd.verb in ELEMENT_REF_VERBS:
        el = cmd.args["element"]
        return dict(x=el["x"] + el["w"] // 2, y=el["y"] + el["h"] // 2, display=frame.meta.get("display", 0))
    if cmd.verb not in COORD_VERBS:
        return None
    a = cmd.args
    return dict(
        x=a.get("x", a.get("x1")),
        y=a.get("y", a.get("y1")),
        display=frame.meta.get("display", 0),
    )


PAGE_WAIT_S = 3.0  # for a page to show something after going to its address
LOOK_AT_IT = "look at the number on the screen now, and write done only if it is the one asked for"
JUST_NOW_S = 12.0
_CORRECTS = re.compile(r"^\W*(?:no|not|wait|actually|sorry|i mean|i meant)\b|\b(?:instead|rather|never ?mind|i meant|the other one)\b", re.I)
_AND_ALSO = re.compile(r"\W*(?:and then|and also|and|then|after that)\b[\s,]*(?!wait\b|no\b|don'?t\b|stop\b|not\b)", re.I)
BUTTON_WAIT_S = 2.5
NOT_HERE_S = 0.6  # a page that is still filling up shows its buttons by then
PLAINLY_WAIT_S = 3.0
REWRITE_WAIT_S = 8.0
_KEY_OF_A_VIDEO = {
    k: re.compile(v, re.I) for k, v in {"c": r"subtitle|caption", "m": r"^(?:un)?mute", "k": r"^(?:play|pause)", "space": r"^(?:play|pause)", "f": r"full ?screen", "t": r"theat(?:er|re)"}.items()
}
SPELLING_WAIT_S = 15.0
WROTE_GOOD_S = 180.0  # "delete that": what was written this long ago at most
BOX_WAIT_S = 4.0  # for the search box of a site that was just opened
FIELD_WAIT_S = 0.4  # for a clicked field to get the focus
READ_FOR_NOTE, WRITE_WHAT_WAS_READ, WAIT_FOR_TEXT = "read for the note:", "write what was read", "look"
READS_OUT = "You read a screen to the user. Reply with only the words they ask for, exactly as they stand there, and nothing else."
_FOR_A_NOTE = re.compile(
    r"(?:copy|take|get|grab|put|write|note)\s+(?:down\s+)?(?P<what>(?:the|this|that)\s+(?!(?:link|address|url|whole|page|tab|video|email|mail|picture|image)\b)\S.*?)\s*,?\s+(?:(?:and|then)\s+)*"
    r"(?:(?:put|paste|write|stick|save|type|copy)\s+(?:it|that|them)\s+)?(?:down\s+)?(?:in|into|on|onto|to)\s+(?:(?:a|my|the)\s+(?:new\s+)?)?(?:notes?|note\s?pad)(?:\s+(?:for\s+me|please))*", re.I
)
_NEWEST_FILE = re.compile(r"(?P<do>open|play|select|show(?:\s+me)?)\s+(?:the\s+|my\s+)?(?:newest|latest|most\s+recent)\s+(?:file|one|thing|document|download|picture|photo)", re.I)
_NOT_WANTED = re.compile(r"(?:i|we)\s+(?:don'?t|do\s+not)\s+(?:(?:really|actually)\s+)?(?:want|need)\s+(?:it|this|that|this\s+one|that\s+one)(?:\s+(?:any\s*more|now|after\s+all))*", re.I)
_GO_ON = re.compile(r"(?:go|get|take\s+me|let\s+me)\s+on(?:to)?\s+(?:the\s+)?(?P<w>(?!(?:then|to|with|and|my|your|it|this|that|there|here|please|now|a|an|the|now|holiday|vacation|line|top|page|first|next|last)\b)[\w'&-]+(?:\s[\w'&-]+){0,4}?)(?:\s+(?:website|web\s+site|site|please|now))*|(?:go\s+(?:to|on)|open(?:\s+up)?|take\s+me\s+to|visit)\s+(?:the|a)\s+(?:website|web\s+site|site)\s+(?:called\s+)?(?P<w3>[\w'&-]+(?:\s[\w'&-]+){0,4})|(?:go\s+to|open(?:\s+up)?|take\s+me\s+to|visit)\s+(?:the\s+)?(?P<w2>[\w'&-]+(?:\s[\w'&-]+){0,4}?)\s+(?:website|web\s+site)", re.I)
# Words that only ask for something to be done: they are never what is to be written.
_AN_ORDER = re.compile(r"(?:please\s+)?(?:like|open|close|click|press|delete|archive|play|pause|go|scroll|turn|move|rename|skip|mute|unmute|subscribe|mark|star|copy|paste|undo|save|print|select|zoom|minimi[sz]e|maximi[sz]e)\b", re.I)
_SEND_THIS = re.compile(r"(?P<do>send|e-?mail|share)\s+(?:it|this)\s+(?P<to>to|with)\s+(?=\w)", re.I)
_MORE_SOUGHT = re.compile(r"(?:add|put)\s+(?:the\s+words?\s+)?(?P<w>\S.*?)\s+(?:to|in|into|onto)\s+(?:the|my|that|this)\s+search(?:\s+(?:box|bar|too|as\s+well))*", re.I)
_THEIR_ONE = re.compile(
    r"\b(?P<do>delete|archive|get\s+rid\s+of|bin|trash|remove|throw\s+(?:out|away)|open|read(?:\s+me)?|answer|reply\s+to|forward)\s+the\s+"
    r"(?P<who>(?!(?:first|second|third|fourth|fifth|top|bottom|last|latest|newest|oldest|next|previous|open|new|whole|entire|old|other|same|current|selected|unread|red|blue|big|small|right|left|middle|wrong|only|one)\b)[\w'&.-]+(?:\s(?!one\b|and\b)[\w'&.-]+)?)\s+one\b(?!\s+(?:about|from|with|that|which|on|in)\b)", re.I
)
_TWO_ONES = re.compile(
    r"(?P<do>delete|archive|get\s+rid\s+of|bin|trash|remove|throw\s+(?:out|away)|star|open)\s+the\s+(?!(?:first|second|third|fourth|fifth|top|bottom|last|next|other|new|old)\b)(?P<a>[\w'&.-]+)\s+one\s*(?:,\s*|\s+)(?:and\s+)?the\s+(?P<b>(?!(?:first|second|third|fourth|fifth|last|next|other)\b)[\w'&.-]+)\s+one"
    r"(?:\s*(?:,\s*|\s+)(?:and\s+)?the\s+(?P<c>[\w'&.-]+)\s+one)?", re.I
)
_WRITTEN_IN = ("notepad", "winword", "wordpad", "onenote")
_INTO_TEXT = re.compile(r"(?:write|type|add|put|on the (?:next|last) line|at the (?:end|bottom|top)|delete|change|replace|jot)\b", re.I)
_BACK_HERE = re.compile(r"(?:(?:come|go|get|switch|jump)|(?:bring|take)\s+me)\s+(?:straight\s+|right\s+)?back(?:\s+to\s+(?:this|here|where\s+(?:i|we)\s+(?:am|was|were|are))(?:\s+(?:tab|page|one|site|video|article|e-?mail))?|\s+here)", re.I)
CLOSE_WAIT_S = 1.5  # for a window that was told to close
NAME_WAIT_S = 2.0  # for the box a file's new name goes in
# These open a box that takes the focus from the text: what is typed next is for the box.
OPENS_A_BOX = frozenset({"press+control+f", "press+control+g", "press+control+shift+s", "press+f12"})
CLIPBOARD_NOTICE = "I copied a picture to your clipboard. It replaced what you had copied before."

# Windows Drive types one character per SendInput call with a 15 ms pause
# (keys.rs TYPE_GAP_MS, public #939, #1129): 1,000 characters take about 15 s,
# inside the 30 s the brain waits for a command. A longer line is refused here
# before it gets a command id, and the model is told to split it.
WINDOWS_DRIVE_TYPE_CHARS = 1_000


def type_too_long(cmd: Command, mode: str, platform: str | None) -> str | None:
    """The refusal for a Windows Drive `type` line over
    WINDOWS_DRIVE_TYPE_CHARS characters, else None."""
    if cmd.verb != "type" or mode != "drive" or resolve_platform(platform) != "windows":
        return None
    n = len(cmd.args.get("text", ""))
    if n <= WINDOWS_DRIVE_TYPE_CHARS:
        return None
    return (
        f"type of {n} characters refused: Windows Drive types at most {WINDOWS_DRIVE_TYPE_CHARS} "
        f"characters in one type line. Nothing was typed. Split the text into type lines of at most "
        f"{WINDOWS_DRIVE_TYPE_CHARS} characters each."
    )


def crop_png(frame, a):
    """`copy X Y W H`: that region of `frame` as a base64 PNG with its size,
    clipped to the frame, or None when nothing of it is inside."""
    try:
        img = Image.open(BytesIO(frame.jpeg))
        box = (max(0, a["x"]), max(0, a["y"]), min(img.width, a["x"] + a["w"]), min(img.height, a["y"] + a["h"]))
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            return None
        crop = img.crop(box).convert("RGB")
        buf = BytesIO()
        crop.save(buf, "PNG")
    except Exception:
        return None
    return dict(png=base64.b64encode(buf.getvalue()).decode("ascii"), width=crop.width, height=crop.height)


# Coordinate lines that post no input and read the turn's own frame (the
# brain crops inspect's zoom from it before the client runs the line): a
# screen that changed since cannot make them act on the wrong thing.
READS_ITS_FRAME = frozenset({"inspect"})


def stale(cmd, frame, latest, now):
    if cmd.verb in ELEMENT_REF_VERBS:
        return False  # the client re-reads the element itself before acting
    if cmd.verb in READS_ITS_FRAME:
        return False  # posts no input; its zoom comes from the turn's own frame (public #938)
    point = target(cmd, frame)
    if not point or latest is frame or now - frame.t <= 1.5:
        return False
    if (frame.width, frame.height, frame.meta.get("display")) != (
        latest.width,
        latest.height,
        latest.meta.get("display"),
    ):
        return True
    if cmd.verb == "scroll":
        return False  # it presses nothing, and what it scrolls moves under it
    if frame.jpeg == latest.jpeg:
        return False
    x, y = point["x"], point["y"]
    u, v = cmd.args.get("x2", x), cmd.args.get("y2", y)
    box = (min(x, u) - 8, min(y, v) - 8, max(x, u) + 9, max(y, v) + 9)

    return _decoded(frame.jpeg).crop(box).tobytes() != _decoded(latest.jpeg).crop(box).tobytes()


@lru_cache(maxsize=3)
def _decoded(jpeg: bytes) -> Image.Image:
    """The decoded screenshot. A burst of clicks checks the same two frames
    again and again, and decoding one takes longer than the click itself."""
    with Image.open(BytesIO(jpeg)) as im:
        im.load()
        return im.copy()


def _reported_name(name: str) -> str:
    """A client's held-key name as the gate names it: mouse_left -> mouse,
    ctrl -> control, alt -> option, win -> cmd, rightctrl -> control. A name
    normalize_key does not know stays as sent, lowercased."""
    k = name.strip().lower()
    if k.startswith("mouse"):
        return "mouse"
    return _unside(normalize_key(k) or k)


class WireGate(SafetyGate):
    def __init__(self, session, decider):
        self.s = session
        cfg = session.cfg
        live = session.mode != "dry-run"
        super().__init__(
            decider,
            live=live,
            confirm=self.ask,
            threshold=cfg.risk_threshold,
            timeout_s=cfg.risk_timeout_s,
            # risk_check = "off" only applies to dry runs. In background and
            # drive mode, sends, deletes, purchases, payments and credentials
            # are always risk-checked, whatever the config file says; they ask
            # first unless the user turned confirmations off in the app.
            mode=cfg.risk_check if not live else "mutating",
            confirmations=getattr(session, "confirmations", True),
            platform=getattr(session, "platform", None),
            fast_path=cfg.risk_fast_path,
            confirm_for="email" if getattr(session, "asks_only_for_email", False) else "all",
        )
        # What the line just checked lands on, as the client names it, and
        # where the pointer was last sent.
        self.under: dict | None = None
        self.pressed_at: tuple[int, int] | None = None
        # Why the line just checked was more than the user asked for ("": it was not).
        self.overreach = ""
        self.pressed: list[tuple[str, str, tuple[int, int]]] = []  # what this task's clicks landed on
        self.all_pressed: list[str] = []  # the same, by name, over all parts of the request

        self.held = session.held
        self.line = session.typed_line

    def reported_held(self) -> set[str]:
        """Keys the client says are down (client.state `held`), named as the
        gate names them (mouse_left is the mouse). The Windows and Linux
        clients send ctrl, alt and win, the gate's rules say control, option
        and cmd, so each name goes through normalize_key and loses its side
        (rightctrl is control). A report the gate cannot read counts as every
        modifier held."""
        names = self.s.state.get("held") or []
        if not isinstance(names, list) or not all(isinstance(k, str) for k in names):
            return set(MODIFIER_KEYS)
        return {_reported_name(k) for k in names}

    # The gate's own held set holds only keys it approved; the client
    # reports what is really down. After a desync (a reconnect with cmd
    # still down, the set cleared on Paused or Listening) either can miss a
    # key, so a key either one holds counts: `press delete` under a reported
    # cmd asks like `press cmd+delete`.
    def held_keys(self, held=()):
        return super().held_keys(set(held) | self.reported_held())

    def mouse_held(self, held=()):
        return super().mouse_held(set(held) | self.reported_held())

    async def ask(self, cmd, verdict):
        s = self.s
        key = uuid.uuid4().hex
        await s.label("Waiting for you")
        # A floor on the target names what the line lands on: `press space
        # (button "Delete selected")`, `press #2 (button "OK" in dialog ...)`.
        target = (
            verdict.reason.removeprefix("target is ")
            if verdict.reason.startswith("target is ")
            else (verdict.reason if verdict.reason.startswith("the focused element") else "")
        )
        what = f"{cmd.raw} ({target})" if target else describe_command(cmd)
        if verdict.reason in email_only.QUESTIONS:
            what = verdict.reason
            if name := _window((self.under or {}).get("window"), None):
                what += f" ({name})"
        # A spoken "yes" or "no" answers it too (Session.listen).
        s.confirming = key
        try:
            approved = await s.request(
                key,
                "confirm.request",
                60,
                confirm_id=key,
                cmd_id=s.cmd_id,
                summary=what + (" (held: " + ", ".join(sorted(self.held)) + ")" if self.held else ""),
                countdown_s=60,
            )
        finally:
            if s.confirming == key:
                s.confirming = None
        await s.label("Working")
        return approved is True

    def _inside(self, point) -> bool:
        frame = self.s.ring.newest()
        return frame is not None and 0 <= point[0] < frame.width and 0 <= point[1] < frame.height

    def _game_key(self, cmd):
        """A line of the game command that was said, with that game in front."""
        s = self.s
        task = getattr(s.planning, "task", "") or s.asked_now
        app, window = str(s.state.get("frontmost_app") or ""), str(s.state.get("window_title") or "")
        return game.is_game(app, window) and cmd.as_written in game.lines(task).split("\n")

    async def email_only(self, cmd, v):
        """`confirm_for = "email"`: the question this line needs, if any."""
        s, self.under, self.overreach = self.s, None, ""
        if v.action != "allow" or cmd.verb not in MUTATING or s.mode != "drive":
            return v
        task = getattr(s.planning, "task", "") or s.asked_now
        if self.closes(cmd) and not email_only.asks_to_close(task):
            return Verdict("deny", email_only.NOT_ASKED_TO_CLOSE)
        app, window = str(s.state.get("frontmost_app") or ""), str(s.state.get("window_title") or "")
        if why := email_only.chord_asks_for(self.keys_down(cmd), app, window):
            if why == email_only.SEND and (no := self._unsent(task)):
                self.overreach = no
                return Verdict("deny", no)
            return Verdict("confirm", why)
        a, clicked = cmd.args, False
        if cmd.verb == "type" and _AN_ORDER.match(task) and len(task.split()) > 2 and restraint.plain(a.get("text", "")) == restraint.plain(task):
            self.overreach = "that is what they asked for, not words to type"  # it was once sent off as a comment
            return Verdict("deny", self.overreach)
        if cmd.verb == "type" and self._wrong_sum(task, a.get("text", ""), True):
            self.overreach = "that is no number they said"
            return Verdict("deny", self.overreach)
        if cmd.verb in COORD_VERBS:
            self.pressed_at = (a.get("x2", a.get("x")), a.get("y2", a.get("y")))
        if cmd.verb in ("click", "double", "drag", "release") and self.pressed_at is not None:
            # A button fires where it is let go.
            named = a.get("name", "") if cmd.verb in ("click", "double") else ""
            self.under = await s.under(at=self.pressed_at, name=named)
            if (there := (self.under or {}).get("at")) and self._inside(there):
                # The words the model read are on something else close by: that is what it means.
                a["x"], a["y"] = self.pressed_at = there
                cmd.source = cmd.as_written
                cmd.raw = format_command(cmd)
            clicked = True
            if named and email_only.is_mail(app, window) and email_only.asks_for(
                {"role": "button", "name": named}, app, window
            ):
                why = restraint.not_asked(named, task)
                why = self._unsent(task) or why
                if why.startswith(("the user said not", "the user keeps", "the user did not ask to send")):  # "but don't send it": no need to ask
                    self.overreach = why
                    return Verdict("deny", why)
                return Verdict("confirm", email_only.SEND)
        elif presses_focus(cmd):
            self.under = await s.under(focus=True)
        else:
            return v
        if why := self.too_much(cmd, task, clicked):
            self.overreach = why
            return Verdict("deny", why)
        why = email_only.asks_for(self.under, app, window, task if clicked else "")
        if why == email_only.SEND and email_only.is_mail(app, window) and (no := self._unsent(task)):
            self.overreach = no
            return Verdict("deny", no)
        return Verdict("confirm", why) if why else v

    def _wrong_sum(self, task, entry, whole) -> bool:
        """Digits for a calculator that are in none of the user's numbers."""
        planning = self.s.planning
        if str(self.s.state.get("frontmost_app") or "").lower().removesuffix(".exe") not in CALCULATORS or getattr(planning, "_certain", False):
            return False
        said = f"{task} {getattr(planning, '_their_words', '')}"
        return bool(restraint.strange_number(said, getattr(planning, "on_screen", ()), entry, whole))

    def _unsent(self, task) -> str:
        """Why this email is not to be sent, not even after asking."""
        planning = self.s.planning
        said = "\n".join((getattr(planning, "_their_words", ""), self.s.asked_now or "", task))
        if plainly.keeps_it_back(said):
            return "the user keeps this email back"
        wrote = any(re.match(r"(?:type|paste)\b", c) for c in getattr(planning, "confirmed", ()))
        if not wrote and plans.START_REPLY.fullmatch(restraint.bare(task).rstrip(" .!?")):
            return "the user did not ask to send it"  # "reply to Dana", with nothing written yet
        return ""

    again = False  # the last press was one that had been made already

    def too_much(self, cmd, task, clicked) -> str:
        """Why this press is more than the user asked for, or ""."""
        under = self.under or {}
        role, name = under.get("role") or "", under.get("name") or ""
        if not name and clicked:
            name = cmd.args.get("name", "")
        if why := restraint.not_asked(name, task, role or "button"):
            return why
        if clicked:
            key = restraint.calculator_key(name)
            run = "".join(restraint.calculator_key(p) or " " for p in self.all_pressed).rpartition(" ")[2]
            if key and self._wrong_sum(task, run + key, False):
                return "that is no number they said"
        if clicked and restraint.throws_all_out(name, task):
            return "the user wants some of them left"
        if clicked and restraint.refused(name, getattr(self.s.planning, "_their_words", "")):
            return f'the user said not to press "{name[:60]}"'
        if clicked and restraint.another_one(name, getattr(self.s.planning, "_their_words", "") or task, self.all_pressed):
            return "the user did not name this one"
        if clicked and restraint.pressed_already(name, getattr(self.s.planning, "_their_words", "") or task, self.all_pressed):
            return f'"{name[:60]}" was pressed already'
        rows, app = getattr(self.s.planning, "on_screen", ()), str(self.s.state.get("frontmost_app") or "")
        if clicked and self.pressed_at and not email_only.asks_to_close(task):
            if restraint.closes_window(name, self.pressed_at, rows, app):
                return "the user did not ask to close a window"
        if clicked and self.pressed_at and (side := plans.WHICH_SIDE.search(task)) and restraint.closes_window(name, self.pressed_at, rows, app):
            frame = self.s.ring.newest()
            if frame is not None and plans.side_of(rows, frame.width) not in ("", (side["a"] or side["b"]).lower()):
                return "that is the window on the other side"
        if clicked and restraint.one_step(task) and restraint.wrong_way(name, task):
            return "it is that way already"
        if clicked and restraint.another_switch(name, role, task, self.pressed):
            return f'the user did not ask for "{name[:60]}"'
        if clicked and cmd.verb in ("click", "double") and "name" in cmd.args and self.pressed_at:
            x, y = self.pressed_at
            again = [
                p for p in self.pressed
                if p[1] == name and abs(p[2][0] - x) <= 40 and abs(p[2][1] - y) <= 40 and role not in ("field", "combobox")
            ]
            self.again = bool(again)
            if again and (most := restraint.steps_asked(task)) and len(again) >= most:
                return f'"{(name or "that spot")[:60]}" was pressed as often as they asked'
            if again and not restraint.may_repeat(task) and (restraint.one_step(task) or again[-1] is self.pressed[-1]):
                return f'"{(name or "that spot")[:60]}" was pressed already'
        return ""

    kept = ""  # why a line of this task was refused by `kept_open`

    async def kept_open(self, cmd) -> str:
        """Why this line would close something the user wants to stay open
        (brain/keep.py), asked of the computer itself just before it runs."""
        them, s = keep.entries(), self.s
        if not them or cmd.verb not in MUTATING and cmd.verb != "release":
            return ""
        app, window = str(s.state.get("frontmost_app") or ""), str(s.state.get("window_title") or "")
        keys, a = self.keys_down(cmd), cmd.args
        if not keep.may_matter(cmd.verb, a, keys, app, them):
            return ""
        at = (a.get("x", a.get("x1")), a.get("y", a.get("y1"))) if cmd.verb in COORD_VERBS else None
        under = await (s.under(at=at) if at and at[0] is not None else s.under(focus=True)) or {}
        seen = [(under.get("app") or app, under.get("window") or window), (app, window)]
        for app_, window_ in dict.fromkeys(seen):
            for name in dict.fromkeys((under.get("name") or "", a.get("name") or "")):
                if why := keep.refuses(cmd.verb, a, keys, app_, window_, under.get("role") or "", name, getattr(s.planning, "on_screen", ()), them):
                    return why
        return ""

    async def finalize(self, cmd, v):
        v = self.ordered_verdict(cmd, v)
        s = self.s
        if v.action == "confirm" and self._game_key(cmd):
            # A game shows no focused element to check: these keys are the
            # ones the spoken command stands for, and nothing else.
            v = Verdict("allow", "")
        if self.confirm_for == "email":
            v = await self.email_only(cmd, v)
        if v.action != "deny" and (why := await self.kept_open(cmd)):
            self.overreach = self.kept = why
            v = Verdict("deny", why)
        await s.emit(
            "computer.safety.finished",
            cmd_id=s.cmd_id,
            outcome="block" if v.action == "deny" else v.action,
            risk=v.risk,
            reason=v.reason,
        )
        return await super().finalize(cmd, v)


class DryRunOnly(ValueError):
    """A scripted (fake:) planner asked to act outside dry-run."""

    MESSAGE = (
        "The Demo model is scripted and runs in dry-run only. "
        "Switch to Dry-run, or pick a real model for Background or Drive."
    )

    def __init__(self, message: str = MESSAGE):
        super().__init__(message)


# How the apps name each keyed vendor (Settings > Models).
VENDOR_NAMES = {
    "openrouter": "OpenRouter",
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "gemini": "Gemini",
    "deepseek": "DeepSeek",
    "vercel": "Vercel AI Gateway",
    "typesafe": "Typesafe",
}


class MissingKey(ValueError):
    """The chosen model needs an API key that is not set (code `missing_key`).

    The message leads with "No key for <provider>." so it survives the Mac
    overlay's 40 characters."""

    def __init__(self, vendor: str, env: str, platform: str | None = None):
        """`platform`: the client's, from session.create (the Mac app sends none)."""
        self.vendor, self.env = vendor, env
        name = VENDOR_NAMES.get(vendor, vendor)
        if os.environ.get("FREEFALL_APP_KEYS") is not None:
            # Freefall.app started this brain (cli.APP_KEYS_ENV) and strips
            # inherited keys from it: a variable would never reach it.
            super().__init__(f"No key for {name}. Paste it in Settings > Models.")
        elif platform == "windows":
            # The Windows client has no settings screen. The brain keeps the
            # user's environment, and setx keeps the key for every later start.
            super().__init__(f"No key for {name}. Run setx {env} <your key> in a terminal, then start Freefall again.")
        elif platform == "linux":
            super().__init__(f"No key for {name}. Run export {env}=<your key>, then start Freefall from that terminal.")
        else:
            super().__init__(f"No key for {name}. Add it in Settings > Models, or export {env}=<your key>.")


SCRIPTED_VENDORS = {"fake"}


def scripted(spec: str | None) -> bool:
    """True for providers that replay a fixed script instead of looking at the screen."""
    return (spec or "").partition(":")[0].strip().lower() in SCRIPTED_VENDORS


class WireSink(Executor):
    def __init__(self, session, scripted=False):
        super().__init__(DryRunBackend(), session.clock)
        self.s = session
        # Set when a scripted planner drives this sink: its lines never leave dry-run.
        self.scripted = scripted
        self.clipboard_said = False
        # The brain's stop check (SessionBrain sets it): asked again after the
        # last await before a line is posted.
        self.stopping = lambda: False
        self.releasing = lambda: False

    async def execute(self, cmd, frame):
        s = self.s
        if self.scripted and not s.scripted_ok(s.mode):
            return ExecResult(cmd, error="dry_run_only")
        if s.mode == "guide" and cmd.verb not in GUIDE_VERBS:
            # The brain refuses these first; this holds even if a caller skips it.
            return ExecResult(cmd, error="guide_mode: Guide never acts")
        if cmd.verb == "say":
            await s.emit("say", text=cmd.args["text"])
        if cmd.verb == "task":
            await s.publish_tasks()
        if s.local:
            s.sent_cmd_id = s.cmd_id  # runs here, in the brain: not withdrawn
            res = await super().execute(cmd, frame)
            if cmd.verb == "scroll" and res.error is None:
                s.last_scroll = (s.clock.now(), cmd.args["dx"], cmd.args["dy"])
            return res
        s.validate_mode(s.mode)
        if stale(cmd, frame, s.ring.newest(), s.clock.now()):
            return ExecResult(cmd, error="stale_target")
        if cmd.verb == "inspect":
            await s.emit("ink.draw", shape="rect", params=cmd.args, color="#4285ff", ttl_ms=1200)
        line = cmd.raw
        planning = getattr(s, "planning", None)  # test stand-ins may have none
        task = planning.task if planning is not None else ""
        if cmd.verb in draw.KEEPABLE and not cmd.args.get("keep") and draw.asks_to_draw(task):
            # The user asked for this drawing: it stays until they clear it.
            line += " keep"
        item = dict(
            cmd_id=s.cmd_id,
            line=line,
            seq=frame.seq,
            frame_seq=frame.seq,
            mode=s.mode,
        )
        if point := target(cmd, frame):
            item["target"] = point
        if cmd.verb == "copy":
            # The picture is cut from the frame the model looked at, so it is
            # exactly what it asked for and nothing the client did not send.
            image = crop_png(frame, cmd.args)
            if image is None:
                return ExecResult(cmd, error="bad_command: nothing to copy in that region")
            item["image"] = image
        if cmd.verb in ELEMENT_REF_VERBS:
            if cmd.args.get("table") is None:
                return ExecResult(cmd, error="no element table")
            # The client resolves #N in this table and re-reads the element.
            item["element"] = dict(table=cmd.args["table"], n=cmd.args["el"])
            if cmd.args.get("ax_only"):
                # The line took the gate's fast path: no click or keys at the
                # element's centre if AX focus fails (ax_focus_failed).
                item["ax_only"] = True
        decided = s.clock.now()
        await s.label("Working")
        if self.stopping():
            # A stop or interrupt landed while the label went out: post nothing.
            return ExecResult(cmd, error=STOPPED_BEFORE_SEND)
        if cmd.verb != "release" and not self.releasing() and s.frame_hold(frame) is not None:
            # A hold can arrive during the gate, confirmation or label. Even
            # after recovery this line still belongs to its pre-hold frame.
            return ExecResult(cmd, error=s.held_message())
        if cmd.verb in MUTATING and (gate := getattr(planning, "gate", None)) is not None and hasattr(gate, "kept_open") and (why := await gate.kept_open(cmd)):
            return ExecResult(cmd, error=f"kept_open: {why}")  # however it came here
        s.sent_cmd_id = s.cmd_id
        reply = await s.request(s.cmd_id, "computer.commands", 30, cmds=[item])
        if not reply or reply.get("ok") is not True:
            return ExecResult(cmd, error=(reply or {}).get("error") or "no acknowledgement")
        if cmd.verb in MUTATING:
            acked = s.clock.now()
            s.acted.append((acked, cmd.verb, cmd.raw))
            s.action_times.append(
                dict(
                    line=cmd.raw,
                    frame_t=frame.t,
                    decided_t=decided,
                    posted_t=client_to_session(reply.get("at"), s.ring.newest()),
                    acked_t=acked,
                )
            )
        if cmd.verb == "copy" and s.mode != "dry-run" and not self.clipboard_said:
            # The picture replaced whatever the user had copied: say so, once per task.
            self.clipboard_said = True
            await s.emit("say", text=CLIPBOARD_NOTICE)
        if cmd.verb == "scroll":  # "again" / "a little more" repeat it (instant.py)
            s.last_scroll = (s.clock.now(), cmd.args["dx"], cmd.args["dy"])
        at = reply.get("at")
        client_t = (
            float(at) if isinstance(at, (int, float)) and not isinstance(at, bool) and math.isfinite(at) else None
        )
        result = ExecResult(cmd, posted_t=s.clock.now(), posted_client_t=client_t)
        observed = reply.get("observed")
        if cmd.verb == "open" and isinstance(observed, dict) and observed.get("open") in OPEN_KINDS:
            result.opened_kind = observed["open"]
        if cmd.verb == "open" and s.mode == "drive" and isinstance(observed, dict):
            display = observed.get("opened_app")
            if isinstance(display, str) and display.isprintable() and len(display) <= 256:
                result.opened_app = display
        return result


# Client refusals the planner can work around. Nothing was posted for any of
# them, so another turn is safe. A safety denial, a failed post or anything
# unknown still stops the task, and so does every refusal in Drive mode, where
# the real pointer and keyboard are in play.
# What a client's `observed.open` may say an `open` opened (docs/PROTOCOL.md).
OPEN_KINDS = frozenset({"app", "folder", "url", "draft"})

RECOVERY_HINTS = {
    "no_target_app": 'no app is receiving input yet. Write open "App name" for the app you need, or click '
    "inside one of its windows first; system-wide shortcuts such as Spotlight do not work here.",
    "open_not_found": "no app or folder has that name on this computer. Use the exact app name, or do the job "
    "in an app that is already open.",
    "off_target_app": "this session is limited to one app, so another app or a folder cannot be opened. Do the "
    "task inside the shared app, or tell the user with say what you need them to share.",
    "element_disabled": "that element is disabled right now. Look at the screenshot for what must happen first.",
    "off_target_element": "that element is not in the app you are working in. Use the elements listed this turn.",
    "background_focus": "focusing that element would bring its app to the front, which Background mode never "
    "does. Click it by its position, or type into it with type #N; if it really needs focus, say so with say "
    "and ask the user to switch to Drive mode.",
}
MAX_RECOVERIES = 2  # refusals in a row before the task stops
FOCUS_REPORT_LAG_S = 1.2  # a client.state this long after a focus move reflects it


def _cmd_serial(cmd_id) -> int:
    """c_000000000012 -> 12; 0 for anything else (no command run yet)."""
    if isinstance(cmd_id, str) and cmd_id.startswith("c_") and cmd_id[2:].isdigit() and len(cmd_id) <= 24:
        return int(cmd_id[2:])
    return 0


def recoverable(error, mode):
    """The planner hint for a client refusal it may recover from, else None."""
    if not isinstance(error, str) or mode not in ("background", "dry-run"):
        return None
    return RECOVERY_HINTS.get(error.split(":")[0].strip())


def client_to_session(at, frame):
    """A client-clock time on the session clock, offset by the newest frame
    (its client timestamp vs when it reached the brain; on loopback the
    upload time, a few ms, is the error). None without both."""
    client_ts = frame.meta.get("client_ts") if frame is not None else None
    if not isinstance(at, (int, float)) or not isinstance(client_ts, (int, float)):
        return None
    return at + (frame.t - client_ts)


# The Windows Start menu and its search, by executable: a click or Return in
# them opens something else.
# Buttons that stay pressed: a second press takes the first one back.
_KEEPS_ON = re.compile(r"(?:like|dislike|save|bookmark|follow|subscribe|star|pin|shuffle)\b", re.I)
LINK_WAIT_S = 1.2  # a link pressed on a fresh page shows something by then
LOOK_BELOW = 8  # windows of a page
CHECKS = (
    "A helper works on a computer for a user. You check its next click. Answer yes when pressing that button does what the user asked or is clearly the "
    "way there (a menu that holds it). Answer no when it does something else. Answer only yes or no."
)
OPENS_S, PROMPT_S = 6.0, 0.7
_BROWSER_CALLED = {"chrome": "chrome", "msedge": "edge", "firefox": "firefox", "brave": "brave", "opera": "opera"}
_A_TAB = re.compile(r"(?i)(?:(?:go|get|come|take\s+me|bring\s+me)\s+(?:back\s+)?(?:in)?to|(?:switch|change|return)\s+(?:back\s+)?to|open|show(?:\s+me)?|bring\s+up|find|click(?:\s+on)?)\s+(?:the|my)\s+(?P<what>\S.*?)\s+tab")
STANDS_STILL_S = 1.0  # a page of results that shows nothing new
MENU_WAIT_S = 1.0  # for the menu of a player
TYPES_AT_ONCE = 900  # one `type` takes 1000 characters
SLIDES_OPEN_S = 20.0  # PowerPoint takes its time
MOST_NUMBERS = 20  # buttons of one name that get a number
SAYS_WHICH_S = 45.0  # for this long a number is the answer to "which one"
MOST_ICONS = 64
SEEKS_WINDOWS = 40  # of a page, for "scroll until you see the comments"
SCROLLS_ON_S = 100.0  # one "keep scrolling"
END_OF_PAGE_S = 2.0  # the wheel turns and the picture stands still
IN_VIEW = "You look at a screen for the user. Answer only yes or no."
CALCULATORS = frozenset({"calculatorapp", "calculator", "calc", "win32calc"})
LAUNCHERS = frozenset({"searchhost", "searchapp", "startmenuexperiencehost"})


def _window(app, title) -> str:
    """`chrome "YouTube - Google Chrome"`: app text, on one plain line."""
    app, title = (" ".join(str(v or "").split())[:120].replace('"', "'") for v in (app, title))
    if app.lower() == "explorer" and title in ("", "Program Manager"):
        return ""  # the desktop itself
    return f'{app} "{title}"' if app and title else app or (f'"{title}"' if title else "")


class SessionBrain(Brain):
    recording: Recording | None = None
    _recoveries = 0
    _launched = None  # the last action was a click or Return in LAUNCHERS: the windows open then (`arriving`)
    _last_front = None  # the last window in front that was no launcher
    stops_on_refused_line = False  # _dispatch below stops or recovers on each line

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if isinstance(self.executor, WireSink):
            self.executor.stopping = self._stopping
            self.executor.releasing = lambda: self._releasing

    def frontmost_app(self):
        """The client's last report (client.state); None in Private mode when
        another app is in front, or before the first report."""
        name = self.executor.s.state.get("frontmost_app")
        return name if isinstance(name, str) else None

    def screen_state(self):
        """The window in front and the other open ones, as the client reported
        them after the newest frame (client.state `window_title`, `windows`)."""
        state = self.executor.s.state
        if "windows" not in state:
            return ""
        if (self.frontmost_app() or "").lower() not in LAUNCHERS:
            self._last_front = self._front_window()
        lines = [f"In front NOW: {_window(state.get('frontmost_app'), state.get('window_title')) or 'the desktop'}"]
        others = state.get("windows")
        others = [_window(w.get("app"), w.get("title")) for w in others if isinstance(w, dict)] if others else []
        others = [w for w in others if w][:8]
        lines.append("Other open windows: " + ("; ".join(others) if others else "none"))
        return "\n".join(lines)

    def arriving(self):
        """The Start menu or the search box took the last action (it opens an
        app) and that app's window is not in front yet. The menu closes first
        and shows what was behind it, so the same windows with the same one in
        front as before the menu mean: still on its way."""
        if self._launched is None or "windows" not in self.executor.s.state:
            return False
        if (self.frontmost_app() or "").lower() in LAUNCHERS:
            return True
        return self._open_windows() == self._launched and self._front_window() == self._last_front

    def _front_window(self):
        state = self.executor.s.state
        return state.get("frontmost_app"), state.get("window_title")

    def _open_windows(self):
        """Every open window, the one in front too: that one is no "other
        window" until the Start menu is in front of it."""
        rows = self.executor.s.state.get("windows")
        out = {(w.get("app"), w.get("title")) for w in rows or () if isinstance(w, dict)}
        if any(self._front_window()) and (self.frontmost_app() or "").lower() not in LAUNCHERS:
            out.add(self._front_window())
        return frozenset(out)

    def notes_app(self):
        """The target app when the session has one (input goes only there),
        else the app the client reports in front."""
        return self.executor.s.target_app or self.frontmost_app()

    def clicks_keep_app(self):
        """Keys go to the target's process whatever a click hits: Background
        mode with a target app, or Private capture (Drive posts keys to the
        target's pid there). In Drive with Screen capture, or without a
        target, keys follow the app in front or the app last pointed at, and a
        click on a covered part of a window moves them."""
        s = self.executor.s
        return bool(s.target_app) and (s.mode == "background" or bool(s.private_capture))

    async def front_bundle(self):
        """The bundle id the client reports for the app input goes to
        (client.state `frontmost_bundle`: in Private mode the target's, only
        while it is in front). Trusted only from a report whose focus was read
        after the last command this session sent finished (`after_cmd` is that
        command): an older one may name Notes while a scroll since sent keys
        to Slack (a move or scroll does not mark focus as moved). No report
        that fresh: None, and Return asks.

        Windows clients send no bundle id: their front app is named by its
        executable (`frontmost_app`, read from the process), as "exe:notepad"."""
        s = self.executor.s
        bundle = s.state.get("frontmost_bundle")
        app = s.state.get("frontmost_app")
        if bundle is None and getattr(s, "platform", None) == "windows" and isinstance(app, str) and app.strip():
            bundle = "exe:" + app.strip().lower().removesuffix(".exe")
        if not isinstance(bundle, str) or len(bundle) > 255 or self.client_focus() is None:
            return None
        focus = s.state.get("ax_focus")
        if not isinstance(focus, dict) or _cmd_serial(focus.get("after_cmd")) != s.serial:
            return None
        return bundle

    def _note_focus_moved(self):
        # Kept on the session, not this brain: each task (and each Insert)
        # gets a new brain, and the client's report may predate any of them.
        super()._note_focus_moved()
        s = self.executor.s
        s.focus_moved_t = self._focus_moved_t
        s.focus_moved_serial = s.serial

    def client_focus(self):
        """The focused element of the target app (the frontmost app without
        one) from the client's last client.state `ax_focus`: {role, title,
        context?}, where context is the title and text of the dialog around
        it. Untrusted app text, read only by the safety gate.

        None when the report may predate the last line that moved focus.
        `after_cmd` names the last command the client had run when it started
        reading focus; a focus-moving line with a later id makes the report
        stale however recently it arrived (a slow read reports old focus).
        A report without `after_cmd` counts only before any line moved focus.
        Also, a report counts only once it arrived FOCUS_REPORT_LAG_S after
        that line ran."""
        s = self.executor.s
        if getattr(s, "state_t", 0.0) < getattr(s, "focus_moved_t", 0.0) + FOCUS_REPORT_LAG_S:
            return None
        f = s.state.get("ax_focus")
        if not isinstance(f, dict):
            return None
        after = _cmd_serial(f.get("after_cmd"))
        if after < getattr(s, "focus_moved_serial", 0) or after > s.serial:
            # Older than the last focus move, or naming a command this
            # session never sent (c_999999999999): not a report to trust.
            return None
        role, title, context = (_clean_text(f.get(k)) for k in ("role", "title", "context"))
        if not role:
            return None
        el = {"role": role[:64]}
        if title:
            el["title"] = title
        if context:
            el["dialog"] = context
        return el

    async def _dispatch(self, cmd, timing, frame, assessment=None, plan=None):
        if cmd.verb == "point" or self.refuses(cmd):
            # Not sent to the client: the pointer lane returns lines, and each
            # one comes back through this method (cmd id, gate, client ack).
            # Guide mode refuses acting lines before they get a command id.
            return await Brain._dispatch(self, cmd, timing, frame, assessment, plan)
        s = self.executor.s
        if (self.interrupted.is_set() or self.killswitch.stopped) and not self._releasing:
            self._not_run(cmd)
            if assessment:
                assessment.cancel()
            return
        if self.refuses_draw(cmd, timing, assessment):
            return  # over a limit or not drawable on this client: no command id, the run goes on
        if self.skips_past_stroke_limit(cmd, timing, assessment):
            return  # past this turn's mouse-drawing limit: no command id, the run goes on next turn
        if self.refuses_long_type(cmd, timing, assessment):
            return  # too long for Windows Drive: no command id, the model splits it next turn
        if not s.local:
            self.executor.held.keys = list(s.state.get("held", []))
        self.gate.overreach = ""
        s.serial += 1
        s.cmd_id = f"c_{s.serial:012d}"
        # Where the line will act, so the overlay can fly there while the gate
        # decides (feedback only: nothing is posted before the gate allows it,
        # and a denied or stopped line never reaches the client).
        preview = target(cmd, frame) if cmd.verb in MUTATING and cmd.verb != "copy" and s.mode != "guide" else None
        cmd_id = s.cmd_id
        if preview:
            await s.emit("computer.safety.started", cmd_id=cmd_id, target=preview, frame_seq=frame.seq)
        else:
            await s.emit("computer.safety.started", cmd_id=cmd_id)
        try:
            await super()._dispatch(cmd, timing, frame, assessment, plan)
        finally:
            if preview and s.sent_cmd_id != cmd_id:
                # It showed where it would act but never went out (blocked,
                # declined, stale target, repeat guard, stopped): the client
                # takes the overlay back instead of leaving it on that target.
                with suppress(Exception):
                    await s.emit("computer.safety.finished", cmd_id=cmd_id, withdrawn=True)
        timing.extra["cmd_id"] = s.cmd_id
        self._landed(cmd, timing)
        await self.report(timing)
        if timing.extra.get("repeat_skipped") or timing.extra.get("skipped"):
            # The repeat guard skipped it, or a stop landed while it was gated
            # and it was never sent: the stop or interrupt already in force
            # decides what happens next.
            return
        error = timing.extra.get("error")
        if why := self.gate.overreach:
            # More than the user asked for: not pressed, and nothing after it in
            # this reply runs. The run ends if the task was done before it.
            self._overreach, self._turn_cut = why, True
            self.feedback.append(
                f"{cmd.as_written} did not run: {why}. Write done if the task is done, else take something else from the list."
            )
            return
        if error and (cmd.verb in draw.ALL_DRAW_VERBS or cmd.verb in READS_ITS_FRAME):
            # A drawing the client could not show (over a password field, too
            # many on screen, drawing paused), or an inspect the client failed:
            # the model gets the feedback line, nothing was acted on, the run
            # goes on. Interrupting here dropped the turn's `done` (public #938).
            return
        if error or timing.extra.get("verdict") == "deny":
            self._done_summary = None
            # A previous click may have succeeded. Its screen cannot verify the refused step.
            self._refused_turn = True
            self.interrupt("command rejected")
            if error == "stale_target":
                if not await s.ring.wait_for(lambda f: f.seq > frame.seq, 5):
                    self.killswitch.trigger("no fresh frame")
            elif (hint := recoverable(error, s.mode)) and self._recoveries < MAX_RECOVERIES:
                # The client refused the line and posted nothing: tell the
                # planner why and let it try another way on the next turn.
                self._recoveries += 1
                self.feedback.append(f"{cmd.raw} did not run ({error.split(':')[0]}): {hint}")
            else:
                self.killswitch.trigger("command failed or denied")
        elif cmd.verb == "note":
            await s.publish_tasks()
        elif cmd.verb in MUTATING:
            self._recoveries = 0
            self._followed(cmd)
            opens = cmd.verb in ("click", "double") or (cmd.verb == "press" and "return" in cmd.args["keys"])
            # The client's report may be from before the menu opened: the field
            # the name was typed in says it too.
            launches = opens and (
                (self.frontmost_app() or "").lower() in LAUNCHERS or self._in_start or self._launcher_pressed(cmd)
            )
            self._in_start = self._in_start and not launches
            self._launched = self._open_windows() if launches else None
            if launches and cmd.verb != "press":
                self._last_front, self._opening = self._front_window(), True
            if self.recording is not None and timing.extra.get("verdict") in ("allow", "confirm"):
                hit = None
                if cmd.verb in COORD_VERBS:
                    x, y = ("x1", "y1") if cmd.verb == "drag" else ("x", "y")
                    hit = self._hit(cmd.args[x], cmd.args[y])
                self.recording.acknowledge(cmd, hit)

    # -------------------------------------------- the lines of one reply in turn
    on_screen: list = ()  # all of `shown`, before it is cut to size
    _last_role = ""  # what the last click landed on, or what had focus at the last Return
    _last_line = ""  # the verb (and key) of the last action
    _opening_was = False
    _focus_role = ""  # of what has the keyboard focus
    _focus_name = _focus_app = ""
    _certain = False  # the lines of this step were not the model's
    _key_asked = False  # this step was one key or a scroll the user named
    _went = ""  # the address the step before went to
    _on_target = False  # the last click landed on what the line names
    _opening = False  # the last Return sent something off: the screen it leads to was not seen yet

    async def read_screen(self):
        s = self.executor.s
        self._opening_was, self._opening = self._opening, False
        start = self.clock.now()
        closing, self._closing = self._closing, None
        while closing and self._front_window() == closing and self.clock.now() - start < CLOSE_WAIT_S and not self._stopping():
            await asyncio.sleep(0.05)
        rows = restraint.tidy(await s.seen()) if hasattr(s, "seen") else []
        start = self.clock.now()
        left, self._left = self._left, None
        self._moved_on = left is not None or self._moved_on and self.did_before and not self.confirmed[self._part_from :]
        if left is not None:
            # The page before stays on the screen until the new one is there:
            # what comes next must not be done to it.
            while self._same_page(left, rows) and self.clock.now() - start < left[2] and not self._stopping():
                await asyncio.sleep(0.1)
                rows = restraint.tidy(await s.seen())
            start = self.clock.now()
        most = PAGE_WAIT_S if self._opening_was else PAGE_WAIT_S / 2
        self.on_screen = rows
        while self._loading(rows) and not self._leads_away() and not self._is_there(rows) and self.clock.now() - start < most and not self._stopping():
            await asyncio.sleep(0.1)
            rows = self.on_screen = restraint.tidy(await s.seen())
        self.on_screen, self.shown = rows, restraint.relevant(rows, self.task)
        self.switches = dict(getattr(s, "seen_on", {}))
        focus = await s.under(focus=True) if rows else None
        self._focus_role, self._focus_name = (focus["role"], focus["name"] or "") if focus else ("", "")
        self._focus_app = (self.frontmost_app() or "").lower()
        if self._first is None:
            self._first = self._screen()
        self.typing_goes = (
            f'{focus["role"]} "{focus["name"][:60]}"' if focus and focus["role"] in ("field", "combobox") else ""
        )

    _moved_on = False  # the step before this one opened a page
    _closing = None  # the window that was told to close
    _pressed_early = False  # the last click was on such a page
    _left = None  # (window title, names on the page, seconds): what a Return or a link just left behind

    def _leaves(self, seconds):
        if (self.frontmost_app() or "").lower() in restraint.BROWSERS:
            self._left = (self._front_window()[1], self._on_page(self.on_screen), seconds)

    def _on_page(self, rows):
        bar = next((r for r in rows if restraint._BAR.search(r[1])), None)
        return {r[1] for r in rows if r[0] != "taskbar" and (bar is None or r[3] > bar[3] + 30)}

    def _same_page(self, left, rows):
        if self._front_window()[1] != left[0]:
            return False
        was, now = left[1], self._on_page(rows)
        return not was or len(was & now) > 0.6 * len(was)

    def _leads_away(self):
        """The request does not need this page: "google blue whales" on an
        empty tab. A page they asked for a moment ago is let in first: going
        on in the same tab at once would mean it never came."""
        same = "" if self._moved_on and self.did_before else "l|"
        return re.match(rf"press (?:ctrl\+(?:{same}t|w|shift\+[ntw])|win|alt\+f4)\n", plans.lines(self.task, self._screen())) is not None

    def _is_there(self, rows):
        """What the request needs of this page is on it already: Google's own
        page is little more than a box to search in."""
        m = re.match(r"click (\d+) (\d+) ", "" if self._moved_on else plans.lines(self.task, self._screen()))
        bar = next((r for r in rows if restraint._BAR.search(r[1])), None)
        return m is not None and bar is not None and any((r[2], r[3]) == (int(m[1]), int(m[2])) and r[3] > bar[3] + 30 for r in rows)

    def _loading(self, rows):
        """The page is not there yet: the browser in front shows its own bar
        and nothing below it (a browser also names what is on its page only
        from a second after it was first asked)."""
        if (self.frontmost_app() or "").lower() not in restraint.BROWSERS:
            return False
        bar = next((r for r in rows if restraint._BAR.search(r[1])), None)
        below = [r for r in rows if r[0] != "taskbar" and bar is not None and r[3] > bar[3] + 30]
        if any(r[0] in ("field", "combobox") for r in below) and re.match(r"(?:Google|New Tab|Bing) - ", str(self._front_window()[1] or "")):
            return False  # there is not much more than the box on such a page
        if bar is None:
            return False
        voice, title = getattr(self.executor.s, "voice", {}), str(self._front_window()[1] or "")
        if not self._opening_was and (voice.get("loaded") == title or self._to_scroll()):
            return False  # scrolled down to where it is all text, or only the wheel is wanted
        if len(below) + len(getattr(self.executor.s, "nameless", ())) < 2:
            return True
        voice["loaded"] = title
        return False

    async def _in_steps(self, task):
        """The steps the model cuts a long request into, for `parts`."""
        if not self.cfg.named or not self._on_this_computer() or plans.IN_THE_MAIL in task:
            return task
        known = self.executor.s.voice.setdefault("steps", {})
        for step in self.parts(task):
            if step not in known and splitting.worth(step):
                while len(known) >= 20:
                    known.pop(next(iter(known)))
                known[step] = splitting.steps(step, await self._ask(splitting.question(step), 300))
                self._log("steps", of=step[:200], steps=known[step])
        return task

    def parts(self, task):
        known = getattr(self.executor.s, "voice", {}).get("steps") or {}
        steps = [one for step in self._by_the_rules(task) for one in ([p for s in known[step] for p in plans.parts(s)] if known.get(step) else [step])]
        steps = self._with_the_program(steps)
        for i, (a, b) in enumerate(zip(steps, steps[1:])):
            if m := _FOR_A_NOTE.fullmatch(f"{restraint.bare(a).rstrip(' .')} and {restraint.bare(b).rstrip(' .!?')}"):
                return [*steps[:i], f"{READ_FOR_NOTE} {m['what']}", "open notepad", WRITE_WHAT_WAS_READ, *steps[i + 2 :]]
        return steps

    def _with_the_program(self, steps):
        """"Make a slide show about dogs": the program it is made in comes first."""
        out, where = [], slides.in_one(*self._front_window()) if hasattr(self, "executor") else ""
        for step in steps:
            show = slides.asks(step)
            if re.match(r"(?i)open\s+(?:up\s+)?(?:microsoft\s+)?power\s?point$", restraint.bare(step).rstrip(" .!?")):
                where = "powerpoint"
            if model3d.asks(step) and not (out or str(self._front_window()[0] or "").lower().removesuffix(".exe") in restraint.BROWSERS):
                out.append("open chrome")
            if show and show.topic and not show.one and (not where or show.google and where != "google"):
                where = "google" if show.google else "powerpoint"
                out.append("go to slides.new" if show.google else "open powerpoint")
            out.append(step)
        return out

    def _of_the_work(self, task):
        """Words for the 3D model or the slides in front: "add a dog" is no
        text to write there."""
        if not hasattr(self, "executor"):
            return False
        voice, (app, title) = getattr(self.executor.s, "voice", {}), self._front_window()
        scene = voice.get("scene")
        if scene and (model3d.in_front(title) or time.monotonic() - voice.get("scene at", -1000.0) < model3d.LOADS_S):
            if model3d.changed(task, scene) or model3d.turns(task) or model3d.saves(task):
                return True
        where = slides.in_one(app, title or "")
        return bool(where and slides.lines(task, where, title or "", []))

    def _by_the_rules(self, task):
        if self._of_the_work(task):
            return [task]
        if m := terminal.OPENS_AND.fullmatch(restraint.bare(task).rstrip(" .!?")):
            return [f"open {terminal.NAMES[m['app'].lower()]}", m["what"]]
        if (want := terminal.asks(task)) and want.what:
            in_front = terminal.is_one(self._front_window()[0] or "") if hasattr(self, "executor") else False
            return [*([] if in_front else [f"open {want.app or 'powershell'}"]), f"run the command {want.what}"]
        if self._game_lines(task):
            return [task]  # "walk forward and jump" is one thing
        there, among, wanted = task.partition(plans.IN_THE_MAIL)
        if among:
            steps = [there, *plans.parts(wanted)]
            self._shorter, self._whole = True, wanted
            return steps
        app = (self.frontmost_app() or "").lower().removesuffix(".exe")
        task = self._of_what_is_open(task, app)
        steps = plans.parts(chords.name_the_file(task) if app == "explorer" else task)
        if m := _FOR_A_NOTE.fullmatch(restraint.bare(task).rstrip(" .!?")):
            if app in restraint.BROWSERS and not self._in_mail():
                return [f"{READ_FOR_NOTE} {m['what']}", "open notepad", WRITE_WHAT_WAS_READ]
        if task == plans.MAIL_IN_A_NOTE:
            return [f"{READ_FOR_NOTE} who the open email is from, its subject and its text", "open notepad", WRITE_WHAT_WAS_READ]
        if sites.asks_what_is_left(restraint.bare(task).rstrip(" .!?")) and " - YouTube" in str(self._front_window()[1] or ""):
            return [sites.READ_THE_TIME]
        if steps[:2] == ["copy this", "search google for what i copied"] and app not in restraint.BROWSERS:
            # All of the note, unless they have just picked out a part of it.
            rows = self.executor.s.voice.get("history") if hasattr(self.executor.s, "voice") else None
            steps[0] = "press ctrl+c" if rows and re.search(r"\b(?:select|highlight)\b", str(rows[-1][2]), re.I) else "copy all"
        if beside := self._beside_each_other(task):
            steps = beside
        self._shorter = [restraint.plain(p) for p in steps] != [restraint.plain(task)]
        self._whole = task
        if app and app not in restraint.BROWSERS and app not in email_only.MAIL_APPS and not re.search(r"\be?-?mails?\b", task, re.I) and any(re.search(r"\bthis email$", p) for p in steps):
            return [task]  # "delete the last message" in a chat
        if "go to the youtube home page" in steps and "youtube" not in task.lower() and " - YouTube" not in str(self._front_window()[1] or ""):
            return [task]  # "close the video" in a player, or on a page of the news
        return steps

    def _of_what_is_open(self, task, app):
        """Words that mean something else in what is in front: "this", with an
        article open, is what the article is about."""
        said, title = restraint.bare(task).rstrip(" .!?"), str(self._front_window()[1] or "")
        if self._in_mail():
            task = re.sub(r"(?i)\b(?P<do>read(?:\s+me)?|open|delete|archive|answer|reply\s+to|show\s+me)\s+the\s+one\s+(?=from\s)", r"\g<do> the email ", task)
            if len(re.findall(r"(?i)\bthe\s+[\w'&.-]+\s+one\b", task)) > 1 and (m := _TWO_ONES.fullmatch(plans.without_stays(said).rstrip(" .!?,"))):
                do = "delete" if re.match(r"(?i)get|bin|trash|remove|throw", m["do"]) else m["do"]
                return " and ".join(f"{do} the email from the {w}" for w in (m["a"], m["b"], m["c"]) if w)
            return _THEIR_ONE.sub(lambda m: f"{'delete' if re.match(r'(?i)get|bin|trash|remove|throw', m['do']) else m['do']} the email from the {m['who']}", task)
        if app == "explorer" and (m := _NEWEST_FILE.fullmatch(said)):
            return f"{m['do'] or 'open'} the first file" if title.lower().startswith("downloads") else "sort by date"
        if app in restraint.BROWSERS:
            if (m := _MORE_SOUGHT.fullmatch(said)) and (was := re.match(r"(.+?) - (?:YouTube|Google Search)\b", title)) and not any(re.match(r"(?i)(?:pause|play) \(k\)", r[1]) for r in self.on_screen):
                return f"search {'youtube' if ' - YouTube' in title else 'google'} for {was[1]} {m['w']}"
            if (m := re.match(r"(.{2,60}?) - Wikipedia\b", title)) and re.match(r"(?i).*\b(?:find|search|look|google|show|play|open|get|watch)\b", said):
                return re.sub(r"(?i)\b(?P<a>about|for|of|on)\s+(?:this|it|that)(?=\s*(?:$|[.,!?]|\s(?:on|and|in)\b))", lambda x: f"{x['a']} {m[1]}", task)
            if re.search(r"\b(?:cart|basket|trolley)\b", title, re.I) and _NOT_WANTED.fullmatch(said):
                return "take it out of the cart"
            if (m := _GO_ON.fullmatch(said)) and self._no_such_place(name := m["w"] or m["w2"] or m["w3"]):
                return f"google {name} and then open the {name} site from the results"
        if (app in _WRITTEN_IN or app in restraint.BROWSERS) and _SEND_THIS.match(said):
            return _SEND_THIS.sub(lambda m: f"{m['do']} this {'note' if app in _WRITTEN_IN else 'page'} {m['to']} ", task, count=1)
        if app in _WRITTEN_IN and (marked := plans.marked_line(said)):
            return marked
        return task

    def _no_such_place(self, name):
        """Neither a site nor a program that is known, nor a thing on this page."""
        known = {*plans.SITES, *plans.APPS}
        return restraint.plain(name) not in known and restraint.direct(f"open {name}", self.on_screen) is None and not any(restraint.plain(r[1]) == restraint.plain(name) for r in self.on_screen)

    def _beside_each_other(self, task):
        """"Put these side by side": the window in front and the one behind it."""
        if not plans.SIDE_BY_SIDE.fullmatch(restraint.bare(task).rstrip(" .!?")):
            return []
        s = self._screen()
        names = [next((name for name, programs in plans.APPS.items() if app.lower().removesuffix(".exe") in programs), "") for app in (s.app, *(w[0] for w in s.windows))]
        names = list(dict.fromkeys(n for n in names if n))
        return [f"put {names[0]} on the left", f"put {names[1]} on the right"] if len(names) > 1 and names[0] else []

    def in_words(self, answer):
        answer = re.sub(r"\s+at\s+\(?\d{2,4},?\s\d{2,4}\)?(?=[\s.,;]|$)", "", answer)  # "the mute button at 98 683"
        return sites.what_is_left(answer) or answer if self.task == sites.READ_THE_TIME else answer

    def goes_on(self, said):
        if not self.cfg.named or not said.isascii() or _CORRECTS.search(said):
            return False
        more = _AND_ALSO.match(said)
        if more is None and not starts_a_command(said):
            return False
        self.rest = [*self.rest, *plans.parts(said[more.end() if more else 0 :])]
        return True

    def next_part(self):
        self._went = plans.address_of(self.task)
        super().next_part()
        self.gate.pressed, self._last_line, self._last_role, self._went_up = [], "", "", False
        self.gate.again = False
        self._filled, self._submitted, self._typed_in = ("", ""), False, ""
        self._looks, self._in_start, self._written, self._kept_return = 0, False, False, None
        self._sought, self._again, self._videos = None, None, []
        self._key_asked = self._certain = self._text_next = False
        self._ready = ""

    def _screen(self):
        """What `plans` goes by."""
        state = self.executor.s.state
        app, title = (str(v or "") for v in self._front_window())
        if app.lower() in LAUNCHERS or (app.lower() == "explorer" and title in ("", "Program Manager")):
            app = title = ""  # the Start menu, the desktop
        rows = state.get("windows")
        if not any("(ok" in c for c in self.confirmed[self._part_from :]):
            self._began = title
        return plans.Screen(
            began=self._began,
            width=frame.width if (frame := self.ring.newest()) is not None else 0,
            app=app.lower().removesuffix(".exe"),
            title=title,
            rows=self.on_screen,
            on=self.switches,
            windows=[(str(w.get("app") or ""), str(w.get("title") or "")) for w in rows or () if isinstance(w, dict)],
            ran=[c for c in self.confirmed[self._part_from :] if "(ok" in c],
            typing="" if not app and self._focus_role == "document" else self._focus_role,  # the desktop takes no text
            mail=self._in_mail(),
            went=self._went or self._went_before(),
            browser=self._browser(),
            minimized=getattr(self.executor.s, "voice", {}).get("minimized", ""),
            typing_in=self._focus_name,
            after=self._just_wrote(strip=False),
            did=self.did_before,
            more=bool(self.rest),
            waited=self._waited,
            picked=getattr(self.executor.s, "voice", {}).get("picked", ()),
            before=self._said_before(),
            last_row=v["row"] if time.monotonic() - (v := getattr(self.executor.s, "voice", {})).get("row_at", -1000.0) < WROTE_GOOD_S else (),
        )

    def _said_before(self):
        """The request before this one, if that was a moment ago."""
        rows = self.executor.s.voice.get("history") if getattr(self.executor.s, "follows_up", False) else None
        return rows[-1][2] if rows and time.monotonic() - rows[-1][0] < WROTE_GOOD_S else ""

    def _went_before(self):
        """The address the request just before this one went to: its page may
        still be loading."""
        s = self.executor.s
        rows = s.voice.get("history") if getattr(s, "follows_up", False) else None
        recent = rows and time.monotonic() - rows[-1][0] < JUST_NOW_S
        return plans.address_of(plans.parts(rows[-1][2])[-1]) if recent else ""

    def _by_rule(self):
        """The lines of `plans`. A rule that fails is logged, and the model
        does the step: the user's request is not lost with it."""
        try:
            return plans.lines(self.task, self._screen())
        except Exception as exc:
            self._log("rule_failed", task=self.task, error=f"{type(exc).__name__}: {exc}")
            return ""

    _waited = False  # `plans.WAIT` was the answer for as long as it may be

    async def _plan_lines(self):
        start = self.clock.now()
        if _INTO_TEXT.match(self.task) and re.match(r"(?i)open\b", self.did_before.split("; ")[-1]):
            # The file that was just opened has not got the keyboard yet.
            while self._focus_role not in ("document", "field", "combobox") and self.clock.now() - start < BOX_WAIT_S and not self._stopping():
                await asyncio.sleep(0.05)
                await self.read_screen()
        if home := self._home_again():
            return home
        if (this := restraint.this_mail(self.task)) and not self.did_before and self._in_mail():
            asked, self.task = self.task, this
            if which := self._which_email():
                return which
            self.task = asked
        while (said := self._by_rule()) == plans.WAIT:
            if self._stopping():
                return ""
            if self.clock.now() - start > BOX_WAIT_S:
                self._waited = True
                said = self._by_rule()
                self._waited = False
                if said == plans.WAIT and self._in_mail() and self.gate.pressed:
                    # What the button should have opened is not there: words
                    # must not go into whatever else is.
                    said = 'say "That did not open, so I stopped there."\ndone "Nothing was sent."'
                if said == plans.WAIT:
                    return ""
                break
            await asyncio.sleep(0.1)
            await self.read_screen()
        self._certain = 'done "' in said
        if self.rest and said.startswith("say ") and re.search(r'\ndone "(?:Nothing was|It is not)\b', said):
            self.rest = []  # what comes after was meant for what this step should have done
        if "press ctrl+end\npress return\ntype " in said and (read := getattr(self.executor.s, "open_text", None)) and await read() == "":
            said = said.replace("press ctrl+end\npress return\n", "", 1)  # nothing stands there yet: no empty line above it
        return said

    def _tab_in_front(self):
        """The place of this tab in the row, from 1; 0 when that is not plain."""
        title = restraint.plain(str(self._front_window()[1] or ""))
        tabs = sorted((r for r in self.on_screen if r[0] == "tab" and r[3] < 60), key=lambda r: r[2])
        here = [i for i, r in enumerate(tabs, 1) if restraint.plain(r[1]) and title.startswith(restraint.plain(r[1]))]
        return here[0] if len(here) == 1 else 0

    def _home_again(self):
        """"Go to the shop tab, put the mug in the cart and come back to this
        tab": the one they were on when they said it."""
        if not self.did_before:
            self._home_tab = self._tab_in_front()
        elif _BACK_HERE.fullmatch(self.task.strip(" .!")) and 0 < self._home_tab < 9 and self._tab_in_front() not in (0, self._home_tab) and not any("(ok" in c for c in self.confirmed[self._part_from :]):
            return f'press ctrl+{self._home_tab}\ndone "Back where you were."'
        return ""

    _home_tab = 0  # which tab was in front when they asked

    def _which_email(self):
        """"I'm finished with the bank statement, file it away": in the list
        no email is "this" one, and the first of them is not meant."""
        front = self._screen()
        if plainly.where(front.app, front.title, front.mail, self.on_screen) != "Gmail, the inbox" or front.last_row or any(
            r[0] == "button" and re.match(r"(?:archive|delete|back to inbox|reply)\b", r[1], re.I) for r in front.rows
        ):
            return ""  # some are ticked, or one is open
        steps = plainly.whose_email([self.task], self._whole, "the inbox", front.rows)
        if len(steps) < 2:
            self._certain = True
            return 'say "No email is open. Say whose it is, or open it first."\ndone "Nothing was changed."'
        self.task, self.rest = steps[0], [*steps[1:], *self.rest]
        return self._by_rule()

    def _to_the_browser(self) -> str:
        """"Go back to the YouTube tab", "put it on 720p", and Calculator is
        in front: first the browser that has it, then the rest."""
        front, said = self._screen(), restraint.bare(self.task).rstrip(" .!?")
        if front.app in restraint.BROWSERS or front.ran:
            return ""
        tab = _A_TAB.fullmatch(said)
        video = sites._QUALITY.fullmatch(said) and sites._ABOUT_QUALITY.search(said)
        if not tab and not video or tab and sites._tab_here(restraint.plain(tab["what"]), front):
            return ""
        open_ = [(app.lower().removesuffix(".exe"), title) for app, title in front.windows]
        open_ = [(app, title) for app, title in open_ if app in _BROWSER_CALLED]
        about = restraint.words(tab["what"]) if tab else {"youtube"}
        fits = [w for w in open_ if about & restraint.words(w[1])] or (open_ if tab else [])
        if not fits:
            if tab:
                return ""
            self._certain, self.rest = True, []
            return f"say {quote('I see no video in front. Tell me which window it is in.')}\ndone \"Nothing was changed.\""
        self.task, self.rest = f"switch to {_BROWSER_CALLED[fits[0][0]]}", [self.task, *self.rest]
        return self._by_rule()

    def _folder_on_the_desktop(self) -> str:
        """"Make a new folder called Music", and no folder is open to make it
        in: it goes on the desktop, where they will see it."""
        front = self._screen()
        if front.app == "explorer" and front.title or not chords.new_folder(self.task) or front.in_browser and re.search(r"(?i)\b(?:drive|dropbox|onedrive|mail|outlook|bookmarks)\b", front.title):
            return ""
        self.task, self.rest = "open the desktop folder", [self.task, *self.rest]
        return self._by_rule()

    async def _add_up(self):
        """"Add up the numbers in my note": read on this computer, and the
        sum is not left to the model."""
        m, s, front = rewrite.ADD_UP.fullmatch(restraint.bare(self.task).rstrip(" .!?")), self.executor.s, self._screen()
        read = getattr(s, "open_text", None)
        if m is None or read is None:
            return ""
        if front.app != "notepad" and front.typing != "document" or front.in_browser or front.app in CALCULATORS:
            if not (m["in"] or m["in2"] or m["in3"]) or not any(app.lower().removesuffix(".exe") == "notepad" for app, _ in front.windows) or not (lines := plans.lines("open notepad", front)):
                return ""
            self.rest = [self.task, *(step for step in self.rest if step != self.task)]
            self._certain = True
            return lines
        text = await read()
        if not text and not self._certain and (page := next((r for r in front.rows if r[0] == "document" or r[0] == "field" and re.match(r"(?i)text ?editor", r[1])), None)):
            self._certain = True
            return f'click {page[2]} {page[3]} "{page[1]}"\nlook'
        if len(them := rewrite.amounts(text or "")) < 2:
            return ""
        total = sum(Decimal(n) for n in them)
        said = f"{total:f}".rstrip("0").rstrip(".") if "." in f"{total:f}" else f"{total:f}"
        self._certain = True
        if m["calc"]:
            steps = ["open the calculator", " plus ".join(them)]
            self.rest = steps + (self.rest[2:] if self.rest[:2] == steps else self.rest)
            return f"done {quote(f'It comes to {said}.')}"
        if hasattr(s, "voice"):
            s.voice["sum"] = (time.monotonic(), float(total))
        return f"answer {quote(f'{" plus ".join(them)} is {said}.' if len(them) < 5 else f'All {len(them)} of them come to {said}.')}"

    async def _what_is_on(self, about=""):
        """"Add it to my calendar", with an email open: what, on which day and
        at what time, read off the picture on this computer."""
        frame = self.ring.newest()
        if frame is None or not self._on_this_computer():
            return ""
        about = f" with {about}" if about else ""
        asked = f"The open email or page says that something{about} happens on a certain day. Answer in one line: what it is (at most six words) | on which day | at what time. Write the day and the time in its own words, and - for what it does not say."
        said = [x.strip(" .\"") for x in (await self._reads(READS_OUT, asked, frame)).strip().split("\n")[0].split("|")]
        what, day, *at = said if len(said) > 1 else (*when.apart(said[0]), "")
        if len(what) < 3 or not when.names_a_day(day):
            return ""
        asks = f"put {what} on my calendar for {day}" + (f" at {re.sub(r'(?i)^at ', '', at[0])}" if at and re.search(r"\w", at[0]) else "")
        entry = when.event(asks, datetime.datetime.now())
        return asks if entry is not None and entry.title else ""

    async def _sender(self, title):
        """Who the open email is from, read off the picture."""
        frame, known = self.ring.newest(), self.executor.s.voice.setdefault("senders", {})
        if title not in known and frame is not None:
            known.clear()
            known[title] = (await self._reads(READS_OUT, "Who sent the email that is open? Write only the name.", frame)).strip()[:80]
        return known.get(title, "")

    async def _read_for_note(self, what):
        """The words of a page, read off the picture on this computer."""
        voice, frame = getattr(self.executor.s, "voice", None), self.ring.newest()
        if voice is None or frame is None:
            return ""
        text = (await self._reads(READS_OUT, f"Write down {what} of the page, word for word.", frame)).strip().strip('"\u201c\u201d')
        if not text:
            return ""
        voice["read"], self._certain = text, True
        return 'done "Read it."'

    async def _write_what_was_read(self):
        text, s, read = self.executor.s.voice.get("read", ""), self._screen(), getattr(self.executor.s, "open_text", None)
        if not text:
            return ""
        self._certain = True
        if s.typing not in ("document", "field"):
            page = next((r for r in s.rows if r[0] in ("document", "field") and re.match(r"(?i)text ?editor|document", r[1])), None)
            return f'click {page[2]} {page[3]} "{page[1]}"\nlook' if page and not s.ran else WAIT_FOR_TEXT
        there = await read() if read is not None else ""
        return ("press ctrl+end\npress return\n" if (there or "").strip() else "") + f'type {quote(text)}\ndone "It is in the note."'

    async def _in_the_text(self, said):
        """A word they spelled out, or one part of the text to copy."""
        s, front = self.executor.s, self._screen()
        read, find = getattr(s, "open_text", None), getattr(s, "find_words", None)
        if read is None or find is None or not (front.typing == "document" and not front.in_browser or front.app == "notepad" and front.typing == "field"):
            return ""
        part = next((m for t in (said, plainly.before_a_remark(said), plainly.after_a_remark(said)) if (m := rewrite.COPY_PART.fullmatch(restraint.bare(t).rstrip(" .!?")))), None)
        bare = restraint.bare(said).rstrip(" .!?")
        here = rewrite.HOW_MANY.fullmatch(bare) or rewrite.SWAP.fullmatch(bare) or any(p.fullmatch(bare) for p in rewrite.BY_CODE.values())
        if part is None and not here and rewrite.spelled_out(said, said) is None and not rewrite._LETTERS.search(said):
            return ""
        if not (text := await read()) or len(text) > rewrite.MOST_LETTERS and not rewrite.HOW_MANY.fullmatch(bare):
            return ""
        if here:
            self._certain = True
            if told := rewrite.counted(bare, text):
                return f"answer {quote(told)}"
            new = rewrite.by_code(bare, text)
            if new.strip() == text.strip() and new:
                return 'done "It is like that already."'
            if new and (lines := await rewrite.lines(text, new, find, whole=True)):
                return f'{lines}\ndone "Changed it."'
            self._certain = False
            return ""
        if part is None:
            if (pair := rewrite.spelled_out(said, text)) is None or not (found := await find(pair[0])):
                return ""
            self._certain = True
            return plans.edit_lines(plans.WordEdit(*pair, "change", "all" if len(found) > 1 else "last", True), found)
        reply = (await self._ask(rewrite.part_question(part["what"], text), 60)).strip().strip('"')
        if not reply or reply not in text or "\n" in reply or not (found := await find(reply)):
            return ""
        lines = plans.edit_lines(plans.WordEdit(reply, "", "select", "first", True), found)
        self._certain = True
        return "\n".join([line for line in lines.split("\n") if not line.startswith("done")] + ["press ctrl+c", f"done {quote('Copied ' + reply + '.')}"])

    def _just_wrote(self, strip=True):
        """The text that was typed last, while nothing else was done since:
        for "delete that", and for the space before what is written next."""
        at, text, app, still_there = getattr(self.executor.s, "voice", {}).get("wrote", (-1000.0, "", "", False))
        if time.monotonic() - at > WROTE_GOOD_S or app != (self.frontmost_app() or "").lower():
            return ""
        return text.strip() if strip else text if still_there else ""

    async def _edit_words(self):
        """A change to words that stand in the open text: the client says
        where, so no letter is guessed from a picture."""
        find, edit = getattr(self.executor.s, "find_words", None), plans.word_edit(self.task)
        s = self._screen()
        if plans.TAKE_BACK.fullmatch(restraint.bare(self.task).strip(" .!")) and (wrote := self._just_wrote()):
            edit = plans.WordEdit(wrote, "", "delete", "last", True)
        if s.mail and plans.NEW_SUBJECT.fullmatch(restraint.bare(self.task).rstrip(" .")):
            return ""  # the line above the message, not the word "subject" in it
        span = plans.select_from(self.task) if edit is None else None
        if edit is None and span is None or find is None:
            return ""
        if not (s.typing in ("field", "combobox") or s.typing == "document" and not s.in_browser):
            body = plans._row(s, restraint.BODY) if s.mail and not s.ran else None
            return f'click {body[2]} {body[3]} "{body[1]}"\nlook' if body else ""
        if span is not None:
            return plans.select_lines(span, await find(span["a"]) or [] if span["a"] else [], await find(span["b"]) or [] if span["b"] else [])
        found = await find(edit.old)
        if found is None:
            return ""
        if not found and (short := re.sub(r"(?i)^(?:the|my|that|those|some)\s+(?=\S)", "", edit.old)) != edit.old and (there := await find(short)):
            edit.old, found = short, there  # "take the swimming off the list", and "Tuesday swimming" is on it
        if not found and edit.do in ("change", "delete", "before", "after"):
            # "Nine" stands there as 9, or the other way round.
            for old in plans.other_ways(edit.old):
                if found := await find(old):
                    edit.new, edit.old = (plans.like_that(edit.new, old) if edit.do == "change" else edit.new), old
                    break
        if found and edit.do == "change" and " " in edit.new and " " not in edit.old:
            head, tail = edit.new.rsplit(" ", 1)  # "make that ten AM, not nine", and "9 am" stands there
            if await find(f"{edit.old} {tail}"):
                edit.new = head
        if found and edit.do == "off list":
            inline = [w for w in (f", {edit.old}", f"{edit.old},") if await find(w)]
            if inline:  # "eggs, milk, bread": all in one line
                edit.old, edit.do = inline[0], "delete"
                found = await find(edit.old)
            else:
                edit.do = "line"
        if found and edit.do == "delete" and len(found) == 1 and "\n" not in edit.old and not plans.TAKE_BACK.fullmatch(restraint.bare(self.task).strip(" .!")) and (read := getattr(self.executor.s, "open_text", None)):
            lines_ = [line.strip().lower() for line in (await read() or "").splitlines()]
            if len(lines_) > 1 and edit.old.strip().lower() in lines_:
                edit.do = "line"  # "cross out eggs": no empty line stays behind in the list
        if found and edit.do in ("before", "after") and len(found) == 1 and len(edit.new) > 1 and (read := getattr(self.executor.s, "open_text", None)):
            lines_ = [line.strip().lower() for line in (await read() or "").splitlines() if line.strip()]
            if len(lines_) > 1 and edit.old.strip().lower() in lines_ and all(len(line.split()) < 5 for line in lines_):
                edit.do = "under" if edit.do == "after" else "above"  # "put cheese after milk": a list has a line for each
        if not found and edit.do == "change" and self._their_words and (found := await find(edit.new)):
            edit.old, edit.new = edit.new, edit.old  # the model had it the wrong way round
        if not found and edit.maybe:
            return ""
        if not found and "," in edit.old:  # "take out the word dogs, I don't even have one"
            edit.old = edit.old.split(",")[0].strip()
            found = await find(edit.old)
        if found and edit.about and edit.do == "delete":
            for both in (f"and {edit.old}", f"{edit.old} and"):
                if more := await find(both):
                    edit.old, found = both, more
                    break
        if not found and edit.old.lower().endswith("s") and len(edit.old) > 3 and (found := await find(edit.old[:-1])):
            edit.old = edit.old[:-1]  # "change all the reds to blue"
        if not found:
            if edit.do == "off list" and s.typing != "document" and s.app.lower() != "notepad":
                return ""
            if not edit.sure and (edit.the or s.typing != "document" and s.app.lower() != "notepad"):
                return ""  # "the picture": maybe not a word that is written there
            self._certain = True
            if edit.do in ("before", "after") and not edit.the and (m := re.match(r"(?is)(?:write|type|put|jot)(?:\s+down)?\s+(\S+\s+\S.*)", restraint.bare(self.task))) and len(m[1].split()) > 5:
                return f"type {quote(plans._sentence(m[1], stop=False))}\ndone {quote('Written.')}"  # "... before bed" is what they want written
            return f"answer {quote(f'I cannot find {"those words" if " " in edit.old else "the word " + edit.old} in the text.')}"
        if lines := plans.edit_lines(edit, found):
            self._certain = True
        return lines

    async def _ask(self, question, most=100, wait=PLAINLY_WAIT_S):
        """The model's answer to a few words, without a picture; "" for none in time."""
        reply = ""
        try:
            async with asyncio.timeout(wait):
                async for chunk in self.provider.stream([Message(role, text) for role, text in question], images=None, max_tokens=most):
                    reply += str(chunk)
        except Exception as exc:
            self._log("plainly", error=type(exc).__name__)
            return ""
        return reply

    def _on_this_computer(self):
        s = self.executor.s
        return getattr(s, "names_clicks", False) and egress.is_local("provider", s.cfg.provider, s.cfg)

    async def as_they_mean(self, task):
        """"At three, no, half past three" without what the user took back."""
        said = " ".join(task.split())
        if not self.cfg.named or not self._on_this_computer() or self._game_lines(said) or self._of_the_work(said):
            return task
        if other := rewrite.instead(said):
            self._log("plainly", said=said, meant=other)
            return other
        if m := rewrite.explained(said):
            return f"search for {rewrite.as_it_sounds(m['what'], await self._ask(rewrite.what_they_mean(m), 20))}"
        if rewrite.puts_right(said) and not plans.number_put_right(said) and not plans.by_the_one(said):
            known = self.executor.s.voice.setdefault("meant", {})
            if said not in known:
                known.clear()
                before, middle, after = rewrite.around(said)
                known[said] = before + rewrite.meant(middle, await self._ask(rewrite.meant_question(middle), 200)) + after
                self._log("plainly", said=said, meant=known[said])
            task = said = known[said]
        if list_ := rewrite.runs_on(said):
            known = self.executor.s.voice.setdefault("meant", {})
            if said not in known:
                known.clear()
                known[said] = rewrite.with_commas(list_, await self._ask(rewrite.things_question(list_), 60)) or said
                self._log("plainly", said=said, meant=known[said])
            return known[said]
        if self._in_mail() and plans.MAIL_TO_NOTE.fullmatch(restraint.bare(said).rstrip(" .!?")):
            rows = self.on_screen or (restraint.tidy(await self.executor.s.seen()) if hasattr(self.executor.s, "seen") else [])
            if any(restraint.plain(r[1]) in ("reply", "reply all") for r in rows):
                return plans.MAIL_IN_A_NOTE
        if not self._in_mail() and plans.about_an_email(said) and (self.frontmost_app() or "").lower().removesuffix(".exe") not in ("outlook", "olk", "thunderbird", "hxoutlook"):
            # "Delete the email from Dana" while a video is in front: the
            # emails are brought up first, beside the page they are on.
            rows = self.on_screen or (restraint.tidy(await self.executor.s.seen()) if hasattr(self.executor.s, "seen") else [])
            shown = any(r[0] == "tab" and re.search(r"\bGmail\b|\bOutlook\b", r[1]) for r in rows)
            there = "go to my email" if shown or (self.frontmost_app() or "").lower() not in restraint.BROWSERS else "open gmail in a new tab"
            return f"{there}{plans.IN_THE_MAIL}{said}"
        front = self._screen()
        if not front.rows and (plans.replies_to(said) or plans._THEIR_LIST.fullmatch(restraint.bare(said).strip().rstrip(" .!?")) or plans._THAT_VIDEO.fullmatch(restraint.bare(said).strip().rstrip(" .!?"))) and hasattr(self.executor.s, "seen"):
            front = dataclasses.replace(front, rows=restraint.tidy(await self.executor.s.seen()))
        if other := plans.list_elsewhere(said, front) or plans.video_elsewhere(said, front):
            return other
        if (who := plans.replies_to(said)) and not self._in_mail() and front.app.lower() in ("", "notepad", "explorer", *restraint.BROWSERS) and not any(who.lower() in r[1].lower() for r in front.rows):
            there = "go to my email" if not front.in_browser or any(r[0] == "tab" and "gmail" in r[1].lower() for r in front.rows) else "open gmail in a new tab"
            return f"{there}{plans.IN_THE_MAIL}{re.sub(rf'(?<=to ){re.escape(who)}', f'the email from {who}', said, count=1)}"
        if who and self._in_mail():
            is_open = any(restraint.plain(r[1]) in ("reply", "reply all") for r in front.rows)
            if is_open and not any(who.lower() in t.lower() for t in (front.title, *(r[1] for r in front.rows))) and who.lower() not in (await self._sender(front.title)).lower():
                return re.sub(rf"(?<=to ){re.escape(who)}", f"the email from {who}", said, count=1)  # another one is open, and it is not for them
            if not is_open and plans.START_REPLY.fullmatch(restraint.bare(said).strip().rstrip(" .!?")) and any(re.match(rf"(?i)(?:unread\W+)?{re.escape(who)}\b", r[1]) for r in front.rows):
                return f"reply to the email from {who}"  # with nothing in it: the model had made up an answer and sent it
        if self._in_mail() and (asks := rewrite.asks_them(said)):
            whole = rewrite.with_question(asks, await self._ask(rewrite.their_question(asks), 60))
            self._log("plainly", said=said, meant=whole)
            if whole:
                rows = self.on_screen or (restraint.tidy(await self.executor.s.seen()) if hasattr(self.executor.s, "seen") else [])
                if m := re.match(r"(?i)say\s+(?:that\s+)?(?=\S)", whole):  # words for the mail, not to be read out
                    writing = any(re.match(r"(?i)message body\b", r[1]) for r in rows)
                    whole = f"{'write' if writing else 'reply saying'} {whole[m.end() :]}"
                whole = self._whose_mail(whole, said, rows)
                return f"{whole}, don't send it" if plainly.keeps_it_back(said) and not plainly.keeps_it_back(whole) else whole
        return task

    @staticmethod
    def _whose_mail(whole, said, rows):
        """"The library want their book back. Write back and ask for a week more":
        with only the list in front, the one from the library is meant."""
        is_open = any(r[0] in ("field", "document", "combobox") and restraint.BODY.search(r[1]) for r in rows)
        rows = [r for r in rows if r[0] in ("row", "link", "button")]
        if "reply saying " not in whole or is_open or any(restraint.plain(r[1]) in ("reply", "reply all") for r in rows):
            return whole
        words = {w for w in re.findall(r"[a-z]{4,}", said.lower())}
        senders = {m[1] for r in rows if (m := re.match(r"(?:unread\W+)?([A-Z][\w'-]+)[\w .'-]*?\s?,", r[1])) and m[1].lower() in words}
        return whole.replace("reply saying ", f"reply to {senders.pop()} saying ", 1) if len(senders) == 1 else whole

    async def _change_text(self):
        """A change to the open text that no rule knows: the model writes out
        how it should be, and what differs is typed where it stands."""
        s, front = self.executor.s, self._screen()
        read, find = getattr(s, "open_text", None), getattr(s, "find_words", None)
        if read is None or find is None or not self._on_this_computer():
            return ""
        place = restraint.BODY
        if front.mail and plans.NEW_SUBJECT.fullmatch(restraint.bare(self.task).rstrip(" .")) and (sure := await self._plan_lines()):
            return sure
        if front.mail and re.search(r"\bsubject\b", self.task, re.I):
            place = re.compile(r"\bsubject\b", re.I)
        elif front.mail and (rewrite.off_the_mail(self.task) or re.search(r"\b(?:address|recipient|who it(?:'s| is) (?:for|to))\b", self.task, re.I)):
            place = re.compile(r"^to\b|\brecipients?\b", re.I)
        there = front.mail and front.typing in ("field", "document", "combobox") and place.search(front.typing_in) is not None
        if front.mail and not there:
            field = plans._row(front, place)
            if field is None or self._text_next:
                self._text_next = False
                return ""
            self._text_next = True
            return f'click {field[2]} {field[3]} "{field[1]}"\nlook'
        self._text_next = False
        editor = front.app == "notepad" and front.typing in ("document", "field")
        if not (editor or there or front.typing == "document" and not front.in_browser):
            return ""
        old = await read()
        if old is None or len(old) > rewrite.MOST_LETTERS:
            return ""
        if not old.strip() and (restraint.makes_up(self.task) or not rewrite.wants_words(self.task)):
            return ""  # "put the other two away so I can see my page": nothing to write
        known = s.voice.setdefault("rewrites", {})
        if place is not restraint.BODY and (who := rewrite.off_the_mail(self.task)):
            if not (left := rewrite.without_them(who, old)):
                return ""
            known[(self.task, old)] = left
        if (self.task, old) not in known:
            known.clear()
            reply = await self._ask(rewrite.question(self.task, old), 100 + len(old), REWRITE_WAIT_S)
            known[(self.task, old)] = rewrite.fair(self.task, old, reply)
            self._log("rewrite", used=bool(known[(self.task, old)]))
        new = known[(self.task, old)]
        if new and restraint.only_its_name(self.task, new):
            return ""  # "Thank you note to my teacher" is no note
        if place is not restraint.BODY:
            new = " ".join(new.split()).rstrip(".")
        said = new and await rewrite.lines(old, new, find, whole=editor or there)
        if not said:
            return ""
        self._certain = True
        return f'{said}\ndone "{"Changed it." if old.strip() else "Written."}"'

    _began = ""  # the title of the window when the step began
    _ready = ""  # the lines of `_change_text`, for the next `direct`
    _text_next = False  # the body of the mail was clicked for it
    _only_thinks = False  # asked while the user may still be talking (think_ahead)
    _shorter = False  # what was asked is less than what was said
    _whole = ""  # all of it
    _their_words = ""  # what the user said, when the task is that in plain commands
    _plain_already: tuple = ()  # commands that came out of that

    async def put_plainly(self):
        """The model is asked once what a request that no rule knows comes
        down to; the same words are not asked about twice."""
        said = self.task
        if draw.asks_to_draw(said) or not self._on_this_computer():
            return False
        if said not in self._plain_already and plainly.worth_asking(said) and self._last_sentence(said):
            return True
        if lines := await self._in_the_text(said):
            self._ready = lines
            return True
        about = rewrite.about_the_text(said, self._in_mail())
        if about and (lines := await self._change_text()):
            self._ready = lines
            return True
        if said in self._plain_already or not plainly.worth_asking(said):
            return False
        return await self._put_plainly(said, about)

    def _last_sentence(self, said):
        """The rest was a remark, and a rule knows what to do with this."""
        front = self._screen()
        if (last := plainly.after_a_remark(said) or plainly.before_a_remark(said)) and (
            plans.lines(plans.parts(last)[0], front)
            or restraint.direct(last, self.on_screen)
            or restraint.set_to(last, self.on_screen)
            or restraint.sum_of(plans.parts(last)[0])
            or (edit := plans.word_edit(last)) is not None and front.typing in ("field", "document") and (not front.mail or front.in_body)
            and restraint.THINGS.search(edit.old) is None  # "get rid of that bank email": not words of a text
        ):
            self._log("plainly", remark=True)
            steps = plans.parts(last)
            self._their_words, self._plain_already = said, (*self._plain_already, *steps)
            self.task, self.rest = steps[0], [*steps[1:], *self.rest]
            return True
        return False

    async def _put_plainly(self, said, about):
        s = self.executor.s
        front = self._screen()
        if name := plainly.gone_behind(said, front.windows):
            name = next((n for n, exes in plans.APPS.items() if name in exes), "")
            if name:
                self._their_words, self._plain_already = said, (*self._plain_already, f"open {name}")
                self.task = f"open {name}"
                return True
        window = plainly.where(front.app, front.title, front.mail, self.on_screen)
        known = s.voice.setdefault("plainly", {})
        if (said, window) not in known:
            reply = await self._ask(plainly.question(said, window))
            while len(known) >= 20:
                known.pop(next(iter(known)))
            known[(said, window)] = plainly.whose_email(plainly.plain(said, reply, window), said, window, front.rows)
            self._log("plainly", window=window, reply=reply[:300], used=bool(known[(said, window)]))
        commands = [step for c in known[(said, window)] for step in plans.parts(c)]
        if not about and len(commands) < 2 and (not commands or rewrite.changes_text(commands[0])) and (lines := await self._change_text()):
            self._ready = lines
            return True
        if not commands:
            return False
        self.print(f"in plain words: {'; '.join(commands)}")
        self._their_words, self._plain_already = said, (*self._plain_already, *commands)
        self.task, self.rest = commands[0], [*commands[1:], *self.rest]
        return True

    def _named_context(self, *, task, **how):
        # Not for a step of several: the model did the next ones too.
        if self._their_words and task in self._plain_already and not self.rest and not self.did_before:
            task = f"{task}\n(In the user's own words: {self._their_words})"
        return super()._named_context(task=task, **how)

    async def _reads(self, system, question, frame):
        reply = ""
        async with asyncio.timeout(SPELLING_WAIT_S):
            async for chunk in self.provider.stream([Message("system", system), Message("user", question)], images=[frame], max_tokens=200):
                reply += str(chunk)
        return reply

    async def _fix_spelling(self):
        """The model reads which words are wrong; each is changed where it
        stands, as if the user had said "change wrld to world"."""
        s, frame = self._screen(), self.ring.newest()
        said = restraint.bare(self.task).rstrip(" .!?")
        first = plans.FIRST_LETTER.fullmatch(said) is not None
        if not (first or plans.FIX_SPELLING.fullmatch(said)) or frame is None:
            return ""
        find = getattr(self.executor.s, "find_words", None)
        if find is None or not (s.typing == "document" and not s.in_browser or s.app == "notepad" and s.typing == "field"):
            return ""
        if first and rewrite.BY_CODE["first"].fullmatch(said) and (lines := await self._in_the_text(self.task)):
            return lines
        if first:
            line = await self._reads(plans.FIRST_LINE_PROMPT, "What is the first line of the text? Not the title of the window.", frame)
            word = (line.split() or [""])[0].strip("\"'.,!?:;")
            if not word or not word[0].isalpha() or not await find(word):
                return ""
            self._certain = True
            if word[0].isupper():
                return 'done "It is a capital already."'
            self.rest = [f"change the first {word} to {word[0].upper()}{word[1:]}", *self.rest]
            return 'done "Made it a capital."'
        reply = await self._reads(plans.SPELLING_PROMPT, "Which words in the document are misspelled?", frame)
        wrong = []
        for a, b in plans.misspelled(reply):
            for there in plans.misread(a, b):  # a small model does not always copy the word right
                if await find(there):
                    wrong.append((there, b))
                    break
        self._certain = True
        if not wrong:
            return 'done "I see no misspelled words."'
        self.rest = [f"change every {a} to {b}" for a, b in wrong] + self.rest
        return f"done {quote('Fixed ' + ', '.join(b for _, b in wrong) + '.')}"

    def _send_row(self):
        return next((r for r in self.on_screen if "button" in r[0] and restraint.is_send(r[1])), None)

    def _game_lines(self, task):
        """A game command, with a game in front."""
        return game.lines(task) if game.is_game(self.frontmost_app(), str(self._front_window()[1] or "")) else ""

    async def direct(self):
        if lines := self._game_lines(self.task):
            # Once only: its lines end in `done`.
            self._certain, self.rest = True, []
            return lines
        if said := self._one_of_those():
            return said
        if self._to_scroll():
            return scrolling.LINES
        if self._ready:
            lines, self._ready = self._ready, ""
            return lines
        if said := await self._in_the_terminal() or await self._on_the_slides() or await self._in_three_d():
            return said
        if self._text_next:
            return await self._change_text()
        if self._send_next and (row := self._send_row()) is not None:
            self._send_next = False
            return f'click {row[2]} {row[3]} "{row[1]}"\ndone "Sent."'
        if self._again:
            line, self._again = self._again, ""
            return line
        if self._sought:
            return await self._look_below()
        if (self._videos or self._planned and restraint.which_video(self.task) is not None) and (said := self._more_videos()):
            return said
        if self._planned:
            if (said := await self._add_up() or await self._edit_words() or await self._plan_lines()) or not self._went_up:
                return said
            if (row := restraint.direct(self.task, self.on_screen)) is not None:
                return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"'
            return await self._not_here()
        if name := restraint.open_already(self.task, self.frontmost_app() or "", self._front_window()[1] or ""):
            return f'done "{name} is open already."'
        if added := await self._add_up() or self._folder_on_the_desktop() or self._to_the_browser():
            return added
        if self.task.startswith(READ_FOR_NOTE):
            return await self._read_for_note(self.task.removeprefix(READ_FOR_NOTE).strip())
        if self.task == WRITE_WHAT_WAS_READ:
            return await self._write_what_was_read()
        if said := restraint.clock_says(self.task, datetime.datetime.now()):
            return f"answer {quote(said)}"
        if (entry := when.event(self.task, datetime.datetime.now())) and not entry.title:
            if not (meant := await self._what_is_on(entry.about)):
                self._certain = True
                return f"say {quote('I cannot see here what it is and on which day. Say it like this: put dentist on my calendar for Friday at three.')}\ndone \"Nothing was put in.\""
            self.task = meant
        self.task = restraint.with_the_time(self.task, datetime.datetime.now())
        if (now := restraint.written_now(self.task, datetime.datetime.now())) and restraint.takes_text(self._focus_role, self.frontmost_app() or ""):
            self._certain = True
            return f"type {quote(self._screen().next_to(now))}\ndone {quote('Written.')}"
        before = getattr(self.executor.s, "sum_before", lambda: None)()
        if before is None and (self.frontmost_app() or "").lower().removesuffix(".exe") in CALCULATORS and (more := restraint.goes_on(self.task, 0)):
            self._certain = True  # "take away 38 from that": what it shows goes on
            return f"type {quote(restraint.sum_keys(more).removeprefix('0'))}\npress return\n" + 'done "Done."'
        more = restraint.goes_on(self.task, before) if before is not None else ""
        asked = more or self.task
        if (self.frontmost_app() or "").lower().removesuffix(".exe") in CALCULATORS and re.match(r"(?:type|put|enter|press|click|tap|punch|key)\b", restraint.bare(asked), re.I):
            asked += " on the calculator"
        if "calculator" in f"{self.task} {self.frontmost_app()}".lower():
            asked = restraint.sum_inside(asked) or asked
        if said := restraint.sum_of(asked):
            # While they may still be talking nothing is kept: "times two"
            # would count twice.
            if not self._only_thinks and (value := restraint.value_of(said)) is not None and hasattr(self.executor.s, "voice"):
                self.executor.s.voice["sum"] = (time.monotonic(), value)
            start = self.clock.now()
            while not (on := (self.frontmost_app() or "").lower().removesuffix(".exe") in CALCULATORS) and "calculator" in self.did_before.lower():
                if self.clock.now() - start > BUTTON_WAIT_S or self._stopping():
                    break  # it was opened a moment ago
                await asyncio.sleep(0.05)
            meant = f"{self.task} {self._their_words}" if self._their_words else self.task
            just_asks = (
                re.match(r"(?:what|how\s+much)\b", restraint.bare(self.task), re.I)
                and (not self._their_words or re.search(r"\b(?:what|how)\b", self._their_words, re.I))
                and not restraint.ON_THE_CALCULATOR.search(meant)
                and not self.did_before  # "open the calculator and what is 2 plus 2"
            )
            if on and not just_asks and (keys := restraint.sum_keys(asked)):
                self._certain = True
                return f"type {quote(keys)}\npress return\nanswer {quote(said)}\ndone {quote(said)}"
            return f"answer {quote(said)}"
        if (self.did_before or self._their_words or self._shorter) and (intent := instant.match(self.task, platform="windows", app=self.frontmost_app())):
            frame = self.ring.newest()
            if intent.kind in ("press", "scroll") and frame is not None:
                self._key_asked = True
                front, title = self.frontmost_app() or "", str(self.executor.s.state.get("window_title") or "")
                wheel = instant.whole_page(intent, front, title, frame.width, frame.height)
                if self._focus_role not in ("field", "combobox") and front.lower().removesuffix(".exe") != "explorer":
                    wheel = []  # the key goes to the page itself
                return "\n".join(instant.plan(intent, frame.width, frame.height) + wheel)
        if said := await self._fix_spelling() or await self._edit_words():
            return said
        if getattr(self.executor.s, "names_clicks", False) and (said := await self._plan_lines()):
            return said
        if lines := restraint.set_to(self.task, self.on_screen):
            self._certain = True
            return lines
        if said := restraint.already(self.task, self.on_screen):
            self._certain = True
            return f"done {quote(said)}"
        if said := self._out_of_full_screen() or await self._on_its_line() or self._which_button():
            return said
        row = restraint.direct(self.task, self.on_screen)
        if row is None and not self._moved_on and (said := await self._by_its_picture()):
            return said
        start = still = self.clock.now()
        shown: set = set()
        while row is None and self._moved_on and (restraint.names_a_button(self.task) or restraint.which_video(self.task) is not None):
            # The page the step before opened is still filling up.
            if self.clock.now() - start > BUTTON_WAIT_S or self._stopping():
                break
            if (now := {r[1] for r in self.on_screen}) != shown:
                shown, still = now, self.clock.now()
            elif len(shown) > 50 and self.clock.now() - still > STANDS_STILL_S:
                break  # it is all there, and the video is further down
            await asyncio.sleep(0.1)
            await self.read_screen()
            row = restraint.direct(self.task, self.on_screen)
        if row is None:
            return self._more_videos() or await self._not_here()
        if self.switches.get((row[2], row[3])) and _KEEPS_ON.match(restraint.plain(row[1])):
            return f'done "{row[1]}: that is on already."'  # a second Like takes the first one back
        if restraint.asks(self.task) and restraint._CART.fullmatch(restraint.bare(self.task).rstrip(" .!?")):
            # "What's in my basket": it is opened, and the answer read from it.
            return "" if self._last_line == "click" or self.gate.pressed else f'click {row[2]} {row[3]} "{restraint.short(row[1])}"\nlook'
        return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"'

    async def _in_three_d(self):
        """A model in OpenSCAD's web page: made, and then changed."""
        if not getattr(self.executor.s, "names_clicks", False) or self.confirmed[self._part_from :] and not model3d.saves(self.task):
            return ""
        voice, what = getattr(self.executor.s, "voice", {}), model3d.asks(self.task)
        there, scene = model3d.in_front(self._front_window()[1] or ""), voice.get("scene") or []
        there = there or bool(scene) and time.monotonic() - voice.get("scene at", -1000.0) < model3d.LOADS_S and str(self._front_window()[0] or "").lower().removesuffix(".exe") in restraint.BROWSERS
        if what is None and not (there and scene):
            return ""
        frame = self.ring.newest()
        x, y = (frame.width // 2, frame.height * 11 // 20) if frame else (0, 0)
        if what is None and frame and (way := model3d.turns(self.task)):
            far = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1), "around": (2, 0)}[way]
            dx, dy = far[0] * frame.width // 6, far[1] * frame.height // 5
            self._certain = True
            return f"drag {x - dx // 2} {y - dy // 2} {x + dx // 2} {y + dy // 2}\ndone {quote('Turned it.')}"
        if what is None and model3d.saves(self.task):
            row = next((r for r in self.on_screen if r[0] in restraint._PRESSABLE and re.match(r"(?i)download", r[1])), None)
            self._certain = True
            if row:
                return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"\ndone "It is being downloaded."'
            row = next((r for r in self.on_screen if r[0] in restraint._PRESSABLE and re.fullmatch(r"(?i)\W*render", r[1])), None)
            if row and not self.gate.pressed:
                return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"\nlook'
            start = self.clock.now()
            while self.clock.now() - start < 1.0 and not self._stopping():
                await asyncio.sleep(0.1)
                await self.read_screen()
            return "look"
        if what == "":
            self._certain, self.rest = True, []
            return f"say {quote('What shall I make? Say for example: a 3D model of a red house and two trees.')}\ndone {quote('Say what it is.')}"
        called = {}
        for _ in range(2):
            got = model3d.things(what, called) if what else model3d.changed(self.task, scene, called)
            if got is None:
                return ""
            if not got[1] or called:
                break
            for name in got[1]:  # another word for something that is known
                called[name.lower()] = shapes.named((await self._ask(model3d.closest(name), 12)).strip(" .\n").lower())
        new, unknown = got
        self._certain = True
        if unknown:
            self.rest = []
            return f"say {quote(f'I cannot make {model3d.a(unknown[0])} in 3D yet. I can make things like a house, a castle, a car, a robot, a dog, a cup or a box.')}\ndone {quote('That one I cannot make.')}"
        start = self.clock.now()
        while str(self._front_window()[0] or "").lower().removesuffix(".exe") not in restraint.BROWSERS:
            if self.clock.now() - start > OPENS_S or self._stopping():
                return ""
            await asyncio.sleep(0.05)
        if not self._only_thinks:
            voice["scene"], voice["scene n"], voice["scene at"] = new, voice.get("scene n", 0) + 1, time.monotonic()
        address = model3d.address(new, voice.get("scene n", 0))
        typed = [f"type {quote(address[i : i + TYPES_AT_ONCE])}" for i in range(0, len(address), TYPES_AT_ONCE)]
        return "\n".join(["press ctrl+l" if there else "press ctrl+t", *typed, "press return", f"done {quote(f'Here is {model3d.in_words(new)}.')}"])

    async def _on_the_slides(self):
        """A slide show in PowerPoint or Google Slides."""
        if not getattr(self.executor.s, "names_clicks", False):
            return ""
        show, start = slides.asks(self.task), self.clock.now()
        opened = re.search(r"(?i)\b(?:power\s?point|slides\.new|google\s+slides)\b", self.did_before)
        if show is None and not opened and not slides.in_one(*self._front_window()):
            return ""
        if show and not show.topic and (opened or slides.in_one(*self._front_window())):
            show = None  # an empty one is what they want
        if show and not show.topic:
            self._certain, self.rest = True, []
            return f"say {quote('What is it about? Say for example: make a slide show about volcanoes.')}\ndone {quote('Say what it is about.')}"
        while True:
            where = slides.in_one(*self._front_window())
            if where and self.on_screen:
                if where == "powerpoint" and slides.wants_the_user(self.on_screen):
                    self._certain, self.rest = True, []
                    return f"say {quote('PowerPoint first wants you to sign in or accept its licence. That part is yours. Then ask me again.')}\ndone {quote('PowerPoint is waiting for you.')}"
                if slides.start_button(self.on_screen) or " - " in str(self._front_window()[1] or ""):
                    break
            if not (opened or show) or self.clock.now() - start > SLIDES_OPEN_S or self._stopping():
                break
            await asyncio.sleep(0.15)
            await self.read_screen()
        if not where:
            if not show or self._stopping():
                return ""
            self._certain, self.rest = True, []
            return f"say {quote('I cannot see PowerPoint or Google Slides. Open it, then ask me again.')}\ndone {quote('No program for slides.')}"
        if show is None:
            lines = slides.lines(self.task, where, str(self._front_window()[1] or ""), self.on_screen)
            self._certain = bool(lines) or self._certain
            return lines
        self._certain = True
        if (button := slides.start_button(self.on_screen)) and where == "powerpoint":
            return f'click {button[2]} {button[3]} "{restraint.short(button[1])}"\nlook'
        self._show = (show, where)
        return slides.LINES

    async def _writes_slides(self, show, where):
        """The titles first, then slide by slide: its text is asked for while
        the one before is typed."""
        if show.one:
            text = slides.body(await self._ask(slides.points(show, "", show.topic), 160, 8.0))
            for line in slides.write(where, show.topic[:1].upper() + show.topic[1:], text, False):
                yield line + "\n"
            yield f"done {quote('The slide is there.')}\n"
            return
        title, under, *others = slides.planned(await self._ask(slides.plan(show), 300, 10.0), show)
        self._log("slides", titles=[title, *others])
        coming = asyncio.ensure_future(self._ask(slides.points(show, title, others[0]), 160, 8.0)) if others else None
        try:
            for line in slides.write(where, title, under, True):
                yield line + "\n"
            for i, name in enumerate(others):
                text = slides.body(await coming)
                coming = asyncio.ensure_future(self._ask(slides.points(show, title, others[i + 1]), 160, 8.0)) if i + 1 < len(others) else None
                if self._stopping():
                    return
                for line in slides.write(where, name, text, False):
                    yield line + "\n"
        finally:
            if coming is not None:
                coming.cancel()
        mine = " I made up what they say, so check it." if re.search(r"(?i)\b(?:my|our|me|we|us)\b", show.topic) else ""
        yield f"done {quote(f'Your slide show has {len(others) + 1} slides.{mine} Say start the slide show to see it.')}\n"

    async def _in_the_terminal(self):
        """The command for what they want of the terminal in front."""
        if self.confirmed[self._part_from :] or not getattr(self.executor.s, "names_clicks", False):
            return ""
        start, opened = self.clock.now(), re.search(rf"(?i)\b(?:open|start|launch)\b.*\b(?:{'|'.join(terminal.NAMES)})\b", self.did_before)
        while not (there := terminal.is_one((self._front_window()[0] or ""))) and opened and self.clock.now() - start < OPENS_S and not self._stopping():
            await asyncio.sleep(0.05)  # it was opened a moment ago
        if not there:
            return ""
        if opened and not self._only_thinks:
            await asyncio.sleep(PROMPT_S)  # its prompt comes a moment after the window
        said = restraint.bare(self.task).rstrip(" .!?")
        voice, window = getattr(self.executor.s, "voice", {}), self._front_window()
        at, was = voice.get("typed command") or (-1000.0, None)
        if terminal.STOP_IT.fullmatch(said):
            self._certain = True
            return 'press ctrl+c\ndone "Stopped it."'
        if terminal.RUN_IT.fullmatch(said):
            if time.monotonic() - at > 300 or was != window[0]:
                return ""
            self._certain = True
            if not self._only_thinks:
                voice.pop("typed command", None)
            return 'press return\ndone "Ran it."'
        what = terminal.for_it(self.task)
        if not what:
            return ""
        sh = terminal.shell(*window)
        command = terminal.common(what, sh) or terminal.dictated(what)
        if not command and self._on_this_computer():
            known = voice.setdefault("commands", {})  # worked out while they spoke
            if (what, sh) not in known:
                known[what, sh] = terminal.command_of(await self._ask(terminal.question(what, sh), 120, 4.0))
            command = known[what, sh]
        self._log("command", said=what[:200], command=command[:200], shell=sh)
        if not command:
            return ""
        self._certain = True
        if not terminal.runs_at_once(command):
            self.rest = []  # what comes after it waits as well
        if windows_deny(command) or windows_asks(command):
            return f"say {quote('That is a command I do not run by myself. Type it yourself if you are sure: ' + command)}\ndone {quote('Not run.')}"
        clear = "press escape\n" if sh != "bash" else ""  # what is left on the line
        if terminal.runs_at_once(command):
            return f"{clear}type {quote(command)}\npress return\ndone {quote('Ran ' + command)}"
        if not self._only_thinks:
            voice["typed command"] = (time.monotonic(), window[0])
        return f"{clear}type {quote(command)}\nsay {quote('It is typed. Say run it, and it runs.')}\ndone {quote('Typed the command.')}"

    async def _on_its_line(self):
        """"Click edit for Ben Cole", and every line has an Edit: the lines
        are put under each other with numbers, and the model reads them."""
        where, frame = buttons.place(self.task), self.ring.newest()
        if not where or self.gate.pressed or self.confirmed[self._part_from :] or frame is None or not self._on_this_computer():
            return ""
        row, them = buttons.asked(self.task, self.on_screen)
        if row is not None or not 2 <= len(them) <= MOST_NUMBERS:
            return ""
        picture = _decoded(frame.jpeg).convert("RGB")
        try:
            reply = await self._reads(icons.SYSTEM, icons.which_line(where), dataclasses.replace(frame, **icons.lines(picture, them)))
        except TimeoutError:
            return ""
        n = re.search(r"\d+", reply)
        self._log("line", reply=reply[:20], of=len(them))
        if n is None or not 0 < int(n[0]) <= len(them):
            return ""
        row = them[int(n[0]) - 1]
        return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"'

    def _out_of_full_screen(self):
        """"Go to the channel" while the video fills the screen: its page is
        behind it."""
        title = str(self._front_window()[1] or "")
        if " - YouTube" not in title or not self.on_screen or self.confirmed[self._part_from :] or any(restraint._BAR.search(r[1]) for r in self.on_screen):
            return ""
        return "press escape\nlook" if restraint._CHANNEL.fullmatch(restraint.bare(self.task).rstrip(" .!?")) else ""

    async def _no_sense(self, name):
        """The model is about to press something that has no word in common
        with the request: asked by itself whether that helps, it knows."""
        if f"sense {name}" in self._doubted or not self._on_this_computer() or not self.task.isascii() or restraint.words(name) & restraint.words(self.task):
            return False
        reply = await self._ask([("system", CHECKS), ("user", f'The user asked: {restraint.bare(self.task)}\nThe button: "{name[:80]}"')], 3, 1.5)
        self._log("sense", name=name[:60], reply=reply[:10])
        self._doubted.add(f"sense {name}")  # it may know better the second time
        return reply.strip().lower().startswith("no")

    def _which_button(self):
        """"Click copy", and there are four of them."""
        if self.gate.pressed or self.confirmed[self._part_from :]:
            return ""
        row, them = buttons.asked(self.task, self.on_screen)
        if row is not None:
            return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"'
        if len(them) < 2 or restraint.direct(self.task, self.on_screen) is not None or re.search(r"(?i)\b(?:all|every|each|any)\b", self.task):
            return ""
        if len(them) > MOST_NUMBERS or not self.cfg.draw or buttons._BY.fullmatch(restraint.bare(self.task).rstrip(" .!?")):
            return ""  # the model may see the place they said
        self._certain, self.rest = True, []
        if not self._only_thinks:
            self.executor.s.voice["which"] = (time.monotonic(), them, self._front_window())
        marks = "\n".join(f"step {i} {r[2]} {r[3]}" for i, r in enumerate(them, 1))
        return f"{marks}\nsay {quote(f'There are {len(them)}. Say the number.')}\ndone {quote('Say the number.')}"

    def _one_of_those(self):
        """The number they say, after `_which_button` asked."""
        voice = getattr(self.executor.s, "voice", None) or {}
        at, them, window = voice.get("which") or (-1000.0, [], None)
        if not them or self.confirmed[self._part_from :]:
            return ""
        if not self._only_thinks:
            voice.pop("which", None)
        if time.monotonic() - at > SAYS_WHICH_S or window != self._front_window():
            return ""
        row = buttons.said_which(self.task, them)
        if row is None:
            return ""
        self._certain = True
        return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"\ndone "Clicked."'

    async def _by_its_picture(self):
        """A button without a name: the ones there are, enlarged and with
        numbers on them, and the model says which it is."""
        s, frame = self.executor.s, self.ring.newest()
        what, them = buttons.seeks(self.task), list(getattr(s, "nameless", ()))
        if not what or not them or frame is None or len(them) > MOST_ICONS or self.confirmed[self._part_from :] or not self._on_this_computer():
            return ""
        if any(restraint.words(what) & restraint.words(r[1]) for r in self.on_screen if r[0] in restraint._PRESSABLE):
            return ""
        picture = _decoded(frame.jpeg).convert("RGB")
        while len(them) > 1 or them and len(them) == len(getattr(s, "nameless", ())):
            found = await asyncio.gather(*(self._which_icon(what, picture, frame, g) for g in icons.groups(them)))
            left = [f for f in found if f is not None]
            if len(left) == 2 and abs(left[0][1] - left[1][1]) < 20 and re.fullmatch(r"(?i)undo|redo", what):
                left = [(min if what.lower() == "undo" else max)(left)]  # they look alike, and undo is always the first
            if not left and icons.shows(what) and len(them) == len(s.nameless):
                self._certain, self.rest = True, []
                return f"say {quote(f'I see no {what} button here.')}\ndone {quote('Nothing was pressed.')}"
            if len(left) == 1:
                x, y = left[0]
                self._certain = self._key_asked = True  # once: many of them show nothing when they are pressed
                return f"click {x} {y}\ndone {quote(f'Clicked {what}.')}"
            if not left or len(left) == len(them):
                return ""
            them = left
        return ""

    async def _which_icon(self, what, picture, frame, them):
        try:
            reply = await self._reads(icons.SYSTEM, icons.question(what, len(them)), dataclasses.replace(frame, **icons.sheet(picture, them)))
        except TimeoutError:
            return None
        n = re.search(r"\d+", reply)
        self._log("icon", what=what[:40], reply=reply[:20], of=len(them))
        return them[int(n[0]) - 1] if n and 0 < int(n[0]) <= len(them) else None

    _scroll = None  # the scrolling this step is (brain/scrolling.py)

    def _to_scroll(self):
        if self.confirmed[self._part_from :] or not self.cfg.named:
            return False
        self._scroll = scrolling.parse(self.task) or scrolling.goes_on(self.task, None if self._only_thinks else self._just_scrolled())
        if self._scroll is not None and self._scroll.on and self.rest:
            self._scroll = dataclasses.replace(self._scroll, on=False, pages=1.0)  # and then something else
        return self._scroll is not None

    def _just_scrolled(self):
        s = self.executor.s
        last = getattr(s, "last_scroll", None)
        return last if last and s.clock.now() - last[0] < instant.REPEAT_WINDOW_S else None

    def lines_of(self, planned):
        if planned.startswith(scrolling.LINES):
            self._certain = True
            return self._scrolls(self._scroll)
        if planned.startswith(slides.LINES):
            self._certain = True
            return self._writes_slides(*self._show)
        return super().lines_of(planned)

    async def _scrolls(self, want):
        """The wheel turns until what was asked for is reached: so many pages,
        the end, the thing they named, or a word from the user."""
        frame = self.ring.newest()
        x, y, page = frame.width // 2, frame.height // 2, frame.height * instant.PAGE_FRACTION
        if want.thing:
            async for line in self._scrolls_to(want, x, y, int(frame.height * 0.6)):
                yield line
            return
        in_page = (self.frontmost_app() or "").lower().removesuffix(".exe") in restraint.BROWSERS
        step = max(60, round(want.speed * 0.45 / 60) * 60) if in_page else instant.NOTCH_PX  # other programs know whole notches only
        start = moved_at = self.clock.now()
        gone, far = 0, page * want.pages if want.pages else math.inf
        while gone < far and not self._stopping():
            now = self.clock.now()
            if now - start > SCROLLS_ON_S:
                yield f"done {quote('Say keep scrolling to go on.')}\n"
                return
            step = int(min(step, far - gone)) or 1
            before = len(self.confirmed)
            yield f"scroll {x} {y} 0 {want.way * step}\n"
            gone += step
            await self._has_run(before)
            if self.ring.changed_after(now - 0.5) is not None:
                moved_at = now
            elif now - moved_at > END_OF_PAGE_S:
                yield f"done {quote('That is the end of the page.' if want.down else 'That is the top.')}\n"
                return
            await asyncio.sleep(max(0.0, start + gone / want.speed - self.clock.now()))
        yield f"done {quote('Scrolled.')}\n"

    async def _has_run(self, before):
        """The line that was just given has been carried out."""
        start = self.clock.now()
        while len(self.confirmed) == before and self.clock.now() - start < 1.5 and not self._stopping():
            await asyncio.sleep(0.01)

    async def _scrolls_to(self, want, x, y, by):
        """Down the page a window at a time, until the thing they named is in it."""
        seen, still = None, 0
        for i in range(SEEKS_WINDOWS):
            if self._stopping():
                return
            if i:
                now = self.clock.now()
                before = len(self.confirmed)
                yield f"scroll {x} {y} 0 {want.way * by}\n"
                await self._has_run(before)
                await self.ring.wait_change_after(now, 0.5)
                await asyncio.sleep(0.15)  # smooth scrolling
                await self.read_screen()
            if await self._in_view(want.thing):
                yield f"done {quote('Here it is.')}\n"
                return
            rows, frame = {r[1:] for r in self.on_screen}, self.ring.newest()
            still = still + 1 if rows == seen and (frame is None or not i or self.ring.changed_after(now) is None) else 0
            seen = rows
            if still >= 2:
                break
        self.rest = []
        yield f"say {quote(f'I went through the page and did not see {want.thing}.')}\ndone {quote('It is not here.')}\n"

    async def _in_view(self, thing):
        """Is it in the window: by the names on the screen, else by the picture."""
        words = restraint.words(re.sub(r"(?i)\s+(?:section|part|heading|chapter|title|paragraph)$", "", thing))
        for role, name, *_ in self.on_screen:
            if words and "link" not in role and role not in ("tab", "document", "window", "taskbar") and len(name.split()) <= len(words) + 6 and words <= restraint.words(name):
                return True
        frame = self.ring.newest()
        if frame is None or not self._on_this_computer():
            return False
        try:
            reply = await self._reads(IN_VIEW, f"Is this in the page, not only as a link in a menu or a list of contents: {thing}?", frame)
        except TimeoutError:
            return False
        self._log("in_view", reply=reply[:40])
        return reply.strip().lower().startswith("yes")

    _went_up = False  # scrolled back up to the video for its buttons

    async def _not_here(self):
        """"Like it", and nothing here can be liked: that is said, and nothing
        else is pressed instead. A page that just opened gets a moment."""
        if self.did_before or self.gate.pressed or not self.on_screen:
            return ""
        if (m := restraint.MUTE_IT.fullmatch(restraint.bare(self.task).rstrip(" .!?"))) and not any(re.search(r"\b(?:un)?mute\b", restraint.plain(r[1])) for r in self.on_screen):
            self._certain = True
            return f'press mute\ndone "{"The sound is back." if m["un"] or m["on"] or m["on2"] else "Muted."}"'
        said = restraint.bare(self.task).strip().rstrip(" .!?")
        if (m := restraint.PAUSE_IT.fullmatch(said)) and not any(re.match(r"(?:play|pause|resume|replay)\b", restraint.plain(r[1])) for r in self.on_screen):
            self._certain = True  # what plays is behind this window: the key for it reaches it
            return f'press playpause\ndone "{"Paused." if re.match(r"(?i)pause|stop", said) else "It plays."}"'
        if not self._in_mail() and plans.START_REPLY.fullmatch(said) and not any(re.match(r"reply\b", restraint.plain(r[1])) for r in self.on_screen):
            self._certain, self.rest = True, []
            return 'say "I see nothing here to reply to. Say whose email it is."\ndone "Nothing was written."'
        if re.fullmatch(r"(?i)(?:open|click(?:\s+on)?|press|follow|go\s+to)\s+(?:the|that|this)\s+link", said) and not any("link" in r[0] for r in self.on_screen):
            self._certain, self.rest = True, []
            return 'say "I see no link here."\ndone "Nothing was opened."'
        if not self._in_mail() and re.fullmatch(r"(?i)(?:delete|archive|trash|forward|star|reply\s+to|answer|print|get\s+rid\s+of)\s+(?:the|this|that|my)\s+e-?mail", said):
            self._certain, self.rest = True, []
            return 'say "No email is open here. Say whose it is."\ndone "Nothing was done."'
        if (self.frontmost_app() or "").lower() in ("", "explorer", *restraint.BROWSERS) and re.fullmatch(r"(?i)(?:delete|erase|clear|throw\s+(?:away|out)|get\s+rid\s+of)\s+(?:the|this|that|my)\s+notes?", said) and not re.search(r"(?i)\b(?:keep|docs|notion|onenote)\b", str(self._front_window()[1] or "")):
            self._certain, self.rest = True, []
            return 'say "I see no note here. Open it first."\ndone "Nothing was deleted."'
        if m := plans._IT_ON_OFF.fullmatch(said):
            self._certain, self.rest = True, []
            return f'say "Turn what {(m["a"] or m["b"]).lower()}? Say its name."\ndone "Nothing was changed."'
        if restraint.further_up(self.task, self.on_screen, str(self._front_window()[1] or "")) and (frame := self.ring.newest()) and not any(c.startswith("scroll") for c in self.confirmed[self._part_from :]):
            self._went_up = True
            return f"scroll {frame.width // 2} {frame.height // 2} 0 {-12 * frame.height}\nlook"  # the button is beside the video, and they are down at the comments
        start = self.clock.now()
        while why := restraint.not_here(self.task, self.on_screen, str(self._front_window()[1] or ""), self._focus_role or ""):
            if self.clock.now() - start > NOT_HERE_S or self._stopping():
                self._certain, self.rest = True, []
                return f"say {quote(why)}\ndone \"Nothing was pressed.\""
            await asyncio.sleep(0.1)
            await self.read_screen()
        if self.clock.now() > start and (row := restraint.direct(self.task, self.on_screen)) is not None:
            return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"'
        return ""

    async def _enough(self, result):
        if self.gate.kept:
            result.status, result.error = "stuck", self.gate.kept
            self.rest = []
            return True
        return await super()._enough(result)

    async def not_taken(self):
        """A link on a page that opened a moment ago can be there before it
        works: nothing came of the press, so it is pressed once more. Only a
        link, which leads somewhere and takes nothing back, and a button that
        would say its opposite by now (Mute, Unmute)."""
        if not self._pressed_early or self._last_line != "click" or not self.gate.pressed or self._again is not None:
            return ""
        if "link" not in self._last_role and not restraint.turns_around(self.gate.pressed[-1][1]):
            return ""
        self._again, start = "", self.clock.now()
        role, name, (x, y) = self.gate.pressed[-1]
        # The title is no sign: it may be the page before that changes it now.
        # And the page still moves while it fills up.
        while there := [r for r in await self.executor.s.seen() if r[1] == name and (r[0] in role or role == "image") and abs(r[2] - x) < 60 and abs(r[3] - y) < 90]:
            if self._stopping():
                return ""
            if self.clock.now() - start > LINK_WAIT_S:
                x, y = min(there, key=lambda r: abs(r[2] - x) + abs(r[3] - y))[2:]
                self.gate.pressed, self._planned = [], True
                self._again = f'click {x} {y} "{restraint.short(name)}"'
                return "the link was pressed before the page was ready"
            await asyncio.sleep(0.1)
        return ""

    def _more_videos(self):
        """"Play the fifth video", and the window shows two: the ones further
        down count on from those."""
        i, frame = restraint.which_video(self.task), self.ring.newest()
        if i is None or i < 0 or frame is None or not self.on_screen or (self.frontmost_app() or "").lower() not in restraint.BROWSERS:
            return ""
        here = restraint.videos(self.on_screen)
        if not here and not self._videos and "youtube" not in (self._front_window()[1] or "").lower():
            return ""
        self._videos += [r[1] for r in here if r[1] not in self._videos]
        if i < len(self._videos):
            row = next((r for r in here if r[1] == self._videos[i]), None)
            return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"' if row else ""
        if sum(c.startswith("scroll") for c in self.confirmed[self._part_from :]) >= LOOK_BELOW:
            return ""
        return f"scroll {frame.width // 2} {frame.height // 2} 0 {frame.height // 2}\nlook"

    async def _look_below(self):
        """What the user named is not in the window: further down the page,
        then, a window at a time. Back up when it is nowhere."""
        name, seen, ran, still = self._sought
        rows, frame = {r[1:] for r in self.on_screen}, self.ring.newest()
        if (row := restraint.direct(f"click {name}", self.on_screen)) is not None:
            self._sought = None
            return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"'
        if frame is None:
            self._sought = None
            return ""
        x, y, by = frame.width // 2, frame.height // 2, int(frame.height * 0.65)
        still = still + 1 if rows == seen else 0  # once can be a long text with no links in it
        if ran < LOOK_BELOW and still < 2:
            self._sought = (name, rows, ran + 1, still)
            return f"scroll {x} {y} 0 {by}\nlook"
        self._sought = None
        self.feedback.append(f'"{name}" is not in the list, and not further down the page either.')
        return f"scroll {x} {y} 0 {-by * ran}\nlook" if ran else ""

    def _seeks(self, name):
        """The model clicks something that is not there, and the request names
        it: is it worth looking further down for?"""
        said = restraint.words(self.task)
        return (
            f"below {name}" not in self._doubted
            and (self.frontmost_app() or "").lower() in restraint.BROWSERS
            and restraint.one_step(self.task)
            and bool(restraint.words(name))
            and restraint.words(name) <= said
        )

    def _followed(self, cmd):
        """Remember what an action that ran leaves behind for the next line."""
        gate, under = self.gate, getattr(self.gate, "under", None) or {}
        keys = cmd.args.get("keys", [])
        self._line_before, self._last_line = self._last_line, "+".join(["press", *keys]) if cmd.verb == "press" else cmd.verb
        voice = getattr(self.executor.s, "voice", None)
        if voice is not None and cmd.verb == "type" and self._line_before == "press+f2" and voice.get("picked"):
            voice["picked"] = (cmd.args["text"].strip(), *voice["picked"][1:])  # the file is called that now
            return
        if voice is not None and cmd.verb in ("type", "click", "double"):
            voice.pop("wrote", None)
            if cmd.verb != "type":
                voice["picked"] = (under.get("name") or "", *(gate.pressed_at or (0, 0))) if under.get("role") in ("row", "cell") else ()
                name, role = under.get("name") or "", under.get("role") or ""
                if voice["picked"] or self._in_mail() and role in ("button", "link") and len(name.split()) > 3:
                    voice["row"], voice["row_at"] = (name, *(gate.pressed_at or (0, 0)), role), time.monotonic()  # a line of a list
            if cmd.verb == "type" and "\n" not in cmd.args["text"].strip():
                voice["wrote"] = (time.monotonic(), cmd.args["text"], (self.frontmost_app() or "").lower(), True)
        elif voice and cmd.verb == "press" and "wrote" in voice:
            voice["wrote"] = (*voice["wrote"][:3], self._last_line == "press+control+end" and voice["wrote"][3])
        if cmd.verb in ("click", "double"):
            self._pressed_early = self._moved_on
            self._last_role = under.get("role") or ""
            meant, there = restraint.words(cmd.args.get("name")), restraint.words(under.get("name"))
            self._on_target = bool(meant & there) or bool(there) and not meant
            if "link" in self._last_role:
                self._leaves(2.0)
            if "name" in cmd.args and gate.pressed_at:
                pressed = under.get("name") or cmd.args["name"]
                gate.pressed.append((self._last_role, pressed, gate.pressed_at))
                gate.all_pressed.append(pressed)
                typed = any(c.startswith("type ") for c in self.confirmed[self._part_from :])
                self._submitted |= typed and restraint.SENDS.match(restraint.plain(pressed)) is not None
        elif cmd.verb == "press" and "return" in keys:
            self._submitted |= not self._in_mail() or bool({"control", "cmd"} & set(keys))
            sent = self._typed_in in ("field", "combobox") and not (self._in_mail() and restraint.ONE_VALUE.search(self._filled[1]))
            self._opening = (sent or self._launched is not None or self._in_start) and not slides.in_one(*self._front_window())
            if sent:
                self._leaves(2.5 if restraint._BAR.search(self._filled[1]) else 1.2)
        elif cmd.verb == "press" and self._last_line in ("press+option+f4", "press+f4+option"):
            self._closing = self._front_window()
        elif cmd.verb == "press" and self._last_line in ("press+option+left", "press+option+right", "press+left+option", "press+right+option"):
            self._leaves(1.2)

    _line_before = ""
    _filled = ("", "")  # the field (role, name) the last text went into
    _submitted = False  # a form or a message was sent off in this task
    _typed_in = ""  # the role of the field the last text went into

    def _launcher_pressed(self, cmd):
        """A click on an app's button on the taskbar, a double click on an
        icon of the desktop or a folder."""
        at = (cmd.args.get("x"), cmd.args.get("y"))
        role = next((r[0] for r in self.on_screen if (r[2], r[3]) == at), "")
        if cmd.verb == "double":
            return role == "row" and (self.frontmost_app() or "explorer").lower() == "explorer"
        return cmd.verb == "click" and role == "taskbar"

    def may_go_on(self, acts):
        return super().may_go_on(acts) or restraint.may_repeat(self.task)

    def _as_meant(self, text):
        """The user's own words the model typed as they were said: "at eight,
        no wait, at nine", "hello comma how are you"."""
        text = plans.put_right(text)
        said = instant.spoken_marks(text)
        return said if "\n" not in said and restraint.plain(text) in restraint.plain(self.task) else text

    def the_text_itself(self, said):
        """The story, note or poem it was asked to make up, written as a plain
        reply: that text is typed where the caret is."""
        text = restraint.made_up(self.task, said) if self.cfg.named else ""
        in_text = self._focus_role == "document" or self._in_mail() and restraint.BODY.search(self._focus_name)
        if not text or not in_text or restraint.takes_text(self._focus_role, self.frontmost_app() or "") is not True:
            return ""
        return f"type {quote(text)}\ndone {quote('Written.')}\n"

    def _new_line(self):
        """Return in a document: at the end of a text that shows nothing."""
        if self._last_line != "press+return" or self._in_start or self._launched is not None or (self.frontmost_app() or "").lower() != self._focus_app:
            return False  # it opened something
        if self._in_mail() and restraint.BODY.search(self._focus_name):
            return True
        return self._focus_role == "document" and self._focus_app not in restraint.BROWSERS | LAUNCHERS

    _first = None  # the screen when this step began (`outcome` compares with it)
    _proved = None  # whether that has come true already, where `_settle` found out

    async def _proof(self, want):
        """Whether what was asked for is so now (brain/outcome.py), looked at
        until it is or its time is up. None: this screen cannot tell."""
        s, start, got = self.executor.s, self.clock.now(), None
        while not self._stopping():
            self.on_screen = restraint.tidy(await s.seen())
            self.switches = dict(getattr(s, "seen_on", {}))
            got = outcome.shows(want, self._screen(), self._first)
            if got is False and want.kind == "searched" and self._last_dispatch_t is not None and await self.ring.wait_change_after(self._last_dispatch_t, 0.01, client_t=self._last_dispatch_client_t):
                got = None  # the names are the same, but the picture is not
                break
            if got or self.clock.now() - start > (want.wait_s if got is False else min(want.wait_s, 1.0)):
                break
            await asyncio.sleep(0.08)
        self._log("proof", want=want.kind, came_true=got, ms=round((self.clock.now() - start) * 1000))
        return got

    def _wanted(self):
        if self._first is None or self.cfg.dry_run or not getattr(self.executor.s, "names_clicks", False):
            return None
        return outcome.want(self.task, self._first) or outcome.after(self.confirmed[self._part_from :], self._first)

    async def _run(self, task):
        """A step that says it is done is looked at: is it so? If not, it is
        done once more from the screen as it is now; and if that does not help
        either, the user hears that it did not work instead of "done"."""
        self._first = self._proved = None
        result = await super()._run(task)
        for again in (True, False):
            if result.status != "done" or self.killswitch.stopped or (want := self._wanted()) is None:
                break
            came_true = self._proved if self._proved is not None else await self._proof(want)
            if came_true is not False or self.killswitch.stopped:
                break
            if not want.again and self.rest:
                # A sound that stayed on is no reason to drop what they asked for after it.
                result.summary = f"I tried it, but {want.failed}"
                break
            if not again or not want.again:
                result.status, result.error = "unverified", f"I tried it{' twice' if want.again else ''}, but {want.failed}"
                self.rest = []
                break
            self._log("once_more", want=want.kind)
            self._begin_again()
            turns, commands, self._first, self._proved = result.turns, result.commands, None, None
            result = await super()._run(task)
            result.turns, result.commands = result.turns + turns, result.commands + commands
        return result

    def _begin_again(self):
        """The same step from the start: what it pressed before is no reason
        not to press it now."""
        did, went, self.gate.all_pressed = self.did_before, self._went, []
        self.next_part()
        self.did_before, self._went = did, went

    async def _menu_is_there(self):
        """A press in a page with a video, that has more to come: the picture
        never stands still there, but the names on it do."""
        before, start = self._on_page(self.on_screen), self.clock.now()
        while self.clock.now() - start < MENU_WAIT_S and not self._stopping():
            rows = self._on_page(restraint.tidy(await self.executor.s.seen()))
            if rows != before:
                break
            await asyncio.sleep(0.05)

    async def _settle(self):
        if self._planned and self._last_line == "click" and self._done_summary is None and sites.is_playing(self._screen()):
            await self._menu_is_there()
            self._last_mutating_cmd = None
            return False
        if self._done_summary is not None and self._proved is None and not self.arriving() and (want := self._wanted()) is not None:
            self._proved = await self._proof(want)
            if self._proved is not None:
                self._last_mutating_cmd = None
                return False  # `_run` goes by that
        if self._new_line() or self._certain and self._done_summary is not None and plans.leaves_no_trace(self.task):
            return False
        voice = getattr(self.executor.s, "voice", None)
        if self._done_summary is not None and self._certain and not self.rest and voice is not None and self.arriving():
            # Nothing is left to do here: the window may come while the user
            # talks. Only the next request waits for it (`_until_it_is_there`).
            voice["arriving"] = (time.monotonic(), self._launched, self._last_front)
            return False
        return await super()._settle()

    async def _until_it_is_there(self):
        """The app that the request just before this one opened."""
        at, launched, front = getattr(self.executor.s, "voice", {}).pop("arriving", (-1000.0, None, None))
        if time.monotonic() - at > ARRIVE_MAX_S:
            return
        self._launched, self._last_front = launched, front
        while self.arriving() and time.monotonic() - at < ARRIVE_MAX_S and not self._stopping():
            await asyncio.sleep(0.05)
        self._launched = None

    def pressed_again(self):
        """It was pressed, it says so, and pressing it again was refused:
        there is nothing left to do."""
        return self.gate.again and restraint.one_step(self.task)

    def sure(self):
        if self._key_asked:
            return True  # the user named the key: that was all
        if self._new_line() or self._certain and plans.leaves_no_trace(self.task):
            return True
        if self._last_line.startswith("press+"):
            return self._last_line not in ("press+return", "press+cmd", "press+control+l", "press+tab")
        return self._last_line == "scroll" or (self._last_line in ("click", "double") and self._on_target and not self.halfway())

    def halfway(self):
        # The field was clicked and nothing typed in it, or an app the user did
        # not name was opened to do the task in.
        if self._last_line in ("click", "double") and self._last_role in ("field", "combobox"):
            return True
        typed = restraint.words("".join(self._turn_typed))
        return self._launched is not None and bool(typed) and not typed & restraint.words(self.task)

    def _closes_the_window(self, a):
        """The Close beside Minimize, not the one on a tab."""
        row = restraint.plain(a.get("name", "")) == "close" and restraint.place(self.on_screen, a["name"], (a["x"], a["y"]))
        beside = ("minimize", "minimise", "maximize", "maximise", "restore", "restore down")
        return bool(row) and any(restraint.plain(r[1]) in beside and abs(r[3] - row[3]) < 20 and 0 < row[2] - r[2] < 220 for r in self.on_screen)

    async def before(self, cmd):
        s = self.executor.s
        if cmd.verb in MUTATING and "windows" in s.state and (self.frontmost_app() or "").lower() not in LAUNCHERS:
            self._last_front = self._front_window()  # `arriving` compares with it; a rule asks no `screen_state`
        if not getattr(s, "names_clicks", False) or cmd.verb not in MUTATING:
            return []
        a, later = cmd.args, any(v in MUTATING for v in self._turn_verbs)
        if cmd.verb == "press" and self._last_line == "click" and later and self.gate.pressed and len(a.get("keys", [])) == 1:
            # The Subtitles button and then its key "c": that would take it back.
            does = _KEY_OF_A_VIDEO.get(a["keys"][0])
            if does is not None and does.search(self.gate.pressed[-1][1]) and (self.frontmost_app() or "").lower() in restraint.BROWSERS:
                return None
        if (
            cmd.verb == "press" and a.get("keys") == ["m"] and not self._certain and re.search(r"\byoutube\b", self._front_window()[1] or "", re.I)
            and self._focus_role not in ("field", "combobox") and restraint.not_asked("Mute", self.task)
        ):  # fmt: skip
            self._cut(cmd, "m mutes the video, and nobody asked for that")
            self.feedback.append("Not pressed: m is Mute. The sound of the computer goes up with press volumeup.")
            return []
        if (
            re.search(r"\btabs?\b", self.task, re.I)
            and re.search(r"\b(?:window|browser|everything|chrome|edge|firefox)\b", self.task, re.I) is None
            and (cmd.verb == "click" and self._closes_the_window(a) or cmd.verb == "press" and set(a.get("keys", [])) == {"option", "f4"})
            and (self.frontmost_app() or "").lower().removesuffix(".exe") in restraint.BROWSERS
        ):
            self._cut(cmd, "that closes the whole window")
            self.feedback.append("Not pressed: that closes the whole browser. ctrl+w closes the tab in front.")
            return []
        if cmd.verb in ("click", "double", "clicks", "type") and restraint.checks_for_a_person(
            self.on_screen, self._front_window()[1] or "", a.get("name", "")
        ):
            self._cut(cmd, "the page checks for a person")
            self.feedback.append(f'Nothing was pressed. Write answer "{restraint.A_PERSON}" and done.')
            return []
        if (
            not self._certain
            and restraint.asks(self.task)
            and not self.said
            and cmd.verb in ("click", "double", "type", "press")
            and not later
            and not self._planned
            and "a question" not in self._doubted
        ):
            self._doubted.add("a question")
            self._cut(cmd, "the user asked a question")
            self.feedback.append(
                'That is a question. When the answer is on the screen or you know it, write answer "..." and done. '
                "Only when it is not, do what finds it."
            )
            return []
        if cmd.verb == "clicks" and not restraint.may_repeat(self.task) and "x2" not in a:
            # "Many clicks on one spot" for a request that never said so: one, checked like any other.
            one = parse_line(f"click {a['x']} {a['y']}")
            cmd.verb, cmd.args, cmd.source, cmd.raw = one.verb, one.args, cmd.as_written, one.raw
            a = cmd.args
        if cmd.verb == "scroll" and self._last_line == "click" and "link" in self._last_role and self._left is not None:
            await self.read_screen()  # the page the link leads to: the one before is not to be scrolled
        if cmd.verb == "press" and "+".join(["press", *a["keys"]]) in OPENS_A_BOX:
            under = await s.under(focus=True)
            self._box_over = under and (under["role"], under["name"])
        kept, self._kept_return = self._kept_return, None
        if cmd.verb == "press" and a["keys"] == ["return"] and self._last_line == "click":
            if self._last_role in restraint._PRESSED and not restraint.new_line(self.task):
                return None  # Return on a button that was just clicked presses it again
        if cmd.verb == "press" and a["keys"] == ["return"] and self._last_line == "type" and not kept:
            under = await s.under(focus=True) or {}
            message = self._in_mail() and under.get("role") == "field" and restraint.BODY.search(under.get("name", ""))
            sum_ = (self.frontmost_app() or "").lower().removesuffix(".exe") in CALCULATORS
            if message or under.get("role") == "document" and not restraint.new_line(self.task) and not sum_:
                self._kept_return = cmd  # for the next line of text, if one comes
                return None
        if cmd.verb == "type" and self._in_start:
            # "my homework folder" in the search of the Start menu finds the web.
            text = re.sub(r"^(?:my|the)\s+|\s+(?:folder|file|app|program|application)$", "", a["text"].strip(), flags=re.I)
            if text and text != a["text"]:
                a["text"] = text
                cmd.source, cmd.raw = cmd.as_written, format_command(cmd)
        if kept is not None and cmd.verb == "type":
            return [kept, *(await self._ready_to_type(cmd))]
        if self._opening and cmd.verb != "press":
            self._cut(cmd, "it was written before the new screen was there")
        elif cmd.verb in ("click", "double") and a.get("name"):
            if restraint.plain(a["name"]) in ("minimize", "minimise"):
                s.voice["minimized"] = (self.frontmost_app() or "").lower().removesuffix(".exe")
            row = restraint.place(self.on_screen, a["name"], (a["x"], a["y"]))
            if not self._certain and not self.gate.pressed and restraint.one_step(self.task) and (them := buttons.asked(self.task, self.on_screen)[1]) and row not in them:
                # "Copy code" for "click the copy button next to ...": a Copy is there.
                row = min(them, key=lambda r: math.hypot(r[2] - a["x"], r[3] - a["y"]))
                if (far := math.hypot(row[2] - a["x"], row[3] - a["y"]) > 80) and "another button" in self._doubted:
                    row = restraint.place(self.on_screen, a["name"], (a["x"], a["y"]))  # it stays with it
                elif far and len(them) > 1:
                    self._doubted.add("another button")
                    self._cut(cmd, "that is another button")
                    self.feedback.append(f'Not clicked: the user wants "{row[1][:60]}", not "{a["name"][:60]}". There are {len(them)} of them: take the one they mean.')
                    return []
                a["name"] = restraint.short(row[1]) if row else a["name"]
            if row and not self._certain and not self._planned and row[0] in restraint._PRESSABLE and await self._no_sense(row[1]):
                self._cut(cmd, "that button does something else")
                self.feedback.append(f'Not clicked: "{row[1][:60]}" does something else than the user asked. Take another one from the list, or scroll to find it.')
                return []
            if row:
                if restraint.starts_a_search(row, self.task) and not any(c.startswith("type ") for c in self.confirmed[self._part_from :]):
                    # Nothing is typed yet: the box is meant, not the button beside it.
                    row = next((r for r in self.on_screen if r[0] in ("field", "combobox") and restraint.plain(r[1]).startswith("search")), row)
                if (now := self.switches.get((row[2], row[3]))) is not None and not later and cmd.verb == "click" and restraint.way_wanted(self.task, row[1]) == ("on" if now else "off"):
                    self._cut(cmd, "it is that way already")
                    self.feedback.append(f'Not pressed: "{row[1][:60]}" is {"on" if now else "off"} already. Write done.')
                    return []
                a["x"], a["y"] = row[2], row[3]
                if cmd.verb == "click" and a.get("button") == "left" and a.get("count") == 1:
                    if restraint.opens_file(self.task, self.frontmost_app() or "", row[0]):
                        cmd.verb = "double"
                        a.pop("button"), a.pop("count")
                cmd.source, cmd.raw = cmd.as_written, format_command(cmd)
            if self._in_mail() and restraint.is_send(a["name"]) and not plans._SEND_IT.fullmatch(restraint.bare(self.task).rstrip(" .!")) and self._unwritten():
                return []
            if later or (row is None and self.on_screen and a["name"] not in self._doubted):
                under = await s.under(at=(a["x"], a["y"]), name=a["name"])
                there = restraint.words((under or {}).get("name"))
                if under and not later and not there and under.get("role") in restraint._PRESSABLE:
                    return []  # a button without a name, where the picture shows it
                if under and not later and not under.get("at") and not there & restraint.words(a["name"]) and self._seeks(a["name"]):
                    self._doubted.add(f"below {a['name']}")
                    self._sought, self._planned = (a["name"], None, 0, 0), True
                    self._cut(cmd, f'"{a["name"]}" is not in the window: looking further down')
                    return []
                if under and not under.get("at") and not there & restraint.words(a["name"]):
                    if later:
                        self._cut(cmd, f'"{a["name"]}" is not there now')
                    elif there:
                        self._doubted.add(a["name"])
                        self._cut(cmd, f'"{a["name"]}" is not there')
                        self.feedback.append(
                            f'Not clicked: at that place is "{under["name"][:60]}", not "{a["name"][:60]}". '
                            "Take one from the list, or scroll to find it."
                        )
        elif cmd.verb == "type":
            if re.search(r"[A-Za-z]{2}", a["text"]) and (self.frontmost_app() or "").lower().removesuffix(".exe") in CALCULATORS:
                self._cut(cmd, "words do nothing on a calculator, or press its keys")
                self.feedback.append("Not typed: a calculator takes digits and + - * / only.")
                return []
            if not self._certain and not self._planned and self._in_mail() and (at := (await s.under(focus=True) or {}).get("name") or "") and self._not_a_name(a["text"], at):
                self._cut(cmd, "that is the box for who the mail goes to")
                self.feedback.append(f'Not typed: the cursor is in "{at}". Type who it goes to there, then click Message Body and type the words.')
                return []
            if not self._certain and (text := self._nobody_said(a["text"])) != a["text"]:
                if not text:
                    self._cut(cmd, "nobody said that address")
                    self.feedback.append("Not typed: the user gave no such address. Type the name they said instead, or search for it.")
                    return []
                a["text"] = text
                cmd.source, cmd.raw = cmd.as_written, format_command(cmd)
            if not self._certain and not self._planned and not self._in_start and restraint.nothing_to_write(self.task, a["text"]):
                self._cut(cmd, "they said nothing to write")
                self.feedback.append("Not typed: the user gave no words to write. Ask what it should say, or write done.")
                return []
            if not self._certain and (text := self._as_meant(a["text"])) != a["text"]:
                a["text"] = text  # "at eight, no wait, at nine"
                cmd.source, cmd.raw = cmd.as_written, format_command(cmd)
            if not self._certain and not self._planned and "its name" not in self._doubted and (kind := restraint.only_its_name(self.task, a["text"])):
                self._doubted.add("its name")
                self._cut(cmd, "that is only what it is called")
                self.feedback.append(f"Not typed: those are only the words of the request. Make up the {kind} yourself and type all of it, a few whole sentences.")
                return []
            if not self._certain and (self.frontmost_app() or "").lower() not in restraint.BROWSERS:
                if (text := restraint.one_per_line(self.task, a["text"])) != a["text"]:
                    a["text"] = text
                    cmd.source, cmd.raw = cmd.as_written, format_command(cmd)
            return await self._ready_to_type(cmd)
        elif cmd.verb == "press" and "f4" in a["keys"] and {"alt", "option"} & set(a["keys"]) and not self._screen().app and not re.search(r"(?i)\b(?:shut|turn|switch|power|restart|reboot)\b", self.task):
            self._cut(cmd, "on the empty desktop that turns the computer off")
            self.feedback.append("Not pressed: no window is in front. Write done.")
            return []
        elif cmd.verb == "press" and set(a["keys"]) in ({"delete"}, {"forwarddelete"}, {"control", "a"}) and not self._certain:
            # After a click on a button it "cleared the field" that was not there.
            under = await s.under(focus=True)
            if under and restraint.takes_text(under["role"], under["app"]) is False and self._last_line == "click":
                return None
            if "a" in a["keys"] and under and under["role"] == "document" and restraint.takes_text(under["role"], under["app"]) is True:
                if not restraint.all_of_the_text(f"{self.task} {self._their_words}"):
                    self._cut(cmd, "the user did not ask to change all of the text")
                    self.feedback.append("Not selected: the request is about a part of the text. Click behind that part and delete only it.")
                    return []
        elif cmd.verb == "press" and {"control", "l"} == set(a["keys"]):
            if (self.frontmost_app() or "").lower() not in restraint.BROWSERS | {"explorer"}:
                # There is no address bar here: the browser first.
                self._cut(cmd, "no browser is in front")
                return [parse_line(line) for line in ("press win", f'type "{self._browser()}"', "press return")]
        return []

    def _not_a_name(self, text, at):
        """The words of a mail, on their way into the box for who it goes to:
        "happy birthday" was once sent to "happy birthday"."""
        if re.match(r"(?i)(?:to|cc|bcc|recipients?|to recipients)\b", at) is None:
            return False
        words = text.strip(" ,;.!?")
        if "@" in words or len(words.split()) < 2:
            return False
        said = f"{self._whole} {self.task} {self._their_words}"
        return re.search(rf"\b(?:to|for|cc|bcc|add|include|invite|e-?mail|message|tell|ask|send|write)\s+(?:my\s+)?{re.escape(words)}\b", said, re.I) is None or re.search(rf"\b(?:saying|says?|that)\s+{re.escape(words)}\b", said, re.I) is not None

    def _nobody_said(self, text):
        """An address the model made up ("mom@gmail.com", "coolmathgames4kids.com")
        is not typed: the name goes in, or the words are searched for."""
        said = f"{self._whole} {self.task} {self._their_words}".lower()
        shown = " ".join(r[1] for r in self.on_screen).lower()
        joined = re.sub(r"[^a-z0-9@.]", "", re.sub(r"\s+dot\s+", ".", re.sub(r"\s+at\s+", "@", said)))
        if m := re.fullmatch(r"\s*([\w.+-]+)@([\w-]+(?:\.[\w-]+)+)\s*", text):
            whole = m[0].strip().lower()
            if whole in joined or whole in shown or whole in " ".join(str(v[2]) for v in getattr(self.executor.s, "voice", {}).get("history") or ()).lower():
                return text
            return next((w for w in re.split(r"[._+-]", m[1]) if len(w) > 1 and re.search(rf"\b{re.escape(w.lower())}\b", said)), "")
        if (m := re.fullmatch(r"\s*(?:https?://)?(?:www\.)?([\w-]+(?:\.[\w-]+)*)\.([a-z]{2,6})(/\S*)?\s*", text, re.I)) is None or (self.frontmost_app() or "").lower() not in restraint.BROWSERS or self._in_mail():
            return text
        host = f"{m[1]}.{m[2]}".lower()
        name = re.sub(r"[^a-z0-9]", "", m[1].lower().split(".")[-1])
        if name in joined.replace(".", "") or host in shown or any(host.endswith(site) or site.endswith(host) for site in plans.SITES.values()):
            return text
        asked = re.sub(r"(?i)^(?:(?:go|get|take\s+me|bring\s+me|head)\s+(?:on\s*)?(?:to|onto|on)|open(?:\s+up)?|visit|show\s+me|load)\s+(?:the\s+|my\s+)?|\s+(?:website|web\s+site|site|page)$|^(?:open\s+|go\s+to\s+)?the\s+(?:website|site)\s+", "", restraint.bare(self.task).rstrip(" .!?"))
        return asked if 0 < len(asked.split()) < 9 else text

    def _browser(self):
        """The browser to open: the one that has a window, else Chrome."""
        rows = self.executor.s.state.get("windows")
        apps = [str(w.get("app") or "").lower() for w in rows or () if isinstance(w, dict)]
        name = next((a for a in apps if a in restraint.BROWSERS), "chrome")
        return {"msedge": "microsoft edge"}.get(name, name)

    def on_screen_counts(self):
        """Whether there is anything to read a number off: on a calculator
        "is it at 2 yet?" pressed Two again each time."""
        return (self.frontmost_app() or "").lower().removesuffix(".exe") not in CALCULATORS

    def unfinished(self):
        if self._certain:
            return ""
        ran = self.confirmed[self._part_from :]
        typed = any(c.startswith("type ") and "(ok" in c for c in ran)
        pressed = [name for _, name, _ in self.gate.pressed]
        keys = any(c.startswith("press ") for c in ran)
        if self._last_line == "press+cmd" or (self._last_line == "click" and pressed and restraint.plain(pressed[-1]) == "start"):
            if not re.search(r"\bstart\b", self.task, re.I):
                return "only the Start menu is open: type the name of the app and press return"
        if restraint.counts(self.task) and "click" in self._turn_verbs and self._looks < 2 and self.on_screen_counts():
            self._looks += 1
            return LOOK_AT_IT
        if restraint.mail_not_written(self.task, pressed, typed):
            return "nothing is written in the mail yet: type the words, then press Send"
        if self._in_mail() and not self._submitted and restraint.mail_not_sent(self.task):
            if self._written:
                # The words are there: pressing Send needs no more thought (the user is asked first).
                self._send_next = self._planned = self._send_row() is not None
                return "it is written but not sent yet: press the Send button"
            if not self._forwards() and (body := next((r for r in self.on_screen if r[0] == "field" and restraint.BODY.search(r[1])), None)):
                return f'"{body[1]}" is still empty: click it, type the message, then press the Send button'
        if restraint.asks(self.task) and not self.said and (pressed or typed):
            return 'the user is waiting for an answer: write answer "..." with what the screen says'
        return restraint.missing(self.task, typed, self._submitted) or restraint.left_out(self.task, pressed, keys)

    _kept_return = None  # a Return at the end of a text: it runs only when more text follows

    def _in_mail(self):
        state = self.executor.s.state
        return email_only.is_mail(str(state.get("frontmost_app") or ""), str(state.get("window_title") or ""))

    def _forwards(self):
        """A mail that is passed on has its words already."""
        return any(restraint.plain(p) == "forward" for p in self.gate.all_pressed)

    def _unwritten(self):
        """The mail is about to go out and nothing was typed in its message."""
        body = next((r for r in self.on_screen if r[0] == "field" and restraint.BODY.search(r[1])), None)
        pasted = any(re.match(r"press (?:ctrl|cmd)\+v \(ok", c) for c in self.confirmed[self._part_from :])
        if body is None or self._written or pasted or "nothing in the mail" in self._doubted or self._forwards():
            return False
        self._doubted.add("nothing in the mail")
        self._turn_cut = True
        self.feedback.append(f'Not sent: "{body[1][:40]}" is still empty. Click it and type the message, then send.')
        return True

    _videos: list = []  # the videos seen so far while scrolling to the one asked for
    _box_over = None  # what had the focus before a shortcut that opens a box
    _again = None  # the press on a link that nothing came of; "" once it was looked at
    _sought = None  # (name, the list before the last scroll, scrolls, of them without a change) of what is looked for down the page
    _looks = 0  # how often a number was looked at again before `done` counted
    _in_start = False  # the last text went into the Start menu's search
    _written = False  # something was typed in a message
    _subject = False  # and in its subject
    _send_next = False  # all that is left to do is to press Send

    def _cut(self, cmd, why):
        self._turn_cut = True
        self.print(f"  cut at {cmd.verb}: {why}")
        self._log("turn_cut", verb=cmd.verb, why=why)

    async def _ready_to_type(self, cmd):
        """Typing with no text field in focus presses the page's shortcuts (k
        pauses a video), and a second search was added to the first one."""
        s = self.executor.s
        start = self.clock.now()
        while True:  # the focus follows a click a moment later
            under = await s.under(focus=True)
            if under is None:
                return []
            takes = restraint.takes_text(under["role"], under["app"])
            wait = NAME_WAIT_S if self._last_line in ("press+f2", "press+control+shift+n") else FIELD_WAIT_S
            if self._last_line in OPENS_A_BOX and (under["role"], under["name"]) == self._box_over:
                takes, wait = False, NAME_WAIT_S  # still the text the box opens over
            if takes is not False or self.clock.now() - start > wait or self._stopping():
                break
            await asyncio.sleep(0.03)
        filled, self._filled = self._filled, (under["role"], under["name"])
        self._typed_in = under["role"]
        self._in_start = (under["app"] or "").lower().removesuffix(".exe") in LAUNCHERS
        if takes and filled == self._filled and self._last_line.startswith("press+return") and under["role"] != "document":
            if restraint.ONE_VALUE.search(under["name"]) and not restraint.BODY.search(under["name"]):
                subject = next((r for r in self.on_screen if r[0] == "field" and re.search(r"\bsubject\b", r[1], re.I)), None)
                text = cmd.args["text"]
                if subject and subject[1] != under["name"] and not self._subject and len(text) <= 60 and text[-1:] not in ".!?,":
                    self._typed_in, self._filled, self._subject = "field", (subject[0], subject[1]), True
                    return [parse_line(f"click {subject[2]} {subject[3]}")]
                body = next((r for r in self.on_screen if r[0] == "field" and restraint.BODY.search(r[1])), None)
                if body is not None:  # the words of a message, still in "To": they go in the message
                    self._typed_in, self._filled, self._written = "field", (body[0], body[1]), True
                    return [parse_line(f"click {body[2]} {body[3]}")]
                fields = [r for r in self.on_screen if r[0] == "field" and r[1] != under["name"]]
                self._cut(cmd, "that field is filled in already")
                self.feedback.append(
                    f'"{under["name"][:40]}" is filled in already. Click the next field first: '
                    + ", ".join(f'"{r[1]}"' for r in fields if not restraint._BAR.search(r[1]))[:200]
                )
                return []
        field, extra = None, []
        if takes is False and self._last_line in OPENS_A_BOX and self._box_over and self._box_over[0] == "document":
            self._cut(cmd, "the box for it did not open")
            self.feedback.append("Nothing was typed: the box for it did not open.")
            return []
        if takes is False:
            field = self._field_meant()
        elif restraint.is_address_bar(under["role"], under["name"], under["app"]):
            if restraint.leaves_the_page(self.task, cmd.args["text"]) and "another page" not in self._doubted:
                self._doubted.add("another page")
                self._cut(cmd, "the request is about this page")
                self.feedback.append("Nothing was typed: what the user means is on this page. Scroll down to find it, never search the web for it.")
                return []
            if not restraint.is_address(cmd.args["text"]) and restraint.one_search(self.task):
                field = restraint.search_box(self.on_screen, self.task)
        if field is not None:
            # The words belong in that field: a search on an open site goes in
            # the site's own search box, not in the address bar.
            self._typed_in = field[0]
            extra = [parse_line(f"click {field[2]} {field[3]}")]
            if restraint.replaces_text("field", field[1]):
                extra.append(parse_line("press ctrl+a"))
            return extra
        if takes is False:
            self._cut(cmd, "no text field has the focus")
            fields = [r for r in self.on_screen if r[0] in ("field", "combobox") and not restraint._BAR.search(r[1])]
            names = ", ".join(f'"{r[1]}"' for r in fields[:5])
            self.feedback.append(
                "The text was not typed: no text field has the focus. Click the right field first"
                + (f" ({names}), then type." if names else ".")
            )
            return []
        self._written |= restraint.BODY.search(under["name"]) is not None
        self._subject |= re.search(r"\bsubject\b", under["name"], re.I) is not None
        fresh = self._last_line not in ("type", "press+control+l", "press+control+a", "press+option+d")
        if fresh and restraint.replaces_text(under["role"], under["name"]):
            return [parse_line("press ctrl+a")]
        if plans.NEW_SUBJECT.fullmatch(restraint.bare(self.task).rstrip(" .")):
            # The new subject takes the place of the old one, and never lands in the message.
            if re.search(r"\bsubject\b", under["name"], re.I):
                return [parse_line("press ctrl+a")] if fresh else []
            if self._written:
                self._cut(cmd, "the subject does not have the focus")
                self.feedback.append("The text was not typed: that is not the subject. Click the subject field first.")
        return []

    def _field_meant(self):
        """The field the last click was for: one with its words, else the only one."""
        fields = [r for r in self.on_screen if r[0] in ("field", "combobox") and not restraint._BAR.search(r[1])]
        if not self._last_line:  # the user only said what to write, and there is one place for it
            places = [r for r in fields if not restraint.replaces_text(r[0], r[1])]
            return places[0] if len(places) == 1 else None
        if not fields or self._last_line not in ("click", "double"):
            return None
        said = restraint.words(self.gate.pressed[-1][1]) if self.gate.pressed else set()
        return next((r for r in fields if said & restraint.words(r[1])), fields[0] if len(fields) == 1 else None)

    def _landed(self, cmd, timing) -> None:
        """Tell the model what its click landed on ("click 500 60 (ok, on field
        "Address and search bar")"): in the next picture it cannot see that."""
        under = getattr(self.gate, "under", None)
        if not under or cmd.verb not in ("click", "double") or timing.extra.get("error") or not self.confirmed:
            return
        if under["name"] and self.confirmed[-1] == f"{cmd.as_written} (ok)":
            name = under["name"][:60].replace('"', "'")
            self.confirmed[-1] = f'{cmd.as_written} (ok, on {under["role"]} "{name}")'

    def refuses_long_type(self, cmd, timing, assessment) -> bool:
        """A Windows Drive `type` line over WINDOWS_DRIVE_TYPE_CHARS is refused
        before it gets a command id or reaches the gate. The rest of the turn
        is skipped (a Return after it must not submit half a text) and the
        model is told to split the line; refused too often in a row, the task
        stops, as for a client refusal."""
        s = self.executor.s
        why = type_too_long(cmd, s.mode, s.platform)
        if why is None:
            return False
        self._not_run(cmd)
        if assessment is not None:
            assessment.cancel()
        timing.dispatched_t = self.clock.now()
        timing.extra["verdict"] = "deny"
        timing.extra["type_too_long"] = True
        self.confirmed.append(f"type ({len(cmd.args['text'])} characters) (refused: too long for Windows Drive)")
        self.print(f"  REFUSED type of {len(cmd.args['text'])} characters: over {WINDOWS_DRIVE_TYPE_CHARS}")
        self._log("type_too_long", chars=len(cmd.args["text"]))
        self._finish_timing(timing)
        self._done_summary = None
        self._refused_turn = True
        self.interrupt("command rejected")
        if self._recoveries < MAX_RECOVERIES:
            self._recoveries += 1
            self.feedback.append(why)
        else:
            self.killswitch.trigger("command failed or denied")
        return True

    async def report(self, timing):
        cmd_id = timing.extra.get("cmd_id")
        if cmd_id is None:
            # Refused in the brain before it got a command id (a system
            # shortcut in Background mode, guide mode, a drawing past its
            # limit): the client never ran it, so there is nothing to time.
            # Outside dry-run such a line still gets an app-response watcher,
            # and report_updates used to crash the task here (public #1226).
            return
        c = timing.clocks()
        await self.executor.s.emit(
            "clock.report",
            cmd_id=cmd_id,
            obs=c["observation"],
            net=c["transport"],
            inf=c["inference"],
            line=c["line"],
            disp=c["dispatch"],
            app=c["app_response"],
            fb=c["feedback"],
        )

    async def report_updates(self):
        """Re-send clocks that gained app response or feedback since."""
        for t in self.timings:
            if t.app_response_t is not None and t.extra.get("reported") != (
                t.app_response_t,
                t.feedback_t,
            ):
                await self.report(t)
                t.extra["reported"] = (t.app_response_t, t.feedback_t)

    async def _turn(self, turn):
        result = await super()._turn(turn)
        await self.report_updates()
        return result

    async def think_ahead(self, task):
        """The model's first reply to this request, asked for while the user
        may still be talking (brain/ahead.py). None when no model is needed
        or there is nothing to look at yet. This brain is for that only."""
        self._only_thinks = True
        self.task = self.parts(await self._in_steps(await self.as_they_mean(task)))[0]
        self._doubted = set()
        if self.ring.newest() is None or draw.asks_to_draw(self.task):
            return None
        look = await self._look(1)
        if await self.direct():
            return None
        if await self.put_plainly():
            look = await self._look(1)
            if await self.direct():
                return None
        return Ahead(self.provider, look.messages, look.images, self.cfg.max_tokens)

    async def run(self, task):
        try:
            await self._until_it_is_there()
            result = await super().run(await self._in_steps(await self.as_they_mean(task)))
            result.nothing_ran = not any("(ok" in c and not c.startswith(("look", "wait")) for c in self.confirmed)
        finally:
            _decoded.cache_clear()  # no screenshot outlives its task
        await self.report_updates()
        return result

    async def raw(self, lines):
        frame = self.ring.newest()
        if not frame or not lines:
            raise ValueError("need a frame and at least one command")
        # The table read for this frame, as a planner turn waits for it
        # (BrainLoop._turn): the client sends it just after the frame.
        table = await self.elements.wait_for(frame.seq, frame.width, frame.height) if self.elements else None
        commands = [parse_line(line, width=frame.width, height=frame.height, elements=table) for line in lines]
        if any(not isinstance(c, Command) or "\n" in line or "\r" in line for c, line in zip(commands, lines)):
            raise ValueError("invalid command batch")
        self.task = "Direct commands"
        # Keys an earlier act holds down turn these lines into chords, as in a turn.
        self._planned_held = set(self.gate.held)
        # The app keys go to, as a turn reads it: Return in an editor's
        # document runs ("hit enter" in Notepad) only when the client named it.
        self._client_stale = False
        self._plan_app = await self.front_bundle()
        with self.acting():
            try:
                for i, cmd in enumerate(commands, 1):
                    if self.elements:
                        # The gate names what a pixel click lands on from this
                        # table (`_plan`, then the name and dialog floors). A
                        # direct command has no task words for the offline
                        # decider to score, so without it a click on Send ran
                        # as an ordinary click (public #1573). Each line reads
                        # the table for the newest frame: an earlier line of
                        # the batch may have opened a dialog.
                        newest = self.ring.newest() or frame
                        self.table = await self.elements.wait_for(newest.seq, frame.width, frame.height)
                    t = self.clock.now()
                    await self._dispatch(cmd, ActionTiming(1, i, cmd.raw, frame.t, t, t, t, t), frame)
                    last = self.timings[-1].extra
                    if self.interrupted.is_set() or last["verdict"] == "deny" and not last.get("soft"):
                        break
            finally:
                # MCP act, Live act and Insert end here, and the caller then goes
                # back to Listening: never leave the mouse button down.
                await self._let_go_bounded("direct commands ended")
        return self.confirmed

    async def _release_after_stalled_move(self):
        """The move back stalled: send `release mouse` without waiting for
        its acknowledgement. The client runs lines in order, so the button
        goes up after the move, where it went down."""
        s = self.executor.s
        frame = self.ring.newest()
        if s.local or frame is None:
            return
        s.serial += 1
        s.cmd_id = f"c_{s.serial:012d}"
        item = dict(cmd_id=s.cmd_id, line="release mouse", seq=frame.seq, frame_seq=frame.seq, mode=s.mode)
        await s.emit("computer.commands", cmds=[item])
