"""Which button is meant when several could be.

"Click the copy button" where every answer, row and code block has a Copy of
its own: taking one of them is a guess, and a wrong press is worse than a
question. So a place or a number in the request ("next to Carla", "the second
one") decides; without one the buttons get numbers and the user says which.
What is called "Copy code" is not "Copy" while a "Copy" is there.
"""

from __future__ import annotations

import re

from . import restraint
from .restraint import Shown, plain

_KIND = r"(?:button|link|tab|icon|menu|option|check\s?box|box|symbol|sign)"
_CLICK = re.compile(r"(?:click|press|tap|hit|push|select|choose)(?:\s+on)?\s+(?:the\s+|my\s+|that\s+|this\s+)?(?P<what>\S.*)", re.I)
_PLACE = {"top": 0, "topmost": 0, "upper": 0, "bottom": -1, "lowest": -1, "lower": -1, "last": -1}
_NUMBER = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)} | {"to": 2, "too": 2, "for": 4}
_WHICH = rf"(?:{'|'.join([*restraint._NTH, *_PLACE])}|left|right|middle)"
_FIRST = re.compile(rf"(?:very\s+)?(?P<n>{_WHICH})(?:\s+|-)(?:hand\s+)?(?P<rest>\S.*)", re.I)
_BY = re.compile(
    rf"(?P<name>\S.*?)(?:\s+{_KIND}s?)?\s+(?:right\s+)?(?:next\s+to|beside|near|by|for|of|on|in|under|underneath|below|above|over|from|with|at)\s+(?:the\s+|my\s+)?(?P<where>\S.*)", re.I
)
_ONE = re.compile(rf"(?:very\s+)?(?P<n>{_WHICH}|(?:number\s+)?(?:\d{{1,2}}|{'|'.join(_NUMBER)}))(?:\s+(?:one|row|line|answer|message|code|block|result|item|{_KIND}))?(?:\s+(?:please|on\s+the\s+\w+))*", re.I)
_SHORTCUT = r"(?: (?:ctrl|control|alt|shift|cmd|win)\b.*)?"


# "Edit Ben Cole", where every line has an Edit of its own.
_DOES = re.compile(r"(?P<name>edit|delete|remove|copy|share|download|rename|approve|reject|accept|decline|view|preview|install|update|follow|add|book|reserve|order|select|expand)\s+(?:the\s+|my\s+)?(?P<where>\S.*)", re.I)


def _name(text: str) -> str:
    return plain(re.sub(rf"(?i)\s+{_KIND}$", "", text.strip()))


def _in_the_page(rows: list[Shown]) -> list[Shown]:
    """Without the browser's own buttons and tabs."""
    bar = next((r for r in rows if restraint._BAR.search(r[1]) and r[0] in ("field", "combobox")), None)
    return [r for r in rows if r[3] > bar[3] + 20] if bar is not None else rows


def _called(name: str, rows: list[Shown]) -> list[Shown]:
    """The buttons with exactly this name, in the order they are read."""
    if not name:
        return []
    look = restraint._BY_LOOK.fullmatch(name)
    names = next((n for look_, n in restraint._ICONS if re.fullmatch(look_, look[1], re.I)), None) if look else None
    is_it = re.compile(rf"(?:{re.escape(name)}{'|' + names if names else ''}){_SHORTCUT}")
    here = [r for r in rows if r[0] in restraint._PRESSABLE and is_it.fullmatch(plain(r[1]))]
    here = [r for r in here if r in _in_the_page(rows)] or here
    out: list[Shown] = []
    for r in sorted(here, key=lambda r: (r[3], r[2])):
        if not any(abs(r[2] - o[2]) <= 14 and abs(r[3] - o[3]) <= 14 for o in out):
            out.append(r)
    out.sort(key=lambda r: (round(r[3] / 14), r[2]))
    return out


def _nth(word: str, them: list) -> tuple | None:
    word = " ".join(word.lower().split()).removeprefix("number ")
    if word == "left":
        return min(them, key=lambda r: r[2])
    if word == "right":
        return max(them, key=lambda r: r[2])
    if word == "middle":
        return them[len(them) // 2] if len(them) % 2 else None
    i = _PLACE.get(word)
    if i is None:
        i = restraint._NTH.get(word)
    if i is None:
        i = (int(word) if word.isdigit() else _NUMBER.get(word, 0)) - 1
        if i < 0:
            return None
    return them[i] if -len(them) <= i < len(them) else None


def said_which(said: str, them: list) -> tuple | None:
    """"The second one", "number three", to buttons with numbers on them."""
    said = re.sub(r"(?i)^(?:(?:click|press|tap|open|take|choose|pick|i\s+(?:want|mean|meant)|it'?s)\s+)?(?:on\s+)?(?:the\s+)?", "", restraint.bare(said).rstrip(" .!?"))
    m = _ONE.fullmatch(said)
    return _nth(m["n"], them) if m else None


def _beside(where: str, them: list[Shown], rows: list[Shown]) -> Shown | None:
    want = restraint.words(where)
    marks = [r for r in rows if want and want <= restraint.words(r[1]) and r not in them] if want else []
    if not marks:
        return None
    best = sorted((min(4 * abs(r[3] - m[3]) + abs(r[2] - m[2]) for m in marks), i) for i, r in enumerate(them))
    return them[best[0][1]] if len(best) < 2 or best[1][0] > 1.3 * best[0][0] + 10 else None


def asked(task: str, rows: list[Shown]) -> tuple[Shown | None, list[Shown]]:
    """For "click the (first) X button (next to Y)": the one that is meant, or
    None, and every button of that name."""
    said = restraint.bare(task).rstrip(" .!?")
    m = _CLICK.fullmatch(said)
    if m is None and said.isascii() and len(said.split()) <= 14 and (m := _DOES.fullmatch(said)):
        them = _called(plain(m["name"]), rows)
        return (_beside(m["where"], them, rows), them) if len(them) > 1 else (None, [])
    if m is None or not m["what"].isascii() or len(m["what"].split()) > 14:
        return None, []
    what = m["what"]
    if them := _called(_name(what), rows):
        return (them[0] if len(them) == 1 else None), them
    if (n := _FIRST.fullmatch(what)) and (them := _called(_name(n["rest"]), rows)):
        return _nth(n["n"], them), them
    if n := _BY.fullmatch(what):
        for cut in _cuts(n):
            if them := _called(_name(cut[0]), rows):
                where = _ONE.fullmatch(cut[1])
                return (_nth(where["n"], them) if where else None) or _beside(cut[1], them, rows), them
    return None, []


def _cuts(m: re.Match):
    """"Sign in with Google in the menu": the name may have such a word in it."""
    yield m["name"], m["where"]
    if n := _BY.fullmatch(m["where"]):
        whole = m.string
        at = whole.lower().rfind(n["where"].lower())
        yield whole[: m.start("where") + len(n["name"])], whole[at:]


_ROUND_ABOUT = re.compile(r"\b(?:who\w*|that|which|because|cause|so|where|when|if|thing\w*|made|guy|person|he|she|they|his|her|their|it|its|one|round|picture|and|or|not|don'?t|no|then|again)\b", re.I)


def plain_click(task: str) -> bool:
    """"Click the change button for the payment": as plain as it gets, so the
    model is not asked first what it comes down to."""
    said = restraint.bare(task).rstrip(" .!?")
    m = _CLICK.fullmatch(said)
    return m is not None and said.isascii() and len(said.split()) <= 10 and not re.search(r"[,.;:!?]", said) and _ROUND_ABOUT.search(m["what"]) is None


def place(task: str) -> str:
    """What they said the button belongs to: "Ben Cole"."""
    said = restraint.bare(task).rstrip(" .!?")
    m = _DOES.fullmatch(said) or (c := _CLICK.fullmatch(said)) and _BY.fullmatch(c["what"])
    return m["where"] if m else ""


def seeks(task: str) -> str:
    """What to look for in the picture: "undo", "trash can"; "" when the
    request is not to click one named thing."""
    m = _CLICK.fullmatch(restraint.bare(task).rstrip(" .!?"))
    if m is None or not m["what"].isascii() or not restraint.one_step(task):
        return ""
    what = re.sub(rf"(?i)\s+{_KIND}$", "", m["what"])
    return what if len(what.split()) <= 5 and plain(what) not in ("it", "this", "that", "there", "here", "enter", "return", "space", "escape", "tab") else ""
