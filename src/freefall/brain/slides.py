"""Slide shows: "make a slide show about volcanoes". The model writes the
titles first and then the points of one slide at a time, so the first slide is
on the screen in a second; the keyboard does the rest, in PowerPoint or in
Google Slides."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..commands import quote
from . import restraint

LINES = "writing slides"
MOST, USUAL = 20, 6
_NUMBERS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)} | {"fifteen": 15, "twenty": 20, "a couple of": 2, "a few": 4, "some": 4}
_N = rf"(?P<n{{0}}>\d+|{'|'.join(_NUMBERS)})"
_IN = r"(?:\s+(?:in|on|with|using)\s+(?:(?:my|the)\s+)?(?P<{0}>google(?:\s+slides)?|power\s?point|microsoft\s+powerpoint))?"
_SHOW = r"(?:slide\s?shows?|slide\s+decks?|decks?|presentations?|power\s?points?(?:\s+(?:presentation|slide\s?show|show|deck))?|(?P<g>google\s+slides(?:\s+(?:presentation|slide\s?show))?))"
_MAKE = r"(?:make|create|build|write|prepare|put\s+together|design|do|start|give|generate|draft)\s+(?:me\s+|us\s+|up\s+)?"
_ASKS = re.compile(
    rf"{_MAKE}(?:(?:a|an|my|the|another|some)\s+)?(?:(?:new|short|small|quick|little|simple|nice|good|cool|long|whole|full)\s+)*(?:{_N.format(1)}[\s-]+(?:slide|page)\s+)?{_SHOW}"
    rf"{_IN.format('in1')}(?:\s+(?:with|of|that\s+has)\s+{_N.format(2)}\s+slides)?{_IN.format('in2')}(?:[\s,:]+(?:(?:that\s+is\s+)?(?:all\s+)?about|on|for|of|called|titled|named|explaining|showing|to\s+(?:show|explain))\s+(?P<topic>\S.*))?", re.I
)
_SO_MANY = re.compile(rf"{_MAKE}{_N.format(1)}\s+(?:new\s+)?(?P<g>google\s+)?slides{_IN.format('in1')}\s+(?:about|on|for|explaining|showing)\s+(?P<topic>\S.*)", re.I)
_TAIL = re.compile(rf"[\s,]+(?:(?:with|of|in|and\s+make\s+it)\s+{_N.format(3)}\s+slides(?:\s+long)?|(?:in|on|with|using)\s+(?:my\s+|the\s+)?(?P<in3>google\s+slides|power\s?point|microsoft\s+powerpoint))$", re.I)
_ONE = re.compile(r"(?:add|make|create|insert|write|put\s+in|do|give\s+me)\s+(?:me\s+)?(?:a|another|one\s+more|one)\s+(?:(?:new|more|extra|last|final)\s+)?slide\s+(?:(?:that\s+is\s+)?(?:all\s+)?about|on|for|explaining|showing)\s+(?P<topic>\S.*)", re.I)


@dataclass(frozen=True)
class Show:
    topic: str
    count: int = USUAL
    google: bool = False
    one: bool = False  # one more slide for the show that is open


def asks(task: str) -> Show | None:
    said = restraint.bare(task).rstrip(" .!?")
    if not said.isascii():
        return None
    if m := _ONE.fullmatch(said):
        return Show(m["topic"], 1, one=True)
    m = _ASKS.fullmatch(said) or _SO_MANY.fullmatch(said)
    if m is None:
        return None
    got, topic = m.groupdict(), m["topic"] or ""
    count, where = got.get("n1") or got.get("n2"), got.get("in1") or got.get("in2") or got.get("g") or ""
    while end := _TAIL.search(topic):
        topic, count, where = topic[: end.start()], end["n3"] or count, end["in3"] or where
    many = USUAL if not count else int(count) if count.isdigit() else _NUMBERS[count.lower()]
    return Show(topic.strip(" ,"), min(max(many, 1), MOST), "google" in where.lower())


_FIRST = re.compile(r"(?:open|start|launch|go\s+to)(?:\s+up)?\s+(?:my\s+|the\s+)?(?:microsoft\s+|google\s+)?(?:power\s?point|slides)(?:\s*,\s*|\s+)(?:(?:and|then)\s+)*(?=\S)", re.I)
_AFTER = re.compile(r"\s*,?\s+(?:and\s+)?(?:then\s+|after\s+that\s+|when\s+(?:you're|it's)\s+done\s+)?(?=(?:save|start|play|present|show|open|close|email|send|add\s+(?:a|another|one)|go\s+to|print|share)\b)", re.I)


def cut(said: str) -> list[str] | None:
    """The show, and what is asked for before and after it: "about dogs and
    then save it as dogs". None when no show is asked for."""
    said = said.strip().rstrip(" .!?")
    first = m[0].strip(" ,") if (m := _FIRST.match(said)) else ""
    rest = said[m.end() :] if m else said
    if (show := asks(rest)) is None:
        return None
    first = re.sub(r"(?i)[\s,]+(?:and|then)$", "", re.sub(r"(?i)[\s,]+(?:and|then)$", "", first))
    for end in _AFTER.finditer(rest):
        if "," in end[0] or re.search(r"(?i)\b(?:and|then)\b", end[0]):
            if show.topic and asks(rest[: end.start()]):
                return [*([first] if first else []), rest[: end.start()], rest[end.end() :]]
    return [*([first] if first else []), rest]


def in_one(app: str, title: str) -> str:
    """The slide program in front: "powerpoint", "google" or ""."""
    if (app or "").lower().removesuffix(".exe") == "powerpnt":
        return "powerpoint"
    return "google" if re.search(r" - Google Slides\b", title or "") else ""


# --- what the model writes
_PLAN = (
    "You plan slide shows. Write one line that starts with Title:, one that starts with Subtitle: (at most ten words), and then one line that starts with Slide: "
    "for each of the other slides, with its title of two to six words. Nothing else."
)
_POINTS = "You write the points of one slide. Write exactly three points, one on each line, four to twelve words each. No numbers, no marks, nothing else. Only true facts; leave out what you are not sure of."
_BEES = ("The Busy World of Bees", "How Honey Is Made")


def plan(show: Show) -> list[tuple[str, str]]:
    asked = "{}\nOther slides: {}"
    return [
        ("system", _PLAN), ("user", asked.format("bees", 4)),
        ("assistant", "Title: The Busy World of Bees\nSubtitle: Small insects with a very big job\nSlide: Life in the Hive\nSlide: How Honey Is Made\nSlide: Why Flowers Need Bees\nSlide: How We Can Help Them"),
        ("user", asked.format("the moon", 2)), ("assistant", "Title: The Moon\nSubtitle: Our nearest neighbor in space\nSlide: How the Moon Was Made\nSlide: People on the Moon"),
        ("user", asked.format(show.topic, show.count - 1)),
    ]  # fmt: skip


def planned(reply: str, show: Show) -> list[str]:
    """Title, subtitle, and the titles of the other slides."""
    got: dict[str, list[str]] = {"title": [], "subtitle": [], "slide": []}
    for row in _rows(reply):
        if m := re.match(r"(title|subtitle|slide)(?:\s*\d+)?\s*:\s*(\S.*)", row, re.I):
            got[m[1].lower()].append(m[2])
    title = got["title"][0] if got["title"] else show.topic[:1].upper() + show.topic[1:]
    return [title, *(got["subtitle"][:1] or [""]), *got["slide"][: show.count - 1]]


def points(show: Show, of: str, title: str) -> list[tuple[str, str]]:
    shot = "Bees drink sweet nectar from flowers\nIn the hive they pass it from mouth to mouth\nThey fan it with their wings until it is thick"
    about = f"{of} ({show.topic})" if of and of.lower() != show.topic.lower() else show.topic
    return [("system", _POINTS), ("user", f"The show: {_BEES[0]}\nThe slide: {_BEES[1]}"), ("assistant", shot), ("user", f"The show: {about}\nThe slide: {title}")]


def _rows(reply: str) -> list[str]:
    rows = [re.sub(r"^\s*(?:[-*#\u2022]+|\d+[.)])\s*", "", row).strip().strip("*") for row in reply.strip().splitlines()]
    return [row[:160] for row in rows if row]


def body(reply: str) -> str:
    return "\n".join(_rows(reply)[:5])


# --- the keys
def _done(what: str) -> str:
    return f"done {quote(what)}"


def write(where: str, title: str, text: str, first: bool) -> list[str]:
    """The lines for one slide. In PowerPoint ctrl+enter goes to the next box
    of the slide; in Google Slides tab takes the next one, return writes in it."""
    if where == "google":
        box = lambda words: ["press tab", "press return", f"type {quote(words)}", "press escape"]  # noqa: E731
        return [*([] if first else ["press ctrl+m"]), "press ctrl+alt+shift+c", *box(title), *(box(text) if text else []), "press escape"]
    return [*([] if first else ["press ctrl+m"]), "press ctrl+return", f"type {quote(title)}", *(["press ctrl+return", f"type {quote(text)}"] if text else [])]


_NEW = re.compile(r"(?:(?:add|make|create|insert|start|open|give\s+me|put\s+in)\s+)?(?:me\s+)?(?:a|an|another|one\s+more|the\s+next)?\s*(?:new|blank|empty|extra|more)?\s*slide", re.I)
_BLANK = re.compile(r"(?:(?:make|create|start|open|begin|click|pick|choose|use)\s+)?(?:on\s+)?(?:a|an|the)?\s*(?:new|blank|empty)(?:\s+(?:new|blank|empty))?\s+(?:presentation|slide\s?show|power\s?point|one|file|deck)", re.I)
_TITLE = re.compile(
    r"(?:type|write|put|enter|make|set|use)\s+(?P<a>\S.*?)\s+(?:as|in|for|into|on|at)\s+(?:(?:the|its)\s+)?(?:title|heading|headline)(?:\s+(?:box|place))?"
    r"|(?:(?:make|set|change)\s+)?(?:the\s+)?(?:title|heading|headline)(?:\s+(?:is|to|should\s+be|be|says?))+\s+(?P<b>\S.*)|(?:title|name|call)\s+(?:it|this(?:\s+slide)?|the\s+slide)\s+(?P<c>\S.*)|(?:give|add)\s+(?:it\s+)?(?:the|a)\s+title\s+(?P<d>\S.*)", re.I
)
_TEXT = re.compile(
    r"(?:type|write|put|enter|add)\s+(?P<a>\S.*?)\s+(?:as|in|for|into|on|under|below|beneath)\s+(?:(?:the|its|that)\s+)?(?:subtitle|body|text(?:\s+box)?|content|points?|bullets?(?:\s+points?)?|title|it)|(?:type|write|put|enter|add)\s+(?P<b>\S.*?)\s+(?:underneath|below|under\s+it)"
    r"|(?:(?:the|a)\s+)?(?:subtitle)\s+(?:is|should\s+be|says?)\s+(?P<c>\S.*)|(?:add|write)\s+(?:the\s+|a\s+)?(?:bullet\s+)?points?\s+(?P<d>\S.*)", re.I
)
_PRESENT = re.compile(r"(?:start|begin|play|present|show|run|view)(?:\s+(?:me|it|this|the|my))*(?:\s+(?:slide\s?show|presentation|slides|show|deck|power\s?point))?(?:\s+(?:from\s+the\s+(?:start|beginning)|full\s*screen))?", re.I)
_MOVES = (
    (r"(?:go\s+to\s+(?:the\s+)?|show\s+(?:me\s+)?(?:the\s+)?)?next(?:\s+(?:slide|one))?", "pagedown"), (r"(?:go\s+(?:back\s+)?(?:to\s+(?:the\s+)?)?|show\s+(?:me\s+)?(?:the\s+)?)?(?:previous|last|back|before)(?:\s+(?:a\s+)?(?:slide|one))?", "pageup"),
    (r"(?:end|stop|exit|leave|close|quit|get\s+out\s+of)\s+(?:the\s+|this\s+|my\s+)?(?:slide\s?show|presentation|show|presenting)", "escape"),
)  # fmt: skip


def lines(task: str, where: str, title: str, rows: list) -> str:
    """One thing on a slide, by the keyboard. "" for what is not known here."""
    said = restraint.bare(task).rstrip(" .!?")
    start = start_button(rows) if where == "powerpoint" else None
    if start and (_BLANK.fullmatch(said) or _NEW.fullmatch(said) or _TITLE.fullmatch(said)):
        return f'click {start[2]} {start[3]} "{restraint.short(start[1])}"\n' + ("look" if _TITLE.fullmatch(said) else _done("Here is a new one."))
    if _NEW.fullmatch(said) and re.search(r"(?i)\b(?:new|add|make|create|insert|another|more|extra|blank)\b", said):
        return "press ctrl+m\n" + _done("Here is a new slide.")
    if m := _TITLE.fullmatch(said):
        words = next(filter(None, m.groups())).strip("\"'")
        words = words[:1].upper() + words[1:]
        first = ["press escape", "press escape"]
        return "\n".join([*first, *write(where, words, "", True), _done("The title is there.")])
    if (m := _TEXT.fullmatch(said)) and where == "powerpoint" and not re.match(r"(?i)(?:\w+\s+)?(?:a|an|the|my|some)\s+(?:\w+\s+){0,2}(?:picture|photo|image|chart|graph|table|video|shape|arrow|circle|text\s+box|animation|transition)\b", said):
        words = next(filter(None, m.groups())).strip("\"'")
        return "\n".join(["press ctrl+return", f"type {quote(words[:1].upper() + words[1:])}", _done("It is there.")])
    if _PRESENT.fullmatch(said) and re.search(r"(?i)\b(?:slide\s?show|presentation|slides|show|deck|power\s?point|present|it)\b", said):
        return f"press {'ctrl+f5' if where == 'google' else 'f5'}\n" + _done("Here it goes.")
    for pattern, key in _MOVES:
        if re.fullmatch(pattern, said, re.I):
            return f"press {key}\n" + _done("Done.")
    return ""


def start_button(rows: list):
    """PowerPoint's own first page: Blank Presentation."""
    return next((r for r in rows if r[0] not in ("window", "text") and re.match(r"(?i)blank presentation\b", r[1])), None)


_WAITS = re.compile(r"(?:accept(?: and .*)?|i accept|start (?:free )?trial|start trial|try (?:it )?(?:for )?free|activate.*|sign in to (?:get started|activate|office|microsoft).*|sign in or create.*|buy (?:now|microsoft 365)|decline)", re.I)


def wants_the_user(rows: list) -> bool:
    """A licence or a sign-in stands before it: that is the user's to answer."""
    return start_button(rows) is None and any(r[0] in ("button", "link") and _WAITS.fullmatch(r[1].strip()) for r in rows)
