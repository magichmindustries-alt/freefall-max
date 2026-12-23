"""Spoken commands for Minecraft and games with the same controls: keys and
mouse buttons are held down for a moment, as a game expects, and the view is
turned with the mouse. No model is asked, so they start at once."""

from __future__ import annotations

import re

_GAMES = ("minecraft.windows", "minecraft", "robloxplayerbeta")
STEP = 100  # mouse counts one "lookleft" turns: 15 degrees at Minecraft's default sensitivity
_WAIT = 10_000  # the longest one wait line
_KEEP = 60_000  # "keep walking": until they say stop, but never longer than this


def is_game(app: str | None, title: str | None = "") -> bool:
    app = (app or "").lower().removesuffix(".exe")
    return app in _GAMES or app in ("javaw", "java") and "minecraft" in (title or "").lower()


_NUMBERS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_NUMBERS |= {"a": 1, "an": 1, "once": 1, "twice": 2, "fifteen": 15, "twenty": 20, "thirty": 30, "sixty": 60, "couple": 2, "few": 3}
_N = r"(?:\d+|" + "|".join(_NUMBERS) + r")"


def _n(word: str | None, otherwise: int) -> int:
    return otherwise if not word else int(word) if word.isdigit() else _NUMBERS[word]


def _clean(said: str) -> str:
    said = " ".join(re.sub(r"[,.!?]+(?!\d)", " ", said.lower()).split())
    said = re.sub(r"^(?:(?:hey |ok |okay )?freefall |please |can you |could you |now |just |go ahead and )+", "", said)
    return re.sub(r"(?: please| for me| now| in (?:the )?game)+$", "", said)


def _wait(ms: int) -> list[str]:
    return [f"wait {min(_WAIT, ms - done)}" for done in range(0, ms, _WAIT)]


def _hold(keys: list[str], ms: int) -> list[str]:
    return [f"hold {k}" for k in keys] + _wait(ms) + [f"release {k}" for k in reversed(keys)]


def _tap(key: str, times: int = 1) -> list[str]:
    return [line for i in range(times) for line in ((["wait 150"] if i else []) + _hold([key], 80))]


_MOVE = re.compile(
    r"(?P<keep>keep |start |continue )?(?P<verb>walk|go|move|run|sprint|head|step|strafe|back up|sneak)(?:ing)?"
    r"(?: (?P<way>forwards?|ahead|straight|backwards?|back|left|right))?"
    r"(?: (?:a )?(?P<little>bit|little|step))?"
    rf"(?: (?:for )?(?P<n>{_N})(?: of)? (?P<unit>seconds?|blocks?|steps?))?"
    r"(?P<jump> and (?:keep )?jump(?:ing)?)?(?P<until> until i say stop)?"
)
_LOOK = re.compile(r"(?P<verb>look|turn|face)(?: to (?:the |my )?| )?(?P<way>left|right|up|down|around|behind(?: me| you)?)(?: (?P<much>a (?:little(?: bit)?|bit|tiny bit)|slightly|a lot|way more|all the way))?")
_MINE = re.compile(
    r"(?P<keep>keep |start )?(?:mine|mining|break|breaking|dig|digging|chop|chopping)(?: down)?(?: (?:it|this|that|the block|this block|that block|the tree|that tree|this tree|wood|down))?"
    rf"(?: (?:for )?(?P<n>{_N}) seconds?)?(?P<until> until i say stop)?"
)
_HIT = re.compile(rf"(?:hit|attack|punch|swing|kill)(?: (?:it|that|this|him|her|them|the \w+))?(?: (?P<n>{_N})(?: times)?)?")
_JUMP = re.compile(rf"jump(?: up)?(?: (?P<n>{_N})(?: times)?)?")
_SLOT = re.compile(rf"(?:(?:switch|change|go) to |select |use |pick )?(?:hot ?bar )?(?:slot|item|number) (?:number )?(?P<n>{_N})")
_USE = re.compile(r"(?:place|put)(?: (?:it|a block|the block|that block|one))?(?: (?:down|here|there))?|right click|use (?:it|this|that)|open (?:the |this |that )?(?:door|chest|gate|crafting table|furnace)|close the (?:door|gate)")
_SAY = re.compile(r"(?:say|type|write) (?P<what>.+?) in (?:the )?chat", re.I)
_TAPS = (
    (r"(?:open |show |check )?(?:my |the )?inventory", "e"),
    (r"(?:close|exit|leave)(?: it| this| that| (?:my |the )?(?:inventory|chest|menu|chat|crafting table|furnace))|escape|pause(?: (?:the )?game)?|(?:open )?(?:the )?(?:game )?menu|(?:resume|unpause|go back to)(?: the)? game", "escape"),
    (r"drop(?: (?:it|this|that|the item|one))?|throw (?:it|this|that) (?:away|out)", "q"),
    (r"(?:swap|switch) hands?|(?:put (?:it|this) in (?:my )?)?off ?hand", "f"),
    (r"(?:change|switch)(?: the| my)? (?:view|camera|perspective)|third person|first person", "f5"),
)


def lines(said: str) -> str:
    """The lines for one spoken game command, or "" when it is none."""
    if m := _SAY.fullmatch(said.strip().rstrip(".!")):
        what = m["what"].replace('"', "'")
        return _done([*_tap("t"), "wait 200", f'type "{what}"', "press return"], "Said in the chat.")
    said = _clean(said)
    if m := _MOVE.fullmatch(said):
        verb, way = m["verb"], (m["way"] or "").removesuffix("s")
        if verb in ("go", "move", "head", "step") and not way:
            return ""
        if verb in ("go", "move", "head") and way == "back" and not (m["n"] or m["little"] or m["keep"]):
            return ""  # "go back" is the other thing: a menu, a page
        key = {"back": "s", "backward": "s", "left": "a", "right": "d"}.get(way, "s" if verb == "back up" else "w")
        keys = (["control"] if verb in ("run", "sprint") else ["shift"] if verb == "sneak" else []) + [key]
        keys += ["space"] if m["jump"] else []
        unit = m["unit"] or ""
        n = _n(m["n"], 0)
        # Walking is a little over four blocks a second.
        ms = _KEEP if m["keep"] or m["until"] else n * 1000 if unit.startswith("second") else n * 230 if n else 400 if m["little"] else 2000
        return _done(_hold(keys, min(ms, _KEEP)), "Stopped.")
    if re.fullmatch(r"(?:sneak|crouch|duck)", said):
        return _done(_hold(["shift"], 3000), "Stood up.")
    if m := _LOOK.fullmatch(said):
        way, much = m["way"], m["much"] or ""
        flat = way in ("left", "right")
        steps = 12 if way == "around" or way.startswith("behind") else 6 if m["verb"] == "turn" and flat else 3 if flat else 2
        if much in ("a lot", "way more", "all the way"):
            steps = 6 if not flat else 9
        elif much:
            steps = 1
        key = "lookright" if way == "around" or way.startswith("behind") else f"look{way}"
        return _done([f"press {key}"] * steps, "Turned.")
    if m := _MINE.fullmatch(said):
        ms = _KEEP if m["keep"] or m["until"] else _n(m["n"], 4) * 1000
        return _done(_hold(["mouse"], min(ms, _KEEP)), "Done mining.")
    if m := _HIT.fullmatch(said):
        times = min(_n(m["n"], 1), 20)
        return _done([line for i in range(times) for line in ((["wait 550"] if i else []) + _hold(["mouse"], 80))], "Hit.")
    if m := _JUMP.fullmatch(said):
        times = min(_n(m["n"], 1), 20)
        return _done([line for i in range(times) for line in ((["wait 500"] if i else []) + _hold(["space"], 120))], "Jumped.")
    if (m := _SLOT.fullmatch(said)) and 1 <= _n(m["n"], 0) <= 9:
        return _done(_tap(str(_n(m["n"], 0))), "Switched.")
    if re.fullmatch(r"eat(?: (?:it|this|that|the food|some food|something))?|drink(?: (?:it|this|that))?", said):
        return _done(_hold(["mouse right"], 2000), "Done.")
    if _USE.fullmatch(said):
        return _done(["hold mouse right", "wait 80", "release mouse right"], "Done.")
    for pattern, key in _TAPS:
        if re.fullmatch(pattern, said):
            return _done(_tap(key), "Done.")
    return ""


def _done(steps: list[str], says: str) -> str:
    return "\n".join([*steps, f'done "{says}"'])
