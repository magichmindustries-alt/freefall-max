"""Instant commands: a small English grammar matched before any model call.

    open <app or folder>       -> open "<name>"
    scroll up|down [N]         -> scroll X Y 0 DY   (N notches of 3 lines, default 3)
    scroll down a [full] page | page down | scroll up 2 pages | half a page
                               -> scroll X Y 0 DY   (a page is 85% of the frame height)
    next tab | previous tab    -> press control+tab | press control+shift+tab
    zoom in | zoom out         -> press cmd+= | press cmd+-   (ctrl on Windows and Linux)
    find | open the find bar | go back | go forward | reload | new tab | undo
    (and Spanish: buscar en esta página, atrás, adelante, recargar, nueva pestaña, deshacer)
                               -> press cmd+f | cmd+[ | cmd+] | cmd+r | cmd+t | cmd+z
                                  (ctrl+f, alt+left, alt+right, ctrl+r, ctrl+t, ctrl+z off macOS)
                                  all but undo only in a known browser (is_browser)
    copy | paste | cut | select all | save | redo   (and copiar, pegar, cortar,
    seleccionar todo, guardar, rehacer)
                               -> press cmd+c | cmd+v | cmd+x | cmd+a | cmd+s | cmd+shift+z
                                  (control and control+y off macOS)
    scroll to the top | go to the bottom (of the page)
                               -> press cmd+up | cmd+down   (control+home | control+end off macOS)
    switch windows | last window -> press cmd+tab   (alt+tab off macOS)
    close the tab | reopen the closed tab -> press cmd+w | cmd+shift+t (browser only)
    show the desktop | maximize -> press win+d | win+up   (Windows only)
    press | hit <key chord>    -> press <chord>
                                  ("the windows key and d", "page down", "hold shift and press end")
    scroll left | right        -> scroll X Y DX 0
    click | double | right | middle click   -> at the pointer
    type <text>                -> type "<text>"
    again | a little more      -> within 15 s of a scroll: the same scroll
                                  (a little more: half of it)
    another page | one more page -> the same scroll again within 15 s, else one page down

A match becomes ordinary command lines. The session runs them through the
safety gate and its mode (dry-run, background, drive) exactly like lines a
model wrote. Anything else, including a phrase that only looks like one of
these ("open the settings and turn on dark mode", "type a reply to Anna"),
returns None and goes to the model as before. No model, network or key is
needed for a match.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

from .brain import game
from .act.keys import MODIFIERS, parse_combo
from .platforms import resolve_platform
from .commands import MAX_TYPE_CHARS, quote
from .commands import MAX_OPEN_CHARS as MAX_LINK_CHARS
from .open_links import instant_link, link_error

REPEAT_WINDOW_S = 15.0
NOTCH_PX = 120  # one scroll notch: 3 lines of 40 px in screenshot space
DEFAULT_NOTCHES = 3
MAX_NOTCHES = 30
MAX_OPEN_CHARS = 60
PAGE_FRACTION = 0.85  # a page: this much of the frame height, so a little context stays
MAX_PAGES = 10

# Words that make a phrase a task for the model rather than an instant command.
_TASKY = re.compile(
    r"\b(and|then|in|into|on|onto|to|with|for|from|at|about|after|before|until|so|that|which|if)\b|[,;:!?]", re.I
)
_ARTICLE = re.compile(r"^(a|an|the|my|some|this|that|new)\b", re.I)
_OPEN_NAME = re.compile(r"^[\w .'&+~/-]+$")
# "Open wikipedia.org in my browser", "go to example.com", "visit bbc.co.uk":
# a web address opens in the default browser at once (`open "https://..."`).
# Only "open" also opens app and folder names (below).
_SITE_VERB = re.compile(r"(open(?:\s+up)?|go\s+to|visit|browse\s+to|navigate\s+to|pull\s+up)\s+(.+)", re.I | re.S)
_IN_BROWSER = re.compile(
    r"\s+(?:in|on|with|using)\s+(?:(?:my|the|a|your)\s+)?(?:web\s+)?"
    r"(?:browser|google\s+chrome|chrome|microsoft\s+edge|edge|firefox|safari|new\s+tab)[.!]?$",
    re.I,
)
_POLITE = re.compile(r"^(?:please\s+|hey\s+freefall[,\s]+|freefall[,\s]+|can you\s+|could you\s+)+", re.I)
# For trailing words (also app, folder and key below), match only the last
# separator and strip the rest. On a miss, \s+ retries at every space in a run.
_PLEASE_SUFFIX = re.compile(r"\splease[.!]*$", re.I)
_SCROLL = re.compile(
    r"^scroll\s+(up|down)(?:\s+(?:by\s+)?(\d{1,3})(?:\s+(?:times|notches|steps|lines))?|\s+(a\s+(?:little\s+)?bit|a\s+little|a\s+lot|more))?$",
    re.I,
)
# "Go down", "scroll back up", "a bit further down". Without a verb only right
# after a scroll: "down a bit" can be about the volume.
_SCROLL_ON = re.compile(
    r"^(?P<verb>(?:scroll|go)\s+)?(?:(?P<bit>a\s+(?:little\s+)?bit|a\s+little|slightly)\s+)?(?:(?:further|more|farther)\s+)?(?P<back>back\s+)?(?P<way>up|down)"
    r"(?:\s+(?P<tail>a\s+(?:little\s+)?bit(?:\s+(?:more|further))?|a\s+little(?:\s+(?:more|further))?|some(?:\s+more)?|more|further|a\s+lot))?(?:\s+(?:on\s+)?(?:the|this)\s+page)?$",
    re.I,
)
_NUM = {"a": 1, "one": 1, "1": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_PAGE_SCROLL = re.compile(
    r"^(?:scroll|go|move)\s+(up|down)\s+(?:by\s+)?"
    r"(?:(half)\s+(?:a\s+|of\s+a\s+)?|(a|one|two|three|four|five|\d{1,2})\s+(?:full\s+|whole\s+|entire\s+)?)"
    r"(?:page|screen)s?$",
    re.I,
)
_PAGE_KEY = re.compile(r"^page\s+(up|down)$", re.I)
_ANOTHER_PAGE = re.compile(r"^(?:another|one\s+more|next)\s+(?:full\s+)?(?:page|screen)$|^another(?:\s+one)?$", re.I)
_TAB = re.compile(r"^(?:(?:go|switch)\s+to\s+)?(?:the\s+)?(next|previous|prev)\s+tab$", re.I)
_ZOOM = re.compile(r"^zoom\s+(in|out)$", re.I)
# "Clear the drawings": the overlay's `clear` line, as the model would write
# it (a session whose client does not draw refuses it like any drawing).
_CLEAR_DRAWINGS = re.compile(
    r"^(?:clear|erase|remove|delete|wipe|hide|get\s+rid\s+of)\s+(?:all\s+)?(?:(?:of\s+)?(?:the|my|your|those|these|that)\s+)?"
    r"(?:drawings?|ink|marks|markings|annotations|doodles|scribbles)"
    r"(?:\s+(?:off|away))?(?:\s+(?:from|on)\s+(?:the|my)\s+screen)?$",
    re.I,
)
_CLICK = re.compile(r"^(?:(double|right|left|middle)[\s-]+)?click(?:\s+(?:here|there|it|that))?$", re.I)
_SIDEWAYS = re.compile(r"^scroll\s+(?:(?:over\s+)?to\s+the\s+)?(left|right)(?:\s+(a\s+(?:little\s+)?bit|a\s+little|a\s+lot|more))?$", re.I)
# "Hold shift and press end", "keep control down and hit c"
_HOLD_AND_PRESS = re.compile(r"^(?:hold|keep)\s+(?:down\s+)?(?:the\s+)?(?P<held>\S.*?)(?:\s+keys?)?(?:\s+down)?\s+(?:and|while(?:\s+you)?|then)\s+(?:you\s+)?(?:press|hit|tap|press(?:ing))\s+(?P<key>\S.*)$", re.I)
# Keys that have more than one word for a name.
_KEY_NAMES = (
    (r"windows(?:\s+(?:key|button))?|start\s+(?:key|button)", "cmd"), (r"page\s+up", "pageup"), (r"page\s+down", "pagedown"), (r"space\s+bar", "space"), (r"back\s+space", "backspace"),
    (r"(up|down|left|right)\s+arrow|arrow\s+(up|down|left|right)", ""), (r"print\s+screen", "printscreen"), (r"caps\s+lock", "capslock"), (r"volume\s+up", "volumeup"), (r"volume\s+down", "volumedown"),
)  # fmt: skip


_F_KEYS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}


def _one_word_each(chord: str) -> str:
    """"The windows key and d" as the names of the keys, one word each."""
    chord = re.sub(r"(?i)\bf[\s-]*(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|1[0-2]|[1-9])\b", lambda m: f"f{_F_KEYS.get(m[1].lower(), m[1])}", chord)
    for name, key in _KEY_NAMES:
        chord = re.sub(rf"\b(?:{name})(?:\s+(?:key|button))?(?![\w'])", lambda m, key=key: key or next(g for g in m.groups() if g), chord, flags=re.I)
    chord = re.sub(r"\s*\+\s*(?=\S)", " ", chord)
    return re.sub(r"(?<=\w)\s+(?:and|plus|then)\s+(?:the\s+)?(?=\S)", " ", chord, flags=re.I)
# Common app shortcuts, English and Spanish, by exact phrasing only: anything
# longer ("find Jev on this page", "go back to the inbox") goes to the model.
# Each is one key chord, so nothing is typed and no text field is involved.
_SHORTCUT_PHRASES = {
    "find": (
        r"find|find\s+(?:on|in)\s+(?:this\s+|the\s+)?page|(?:open|show)\s+(?:the\s+)?find(?:\s+bar)?"
        r"|search\s+(?:on\s+)?(?:this|the)\s+page"
        r"|abr[ea]\s+(?:la\s+)?barra\s+de\s+b[uú]squeda|buscar\s+en\s+(?:la|esta)\s+p[aá]gina"
    ),
    "back": r"(?:go\s+)?back|go\s+back\s+a\s+page|(?:ir\s+)?atr[aá]s|vuelve\s+atr[aá]s|volver(?:\s+atr[aá]s)?|regresar",
    "forward": r"go\s+forward|(?:ir\s+)?adelante|avanzar",  # a bare "forward" could mean an email
    "reload": (
        r"(?:reload|refresh)(?:\s+(?:the|this)\s+page)?"
        r"|(?:recarga|recargar|actualiza|actualizar)(?:\s+(?:la|esta)\s+p[aá]gina)?"
    ),
    "new_tab": r"(?:open\s+)?(?:a\s+)?new\s+tab|(?:abr[ea]\s+)?(?:una\s+)?nueva\s+pesta[nñ]a",
    "undo": r"undo(?:\s+(?:that|it|this))?|deshac(?:er|e)(?:\s+eso)?",
    # Editing and windows by voice alone (the keyboard's everyday chords).
    # "rido": how speech-to-text (lfm3-omni) hears a lone "redo".
    "redo": r"(?:redo|re[\s-]do|rido)(?:\s+(?:that|it|this))?|rehacer",
    "copy": r"copy(?:\s+(?:that|this|it|the\s+selection))?|copiar(?:\s+eso)?",
    "paste": r"paste(?:\s+(?:that|this|it))?|pegar(?:\s+eso)?",
    "cut": r"cut(?:\s+(?:that|this|it|the\s+selection))?|cortar(?:\s+eso)?",
    "select_all": r"select\s+(?:all|everything)(?:\s+(?:the\s+)?text)?|seleccionar\s+todo",
    "save": r"save(?:\s+(?:it|this|that|the\s+file|this\s+file|the\s+document|my\s+work))?|guardar(?:\s+el\s+archivo)?",
    "top": (
        r"(?:scroll|go|jump)\s+(?:(?:all\s+the\s+way|right|straight)\s+)?(?:back\s+)?(?:up\s+)?to\s+the\s+(?:very\s+)?(?:top|beginning|start)(?:\s+of\s+the\s+(?:page|document))?"
        r"|(?:(?:take|bring|get)\s+me\s+)?(?:back|all\s+the\s+way|(?:back\s+)?up|(?<=me\s))\s*(?:back\s+)?(?:up\s+)?to\s+the\s+(?:very\s+)?top(?:\s+of\s+the\s+(?:page|document))?"
        r"|(?:scroll|go)\s+(?:all\s+the\s+way|right)\s+(?:back\s+)?up|(?:scroll|go)\s+(?:back\s+)?up\s+all\s+the\s+way"
        r"|(?:the\s+)?top\s+of\s+the\s+(?:page|document)"
    ),
    "bottom": (
        r"(?:scroll|go|jump)\s+(?:(?:all\s+the\s+way|right|straight)\s+)?(?:back\s+)?(?:down\s+)?to\s+the\s+(?:very\s+)?(?:bottom|end)(?:\s+of\s+the\s+(?:page|document))?"
        r"|(?:(?:take|bring|get)\s+me\s+)?(?:back|all\s+the\s+way|(?:back\s+)?down|(?<=me\s))\s*(?:back\s+)?(?:down\s+)?to\s+the\s+(?:very\s+)?bottom(?:\s+of\s+the\s+(?:page|document))?"
        r"|(?:scroll|go)\s+(?:all\s+the\s+way|right)\s+(?:back\s+)?down|(?:scroll|go)\s+(?:back\s+)?down\s+all\s+the\s+way"
        r"|(?:the\s+)?bottom\s+of\s+the\s+(?:page|document)"
    ),
    "switch_window": r"(?:switch|change|swap)\s+(?:the\s+)?(?:windows?|apps?)|(?:the\s+|go\s+to\s+the\s+)?next\s+(?:window|app)|(?:go\s+(?:back\s+)?to\s+the\s+)?(?:last|previous|other)\s+(?:window|app)|switch\s+(?:back\s+)?to\s+the\s+(?:last|previous|other)\s+(?:window|app)|alt[\s-]*tab",
    "close_tab": r"close\s+(?:the\s+|this\s+)?tab",
    "reopen_tab": r"reopen\s+(?:the\s+)?(?:last\s+)?(?:closed\s+)?tab|open\s+the\s+(?:last\s+)?closed\s+tab",
    "show_desktop": (
        r"(?:show|open)\s+(?:me\s+)?(?:the\s+|my\s+)?desktop|go\s+to\s+(?:the|my)\s+desktop"
        r"|(?:minimi[sz]e|hide)\s+(?:all|everything|all\s+(?:of\s+)?(?:the\s+|my\s+)?windows|all\s+(?:the\s+)?apps)"
    ),
    "maximize": r"maximi[sz]e(?:\s+(?:it|this|the\s+window|this\s+window))?|make\s+(?:the|this|my)\s+window\s+(?:bigger|larger|full\s+size|fill\s+the\s+screen)",
}
_SHORTCUT = re.compile("^(?:" + "|".join(f"(?P<{name}>{rx})" for name, rx in _SHORTCUT_PHRASES.items()) + ")$", re.I)
# These keys mean something else outside a browser: cmd+r is Run in Xcode and
# Reply in Mail, cmd+[ outdents in code editors, cmd+t opens the Fonts panel
# in Mail, cmd+f finds in the source, not on a page. They run locally only
# when the app input goes to is a known browser; anywhere else (or when the
# brain does not know the app) the phrase goes to the model. Undo is global.
BROWSER_ONLY = frozenset({"find", "back", "forward", "reload", "new_tab", "close_tab", "reopen_tab"})
# Browser app names as the clients report them (macOS localizedName, the
# Windows and Linux target's name), lowercased, without ".exe".
_BROWSER_NAMES = frozenset(
    {
        "chrome",
        "msedge",
        "edge",
        "arc",
        "orion",
        "zen",
        "zen browser",
        "duckduckgo",
        "librewolf",
        "tor browser",
        "mullvad browser",
        "waterfox",
        "floorp",
        "vivaldi",
        "sigmaos",
        "dia",
        "comet",
        "thorium",
        "yandex",
        "whale",
        "naver whale",
        "epiphany",
        "gnome web",
        "konqueror",
    }
)
# Families with channels and editions: "Google Chrome Canary", "Firefox
# Developer Edition", "Safari Technology Preview", "Microsoft Edge Beta".
_BROWSER_FAMILY = re.compile(
    r"^(?:google\s+chrome|chromium|microsoft\s+edge|mozilla\s+firefox|firefox|safari|brave(?:\s+browser)?|opera)"
    r"(?:\s.*)?$"
)


def is_browser(app: str | None) -> bool:
    """True when `app` (a reported or target app name) is a known web browser."""
    if not isinstance(app, str):
        return False
    name = re.sub(r"\.exe$", "", app.strip().lower()).strip()
    return name in _BROWSER_NAMES or bool(_BROWSER_FAMILY.match(name))


def _shortcut_keys(name: str, platform: str | None) -> tuple[str, ...] | None:
    """The chord for `name` on `platform`; None where it has none (the
    phrase then goes to the model)."""
    os_name = resolve_platform(platform)
    mac = os_name == "macos"
    if name == "back":
        return ("cmd", "[") if mac else ("alt", "left")
    if name == "forward":
        return ("cmd", "]") if mac else ("alt", "right")
    if name == "redo":
        return ("cmd", "shift", "z") if mac else ("control", "y")
    if name == "top":
        return ("cmd", "up") if mac else ("control", "home")
    if name == "bottom":
        return ("cmd", "down") if mac else ("control", "end")
    if name == "switch_window":
        return ("cmd", "tab") if mac else ("alt", "tab")
    if name == "reopen_tab":
        return ("cmd" if mac else "control", "shift", "t")
    if name in ("show_desktop", "maximize"):
        # The Windows key's own shortcuts; elsewhere the model finds a way.
        if os_name != "windows":
            return None
        return ("cmd", "d") if name == "show_desktop" else ("cmd", "up")
    key = {
        "find": "f",
        "reload": "r",
        "new_tab": "t",
        "undo": "z",
        "copy": "c",
        "paste": "v",
        "cut": "x",
        "select_all": "a",
        "save": "s",
        "close_tab": "w",
    }[name]
    return ("cmd" if mac else "control", key)


_REPEAT = re.compile(
    r"^(?:(again|once\s+more|one\s+more\s+time|keep\s+going|keep\s+scrolling|scroll\s+more|more)"
    r"|((?:a\s+)?(?:little|tiny|bit|wee)(?:\s+bit)?\s+more))$",
    re.I,
)


class InstantError(ValueError):
    """A matched command that cannot run here; the message is for the user."""


@dataclass(frozen=True)
class Intent:
    kind: str  # open | scroll | press | click | type | repeat
    text: str = ""  # open: the name; type: the text
    keys: tuple[str, ...] = ()
    dx: int = 0
    dy: int = 0
    button: str = "left"
    count: int = 1
    scale: float = 1.0  # repeat: 1 = again, 0.5 = a little more
    pages: float = 0.0  # scroll: signed pages (down > 0); plan() turns it into pixels of the frame
    lines: tuple[str, ...] = ()  # dictate: the lines to run as they are
    typed: int = 0  # dictate: characters typed, for a later "scratch that"; -1: that can no longer be undone
    scratch: bool = False  # dictate: "scratch that"


def _quoted(s: str) -> str | None:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'“":
        return s[1:-1]
    if len(s) >= 2 and s[0] == "“" and s[-1] == "”":
        return s[1:-1]
    return None


def match(
    text: str,
    *,
    last_scroll: tuple[float, int, int] | None = None,
    now: float | None = None,
    platform: str | None = None,
    app: str | None = None,
) -> Intent | None:
    """The instant command `text` asks for, or None (send it to the model).

    `last_scroll` is (time, dx, dy) of the last scroll that ran in this
    session; "again" and "a little more" match only within 15 s of it.
    `platform` (session.create; None: the brain's own OS): zoom uses ctrl off macOS.
    `app` is the app input goes to (the target app, else the frontmost app
    the client reports; None: unknown). Find, back, forward, reload and new
    tab match only when it is a known browser (BROWSER_ONLY).
    """
    if not isinstance(text, str) or "\n" in text.strip() or len(text) > MAX_TYPE_CHARS + 16:
        return None
    if game.is_game(app, "minecraft") and game.lines(text):
        return None  # "press space" in a game is held for a moment (`brain.game`)
    # Do this before stripping sentence punctuation: a final dot or ! may
    # belong to the address. Keep multi-part requests on the planner path.
    request = _POLITE.sub("", text.strip())
    if please := _PLEASE_SUFFIX.search(request):
        request = request[: please.start()].rstrip().removesuffix(",")
    if match_open := _SITE_VERB.fullmatch(request):
        opens = match_open[1].lower().startswith("open")
        rest = match_open[2]
        # Only the end can name a browser: searching just that keeps a long
        # run of pasted spaces from costing quadratic time.
        tail = rest[-80:]
        if named := _IN_BROWSER.search(tail):
            rest = rest[: len(rest) - len(tail) + named.start()]
            opens = False  # a browser was named: a web address or nothing
        if _quoted(rest) is None and " dot " in f" {rest.lower()} ":
            # Speech: "wikipedia dot org".
            rest = re.sub(r"\s+dot\s+", ".", rest.strip(), flags=re.I)
        quoted = _quoted(rest)
        if quoted is not None or not any(c.isspace() for c in rest):
            link = instant_link(quoted or rest)
            # A dictated sentence ends in a full stop: "Open Amazon.com."
            # Retry an unquoted bare name without one trailing period, and
            # keep the result only when it is an https link to a host with a
            # real TLD. Quoted addresses and anything with a path, query or
            # fragment keep the period, which may belong to the address.
            # App names win: "Notes." and "Safari.app." are no host, so they
            # stay app names below. The retry runs before accepting a
            # scheme-like reading ("example.org:8443." reads as a scheme).
            if (
                quoted is None
                and rest.endswith(".")
                and not any(c in rest for c in "/#?")
                and (link is None or not link.startswith("https://"))
            ):
                retry = instant_link(rest[:-1])
                if retry is not None and retry.startswith("https://"):
                    link = retry
            if link and (opens or link.lower().startswith(("https://", "http://"))):
                return Intent("open", text=link)
    s = request.replace("’", "'").rstrip(" .!").strip()
    if not s:
        return None
    # Speech-to-text may end a short command with a comma ("Go to the bottom,"):
    # one, as one trailing "please" is stripped above.
    low = s.lower()
    if not please and low.endswith(","):  # "please" above already took its comma
        low = low[:-1].rstrip()
    # Split the verb on any whitespace run, not just a literal space: pasted
    # or dictated text may carry a tab or nonbreaking space after the verb
    # ("press\tcmd+t"), which must not send the command to the model (#422).
    verb_match = re.match(r"^(\S+)(?:\s+(.*))?$", s, re.S)
    if verb_match is None:
        return None
    verb = verb_match.group(1).lower()
    rest = (verb_match.group(2) or "").strip()

    # Quoted words are text to act on, never a shortcut ("search 'undo'").
    if not any(q in s for q in "\"'“”‘«»"):
        # Dictation and some keyboards send decomposed accents ("atra" plus a
        # combining acute), which the phrases below never match. Normalise
        # only this copy: the text that gets typed must stay as it was sent.
        m = _SHORTCUT.match(unicodedata.normalize("NFC", low).lstrip("¡¿").strip())
        if m and m.lastgroup:
            if m.lastgroup in BROWSER_ONLY and not is_browser(app):
                # Not here, and not as anything else either: "open the find
                # bar" must not become `open "find bar"`.
                return None
            keys = _shortcut_keys(m.lastgroup, platform)
            if keys is None:
                return None
            return Intent("press", keys=keys)

    if verb == "type" and rest:
        q = _quoted(rest)
        if q is not None:
            body = q
        else:
            # Unquoted: literal text only when it does not read like a task
            # ("type a reply to Anna" goes to the model; quote it to type it).
            body = rest
            if _ARTICLE.match(body) or _TASKY.search(body) or re.match(r"(?i)(?:out|up|down|in)\s+\S", body):
                return None  # "type out the alphabet"
        if not body or len(body) > MAX_TYPE_CHARS or "\n" in body or not body.isprintable():
            return None
        return Intent("type", text=body)

    if verb == "open" and rest:
        name = re.sub(r"^(the|my)\s+", "", rest, flags=re.I).strip()
        name = re.sub(r"\s(app|application)$", "", name, flags=re.I).strip()
        name = re.sub(r"\sfolder$", "", name, flags=re.I).strip()
        if (
            not name
            or len(name) > MAX_OPEN_CHARS
            or len(name.split()) > 4
            or not _OPEN_NAME.match(name)
            or _ARTICLE.match(name)
            or _TASKY.search(name)
            or name.lower() in {"tab", "window", "it", "this", "that", "up", "a new tab", "new tab"}
        ):
            return None
        return Intent("open", text=name)

    m = _SCROLL.match(low)
    if m:
        sign = 1 if m.group(1) == "down" else -1
        notches = DEFAULT_NOTCHES
        if m.group(2):
            notches = int(m.group(2))
            if not 1 <= notches <= MAX_NOTCHES:
                return None
        elif m.group(3):
            word = m.group(3)
            notches = 8 if "lot" in word else DEFAULT_NOTCHES if word == "more" else 1
        return Intent("scroll", dy=sign * notches * NOTCH_PX)

    m = _SCROLL_ON.match(low)
    just_now = last_scroll is not None and now is not None and 0 <= now - last_scroll[0] <= REPEAT_WINDOW_S
    if m and (m["verb"] or just_now) and not (low == "go up" and (app or "").lower().removesuffix(".exe") == "explorer"):  # there it is a folder up
        much = f"{m['bit'] or ''} {m['tail'] or ''}"
        notches = 8 if "lot" in much else 1 if re.search(r"bit|little|slightly", much) else DEFAULT_NOTCHES
        return Intent("scroll", dy=(1 if m["way"] == "down" else -1) * notches * NOTCH_PX)

    m = _PAGE_SCROLL.match(low)
    if m:
        sign = 1 if m.group(1) == "down" else -1
        if m.group(2):
            return Intent("scroll", pages=sign * 0.5)
        n = _NUM.get(m.group(3)) or int(m.group(3))
        if not 1 <= n <= MAX_PAGES:
            return None
        return Intent("scroll", pages=float(sign * n))

    m = _PAGE_KEY.match(low)
    if m:
        return Intent("scroll", pages=1.0 if m.group(1) == "down" else -1.0)

    if _ANOTHER_PAGE.match(low):
        if last_scroll is not None and now is not None:
            t, dx, dy = last_scroll
            if 0 <= now - t <= REPEAT_WINDOW_S and (dx or dy):
                return Intent("repeat", dx=dx, dy=dy)
        if low.startswith("another") and "page" not in low and "screen" not in low:
            return None  # a bare "another" means nothing without a scroll just before
        return Intent("scroll", pages=1.0)

    m = _TAB.match(low)
    if m:
        keys = ("control", "tab") if m.group(1) == "next" else ("control", "shift", "tab")
        return Intent("press", keys=keys)

    if _CLEAR_DRAWINGS.match(low):
        return Intent("draw", lines=("clear",))

    m = _ZOOM.match(low)
    if m:
        shortcut = "cmd" if resolve_platform(platform) == "macos" else "control"  # ctrl on Windows and Linux
        return Intent("press", keys=(shortcut, "=") if m.group(1) == "in" else (shortcut, "-"))

    if m := _SIDEWAYS.match(low):
        much = m[2] or ""
        return Intent("scroll", dx=(1 if m[1] == "right" else -1) * (8 if "lot" in much else 1 if re.search(r"bit|little", much) else DEFAULT_NOTCHES) * NOTCH_PX)

    if held := _HOLD_AND_PRESS.match(s):
        verb, rest = "press", f"{held['held']} {held['key']}"
    if verb in ("press", "hit") and rest:
        chord = re.sub(r"^(the\s+)", "", rest, flags=re.I)
        if resolve_platform(platform) == "windows":
            chord = _one_word_each(chord)
        chord = re.sub(r"\s(key|keys)$", "", chord, flags=re.I).strip()
        words = chord.replace("+", " ").split()
        if not words or len(words) > 5:
            return None
        keys = parse_combo("+".join(words))
        if keys is None or any(k not in MODIFIERS for k in keys[:-1]):
            return None  # "press enter and tab": one after the other
        return Intent("press", keys=tuple(keys))

    m = _CLICK.match(low)
    if m:
        modifier = m.group(1)
        if modifier == "double":
            return Intent("click", count=2)
        if modifier in ("right", "middle"):
            return Intent("click", button=modifier)
        return Intent("click")

    m = _REPEAT.match(low)
    if m and last_scroll is not None and now is not None:
        t, dx, dy = last_scroll
        if 0 <= now - t <= REPEAT_WINDOW_S and (dx or dy):
            return Intent("repeat", dx=dx, dy=dy, scale=0.5 if m.group(2) else 1.0)
    return None


def _scaled(v: int, k: float) -> int:
    """`v` times `k`, at least one 40 px line, same direction."""
    if not v:
        return 0
    return int(math.copysign(max(40, round(abs(v) * k)), v))


def _written(keys) -> str:
    """The keys as a line names them: what is "delete" in here is Backspace,
    and a line that says delete is the other key on Windows."""
    return "+".join("backspace" if k == "delete" else k for k in keys)


def plan(intent: Intent, width: int, height: int, pointer: tuple[int, int] | None = None) -> list[str]:
    """Command lines for `intent` on a frame of `width` x `height` pixels.

    `pointer` is the user's pointer in that frame's pixels, or None when it
    is unknown or outside the frame. Scrolls land at the pointer when known
    (the pointer then does not jump), else at the frame centre. A click
    needs the pointer.
    """
    if width <= 0 or height <= 0:
        raise InstantError("no screen frame yet")
    if pointer is not None and not (0 <= pointer[0] < width and 0 <= pointer[1] < height):
        pointer = None
    x, y = pointer if pointer is not None else (width // 2, height // 2)
    k = intent.kind
    if k == "scroll":
        dy = intent.dy
        if intent.pages:
            dy = int(math.copysign(max(NOTCH_PX, round(abs(intent.pages) * height * PAGE_FRACTION)), intent.pages))
        return [f"scroll {x} {y} {intent.dx} {dy}"]
    if k == "repeat":
        return [f"scroll {x} {y} {_scaled(intent.dx, intent.scale)} {_scaled(intent.dy, intent.scale)}"]
    if k == "press":
        return ["press " + _written(intent.keys)]
    if k in ("dictate", "draw"):
        return list(intent.lines)
    if k == "type":
        return ["type " + quote(intent.text)]
    if k == "open":
        if error := link_error(intent.text):
            raise InstantError(error)
        if len(intent.text) > MAX_LINK_CHARS:
            raise InstantError(f"open address exceeds {MAX_LINK_CHARS} characters")
        return ["open " + quote(intent.text)]
    if k == "click":
        if pointer is None:
            raise InstantError(
                "Point at what to click, then hold the talk keys and say “click”: "
                "the pointer is not over the screen Freefall sees."
            )
        if intent.count == 2:
            return [f"double {x} {y}"]
        return [f"click {x} {y}" + (f" {intent.button}" if intent.button != "left" else "")]
    raise InstantError(f"unknown instant command {k!r}")


_TO_AN_END = {("control", "home"): -30000, ("control", "end"): 30000}


def whole_page(intent: Intent, app: str | None, title: str, width: int, height: int) -> list[str]:
    """"Go to the top" on a web page or in a folder (Windows): the key alone
    only moves the caret when a search box has it, so the wheel goes all the
    way too. Not in a document or a sheet, where it would go past the end."""
    name = (app or "").lower().removesuffix(".exe")
    far = _TO_AN_END.get(intent.keys) if intent.kind == "press" else None
    if far is None or not (is_browser(name) or name in ("chrome", "msedge", "brave", "opera", "explorer")) or re.search(r" - Google (?:Docs|Sheets|Slides)\b", title):
        return []
    return [f"scroll {width // 2} {height // 2} 0 {far}"]


def pointer_in_frame(gx: float, gy: float, frame, displays: dict) -> tuple[int, int] | None:
    """Global Quartz point -> pixels of `frame`, or None when outside it.

    A cropped frame (target-app capture) carries `region` [x, y, w, h] in
    global points; a whole-display frame maps through its display's origin
    and size from `session.create`.
    """
    if not (isinstance(gx, (int, float)) and isinstance(gy, (int, float)) and math.isfinite(gx) and math.isfinite(gy)):
        return None
    region = frame.meta.get("region")
    if isinstance(region, list) and len(region) == 4 and all(isinstance(v, (int, float)) for v in region):
        ox, oy, w_pt, h_pt = region
    else:
        d = displays.get(frame.meta.get("display"))
        if not d:
            return None
        try:
            ox, oy = float(d["origin"][0]), float(d["origin"][1])
            w_pt, h_pt = float(d["width_pt"]), float(d["height_pt"])
        except (KeyError, IndexError, TypeError, ValueError):
            return None
    if not (w_pt > 0 and h_pt > 0):
        return None
    lx, ly = gx - ox, gy - oy
    if not (0 <= lx < w_pt and 0 <= ly < h_pt):
        return None
    return int(lx * frame.width / w_pt), int(ly * frame.height / h_pt)


# ---------------------------------------------------------------- dictation
# "start dictation": from then on everything said is typed where the cursor
# is, with no model and no "was that said to me?" check, until "stop
# dictation" (or "stop"). A few spoken edits are keys instead of words.
_DICTATION_ON = re.compile(
    r"^(?:(?:start|begin|turn\s+on)\s+(?:dictation|dictating|dictate\s+mode|dictation\s+mode)"
    r"|(?:dictation|dictate)(?:\s+mode)?(?:\s+on)?|take\s+dictation|start\s+typing\s+what\s+i\s+say)$",
    re.I,
)
_DICTATION_OFF = re.compile(
    r"^(?:(?:stop|end|finish|turn\s+off|cancel|exit|quit)\s+(?:the\s+)?(?:dictation|dictating|dictate\s+mode|dictation\s+mode)"
    r"|(?:dictation|dictate)(?:\s+mode)?\s+off|stop\s+typing|i'?m\s+done\s+dictating)$",
    re.I,
)
_DICTATED_KEYS = {
    "new line": ("return",),
    "next line": ("return",),
    "newline": ("return",),
    "press enter": ("return",),
    "new paragraph": ("return", "return"),
    "next paragraph": ("return", "return"),
    "tab key": ("tab",),
    "press tab": ("tab",),
    "backspace": ("backspace",),
}
_SCRATCH = re.compile(r"^(?:scratch|undo|delete|erase)\s+that$", re.I)
# "Scratch that" deletes the last dictated utterance with this many
# backspaces at most; a longer one is undone with the app's undo instead.
MAX_SCRATCH_CHARS = 300


def _plain(text: str) -> str:
    s = _POLITE.sub("", text.strip()).replace("’", "'")
    if please := _PLEASE_SUFFIX.search(s):
        s = s[: please.start()].rstrip().removesuffix(",")
    return s.rstrip(" .!,").strip()


def dictation(text: str) -> bool | None:
    """True for "start dictation", False for "stop dictation", else None."""
    if not isinstance(text, str) or len(text) > 80:
        return None
    s = _plain(text)
    if _DICTATION_ON.match(s):
        return True
    if _DICTATION_OFF.match(s):
        return False
    return None


# Signs that are said: "how are you question mark". The first group is hardly
# ever a word of the text; "period", "colon" and "dash" often are.
_MARKS = {
    "comma": ",", "question mark": "?", "exclamation mark": "!", "exclamation point": "!", "full stop": ".", "semicolon": ";", "semi colon": ";",
    "period": ".", "colon": ":", "dash": " -", "hyphen": "-", "new line": "\n", "newline": "\n", "new paragraph": "\n\n",
}  # fmt: skip
_NOT_AFTER = r"(?<!\ba )(?<!\ban )(?<!\bthe )(?<!\bthis )(?<!\bthat )(?<!\bone )(?<!\bno )(?<!\bany )(?<!\bmy )(?<!\bevery )(?<!\beach )(?<!\bwith )(?<!\byour )(?<!\bword )"
_SURE_MARKS = re.compile(
    _NOT_AFTER + r"\b(comma|question mark|exclamation (?:mark|point)|full stop|semi ?colon|new ?line|new paragraph)\b(?!\s+(?:after|before|between|of|in the|at the|here|there)\b)", re.I
)
_LIKELY_MARKS = re.compile(_NOT_AFTER + r"\b(period|colon|dash|hyphen)\b(?!\s+(?:of|in|after|before|between|cancer|for)\b)", re.I)


def spoken_marks(text: str) -> str:
    """"Hello comma how are you question mark" as it is written: "Hello, how
    are you?". "The period" and "a dash of salt" stay words: those signs
    count only at the end, or next to others that are certain."""
    sure = _SURE_MARKS.search(text) is not None
    if not sure and not re.search(r"\b(?:period|colon|dash|hyphen)\b", text, re.I):
        return text

    def sign(m):
        mark = _MARKS[" ".join(m[1].lower().split())]
        return f"\x00{mark}\x01"

    out = _SURE_MARKS.sub(sign, text)
    out = _LIKELY_MARKS.sub(lambda m: sign(m) if sure or not m.string[m.end() :].strip(" .!?") or re.match(r"[.,]?\s+[A-Z]", m.string[m.end() :]) else m[0], out)
    if "\x00" not in out:
        return text
    # The signs speech recognition put around the word are its own guess.
    out = re.sub(r"[\s,.;:]*\x00([^\x01]+)\x01[,.;:?!]*", lambda m: m[1], out)
    out = re.sub(r"\n +", "\n", out)
    return re.sub(r"((?:[.?!]|\n)\s*)([a-z])", lambda m: m[1] + m[2].upper(), out).strip(" ")


def dictated(text: str, platform: str | None = None, last: int = 0) -> Intent | None:
    """What one utterance types while dictating: the words, then a space so
    the next utterance joins on; "new line", "new paragraph" and "scratch
    that" as keys. None when there is nothing to type.

    `last` is how many characters the last dictated utterance typed:
    "scratch that" deletes exactly those with backspaces. An app's undo can
    take back more than that (Windows 11 Notepad undoes every sentence
    typed since the caret last moved), so undo is only the fallback when
    nothing typed is known."""
    if not isinstance(text, str):
        return None
    words = " ".join(text.split())
    low = _plain(words).lower()
    if low in _DICTATED_KEYS:
        keys = _DICTATED_KEYS[low]
        typed = -1 if "backspace" in keys else len(keys)
        return Intent("dictate", lines=tuple(f"press {k}" for k in keys), typed=typed)
    if _SCRATCH.match(low):
        if 0 < last <= MAX_SCRATCH_CHARS:
            return Intent("dictate", lines=("press backspace",) * last, scratch=True)
        keys = _shortcut_keys("undo", platform) or ("control", "z")
        return Intent("dictate", lines=("press " + _written(keys),), scratch=True)
    words = "".join(ch for ch in words if ch.isprintable())
    if not words:
        return None
    body = spoken_marks(words)
    body += "" if body.endswith("\n") else " "
    lines = []
    for i, part in enumerate(body.split("\n")):
        lines += ["press return"] * (i > 0) + ["type " + quote(part[j : j + MAX_TYPE_CHARS]) for j in range(0, len(part), MAX_TYPE_CHARS)]
    return Intent("dictate", text=words, lines=tuple(lines), typed=len(body))
