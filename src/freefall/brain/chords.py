"""What the keyboard and the mouse do in one go, asked for in plain words.

"Put this window on the left", "go to the third tab", "find river on this
page", "right click on notes", "rename budget to spring budget", "press tab
three times": a program has a key for each of these, so no model has to look
for a button. `plans.lines` asks here last; "" means that it is not one of
these, or that what it is about is not on the screen just once.
"""

from __future__ import annotations

import re

from ..commands import quote
from .. import instant
from . import restraint

_TIMES = {"once": 1, "one": 1, "a": 1, "an": 1, "twice": 2, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_N = r"\d{1,2}|" + "|".join(sorted(_TIMES, key=len, reverse=True))
_NTH = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "last": 9}
MOST_KEYS = 40


def lines(said: str, s) -> str:
    for rule in (_tab, _zoom, _window, _find, _print, _music, _save_as, _undo_some, _cells, _caret, _layout, _look_of_words, _counted, _right_click, _mouse, _files, _screenshot):
        if out := rule(said, s):
            return out
    return ""


def said_to_a_computer(text: str) -> bool:
    """Words nobody says to a person: "go to the third tab"."""
    from . import plans, sites

    said = plans.without_stays(restraint.bare(text).strip()).rstrip(" .!?")
    if any(p.fullmatch(said) for p in (plans._CLOSE_ALL, plans._LESS, plans._CLOSE_OTHERS, plans._KEEP_DRAFT, plans._TWO_SIDES)) and not re.search(r"(?i)\beverything$", said):
        return True
    if (m := plans._PUT_AWAY.fullmatch(said) or plans._HIDE_APP.fullmatch(said)) and plans._named(m["what"])[1] in plans.APPS:
        return True
    if (m := _SNAP.fullmatch(said)) and "window" in said.lower():
        return True
    if re.fullmatch(r"(?i)comment\s+(?!(?:on|section|box|below|here|under|this|that|it|for)\b)\S+\s+\S.*", said):
        return True
    if re.fullmatch(r"(?i)(?:back\s+up|rewind)\s+(?:about\s+)?(?:an?|one|two|\w+)\s+(?:minutes?|seconds?|secs?|mins?)", said):
        return True
    if sites.scrolls_on(said) or any(p.fullmatch(said) for p in (sites._SORT, sites._BY_VIEWS, _FIRST_BIG, _MARK_MAIL)):
        return True
    if plans.address_of(said) and not _A_PLACE.search(said):
        return True  # "can you go on YouTube for me"
    if (m := _MUSIC.fullmatch(said)) and (m["song"] or m["song2"] or m["song3"] or m["song4"]):
        return True
    return any(
        p.fullmatch(said)
        for p in (_NTH_TAB, _PRIVATE, _NEW_WINDOW, _REOPEN, _STOP_LOADING, _BIGGER, _NORMAL_SIZE, _SMALLER_WINDOW, _BIGGER_WINDOW, _FIND, _LINE_END, _LAST_FEW, _THIS_LINE, _RIGHT, _MIDDLE, _NEW_FOLDER, _SORT, _GO_CELL, _IN_CELL, _LINE_STYLE, _LINE_AWAY, _ADD_CELLS, _BULLETS, _SCREENSHOT, _LOCK, _PROPS)
    ) or (m := _COUNTED.fullmatch(said)) is not None and _ARROW.fullmatch(m["key"]) is not None


_FIRST_BIG = re.compile(r"(?:make|put|change)\s+the\s+(?:very\s+)?first\s+letter\s+(?:(?:into|in|to|as)\s+)?(?:an?\s+)?(?:capital|upper\s?case)(?:\s+letter)?|capitali[sz]e\s+the\s+first\s+(?:letter|word)", re.I)
_MARK_MAIL = re.compile(r"mark\s+(?:the\s+|this\s+|that\s+)?(?:[\w'-]+\s+){0,4}(?:e-?mail|message|one|it|this|that)\s+(?:from\s+[\w'-]+(?:\s[\w'-]+)?\s+)?as\s+(?:un)?read", re.I)
# Shops and such are places too: "go to Target".
_A_PLACE = re.compile(r"\b(?:target|walmart|costco|ikea|best\s+buy|home\s+depot|lowe'?s|starbucks|mcdonald'?s|tesco|aldi|lidl|asda|argos|etsy|the\s+bank|chase|subway|kroger|walgreens|cvs|mail|e-?mails?|inbox)\b", re.I)


def _done(what: str) -> str:
    return f"done {quote(what)}"


def _n(word: str | None) -> int:
    word = (word or "one").lower()
    return min(MOST_KEYS, int(word) if word.isdigit() else _TIMES.get(word, 1))


def _press(key: str, done: str, times: int = 1) -> str:
    return f"press {key}\n" * times + _done(done)


_NO_TEXT = ("calculator", "calculatorapp", "systemsettings", "photos", "explorer")  # their window can call itself a document


def _writes(s) -> bool:
    return s.in_body or _writer(s) == "docs" or not s.in_browser and s.app not in _NO_TEXT and (s.typing == "document" or (s.app, s.typing) == ("notepad", "field"))


# -------------------------------------------------------------- tabs, windows

_NTH_TAB = re.compile(
    r"(?:(?:go|switch|move|jump|change)\s+(?:back\s+)?to|open|show(?:\s+me)?|click(?:\s+on)?|select)\s+(?:the\s+|my\s+)?(?:(?P<nth>first|second|third|fourth|fifth|sixth|seventh|eighth|last)\s+tab"
    r"|tab\s+(?:number\s+)?(?P<n>[1-8]|one|two|three|four|five|six|seven|eight))|tab\s+(?:number\s+)?(?P<n2>[1-8]|one|two|three|four|five|six|seven|eight)", re.I
)
_MIDDLE_TAB = re.compile(r"(?:(?:(?:go|switch|move|jump|change)\s+(?:back\s+)?to|open|show(?:\s+me)?|click(?:\s+on)?|select)\s+)?(?:the\s+)?(?:middle\s+(?:tab|one\s+of\s+the\s+tabs)|tab\s+in\s+the\s+middle)", re.I)
_ONE_COPY = re.compile(r"(?P<do>print\b[^.!?]*?)\s*[,.]?\s+(?:(?:for\s+me|please)\s*,?\s+)*(?:(?:just|only)\s+)?(?:the\s+)?(?:one|a\s+single)\s+copy(?:\s+(?:please|will\s+do|is\s+(?:fine|enough)))?", re.I)
_PRIVATE = re.compile(r"(?:open|start|give\s+me|make)\s+(?:an?\s+|the\s+)?(?:new\s+)?(?:private|incognito|in\s?private)\s*(?:window|tab|mode|browser|page)?", re.I)
_NEW_WINDOW = re.compile(r"(?:open|start|give\s+me|make)\s+(?:an?\s+)?(?:new|another|second)\s+(?:browser\s+|chrome\s+|edge\s+)?window", re.I)
# "Oops, I closed the wrong tab, bring it back."
_REOPEN = re.compile(
    r"(?:re-?open|undo\s+closing|bring\s+back|get\s+back|restore)\s+(?:the|that|my)\s+(?:(?:closed|last|old)\s+)*tab(?:\s+(?:back|again|(?:that\s+)?i\s+(?:just\s+)?closed))?|(?:bring|get|open)\s+(?:the|that|my)\s+(?:(?:closed|last)\s+)?tab\s+(?:back|again)(?:\s+up)?"
    r"|(?:.*\W)?(?:i\s+)?(?:just\s+|accidentally\s+)?closed\s+(?:the\s+wrong|that|my|the|a)\s+tab\b(?:\s+by\s+(?:mistake|accident))?[\s,.!]+(?:(?:can|could)\s+you\s+|please\s+|so\s+)*(?:bring|get|open)\s+(?:it|that)\s+(?:back|again)(?:\s+up|\s+again)?", re.I
)
_STOP_LOADING = re.compile(r"stop\s+loading(?:\s+(?:the|this)\s+page)?", re.I)


def _tab(said: str, s) -> str:
    if not s.in_browser:
        return ""
    if _MIDDLE_TAB.fullmatch(said):
        there = sorted((r for r in s.rows if r[0] == "tab" and r[3] < 60), key=lambda r: r[2])
        return _press(f"ctrl+{len(there) // 2 + 1}", "The middle tab.") if len(there) % 2 and 1 < len(there) < 17 else ""
    if m := _NTH_TAB.fullmatch(said):
        n = _NTH[m["nth"].lower()] if m["nth"] else _n(m["n"] or m["n2"])
        there = [r for r in s.rows if r[0] == "tab" and r[3] < 60]
        if n < 9 and there and n > len(there):
            return _done(f"There {'is only one tab' if len(there) == 1 else f'are only {len(there)} tabs'}.")
        return _press(f"ctrl+{n}", "That tab.")
    if _PRIVATE.fullmatch(said):
        return _press("ctrl+shift+p" if s.app == "firefox" else "ctrl+shift+n", "Opened a private window.")
    if _NEW_WINDOW.fullmatch(said):
        return _press("ctrl+n", "Opened a new window.")
    if _REOPEN.fullmatch(said):
        return _press("ctrl+shift+t", "The tab is back.")
    if _STOP_LOADING.fullmatch(said):
        return _press("escape", "Stopped loading.")
    return ""


_BIGGER = re.compile(
    r"(?:make|turn|get)\s+(?:the\s+|this\s+|these\s+|my\s+|all\s+the\s+)?(?:text|page|writing|words|letters|fonts?|print|website|web\s?page)(?:\s+(?:on\s+)?(?:here|(?:on\s+)?(?:this|the)\s+(?:page|screen)))?"
    r"\s+(?P<much>(?:a\s+(?:little|bit|lot)(?:\s+bit)?|much|way|even)\s+)?(?P<way>bigger|larger|smaller)"
    r"|(?P<way2>bigger|larger|smaller)\s+(?:text|fonts?|writing|letters|print)", re.I
)
_NORMAL_SIZE = re.compile(
    r"(?:make\s+(?:the\s+|this\s+)?(?:text|page|writing)\s+(?:the\s+)?(?:normal|regular|usual)(?:\s+size)?|(?:normal|regular|actual|original)\s+size|reset\s+(?:the\s+)?zoom|zoom\s+(?:to\s+|back\s+to\s+)(?:normal|(?:100|one\s+hundred|a\s+hundred)(?:\s*%|\s+percent)?)"
    r"|(?:put|set|change|turn|make)\s+(?:the|this)\s+(?:size|zoom|(?:text|page|font)\s+size|text|page|writing)\s+(?:back\s+)?(?:to\s+)?(?:the\s+)?(?:normal|regular|usual|original)(?:\s+(?:size|one))?)(?:\s+again)?", re.I
)


_ZOOM_TO = re.compile(
    r"(?:zoom(?:\s+(?:in|out|it|this|the\s+page))?\s+to|(?:set|put|make|change|turn|get|have)\s+(?:the\s+|this\s+|my\s+)?(?:zoom(?:\s+level)?|page|size|text\s+size|it|this)\s+(?:(?:to|at|on)\s+)?|zoom)\s*(?P<n>[\w -]+?)\s*(?:%|per\s?cent)(?:\s+(?:zoom|size|please))*", re.I
)
_LEVELS = (25, 33, 50, 67, 75, 80, 90, 100, 110, 125, 150, 175, 200, 250, 300, 400, 500)  # what Chrome and Edge step through
_ZOOM_N = re.compile(r"zoom\s+(?P<way>in|out)\s+(?:(?P<n>\d{1,2}|two|three|four|five|six)\s+(?:times|steps|notches|sizes)|(?P<two>twice)|(?P<much>a\s+(?:little|bit|lot|touch|tad|smidge|notch|fraction)(?:\s+(?:bit|more))?|slightly|some))", re.I)


_ONE_SIZE = re.compile(
    r"(?:make|turn)\s+(?:(?:the|my)\s+(?:(?:first|second|third|last|top|bottom)\s+)?(?:line|title|heading|headline|word|sentence|paragraph)|this\s+(?:line|word|part|bit|sentence)|the\s+word\s+\S+)\s+(?:a\s+(?:bit|lot|little)\s+|much\s+|really\s+)?(?:bigger|larger|smaller|big|huge|small|large)", re.I
)


def _zoom(said: str, s) -> str:
    if re.fullmatch(r"(?i)make\s+everything(?:\s+(?:on|in)\s+(?:the|my)\s+(?:whole\s+)?(?:screen|computer|laptop|pc|windows))?\s+(?:(?:a\s+(?:lot|bit|little)|much|way)\s+)?(?:bigger|larger)(?:\s+to\s+(?:read|see))?", said):
        if s.in_browser or s.app == "notepad":
            return _press("ctrl+=", "Bigger.", 4 if re.search(r"(?i)\b(?:lot|much|way)\b", said) else 2)
        if not s.ran:  # what Windows itself has for that
            return "press win\ntype \"text size\"\npress return\n" + _done("Here is how big Windows writes things. Tell me to move the slider.")
    if not (s.in_browser or s.app == "notepad"):
        return ""
    if s.app == "notepad" and _ONE_SIZE.fullmatch(said):  # it had put empty lines in instead
        return f"say {quote('Notepad writes all of it in one size. Say make the text bigger, and all of it gets bigger.')}\n" + _done("Nothing was changed.")
    if (m := _ZOOM_TO.fullmatch(said)) and s.in_browser and (n := re.fullmatch(r"\d{2,3}", restraint._digits(m["n"]).strip())):
        level = min(_LEVELS, key=lambda v: abs(v - int(n[0])))
        steps = _LEVELS.index(level) - _LEVELS.index(100)
        over = f"It is at {level} percent." if level == int(n[0]) else f"The nearest there is is {level} percent."
        return "\n".join(["press ctrl+0", *["press ctrl+=" if steps > 0 else "press ctrl+-"] * abs(steps), f"done {quote(over)}"])
    if m := _ZOOM_N.fullmatch(said):
        out = m["way"].lower() == "out"
        times = 2 if m["two"] else (4 if "lot" in m["much"].lower() else 1) if m["much"] else min(8, _n(m["n"]))
        return _press("ctrl+-" if out else "ctrl+=", "Smaller." if out else "Bigger.", times)
    if _NORMAL_SIZE.fullmatch(said) and not any(r[0] == "button" and re.match(r"exit full ?screen", restraint.plain(r[1])) for r in s.rows):
        return _press("ctrl+0", "Normal size.")
    if m := _BIGGER.fullmatch(said):
        way, much = (m["way"] or m["way2"]).lower(), (m["much"] or "").lower()
        times = 1 if re.search(r"little|bit", much) else 4 if re.search(r"lot|much|way", much) else 2
        return _press("ctrl+-" if way == "smaller" else "ctrl+=", "Smaller." if way == "smaller" else "Bigger.", times)
    return ""


_SNAP = re.compile(
    r"(?:put|move|snap|stick|dock|place)\s+(?P<what>(?:(?:this|the|my|that)\s+)?(?:(?P<app>[\w ]+?)\s+)?window|this(?:\s+one)?|it|(?P<app2>[a-z ]+?))\s+(?:over\s+)?(?:(?:to|on|onto|in|at)\s+)?(?:the\s+)?"
    r"(?P<side>left|right)(?P<half>[\s-]+(?:side|half|hand\s+side))?(?P<screen>\s+(?:of\s+)?(?:the\s+|my\s+)?screen)?", re.I
)
_SMALLER_WINDOW = re.compile(r"(?:make\s+(?:this|the|my)\s+window\s+(?:smaller|normal(?:\s+size)?)|(?:un-?maximi[sz]e|restore)(?:\s+(?:it|(?:this|the)\s+window))?)", re.I)
_BIGGER_WINDOW = re.compile(r"make\s+(?:this|the|my)\s+window\s+(?:bigger|larger|as\s+big\s+as\s+(?:possible|it\s+goes)|fill\s+(?:the|my)\s+(?:whole\s+)?screen)", re.I)


def _window(said: str, s) -> str:
    from . import plans  # it asks this module

    if m := _SNAP.fullmatch(said):
        name = plans._named(m["app"] or m["app2"] or "")[1]
        if name in plans.SITES and name not in plans.APPS:
            # "Wikipedia on the left": the browser that shows it.
            in_front = s.in_browser and restraint.plain(name) in restraint.plain(s.title)
            shows = in_front or any(a.lower().removesuffix(".exe") in restraint.BROWSERS and restraint.plain(name) in restraint.plain(t) for a, t in s.windows)
            if not shows:
                return ""
            name = "" if in_front else plans._named(s.browser)[1]
        clear = (m["app2"] or "").strip().lower() in plans.SITES or "window" in m["what"].lower() or said.lower().startswith("snap") or (m["half"] or m["screen"]) and not _writes(s) or name in plans.APPS
        if not clear or name and name not in plans.APPS or not (name or s.app):
            return ""
        snap = _press(f"win+{m['side'].lower()}", f"It is on the {m['side'].lower()}.")
        if not name or s.app in plans.APPS[name]:
            side = m["side"].lower()
            now = plans.side_of(s.rows, s.width)
            if now and now != side or any(f"win+{side}" in line for line in s.ran):  # from the other half it takes two
                return plans.to_side(side, s) or _done(f"It is on the {side}.")
            return snap
        return "" if s.ran else "\n".join([*plans._bring(name, s), "look"])
    if _BIGGER_WINDOW.fullmatch(said) and s.app:
        return _press("win+up", "It fills the screen.")
    if _SMALLER_WINDOW.fullmatch(said):
        row = next((r for r in s.rows if r[0] == "button" and restraint.plain(r[1]) in ("restore", "restore down")), None)
        return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("Smaller.") if row else ""
    return ""


# ------------------------------------------------------------ finding, printing

_FIND = re.compile(
    r"(?:(?:find|show\s+me|see|look\s+for|go\s+to|take\s+me\s+to)\s+(?:the\s+(?:bit|part|place|line|spot)\s+)?where\s+(?:it|this|the\s+page)\s+(?:says|mentions|talks\s+about)|find|look\s+for|search\s+for|where\s+does\s+it\s+say|search)\s+(?:the\s+)?(?:words?\s+|text\s+)?(?P<w>\S.*?)\s+(?:on|in)\s+(?:this|the|my)\s+(?:page|text|document|notes?|web\s?site|article|web\s?page)"
    r"|(?:search|look\s+through)\s+(?:this|the)\s+(?:page|text|document|article)\s+for\s+(?:the\s+)?(?:words?\s+)?(?P<w2>\S.*)", re.I
)
_FIND_WORD = re.compile(r"(?:find|look\s+for|search\s+for)\s+the\s+words?\s+(?P<w>\S.*)", re.I)
_FIND_WHERE = re.compile(r"(?:(?:find|show\s+me|see|look\s+for|go\s+to|take\s+me\s+to)\s+(?:the\s+(?:bit|part|place|line|spot)\s+)?)?where\s+(?:does\s+it\s+(?:say|mention|talk\s+about)|(?:it|this|the\s+page)\s+(?:says|mentions|talks\s+about))\s+(?:the\s+words?\s+)?(?P<w>\S+(?:\s\S+){0,4})", re.I)
_NEXT_FOUND = re.compile(r"(?:(?:go\s+to|show(?:\s+me)?|find)\s+)?(?:the\s+)?next\s+(?:match|one\s+on\s+(?:this|the)\s+page|place\s+it\s+says\s+(?:it|that))|find\s+(?:the\s+)?next(?:\s+one)?", re.I)


def _find(said: str, s) -> str:
    if not (s.in_browser and not s.mail or s.typing == "document" or s.app == "notepad"):
        return ""
    if _NEXT_FOUND.fullmatch(said):
        return _press("f3", "The next one.")
    m = _FIND.fullmatch(said) or _FIND_WHERE.fullmatch(said) or (_FIND_WORD.fullmatch(said) if _writes(s) else None)
    if m is None:
        return ""
    words = (m.groupdict().get("w") or m.groupdict().get("w2") or "").strip(' "\'.,!?')
    if not words or len(words) > 60 or re.fullmatch(r"(?:an?|some|any|the)\b.*|something|it|that|this|them", words, re.I):
        return ""
    return f"press ctrl+f\ntype {quote(words)}\npress return\n" + _done(f"Looked for {words}.")


_PRINT_BUTTON = re.compile(r"(?:press|click|hit|push|tap)(?:\s+on)?\s+(?:the\s+)?print(?:\s+button)?", re.I)
_PRINT_BOX = re.compile(r"(?:close|cancel|get\s+rid\s+of|dismiss|shut)\s+(?:that|the|this)\s+(?:print(?:ing|er)?)\s+(?:box|window|dialog|thing|preview|page|menu)(?:\s*,\s+i\b.*)?|(?:do\s+not|don'?t)\s+print\s+(?:it|this|that|anything)", re.I)
_PRINT_UP = re.compile(r"(?:open|bring\s+up|show(?:\s+me)?|get|pull\s+up|go\s+to)\s+(?:me\s+)?(?:the|a)\s+print(?:ing|er)?\s+(?:box|window|dialog|preview|page|menu|screen)(?:\s+up)?", re.I)
_PRINT = re.compile(r"print(?:\s+(?:it|this|that))?(?:\s+(?:the\s+)?(?:page|document|file|text|note|letter|article|web\s?page))?(?:\s+(?:out|off))?|print\s+out\s+(?:this|the)\s+(?:page|document|file|text|note|letter|article)", re.I)


def _print(said: str, s) -> str:
    if _PRINT_UP.fullmatch(said):
        return _press("ctrl+p", "The print window is open.")
    if _PRINT_BOX.fullmatch(said):
        names = {restraint.plain(r[1]): r for r in s.rows if r[0] == "button"}
        row = names.get("cancel")
        if s.ran or not s.app:
            return ""
        return (f'click {row[2]} {row[3]} "{row[1]}"\n' if row and "print" in names else "press escape\n") + _done("Nothing was printed.")
    if _PRINT_BUTTON.fullmatch(said) and (row := next((r for r in s.rows if r[0] == "button" and restraint.plain(r[1]) == "print"), None)):
        return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("It is printing.")
    if (m := _ONE_COPY.fullmatch(said)) and s.app and not s.mail and s.app != "explorer" and _PRINT.fullmatch(re.sub(r"(?i)(?:[\s,]+(?:for\s+me|please))+$", "", m["do"])):
        # How many was said, so this is no look at the print window: the button is pressed too.
        if row := next((r for r in s.rows if r[0] == "button" and restraint.plain(r[1]) == "print"), None) if s.ran else None:
            return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("It is printing.")
        return "" if len(s.ran) > 2 else "press ctrl+p\nlook" if not s.ran else "look"
    if s.app and not s.mail and _PRINT.fullmatch(said) and s.app != "explorer":
        return _press("ctrl+p", "The print window is open.")
    return ""


# -------------------------------------------------------------- the caret, text

_LINE_END = re.compile(r"(?:(?:go|move|jump)\s+)?(?:(?:the\s+)?(?:cursor|caret)\s+)?to\s+the\s+(?P<x>start|beginning|front|end)\s+of\s+(?:the|this|that|my)\s+(?:current\s+)?line", re.I)
_AT_THE_END = re.compile(r"click(?:\s+(?:right|just|on))?(?:\s+(?:at|on|after|before))?\s+the\s+(?:very\s+)?(?P<x>start|beginning|top|front|end|bottom)\s+of\s+(?:it|(?:the|this|my|what's)\s+(?:text|document|page|note|file|letter|writing|words|written|typed))", re.I)
_TEXT_END = re.compile(
    r"(?:put|move|go|jump)\s+(?:(?:the\s+|my\s+)?(?:cursor|caret)\s+)?(?:back\s+)?(?:to|at)\s+the\s+(?:very\s+)?(?P<x>start|beginning|top|front|end|bottom)(?:\s+of\s+(?:it|(?:the|this|my)\s+(?:text|document|page|note|file|letter)))?", re.I
)
_STEPS = re.compile(
    rf"(?:go|move)\s+(?:(?:the\s+)?(?:cursor|caret)\s+)?(?:(?P<way>up|down|left|right|back|forward)\s+(?:(?P<n>{_N})\s+)?(?P<what>lines?|words?|letters?|characters?|spaces?|paragraphs?)?"
    rf"|(?P<n2>{_N})\s+(?P<what2>lines?|words?|letters?|characters?|spaces?|paragraphs?)\s+(?P<way2>up|down|left|right|back|forward))", re.I
)
_LAST_FEW = re.compile(rf"(?P<do>delete|remove|erase|take\s+out|select|highlight|copy|cut)\s+(?:the|my)\s+last\s+(?:(?P<n>{_N})\s+)?(?P<what>words?|lines?|letters?|characters?)", re.I)
_THIS_LINE = re.compile(r"(?P<do>select|highlight|delete|remove|erase|copy|cut)\s+(?:this|the|that)\s+(?:whole\s+|entire\s+|current\s+)?line", re.I)
_FIRST_FEW = re.compile(rf"(?P<do>delete|remove|erase|take\s+out|select|highlight|copy|cut)\s+(?:the|my)\s+(?:first|top)\s+(?:(?P<n>{_N})\s+)?(?P<what>words?|lines?)", re.I)
_TO_THE_END = re.compile(
    r"(?P<do>select|highlight|copy|cut|delete|erase|remove)\s+(?:(?:everything|all|all\s+(?:of\s+)?(?:it|the\s+text)|the\s+rest|the\s+text)\s+)?(?:from\s+here\s+)?(?:(?:all\s+the\s+way|right)\s+)?(?:(?:up|down|back)\s+)?(?:to|until|till)\s+the\s+(?:very\s+)?"
    r"(?P<x>start|beginning|front|top|end|bottom)(?:\s+of\s+(?:the|this)\s+(?P<line>line)|\s+of\s+(?:it|(?:the|this)\s+\w+))?", re.I
)
_INDENT = re.compile(r"(?:tab|indent(?:\s+(?:it|this|that|(?:this|the)\s+line))?|(?:add|put|insert)\s+an?\s+(?:tab|indent))", re.I)


_NEXT_WORD = re.compile(rf"(?:(?P<do>delete|remove|erase|select|highlight)|go\s+to|jump\s+to|move\s+to|skip\s+to)\s+the\s+(?P<way>next|previous|last)\s+(?:(?P<n>{_N})\s+)?(?P<what>words?|letters?|characters?|paragraphs?)", re.I)
_NTH_LINE = re.compile(
    r"(?:(?:go|move|jump|click|put\s+(?:the\s+)?(?:cursor|caret)|move\s+(?:the\s+)?(?:cursor|caret))\s+)(?:to|at|on)\s+(?:(?:the\s+)?(?P<x>start|beginning|front|end)\s+of\s+)?(?:the\s+)?(?:(?P<nth>first|second|third|fourth|fifth|sixth|seventh|eighth|last|top|bottom)\s+line|line\s+(?P<n>\d{1,2}|" + _N[1:-1] + r"))", re.I
)


def _caret(said: str, s) -> str:
    if not _writes(s):
        return ""
    if (m := _NEXT_WORD.fullmatch(said)) and m["way"].lower() != "last":  # the last ones are at the end of the text: `_LAST_FEW`
        way, small = "right" if m["way"].lower() == "next" else "left", m["what"].lower().startswith(("letter", "char"))
        key = ("down" if way == "right" else "up") if m["what"].lower().startswith("para") else way
        steps = [f"press {'' if small else 'ctrl+'}{'shift+' if m['do'] else ''}{key}"] * _n(m["n"])
        gone = ["press backspace"] if m["do"] and m["do"].lower() in ("delete", "remove", "erase") else []
        return "\n".join([*steps, *gone, _done("Done." if m["do"] else "Moved.")])
    if (m := _NTH_LINE.fullmatch(said)) and not s.in_browser:
        nth = (m["nth"] or "").lower()
        n = {"top": 1, "last": 0, "bottom": 0}.get(nth, _NTH.get(nth, 1)) if nth else _n(m["n"])
        there = ["press ctrl+home", *["press down"] * (n - 1)] if n else ["press ctrl+end"]
        edge = "end" if (m["x"] or "").lower() == "end" else "home"
        return "\n".join([*there, f"press {edge}", _done("The cursor is there.")])
    if m := _LINE_END.fullmatch(said):
        end = m["x"].lower() == "end"
        return _press("end" if end else "home", "The end of the line." if end else "The start of the line.")
    if m := _TEXT_END.fullmatch(said) or _AT_THE_END.fullmatch(said):
        end = m["x"].lower() in ("end", "bottom")
        return _press("ctrl+end" if end else "ctrl+home", "At the end." if end else "At the start.")
    if m := _TO_THE_END.fullmatch(said):  # from where the cursor is
        way = "end" if m["x"].lower() in ("end", "bottom") else "home"
        key = {"copy": ["press ctrl+c"], "cut": ["press ctrl+x"], "select": [], "highlight": []}.get(m["do"].lower(), ["press backspace"])
        return "\n".join([f"press shift+{way}" if m["line"] else f"press ctrl+shift+{way}", *key, _done("Done.")])
    if (m := _STEPS.fullmatch(said)) and (m["n"] or m["what"] or m["n2"]):
        way = {"back": "left", "forward": "right"}.get((m["way"] or m["way2"]).lower(), (m["way"] or m["way2"]).lower())
        what = (m["what"] or m["what2"] or "").lower()
        if way in ("up", "down"):
            key = f"ctrl+{way}" if what.startswith("paragraph") else way
        else:
            key = f"ctrl+{way}" if what.startswith("word") else way
        return _press(key, "Moved.", _n(m["n"] or m["n2"]))
    if (m := _LAST_FEW.fullmatch(said)) and (m["n"] or not re.match(r"delete|remove|erase|take", m["do"], re.I)):
        n, what, do = _n(m["n"]), m["what"].lower(), m["do"].lower().split()[0]
        gone = do in ("delete", "remove", "erase", "take")
        if what.startswith("line"):
            keys = ["shift+home"] + ["shift+up"] * (n - 1) + (["backspace", "backspace"] if gone else [])
        elif gone:
            keys = ["ctrl+backspace" if what.startswith("word") else "backspace"] * n
        else:
            keys = ["ctrl+shift+left" if what.startswith("word") else "shift+left"] * n
        keys += {"copy": ["ctrl+c"], "cut": ["ctrl+x"]}.get(do, [])
        start = [] if s.in_body else ["press ctrl+end"]
        return "\n".join([*start, *(f"press {k}" for k in keys), _done("Deleted." if gone else "Done.")])
    if (m := _FIRST_FEW.fullmatch(said)) and not s.in_body:
        n, line, do = _n(m["n"]), m["what"].lower().startswith("line"), m["do"].lower().split()[0]
        if do in ("delete", "remove", "erase", "take"):
            keys = ["shift+end", "backspace", "delete"] * n if line else ["ctrl+shift+right"] * n + ["backspace"]
        else:
            keys = ["shift+down"] * (n - 1) + ["shift+end"] if line else ["ctrl+shift+right"] * n
            keys += {"copy": ["ctrl+c"], "cut": ["ctrl+x"]}.get(do, [])
        return "\n".join(["press ctrl+home", *(f"press {k}" for k in keys), _done("Done.")])
    if m := _THIS_LINE.fullmatch(said):
        do = m["do"].lower()
        keys = ["home", "shift+end"] + {"copy": ["ctrl+c"], "cut": ["ctrl+x"]}.get(do, [] if do in ("select", "highlight") else ["backspace", "backspace"])
        return "\n".join([*(f"press {k}" for k in keys), _done("Done.")])
    if _INDENT.fullmatch(said) and not s.in_body:
        return _press("tab", "Done.")
    return ""


_STYLE = re.compile(
    r"(?:make|turn|put|set)\s+(?:it|this|that|the\s+selection)\s+(?:in\s+)?(?P<a>bold|italics?|underlined?)|(?P<b>bold|italici[sz]e|underline)(?:\s+(?:it|this|that))?|(?P<c>bold|italics?|underlined?)", re.I
)


def _look_of_words(said: str, s) -> str:
    """Bold, italic and underline: for what is selected, or what comes next."""
    if not _writes(s) or (m := _STYLE.fullmatch(said)) is None:
        return ""
    return _press(f"ctrl+{(m['a'] or m['b'] or m['c'])[0].lower()}", "Done.")


# ------------------------------------------------------------ music, saving

MUSIC_APPS = frozenset({"spotify", "itunes", "applemusic", "music", "microsoft.media.player", "wmplayer", "vlc", "deezer", "tidal", "amazon music"})
_SONG = r"(?:songs?|tracks?|tunes?)"
_MUSIC = re.compile(
    rf"(?P<next>(?:(?:play|go\s+to|skip\s+to|put\s+on)\s+)?(?:the\s+)?next(?:\s+(?P<song>{_SONG}))?|skip(?:\s+(?:this|that|the|it|(?P<n>{_N}))(?:\s+(?:one|(?P<song2>{_SONG})))?|\s+(?P<song3>{_SONG}))?)"
    rf"|(?P<prev>(?:(?:play|go\s+(?:back\s+)?to)\s+)?(?:the\s+)?(?:previous|last)(?:\s+(?P<song4>{_SONG}))|go\s+back\s+(?:a|one)\s+(?P<song5>{_SONG}))"
    r"|(?P<stop>(?:pause|stop|freeze)(?:\s+(?:it|(?:the|my|this)\s+(?P<it>music|song|track|playlist|album|spotify)))?|turn\s+(?:the\s+|my\s+)(?P<it2>music)\s+off|turn\s+off\s+(?:the\s+|my\s+)(?P<it3>music))"
    r"|(?P<go>(?:resume|unpause|continue|play)(?:\s+(?:it|(?:the|my|this)\s+(?P<it4>music|song|track|playlist|album)))?(?:\s+again)?|turn\s+(?:the\s+|my\s+)(?P<it5>music)\s+(?:back\s+)?on)", re.I
)


def _music(said: str, s) -> str:
    """The media keys, which reach the music wherever it plays. On the page
    of a video its own keys are used."""
    m = _MUSIC.fullmatch(said)
    if m is None or s.ran:
        return ""
    there = s.app.lower() in MUSIC_APPS
    if not there and (re.search(r"\byoutube\b|\bnetflix\b|\bvideo\b", s.title, re.I) or not any(m[k] for k in ("song", "song2", "song3", "song4", "song5", "it", "it2", "it3", "it4", "it5"))):
        return ""
    if m["next"]:
        return _press("nexttrack", "The next one.", _n(m["n"]))
    if m["prev"]:
        return _press("prevtrack", "The one before.", 2)  # the first press goes to the start of this song
    if m["go"] and not there and not re.search(r"\b(?:resume|unpause|continue|back|again)\b", said, re.I):
        return ""  # "play my music": which one, and where
    return _press("playpause", "Paused." if m["stop"] else "It plays.")


_SAVE_AS = re.compile(r"save\s+(?:(?:it|this|that|(?:the|this|my)\s+(?:file|document|note|text|letter|sheet|spreadsheet|drawing|picture|presentation))\s+)?(?:as|under\s+the\s+name|and\s+call\s+it|with\s+the\s+name)\s+(?P<name>\S.*)", re.I)
_SAVES_AS = {"notepad": "ctrl+shift+s", "winword": "f12", "excel": "f12", "powerpnt": "f12", "mspaint": "f12", "wordpad": "f12"}


def _save_as(said: str, s) -> str:
    key, m = _SAVES_AS.get(s.app.lower()), _SAVE_AS.fullmatch(said)
    name = m["name"].strip(' "\'.') if m else ""
    if not key or not name or len(name) > 80 or re.search(r'[\\/:*?"<>|]', name):
        return ""
    where = re.search(r"(?i)\s+(?:in|into|on|to)\s+(?:the\s+|my\s+)?(desktop|documents|downloads|pictures|music|videos)(?:\s+folder)?$", name)
    if where:  # the name is not "homework in documents"
        name = name[: where.start()].strip(' "\'.')
    if not s.ran:
        return f"press {key}\nlook"
    if any(re.search(r"\breplace it\b|already exists", r[1], re.I) for r in s.rows):
        return f"say {quote(f'There is a file called {name} already. Shall I replace it?')}\n" + _done("Not saved yet.")
    if s.typed(name):
        return _done(f"Saved as {name}.")
    in_place = bool(where) and s.typed(where[1].capitalize())  # its window has taken the folder
    # Only once its window is there: the name must not end up in their text.
    if not in_place and re.match(r"save as\b", s.title, re.I) is None and not restraint.plain(s.typing_in).startswith("file name") and not any(r[0] in ("field", "combobox") and restraint.plain(r[1]).startswith("file name") for r in s.rows):
        return "wait"
    if where and not in_place:  # the folder first, and the name once it is open
        return f"press alt+d\ntype {quote(where[1].capitalize())}\npress return\nlook"
    return ("press alt+n\npress ctrl+a\n" if where else "") + f"type {quote(name)}\npress return\nlook"


_UNDO_SOME = re.compile(
    rf"(?P<do>undo|redo)\s+(?:(?:it|that|this)\s+)?(?:(?:the\s+|my\s+)?last\s+(?P<n>{_N})(?:\s+(?:things?|changes?|edits?|steps?|ones|words?|actions?))?|(?P<n2>{_N})\s+(?:times|things|changes|steps)|(?P<twice>twice))", re.I
)


def _undo_some(said: str, s) -> str:
    if (m := _UNDO_SOME.fullmatch(said)) is None or s.app == "explorer" or not s.app:
        return ""
    return _press("ctrl+z" if m["do"].lower() == "undo" else "ctrl+y", "Done.", min(20, _n(m["n"] or m["n2"] or m["twice"])))


_SCREENSHOT = re.compile(r"(?:take|make|grab|get)\s+(?:me\s+)?a\s+(?:screen\s?shot|picture\s+of\s+(?:the|my|this)\s+screen)(?:\s+of\s+(?:this|it|that|(?:the|my|this)\s+(?:whole\s+)?(?:screen|page|window)))?|screen\s?shot(?:\s+this)?", re.I)
_LOCK = re.compile(r"lock\s+(?:the|my|this)\s+(?:computer|pc|laptop|screen)|lock\s+(?:it|windows)", re.I)


def _screenshot(said: str, s) -> str:
    if _SCREENSHOT.fullmatch(said):
        return _press("win+printscreen", "The picture is in your Pictures folder, under Screenshots.")
    if _LOCK.fullmatch(said):
        return "say " + quote("I leave that one to you: once it is locked I cannot hear you to open it again.") + "\n" + _done("Not locked.")
    return ""


# ------------------------------------------------------------- Word and Excel


def _writer(s) -> str:
    """"word" or "docs" when one of them is in front."""
    if s.app.lower() == "winword":
        return "word"
    return "docs" if s.in_browser and re.search(r"\bgoogle docs\b", s.title, re.I) else ""


_ALIGN = re.compile(
    r"(?:(?P<c>cent(?:er|re))(?:\s+(?:it|this|that|(?:the|this)\s+(?:text|line|title|heading|paragraph)))?|(?:put|align|move)\s+(?:it|this|that|(?:the|this)\s+(?:text|line|title|heading|paragraph))\s+"
    r"(?:(?:in|to|on|at)\s+)?(?:the\s+)?(?P<side>left|right|cent(?:er|re)|middle)(?:\s+side)?|(?P<side2>left|right)\s+align(?:\s+(?:it|this|that))?)", re.I
)
_BULLETS = re.compile(r"(?:(?:make|turn)\s+(?:it|this|that|these)\s+(?:in)?(?:to\s+)?(?:an?\s+)?|(?:start|add|make|use|insert|give\s+me)\s+(?:an?\s+|some\s+)?)(?:(?P<n>numbered\s+list|list\s+with\s+numbers)|bullet(?:ed)?(?:\s+point)?\s+list|bullet(?:\s+point)?s|list\s+with\s+bullet(?:\s+point)?s)|bullet\s+points", re.I)
_FONT = re.compile(
    r"(?:make\s+(?:(?:it|this|that|(?:the|this)\s+(?:font|title|heading|line|word|selection))\s+)(?P<much>(?:a\s+(?:little|bit|lot)(?:\s+bit)?|much|way|even)\s+)?(?P<way>bigger|larger|smaller)|(?P<way2>bigger|larger|smaller)\s+font)", re.I
)
_PAGE = re.compile(r"(?:(?:start|add|insert|make|give\s+me|go\s+to)\s+)?(?:a\s+)?(?:new\s+page|page\s+break)(?:\s+here)?", re.I)
_HEADING = re.compile(r"(?:make|turn)\s+(?:it|this|that|(?:the|this)\s+line)\s+(?:in)?(?:to\s+)?(?:an?\s+|the\s+)?(?:(?P<sub>sub)\s?)?(?:heading|headline|title|header)", re.I)
_SPELL = re.compile(r"(?:check|run)\s+(?:my\s+|the\s+|a\s+)?(?:spelling|spell\s?check(?:er)?|grammar)(?:\s+and\s+(?:spelling|grammar))?(?:\s+check)?", re.I)


def _layout(said: str, s) -> str:
    if not (kind := _writer(s)):
        return ""
    docs = kind == "docs"
    if m := _ALIGN.fullmatch(said):
        side = (m["side"] or m["side2"] or "center").lower()
        letter = {"left": "l", "right": "r"}.get(side, "e")
        return _press(f"ctrl+shift+{letter}" if docs else f"ctrl+{letter}", "Done.")
    if m := _BULLETS.fullmatch(said):
        if m["n"] and not docs:
            return ""
        return _press(("ctrl+shift+7" if m["n"] else "ctrl+shift+8") if docs else "ctrl+shift+l", "Done.")
    if m := _FONT.fullmatch(said):
        way, much = (m["way"] or m["way2"]).lower(), (m["much"] or "").lower()
        times = 1 if re.search(r"little|bit", much) else 4 if re.search(r"lot|much|way", much) else 2
        return _press("ctrl+shift+," if way == "smaller" else "ctrl+shift+.", "Done.", times)
    if _PAGE.fullmatch(said):
        return _press("ctrl+return", "A new page.")
    if m := _HEADING.fullmatch(said):
        return _press("ctrl+alt+2" if m["sub"] else "ctrl+alt+1", "Done.")
    if _SPELL.fullmatch(said):
        return _press("ctrl+alt+x" if docs else "f7", "The spelling check is open.")
    return ""


_CELL = r"(?:cell\s+)?(?P<{0}>[a-z])\s?(?P<{0}n>\d{{1,4}}|" + "|".join(sorted((w for w in _TIMES if w not in ("a", "an", "once", "twice")), key=len, reverse=True)) + r")"
_GO_CELL = re.compile(r"(?:go|jump|move)\s+to\s+" + _CELL.format("c") + r"|(?:click(?:\s+on)?|select)\s+" + _CELL.format("d"), re.I)
_IN_CELL = re.compile(r"(?:write|type|put|enter)\s+(?P<what>\S.*?)\s+(?:in|into|to|at)\s+" + _CELL.format("c"), re.I)
_LINE_STYLE = re.compile(
    rf"make\s+(?:the\s+)?(?:(?:(?P<nth>first|top|second|third|fourth|fifth)\s+row|row\s+(?P<n>{_N}))|column\s+(?P<col>[a-z]))\s+(?P<how>bold|italics?|underlined)", re.I
)
_LINE_AWAY = re.compile(rf"(?:delete|remove|take\s+out)\s+(?:the\s+)?(?:(?P<nth>first|top|second|third|fourth|fifth)\s+row|row\s+(?P<n>{_N})|column\s+(?P<col>[a-z]))", re.I)
_ADD_CELLS = re.compile(r"(?:add\s+up|sum(?:\s+up)?|total)\s+" + _CELL.format("c") + r"\s+(?:to|through|until|and)\s+" + _CELL.format("d") + r"\s+(?:in|into|and\s+put\s+it\s+in)\s+" + _CELL.format("e"), re.I)


def _cells(said: str, s) -> str:
    """Excel and Google Sheets: the box with the name of the cell goes anywhere."""
    excel = s.app.lower() == "excel"
    if not excel and not (s.in_browser and re.search(r"\bgoogle sheets\b", s.title, re.I)):
        return ""
    box = next((r for r in s.rows if restraint.plain(r[1]).startswith("name box")), None)

    def at(where: str) -> list[str] | None:
        if excel:
            return ["press ctrl+g", f"type {quote(where)}", "press return"]
        return None if box is None else [f'click {box[2]} {box[3]} "{box[1]}"', "press ctrl+a", f"type {quote(where)}", "press return"]

    def cell(m, k: str) -> str:
        return f"{m[k].upper()}{_n(m[k + 'n'])}" if not m[k + "n"].isdigit() else f"{m[k].upper()}{int(m[k + 'n'])}"

    go, then, tell = "", [], "Done."
    if m := _GO_CELL.fullmatch(said):
        go = cell(m, "c" if m["c"] else "d")
    elif m := _IN_CELL.fullmatch(said):
        what = m["what"].strip(' "')
        digits = restraint._digits(what)
        go, then = cell(m, "c"), [f"type {quote(digits if re.fullmatch(r'-?[0-9.,]+%?', digits) else what)}", "press return"]
    elif m := _ADD_CELLS.fullmatch(said):
        go, then = cell(m, "e"), [f"type {quote(f'=SUM({cell(m, chr(99))}:{cell(m, chr(100))})')}", "press return"]
    elif m := _LINE_STYLE.fullmatch(said) or _LINE_AWAY.fullmatch(said):
        n = m["col"].upper() if m["col"] else str({"top": 1}.get(m["nth"].lower(), _NTH.get(m["nth"].lower(), 1)) if m["nth"] else _n(m["n"]))
        go = f"{n}:{n}"
        how = m.groupdict().get("how")
        if how is None and not excel:
            return ""
        then = [f"press ctrl+{how[0].lower()}" if how else "press ctrl+-"]
    where = at(go) if go else None
    return "" if where is None else "\n".join([*where, *then, _done(tell)])


# ------------------------------------------------------------- keys, right click

_COUNTED = re.compile(rf"(?:press|hit|push|tap)\s+(?:the\s+)?(?P<key>.+?)(?:\s+(?:key|button|bar))?(?:\s+(?:(?P<n>{_N})\s+times|(?P<twice>twice|once)))?", re.I)
_KEYS = re.compile(r"(?:press|hit|tap|push)\s+(?:the\s+)?(?P<keys>\S.*?)(?:\s+(?:key|keys|button))?", re.I)
_ARROW = re.compile(r"(up|down|left|right)(?:\s+arrow)?|arrow\s+(up|down|left|right)", re.I)


_BACK_SOME = re.compile(rf"go\s+(?P<way>back|forward)\s+(?:(?P<n>{_N})\s+(?:pages?|times|steps?|screens?)|(?P<twice>twice))", re.I)


def _in_turn(said: str, s) -> str:
    """"Press control A and then backspace", "press tab, then enter": one after
    the other. "Control and A" is one."""
    if (m := _KEYS.fullmatch(said)) is None:
        return ""
    shown = {restraint.plain(r[1]) for r in s.rows if r[0] in restraint._PRESSABLE}

    def key(piece: str) -> str:
        piece = re.sub(r"(?i)^(?:(?:press|hit|tap)\s+)?(?:the\s+)?", "", piece.strip())
        if a := _ARROW.fullmatch(piece):
            return (a[1] or a[2]).lower()
        known = instant.match(f"press {piece}", platform="windows", app=s.app)
        if known is None or known.kind != "press" or known.typed or known.lines or restraint.plain(piece) in shown:
            return ""
        return instant._written(known.keys)

    for between in (r"$^", r"\s*,?\s+(?:and\s+)?then\s+|\s*,\s*(?:and\s+)?", r"\s*,?\s+(?:and\s+)?then\s+|\s*,\s*(?:and\s+)?|\s+and\s+"):
        keys = [key(piece) for piece in re.split(between, m["keys"], flags=re.I)]
        if all(keys):
            break
    else:
        return ""
    if len(keys) == 1 and keys[0] in ("+", "-") or len(keys) > 6:
        return ""
    if any(k in ("return", "enter") for k in keys[:-1]) and not _writes(s):
        return ""  # what comes after it is not on the screen yet
    return "\n".join([*(f"press {k}" for k in keys), _done("Pressed it.")])


def _counted(said: str, s) -> str:
    if s.in_browser and (m := _BACK_SOME.fullmatch(said)):
        return _press("alt+left" if m["way"].lower() == "back" else "alt+right", "Went back." if m["way"].lower() == "back" else "Went forward.", _n(m["n"] or m["twice"]))
    m = _COUNTED.fullmatch(said)
    if m is None:
        return ""
    if turns := _in_turn(said, s):
        return turns
    if a := _ARROW.fullmatch(m["key"]):
        key = (a[1] or a[2]).lower()
    else:
        known = instant.match(f"press {m['key']}", platform="windows", app=s.app)
        if known is None or known.kind != "press" or known.typed or known.lines:
            return ""
        key = instant._written(known.keys)
        if key in ("+", "-") and not restraint.takes_text(s.typing, s.app):
            return ""  # the plus on the page, not the key
    n = _n(m["n"] or m["twice"])
    if n < 2 and not a:
        return ""  # `instant` knows a single key
    if key in ("return", "enter") and n > 1 and not _writes(s):
        return ""  # what the second one would press is not on the screen yet
    return _press(key, "Pressed it.", n)


_RIGHT = re.compile(r"(?:right|secondary)[\s-]*click(?:\s+on)?\s+(?:the\s+|my\s+)?(?:(?:\w+\s+)?(?:word|link)\s*,?\s+)?(?P<what>\S.*?)(?:\s+(?:file|folder|icon|link|button|picture))?", re.I)
_MIDDLE = re.compile(r"(?:open|click(?:\s+on)?)\s+(?:the\s+)?(?P<what>\S.*?)(?:\s+link)?\s+in\s+(?:a|another)\s+(?:new\s+|separate\s+)?tab", re.I)
_CAN_BE_CLICKED = frozenset({"button", "link", "row", "treeitem", "tab", "cell", "image", "picture link", "picture button", "menuitem", "taskbar", "checkbox", "text"})


def _only(name: str, rows: list, roles=_CAN_BE_CLICKED):
    """The one thing on the screen that is called that, else the one that has
    all of those words in its name."""
    meant = restraint.plain(name)
    rows = [r for r in rows if r[0] in roles]
    whole = [r for r in rows if _bare_name(r[1]) == meant or restraint.plain(r[1]) == meant]
    fits = whole or [r for r in rows if restraint.words(name) and restraint.words(name) <= restraint.words(re.sub(r"[._-]", " ", r[1])) and len(r[1].split()) <= 12]
    return fits[0] if len(fits) == 1 else None


def _bare_name(name: str) -> str:
    """"Budget.xlsx" is called budget."""
    return restraint.plain(re.sub(r"\.[A-Za-z0-9]{2,5}$", "", name.strip()))


# The mouse itself: "double click the budget", "hover over the first video".
_DOUBLE = re.compile(r"double[\s-]*(?:click|tap|press)(?:\s+on)?\s+(?:the\s+|my\s+)?(?P<what>\S.*?)(?:\s+(?:file|folder|icon))?", re.I)
_MIDDLE_CLICK = re.compile(r"middle[\s-]*click(?:\s+on)?\s+(?:the\s+|my\s+)?(?P<what>\S.*?)(?:\s+(?:link|button|icon))?", re.I)
_HOVER = re.compile(
    r"(?:hover\s+(?:over|on|above)|(?:move|put|bring|take|point|place|get|send)\s+(?:(?:the|your|my)\s+)?(?:mouse|cursor|pointer|arrow)\s+(?:(?:over|up|down|across|back)\s+)?(?:to|on|onto|over|at)|point\s+(?:the\s+mouse\s+)?(?:at|to))"
    r"\s+(?:the\s+|my\s+)?(?P<what>\S.*?)(?:\s+(?:button|link|icon|file|folder))?", re.I
)


def _pointed_at(what: str, s):
    """What on the screen is meant: by its name, its place in a list, or the
    look of its icon."""
    if restraint.plain(what) in ("it", "this", "that", "there", "here", "one", "end", "start", "top", "bottom", "beginning", "middle"):
        return None
    if s.app in ("", "explorer") and (picked := re.match(r'click (\d+) (\d+) "(.*)"\n', _files(f"select the {what}", s))):
        return ("row", picked[3], int(picked[1]), int(picked[2]))
    return _only(what, s.rows) or restraint.direct(f"click the {what}", s.rows)


def _mouse(said: str, s) -> str:
    if (m := _DOUBLE.fullmatch(said)) and (row := _pointed_at(m["what"], s)):
        return f'double {row[2]} {row[3]} "{row[1]}"\n' + _done("Double clicked it.")
    if (m := _MIDDLE_CLICK.fullmatch(said)) and (row := _pointed_at(m["what"], s)):
        return f"click {row[2]} {row[3]} middle\n" + _done("Middle clicked it.")
    if (m := _HOVER.fullmatch(said)) and (row := _pointed_at(m["what"], s)):
        return f"move {row[2]} {row[3]}\n" + _done("The mouse is there.")
    return ""


def _right_click(said: str, s) -> str:
    if (m := _RIGHT.fullmatch(said)) and (row := _only(m["what"], s.rows) or _pointed_at(m["what"], s)):
        return f"click {row[2]} {row[3]} right\n" + _done("The menu is open.")
    from . import plans

    if s.in_browser and not s.ran and (m := _MIDDLE.fullmatch(said)) and (nth := plans._nth_result(f"open the {re.sub(r'(?i)^the ', '', m['what'])}", s)).startswith("click "):
        return f"click {' '.join(nth.split()[1:3])} middle\n" + _done("Opened it in a new tab.")
    if s.in_browser and (m := _MIDDLE.fullmatch(said)) and not plans._address(plans._named(m["what"])[1]) and (row := _only(m["what"], s.rows, frozenset({"link", "picture link"})) or restraint.direct(f"open the {m['what']}", s.rows)) and "link" in row[0]:
        return f"click {row[2]} {row[3]} middle\n" + _done("Opened it in a new tab.")
    if s.in_browser and not s.ran and (m := _MIDDLE.fullmatch(said)):
        what = re.sub(r"(?i)^the\s+", "", m["what"])
        if "youtube" in s.title.lower() and re.search(r"(?i)\bvideo\b", what) and (found := re.match(r"click (\d+) (\d+) ", plans.lines(f"play the {what}", s))):
            return f"click {found[1]} {found[2]} middle\n" + _done("Opened it in a new tab.")
        if (about := re.match(r"(?i)(?:link|article|page|story|post)\s+(?:about|to|on|for|called)\s+(?:the\s+)?(\S.*)", what)) and (row := _about(about[1], s.rows)):
            return f"click {row[2]} {row[3]} middle\n" + _done("Opened it in a new tab.")
    return ""


def _about(what: str, rows):
    """The one link that has these words in it, "tunnels" for "Tunnel" too."""
    stems = {w.rstrip("s") for w in restraint.words(what)}
    links = {r[1]: r for r in rows if "link" in r[0] and stems and stems <= {w.rstrip("s") for w in restraint.words(r[1])}}
    exact = [r for r in links.values() if stems == {w.rstrip("s") for w in restraint.words(r[1])}]
    return exact[0] if len(exact) == 1 else next(iter(links.values())) if len(links) == 1 else None


# ------------------------------------------------------------ File Explorer

_IT = r"(?:it|this|that)(?:\s+(?:file|folder|one))?"
_RENAME = re.compile(
    rf"(?:rename|call|change\s+the\s+name\s+of)\s+(?:(?P<it>{_IT})|(?:the\s+|my\s+)?(?:(?:file|folder)\s+(?:called\s+)?)?(?P<old>\S.*?)(?:\s+(?:file|folder))?)\s+(?:to|as|into)\s+(?P<new>\S.*)", re.I
)
_CALL_IT = re.compile(rf"(?:call|name)\s+{_IT}\s+(?!(?:to|as|into)\b|(?:ones?|quits|off|back|again|now|later|something|whatever|what|an?\s+(?:day|night|draw))\b)(?P<new>\S.*)", re.I)
_DUPLICATE = re.compile(r"(?:(?:make|create|get)\s+(?:me\s+)?(?:a|another|one\s+more)\s+copy\s+of|duplicate)\s+(?:the\s+|my\s+)?(?:file\s+(?:called\s+)?)?(?P<what>\S.*?)(?:\s+(?:file|folder))?(?:\s+(?:here|in\s+here|in\s+(?:this|the\s+same)\s+folder))?", re.I)
_ICONS_SIZE = re.compile(r"(?:(?:make|show|turn)\s+(?:all\s+)?(?:the|these|those|my)\s+(?:pictures?|photos?|icons?|thumbnails?|files?|images?)(?:\s+icons?)?|(?:make|show)\s+(?:them|these))\s+(?:a\s+(?:bit|lot|little)\s+|much\s+)?(?:(?P<up>bigger|larger|big|large)|smaller|small)(?:\s+please)?", re.I)
_VIEW = re.compile(
    r"(?:(?:show|give|make|use|view|change|switch|put|see)\s+(?:me\s+)?(?:(?:it|them|these|the\s+(?:files|view))\s+)?(?:as\s+|to\s+|in\s+|with\s+|into\s+)?(?:an?\s+|the\s+)?)?(?:(?P<size>extra\s+large|huge|large|big|medium|small)\s+(?:icons|pictures|thumbnails)|(?P<how>list|details|tiles)(?:\s+view)?)", re.I
)
_NEW_FOLDER = re.compile(
    r"(?:make|create|add|start|put|give\s+me|i\s+(?:need|want|would\s+like)|i'd\s+like)\s+(?:me\s+)?(?:an?\s+|another\s+)?(?:new\s+)?folder(?:\s+(?:here|in\s+here|in\s+this\s+folder))?(?:\s*,?\s+(?:(?:and\s+)?(?:called|named|call\s+it|name\s+it)|for)\s+(?P<name>\S.*?))?(?:\s+(?:here|in\s+here))?|new\s+folder(?:\s*,?\s+(?:called\s+|named\s+|call\s+it\s+)(?P<name2>\S.*))?", re.I
)


def new_folder(said: str) -> bool:
    return _NEW_FOLDER.fullmatch(restraint.bare(said).rstrip(" .!?")) is not None


_THROW = re.compile(rf"(?:delete|remove|trash|bin|throw\s+(?:away|out)|get\s+rid\s+of)\s+(?:(?P<it>{_IT})|(?:the\s+|my\s+)?(?:(?:file|folder)\s+(?:called\s+)?)?(?P<what>\S.*?)(?:\s+(?:file|folder))?)", re.I)
_THROW_ALL = re.compile(r"(?:delete|remove|trash|bin|throw\s+(?:away|out)|get\s+rid\s+of|empty|clear)\s+(?:everything|it\s+all|(?:all|every)(?:\s+(?:of\s+)?(?:the|these|my|single))*(?:\s+files?)?|(?:this|the)\s+folder)(?:\s+(?:in|from)\s+(?:here|(?:this|the|my)\s+(?:\w+\s+)?folder))?", re.I)
_TAKE = re.compile(rf"(?P<do>copy|cut|select)\s+(?:(?P<it>{_IT})|(?:the\s+|my\s+)?(?:(?:file|folder)\s+(?:called\s+)?)?(?P<what>\S.*?)(?:\s+(?:file|folder))?)", re.I)
_TAKE_ALL = re.compile(
    r"(?P<do>copy|cut|select)\s+(?:the\s+file\s+)?(?:(?:both|(?:these|those|the)\s+two)(?:\s+(?:of\s+)?(?:these|those|them|the))?(?:\s+(?:files|pictures|photos|ones|things))?"
    r"|(?P<all>everything|all(?:\s+(?:of\s+)?(?:these|those|them|the|it))?(?:\s+(?:files|things))?))(?:\s+in\s+(?:here|this\s+folder))?", re.I
)
_UP = re.compile(r"(?:go\s+)?up(?:\s+(?:a|one)\s+(?:folder|level))?|(?:go\s+)?(?:to\s+)?the\s+(?:folder\s+above|parent\s+folder)", re.I)
_BACK = re.compile(r"(?:go\s+)?back(?:\s+(?:to\s+the\s+)?(?:folder\s+(?:before|i\s+was\s+in)|(?:last|previous)\s+folder|one))?", re.I)
_SORT = re.compile(r"(?:sort|order|arrange|put)\s+(?:(?:it|them|these|this|the\s+files|everything)\s+)?(?:by|in\s+order\s+of)\s+(?:the\s+)?(?P<by>name|date(?:\s+modified)?|size|type|kind)", re.I)
_SEARCH_HERE = re.compile(r"(?:(?:search|look)\s+(?:for|in\s+here\s+for|this\s+folder\s+for)|search|find)\s+(?:the\s+|my\s+|an?\s+(?=(?:file|document|picture|folder)\s+(?:called|named)\b))?(?:(?:files?|documents?|pictures?|folders?)\s+(?:called|named)\s+|files?\s+)?(?P<what>(?!(?:up|at|out|me|us)\b)\S.*?)(?:\s+(?:in\s+)?(?:here|(?:in\s+)?this\s+folder))?", re.I)


_HOW_MANY = re.compile(
    r"(?:how\s+many\s+(?:files|things|items|documents|pictures|photos|folders)\s+(?:are\s+(?:there\s+)?|do\s+i\s+have\s+|have\s+i\s+got\s+)(?:in\s+)?(?:here|there|in\s+(?:here|this(?:\s+folder)?|there))|what(?:'s|\s+is)\s+in\s+(?:here|this\s+folder)|what\s+(?:files|things)\s+(?:are|do\s+i\s+have)\s+(?:in\s+)?(?:here|this\s+folder))\W*", re.I
)


def _file_name(name: str) -> bool:
    return restraint.plain(name) not in _OF_WINDOWS and bool(name.strip())


def _that_kind(said: str, rows: list) -> list:
    """"The budget folder" is not Budget.xlsx."""
    if re.search(r"\bfolder\W*$", said, re.I) is None:
        return rows
    return [r for r in rows if re.search(r"\.[A-Za-z0-9]{2,5}$", r[1].strip()) is None]


_ANY_FILE = frozenset(
    "file folder one thing picture photo image pic video song clip document doc spreadsheet sheet text note letter paper pdf presentation slides music recording "
    "first second third fourth fifth last top bottom next newest latest oldest new old selected current same other big biggest small smallest this that these those".split()
)


def nowhere_here(name: str, rows: list) -> bool:
    """No file in this folder has one word of what they called it: another one
    is never taken for it."""
    want = {w for w in restraint.words(name) if w not in _ANY_FILE and w.removesuffix("s") not in _ANY_FILE and len(w) > 2}
    files = [r[1] for r in rows if r[0] in ("row", "cell") and r[1].strip()]
    if not want or not files:
        return False
    there = {w for f in files for w in re.findall(r"[^\W_]+", f.lower())}
    return not any(a == b or min(len(a), len(b)) > 3 and (a.startswith(b[:-1]) or b.startswith(a[:-1])) for a in want for b in there)


def _not_here(what: str, done: str) -> str:
    if re.search(r",|\band\b", what):
        return ""  # several: which of them is missing?
    name = re.sub(r"(?i)^(?:the|my|that|this|a) |^file ", "", re.sub(r"(?i)^(?:the|my|that|this|a) ", "", what))
    return f"say {quote(f'I see no {name} in this folder.')}\n" + _done(f"Nothing was {done}.")


def _surely(what: str, click: str) -> bool:
    """Whether what they said is most of the file's name: "the notes" is not
    enough for "Meeting notes 2024 final"."""
    name = _bare_name(click.split('"')[1])
    return _nth(what) is not None or len(restraint.words(name)) <= 2 * len(restraint.words(what) & restraint.words(name))


def _nth(what: str) -> int | None:
    """"The first file", "the last one": by where it stands."""
    if (n := restraint.from_the_end(what)) is not None:
        return n
    m = re.fullmatch(r"(?:the\s+)?(first|second|third|fourth|fifth|last)(?:\s+(?:file|one|folder|picture|photo|document))?", what.strip(), re.I)
    return None if m is None else {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "last": -1}[m[1].lower()]


_PROPS = re.compile(r"(?:(?:show|see|open|bring\s+up|get|check|pull\s+up|view)(?:\s+me)?\s+)?(?:the\s+)?(?:properties|details)\s+(?:of|for)\s+(?:(?P<it>(?:it|this|that)(?:\s+(?:file|folder|one))?)|(?:the\s+|my\s+)?(?P<what>\S.*?))(?:\s+(?:file|folder))?", re.I)


_OPEN_IT = re.compile(rf"open\s+{_IT}(?:\s+(?:up|now))*", re.I)
_THROW_MANY = re.compile(
    r"(?:delete|remove|trash|bin|throw\s+(?:away|out)|get\s+rid\s+of|chuck(?:\s+out)?)\s+(?:(?:both|all)\s+(?:of\s+)?)?(?:the|those|these|my)\s+(?:(?P<n>two|three|four|five|six|\d)\s+)?"
    r"(?P<what>(?!(?:other|last|first|old|new|big|small|same|selected|two|three|four|five|six|\d)\b)[\w'-]+(?:\s[\w'-]+)?)\s+(?:ones|files|pictures|photos|images|songs|documents)(?:\s+(?:away|out))?", re.I
)


def _throw_many(said: str, rows: list, s) -> str:
    """"Delete the two blurry pictures": every one with that word in its name,
    one after the other, since the rest moves up."""
    if (m := _THROW_MANY.fullmatch(said)) is None:
        return ""
    fits = [r for r in rows if restraint.words(m["what"]) and restraint.words(m["what"]) <= restraint.words(re.sub(r"[._-]", " ", r[1]))]
    fits = list({r[1]: r for r in reversed(fits)}.values())[::-1]  # its other cells have the name too
    gone = sum(line.startswith("press delete") for line in s.ran)
    if not gone and (len(fits) < 2 or len(fits) > 10 or m["n"] and _n(m["n"]) != len(fits)):
        return ""
    if not fits:
        return _done("They are in the Recycle Bin.")
    if gone >= 10 or m["n"] and gone >= _n(m["n"]):
        return ""
    return f'click {fits[0][2]} {fits[0][3]} "{fits[0][1]}"\npress delete\nlook'


_SEVERAL = re.compile(rf"(?P<do>delete|remove|trash|bin|throw\s+(?:away|out)|get\s+rid\s+of|copy|cut|select)\s+(?:both\s+)?(?:(?:the\s+)?(?:files?|folders?)\s+(?:called\s+)?)?(?P<all>\S.*?(?:\s*,\s*(?:and\s+)?|\s+and\s+).*\S)", re.I)


# "Bin the budget, we've redone it all anyway"
_A_REASON = re.compile(r"(?:,|\band)\s+(?:(?:because|since|as|so)\s+)?(?:(?:i|we|he|she|it|they|you)(?:'\w+)?\s+\w|(?:that|there)(?:'s|\s+is|\s+was)\s)", re.I)


def _several(said: str, rows: list, s) -> str:
    """"Delete the song and the letter": all of them, or none."""
    if (m := _SEVERAL.fullmatch(said)) is None or _only(m["all"], rows, frozenset({"row", "cell"})) or _A_REASON.search(m["all"]):
        return ""  # "delete salt and pepper": that is one file
    names = [n for n in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", m["all"]) if n]
    away = m["do"].lower() not in ("copy", "cut", "select")
    gone = sum(line.startswith("press delete") for line in s.ran)
    clicks = [_picked(re.sub(r"(?i)^(?:the|my)\s+", "", n), rows, s) for n in names[gone if away else 0 :]]
    if away and gone and not clicks:
        return _done("They are in the Recycle Bin.")
    if not clicks or None in clicks or len({c[0] for c in clicks}) < len(clicks) or restraint.plain(s.title).startswith("recycle bin"):
        return f"say {quote('I do not see all of them here, so nothing was done.')}\n" + _done("Nothing was done.") if away and not gone and any(clicks) else ""
    if away:
        if not all(_surely(n, c[0]) for n, c in zip(names[gone:], clicks)):
            return ""
        return "\n".join([*clicks[0], "press delete", "look"])
    more = ["hold ctrl", *[c[0] for c in clicks[1:]], "release ctrl"]
    keys = {"copy": ["press ctrl+c"], "cut": ["press ctrl+x"]}.get(m["do"].lower(), [])
    return "\n".join([*clicks[0], *more, *keys, _done("Done.")])


_OPEN_NTH = re.compile(r"(?:open|play|show\s+me)\s+(?:up\s+)?(?P<what>the\s+(?:first|second|third|fourth|fifth|last)\s+(?:file|one|folder|picture|photo|document))", re.I)
_OPEN_FOLDER = re.compile(r"(?:open|go\s+(?:in)?to|show\s+me)\s+(?:up\s+)?(?:the|my)\s+(?P<what>\S.*?)\s+folder", re.I)
_KINDS = tuple((re.compile(a, re.I), re.compile(rf"\.(?:{b})$", re.I)) for a, b in (
    (r"(?:spreadsheet|workbook|excel (?:file|sheet))", "xlsx?|xlsm|csv|ods"), (r"(?:presentation|slide\s?show|slides|powerpoint(?: file)?)", "pptx?|odp"),
    (r"(?:word (?:file|document)|document)", "docx?|odt|rtf"), (r"pdf(?: file)?", "pdf"), (r"(?:picture|photo|image|pic)", "jpe?g|png|gif|heic|webp|bmp"),
    (r"(?:song|recording|sound)", "mp3|wav|m4a|flac|ogg"), (r"(?:video|movie|film)", "mp4|mov|mkv|avi|webm"), (r"(?:text file|note)", "txt|md"), (r"zip(?: file)?", "zip|7z|rar"),
))  # fmt: skip
_OPEN_KIND = re.compile(rf"(?:open|show\s+me|get|play)\s+(?:up\s+)?(?:the|that|my|this)\s+(?:file\s+)?(?P<what>{'|'.join(w.pattern for w, _ in _KINDS)})(?:\s+file)?", re.I)
_OPEN_ONE = re.compile(r"(?:open|show\s+me|play)\s+(?:up\s+)?the\s+(?P<what>(?!(?:first|second|third|fourth|fifth|last|next|other|same|top|big|small|new|old)\b)\S.*?)\s+one", re.I)
_PLAY_FILE = re.compile(r"play\s+(?:the|that|my)\s+(?P<what>song|recording|video|movie|(?:\S+\s+){1,4}(?:song|recording|video|movie))", re.I)
_SOUNDS = re.compile(r"\.(?:mp3|wav|m4a|flac|ogg|mp4|mov|mkv|avi|webm)$", re.I)


_OPEN_MIDDLE = re.compile(r"(?:open|play|show\s+me)\s+(?:up\s+)?the\s+(?:middle\s+(?:file|one|folder|picture|photo|document)|(?:file|one|folder|picture|photo|document)\s+(?:that's\s+)?in\s+the\s+middle)", re.I)


def _open_here(said: str, rows: list, s) -> str:
    """A file or folder of the open folder, by where it stands or by its kind."""
    row = None
    if _OPEN_MIDDLE.fullmatch(said):
        there = sorted((r for r in _that_kind(said, rows) if r[0] in ("row", "cell") and r[1].strip()), key=lambda r: (r[3], r[2]))
        return f'double {there[len(there) // 2][2]} {there[len(there) // 2][3]} "{there[len(there) // 2][1]}"\n' + _done("Opened it.") if len(there) % 2 and len(there) > 1 else ""
    if (m := _OPEN_KIND.fullmatch(said)) and not s.in_browser and (only := _of_kind(m["what"], rows)):
        return f'double {only[2]} {only[3]} "{only[1]}"\n' + _done("Opened it.")
    if (m := _OPEN_ONE.fullmatch(said)) and not s.in_browser and (row := _picked(m["what"], rows, s)):
        return row[0].replace("click", "double", 1) + "\n" + _done("Opened it.")
    if restraint.from_the_end(said) is not None and s.app == "explorer":
        row = _picked(said, _that_kind(said, rows), s)
    elif m := _OPEN_NTH.fullmatch(said):
        row = _picked(m["what"], _that_kind(said, rows), s)
    elif m := _OPEN_FOLDER.fullmatch(said):
        only = _only(m["what"], _that_kind("folder", rows), frozenset({"row", "cell"}))
        row = only and [f'click {only[2]} {only[3]} "{only[1]}"']
    elif m := _PLAY_FILE.fullmatch(said):
        fits = [r for r in rows if _SOUNDS.search(r[1].strip())]
        name = re.sub(r"(?i)\s*\b(?:song|recording|video|movie)$", "", m["what"])
        fits = [r for r in fits if restraint.words(name) <= restraint.words(re.sub(r"[._-]", " ", r[1]))]
        row = [f'click {fits[0][2]} {fits[0][3]} "{fits[0][1]}"'] if len({r[1] for r in fits}) == 1 else None
    return row[0].replace("click", "double", 1) + "\n" + _done("Opened it.") if row else ""


_PICKED_ONE = re.compile(r"\b(?:the|this|that)\s+(?:highlighted|selected|marked|blue)\s+(?:one|file|folder|item|thing|picture|photo|document)\b|\b(?:the|this|that)\s+(?:one|file)\s+(?:that's\s+|that\s+is\s+|i've\s+)(?:highlighted|selected|marked|picked)\b", re.I)
# "Get rid of the two with numbers after them": Catalogue (1).pdf, Catalogue (2).pdf
_NUMBERED = re.compile(
    r"(?:delete|remove|bin|trash|throw\s+out|throw\s+away|get\s+rid\s+of|chuck(?:\s+out)?)\s+(?:(?:the|all|both|those)\s+)+(?:(?P<n>two|three|four)\s*)?(?:(?:ones?|files?)\s*)?(?:(?:with|that\s+have|that've\s+got)\s+(?:the\s+|an?\s+)?(?:numbers?|brackets)(?:\s+(?:after|in|on|behind|at\s+the\s+end\s+of|next\s+to)\s+(?:them|it|the\s+names?|their\s+names?|brackets|the\s+end))*|(?:extra\s+)?(?:copies|duplicates|doubles))(?:\s*,.*|\s+(?:the\s+(?:plain|other|original|one)|and|but|just|not)\b.*)?", re.I
)
_A_COPY = re.compile(r"\s?\((?:copy\s?)?\d{1,3}\)(?=\.\w{1,5}$|$)|\s-\scopy(?:\s\(\d+\))?(?=\.\w{1,5}$|$)", re.I)


def _throw_copies(m: re.Match, rows: list, s) -> str:
    """The files with a number behind their name, one after the other; the
    plain one stays. Only when it is there as well."""
    names = {r[1]: r for r in rows}
    copies = [r for n, r in names.items() if _A_COPY.search(n)]
    if not copies:
        return _done("They are in the Recycle Bin.") if s.ran else ""
    n = {"two": 2, "three": 3, "four": 4}.get((m["n"] or "").lower())
    if not s.ran and n not in (None, len(copies)) or not all(any(_A_COPY.sub("", c[1]) == other for other in names) for c in copies) or len(s.ran) > 40:
        return f"say {quote('I am not sure which ones you mean. Tell me their names.')}\n" + _done("Nothing was deleted.") if not s.ran else ""
    row = copies[0]
    return f'click {row[2]} {row[3]} "{row[1]}"\npress delete\nlook'


_EMPTY_ONES = re.compile(r"(?:delete|remove|get\s+rid\s+of|bin|trash|throw\s+(?:out|away))\s+(?:the|that|any|all(?:\s+the)?|every)\s+empty\s+(?:folders?|files?|ones?)", re.I)


# What is done with "it" in a folder where nothing is picked.
_JUST_IT = re.compile(
    rf"(?P<do>open|delete|remove|trash|bin|throw\s+(?:away|out)|get\s+rid\s+of|copy|cut|move|duplicate|print|send|share|e-?mail|forward|zip|compress|edit|play|rename)\s+{_IT}(?:\s+(?:to|in|into|as|up|away|out|now|for|please)\b.*)?"
    rf"|(?P<do2>throw|call|name)\s+{_IT}\s+\S.*", re.I
)


_WHICH_ONE = 'say "Which one? Say its name."\ndone "Nothing was done."'


def _which_file(said: str, rows: list, s) -> str:
    """Nothing is picked: the one spoken of a moment ago, or it asks. The
    model had taken any of them, and thrown it out."""
    files = list({r[1]: r for r in rows if r[0] == "row" and r[1].strip()}.values())
    m = _JUST_IT.fullmatch(said)
    if m is None or s.app != "explorer" or s.ran or not files or _picked(None, rows, s) is not None:
        return ""
    spoken = restraint.words(f"{s.did} {s.before}")
    near = [r for r in files if (w := restraint.words(_bare_name(r[1]))) and w <= spoken]
    marked = [r for r in files if s.typing in ("row", "cell") and restraint.plain(r[1]) == restraint.plain(s.typing_in)]
    one = near or marked or (files if len(files) == 1 else [])
    do = " ".join((m["do"] or m["do2"]).lower().split())
    if not near and do in ("rename", "call", "name"):
        return ""  # F2 opens a box for the one they picked by hand, and none for nothing
    if len(one) != 1:
        return _WHICH_ONE
    if not near and do in ("delete", "remove", "trash", "bin", "throw away", "throw out", "throw", "get rid of", "move", "cut"):
        return f"say {quote(f'Do you mean {one[0][1]}? Say {do} {_bare_name(one[0][1])}.')}\n" + _done("Nothing was done.")
    s.picked = tuple(one[0][1:])
    return ""


def _files(said: str, s) -> str:
    """The files of an open folder, or of the desktop. What is thrown out goes
    to the Recycle Bin, never past it."""
    if s.app not in ("", "explorer"):
        return ""
    # The folders at the side are no files: Delete there throws the whole folder out.
    rows = [r for r in s.rows if r[0] in ("row", "cell") and restraint.plain(r[1]) not in _OF_WINDOWS]
    if (m := _PICKED_ONE.search(said)) and s.typing in ("row", "cell"):  # "delete the highlighted one"
        marked = [r for r in rows if restraint.plain(r[1]) == restraint.plain(s.typing_in)]
        if marked and re.match(r"(?:open|show|play)\b", said, re.I):
            return f'double {marked[0][2]} {marked[0][3]} "{marked[0][1]}"\n' + _done("Opened it.")
        said = said[: m.start()] + f"the {marked[0][1]}" + said[m.end() :] if marked else said
    if s.app == "explorer" and (m := _NUMBERED.fullmatch(said)):
        return _throw_copies(m, rows, s)
    if which := _which_file(said, rows, s):
        return which
    if m := _RENAME.fullmatch(said) or _CALL_IT.fullmatch(said):
        new = m["new"].strip(' "\'.')
        if new and not m.groupdict().get("old") and s.app == "explorer" and _picked(None, rows, s) is None:
            # What they picked themselves: with nothing picked, F2 opens no box.
            if not s.ran:
                return "press f2\nlook"
            return f"press ctrl+a\ntype {quote(new)}\npress return\n" + _done(f"It is called {new} now.") if s.typing == "field" and len(s.ran) == 1 else _WHICH_ONE if len(s.ran) == 1 else ""
        if new and (start := _picked(m.groupdict().get("old"), rows, s)) is not None:
            return "\n".join([*start, "press f2", f"type {quote(new)}", "press return", _done(f"It is called {new} now.")])
        if new and s.app == "explorer" and not s.ran and nowhere_here(m.groupdict().get("old") or "", rows):
            return _not_here(m["old"], "renamed")
        return ""
    if _EMPTY_ONES.fullmatch(said) and s.app == "explorer" and not s.ran:
        return 'answer "I cannot see from here which folder is empty. Tell me its name."'
    if _HOW_MANY.fullmatch(said) and s.app == "explorer" and not s.ran:
        there = list(dict.fromkeys(r[1].strip() for r in rows if r[0] == "row" and r[1].strip()))
        if 0 < len(there) < 16:
            says = f"There {'is one thing' if len(there) == 1 else f'are {len(there)} things'} in this folder: {', '.join(re.sub(r'[.][A-Za-z0-9]{2,5}$', '', n) for n in there)}."
            return f"answer {quote(says)}\n" + _done("Answered.")
    if _THROW_ALL.fullmatch(said) and s.app == "explorer":
        return f"say {quote('Which files? Tell me their names, one after the other.')}\n" + _done("Nothing was deleted.")
    if _OPEN_IT.fullmatch(said) and s.picked and (start := _picked(None, rows, s)):
        return start[0].replace("click", "double", 1) + "\n" + _done("Opened it.")
    if m := _THROW.fullmatch(said):
        if restraint.plain(s.title).startswith("recycle bin"):
            return ""  # there it is for good
        if many := _throw_many(said, rows, s) or _several(said, rows, s):
            return many
        if re.search(r",|\band\b", m["what"] or "") and _SEVERAL.fullmatch(said) and not _only(m["what"], rows, frozenset({"row", "cell"})):
            return ""  # never one of two
        if (start := _picked(m["what"], _that_kind(said, rows), s)) is None:
            return _not_here(m["what"], "deleted") if s.app == "explorer" and not s.ran and m["what"] and nowhere_here(m["what"], rows) else ""
        if m["what"] and not _surely(m["what"], start[0]):
            name = start[0].split('"')[1]
            return f"say {quote(f'Do you mean {name}? Say delete {_bare_name(name)}.')}\n" + _done("Nothing was deleted.")
        return "\n".join([*start, "press delete", _done("It is in the Recycle Bin.")])
    if s.app == "explorer" and (m := _TAKE_ALL.fullmatch(said)):
        names = list({r[1]: r for r in rows if _file_name(r[1])})
        keys = {"copy": ["press ctrl+c"], "cut": ["press ctrl+x"]}.get(m["do"].lower(), [])
        if names and (m["all"] or len(names) == 2):
            return "\n".join(["press ctrl+a", *(f"press {k.split()[1]}" for k in keys), _done("Done.")])
        return ""
    if some := _several(said, rows, s) or _open_here(said, rows, s):
        return some
    if (m := _SEVERAL.fullmatch(said)) and not _only(m["all"], rows, frozenset({"row", "cell"})):
        return ""  # never one of two
    if m := _TAKE.fullmatch(said):
        if (start := _picked(m["what"], rows, s)) is not None:
            keys = {"copy": ["press ctrl+c"], "cut": ["press ctrl+x"]}.get(m["do"].lower(), [])
            return "\n".join([*start, *keys, _done("Done.")])
        if s.app == "explorer" and not s.ran and m["what"] and nowhere_here(m["what"], rows):
            return _not_here(m["what"], "copied" if m["do"].lower() == "copy" else "changed")
        return ""
    if m := _PROPS.fullmatch(said):
        if (start := _picked(m["what"], rows, s)) is not None:
            return "\n".join([*start, "press alt+return", _done("Here are its properties.")])
        return ""
    if s.app != "explorer":
        return ""
    if (m := _DUPLICATE.fullmatch(said)) and (start := _picked(m["what"], _that_kind(said, rows), s)) is not None:
        return "\n".join([*start, "press ctrl+c", "press ctrl+v", _done("The copy is there.")])
    if s.app == "explorer" and (m := _ICONS_SIZE.fullmatch(said)):  # "make the pictures bigger"
        return f"press ctrl+shift+{2 if m['up'] else 4}\n" + _done("They are bigger now." if m["up"] else "They are smaller now.")
    if s.app == "explorer" and (m := _VIEW.fullmatch(said)) and (m["size"] or re.search(r"(?i)\b(?:as|to|in|into|view)\b", said)):  # "show me the list" may be a file
        n = {"extra large": 1, "huge": 1, "large": 2, "big": 2, "medium": 3, "small": 4, "list": 5, "details": 6, "tiles": 7}[" ".join((m["size"] or m["how"]).lower().split())]
        return f"press ctrl+shift+{n}\n" + _done("They look different now.")
    if m := _NEW_FOLDER.fullmatch(said):
        name = (m["name"] or m["name2"] or "").strip(' "\'.')
        return "\n".join(["press ctrl+shift+n", *([f"type {quote(name)}", "press return"] if name else []), _done("The folder is there.")])
    if _UP.fullmatch(said):
        return _press("alt+up", "Up one folder.")
    if _BACK.fullmatch(said):
        return _press("alt+left", "Back.")
    if m := _SORT.fullmatch(said):
        by = {"date": "date modified", "kind": "type"}.get(m["by"].lower(), m["by"].lower())
        head = [r for r in s.rows if r[0] in ("button", "cell", "header", "tab", "text") and restraint.plain(r[1]) == by]
        return f'click {head[0][2]} {head[0][3]} "{head[0][1]}"\n' + _done(f"Sorted by {by}.") if len(head) == 1 else ""
    if m := _SEARCH_HERE.fullmatch(said):
        box = [r for r in s.rows if r[0] in ("field", "combobox") and restraint.plain(r[1]).startswith("search")]
        if len(box) == 1 and not re.fullmatch(r"(?:it|this|that|them|something|him|her)", m["what"], re.I) and not re.search(r"\b(?:online|internet|web|google|youtube|wikipedia|amazon)\b", said, re.I):
            return f'click {box[0][2]} {box[0][3]} "{box[0][1]}"\ntype {quote(m["what"])}\npress return\n' + _done(f"Searched for {m['what']}.")
    return ""


# On the desktop and at the side of every folder window.
_OF_WINDOWS = frozenset(
    "recycle bin|this pc|home|gallery|onedrive|network|linux|control panel|quick access|desktop|documents|downloads|pictures|music|videos".split("|")
)


# "That song's been in here for a year. Get rid of it."
_SPOKE_OF = re.compile(
    r"\W*(?:oh\W+|well\W+|so\W+)?(?:this|that|the|my)\s+(?P<what>(?!(?:folder|window|page|computer|one|thing)\b)[\w-]+(?:\s[\w-]+){0,3}?)(?:'s|\s+(?:is|isn't|has|hasn't|was|wasn't|shouldn't|should|doesn't|does|needs|belongs|goes|looks|can|must|got|keeps))\b[^.!?;]*[.!?;,]\s+"
    r"(?P<do>(?:(?:please|can\s+you|could\s+you|so|just|and|now)\s+)*(?:get\s+rid\s+of|delete|remove|move|rename|open|put|throw|bin|copy|trash|chuck|toss|stick|drag|drop))\s+(?:it|that|this)\b(?P<rest>.*)", re.I | re.S
)


_FIND_OPEN = re.compile(
    r"(?:(?:please|can\s+you|could\s+you|will\s+you|would\s+you|just|now|so|ok|okay|right)[\s,]+)*(?:find|look\s+for|look\s+up|get|dig\s+out|track\s+down|where's|where\s+is|search\s+for)\s+(?:me\s+)?(?:the|my|that)\s+"
    r"(?P<what>[\w'-]+(?:\s[\w'-]+){0,3}?)(?:\s+file)?(?:\s+for\s+me)?\s*[,.;]?\s+(?:(?:and|then|please|can\s+you|could\s+you|just)\s+)*open\s+(?:it|that)(?:\s+(?:up|please|for\s+me|now))*(?:\s*[,.;]\s+(?:i|i'm|i've|it's|we|we're)\b[^.!?]*)?[.!?]*", re.I
)


# "I can never find anything in here, put them in ABC order"
_ABC = re.compile(
    r"(?:.*[,.;]\s+)?(?:(?:so|and|please|can\s+you|could\s+you|just)\s+)*(?:put|sort|arrange|order|get|list|show)\s+(?:me\s+)?(?:(?:them|these|those|it|everything|this|(?:the|my|all\s+the|these)\s+(?:files|folder|things|pictures|photos|documents))\s+)?(?:all\s+)?"
    r"(?:(?P<abc>(?:in(?:to)?\s+|by\s+)?(?:the\s+)?(?:abc|a\s+to\s+z|a\s?-\s?z|alphabetic(?:al)?|alphabet)(?:\s+order)?|alphabetically|in\s+order\s+of\s+(?:the\s+)?names?)|(?:with\s+)?(?:the\s+)?(?:newest|latest|most\s+recent)(?:\s+(?:ones?|files?))?\s+(?:first|at\s+the\s+top|on\s+top))", re.I
)


def name_the_file(said: str) -> str:
    """"It" is the file the sentence before was about. "Find the reading list
    and open it" is about a file that may be in another folder."""
    if (m := _FIND_OPEN.fullmatch(said.strip())) and not re.search(r"(?i)\b(?:folder|video|page|site|website|tab|email|app|calculator|settings|notepad|browser|chrome|" + "|".join(k for k in ("spreadsheet", "document", "pdf", "picture", "photo", "song")) + r")$", m["what"]):
        return f"open the {m['what']} file"
    from . import wordings

    if m := _ABC.fullmatch(said.strip().rstrip(" .!?")):
        return "sort by name" if m["abc"] else "sort by date"
    m = None if wordings.plainer(said) else _SPOKE_OF.fullmatch(said.strip())
    return f"{m['do']} the {m['what']}{m['rest']}" if m else said


def _of_kind(name: str, rows: list) -> tuple | None:
    """"The spreadsheet": the one file of that kind, when nothing is called so."""
    ends = next((ends for word, ends in _KINDS if word.fullmatch(name.strip())), None)
    if ends is None or _only(name, rows, frozenset({"row", "cell"})):
        return None
    fits = {r[1]: r for r in reversed(rows) if ends.search(r[1].strip())}
    return next(iter(fits.values())) if len(fits) == 1 else None


def _picked(name: str | None, rows: list, s) -> list[str] | None:
    """The click that selects the file that was named, or for "it" the one
    that was clicked last. None when it is not there just once."""
    if not name:
        named = [r for r in rows if s.picked and _bare_name(r[1]) == _bare_name(s.picked[0])]
        last = named[0] if len(named) == 1 else next((r for r in named if abs(r[2] - s.picked[1]) < 40 and abs(r[3] - s.picked[2]) < 40), None)
        return None if last is None else [f'click {last[2]} {last[3]} "{last[1]}"']
    name = re.sub(r"(?i)\s+(?:dot\s+)?(?:txt|docx?|xlsx?|pdf|jpg|png|mp3)$|(?<!first)(?<!second)(?<!third)(?<!fourth)(?<!fifth)(?<!last)\s+one$", "", name)
    if (n := _nth(name)) is not None:
        rows = sorted((r for r in rows if r[0] in ("row", "cell") and r[1].strip()), key=lambda r: (r[3], r[2]))
        return [f'click {rows[n][2]} {rows[n][3]} "{rows[n][1]}"'] if -len(rows) <= n < len(rows) else None
    name = re.sub(r"(?i)^(?:picture|photo|image|pic|video|file)\s+(?:of|about)\s+(?:the\s+|my\s+|an?\s+)?", "", name)
    kind = r"\s+(?:picture|photo|image|song|document|spreadsheet|presentation|video|text|letter|file|sheet|paper|slides|pdf|form)$"  # "the mug picture" is Mug.jpg
    if re.fullmatch(r"(?i)(?:the\s+|that\s+)?(?:one|file|picture|photo)\s+(?:(?:that's|that\s+is|with|called)\s+)?(?:(?:all|just|only|nothing\s+but|a\s+(?:load|bunch|string)\s+of|the|some)\s+)*(?:numbers|digits)", name):
        numbered = list({r[1]: r for r in reversed(rows) if r[0] in ("row", "cell") and (bare := re.sub(r"\.\w{2,5}$", "", r[1].strip())) and len(re.findall(r"\d", bare)) * 2 > len(re.sub(r"[\W_]", "", bare)) or re.match(r"(?i)(?:img|dsc|pxl|scan)[_-]?\d+", r[1])}.values())
        return [f'click {numbered[0][2]} {numbered[0][3]} "{numbered[0][1]}"'] if len(numbered) == 1 else None
    if (only := _of_kind(name, rows)) is not None:
        return [f'click {only[2]} {only[3]} "{only[1]}"']
    row = next((r for n in dict.fromkeys((name, re.sub(kind, "", name, flags=re.I))) if (r := _only(n, rows, frozenset({"row", "cell"})))), None)
    return None if row is None else [f'click {row[2]} {row[3]} "{row[1]}"']
