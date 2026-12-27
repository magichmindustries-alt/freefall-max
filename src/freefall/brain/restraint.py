"""Do what was asked, once, and nothing else (voice app on Windows).

A small local model asked "what next?" after every step nearly always answers
with one more click: told to click the channel's logo it also subscribed, and
told to save a video it saved it and then took that back. Its judgement cannot
be trusted with "am I finished?", so these plain rules hold it:

  one_step(task)          the request asks for one thing: once a turn did
                          something that showed on the screen, it is done
  not_asked(name, task)   a button that commits the user to something
                          (subscribe, like, buy, post, delete ...) is pressed
                          only when the request says so
  may_repeat(task)        the request may mean pressing the same thing again
"""

from __future__ import annotations

import re
from datetime import timezone

from . import clocks

_PARTS = re.compile(
    r"[;\n]|\bthen\b|\bafter (?:that|which)\b|\buntil\b|\bevery\b|\beach\b|\ball (?:of |the )|\bkeep (?!th)\w+ing\b|"
    r"\b(?:reply|respond|answer|send|compose|draft|fill|sign up|book|order|buy|make|create|find out|compare|check|set)\b|"
    # "Email Dana", and not "delete this email".
    r"(?<!\bthis )(?<!\bthe )(?<!\bthat )(?<!\bmy )(?<!\bfirst )(?<!\bsecond )(?<!\bthird )(?<!\blast )(?<!\btop )(?<!\bnext )(?<!\bopen )\b(?:email|e-mail|mail|message)\b|"
    r"\band (?!bread\b)(?:also |please |then )?(?:click|press|tap|open|go|search|look|find|type|write|play|pause|"
    r"subscribe|like|save|send|close|select|choose|copy|paste|scroll|read|tell|show|add|delete|turn|make|put|set|"
    r"download|watch|start|stop|mute|unmute|share|answer|reply|minimi[sz]e|maximi[sz]e|move|drag|draw|enter|submit|"
    r"create|print|rename|bookmark|check|change|switch)\b",
    re.I,
)
# Words that write something: what comes after them is text, not more steps.
_WRITES = re.compile(r"^\W*(?:please\s+)?(?:type|write|search(?: for)?|look up|google)\b", re.I)
_THEN = re.compile(r"\bthen\b|\band (?:then|press|click|send|save|open|play)\b", re.I)


def one_step(task: str) -> bool:
    """Whether the request asks for a single thing ("click the logo", "search
    for cats", "open notepad"). In a script or a language this cannot read, or
    with more than one part, it is not known to be."""
    task = " ".join((task or "").split())
    if not task or not task.isascii() or len(task) > 200:
        return False
    if _WRITES.match(task):
        return not _THEN.search(task)
    return not _PARTS.search(task)


# "Follow this channel", not "follow the link in the description".
_FOLLOW = r"\bfollow(?:ing|ed)?(?: (?:this|that|the|his|her|their|my|\w+'s))?(?: (?:channel|creator|guy|person|artist|page|account|user|him|her|them|\w+))?\W*$|\bfollow(?:ing)? (?:him|her|them|this|that)\b(?! (?:link|recipe|step|route|instruction))"

# What a press of the button commits the user to: the first word of its name,
# and the words in a request that ask for it.
_NUMBER = r"(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|fifty|hundred)"
_COMMITS: tuple[tuple[str, str], ...] = (
    (r"unsubscribe\b|subscribed\b", r"\bunsubscrib|\bsubscri|\bnotif"),
    (r"subscribe\b|join\b(?! (?:the )?meeting)", rf"\bsubscri|\bjoin|{_FOLLOW}|\bsign ?(?:me |us )?up"),
    (r"(?:un)?follow(?:ing)?\b", rf"\bunfollow|{_FOLLOW}"),
    (r"dislike\b", r"\bdislike|\bthumbs? down|\bdon'?t like"),
    (r"(?:un)?like\b(?! this (?:page|new))", r"(?<!would )(?<!'d )(?<!looks )(?<!look )(?<!sounds )(?<!something )(?<!anything )(?<!feels )(?<!feel )(?<!things )(?<!stuff )(?<!more )(?<!just )\b(?:un)?like\b(?! to\b| the (?:last|other|one)\b)|\bjust like (?:it|this|that)$|\b(?:un)?lik(?:ed|es|ing)\b|\bthumbs? up|\bheart"),
    # "Buy it" is one of it
    (r"(?:increase|decrease)(?: the)? quantity\b", rf"\b(?:quantity|number|amount|how many|more|less|fewer|another|extra|plus|minus|both|pair|couple|dozen|each|every|double|twice|up|down|off|\d+|{_NUMBER[3:-1]})\b|\badd (?:a|one)\b|\bone (?:for|too many)\b|\bjust (?:the )?one\b|\ba second\b|\bonly (?:want |need )?one\b"),
    (r"(?:compose|new (?:message|mail|e-?mail))$", r"\b(?:compose|new|e-?mails?|mails?|messages?|letter|note|writ\w*|send\w*|draft\w*|repl\w*|respon\w*|answer\w*|tell|ask|let|invite|thank|forward|share|contact)\b"),
    (r"mute\b(?! conversation)", r"\bmut|(?<!too )(?<!so )(?<!very )(?<!really )(?<!bit )quiet(?!er)|silen|\bsound|noise|\bhush|\bshh|\bshut|\baudio|\bvolume (?:off|to (?:zero|nothing))|\b(?:turn|switch) (?:it|that|this) off|\bkill"),
    (r"unmute\b", r"\bunmut|\bsound|\bmut|\bhear|\baudio|\bvolume|\bback on\b|\bon again\b|\bturn (?:it|that|this) (?:back )?on\b"),
    (r"chrome menu$|settings and more\b|customi[sz]e and control\b", r"\b(?:menu|dots|settings?|options?|history|downloads?|bookmark\w*|favou?rites?|print|zoom|extensions?|updat\w*|incognito|private|passwords?|cast|save|find|help|exit|quit|tabs?|windows?|more|install|clear|cookies|cache|sign|default|translate|browser|chrome|edge|profile|bigger|smaller|full ?screen)\b"),
    (r"back$", r"\b(?:back|previous|return|undo|before|earlier|last (?:page|one|site|video)|left|leave|exit|out of|inbox|list|home|start|other|again|close|wrong|cancel|quit|gone|was|were)\b"),
    (r"new tab$", r"\b(?:new|another|fresh|extra|blank|empty|second|separate|different|google|search|look|open(?= .*\b(?:tab|sites?|web\s?sites?|web|pages?|internet|online)\b))\b(?!.*\b(?!new|another|fresh|extra|blank|empty|second|separate|different|an?\b)\w+ tab\b)"),
    (r"(?:reload|refresh)(?: this page)?$", r"\b(?:re-?load|refresh|again|load\w*|stuck|frozen|blank|updat\w*|not work\w*|won'?t|broken|new(?:er|est)?|latest)\b"),
    (r"(?:repost|retweet)\b", r"\bre(?:post|tweet)|\bshare"),
    (r"(?:post|publish|comment|tweet)$", r"\b(?:post|publish|comment|tweet|write|say)"),
    (r"share\b", r"\bshar|\bsend"),
    (r"(?:reply|forward)\b", r"\b(?:reply|respon|answer|forward|write|tell|say|let \w+ know)"),
    (r"(?:send|submit)\b", r"\b(?:send|submit|reply|respon|answer|forward|tell|write|ask|finish|book|sign|let \w+ know)|"
     r"^\W*(?:please\s+)?(?:e-?mail|message|text)\b|\b(?:an?|the) (?:e-?mail|message|text) (?:to|that|saying)\b"),
    (r"buy(?: it)? now\b", r"\bbuy|purchas|(?<!\bin )(?<!\bthe right )\border(?!s? by\b)|\bpay|\bget me (?!to\b|back\b|in\b|into\b|out\b|there\b)|\bbook (?:a|an|me|us|it|this|that|two|the)\b"),  # "take me to the checkout" is not that
    (r"(?:buy|purchase|order|place (?:your |the )?order|pay|checkout|proceed to checkout|donate|tip|rent)\b", r"\bbuy|purchas|(?<!\bin )(?<!\bthe right )\border(?!s? by\b)|\bpay|check ?out(?! (?:this|that|these|those|what|how|who|my|his|her|their)\b)|\bdonat|\btip\b|\brent|\bget me (?!to\b|back\b|in\b|into\b|out\b|there\b)|\bbook (?:a|an|me|us|it|this|that|two|the)\b"),
    (r"add to (?:cart|basket|bag)\b", r"\b(?:cart|basket|bag|buy|order|purchas|(?:get|grab|fetch) (?:me|us)\b)"),
    (r"(?:delete|remove|erase|discard|trash|empty|clear all|clear history|uninstall|reset)\b", r"\b(?:delet|remov|eras|discard|trash|empty|clear|uninstall|reset|get rid|throw|take .*\b(?:off|out)|cancel\b|drop\b|ditch|chuck|toss|scrap|bin (?:it|that|this|them|those|these|the|my|both|all)\b|lose (?:it|that|this|the)\b)"),
    (r"minimi[sz]e$", r"\b(?:minimi|hid|away|aside|down|out of|get rid|clear|tid(?:y|ied)|mov|behind|see\b|show|desktop|small|shrink|disappear|back to|look at|off|leave)"),
    (r"(?:archive|report|block|mute conversation|unfriend)\b", r"\b(?:archiv|report|block|mute|unfriend|friend)"),
    (r"(?:sign|log) ?(?:out|off)\b|(?:shut down|restart|sleep|hibernate)$", r"\b(?:sign|log) ?(?:out|off)|\bshut|\brestart|\breboot|\bsleep|\bturn off"),
    (r"(?:sign ?up|create account|register|accept(?: all)?|agree|i agree|allow)\b", r"\b(?:sign|creat|regist|accept|agree|allow|cookie|yes\b|join)"),
    (r"(?:install|download|upload)\b", r"\b(?:install|download|upload|save|attach|add|update)|\bget\b(?! (?:me )?(?:to|back|in|into|out|rid|on|off|there|it (?:back|out|off|on|away))\b)"),
    (r"(?:save to playlist|save to|saved|add to (?:playlist|queue|list|wish ?list|favou?rites)|watch later|bookmark)\b", r"\b(?:sav|playlist|queue|list|favou?rit|later|bookmark|keep)"),
    (r"(?:call|start (?:a )?(?:video )?call|video call|hang up|leave meeting)\b", r"\b(?:call|ring|phone|dial|hang|leave|meet|video)"),
)
COMMITS = tuple((re.compile(r"^\W*(?:" + a + ")", re.I), re.compile(b, re.I)) for a, b in _COMMITS)


# "but don't subscribe", "without sending it": what the user does not want.
_NEGATED = re.compile(r"\b(?:i'll|i will|i can|let me|i want to|i'd rather)\s+(?:do|handle|sort(?: out)?|see to|take care of)\s+(?:the|all the|that)\s+(?:paying|payment|buying|ordering|sending|rest)\b[^.;]*|(?<!why )\b(?:do not|don'?t|never|without|not|no need to|need ?n'?t|should ?n'?t|rather not)\b(?! forget)[^,.;]*|\balready (?:\w+ed|bought|paid|sent)\b(?: \w+)?", re.I)


# "Go to the cart", "open my subscriptions", "show my orders": to look at it, so
# the button that does something to it is not the one.
_GOES = re.compile(r"(?:go(?: back)? (?:in)?to|take me(?: back)? to|open|show|see|view|check|look at|pull up|bring up|find|where(?:'s| is| are))\b", re.I)
_LOOKS_AT = tuple((re.compile(rf"\b(?:{a})\b", re.I), re.compile(rf"\W*(?:{b})\b", re.I)) for a, b in (
    (r"cart|basket|bag", r"add to|add all|remove|empty"),
    (r"subscriptions?", r"(?:un)?subscribe"),
    (r"likes|liked", r"(?:un|dis)?like"),
    (r"orders|purchases", r"buy|order (?:now|it|again)|purchase|place|pay|(?:proceed to )?checkout"),
    (r"trash|bin|spam|deleted", r"empty|delete|erase|remove|clear"),
    (r"saved|watch later|playlists?|wish ?list|favou?rites", r"save|add to|remove from"),
    (r"downloads", r"download"),
))  # fmt: skip


_ALL_OF_IT = re.compile(
    r"\b(?:all|everything|whole|entire|clear|empty|wipe|replace|rewrite|instead|start over|copy|cut|caps|capitals?|lower ?case|upper ?case|select|bold|italics?|underline|"
    r"font|size|colou?r|translate|shorter|longer|cent(?:er|re)|format|align|text|(?:control|ctrl)(?:\s+(?:and|plus))?[\s+-]+a)\b", re.I
)


def all_of_the_text(task: str) -> bool:
    """Whether the request is about all of what is written: only then is it
    all selected, because what comes next deletes or replaces it."""
    return _ALL_OF_IT.search(task or "") is not None


def refused(name: str, said: str) -> bool:
    """"... just in the cart, don't buy it": in the user's own words this
    button is one they said no to."""
    no = " ".join(_NEGATED.findall(said or ""))
    return bool(no) and any(a.match(" ".join((name or "").split())) and b.search(no) and not b.search(_NEGATED.sub(" ", said)) for a, b in COMMITS)


# "... but keep the rest": nothing to do.
THE_REST = re.compile(
    r"\s*,?\s*(?:(?:but|and)\s+)?(?:please\s+)?(?:just\s+)?(?:keep|leave|not|don'?t\s+(?:touch|delete))\s+(?:all\s+)?(?:of\s+)?(?:the|any)\s+(?:rest|others?|other\s+(?:ones?|two|three|four|five|\d|\w+\s+ones?))"
    r"(?:\s+(?:alone|there|where\s+(?:it\s+is|they\s+are)|as\s+(?:it\s+is|they\s+are)))?(?=\W*$)", re.I
)
_THROWS_OUT = re.compile(r"(?:delete|archive|remove|trash|move to (?:trash|bin)|report spam)\b", re.I)
_ANY_OF_THEM = re.compile(
    r"\b(?:all|every\w*|each|both|any|these|those|this|that|it|them|first|second|third|fourth|fifth|top|last|newest|latest|oldest|next|rest|others?|\d+|two|three|four|five)\b", re.I
)


def another_one(name: str, request: str, pressed: list[str]) -> bool:
    """"Delete the bank one and the library one": both are gone, and now a
    third is about to go that has no word of the request in it."""
    request = THE_REST.sub("", request)
    if not _THROWS_OUT.match(name or "") or not any(_THROWS_OUT.match(p) for p in pressed) or _ANY_OF_THEM.search(request):
        return False
    opened = next((p for p in reversed(pressed) if not _THROWS_OUT.match(p)), "")
    return bool(words(opened)) and not words(opened) & words(request)


_ONCE = re.compile(r"(?:like|dislike|(?:un)?subscribe|(?:un)?follow|repost|add to (?:cart|basket|bag|list|playlist|wish ?list|queue)|save|buy|place (?:your |the )?order)\b", re.I)
_OFTEN = re.compile(r"\b(?:again|twice|both|each|every|times|another|one more|un\s?like|undo|take (?:it|that) (?:off|back)|two of|more than once)\b", re.I)


def pressed_already(name: str, request: str, pressed: list[str]) -> bool:
    """"Put six in the basket and show me what that comes to": it went in, so
    it does not go in a second time while the page is still the same."""
    if not _ONCE.match(name or "") or _OFTEN.search(request or ""):
        return False
    for before in reversed(pressed):
        if plain(before) == plain(name):
            return True
        if not re.match(r"(?:increase|decrease|quantity|plus|minus|add one|remove one|[+\u2212-]$)", plain(before) or before):
            return False
    return False


_PART_OF_MAIL = re.compile(r"\b(?:take|remove|delete|drop|get\s+rid\s+of|cut|lose)\s+(?!(?:it|this|that|everything|all)\b)[^.!?]*?\b(?:off|from|out\s+of|in|on)\s+(?:this|the|my|that)\s+(?:e-?mail|message|mail|draft|reply)\b", re.I)


# "Stop it straight away, like, so it's ready": nothing to press.
_AFTER_LIKE = r"(?=\s*,(?!\s*(?:and\s+|then\s+)?(?:please|thanks|subscribe|share|save|pause|mute|play|comment|close|follow|skip)\b))"
LIKE_AS_FILLER = re.compile(rf"(?:,\s*(?:so\s+)?|\b(?:it's|was|is|be|i'm|so|um|uh),?\s+)like{_AFTER_LIKE}|^\s*like{_AFTER_LIKE}", re.I)


_KEEPS_THAT = re.compile(
    r"(?P<was>[^.!?]*?)[\s,.;!?\u2014-]+(?:(?:oh|um|uh|er|no|wait|sorry|actually|hang\s+on|hold\s+on|but)[\s,.]+)*(?:no|wait|sorry|actually|hang\s+on|hold\s+on)[\s,.]+"
    r"(?:(?:oh|um|uh|er|no|wait|please|i'll|let's|i'd\s+better|better|just)[\s,.]+)*(?P<how>(?:keep|leave)\s+(?:that|it|this|those|these|them|(?:the|my)\s+(?P<same>[\w'-]+))|not\s+(?:that|this)(?:\s+one)?|(?:that|it)(?:\s+one)?\s+(?:can\s+stay|stays))\b(?!\s+(?:to|in|at|for|until|with|under)\b)(?:\s+one)?"
    r"(?:\s+(?:open|on|off|up|down|as\s+(?:it\s+is|it\s+was|they\s+are)|where\s+(?:it\s+is|they\s+are)|playing|running|there|alone|for\s+now)\b)*", re.I
)
_KEPT = re.compile(r"[^\W\d_]{3,}")
_NOT_A_NAME = frozenset(
    "delete remove close open move copy archive trash throw away chuck take that this these those them with from into onto about called named says there here please could would just want need "
    "email emails mail message file files folder photo photos picture video videos page tabs window note line list item items first second third last next ones other rest gone somewhere "
    "the and get rid put bin can you let for now not its one two all tab any our her his out off see set say ask add cut down turn "
    "play write type rename send reply print save share like subscribe click press show find search look going done make sure your mine have good".split()
)


def keeps_that(said: str) -> re.Match | None:
    m = _KEEPS_THAT.search(said)
    if m and m["same"] and re.search(rf"\b{re.escape(m['same'])}\b", m["was"], re.I) is None:
        return None  # "get rid of the library one, no, leave the page open": something else
    return m


def taken_back(said: str) -> frozenset[str]:
    """"Get rid of the library one. No wait, keep that. It's the photos one I
    want gone.": the words for what is kept ("library")."""
    m = keeps_that(said)
    if m is None:
        return frozenset()
    later = set(_KEPT.findall(said[m.end() :].lower()))
    return frozenset(set(_KEPT.findall(re.split(r"\s+(?:and|then)\s+|[,;]\s+", m["was"].strip(" ,;").lower())[-1])) - _NOT_A_NAME - later)


_SWITCHES = re.compile(r"\b(?:turn|switch|toggle|flip|enable|disable|activate|deactivate|tick|untick|check|uncheck|select|choose|press|click|tap|hit|allow|block)\b|\b(?:on|off)(?:\s+(?:again|please|now|too|as\s+well))*\W*$|\b(?:on|off)\s+(?:and|then)\b", re.I)
_SAME_SWITCH = (
    ("wifi", "wi", "fi", "internet", "wireless", "network", "connection", "online", "offline"), ("dark", "night", "black", "light", "bright", "theme"),
    ("bluetooth", "headphones", "headset", "earbuds", "speaker"), ("airplane", "aeroplane", "flight", "plane"), ("autoplay", "automatically", "next"),
    ("subtitles", "captions", "words", "cc"), ("notifications", "disturb", "quiet", "bell", "alerts"),
)  # fmt: skip


def _switch_words(text: str) -> set[str]:
    found = set(re.findall(r"[a-z]{2,}", (text or "").lower())) - {"the", "on", "off", "mode", "to", "my", "is", "it", "of", "this", "and", "make", "screen"}
    return found | {group[0] for group in _SAME_SWITCH if found & set(group)}


_ALL_OF_THEM = re.compile(r"select(?: all)?(?: (?:conversations|messages|e-?mails|items|files))?", re.I)
_MANY = re.compile(r"\b(?:all|every\w*|select\w*|tick|check|them|these|those|both|whole|lot|mark|pick|choose|ones|empty|clear|e-?mails|messages|conversations|files|photos|pictures|items)\b", re.I)


_NEW_MAIL = re.compile(r"\W*(?:compose|new (?:e-?mail|mail|message))\b", re.I)  # "write to Dana, but don't send it" needs it all the same


def not_asked(name: str, task: str, role: str = "button") -> str:
    """Why this button is not pressed ("" when it may be): its name says it
    does something for the user that the request does not mention. A request
    in another script cannot be read here, so it may mean it. A long link or
    row is a title ("Like a Rolling Stone"), not a button."""
    name, task = " ".join((name or "").split()), task or ""
    task = LIKE_AS_FILLER.sub("", task)
    if name and (kept := taken_back(task)) and kept & set(_KEPT.findall(name.lower())):
        return "they said to leave that one as it is"
    if not name or not task.isascii() or role in ("field", "document", "combobox", "slider", "window"):
        return ""
    if role == "switch" and _SWITCHES.search(task) is None and not _switch_words(name) & _switch_words(task):
        return f'the user did not say to switch "{name[:60]}"'  # "make everything on the screen bigger" turned the wifi off
    if role in ("link", "row", "treeitem", "cell", "text", "image", "taskbar") and len(name.split()) > 3:
        return ""
    if _ALL_OF_THEM.fullmatch(name) and not _MANY.search(task):
        return "the user did not say all of them"  # "delete it" had ticked every email
    if re.match(r"discard\b", name, re.I) and _PART_OF_MAIL.search(task):
        return f'the user did not ask for "{name[:60]}"'  # "take Rob off this email" throws no draft away
    if _GOES.match(bare(task)) and one_step(task) and any(a.search(task) and b.match(name) for a, b in _LOOKS_AT):
        return f'the user wants to look, not "{name[:60]}"'
    wanted, refused = _NEGATED.sub(" ", task), " ".join(_NEGATED.findall(task))
    for button, words in COMMITS:
        if button.match(name):
            if refused and words.search(refused) and not button.match("dislike") and not _NEW_MAIL.match(name):
                return f'the user said not to press "{name[:60]}"'
            if words.search(wanted) or (button.match("dislike") and words.search(task)):
                return ""
            return f'the user did not ask for "{name[:60]}"'
    return ""


_WAY = re.compile(r"\b(?:turn|switch|put|get|have|want|leave|keep)(?:ed|ing|s)?\s+(?:(?:it|that|them|this|the|my|both)\s+)*(?:[\w-]+\s+){0,2}?(?:back\s+)?(on|off)\b(?!\s+(?:the\s+)?(?:top|screen|page|side|left|right))|\b(on|off)\s+(?:the\s+|my\s+)?(?=\w)", re.I)


def way_wanted(task: str, name: str) -> str:
    """"on" or "off" when the request says one of the two for this switch:
    "if it's on, turn it off, and if it's off already just leave it"."""
    said = re.sub(r"(?i)\bif\s+(?:it|that|they|the\s+\w+)(?:'s|\s+is|\s+are)\s+(?:already\s+)?(?:on|off)(?:\s+already)?", " ", task or "")
    if not words(name) & words(said):
        return ""
    ways = {(a or b).lower() for a, b in _WAY.findall(said)}
    return ways.pop() if len(ways) == 1 else ""


_CLOSES = frozenset({"close", "close tab", "close window", "exit", "quit"})
_CAPTION = frozenset({"minimize", "minimise", "maximize", "maximise", "restore", "restore down"})


def closes_window(name: str, at: tuple[int, int], rows: list, app: str) -> bool:
    """A press on the X of a window or of a browser tab, not on the X of
    something in a page."""
    if plain(name) not in _CLOSES:
        return False
    if any(plain(r[1]) in _CAPTION and abs(r[3] - at[1]) <= 14 for r in rows):
        return True
    bar = next((r for r in rows if is_address_bar(r[0], r[1], app)), None)
    return bar is not None and at[1] < bar[3] - 10


_AGAIN = re.compile(
    r"\b(?:again|twice|thrice|times|more|double|triple|both|all|each|every|until|quantity|number|count|increase|"
    r"decrease|raise|lower|higher|up|down|louder|quieter|bigger|smaller|zoom|two|three|four|five|six|seven|eight|nine|"
    r"ten|dozen|calculat\w*|plus|minus|times|divided|\d+|everything(?=\s+(?:except|but|apart|other)\b))\b",
    re.I,
)


_COUNTS = re.compile(r"\b(?:quantity|amount|how many|volume|brightness|times|until|to (?:\d+|" + _NUMBER + r"))\b", re.I)


def counts(task: str) -> bool:
    """Whether the request names a number to reach: that takes a look at the
    screen after the last press, whatever the model says about it."""
    return not _WRITES.match(task or "") and _COUNTS.search(task or "") is not None and not sum_of(task) and not steps_asked(task or "")


def may_repeat(task: str) -> bool:
    """Whether pressing the same spot a second time can be what was asked."""
    return bool(_AGAIN.search(task or "")) or not (task or "").isascii()


_WORD = re.compile(r"[^\W_]+")
_SMALL = frozenset(
    "the a an to of in on at for and or my me this that these those it is are be with from by please can you i go "
    "open click press show do what who how".split()
)
Shown = tuple[str, str, int, int]  # (role, name, x, y)


def words(text: str) -> set[str]:
    return {w for w in _WORD.findall((text or "").lower()) if w not in _SMALL}


# YouTube writes "Play (k)" on a button at one time and "Play keyboard shortcut k" at another.
_SHORTCUT = re.compile(r"\s+keyboard shortcut (\S+)$", re.I)


def tidy(rows: list[Shown]) -> list[Shown]:
    """One row for each thing: a logo is a link with a picture of the same
    name in it, and then its row says "picture link"."""
    out: list[Shown] = []
    images = [r for r in rows if r[0] == "image"]
    for role, name, x, y in rows:
        name = _SHORTCUT.sub(r" (\1)", name)
        if role == "image":
            continue
        same = next((i for i, o in enumerate(out) if o[1] == name and abs(o[2] - x) <= 12 and abs(o[3] - y) <= 12), None)
        if same is not None and (out[same][0] not in ("row", "treeitem", "cell", "text", "tab") or role not in ("link", "button", "checkbox")):
            continue
        if role in ("link", "button") and any(i[1] == name and abs(i[2] - x) <= 30 and abs(i[3] - y) <= 30 for i in images):
            role = "picture " + role
        if same is not None:
            out[same] = (role, name, x, y)  # a link in a list row: it is the link that counts
            continue
        out.append((role, name, x, y))
    return out


def relevant(rows: list[Shown], task: str, most: int = 60) -> list[Shown]:
    """The rows the model gets to read: every one that shares a word with the
    request, then what fits from the top of the screen. Numbers ("4y ago",
    "17M") only when the request is about one, and of a name that comes again
    and again ("More actions") the first three."""
    rows = [r for r in rows if r[0] != "text" or (counts(task) and r[1].strip().isdigit())]
    asked = words(task)
    rows = [r for r in rows if r[0] != "taskbar" or asked & words(re.sub(r" - \d+ running.*| pinned$", "", r[1]))]
    if len(rows) <= most:
        return rows
    wanted = words(task)
    hits = [i for i, r in enumerate(rows) if wanted & words(r[1])][:most]
    times: dict[str, int] = {}
    rest = []
    for i in sorted(set(range(len(rows))) - set(hits), key=lambda i: (rows[i][3], rows[i][2])):
        name = rows[i][1]
        times[name] = times.get(name, 0) + 1
        if times[name] <= 3:
            rest.append(i)
    return [rows[i] for i in sorted(hits + rest[: most - len(hits)])]


def plain(text: str) -> str:
    return " ".join(_WORD.findall((text or "").lower()))


def short(name: str) -> str:
    """A name as the model sees it: 80 letters say which one it is, cut
    between two words so the app still finds it by them."""
    return name if len(name) <= 80 else name[:80].rsplit(" ", 1)[0].rstrip()


def place(rows: list[Shown], name: str, near: tuple[int, int]) -> Shown | None:
    """The row the model copied: the same words, the nearest one to its X Y."""
    name = plain(name)
    same = [r for r in rows if name and name in (plain(r[1]), plain(short(r[1])))]
    # A picture on the page is not the tab of the browser with the same words.
    same = [r for r in same if not (r[0] == "tab" and r[3] < 60 and near[1] - r[3] > 150)]
    return min(same, key=lambda r: (r[0] == "text", (r[2] - near[0]) ** 2 + (r[3] - near[1]) ** 2), default=None)


_WRITE_TO = re.compile(r"^\W*(?:please\s+)?(?:reply|respond|answer|send|e-?mail|write|text|tell|message|tweet|post)\b", re.I)
_SAYING = re.compile(r"\b(?:that|saying|says?|with|to (?:say|tell)|and (?:say|tell|write|ask)|telling|asking)\b|[:\"]", re.I)
_SEARCHES = re.compile(r"^\W*(?:please\s+)?(?:search|look up|google)\b(?!.*\bhistory\b)", re.I)


_QUESTION = re.compile(
    r"(?:who|whom|whose|what|what's|when|where|which|why|how|is|are|was|were|does|do|did|can|could|will|would|has|have|tell me|read)\b", re.I
)
_DOES_NOT_ASK = re.compile(r"(?:what|which|how) (?:to|about)\b|(?:can|could|will|would) (?:you|we|i)\b|tell (?:her|him|them)\b", re.I)


def asks(task: str) -> bool:
    """A question, or something to read out: it is answered in words."""
    said = bare(task)
    return _QUESTION.match(said) is not None and _DOES_NOT_ASK.match(said) is None or only_asks(task)


# How something to be done starts.
_ACTS = re.compile(
    r"(?:click|press|tap|hit|push|open|close|shut|play|pause|resume|go|get|search|google|look|find|turn|switch|make|put|write|type|delete|remove|add|send|show|take|bring|set|scroll|"
    r"change|stop|start|let|fix|move|skip|save|copy|paste|cut|mute|unmute|like|subscribe|share|reply|answer|check|buy|order|empty|clear|minimi[sz]e|maximi[sz]e|undo|read|pick|"
    r"choose|select|zoom|download|print|try|use|give|leave|keep|i (?:want|need|have to|'d like)|i'd like|don'?t)\b", re.I
)


def only_asks(task: str) -> bool:
    """"My tablet says there is no connection. Is the wifi even on?": a remark
    and a question, and nothing to be done in any of it."""
    said = " ".join((task or "").split())
    sentences = re.split(r"(?<=[.!?])\s+", said)
    if len(sentences) < 2 or not any(c.endswith("?") and _QUESTION.match(bare(c)) and not _DOES_NOT_ASK.match(bare(c)) for c in sentences):
        return False
    return not any(_ACTS.match(bare(c)) for c in re.split(r"[,;:.!?]\s+", said))


_STARTS_MAIL = re.compile(r"(?:reply|compose|forward|new (?:mail|e ?mail|message))\b", re.I)
_ONLY_STARTS = re.compile(
    r"(?:click|press|hit|tap|push)\b.*|(?:reply|compose|forward|(?:open|start|make|create|write|compose)\s+(?:an?\s+)?(?:new\s+)?(?:blank\s+|empty\s+)?"
    r"(?:e-?mail|mail|message|draft|reply))(?:\s+(?:to\s+)?(?:it|this|that|him|her|them|(?:this|the)\s+\w+))?",
    re.I,
)


def mail_not_written(task: str, pressed: list[str], typed: bool) -> bool:
    """Reply or Compose was pressed, and the request says more than that."""
    if typed or not pressed or _STARTS_MAIL.match(plain(pressed[-1])) is None:
        return False
    return _ONLY_STARTS.fullmatch(bare(task).rstrip(" .!?")) is None


_TO_SOMEONE = re.compile(r"(?:write to|reply|respond|answer|send|e-?mail|message|text|tell|write (?:back|her|him|them)|let \w+ know)\b", re.I)


def mail_not_sent(task: str) -> bool:
    """The words are in the mail and it did not go out: does the request want it sent?"""
    return _TO_SOMEONE.match(bare(task)) is not None and _NEGATED.search(task) is None


_NTH = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split())} | {
    w: i for i, w in enumerate("1st 2nd 3rd 4th 5th 6th 7th 8th 9th 10th".split())
}
# A video says how long it is, after its title: an ad, a mix and a channel do not.
_LASTS = re.compile(r".{3,}\s(?:\d+ hours?,? ?)?(?:\d+ minutes?,? ?)?(?:\d+ (?:hours?|minutes?|seconds?))$", re.I)
_THE_NTH_VIDEO = re.compile(
    r"(?:(?:i want to |let me )?(?:open|click|press|play|watch|start|select|choose|pick|see|show me|go to|put on|try))(?: on)?(?: the)?(?: very)? (\w+)"
    r"(?: (?:video|clip|one|result|song|movie|thumbnail|thumb nail))?(?: (?:in|on|from)(?: the)? (?:list|page|screen|results|youtube|search results))?",
    re.I,
)


# "The second one from the bottom", "the last but one".
_FROM_THE_END = re.compile(
    r"(?:(?:open|click|press|play|watch|select|choose|pick|read|show me|go to)(?: on)? )?(?:the )?(?:(?P<n>second|third|fourth|fifth|sixth)(?: (?:one|e-?mail|mail|message|video|result|link|file))?(?: up)? from (?:the )?(?:bottom|end|last)"
    r"|(?P<two>second[- ]to[- ]last|second[- ]last|next to (?:the )?last|last but one|one before (?:the )?last))(?: (?:one|e-?mail|mail|message|video|result|link|file))?(?: (?:in|on|of) (?:the|this) (?:list|inbox|page|screen))?", re.I
)


def from_the_end(task: str) -> int | None:
    """-2 for "the second one from the bottom"."""
    m = _FROM_THE_END.fullmatch(bare(task).rstrip(" .!?"))
    return None if m is None else -2 if m["two"] else -1 - _NTH[m["n"].lower()]


def which_video(task: str) -> int | None:
    """0 for "play the first video", -1 for the last one."""
    if (i := from_the_end(task)) is not None:
        return i
    m = _THE_NTH_VIDEO.fullmatch(bare(task).rstrip(" .!?"))
    if m is None or m[1].lower() not in _NTH and m[1].lower() not in ("last", "top"):
        return None
    return -1 if m[1].lower() == "last" else _NTH.get(m[1].lower(), 0)


def videos(rows: list[Shown]) -> list[Shown]:
    """The videos on the page, in the order a page is read. YouTube puts ads
    and playlists between them."""
    lines: list[list[Shown]] = []
    for r in sorted((r for r in rows if "link" in r[0] and _LASTS.fullmatch(r[1])), key=lambda r: r[3]):
        if lines and r[3] - lines[-1][0][3] < 40:
            lines[-1].append(r)
        else:
            lines.append([r])
    found: list[Shown] = []
    for r in (r for line in lines for r in sorted(line, key=lambda r: r[2])):
        if r[1] not in [f[1] for f in found]:  # its picture and its title are two links to one video
            found.append(r)
    return found


def nth_video(task: str, rows: list[Shown]) -> Shown | None:
    if (i := which_video(task)) is None:
        return None
    found = videos(rows)
    return found[i] if -len(found) <= i < len(found) else None


# What a page asks to be sure that a person is there. That is never answered
# for them.
_ROBOT = re.compile(
    r"\bcaptcha\b|not a robot|(?:are|you're|you are|verify(?: that)? you are|confirm(?: that)? you are)(?: you)?(?: an?)? (?:human|person)\b|squares containing|unusual traffic|human verification",
    re.I,
)
A_PERSON = "This page wants to check that you are a person. That part is yours to do."


def checks_for_a_person(rows: list[Shown], title: str, name: str = "") -> bool:
    return any(_ROBOT.search(t) for t in (title, name, *(r[1] for r in rows if r[0] not in ("link", "tab", "taskbar"))))


_ON_THIS_PAGE = re.compile(r"(?:click|press|tap|hit|push|play|watch|like|select|choose|pick|check|tick|expand|scroll|mute|pause|subscribe)\b", re.I)


# "It says something here about a lighthouse": the answer is on this page.
_SAYS_HERE = re.compile(r"\b(?:it|this|that|the (?:page|article|text))\s+says\b|\bsays?\s+(?:\w+\s+)?here\b|\bon (?:this|the) (?:page|screen)\b|\bcan'?t (?:read|make out|see)\b", re.I)


def leaves_the_page(task: str, text: str) -> bool:
    """These words for the address bar are the model's own, and the request is
    about something on this page ("play the second video")."""
    return (_ON_THIS_PAGE.match(bare(task)) is not None or _SAYS_HERE.search(task) is not None) and not words(text) <= words(task)


_THE_NTH = re.compile(
    r"(?:open|click|press|play|watch|select|choose|pick|read|show me|go to)(?: on)?(?: the)? (\w+)(?: (?:e-?mail|mail|message|result|link|video|one|item|story|article|song|row))?(?: (?:in|on|from) the (?:list|inbox|page|screen))?",
    re.I,
)


def nth(task: str, rows: list[Shown]) -> Shown | None:
    """"Open the second email" where the page has one plain list: rows of one
    kind under each other, evenly spaced. Anything less clear is the model's."""
    m, i = _THE_NTH.fullmatch(bare(task).rstrip(" .!?")), from_the_end(task)
    if i is None:
        if m is None or (m[1].lower() not in _NTH and m[1].lower() not in ("last", "top")):
            return None
        i = -1 if m[1].lower() == "last" else _NTH.get(m[1].lower(), 0)
    if re.fullmatch(r"go to(?: the)? top", bare(task).rstrip(" .!?"), re.I):
        return None  # of the page
    lists: dict[tuple[str, int], list[Shown]] = {}
    for r in rows:
        if r[0] in _PRESSABLE | {"row"} and len(r[1]) >= 12:
            lists.setdefault((r[0], r[2]), []).append(r)
    even = []
    for found in lists.values():
        found.sort(key=lambda r: r[3])
        gaps = [b[3] - a[3] for a, b in zip(found, found[1:])]
        if len(found) >= 3 and min(gaps) >= 16 and max(gaps) - min(gaps) <= 0.15 * max(gaps):
            even.append(found)
    even.sort(key=lambda f: -sum(len(r[1]) for r in f))
    if not even or len(even) > 1 and sum(len(r[1]) for r in even[1]) > 0.5 * sum(len(r[1]) for r in even[0]):
        return None
    return even[0][i] if -len(even[0]) <= i < len(even[0]) else None


_TELL_ME = re.compile(r"(?:(?:and|then|please|just)\s+)*(?:tell|read|show|let)\s+me\b(?!.*\b(?:and|then)\s+(?:write|type|reply|tell|send|e-?mail|message|text)\b)", re.I)


def missing(task: str, typed: bool, submitted: bool) -> str:
    """What a task that says it is finished has clearly not done yet, or "":
    a reply was opened but never written, words were never searched for."""
    if not (task or "").isascii():
        return ""
    if _SEARCHES.search(task) and not typed:
        return "nothing was typed in a search box yet"
    if _TELL_ME.match(bare(task)):
        return ""  # "tell me what it says": said to them, not written
    mail = re.search(r"\b(?:e-?mail|message|reply|letter)\b.*\b(?:about|for|on)\b", task, re.I) is not None
    if _WRITE_TO.search(task) and (mail or _SAYING.search(task)):
        if not typed:
            return "the words were not written yet"
        if not submitted and not _NEGATED.search(task) and re.match(r"^\W*(?:please\s+)?(?:reply|respond|send|e-?mail|message|text|tell)\b", task, re.I):
            return "it was written but not sent yet"
    return ""


# Verbs a user says that are also what the button for it is called.
_SAME_VERB = (
    r"like|dislike|subscribe|unsubscribe|follow|unfollow|mute|unmute|pause|play|next|previous|skip|share|save|delete|"
    r"archive|reply|refresh|reload|minimi[sz]e|maximi[sz]e|restore|bookmark|download|submit|cancel|accept|decline|join|"
    r"copy|print|undo|redo|expand|collapse"
)
_THIS = (
    r"(?:\s+(?:it|this|that|the|to|for|of|on|my|one|video|song|channel|page|e-?mail|message|mail|window|app|tab|file|"
    r"post|picture|photo|image|movie|clip|playlist|account|item|article|track|sound|ad|ads|now|please|again))*"
)
_DO_IT = re.compile(rf"(?:go to (?:the )?|show (?:me )?(?:the )?|skip to (?:the )?|hit |press |click (?:on )?)?(?:the )?({_SAME_VERB}){_THIS}", re.I)
_PRESS = re.compile(
    r"(?:click|press|tap|hit|push|select|choose)(?: on)?(?: the| my| that| this)? (.+?)"
    r"(?: (?:button|link|tab|icon|menu|option|checkbox|box))?",
    re.I,
)
# Where nothing has a Mute button of its own, the sound of the computer is meant.
PAUSE_IT = re.compile(r"(?:pause|unpause|resume)(?:\s+(?:it|this|that|(?:the|this|that)\s+(?:video|movie|song|clip|show)))?|stop\s+(?:the|this|that)\s+(?:video|movie|clip)", re.I)
MUTE_IT = re.compile(r"(?P<un>un)?mute(?:\s+(?:it|this|that))?|(?:turn|switch)\s+(?:the\s+)?(?:sound|audio)\s+(?:back\s+)?(?:(?P<on>on)|off)|(?:turn|switch)\s+(?:back\s+)?(?:(?P<on2>on)|off)\s+the\s+(?:sound|audio)", re.I)
_NEXT_WHAT = re.compile(r"\b(window|app|tab|page|e-?mail|message|mail|file|picture|photo|image|post|item|article)\b", re.I)
_MINIMIZE = re.compile(r"minimi[sz]e(?:\s+(?:it|this|that|(?:this|the|my)\s+(?:window|app|program|browser)))?", re.I)
_CALLED_BUTTON = re.compile(r"\bbutton$", re.I)
_POLITE = re.compile(
    r"^(?:(?:hey|hi|hello|yo(?!\s+yo\b)|bro|dude|ok|okay|alright|all right|so|now|well|and|then|also|um+|uh+|hmm+|er|like(?=,)|you know(?=,)|please|freefall|let'?s|just|kindly|quickly|"
    r"can (?:you|we|i)|could (?:you|we|i)|would you|will you|let me|help me|go ahead and|"
    r"i(?:'d| would)? (?:want|like|need)(?: you)? to|you (?:can|should|need to)|"
    r"(?:what|all) i(?:'d| would)? (?:want|like|need)(?: you)?(?: to do)? is(?: for you)?(?: to)?|i(?: was|'m| am)? wondering if you (?:can|could)|"
    r"(?:is|would) it (?:be )?possible(?: for you)? to|(?:is|would) there (?:be )?(?:any |a )?(?:chance|way|possibility) (?:of|to|(?:that )?(?:you|we|i) (?:can|could|might))|any chance (?:of|you could|you can)|do me a favou?r and|do you mind|would you mind|i'm trying to|maybe)[\s,]+)+"
    # Not the words to write: "reply saying thank you".
    r"|(?<!\bsaying)(?<!\bsay)(?<!\bsays)(?<!\bwrite)(?<!\btype)(?<!\breply)(?<!\bwith)(?<!\bthat)(?<!\band)(?<!\bword)(?<!\bfor)[\s,]+(?:please|for me|thanks|thank you|now|right now|real quick|if you can|for a (?:second|moment|minute))(?=[.!?]*$)",
    re.I,
)


_THANKS_THEM = re.compile(r"((?:\W*(?:please|can you|could you|just|now|ok|okay)[\s,]+)*(?:(?:reply|respond|write\s+back)\s+(?!to\b|all\b)|(?:reply|respond|e-?mail|message|write|send|tell|let)\b.*?\b(?:saying|say|says|tell\s+(?:him|her|them)|let\s+(?:him|her|them)\s+know)\s+)\S.*?)(\s*,?\s+(?:thanks|thank you)[.!]?)", re.I)


_NOW_OF_A_TITLE = re.compile(r"(?:.*\b)?(?:search|look\s+up|google|find)\b.*\b(?!for\b|to\b|show\b|tell\b|give\b|get\b)\w+\s+(?:me|you|us)\s+now[.!?]*$", re.I)


# "Answer that seven works for me"
_FOR_ME = re.compile(
    r"((?:.*\s)?(?:reply|respond|answer|write|tell|say|saying|says|let|e-?mail|message)\b.*\b(?:works?|good|fine|better|best|great|ok(?:ay)?|perfect|easier|harder|hard|enough|late|early|nice|convenient))"
    r"(\s+for\s+me(?:\s*,?\s+(?:thanks|thank\s+you))?)(?:\s*,?\s+please)?[.!]?", re.I
)


def bare(task: str) -> str:
    """The request without its courtesies: "Hey, could you open notepad for
    me, please?" is "open notepad?"."""
    said, thanks = " ".join((task or "").split()), ""
    if m := _FOR_ME.fullmatch(said) or _THANKS_THEM.fullmatch(said):  # "reply got them thanks": that is for the other one
        said, thanks = m[1], m[2]
    title = _NOW_OF_A_TITLE.match(said) is not None  # "search for don't stop me now"
    for _ in range(3):
        said = _POLITE.sub("", said).strip(" ,")
    return said + (" now" if title and not said.lower().endswith(" now") else "") + thanks


_PRESSABLE = frozenset(
    {"button", "link", "picture link", "picture button", "tab", "menuitem", "checkbox", "radio", "switch"}
)


_MANY_SWITCHES = re.compile(r"\b(?:all|every|each|everything|both|form|fill|settings|options)\b|\band\b", re.I)


def another_switch(name: str, role: str, task: str, pressed: list) -> bool:
    """"Make it dark": Dark mode was switched on, and then Bluetooth as well."""
    before = any(p[0] == role for p in pressed)
    return role in ("switch", "checkbox") and before and not words(name) & words(task) and _MANY_SWITCHES.search(task) is None


# "Write a list of five fruits": each on its own line, wherever text has lines.
_A_LIST = re.compile(r"\blist\b(?!\s+(?:view|price))", re.I)


def one_per_line(task: str, text: str) -> str:
    """The model's "apple, banana, cherry" as a list is written."""
    items = [i.strip() for i in re.split(r",\s*(?:and\s+)?", text.strip().rstrip("."))]
    if _A_LIST.search(task) is None or "\n" in text or len(items) < 3 or max(len(i.split()) for i in items) > 4 or not all(items):
        return text
    return "\n".join(items)


def names_a_button(task: str) -> bool:
    """A request `direct` knows once the button for it is there."""
    said = bare(task).rstrip(" .!?")
    return any(p.fullmatch(said) for p in (_DO_IT, _CHANNEL, _TO_CART, _CART))


# A button that has become its opposite: what was asked is so already.
_OPPOSITE = {
    "mute": ("unmute", "It is muted already."), "unmute": ("mute", "The sound is on already."),
    "pause": ("play", "It is paused already."), "play": ("pause", "It is playing already."),
    "subscribe": ("unsubscribe", "You are subscribed already."), "follow": ("unfollow", "You follow it already."),
}  # fmt: skip


def turns_around(name: str) -> bool:
    """A button that says the opposite once it was pressed."""
    return re.fullmatch(r"(?:un)?mute(?: \w)?|(?:play|pause)(?: \w)?", plain(name)) is not None


def already(task: str, rows: list[Shown]) -> str:
    """"Mute it" with an Unmute button and no Mute: pressing the only thing
    that says "mute" would turn the sound on."""
    m = _DO_IT.fullmatch(bare(task).rstrip(" .!?"))
    if m is None or (verb := m[1].lower()) not in _OPPOSITE:
        return ""
    other, said = _OPPOSITE[verb]
    names = [plain(r[1]) for r in rows if "button" in r[0] and not r[1].lower().endswith(" tab")]
    key = r"(?: (?:shift )?\w| video| audio)?"
    if any(re.match(rf"{verb}\b", n) for n in names):
        return ""
    if other in ("play", "pause", "mute", "unmute"):  # a player can have two: "Pause (k)", and "Pause" over the picture
        return said if any(re.fullmatch(other + key, n) for n in names) else ""
    return said if sum(re.match(rf"{other}\b", n) is not None for n in names) == 1 else ""


# The button that does the opposite: what was asked for is so already.
_WRONG_WAY = tuple((re.compile(a, re.I), re.compile(b, re.I), re.compile(c, re.I)) for a, b, c in (
    (r"pause(?: \w| video| audio)?", r"\b(?:play|resume|unpause|start)\b", r"\b(?:pause|stop|freeze|hold)"),
    (r"play(?: \w| video| audio)?", r"\b(?:pause|stop|freeze)\b", r"\b(?:play|resume|unpause|start)"),
    (r"unmute(?: \w)?", r"\bmute\b", r"\bunmute|\bsound (?:back )?on"),
    (r"mute(?: \w)?", r"\bunmute\b|\bsound (?:back )?on\b", r"\bmute\b|\bsound off"),
))  # fmt: skip


def wrong_way(name: str, task: str) -> bool:
    """Pause for "play the video": the video is on already."""
    name = plain(name)
    return any(a.fullmatch(name) and b.search(task) and not c.search(task) for a, b, c in _WRONG_WAY)


def direct(task: str, rows: list[Shown]) -> Shown | None:
    """The one thing on the screen the request names word for word ("click
    subscribe", "mute the video", "press sign in"): it is pressed at once,
    with no model in between. None when nothing or more than one thing fits."""
    said, all_rows = bare(task).rstrip(" .!?"), rows
    if not said or not one_step(said) or len(said) > 80:
        return None
    if _MINIMIZE.fullmatch(said):  # the window's own button, also in a browser
        fits = [r for r in rows if r[0] == "button" and re.match(r"minimi[sz]e\b", plain(r[1]))]  # "Minimize Calculator"
        fits = [r for r in fits if " " not in plain(r[1])] or fits
        return fits[0] if len(fits) == 1 else None
    if (bar := next((r for r in rows if _BAR.search(r[1]) and r[0] in ("field", "combobox")), None)) is not None:
        # The browser's own buttons ("Sign in to Chrome?") after the page's:
        # only by their whole name.
        own = [r for r in rows if r[3] <= bar[3] + 20 and r[0] != "tab"]
        rows = [r for r in rows if r not in own]
        if m := _PRESS.fullmatch(said):
            rows = rows + [r for r in own if plain(r[1]) == plain(m[1])]
        else:
            rows = rows + [r for r in own if plain(r[1]) == plain(said)]
    if (row := nth_video(task, rows) or nth(task, rows)) is not None:
        return row
    if m := _DO_IT.fullmatch(said):
        verb = m[1].lower().replace("ise", "ize")
        if verb in ("next", "previous") and (of := _NEXT_WHAT.search(said)):
            # "The next window" is no button of a player that says "Next (SHIFT+n)".
            if of[1].lower() in ("window", "app", "tab", "file"):
                return None
            rows = [r for r in rows if not re.search(r"\bshift\b|\b(?:video|song|track|clip)\b", r[1], re.I)]
        fits = [r for r in rows if r[0] in _PRESSABLE and plain(r[1]).replace("ise", "ize").split()[:1] == [verb]]
        if verb == "play":  # YouTube has a "Play on TV" beside "Play (k)"
            fits = [r for r in fits if not re.match(r"play (?:on (?:tv|an?\b.*)|all\b.*|next\b.*|with\b.*)$", plain(r[1]))]
        # "Mute (m)" before "Mute tab", a button before a video called "Like a ...".
        for better in (
            [r for r in fits if re.fullmatch(verb + r"(?: (?:shift )?\w)?", plain(r[1]).replace("ise", "ize"))],
            [r for r in fits if "button" in r[0]],
        ):
            if len(fits) > 1 and better:
                # Of a Copy in every row none is meant more than another (buttons.py asks).
                same = len({(plain(r[1])) for r in better}) == 1 and verb in ("copy", "delete", "share", "save", "download", "print", "undo", "expand", "collapse")
                fits = better if len(better) == 1 or same or len({plain(r[1])[: len(verb)] for r in better}) > 1 else better[-1:]
        if verb == "restore" or len(fits) != 1:
            return None
        return fits[0]
    if _CHANNEL.fullmatch(said):
        return _channel(rows)
    if _TO_CART.fullmatch(said):
        cart = [r for r in rows if r[0] in _PRESSABLE and re.fullmatch(r"add (?:\w+ )?to (?:my |your |the )?(?:cart|basket|bag|trolley)", plain(r[1]))]
        return cart[0] if len(cart) == 1 else None
    if _CART.fullmatch(said):
        cart = [r for r in rows if r[0] in _PRESSABLE and re.search(r"\b(?:cart|basket|bag|trolley)\b", plain(r[1])) and len(r[1].split()) < 6]
        cart = [r for r in cart if not re.search(r"\b(?:add|remove|empty|save|delete|check ?out)\b", plain(r[1]))]
        return min(cart, key=lambda r: r[3]) if cart and max(r[3] for r in cart) - min(r[3] for r in cart) < 60 else None
    if _MORE.fullmatch(said):
        more = [r for r in rows if r[0] in _PRESSABLE and re.fullmatch(r"(?:show |see |read |view )?(?:more|full description|the rest)", plain(r[1]))]
        return more[0] if len(more) == 1 else None
    if _HOME.fullmatch(said):
        home = [r for r in rows if r[0] in _PRESSABLE and re.search(r"(?:^| )home(?: ?page)?$", plain(r[1]))]
        home = [r for r in home if plain(r[1]) in ("home", "home page", "homepage")] or home
        return home[0] if len({plain(r[1]) for r in home}) == 1 else None
    whole = [r for r in rows if r[0] in _PRESSABLE and re.fullmatch(re.escape(plain(said)) + r"(?: (?:shift )?\w)?", plain(r[1]))]
    if len(whole) == 1 and " " in plain(said):
        return whole[0]  # "theater mode": the button's own words, and nothing else
    if m := _PRESS.fullmatch(said):
        name = plain(m[1])
        if not name or name in ("it", "this", "that", "there", "here", "enter", "return", "space", "escape", "tab"):
            return None
        for fit in (lambda n: n == name, lambda n: n.startswith(name + " ")):
            fits = [r for r in rows if r[0] in _PRESSABLE and fit(plain(r[1]))]
            if len(fits) > 1 and _CALLED_BUTTON.search(said):
                fits = [r for r in fits if "button" in r[0]] or fits
            if fits:
                return fits[0] if len(fits) == 1 else None
        if icon := _BY_LOOK.fullmatch(m[1]):
            names = next(n for look, n in _ICONS if re.fullmatch(look, icon[1], re.I))
            for some in (rows, all_rows):
                fits = [r for r in some if r[0] in _PRESSABLE and re.fullmatch(names, plain(r[1]))]
                if fits:
                    return fits[0] if len(fits) == 1 else None
    return None


# What an icon looks like, and what the button is called.
_ICONS = (
    (r"three\s+(?:little\s+|horizontal\s+)?(?:lines|bars|stripes)|hamburger|burger", r"guide|(?:main |navigation |site )?menu|(?:open |show |toggle )?navigation(?: menu)?"),
    (r"three\s+(?:little\s+|vertical\s+)?dots|dots", r"(?:show |see )?more(?: options| actions)?|action menu|options|chrome menu"),
    (r"(?:little\s+)?bell", r"notifications?|show notifications?|all notifications"),
    (r"magnif\w+(?:\s+glass)?|looking\s+glass", r"search"),
    (r"gear(?:\s+wheel)?|cog(?:\s*wheel)?", r"settings|options|preferences"),
    (r"paper\s*clip", r"attach(?: files?)?|add attachment"),
    (r"(?:trash|rubbish|garbage)\s*(?:can|bin)?|dustbin|bin", r"delete|move to (?:trash|bin)|remove|recycle bin"),
    (r"pencil|pen", r"edit|compose|new message"),
    (r"little\s+house|house", r"home(?: page)?"),
    (r"(?:round|circular|circle|curly|curved)\s+arrow", r"reload|refresh"),
    (r"(?:arrow\s+(?:pointing\s+)?(?:left|back)|(?:left|back)\s+arrow)", r"back|go back"),
    (r"microphone|mic", r"(?:search )?(?:with|by) (?:your )?voice|microphone|voice search"),
    (r"speaker|loudspeaker", r"mute(?: \w)?|volume|unmute(?: \w)?"),
    (r"plus(?:\s+sign)?", r"new tab|add|create|new"),
)
_BY_LOOK = re.compile(rf"(?:(?:little|small|tiny|big)\s+)?({'|'.join(look for look, _ in _ICONS)})(?:\s+(?:icon|button|symbol|sign|thing|thingy|picture))?(?:\s+(?:up\s+|down\s+)?(?:there|here|(?:at|in|on)\s+the\s+(?:top|bottom|left|right|corner)(?:\s+(?:left|right|corner|of\s+the\s+(?:page|screen|window)))*))?", re.I)


_CHANNEL = re.compile(
    r"(?:click|press|tap|open|go to|visit|show(?: me)?)(?: on)?(?: to)? (?:the |this |their |his |her )?(?:youtube )?(?:channel|creator|uploader)(?:'?s)?"
    r"(?: (?:logo|icon|picture|pic|photo|image|avatar|name|page))?"
    r"|(?:click|press|tap|open|go to|visit|hit)(?: on)?(?: to)? (?:their|his|her|(?:the|this|that) (?:guy|person|creator|man|woman|lady|youtuber)(?:'?s)?) (?:channel )?(?:logo|icon|picture|pic|photo|image|avatar|face|profile(?: (?:pic|picture|photo))?|little (?:picture|circle)|circle)"
    r"|(?:i want to |let me )?(?:see|show me|watch) (?:more|other|the other|all the) (?:videos? )?(?:from|by|of) (?:this|the|that) (?:channel|guy|person|creator|youtuber)"
    r"|(?:click|open|go to)(?: on)?(?: the)? (?:guy|person|one|channel|creator)?(?: ?(?:who|that))? (?:made|posted|uploaded) (?:this|the|it)(?: video)?"
    r"|who (?:made|posted|uploaded) this video, open (?:it|them|the channel)",
    re.I,
)
_TO_CART = re.compile(
    r"(?:add|put|pop|stick|chuck|bung|throw|drop|toss|sling|shove)(?: (?:it|this|that|them|these|those|one|both|all|(?:this|the|that) (?:item|product|one)))?(?: all| both)?(?: of them)? (?:to|in|into) (?:my |the )?"
    r"(?:shopping )?(?:cart|basket|bag|trolley)",
    re.I,
)
_CART = re.compile(
    r"(?:(?:go(?: back)? to|take me to|open|show(?: me)?|see|view|check|look at|click|press)(?: on)? (?:the |my )?|(?:show me |see |let me see )?what(?:'s| is| do i have| have i got|'ve i got)(?: \w+)? (?:in|inside) (?:the |my )?)(?:shopping )?(?:cart|basket|bag|trolley)(?: page| button| icon| so far| now| at the moment)?", re.I
)
_MORE = re.compile(
    r"(?:show|see|read|open|expand|view)(?: me)?(?: the| this)?(?: (?:more|full|whole|rest of the|entire))?(?: (?:video )?(?:description|text|info))?(?: more)?"
    r"|(?:click|press)(?: on)?(?: the)? (?:show |see |read )?more(?: button)?",
    re.I,
)
_HOME = re.compile(r"(?:go|take me|click|press|open)(?: on)?(?: back)?(?: to)?(?: the)?(?: \w+)? home(?: ?page| button)?", re.I)


# What must be on a page for a request, and what is said when it is not. The
# model pressed something else then: Bookmark and the menu for "like it".
_ONOFF = r"(?:turn|switch|put)\s+(?:on\s+|off\s+)?(?:the\s+)?{0}(?:\s+on|\s+off)?|{0}\s+(?:on|off)(?:\s+please)?"
_NEEDS = tuple((re.compile(a, re.I), re.compile(b, re.I), c) for a, b, c in (
    (r"(?:un)?subscribe", r"\b(?:un)?subscribed?\b", "I see no Subscribe button here. Open a video or a channel first."),
    (r"dislike", r"\bdislike\b", "I see no Dislike button here."),
    (r"like", r"\blike[sd]?\b|\bfavou?rites?\b|\bheart\b|\bthumbs?\b|\bsave to your library\b", "I see no Like button here."),
    (r"(?:play\s+|open\s+|go\s+to\s+)?(?:the\s+)?next\s+video|(?:open|play|watch|click(?:\s+on)?|start)\s+(?:the\s+)?(?:first|second|third|fourth|fifth|last|top)\s+video", r"\bvideos?\b|\bplay\b|\bwatch\b|\bnext\b|\bminutes?\b|\bseconds?\b|\d:\d\d", "I see no videos here."),
    (r"(?:show(?:\s+me)?|go(?:\s+down)?\s+to|read(?:\s+me)?|open|see|look\s+at|click(?:\s+on)?)\s+(?:the\s+)?(?:customer\s+)?reviews?", r"\b(?:reviews?|ratings?|stars)\b", "I see no reviews here."),
    (r"(?:open|download|save|show(?:\s+me)?|read)\s+(?:the|that|this)\s+attachments?", r"\battach|\bpdf\b|\bdocx?\b|\bxlsx?\b|\bjpe?g\b|\bpng\b|\bdownload\b", "I see no attachment here."),
    (r"(?:buy|order|purchase)\s+(?:it|this|that|(?:this|that)\s+one)(?:\s+(?:now|please|for\s+me))*", r"\b(?:buy|order|cart|basket|bag|check ?out|purchase|price|add|pay)\b", "I see nothing here to buy."),
    (r"(?:go\s+(?:on\s+)?to\s+|open\s+|show(?:\s+me)?\s+)?(?:the\s+)?(?:second|third|fourth|fifth|next)\s+page(?:\s+of\s+(?:the\s+)?results)?|(?:go\s+(?:on\s+)?to\s+)?page\s+(?:\d+|two|three|four|five)", r"\bpages?\b|\bnext\b|\bolder\b|\bnewer\b|^\d+$|\bmore results\b", "I see no other page here."),
    (r"play(?:\s+(?:it|this|that|(?:the|this|that)\s+(?:video|song|movie|clip)))?", r"\b(?:play|pause|replay|resume|watch|videos?|listen|songs?|music)\b", "I see nothing here to play."),
    (_ONOFF.format(r"(?:closed\s+)?(?:captions?|subtitles?)"), r"\b(?:captions?|subtitles?|cc)\b", "I see no button for captions here."),
    (r"skip\s+(?:the|this|that|these|those)?\s*(?:ads?|adverts?|advertisements?|commercials?)", r"\bskip\b(?! to)|\bads?\b|\bsponsor|\badvert", "I see no ad here to skip."),
    (r"send\s+(?:it|this|that)(?:\s+(?:now|off|please))?|send", r"\b(?:send|submit|post|reply|publish)\b", "I see nothing here to send."),
))


_BUTTONS = {
    "play": "play|pause|replay|resume|watch|listen|start", "pause": "play|pause|stop", "share": "share|send|copy link", "download": "downloads?|save|get|install",
    "reply": "reply|respond|answer|comment", "comment": "comments?|reply", "save": "saved?|bookmark|keep|done|apply|playlist", "mute": "mute|unmute|volume|sound",
}
_A_BUTTON = re.compile(rf"(?:click|press|hit|tap|push)\s+(?:on\s+)?(?:the\s+|that\s+)?({'|'.join(_BUTTONS)})\s+button", re.I)


_POINTS = frozenset(
    "play pause like dislike close shut open delete archive reply respond answer back send click press tap hit go stop next previous it this that her him them they their his the a an to on up "
    "down off out of for please now again one video videos email emails e-mail mail message page tab window read show me watch start continue resume skip scroll mute unmute subscribe forward "
    "save share print hide minimize maximize exit leave and then do so ok okay yes hey just can could you will would my".split()
)


def nothing_to_write(task: str, text: str) -> bool:
    """"Reply to her", "play it": there is no word in it that could be written.
    The model had put "I love this video!" under the video."""
    said = re.findall(r"[a-z][a-z'-]*", (task or "").lower())
    return bool(said) and (task or "").isascii() and set(said) <= _POINTS and re.search(r"[A-Za-z]{2}", text) is not None and not is_address(text) and not words(text) & set(said)


def _wanted(said: str) -> str:
    m = _DO_IT.fullmatch(said) or re.fullmatch(r"(?i)(?:click|press|hit|tap|push)\s+(?:on\s+)?(?:the\s+|that\s+)?(\w+)(?:\s+(?:button|icon))?", said)
    return m[1] if m and m[1].lower() in ("like", "dislike", "subscribe", "unsubscribe") else said


def further_up(task: str, rows: list[Shown], title: str) -> bool:
    """A video is on, and the page is down at the comments."""
    said = bare(task).strip().rstrip(" .!?")
    names = [plain(r[1]) for r in rows]
    there = re.search(r"(?i)\S.* - youtube\b", title) and not any(re.match(r"(?:un)?subscribed?\b", n) for n in names)
    if len(videos(rows)) > 1 and not any(re.search(r"\b(?:repl(?:y|ies)|comments?|sort by)\b", n) for n in names):
        return False  # what a search found
    return bool(there) and (_CHANNEL.fullmatch(said) is not None or _wanted(said).lower() in ("like", "dislike", "subscribe", "unsubscribe"))


def not_here(task: str, rows: list[Shown], title: str = "", typing: str = "") -> str:
    """What the request needs is nowhere on this page: what to say then."""
    said = bare(task).strip().rstrip(" .!?")
    names = [plain(r[1]) for r in rows if r[0] not in ("tab", "field", "combobox") and plain(r[1]) not in ("bookmark this tab", "share this page")]
    if not said or not names:
        return ""
    if _CHANNEL.fullmatch(said):
        if "youtube" in title.lower() and len(videos(rows)) > 1 and not any(re.match(r"(?:un)?subscribed?\b", n) for n in names):
            return "Whose channel? Say it like this: the channel of the pasta video."
        if "youtube" in title.lower() and any(re.match(r"(?:un)?subscribed?\b", n) for n in names) and "videos" in names and {"home", "shorts", "playlists", "about", "posts", "community"} & set(names):
            return "This is their channel already."
        there = "youtube" in title.lower() or any(re.search(r"\bchannels?\b|\bsubscribe", n) for n in names)
        return "" if there else "I see no channel on this page."
    if _TO_CART.fullmatch(said):
        return "" if any(re.search(r"\b(?:add|buy|cart|basket|bag|trolley|order)\b", n) for n in names) else "I see nothing here to put in a cart."
    what = _wanted(said)
    if m := _A_BUTTON.fullmatch(said):
        has = _BUTTONS[m[1].lower()]
        return "" if any(re.search(rf"\b(?:{has})\b", n) for n in names) else f"I see no {m[1].capitalize()} button here."
    if this_mail(said).startswith("delete") and (not title or re.search(r"(?i)\b(?:chrome|edge|firefox|brave|opera|vivaldi)$", title)) and not re.search(r"(?i)\b(?:docs|sheets|slides|word|excel|notion|keep)\b", title):
        return "" if any(re.search(r"\b(?:delete|remove|trash|bin|discard|clear|erase)\b", n) for n in names) else "What should go? Say its name."
    for wants, has, why in _NEEDS:
        if wants.fullmatch(what):
            if what.lower().startswith("send") and typing in ("field", "combobox"):
                return ""  # a chat, where Return sends
            return "" if any(has.search(n) for n in names) else why
    return ""


_THIS_MAIL = re.compile(r"(?P<do>delete|trash|bin|get\s+rid\s+of|throw(?:\s+(?:out|away))?|archive|file(?:\s+away)?)\s+(?:it|this|that)(?:\s+(?:one|e-?mail|message))?(?:\s+(?:out|away|please|now))?", re.I)


def this_mail(task: str) -> str:
    """"Delete it", in a list of emails."""
    m = _THIS_MAIL.fullmatch(bare(task).strip().rstrip(" .!?"))
    return "" if m is None else ("archive" if re.match(r"(?i)archive|file", m["do"]) else "delete") + " this email"


def _channel(rows: list[Shown]) -> Shown | None:
    """The link to the channel of the video that is on: it is named like the
    Subscribe button beside it. The leftmost one is its picture."""
    who = {m[1] for r in rows if "button" in r[0] and (m := re.match(r"(?:un)?subscribe (?:to|from) (.+)$", plain(r[1])))}
    beside = [r for r in rows if "button" in r[0] and re.match(r"(?:un)?subscribe", plain(r[1]))]
    if len(who) != 1 or len(beside) != 1:
        return None
    fits = [r for r in rows if "link" in r[0] and plain(r[1]) in who and abs(r[3] - beside[0][3]) < 80 and r[2] < beside[0][2]]
    return min(fits, key=lambda r: r[2]) if fits else None


_OPENS = re.compile(
    r"(?:open|launch|start|switch to|bring up|go to|show)(?: up)?(?: the| my)? (.+?)(?: (?:app|program|browser|window))?", re.I
)


def opens_file(task: str, app: str, role: str) -> bool:
    """A click on an icon of the desktop or a folder only selects it: when the
    request opens something, it takes a double click."""
    said = bare(task)
    opens = any(_OPENS.match(c) or re.match(r"(?:play|watch|view|listen to|look at|read|see|pull up|get(?! rid)|get up|find)\b", c, re.I) for c in re.split(r"[.!?,;]\s+", said))
    return role == "row" and (app or "explorer").lower() == "explorer" and opens and re.search(r"\b(?:properties|details)\s+(?:of|for)\b", said, re.I) is None


def open_already(task: str, app: str, title: str) -> str:
    """The app a request to open one names, when it is the one in front."""
    said = bare(task).rstrip(" .!?")
    m = _OPENS.fullmatch(said)
    name = plain(m[1]) if m else ""
    own = plain(re.split(r" [-\u2013\u2014] ", title or "")[-1])  # "YouTube - Google Chrome"
    if name and app and (name == plain(app) or name == own or f" {name}" in f" {own}" and name in ("chrome", "edge", "word", "excel", "powerpoint")):
        return m[1][:1].upper() + m[1][1:]
    return ""


_COUNT_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_QUANTITY = re.compile(r"(?:the )?(quantity)(?: of| to| is)? (\d{1,3}|" + "|".join(_COUNT_WORDS) + r")", re.I)
_SET_TO = re.compile(
    r"(?:set|change|make|put|raise|lower|increase|decrease|bring|turn)\b(.*?)\b(?:(?<=make it)|(?<=make that)|(?<=quantity)|to|at)\s+(?:just\s+|only\s+)?(\d{1,3}|"
    + "|".join(_COUNT_WORDS) + r")(?:\s+of\s+(?:them|these|those))?\W*",
    re.I,
)


_N = r"(\d{1,2}|an?|another|" + "|".join(_COUNT_WORDS) + r")"
_MORE_OF = re.compile(rf"(?:add|put) {_N} (?:more )?(?:on)?to the (?:quantity|number|amount)|(?:i want |give me |add |get |make it )?(?:{_N} more|{_N})(?: of (?:it|them|these|those))?(?: please)?|(?:add|another) one", re.I)
_LESS_OF = re.compile(rf"(?:take|knock) {_N}(?: of (?:them|these|those|the \w+))? (?:off|away|out|less|fewer)(?: (?:from |of )?(?:the |that )?(?:quantity|number|amount|it))?|(?:remove|subtract) {_N}(?: of (?:them|these|those|the \w+))?(?: (?:off|away|out|less|fewer))?|(?:make it )?{_N} (?:less|fewer)", re.I)


_WANT_N = re.compile(rf"(?:i (?:want|need)|get(?: me)?|give me|let's (?:get|do)) {_N} of (?:them|these|those|it|this)|(?:i'll |i will |let's )?take {_N}(?: of (?:them|these|those|it|this))?", re.I)
_PUT_N = re.compile(rf"(?:(?:put|add|get|pop|stick|chuck|bung|throw|drop|toss|sling|shove) )?{_N} (?:of (?:these|those|them|it|this) )?(?:in|into|to|in to) (?:the|my) (?:shopping )?(?:cart|basket|bag)", re.I)


# "Grab me two of the mugs for the twins", "get me a dozen of those mugs, it's the church sale"
_GRAB_N = re.compile(
    rf"(?:grab|get|fetch|give)\s+(?:me|us)\s+(?P<n>half a dozen|a dozen|{_N[1:-1]})\s+(?:of\s+)?(?:these|those|the)\s+(?!(?:first|last|top|other|same|old|new)\b)[\w'-]+(?:\s*,\s+(?:it's|it\s+is|they're|because|i|we)\b[^.!?]*|\s+(?:for|because|since)\s[^.!?]*)?", re.I
)
# "Make it three altogether in the basket": with the ones that are in it.
_ALTOGETHER = re.compile(rf"(?:actually\s+|let's\s+)?(?:make|have)\s+(?:it|that)\s+(?P<n>{_N[1:-1]})\s+(?:altogether|all\s+together|in\s+(?:total|all)|all\s+told|total)(?:\s+in\s+(?:the|my)\s+(?:cart|basket|trolley|bag))?", re.I)
_IN_CART = re.compile(r"\b(\d{1,2})\s+(?:items?\s+)?in\s+(?:your\s+|the\s+)?(?:shopping\s+)?(?:cart|basket|bag|trolley)\b", re.I)
_BY_N = re.compile(
    rf"(?:(?:put|turn|make|take|bring|move|push|bump)\s+)?(?:the\s+)?(?:quantity|number|amount|it)\s+(?P<way>up|down)(?:\s+by)?\s+(?P<n>{_N[1:-1]})"
    rf"|(?P<do>up|raise|increase|bump|lower|decrease|reduce|drop)\s+(?:up\s+)?(?:the\s+)?(?:quantity|number|amount|it)\s+by\s+(?P<n2>{_N[1:-1]})"
    rf"|(?:the\s+)?(?:quantity|number|amount)\s*[,:]?\s+(?P<n3>{_N[1:-1]})\s+(?P<way3>less|fewer|more)", re.I
)
_PLUS = re.compile(rf"(?:press|click|hit|tap)(?: on)? (?:the )?(?P<sign>plus|minus)(?: (?:button|sign|key|icon))?(?: (?:(?P<often>once|twice)|{_N.replace('(', '(?P<n>', 1)} times))?", re.I)
_ONE_UP = re.compile(r"(?P<do>increase|raise|bump up|decrease|reduce|lower) (?:the )?(?:quantity|number|amount)", re.I)
_STEPS = re.compile(rf"\b{_N}\s+(?:less|fewer|more|off|extra)\b(?!\s+(?:time|video|page|word|line|thing)s?\b)", re.I)


def steps_asked(task: str) -> int:
    """"One less": how often its button may be pressed; 0 when they gave the
    number to reach, or none."""
    said = bare(task).rstrip(" .!?")
    if m := _BY_N.fullmatch(said):
        return _count(m["n"] or m["n2"] or m["n3"])
    m = _STEPS.search(said)
    return _count(m[1]) if m and len(_STEPS.findall(said)) == 1 and not re.search(r"\b(?:to|until|till)\s+\d|\bto\s+(?:" + "|".join(_COUNT_WORDS) + r")\b", said, re.I) else 0


def _count(text: str | None) -> int:
    text = (text or "one").lower()
    if text.endswith("dozen"):
        return 6 if text.startswith("half") else 12
    return int(text) if text.isdigit() else _COUNT_WORDS.get(text, 1)


def _only_out(rows: list[Shown]) -> bool:
    """A cart where things can be taken out and not counted."""
    names = [(r[0], plain(r[1])) for r in rows]
    return (
        any(role in ("button", "link") and re.match(r"(?:proceed to )?check ?out\b", n) for role, n in names)
        and any(role in ("button", "link") and re.match(r"(?:delete|remove)\b", n) for role, n in names)
        and not any(role in ("field", "combobox", "slider", "spinner") and re.search(r"\b(?:quantity|qty)\b", n) for role, n in names)
    )


_SOME_LEFT = re.compile(rf"\bset the quantity to (?!0\b)(?:{_N[1:-1]})\b|\b(?:take|remove|knock) (?:one|two|three) of (?:them|these|those)\b", re.I)


def throws_all_out(name: str, task: str) -> bool:
    """"Set the quantity to 1", and this takes every one of them out."""
    return re.match(r"\W*(?:delete|remove)\b(?! one\b)", name or "", re.I) is not None and _SOME_LEFT.search(task or "") is not None


def set_to(task: str, rows: list[Shown]) -> str:
    """The lines for "set the quantity to three", "one more" and "take one
    off" with a plus and a minus button beside the number: it is counted
    here, not by the model."""
    said, by = bare(task).rstrip(" .!?"), 0
    said = re.sub(r"(?i)\s*,?\s+(?:one|that's one)\s+(?:for|per|each for)\s+.*$", "", said)  # "four of these in my cart, one for each of us"
    if m := _PLUS.fullmatch(said):
        said = f"quantity {'up' if m['sign'].lower() == 'plus' else 'down'} {m['n'] or {'twice': 'two'}.get((m['often'] or '').lower(), 'one')}"
    elif m := _ONE_UP.fullmatch(said):
        said = f"quantity {'down' if m['do'].lower() in ('decrease', 'reduce', 'lower') else 'up'} one"
    if m := _ALTOGETHER.fullmatch(said):
        there = [int(n[1]) for r in rows if r[0] in ("button", "link") and (n := _IN_CART.search(r[1]))]
        if len(set(there)) != 1 or _count(m["n"]) <= there[0]:
            return ""
        said = f"put {_count(m['n']) - there[0]} in the cart"
    elif m := _GRAB_N.fullmatch(said):
        said = f"put {_count(m['n'])} in the cart"
    if m := _PUT_N.fullmatch(said):
        row = next((r for r in rows if r[0] in ("button", "link") and re.match(r"add to (?:\w+ )?(?:cart|basket|bag)\b", plain(r[1]))), None)
        steps_ = set_to(f"set the quantity to {_count(m[1])}", rows)
        if row is None or not steps_:
            return ""
        return "\n".join([*steps_.split("\n")[:-1], f'click {row[2]} {row[3]} "{row[1]}"', f'done "Put {_count(m[1])} in the cart."'])
    if m := _BY_N.fullmatch(said):  # "quantity up one"
        by = _count(m["n"] or m["n2"] or m["n3"]) * (-1 if (m["way"] or m["do"] or m["way3"]).lower() in ("down", "lower", "reduce", "decrease", "drop", "less", "fewer") else 1)
        goal, what = 0, set()
    elif m := _WANT_N.fullmatch(said):
        goal, what = _count(m[1] or m[2]), set()
    elif m := _SET_TO.fullmatch(said) or _QUANTITY.fullmatch(said):
        goal, what = _count(m[2]), words(m[1]) - {"down", "up", "back", "it", "that", "them", "number", "amount"}
    elif (m := _LESS_OF.fullmatch(said)) or (m := _MORE_OF.fullmatch(said)) and re.search(r"more|another|add one|to the (?:quantity|number|amount)$", said, re.I):
        by = _count(next((g for g in m.groups() if g), None)) * (-1 if _LESS_OF.fullmatch(said) else 1)
        goal, what = 0, set()
    else:
        return ""

    def button(signs: str) -> list[Shown]:
        return [
            r for r in rows
            if r[0] in _PRESSABLE and re.match(signs, r[1], re.I) and (not words(r[1][1:]) or not what or what & words(r[1]))
        ]

    more, less = button(r"(?:increase|increment|plus|add one|more|up|\+)(?!\w)"), button(
        r"(?:decrease|decrement|minus|remove one|less|fewer|down|[-\u2212\u2013])(?!\w)"
    )
    if not more and not less and (goal > 0 or by < 0) and _only_out(rows):
        return 'say "There is nothing here to change how many with. I can take it out altogether."\ndone "Nothing was changed."'
    if len(more) != 1 or len(less) != 1:
        return ""
    (_, plus, px, py), (_, minus, mx, my) = more[0], less[0]
    numbers = [
        r for r in rows
        if r[0] in ("text", "field") and r[1].strip().isdigit() and abs(r[3] - (py + my) / 2) <= 40
        and min(px, mx) - 80 <= r[2] <= max(px, mx) + 80
    ]
    if len(numbers) != 1:
        return ""
    steps = by or goal - int(numbers[0][1])
    goal = int(numbers[0][1]) + steps
    if abs(steps) > 60 or goal < 1:
        return ""  # below one, the minus throws it out
    x, y, name = (px, py, plus) if steps > 0 else (mx, my, minus)
    return "\n".join([f'click {x} {y} "{name}"'] * abs(steps) + [f'done "It is {goal}."'])


_AND_THEN = re.compile(rf"\b(?:and|then|,)\s+(?:then |also |please )*({_SAME_VERB})\b", re.I)


def left_out(task: str, pressed: list[str], keys: bool) -> str:
    """A later step of the request that has a button of its own and that was
    not pressed ("open the channel and subscribe"), or ""."""
    if re.search(r"\b(?:add|put)\b.*\b(?:cart|basket|bag)\b", task or "", re.I):
        if not any(re.match(r"add\b", plain(p)) and not re.search(r"\bone\b", plain(p)) for p in pressed):
            return "it is not in the cart yet: press the button that adds it"
    if not keys and re.match(r"\W*(?:please\s+)?copy\b(?!\s+(?:that|this)\s+down)", task or "", re.I) and not any("copy" in plain(p) for p in pressed):
        return "nothing is copied yet: select it, then press ctrl+c"
    if keys:
        return ""
    first = {(plain(p).split() or [""])[0] for p in pressed}
    if first & {"reload", "refresh"}:
        first |= {"reload", "refresh"}
    for m in _AND_THEN.finditer(task or ""):
        if m[1].lower() not in first:
            return f'the user also said "{m[1].lower()}"'
    return ""


_TO_WRITE = re.compile(r"\b(?:write|type|enter|jot down|note down|put down)\b(?: (?:down|in|the words?|the text|that))?[\s:,\"]*(.+)$", re.I | re.S)


def wrote_it(task: str, typed: str) -> bool:
    """The request ends with words to write ("open notepad and write call Dana
    at five"), and those were typed just now: that was the last of it."""
    if _WRITE_TO.search(task or "") and not _WRITES.match(task or ""):
        return False  # a message: it is not sent yet
    m = _TO_WRITE.search(task or "")
    return m is not None and bool(plain(typed)) and plain(typed) == plain(m[1])


_UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_OPS = (
    (r"multiplied by|times|x|\*|\u00d7", "*"), (r"divided by|over|/|\u00f7", "/"), (r"plus|added to|\+", "+"),
    (r"minus|take away|less|-|\u2212", "-"), (r"(?:percent|per cent|%) of", "%"),
)
ON_THE_CALCULATOR = re.compile(r"\bcalculator\b|\bon (?:there|it|here)\W*$", re.I)
_CALCULATOR = re.compile(r"\s+(?:(?:on|with|in|into|using)\s+(?:the|my|a)\s+calculator|(?:on|in|into)\s+(?:there|it|here))(?=\W*$)", re.I)
_ASKS_SUM = re.compile(r"(?:(?:what(?:'s| is|s)|how much is|how many is|calculate|work out|compute|solve|do|what does|figure out)\s+)?(.+?)(?:\s+(?:equals?|make|is))?\W*", re.I)
_TOKEN = re.compile(r"\s*(?:(-?\d[\d,]*(?:\.\d+)?)|(" + ")|(".join(o for o, _ in _OPS) + r"))(?=\s|\d|$|[^\w\s])", re.I)


# "Seven pounds fifty", "7 dollars and 5 cents"
_MONEY = re.compile(r"(?<![\d.])(\d+)\s+(?:pounds?|dollars?|euros?|quid|bucks?)\s+(?:and\s+)?(\d{1,2})(?:\s+(?:cents?|pence|p|euro\s+cents?))?(?![\d.])", re.I)


def _digits(text: str) -> str:
    """Spoken numbers as digits: "two hundred and five" is "205"."""
    out: list[str] = []
    total = part = 0
    open_ = False
    text = re.sub(r"(?i)\bhalf (?:a )?dozen\b", "6", text)
    text = re.sub(r"(?i)\b(?:(an?|" + "|".join(_COUNT_WORDS) + r"|\d{1,2}) )?dozen\b", lambda m: str(12 * _count(m[1])), text)
    text = re.sub(r"(?i)\ba (?=(?:hundred|thousand|million)\b)", "one ", text)

    def close() -> None:
        nonlocal total, part, open_
        if open_:
            out.append(str(total + part))
        total = part = 0
        open_ = False

    tokens = text.replace("-", " - ").split() if re.search(r"[a-z]-[a-z]", text, re.I) else text.split()
    for i, w in enumerate(tokens):
        low = w.lower().strip(",")
        if low in _UNITS or low in _TENS:
            value = _UNITS.get(low, _TENS.get(low, 0))
            if open_ and part % 100 and not (part % 10 == 0 and value < 10):
                close()
            part, open_ = part + value, True
        elif low == "hundred" and open_:
            part *= 100
        elif low in ("thousand", "million") and open_:
            total, part = total + part * (1000 if low == "thousand" else 1_000_000), 0
        elif open_ and low in ("and", "-") and i + 1 < len(tokens) and tokens[i + 1].lower().strip(",") in {**_UNITS, **_TENS}:
            if low == "and" and part % 100:
                close()
                out.append(w)
        else:
            close()
            out.append(w)
        if open_ and w.endswith(",") and low not in ("thousand", "million") and i + 1 < len(tokens) and tokens[i + 1].lower().strip(",") in {**_UNITS, **_TENS}:
            close()  # "two hundred and fifty, a hundred": two numbers
            out[-1] += ","
    close()
    said = re.sub(r"(?i)\b(\d[\d,]*) point (\d(?: \d)*)(?!\d)", lambda m: f"{m[1]}.{m[2].replace(' ', '')}", " ".join(out))  # "two point five"
    return _MONEY.sub(lambda m: f"{m[1]}.{int(m[2]):02}", said)


# "Add 27 and 58": the numbers come after the word for what to do with them.
_VERB_SUM = re.compile(
    r"(?P<do>add(?: up| together)?|subtract|take(?: away)?|multiply|times|divide)\s+(?P<a>[\w.,\s-]+?)\s+(?P<with>and|to|plus|from|by|with|times|into)\s+(?P<b>[\w.,\s-]+?)(?:\s+together)?", re.I
)


# "Twelve twelves", "what are seven eights"
_ROWS = {w + "s": i for w, i in {**_UNITS, **_TENS}.items() if w not in ("zero", "six")} | {"sixes": 6, "hundreds": 100} | {w[:-1] + "ies": i for w, i in _TENS.items()}
_N_TIMES = re.compile(
    rf"(?:(?:what(?:'s|\s+is|\s+are|\s+do)?|how\s+much\s+(?:is|are)|do)\s+)?(?P<a>{'|'.join([*_UNITS, *_TENS])}|\d{{1,3}})\s+(?P<b>{'|'.join(_ROWS)})"
    r"(?:\s+(?:is|are|make|makes|equals?|come\s+to)(?:\s+what)?)?(?:\s+again)?", re.I
)


def _sum_in(task: str) -> str:
    """The sum without the place for it: "put 5 times 6 in the calculator"."""
    said = bare(task)
    if m := _N_TIMES.fullmatch(_CALCULATOR.sub("", said).rstrip(" .!?")):
        return f"{_digits(m['a'])} times {_ROWS[m['b'].lower()]}"
    if re.search(r"\bcalculator\b", said, re.I) or re.match(r"(?i)(?:punch|key) in\s|(?:click|press|tap)\s.*\sequals?\W*$", said):
        said = _CALCULATOR.sub("", said)
        said = re.sub(r"(?i)^(?:put in|put|enter|type|punch in|key in|try|press|click|tap)\s+", "", said)
        said = re.sub(r"(?i)\s+and (?:then )?(?:press |hit )?(?:equals?|enter)\W*$", "", said)
    return _plain_sum(_CALCULATOR.sub("", said))


def sum_inside(task: str) -> str:
    """"It is seven pounds fifty each, so put seven pounds fifty times six in
    the calculator": the one part of it that is a sum, or ""."""
    clauses = [re.sub(r"(?i)^(?:(?:so|and|then|just|now)\s+)+", "", c) for c in re.split(r"[,;.!?]\s+", " ".join((task or "").split()))]
    sums = [c for c in clauses if sum_of(c)]
    return sums[0] if len(sums) == 1 and not any(_ACTS.match(bare(c)) for c in clauses if c not in sums) else ""


def _plain_sum(said: str) -> str:
    """"Add 27 and 58" as "27 plus 58"."""
    if (many := re.fullmatch(r"(?i)(?:add|sum)(?:\s+up|\s+together)?\s+([\w.,\s-]+?)(?:\s+together)?", said.rstrip(" .!?"))) and not re.search(r"(?i)\b(?:to|from|by)\b", many[1]):
        numbers = [n for n in re.split(r"[,\s]+", _digits(re.sub(r"(?i)\s*,?\s+(?:and|plus)\s+(?!a\s+half)", " , ", re.sub(r"(?i)\bhundred\s+and\b", "hundred", many[1])))) if n]
        if len(numbers) > 2 and all(re.fullmatch(r"\d+(?:\.\d+)?", n) for n in numbers):
            return " plus ".join(numbers)  # "add up twelve, fifteen and nine"
    m = _VERB_SUM.fullmatch(said.rstrip(" .!?"))
    if m is None:
        return said
    a, b, do, how = _digits(m["a"]), _digits(m["b"]), m["do"].lower(), m["with"].lower()
    if not all(re.fullmatch(r"\d[\d,]*(?:\.\d+)?", n) for n in (a, b)):
        return said
    if do.startswith("add") and how in ("and", "to", "plus", "with"):
        return f"{a} plus {b}"
    if do.startswith(("subtract", "take")) and how == "from":
        return f"{b} minus {a}"
    if do in ("multiply", "times") and how in ("by", "and", "with", "times"):
        return f"{a} times {b}"
    return f"{a} divided by {b}" if do == "divide" and how == "by" else said


def sum_keys(task: str) -> str:
    """"Do 25 times 4" as it is typed on a calculator: "25*4". A longer one is
    only typed when the order it is worked out in there is the right one:
    nothing but plus and minus, or nothing but times."""
    m = _ASKS_SUM.fullmatch(_sum_in(task))
    if m is None or not sum_of(task):
        return ""
    if share := re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:percent|per cent|%) of (\d+(?:\.\d+)?)", _digits(m[1]).replace(",", ""), re.I):
        return f"{share[2]}*{float(share[1]) / 100:g}"
    text, keys = _digits(m[1]).replace(",", ""), {"times": "*", "x": "*", "multiplied by": "*", "plus": "+", "minus": "-", "take away": "-", "divided by": "/", "over": "/"}
    number, sign = r"\d+(?:\.\d+)?", r"[-+*/]|times|x|multiplied by|plus|minus|take away|divided by|over"
    if re.fullmatch(rf"{number}(?:\s*(?:{sign})\s*{number})+", text, re.I) is None:
        return ""
    signs = [keys.get(o.lower(), o) for o in re.findall(rf"(?:{sign})", text, re.I)]
    if len(signs) > 1 and not (set(signs) <= {"+", "-"} or set(signs) == {"*"}):
        return ""
    numbers = re.findall(number, text)
    return numbers[0] + "".join(o + n for o, n in zip(signs, numbers[1:]))


_TIME = re.compile(r"(?:what(?:'s| is)(?: the)? time(?: is it)?|what time is it|(?:tell me |do you (?:know|have) )(?:what )?(?:the )?time(?: it is)?)(?: (?:now|right now|please))*", re.I)
_DAY = re.compile(
    r"what(?:'s| is)(?: the)?(?: day(?: of the week)?| date)?(?: is it)?(?: today(?:'s date)?| today)|what (?:day|date)(?: of the week)? (?:is it|is today)(?: today)?"
    r"|what(?:'s| is) (?:the date|today's date|the day)(?: today)?",
    re.I,
)


_UNTIL = re.compile(
    r"(?:(?:tell me )?how (?:long|much (?:time|longer)|many (?:minutes|hours)) (?:(?:is|have|do|does|are) )?(?:(?:it|there|i|we|you) )?(?:(?:is|have|got|there|left|more) )*(?:till|til|until|before|to) (?:it's |it is )?)(?P<t>.+?)(?: (?:from now|o'?clock|please|today))*", re.I
)
_CLOCK_HOURS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}


def clock_time(said: str) -> tuple[int, int, str] | None:
    """"Half past three", "quarter to five", "3:30 pm", "seven" as hour, minute and "am", "pm" or ""."""
    said = " ".join(said.lower().replace("o'clock", "").replace("oclock", "").split()).strip(" .")
    if said in ("noon", "midday", "twelve noon"):
        return 12, 0, "pm"
    if said == "midnight":
        return 12, 0, "am"
    half = ""
    if m := re.search(r"\s*\b(a\.?\s?m\.?|p\.?\s?m\.?|in the morning|in the afternoon|in the evening|at night|tonight)$", said):
        half, said = "am" if m[1][0] == "a" and m[1] != "at night" or "morning" in m[1] else "pm", said[: m.start()].strip()
    number = r"\d{1,2}|" + "|".join(_CLOCK_HOURS)

    def n(word):
        return int(word) if word.isdigit() else _CLOCK_HOURS[word]

    if m := re.fullmatch(rf"(half|quarter|(?:a )?quarter|ten|twenty|five|twenty five|\d{{1,2}})(?: minutes?)? (past|after|to|till|before) ({number})", said):
        minutes = 30 if m[1] == "half" else 15 if "quarter" in m[1] else {"ten": 10, "twenty": 20, "five": 5, "twenty five": 25}.get(m[1]) or int(m[1])
        hour = n(m[3])
        return (hour, minutes, half) if m[2] in ("past", "after") else ((hour - 2) % 12 + 1, 60 - minutes, half)
    if m := re.fullmatch(rf"({number})(?::(\d\d)| (thirty|fifteen|forty five|\d\d))?", said):
        minutes = int(m[2] or 0) if not m[3] else {"thirty": 30, "fifteen": 15, "forty five": 45}.get(m[3]) or int(m[3])
        return (n(m[1]), minutes, half) if 0 < n(m[1]) < 25 and minutes < 60 else None
    return None


def how_long_until(said: str, now) -> str:
    m = _UNTIL.fullmatch(said)
    if m is None or (at := clock_time(m["t"])) is None:
        return ""
    hour, minute, half = at
    then = [(hour % 12 + (12 if h == "pm" else 0)) * 60 + minute for h in ([half] if half else ["am", "pm"])] if hour < 13 else [hour * 60 + minute]
    left = min((t - now.hour * 60 - now.minute) % 1440 for t in then)
    parts = [f"{n} {name}{'' if n == 1 else 's'}" for n, name in ((left // 60, "hour"), (left % 60, "minute")) if n]
    return f"{' and '.join(parts)[:1].upper()}{' and '.join(parts)[1:]} until {m['t'].strip()}." if parts else f"It is {m['t'].strip()} now."


def clock_says(task: str, now) -> str:
    """The time or the day, off this computer's own clock."""
    said = bare(task).rstrip(" .!?")
    if (both := re.fullmatch(r"(?i)(.+?)\s*,?\s+and\s+(how .+)", said)) and _TIME.fullmatch(both[1]) and (left := how_long_until(both[2], now)):
        return f"{clock_says(both[1], now)} {left}"
    if left := how_long_until(said, now):
        return left
    if told := clocks.elsewhere(said, now.astimezone(timezone.utc)) or clocks.days_until(said, now.date()):
        return told
    if told := clocks.which_day(said, now.date()):
        return told
    if _TIME.fullmatch(said):
        return f"It is {now.hour % 12 or 12}:{now.minute:02} {'AM' if now.hour < 12 else 'PM'}."
    return f"Today is {now:%A, %B} {now.day}, {now.year}." if _DAY.fullmatch(said) else ""


_MADE_UP = re.compile(
    r"(?:write|compose|draft|make\s+up|type)\s+(?:up\s+|out\s+|down\s+)?(?:me\s+|us\s+)?(?:an?|the|my|some|another|one|two|three|\d+)\s+(?:[\w'-]+\s+){0,4}?"
    r"(?P<kind>note|letter|poem|story|e-?mail|essay|paragraph|speech|song|report|review|article|joke|toast|invitation|recipe|message|summary|description|sentences?|lines|verses?)\b", re.I
)
_ITS_WORDS = re.compile(r"\b(?:saying|says?|that\s+says|reads?|called|titled|the\s+words?)\b|[\"\u201c:]", re.I)


def makes_up(task: str) -> bool:
    """"Write a short story about a dragon": the words are the model's."""
    return _MADE_UP.match(bare(task)) is not None and _ITS_WORDS.search(task) is None


def only_its_name(task: str, text: str) -> str:
    """What was to be made up ("write a thank you note to my teacher"), when
    `text` is nothing but the request's own words; else ""."""
    m = _MADE_UP.match(bare(task))
    if m is None or _ITS_WORDS.search(task):
        return ""
    if not words(text) or not words(text) <= words(task):
        return ""
    named = re.search(rf"\b{re.escape(m['kind'])}\b", text, re.I) or re.search(rf"\babout\s+(?:(?:the|my|an?)\s+)?{re.escape(plain(text))}$", plain(task))
    return m["kind"].lower() if named else ""  # "write a note to buy milk": those are the words


_ABOUT_IT = re.compile(r"^(?:i(?:'ll| will| can(?:'t|not)?| am|'m| need)|to (?:write|type)|the (?:user|screen|text editor|document)|you (?:can|could|want)|in front|notepad|no\b|yes\b)", re.I)
_SHORT_KINDS = frozenset({"joke", "sentence", "message", "line", "toast"})


def made_up(task: str, said: str) -> str:
    """The text itself, when `said` is the one the task asked to make up."""
    m = _MADE_UP.match(bare(task))
    if m is None or _ITS_WORDS.search(task):
        return ""
    text = re.sub(r"^(?:sure|okay|ok|of course|certainly|here(?:'s| is| you go))\b[^\n]*[:!.]\s*\n+", "", said.strip(), flags=re.I)
    text = re.sub(r"[*_#`]+", "", text).strip().strip('"').strip()
    enough = 4 if m["kind"].lower() in _SHORT_KINDS else 12
    if _ABOUT_IT.match(text) or len(text.split()) < enough or len(text) > 1900 or only_its_name(task, text) or not text.replace("\n", "").isprintable():
        return ""
    return text


_WRITE_NOW = re.compile(
    r"(?P<do>(?:write|type|put|insert|add)(?:\s+(?:in|down))?)\s+(?:in\s+)?(?P<what>(?:today'?s\s+|the\s+)?date\s+and\s+(?:the\s+)?time|(?:today'?s|the|today)\s+date|what\s+(?:the\s+)?date\s+it\s+is|(?:the|the\s+current)\s+time|what\s+time\s+it\s+is)(?:\s+(?:in|now|today|here|there))*", re.I
)


def written_now(task: str, now) -> str:
    """"Write today's date": the date itself is what is to be written."""
    m = _WRITE_NOW.fullmatch(bare(task).rstrip(" .!?"))
    if m is None:
        return ""
    date, hour = f"{now:%B} {now.day}, {now.year}", f"{now.hour % 12 or 12}:{now.minute:02} {'AM' if now.hour < 12 else 'PM'}"
    what = m["what"].lower()
    return f"{date}, {hour}" if "date" in what and "time" in what else date if "date" in what else hour


_NOW_AT = re.compile(r"(?P<it>(?:write|type|put|insert|add)\s+(?:in\s+|down\s+)?(?:the\s+|today'?s\s+)(?:date|time)(?:\s+and\s+(?:the\s+)?(?:date|time))?)\s+(?P<where>(?:at|on|under|below|above|before|after)\s+\S.*)", re.I)


def with_the_time(task: str, now) -> str:
    """"Put the date at the top" with the date itself in it."""
    m = _NOW_AT.fullmatch(bare(task).rstrip(" .!?"))
    said = written_now(m["it"], now) if m else ""
    return f"write {said} {m['where']}" if said else task


_GOES_ON = re.compile(
    r"(?:(?:and|then|now|and then)\s+)*(?:(?P<op>times|plus|minus|multiplied by|divided by|over)\s+(?P<a>[\w.,\s-]+?)(?:\s+(?:on(?:to)?|to|from|off|with)\s+(?:it|that|there))?"
    r"|(?P<verb>add|subtract|take away|multiply (?:it|that) by|divide (?:it|that) by|times (?:it|that) by)\s+(?P<b>[\w.,\s-]+?)(?:\s+(?:on(?:to)?|to|from|off)\s+(?:it|that|there))?)",
    re.I,
)
# "Now split it between the four of us", "halve that", "take ten off it"
_GOES_ON_TOO = (
    (re.compile(r"(?:split|divide|share)\s+(?:it|that|this)\s+(?:(?:up|out|equally|evenly)\s+)*(?:between|among(?:st)?|by|into)\s+(?:the\s+|all\s+)?(?P<n>[\w-]+)(?:\s+(?:of\s+(?:us|them|you)|people|friends|ways|parts))?", re.I), "divided by"),
    (re.compile(r"(?:split|divide|share)\s+(?:it|that|this)\s+(?P<n>[\w-]+)\s+ways", re.I), "divided by"),
    (re.compile(r"(?:halve\s+(?:it|that|this)|(?:cut|split)\s+(?:it|that|this)\s+in\s+(?:half|two)|half\s+(?:of\s+)?(?:it|that))", re.I), "divided by 2"),
    (re.compile(r"(?:double\s+(?:it|that|this)|twice\s+that)", re.I), "times 2"),
    (re.compile(r"(?:take|knock)\s+(?!away\b)(?P<n>[\w.,\s-]+?)\s+(?:off|away\s+from|from)\s+(?:it|that|this)", re.I), "minus"),
    (re.compile(r"(?:stick|put|pop|bung|whack|chuck)\s+(?:another\s+)?(?!it\b|that\b)(?P<n>[\w.,\s-]+?)\s+on(?:to)?\s+(?:it|that|there|top)", re.I), "plus"),
    (re.compile(r"times\s+(?:it|that)\s+by\s+(?P<n>[\w.,\s-]+)", re.I), "times"),
)


def goes_on(task: str, value: float) -> str:
    """"Times two", right after a sum: the whole sum in words, or ""."""
    last = re.sub(r"(?i)^(?:(?:and|then|now|so|right|ok|okay|please|just)[\s,]+)*", "", bare(re.split(r"(?<=[.!?])\s+", task.strip())[-1])).rstrip(" .!?")
    last = re.sub(r"(?i),?\s+(?:please|for\s+me)$", "", last)
    for way, op in _GOES_ON_TOO:
        if m := way.fullmatch(last):
            number = _digits(m["n"].strip()) if "n" in m.groupdict() else ""
            if not number and op[-1].isdigit() or re.fullmatch(r"\d[\d,]*(?:\.\d+)?", number) and float(number.replace(",", "")):
                return f"{_shown(value).replace(',', '')} {op} {number}".strip()
            return ""
    m = _GOES_ON.fullmatch(bare(task).rstrip(" .!?")) or _GOES_ON.fullmatch(last)
    if m is None or not re.fullmatch(r"\d[\d,]*(?:\.\d+)?", number := _digits((m["a"] or m["b"]).strip())):
        return ""
    verb = (m["verb"] or "").lower()
    op = m["op"] or {"add": "plus", "sub": "minus", "tak": "minus", "mul": "times", "div": "divided by"}[verb[:3]]
    return f"{_shown(value).replace(',', '')} {op.lower()} {number}"


_KEYS_OF_A_CALCULATOR = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine".split())} | {str(i): str(i) for i in range(10)} | {"decimal separator": ".", "decimal": ".", "point": "."}
_OF_ITSELF = re.compile(r"\b(?:minutes?|hours?|days?|weeks?|months?|years?|seconds?|dozens?|half|halve|quarters?|thirds?|double|twice|triple|average|each|every|couple|pair|both|squared|inch\w*|feet|foot|cent\w*|metres?|meters?|kilo\w*|grams?|pounds?|miles?|km)\b", re.I)


def calculator_key(name: str) -> str:
    return _KEYS_OF_A_CALCULATOR.get(plain(name), "")


def strange_number(said: str, shown: list[Shown], entry: str, whole: bool) -> str:
    """Why this is not entered on a calculator: no number of the user's has
    these digits. Told to put 125 on, a small model went through all the keys."""
    text = _digits(re.sub(r"[.,;:!?]+(?=\s|$)", " ", said or ""))
    mine = {f"{float(n):g}" for t in (text, said or "") for n in re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3}\b)", "", t))}
    if re.search(r"%|\b(?:per\s?cent|tip|discount|vat|tax|interest|off)\b", text, re.I):
        mine |= {f"{f:g}" for n in list(mine) for f in (float(n) / 100, 1 + float(n) / 100, 1 - float(n) / 100)} | {"100"}
    if not mine or _OF_ITSELF.search(text):
        return ""
    mine |= {f"{float(n):g}" for r in shown if r[0] == "text" for n in re.findall(r"\d+(?:\.\d+)?", r[1].replace(",", ""))}
    if whole:
        fits = all(f"{float(n):g}" in mine for n in re.findall(r"\d+(?:\.\d+)?", entry.replace(",", "")))
    else:
        fits = any(n.startswith(entry) or f"0{entry}" == n for n in mine)
    return "" if fits else "that is no number they said"


def value_of(answer: str) -> float | None:
    """The number a sum came to."""
    m = re.search(r"\bis (-?\d[\d,]*(?:\.\d+)?)\.$", answer)
    return float(m[1].replace(",", "")) if m else None


def sum_of(task: str) -> str:
    """The answer to a plain sum ("what is 12 times 7", "how much is fifteen
    percent of 80"), or "": a small model gets these wrong, and presses
    calculator buttons to find out."""
    if re.match(r"\W*(?:(?:so|and|please|hey|ok(?:ay)?)\W+)*(?:how|what|convert|change|turn)\b", task or "", re.I):
        from . import units

        if came := units.measure(_digits(bare(task))):
            return came
    m = _ASKS_SUM.fullmatch(_sum_in(task))
    if m is None or len(m[1]) > 120:
        return ""
    text, at = _digits(m[1]), 0
    if root := re.fullmatch(r"(?:the )?square root of (\d[\d,]*(?:\.\d+)?)", text, re.I):
        value = float(root[1].replace(",", "")) ** 0.5
        return f"The square root of {root[1]} is {_shown(value)}."
    if squared := re.fullmatch(r"(\d[\d,]*(?:\.\d+)?) squared", text, re.I):
        return f"{squared[1]} squared is {_shown(float(squared[1].replace(',', '')) ** 2)}."
    parts: list = []
    while at < len(text) and (t := _TOKEN.match(text, at)):
        if t[1]:
            if parts and not isinstance(parts[-1], str) and t[1].startswith("-"):
                parts += ["-", float(t[1][1:].replace(",", ""))]  # "5 -3"
            else:
                parts.append(float(t[1].replace(",", "")))
        else:
            parts.append(_OPS[next(i for i, g in enumerate(t.groups()[1:]) if g)][1])
        at = t.end()
    if text[at:].strip() or len(parts) < 3 or len(parts) % 2 == 0:
        return ""
    if any(isinstance(p, str) != bool(i % 2) for i, p in enumerate(parts)):
        return ""
    for ops in ("%", "*/", "+-"):
        i = 1
        while i < len(parts):
            if parts[i] not in ops:
                i += 2
                continue
            a, op, b = parts[i - 1 : i + 2]
            if op == "/" and b == 0:
                return "You cannot divide by zero."
            value = {"+": a + b, "-": a - b, "*": a * b, "%": a * b / 100}[op] if op != "/" else a / b
            parts[i - 1 : i + 2] = [value]
    return f"{text} is {_shown(parts[0])}."


def _shown(value: float) -> str:
    return f"{value:,.4f}".rstrip("0").rstrip(".")


def is_address(text: str) -> bool:
    text = (text or "").strip()
    return re.fullmatch(r"\S+\.\S+|\S+:\S*|\S+/\S*|localhost", text) is not None


BODY = re.compile(r"\b(?:message|body|reply|compose|content)\b", re.I)
# Fields that hold one value: a second text does not belong in them.
ONE_VALUE = re.compile(r"\b(?:to|recipients?|cc|bcc|subject|name|title|e-?mail|phone|address|city|date)\b", re.I)
_NEW_LINE = re.compile(r"\b(?:enter|return|new ?line|next line|lines?|paragraph|list)\b", re.I)


def is_send(name: str) -> bool:
    return plain(name).split()[:1] == ["send"]


def new_line(task: str) -> bool:
    return _NEW_LINE.search(task or "") is not None


_WEB = re.compile(r"\b(?:google|web|internet|online|browser|address)\b", re.I)


_NOT_THE_BOX = re.compile(r"\bsearch (?:in|within|by|type|scope|filters?)$|\b(?:department|category|categories|filter)\b", re.I)


def search_box(rows: list[Shown], task: str = "") -> Shown | None:
    """The page's own search box, if it shows one."""
    if _WEB.search(task or ""):
        return None
    fits = [
        r for r in rows
        if r[0] in ("field", "combobox") and re.search(r"\bsearch\b", r[1], re.I)
        and not _BAR.search(r[1]) and not _NOT_THE_BOX.search(r[1])
    ]
    # A box to write in before a list to choose from (a shop's departments).
    return next((r for r in fits if r[0] == "field"), fits[0] if fits else None)


def one_search(task: str) -> bool:
    return _SEARCHES.search(task or "") is not None or re.search(r"\b(?:search|look up|find)\b", task or "", re.I) is not None


SENDS = re.compile(r"^\W*(?:send|post|publish|submit|reply|tweet|comment)\b", re.I)
_BAR = re.compile(r"\baddress\b", re.I)


def is_address_bar(role: str, name: str, app: str) -> bool:
    return role in ("field", "combobox") and (app or "").lower() in BROWSERS and _BAR.search(name or "") is not None


_ONE_LINE = re.compile(r"\b(?:search|find|address|url|filter|look ?up|google)\b", re.I)


def replaces_text(role: str, name: str) -> bool:
    """A search box or the address bar: what is typed there takes the place of
    what is in it (a second search used to be added to the first)."""
    return role in ("field", "combobox") and _ONE_LINE.search(name or "") is not None


BROWSERS = frozenset({"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "arc", "zen"})
THINGS = re.compile(r"\b(?:e-?mails?|messages?|tabs?|windows?|files?|folders?|videos?|pictures?|photos?|pages?|apps?)\W*$", re.I)
_KEYS_ANYWHERE = frozenset({"calculator", "calculatorapp", "applicationframehost"})
_PRESSED = frozenset({"button", "link", "tab", "menuitem", "checkbox", "radio", "listitem", "switch", "image"})


def starts_a_search(row: Shown, task: str) -> bool:
    """The button that starts a search, in a request that does not ask for the button."""
    return row[0] == "button" and plain(row[1]) == "search" and not re.search(r"\bsearch (?:button|icon)\b|\bmagnif|\b(?:click|press|hit) search\b", task or "", re.I)


_CHANGES_WORDS = re.compile(
    r"^(?:delete|remove|erase|take out|cross out|get rid of|replace|change|correct|fix|swap|capitali[sz]e)\b(?!.*\b(?:e-?mail|mail|message|tab|window|file|folder|video|song|comment|setting|cart|playlist)\b)", re.I
)


def changes_words(task: str) -> bool:
    """"Delete three", "change cat to dog": said of a text that is open."""
    return _CHANGES_WORDS.match(bare(task or "")) is not None


def takes_text(role: str, app: str) -> bool | None:
    """Whether typing reaches a text field with this focus: None when the role
    does not say."""
    if (app or "").lower() in _KEYS_ANYWHERE:
        return None
    if role in ("field", "combobox"):
        return True
    if role == "document":
        # In a browser that is the page itself: letters there are shortcuts.
        return (app or "").lower() not in BROWSERS
    if role in _PRESSED:
        return False
    return None
