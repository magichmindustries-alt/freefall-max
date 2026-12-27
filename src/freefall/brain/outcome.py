"""Did it work? What a request that is "done" has to have left behind, and
whether the computer shows that: read from the open windows and the names on
the screen, not asked of the model. Only what can be told for sure is looked
at; for the rest there is no answer, and nobody is kept waiting."""

import re
from dataclasses import dataclass

from . import plans, restraint, sites
from .restraint import bare, plain


@dataclass(frozen=True)
class Want:
    kind: str
    what: str  # what is wanted, in small letters
    failed: str  # said when it did not come true: "I tried it twice, but ..."
    wait_s: float = 1.2  # how long it may take
    again: bool = True  # a second try does no harm


_PAGE_S, _APP_S = 7.0, 6.0
_OUT = re.compile(r"exit full ?screen")
_IN = re.compile(r"(?:full ?screen|enter full ?screen)\b")
_NO_PAGE = re.compile(r"^(?:new tab|untitled|about:blank|loading|start page|blank page|)$", re.I)
_BROWSER_NAME = re.compile(r"(?: and \d+ more pages?)?(?: - (?:personal|profile \d+|work|guest|inprivate))?\s*[-\u2013\u2014]\s*(?:google chrome|microsoft\W*edge|mozilla firefox|brave|opera)$", re.I)
_ON_OFF = re.compile(r"(?P<verb>pause|play|mute|unmute)(?: (?:it|this|that|(?:the |this )?(?:video|music|song|sound)))?", re.I)
_SHOWN = {"pause": ("play", "pause"), "play": ("pause", "play"), "mute": ("unmute", "mute"), "unmute": ("mute", "unmute")}
_BY_KEY = r"(?: (?:shift )?\w| video| audio)?"


def page_title(title: str) -> str:
    """The title of the page, without the name of the browser."""
    return _BROWSER_NAME.sub("", (title or "").replace("\u200b", "")).strip()


def want(task: str, s: plans.Screen) -> Want | None:
    """What has to be so after this step, or None when that cannot be told
    from its words. `s` is the screen before it."""
    said = bare(task).rstrip(" .!?")
    if not said or not said.isascii() or len(said) > 300:
        return None
    if plans._UNFULL.fullmatch(said):
        return Want("small", "", "it is still full screen")
    if plans._FULL.fullmatch(said) and s.in_browser:
        return Want("full", "", "it is not full screen")
    if (m := sites._QUALITY.fullmatch(said)) and sites.is_playing(s) and sites._ABOUT_QUALITY.search(said):
        return Want("quality", m["n"] or "", "the quality did not change", 1.5)
    if m := _ON_OFF.fullmatch(said):
        verb = m["verb"].lower()
        if any(re.fullmatch(f"(?:{'|'.join(_SHOWN[verb])}){_BY_KEY}", plain(r[1])) for r in s.rows if r[0] == "button"):
            return Want("button", verb, {"pause": "it is still playing", "play": "it is not playing", "mute": "the sound is still on", "unmute": "it is still muted"}[verb], again=False)  # a second press takes the first one back
        return None
    if m := plans._SWITCH.fullmatch(said):
        on = (m["a"] or m["b"] or m["d"] or ("on" if (m["c"] or "").lower() == "enable" else "off")).lower()
        spoken, name = plans._named(m["what"] or m["what2"] or m["what3"] or m["what4"])
        return Want("switch", f"{on} {plans._ALSO_CALLED.get(name, plain(name))}", f"{spoken} did not go {on}", 1.5, again=False)  # a second press takes the first one back
    if (m := plans._CLOSE.fullmatch(said)) and not re.search(r"\b(?:tabs?|all|every\w*|without|but)\b", said, re.I):
        spoken, name = plans._app_named(m[1], s)
        if plans.APPS.get(name) and (s.app.lower() in plans.APPS[name] or plans._open_window(name, s)):
            return Want("closed", name, f"{spoken} is still open", 2.0)
        return None
    if m := plans._OPEN.fullmatch(plans._IN_BROWSER.sub("", plans._NEW_TAB.sub("", said))) or plans._GO_TO.fullmatch(plans._IN_BROWSER.sub("", plans._NEW_TAB.sub("", said))):
        spoken, name = plans._named(m[1])
        address = plans.address_of(task)
        program = bool(plans.APPS.get(name)) and (not address or name in plans._APP_FIRST and plans._GO_TO.fullmatch(said) is None and not plans._IN_BROWSER.search(said))
        if program:
            return Want("open", name, f"{spoken} did not open", _APP_S)
        if address:
            return Want("site", address, f"{spoken} did not open", _PAGE_S)
        return None
    return None


def _on_page(address: str, title: str) -> bool:
    """A page's title names its site nearly always: "Inbox - Gmail"."""
    host = address.split("/")[0].lower().removeprefix("www.")
    names = [n for n in re.split(r"\.", host)[:-1] if len(n) > 2] or [host]
    squashed = re.sub(r"[^a-z0-9]", "", title.lower())
    return any(n.replace("-", "") in squashed for n in names)


def came_true(w: Want, s: plans.Screen, began: str = "") -> bool | None:
    """Whether the screen shows it now. None: this screen cannot tell."""
    names = [plain(r[1]) for r in s.rows if r[0] != "taskbar"]
    buttons = [plain(r[1]) for r in s.rows if r[0] == "button"]
    if w.kind in ("full", "small"):
        out, into = any(_OUT.match(n) for n in buttons), any(_IN.match(n) for n in buttons)
        return None if not (out or into) else out if w.kind == "full" else not out
    if w.kind == "quality":
        chosen = any(re.search(rf'click .*"{w.what or r"[0-9]{3,4}"}p', line) for line in s.ran)
        return chosen and not any(re.match(r"\d{3,4}p", n) for n in names)
    if w.kind == "button":
        now, before = _SHOWN[w.what]
        has = [n for n in buttons if re.fullmatch(f"(?:{now}|{before}){_BY_KEY}", n)]
        return None if not has else any(n.startswith(now) for n in has)
    if w.kind == "switch":
        on, _, name = w.what.partition(" ")
        fits = [r for r in s.rows if r[0] in restraint._PRESSABLE and re.search(rf"\b{re.escape(name)}\b", plain(r[1])) and (r[2], r[3]) in s.on]
        return s.on[fits[0][2:4]] is (on == "on") if len(fits) == 1 else None
    if w.kind == "closed":
        programs = plans.APPS[w.what]
        if s.app.lower() not in programs and not plans._open_window(w.what, s):
            return True
        # It asks whether to save: that is for the user to say.
        return None if any(re.match(r"(?:don t|do not) save\b|save as\b", n) for n in buttons) else False
    if w.kind == "open":
        return s.app.lower() in plans.APPS[w.what] or plans._open_window(w.what, s)
    if w.kind == "site":
        if not s.in_browser:
            return False
        title = page_title(s.title)
        if _on_page(w.what, title):
            return True
        # A page with a title of its own, that was not there before.
        return False if _NO_PAGE.match(title) or title == page_title(began) else None
    return None


_LINE = re.compile(r'(?P<verb>click|double) (?P<x>\d+) (?P<y>\d+)(?: (?:left|right|middle))?(?: "(?P<name>.*?)")?(?: \(ok.*)?$')
_TYPED = re.compile(r'type "(?P<text>.*)"(?: \(ok.*)?$')


def after(ran: list[str], s: plans.Screen) -> Want | None:
    """What the lines that ran must have led to, where the words of the
    request do not say: another tab, a new folder, the results of a search.
    `ran` is as the brain confirmed it, `s` the screen before."""
    ran = [line for line in ran if not line.startswith(("wait", "look", "say", "done", "move"))]
    if not ran:
        return None
    last = ran[-1]
    if m := _LINE.match(last):
        x, y = int(m["x"]), int(m["y"])
        row = next((r for r in s.rows if abs(r[2] - x) <= 4 and abs(r[3] - y) <= 4), None)
        if row is None:
            return None
        if m["verb"] == "click" and row[0] == "tab" and s.in_browser and y < 60:
            return Want("title", row[1], "that tab did not come to the front", 1.5)
        if m["verb"] == "click" and "link" in row[0] and s.in_browser and restraint.videos([row]):
            name = re.sub(r"(?i)\s+(?:\d+ (?:hours?|minutes?|seconds?),? ?)+$", "", row[1])
            return Want("opened", name, "the video did not open", 6.0)
        return None
    typed = _TYPED.match(ran[-2]) if len(ran) > 1 else None
    if last.startswith("press return") and typed:
        if s.app == "explorer" and any(line.startswith("press ctrl+shift+n") for line in ran):
            return Want("row", typed["text"], "I do not see the new folder", 2.5, again=False)
        if s.in_browser and len(ran) > 2 and re.match(r'(?:click .*search|press ctrl\+(?:a|l))', ran[-3], re.I) and not restraint.is_address(typed["text"]):
            return Want("searched", typed["text"], "the search did not go through", 3.0)
    return None


def _other_page(now: list, before: list) -> bool:
    """The page shows anything it did not, or no longer shows something:
    the results in a list of emails are mostly the emails that were there."""
    a, b = ({r[1] for r in rows if r[0] != "taskbar" and r[3] > 90} for rows in (now, before))
    return a != b


def shows(w: Want, s: plans.Screen, first: plans.Screen) -> bool | None:
    """`came_true` for what `after` wants."""
    title, was = page_title(s.title), page_title(first.title)
    if w.kind == "opened" and title != was and not _NO_PAGE.match(title):
        return True  # a video is often called something else on its own page
    if w.kind in ("title", "opened"):
        stem = plain(re.sub(r"\.\w{2,5}$", "", w.what))
        return bool(stem) and (plain(title).startswith(stem[:40]) or stem.startswith(plain(title)) and bool(plain(title)) or f" {stem[:40]}" in f" {plain(s.title)}")
    if w.kind == "row":
        return any(plain(r[1]) == plain(w.what) for r in s.rows if r[0] in ("row", "button", "text", "cell", "field"))
    if w.kind == "searched":
        said = restraint.words(w.what)
        return bool(said) and said <= restraint.words(title) or title != was and not _NO_PAGE.match(title) or _other_page(s.rows, first.rows)
    return came_true(w, s, first.title)
