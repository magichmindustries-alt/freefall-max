"""3D models: "make a 3D model of a red house and a tree", and then "make it
taller", "add a dog", "download it". OpenSCAD's own web page draws them. The
whole model stands in the address, so one line of typing makes it. The things
come from shapes.py: a small model makes nonsense of its own ones."""

from __future__ import annotations

import base64
import gzip
import json
import re
from dataclasses import dataclass, replace

from . import restraint, shapes

SITE = "https://openscad.ochafik.com/"
LOADS_S = 20.0  # its page may still be coming, under another title
TITLE = re.compile(r"\bOpenSCAD Playground\b", re.I)
COLORS = {
    "red": "red", "green": "green", "blue": "royalblue", "yellow": "yellow", "orange": "orange", "purple": "purple", "violet": "violet", "pink": "hotpink", "black": "#222222", "white": "white", "gray": "gray", "grey": "gray",
    "brown": "sienna", "gold": "gold", "golden": "gold", "silver": "silver", "navy": "navy", "turquoise": "turquoise", "teal": "teal", "beige": "beige", "tan": "tan", "light blue": "lightblue", "dark blue": "navy", "dark green": "darkgreen",
    "light green": "lightgreen", "dark red": "darkred", "maroon": "maroon", "cyan": "cyan", "magenta": "magenta", "lime": "lime", "sky blue": "skyblue", "wooden": "sienna",
}  # fmt: skip
_C = "|".join(sorted(COLORS, key=len, reverse=True))
_UNIT = {"mm": 1, "millimeter": 1, "millimetre": 1, "cm": 10, "centimeter": 10, "centimetre": 10, "inch": 25.4, "inche": 25.4, "in": 25.4, "meter": 1000, "metre": 1000}
_U = r"(?:mm|cm|millimet(?:er|re)s?|centimet(?:er|re)s?|inch(?:es)?|met(?:er|re)s?)"
_COUNT = {"a": 1, "an": 1, "one": 1, "another": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "the": 1, "some": 3, "": 1, "my": 1, "a couple of": 2, "a few": 3}
_DO = r"(?:make|create|build|design|draw|generate|model|do|give|show|sculpt|print)\s+(?:me\s+|us\s+)?"
_KIND = r"(?:3\s?-?\s?d|three[\s-]*d(?:imensional)?)"
_ASKS = (
    re.compile(rf"{_DO}(?:a\s+|an\s+|the\s+|some\s+)?(?:(?:new|simple|nice|cool|little|small|big)\s+)*{_KIND}\s+(?:(?:printed\s+|printable\s+)?(?:models?|shapes?|objects?|designs?|drawings?|prints?|versions?|pictures?|things?|scenes?))\s+(?:of|with|from|showing)\s+(?P<what>\S.*)", re.I),
    re.compile(rf"{_DO}(?P<what>\S.*?)\s+(?:in|as\s+a|to)\s+{_KIND}(?:\s+(?:model|shape|print|object))?", re.I),
    re.compile(rf"(?:{_KIND}[\s-]+(?:print|model|draw|design)\s+(?:me\s+)?)(?P<what>\S.*)", re.I),
    re.compile(rf"{_DO}(?P<what>(?:a\s+|an\s+|the\s+|some\s+|\w+\s+)?(?:(?:\w+)\s+)?{_KIND}\s+\S.*)", re.I),
    re.compile(rf"(?:{_DO})?(?P<what>\S.*?)\s+(?:for\s+(?:me\s+to|my)|to)\s+{_KIND}[\s-]+print(?:er)?", re.I),
)
_BARE = re.compile(rf"{_DO}(?:a\s+|an\s+|some\s+)?(?:new\s+)?{_KIND}\s+(?:models?|shapes?|objects?|designs?|things?|prints?|drawings?)", re.I)


@dataclass(frozen=True)
class Thing:
    name: str
    color: str = ""
    by: tuple[float, float, float] = (1.0, 1.0, 1.0)  # how much wider, deeper, higher


def asks(task: str) -> str | None:
    """What they want made in 3D, in their words; "" when they do not say
    what, None when it is about something else."""
    said = restraint.bare(task).rstrip(" .!?")
    if not said.isascii() or not re.search(_KIND, said, re.I):
        return None
    if _BARE.fullmatch(said):
        return ""
    for pattern in _ASKS:
        if m := pattern.fullmatch(said):
            return re.sub(rf"\b{_KIND}\s+", "", m["what"], flags=re.I).strip()
    return None


def in_front(title: str) -> bool:
    return TITLE.search(title or "") is not None


_SIZES = re.compile(rf"\s*,?\s*\b(?:(?:that\s+is|that's|about|which\s+is|with\s+a\s+size\s+of)\s+)*(?P<a>\d+(?:\.\d+)?)\s*(?P<ua>{_U})?\s*(?:by|x|times)\s*(?P<b>\d+(?:\.\d+)?)\s*(?P<ub>{_U})?(?:\s*(?:by|x|times)\s*(?P<c>\d+(?:\.\d+)?)\s*(?P<uc>{_U})?)?", re.I)
_ONE = re.compile(rf"\s*,?\s*\b(?:(?:that\s+is|that's|about|which\s+is)\s+)*(?P<n>\d+(?:\.\d+)?)\s*(?P<u>{_U})\s+(?P<way>tall|high|wide|long|deep|big|across|in\s+(?:height|width|length))", re.I)


def _mm(n: str, unit: str | None) -> float:
    unit = (unit or "mm").lower()
    return float(n) * _UNIT.get(unit, _UNIT.get(unit.rstrip("s"), 1))


def _parts(name: str) -> list[str]:
    return shapes.THINGS[name].split("|")


def size(name: str) -> tuple[float, float, float, float, float]:
    """Its width, depth and height, and where its middle is."""
    rows = [[float(v) for v in p.split()[2:]] for p in _parts(name)]
    x1, x2 = min(r[0] - r[3] / 2 for r in rows), max(r[0] + r[3] / 2 for r in rows)
    y1, y2 = min(r[1] - r[4] / 2 for r in rows), max(r[1] + r[4] / 2 for r in rows)
    return x2 - x1, y2 - y1, max(r[2] + r[5] for r in rows) - min(r[2] for r in rows), (x1 + x2) / 2, (y1 + y2) / 2


def sized(thing: Thing, words: str) -> Thing:
    """"40 by 20 by 10 millimeters", "8 centimeters tall"."""
    w, d, h, *_ = size(thing.name)
    if m := _SIZES.search(words):
        last = m["uc"] or m["ub"] or m["ua"]
        a, b = _mm(m["a"], m["ua"] or last), _mm(m["b"], m["ub"] or last)
        c = _mm(m["c"], last) if m["c"] else h * (a / w)
        return replace(thing, by=(a / w, b / d, c / h))
    if m := _ONE.search(words):
        way = m["way"].lower()
        n = _mm(m["n"], m["u"]) / (h if re.search("tall|high|height", way) else d if way == "deep" else max(w, d, h) if way == "big" else w)
        return replace(thing, by=(n, n, n))
    return thing


def things(what: str, called=None) -> tuple[list[Thing], list[str]]:
    """The things in "a red house, two trees and a dog", and the words for
    those that are not known here. `called`: other names, already looked up."""
    out, unknown = [], []
    rest = re.sub(r"(?i)\s+(?:next\s+to|beside|near|and\s+then|together\s+with|along\s+with|with|in\s+front\s+of|behind)\s+(?=(?:it|them|that)\b)(?:it|them|that)\b", "", what)
    for piece in re.split(r"(?i)\s*(?:,\s*and\s+|,|\band\b|\bnext\s+to\b|\bbeside\b|\bplus\b|\bwith\b|\bin\s+front\s+of\b)\s*", rest):
        piece = piece.strip(" .")
        if not piece:
            continue
        named, color = _SIZES.sub("", _ONE.sub("", piece)), ""
        if m := re.search(rf"(?i)\b(?:in\s+)?({_C})\b(?!\s+tree)", named):
            color, named = COLORS[m[1].lower()], named[: m.start()] + " " + named[m.end() :]
        m = re.match(rf"(?i)\s*(?P<n>{'|'.join(sorted(filter(None, _COUNT), key=len, reverse=True))}|\d+)?\b\s*(?P<name>.*)", named)
        name = " ".join(re.sub(r"(?i)\b(?:simple|nice|cool|cute|new|little|tiny|small|big|large|huge|model|shape|toy|colou?red|of|for|me|please|that\s+is|which\s+is)\b", " ", m["name"]).split())
        n = int(m["n"]) if (m["n"] or "").isdigit() else _COUNT.get((m["n"] or "").lower(), 1)
        known = shapes.named(name) or (called or {}).get(name.lower(), "")
        if not known:
            unknown.append(name)
            continue
        big = 1.8 if re.search(r"(?i)\b(?:big|large|huge)\b", piece) else 0.5 if re.search(r"(?i)\b(?:small|tiny|little)\b", piece) else 1.0
        one = sized(Thing(known, color, (big,) * 3), piece)
        out += [one] * min(max(n, 1), 8)
    return out[:20], unknown


def closest(name: str) -> list[tuple[str, str]]:
    """The question which of the known things a word means."""
    system = "Which word of the list means the same thing as the word asked about, or is another name for it? Reply with that word of the list only, or none. A thing that only looks alike or belongs to it is none.\nList: "
    shots = (("automobile", "car"), ("elephant", "none"), ("skyscraper", "tower"), ("guitar", "none"), ("doggy", "dog"))
    return [("system", system + ", ".join(shapes.THINGS)), *(x for a, b in shots for x in (("user", a), ("assistant", b))), ("user", name)]


def code(scene: list[Thing]) -> str:
    """The scene in OpenSCAD's language, everything side by side."""
    out, at = "", 0.0
    for t in scene:
        w, _, _, mx, my = size(t.name)
        wide = w * t.by[0]
        inner = shapes.scad(_parts(t.name), t.color or shapes.USUAL.get(t.name, "gold"))
        out += f"translate([{at + wide / 2:.4g},0,0])scale([{t.by[0]:.4g},{t.by[1]:.4g},{t.by[2]:.4g}])translate([{-mx:g},{-my:g},0]){{{inner}}}\n"
        at += wide + 14
    return shapes.modules(out) + "\n" + out


def address(scene: list[Thing], n: int) -> str:
    """`n` differs each time: the page reads its address only when it loads."""
    state = {
        "params": {"activePath": "/model.scad", "sources": [{"path": "/model.scad", "content": code(scene)}], "features": []},
        "view": {"layout": {"mode": "multi", "editor": False, "viewer": True, "customizer": False}, "color": "#f9d72c"},
    }
    packed = gzip.compress(json.dumps(state, separators=(",", ":")).encode(), 9, mtime=0)
    return f"{SITE}?{n}#{base64.b64encode(packed).decode()}"


# --- changing what is there
_IT = r"(?:it|this|that|them|everything|the\s+(?:model|thing|whole\s+thing)|(?:the|my)\s+(?P<name>[\w ]+?))"
_ADD = re.compile(r"(?:(?:now|also|then)\s+)?(?:add|put|place|insert|make|draw|i\s+(?:also\s+)?want)\s+(?:in\s+|me\s+)?(?P<what>(?:a|an|another|one\s+more|two|three|four|five|some|\d)\s+\S.*?)(?:\s+(?:too|as\s+well|next\s+to\s+(?:it|them)|beside\s+(?:it|them)|there|to\s+(?:it|the\s+(?:model|scene))|on\s+the\s+side))*", re.I)
_PAINT = re.compile(rf"(?:make|paint|colou?r|turn|change)\s+{_IT}\s+(?:colou?r\s+)?(?:to\s+|into\s+)?(?:be\s+)?(?P<color>{_C})(?:\s+instead)?", re.I)
_AWAY = re.compile(rf"(?:remove|delete|take\s+away|get\s+rid\s+of|erase)\s+(?:(?P<last>the\s+last\s+(?:one|thing))|{_IT})", re.I)
_BY = re.compile(
    rf"make\s+{_IT}\s+(?:(?P<much>a\s+lot|much|way|a\s+(?:little|bit)|slightly|a\s+tiny\s+bit)\s+)?(?P<way>bigger|larger|smaller|taller|higher|shorter|lower|wider|broader|narrower|thinner|longer|deeper|thicker)"
    rf"|(?:make\s+)?{_IT.replace('name', 'name2')}\s+(?P<times>twice|two\s+times|three\s+times|half)\s+(?:as\s+)?(?:the\s+size|big|large|bigger|as\s+big)", re.I
)
_TO = re.compile(rf"make\s+{_IT}\s+(?P<size>(?:\d.*))", re.I)
_TURN = re.compile(r"(?:turn|spin|rotate|swing)\s+(?:it|this|that|the\s+(?:model|view|thing))(?:\s+(?:all\s+the\s+way\s+)?(?P<way>around|round|left|right|to\s+the\s+(?:left|right)|over|up|down))?|show\s+(?:me\s+)?(?:it\s+from\s+)?the\s+(?:other|back)(?:\s+side)?", re.I)
_SAVE = re.compile(r"(?:save|download|export|get)\s+(?:it|this|that|the\s+(?:model|file|s\s?t\s?l(?:\s+file)?))(?:\s+(?:as|for)\s+.*)?", re.I)


def changed(task: str, scene: list[Thing], called=None) -> tuple[list[Thing], list[str]] | None:
    """The scene after what they ask, with the words not known; None when it
    is no change of the scene."""
    said = restraint.bare(task).rstrip(" .!?")

    def those(name: str | None) -> list[int]:
        if not name:
            return list(range(len(scene)))
        known = shapes.named(name) or (called or {}).get(name.lower(), "")
        return [i for i, t in enumerate(scene) if t.name == known]

    if m := _PAINT.fullmatch(said):
        which = those(m["name"])
        return ([replace(t, color=COLORS[m["color"].lower()]) if i in which else t for i, t in enumerate(scene)], []) if which else None
    if m := _AWAY.fullmatch(said):
        which = [len(scene) - 1] if m["last"] else those(m["name"])
        return ([t for i, t in enumerate(scene) if i not in which], []) if which and len(which) < len(scene) else None
    if m := _BY.fullmatch(said):
        which = those(m["name"] or m["name2"])
        if m["times"]:
            f = {"twice": 2.0, "half": 0.5}.get(m["times"].lower(), 3.0 if "three" in m["times"].lower() else 2.0)
            by = (f, f, f)
        else:
            much, way = (m["much"] or "").lower(), m["way"].lower()
            f = 1.15 if re.search("little|bit|slightly", much) else 2.0 if much else 1.4
            f = 1 / f if way in ("smaller", "shorter", "lower", "narrower", "thinner") else f
            by = (f, f, f) if way in ("bigger", "larger", "smaller") else (1, 1, f) if way in ("taller", "higher", "shorter", "lower") else (1, f, 1) if way in ("deeper", "thicker") else (f, 1, 1)
        return ([replace(t, by=tuple(a * b for a, b in zip(t.by, by))) if i in which else t for i, t in enumerate(scene)], []) if which else None
    if (m := _TO.fullmatch(said)) and (_ONE.search(m["size"]) or _SIZES.search(m["size"])):
        which = those(m["name"])
        return ([sized(t, m["size"]) if i in which else t for i, t in enumerate(scene)], []) if which else None
    if m := _ADD.fullmatch(said):
        new, unknown = things(m["what"], called)
        return [*scene, *new][:20], unknown
    return None


def turns(task: str) -> str:
    """"Turn it around": which way the mouse drags the model."""
    m = _TURN.fullmatch(restraint.bare(task).rstrip(" .!?"))
    if m is None:
        return ""
    way = (m["way"] or "around").lower()
    return "left" if "left" in way else "right" if "right" in way else "up" if way in ("up", "over") else "down" if way == "down" else "around"


def saves(task: str) -> bool:
    return _SAVE.fullmatch(restraint.bare(task).rstrip(" .!?")) is not None


def a(name: str) -> str:
    return name if name.endswith("s") else f"{'an' if name[:1].lower() in 'aeiou' else 'a'} {name}"


def in_words(scene: list[Thing]) -> str:
    names = list(dict.fromkeys(t.name for t in scene))
    names = [a(n) if n != "stairs" else n for n in names]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
