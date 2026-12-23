"""`confirm_for = "email"`: the few things that still ask before they run.

The user chose it: ask before an email goes out, and otherwise just do it. Two
more keep asking until they say otherwise, because nothing brings them back:
paying, and deleting for good. The rule reads what is really under the click
or has keyboard focus (the client names it, `ax.query` with `at` or `focus`),
never the task's words. The gate's deny rules stay as they are.
"""

from __future__ import annotations

import re

SEND = "Send this email?"
PAY = "Make this payment?"
DELETE = "Delete this for good?"
QUESTIONS = (SEND, PAY, DELETE)

# Mail apps by executable, and mail sites by their page title.
MAIL_APPS = frozenset({"olk", "outlook", "thunderbird", "hxoutlook", "hxmail", "mailspring", "mailclient", "mailbird"})
_MAIL_TITLE = re.compile(
    r"\b(?:gmail|outlook|(?:yahoo|proton|icloud|zoho|aol|yandex)[ !]*mail|fastmail|webmail|roundcube|e-?mail)\b"
    r"|[-|] mail\b|^mail\b",
    re.I,
)
# Bidi marks and other invisible characters sit around Gmail's shortcut hint.
_SENDS = re.compile(
    r"^\W*(?:send|schedule send|enviar|envoyer|senden|invia|verzenden|\u05e9\u05dc\u05d9\u05d7\u05d4|\u05e9\u05dc\u05d7)\b"
    r"(?!\s+(?:feedback|to\s+(?:kindle|(?:your\s+)?phone|(?:a\s+)?device)))",
    re.I,
)
_PAYS = re.compile(
    r"^\W*(?:(?:buy (?:it )?now|place (?:your |the |my )?order|order now|pay (?:now|with|and)|"
    r"(?:confirm|complete|submit|authorize|authorise)(?: (?:and|&) pay|\s+(?:(?:your|my|the)\s+)?(?:purchase|payment|order|transfer))|"
    r"(?:order|book|subscribe|donate|rent) (?:and|&) pay)\b(?:\W+[\w.,']+){0,5}|"
    r"(?:buy|rent|pay|donate|tip|order|purchase|subscribe|send|transfer)\b[^\d$\u00a3\u20ac]{0,14}[$\u00a3\u20ac]\s?\d.*|pay\s+[\d.,]+.*|"
    r"pay|purchase|buy|send (?:money|payment)|transfer (?:money|funds))\W*$",
    re.I,
)
_DELETES = re.compile(
    r"\b(?:delete|remove|erase) (?:\w+ )?(?:forever|permanently)\b|\bpermanently (?:delete|remove|erase)|"
    r"\bempty (?:the )?(?:trash|recycle bin|bin|junk|spam)\b|\berase (?:all|everything|disk|drive)\b|"
    r"\bfactory reset\b|\breset this pc\b|\bdelete (?:all|every)\b|\bclear browsing data\b|^\W*clear data\W*$|"
    r"\bdelete (?:(?:my|this|your|the) )?(?:[\w-]+ )?(?:account|repository|repo|database|project|workspace|profile)\b",
    re.I,
)
# Roles that are pressed for what they say. Typing in a field called "Send to"
# is no press.
_NOT_PRESSED = frozenset({"field", "document", "combobox", "slider", "window"})
_UNNAMED = frozenset({"", "group", "document", "window", "image", "text"})
_ABOUT_MAIL = re.compile(r"\b(?:send|reply|respond|forward|e-?mails?|mail)\b", re.I)


# Closing a window is never asked about, so it runs only for a task that says
# so: a model that lost its way once pressed alt+f4 to get out of a page.
NOT_ASKED_TO_CLOSE = "the user did not ask to close anything"
_CLOSES = re.compile(
    r"\b(?:clos(?:e|es|ing)|quit|exit|shut|leave(?! (?:it|that|this|them|everything|what|the (?:others?|rest|other \w+))\b)|(?<!the )(?<!very )end|kill|get rid|get out|dismiss|done with|cancel|stop(?! (?:there|at that|right there)\b))\b"
    r"|\b(?:control|ctrl|command|cmd)(?:\s+key)?(?:\s+(?:and|plus))?[\s+-]+(?:the\s+)?[wq]\b|\balt(?:\s+key)?(?:\s+(?:and|plus))?[\s+-]+f[\s-]*(?:4|four)\b", re.I  # the keys themselves
)


def asks_to_close(task: str) -> bool:
    """Whether the user's words may mean closing something. A task in another
    script cannot be read here, so it may."""
    return bool(_CLOSES.search(task or "")) or not (task or "").isascii()


def is_mail(app: str, window: str) -> bool:
    return (app or "").lower() in MAIL_APPS or bool(_MAIL_TITLE.search(window or ""))


def asks_for(under: dict | None, app: str, window: str, task: str = "") -> str:
    """The question to ask before pressing what is `under` the pointer or has
    focus, or "". `app` and `window`: the front ones, for when the client
    cannot name the spot itself. `task`: what the user asked, for a click."""
    under = under if isinstance(under, dict) else {}
    role, name = str(under.get("role") or ""), " ".join(str(under.get("name") or "").split())
    mail = is_mail(str(under.get("app") or app or ""), str(under.get("window") or window or ""))
    if role not in _NOT_PRESSED:
        if mail and _SENDS.match(name):
            return SEND
        if _PAYS.match(name):
            return PAY
        if _DELETES.search(name):
            return DELETE
    if mail and not name and role in _UNNAMED and _ABOUT_MAIL.search(task or ""):
        # A click on a mail page that does not say what is there, in a task
        # about an email: this may be its Send button.
        return SEND
    return ""


# Ctrl+Enter sends in Gmail and Outlook, Alt+S in Outlook.
SEND_CHORDS = (frozenset({"control", "return"}), frozenset({"cmd", "return"}), frozenset({"option", "s"}))


def chord_asks_for(keys: set[str], app: str, window: str) -> str:
    """The question for a shortcut that acts without a button."""
    if keys == {"forwarddelete"} and (app or "").lower().startswith("explorer") and re.match(r"recycle bin\b", window or "", re.I):
        return DELETE
    if is_mail(app, window) and any(c <= keys for c in SEND_CHORDS):
        return SEND
    if {"shift", "forwarddelete"} <= keys:
        return DELETE  # past the Recycle Bin
    return ""
