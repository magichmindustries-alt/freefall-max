"""What must stay open, whatever is asked: a program ("claude"), or one tab of
a browser by words of its title. Read from `~/.freefall/keep_open.json`:

    [{"app": "claude"}, {"app": "chrome", "title": "kosel|kotel", "called": "the Kosel tab"}]

`"touch": false` keeps the mouse and keyboard out of it as well. Checked for
every command on its way to the computer (server/dispatch.py), after all else.
"""

import json
import os
import re
from pathlib import Path

from .restraint import _CAPTION, is_address_bar, plain

_ENDS = ({"control", "w"}, {"control", "f4"})  # a tab, in a browser
_ENDS_ALL = ({"option", "f4"}, {"control", "q"}, {"control", "shift", "w"})
_LEAVES = ({"control", "l"}, {"option", "d"}, {"f6"}, {"control", "k"}, {"control", "e"}, {"control", "o"}, {"option", "left"}, {"option", "right"}, {"option", "home"}, {"shift", "n"}, {"shift", "p"})  # fmt: skip
_CLOSES = re.compile(r"(?:close|exit|quit)(?: (?:tab|window|app|claude|chrome|google chrome|group|all(?: windows| tabs)?))?(?: (?:alt f4|ctrl ?(?:shift )?[wq]))?")
_CLOSES_MORE = re.compile(r"(?:close (?:other tabs|all tabs|all windows|window|tabs? to the (?:right|left)|group)|exit|quit|delete group)\b.*")
_LEADS_AWAY = re.compile(r"(?:back|forward|home|next|previous|reload|replay)\b.*")
_ENDS_THE_PC = re.compile(r"(?:(?:update and )?(?:shut ?down|restart|sign out|log ?off|hibernate|sleep)|close (?:all )?windows?|end task|end process(?: tree)?)")
_KILLS = re.compile(r"(?i)\b(?:taskkill|stop-process|spps|kill|pskill|shutdown|restart-computer|stop-computer|logoff|rundll32)\b")
_SHELLS = ("explorer", "searchhost", "searchapp", "startmenuexperiencehost", "shellexperiencehost", "taskmgr", "")
_TERMINALS = ("windowsterminal", "powershell", "pwsh", "cmd", "conhost", "openconsole", "mintty")

_read: tuple = (None, [])


def entries() -> list[dict]:
    """What is to stay open. A file nobody can read keeps what was read before."""
    global _read
    path = Path(os.environ.get("FREEFALL_KEEP_OPEN") or Path.home() / ".freefall" / "keep_open.json")
    try:
        changed = (str(path), path.stat().st_mtime_ns)
        if changed != _read[0]:
            rows = json.loads(path.read_text(encoding="utf-8-sig"))
            for r in rows:
                re.compile(r.get("title") or "")
            _read = (changed, [r for r in rows if isinstance(r, dict) and r.get("app")])
    except FileNotFoundError:
        _read = (None, [])
    except (OSError, ValueError, AttributeError, re.error):
        pass
    return _read[1]


def _bare(app: str) -> str:
    return (app or "").lower().removesuffix(".exe")


def called(entry: dict) -> str:
    return entry.get("called") or entry["app"].title()


def is_kept_tab(title: str, app: str, them: list[dict]) -> dict | None:
    """The entry for the tab in front, when it is one that stays."""
    return next((e for e in them if e.get("title") and _bare(e["app"]) == _bare(app) and re.search(e["title"], title or "", re.I)), None)


def may_matter(verb: str, args: dict, keys: set[str], app: str, them: list[dict]) -> bool:
    """Whether to ask the computer what is in front before this line runs."""
    if not them:
        return False
    if _bare(app) in {_bare(e["app"]) for e in them} or _bare(app) in _SHELLS or not app:
        return True
    return any(c <= keys for c in (*_ENDS, *_ENDS_ALL)) or verb in ("click", "double", "drag") or _bare(app) in _TERMINALS


def refuses(verb: str, args: dict, keys: set[str], app: str, window: str, role: str, name: str, rows: list, them: list[dict]) -> str:
    """Why this line would close or lose something that has to stay, or "".
    `app` and `window` are what it lands in now, `role` and `name` the thing
    under the pointer or with the focus."""
    app, said = _bare(app), plain(name)
    pointer = verb in ("click", "double", "drag", "clicks", "el_press", "press_el")
    text = str(args.get("text") or "")
    ends_all = any(c <= keys for c in _ENDS_ALL)
    if not them:
        return ""
    if app in _SHELLS:
        if pointer and _ENDS_THE_PC.fullmatch(said) or {"option", "f4"} <= keys:
            return f"that could close {called(them[0])}, which stays open"
    if app in _TERMINALS and _KILLS.search(text):
        return f"that could close {called(them[0])}, which stays open"
    for e in them:
        if _bare(e["app"]) != app:
            continue
        stays = f"{called(e)} stays open"
        if not e.get("title"):
            if e.get("touch") is False and (pointer or text or verb in ("press", "hold", "type", "el_type", "scroll")):
                return f"{called(e)} is not to be touched"
            if ends_all or any(c <= keys for c in _ENDS) or pointer and (_CLOSES.fullmatch(said) or _CLOSES_MORE.fullmatch(said)):
                return stays
            continue
        front = bool(re.search(e["title"], window or "", re.I))
        if ends_all or any(c <= keys for c in _ENDS) and (front or not window):
            return stays
        if front and any(c <= keys for c in _LEAVES):
            return f"{stays} on its page"
        if front and text and is_address_bar(role, name, app):
            return f"{stays} on its page"
        if not pointer:
            continue
        if role == "tab" and re.search(e["title"], name or "", re.I) and (verb == "drag" or args.get("button", "left") != "left"):
            return stays
        if _CLOSES_MORE.fullmatch(said):
            return stays
        if _CLOSES.fullmatch(said):
            x, y = args.get("x", args.get("x1", 0)), args.get("y", args.get("y1", 0))
            bar = next((r for r in rows if is_address_bar(r[0], r[1], app)), None)
            if bar is None or y < bar[3] - 10:  # not the X of something in the page
                if any(plain(r[1]) in _CAPTION and abs(r[3] - y) <= 20 and abs(r[2] - x) < 220 for r in rows):
                    return stays
                left = [r for r in rows if r[0] == "tab" and r[2] <= x + 6 and abs(r[3] - y) <= 24]
                if front or not left or re.search(e["title"], max(left, key=lambda r: r[2])[1], re.I):
                    return stays
        if front and (role == "link" or _LEADS_AWAY.fullmatch(said)):
            return f"{stays} on its page"
    return ""
