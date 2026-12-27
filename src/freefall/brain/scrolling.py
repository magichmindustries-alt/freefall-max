"""Scrolling that goes on: "scroll down slowly", "keep going down the page",
"scroll down a page slowly", "scroll through the whole page", "scroll until you
see the comments". One scroll and a full stop is not what any of these ask for.

People put the words in any order, so the request is not matched whole: what is
known is taken out of it piece by piece, and when nothing is left it was a
request to scroll. "Scroll down" and "scroll down two pages" are over at once
(instant.py) and are not for here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import restraint

LINES = "scrolling on"  # what `direct` answers; the lines come as the page moves
SLOW, READING, FAST = 130, 240, 420  # pixels of the picture in a second

_N = {"a": 1.0, "one": 1.0, "another": 1.0, "two": 2.0, "a couple of": 2.0, "three": 3.0, "a few": 3.0, "four": 4.0, "five": 5.0, "six": 6.0, "seven": 7.0, "eight": 8.0, "nine": 9.0, "ten": 10.0}
_PAGE = r"(?:page|article|document|screen|list|web\s*site|site|web\s*page|pdf|file|window|feed|story|text|post|thread|chat|results|thing)"
_GO = r"(?:scroll(?:ing)?|(?:go(?:ing)?|mov(?:e|ing)|slid(?:e|ing)|roll(?:ing)?|work(?:ing)?\s+your\s+way))"

_STOP = re.compile(r"[\s,]*(?:(?:and\s+)?(?:don'?t|do\s+not|never)\s+stop\s+)?(?:until|till|til|unless)\s+(?:i|we)\s+(?:say|tell\s+you|ask\s+you)(?:\s+to)?(?:\s+(?:to\s+)?stop|\s+(?:so|otherwise|when))$|[\s,]*(?:and\s+)?(?:don'?t|do\s+not)\s+stop$")
_AT_THING = re.compile(
    r"[\s,]*(?:until|till|til)\s+(?:(?:you|we|i)\s+(?:can\s+|could\s+)?(?:see|find|spot|get\s+to|reach|come\s+(?:to|across)|hit|are\s+at|have|arrive\s+at)\s+(?P<a>\S.*)"
    r"|(?P<b>\S.*?)\s+(?:shows?(?:\s+up)?|comes?(?:\s+(?:up|into\s+view|along))?|appears?|(?:is|are)\s+(?:there|visible|on\s+(?:the\s+|my\s+)?screen|in\s+view))|(?P<c>(?:the|a|an)\s+\S.*))$"
)
_TO_READ = re.compile(r"[\s,]*(?:so|while|as|for\s+me)\s+(?:that\s+)?(?:i|we|you)(?:'m|'re)?\s*(?:can\s+|could\s+|am\s+|are\s+)?(?:to\s+)?(?:read(?:ing)?|follow(?:ing)?|keep\s+up|look(?:ing)?|go)\b.*$|\s+(?:for\s+me\s+)?to\s+(?:read|follow)(?:\s+(?:it|along|this))*$")
_END = re.compile(r"(?:the\s+)?(?:very\s+)?(?P<w>end|bottom|top|start|beginning)(?:\s+of\s+.*)?")

_SLOWLY = re.compile(
    r"\b(?:(?:nice|real|really|very|super|so|quite)\s+(?:and\s+)?)*(?:slow(?:ly|er)?|gently|calmly|smoothly|gradually|steadily)\b"
    r"|\ba\s+(?:(?:little|tiny|small|wee)\s+)?(?:bit|little|line|few\s+lines|piece)\s+(?:at\s+a\s+time|by\s+(?:bit|little|piece))\b|\b(?:little\s+by\s+little|bit\s+by\s+bit|line\s+by\s+line)\b"
    r"|\bat\s+(?:a\s+|my\s+)?(?:(?:nice|normal|slow|good|easy|steady)\s+)*(?:reading\s+)?(?:speed|pace)\b"
)
_FASTER = re.compile(r"\b(?:(?:real|really|very|super|so)\s+)*(?:fast(?:er)?|quick(?:ly|er)?|speedily)\b")
_ON = re.compile(r"\b(?:just\s+)?(?:keep(?:\s+on)?|carry\s+on|continue|go\s+on|start|begin)\b(?=\s+(?:to\s+)?(?:\w+\s+)?(?:scroll|go|mov|roll|slid))|\b(?:by\s+itself|by\s+yourself|on\s+its\s+own|on\s+your\s+own|automatically|continuously|non\W?stop|without\s+stopping|forever)\b|\bauto\W?(?=scroll)")
_WHOLE = re.compile(rf"\b(?:(?:through|over|down|across|along)\s+)?(?:all\s+of\s+)?(?:the\s+|this\s+)?(?:whole|entire|full)\s+(?:{_PAGE}|way(?:\s+(?:through|down|up))?)(?:\s+(?:through|down))?\b|\b(?:(?:through|over|down)\s+)?all\s+(?:of\s+)?(?:the|this|it)(?:\s+{_PAGE})?\b|\ball\s+the\s+way(?:\s+through)?\b|\bfrom\s+(?:the\s+)?(?:top|start|beginning)\s+to\s+(?:the\s+)?(?:bottom|end|finish)\b")
_TO_END = re.compile(rf"\bto\s+the\s+(?:very\s+)?(?P<w>end|bottom|top|start|beginning)(?:\s+of\s+(?:the|this|it)(?:\s+{_PAGE})?)?\b")
_PAGES = re.compile(rf"\b(?:by\s+|for\s+)?(?:(?P<half>(?:a\s+)?half\s+(?:of\s+)?(?:an?\s+)?)|(?P<n>\d{{1,2}}|{'|'.join(sorted(_N, key=len, reverse=True))})\s+)(?:(?:full|whole|more|single)\s+)?(?:pages?|screens?|screenfuls?)(?P<each>\s+at\s+a\s+time)?(?:\s+(?=down|up|slow|gently|$))?")
_THIS = re.compile(rf"\b(?:(?:through|on|of|in|over|along)\s+)?(?:the|this|my|that|a)\s+(?:(?:web|current|open)\s+)?{_PAGE}\b")
_WAY = re.compile(r"\b(?P<up>up(?:wards?)?)\b|\bdown(?:wards?)?\b")
_REST = re.compile(r"\b(?:and|then|just|please|for|me|can|could|would|you|it|with|now|again|further|more|along|a|bit|little|the|to|kindly|ok|okay|through|do|that|right|freefall)\b|[\s,.;!?]+")


@dataclass(frozen=True)
class Scroll:
    down: bool = True
    speed: int = READING
    pages: float = 0.0  # 0: until something else ends it
    end: bool = False  # to the end of the page, and that was all
    thing: str = ""  # until this is in view
    on: bool = False  # until they say stop

    @property
    def way(self) -> int:
        return 1 if self.down else -1


def parse(task: str) -> Scroll | None:
    said = restraint.bare(task or "").rstrip(" .!?")
    if not said.isascii() or len(said) > 160:
        return None
    text = re.sub(r"\bscroll\s*(down|up)\b", r"scroll \1", " ".join(said.split()), flags=re.I)
    if not re.search(rf"(?i)\b(?:auto\W?)?{_GO}\b", text):
        return None
    thing, on, end, low = "", False, False, text.lower()
    if m := _STOP.search(low):
        on, text, low = True, text[: m.start()], low[: m.start()]
    elif m := _AT_THING.search(low):
        name = next(text[slice(*m.span(k))] for k in "abc" if m[k]).strip(" ,")
        text, low = text[: m.start()], low[: m.start()]
        if e := _END.fullmatch(name.lower()):
            end = True
            low += " up" if e["w"] in ("top", "start", "beginning") and " up" not in low else ""
        else:
            thing = name
    slowly = False
    if m := _TO_READ.search(low):
        slowly, low = True, low[: m.start()]
    if not re.match(rf"(?:(?:just|slowly|gently|now|please|very|nice|and|really|slow|quickly)[\s,]+)*(?:keep|carry|continue|go\s+on|start|begin|auto\W?scroll\w*|{_GO})\b", low):
        return None  # "how do I scroll slowly"
    named = bool(_THIS.search(low) or _WHOLE.search(low) or "page" in low or "screen" in low)
    left = low
    took = {}
    for key, pattern in (("whole", _WHOLE), ("to", _TO_END), ("pages", _PAGES), ("on", _ON), ("slow", _SLOWLY), ("fast", _FASTER), ("this", _THIS), ("way", _WAY)):
        took[key] = pattern.search(left)
        left = pattern.sub(" ", left)
    scrolls = re.search(r"\bscroll", left) is not None
    left = _REST.sub(" ", re.sub(rf"\b(?:auto\W?)?{_GO}\b", " ", left, count=1)).strip()
    if left or not scrolls and not (took["way"] and (named or took["on"] or slowly or took["slow"])) and not (took["whole"] and named):
        return None  # "go down the stairs slowly", "keep going"
    slowly = slowly or took["slow"] is not None
    pages = 0.0
    if m := took["pages"]:
        pages = 0.5 if m["half"] else _N.get(m["n"]) or float(m["n"])
        if m["each"]:
            on, slowly, pages = True, slowly, 0.0
    end = end or took["whole"] is not None
    if m := took["to"]:
        if not (slowly or took["on"] or end):
            return None  # there at once
        end = True
    on = on or not (end or thing or pages) and bool(took["on"] or slowly or took["fast"])
    if not (on or end or thing or pages and slowly):
        return None
    if took["whole"] and not (slowly or took["on"] or thing) and re.search(r"\ball\s+the\s+way\b", low):
        return None  # "scroll all the way down": the end, at once
    up = took["way"] is not None and took["way"]["up"] is not None or bool(took["to"] and took["to"]["w"] in ("top", "start", "beginning"))
    speed = SLOW if slowly else FAST if took["fast"] or end else READING
    return Scroll(not up, speed, pages, end, thing, on)


def goes_on(said: str, last: tuple | None) -> Scroll | None:
    """"Keep going", a moment after a scroll."""
    if last and last[2] and re.fullmatch(r"(?i)(?:just\s+)?(?:keep\s+(?:going|scrolling|on)|carry\s+on|go\s+on|continue|don'?t\s+stop)(?:\s+(?:please|like\s+that))*", restraint.bare(said).rstrip(" .!?")):
        return Scroll(last[2] > 0, READING, on=True)
    return None
