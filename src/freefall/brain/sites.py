"""What people do on the sites they use every day, where the site has its own
way for it: the quality of a video, a star on an email, the second page of
what was found. `lines` gives the lines for one request, "" when it is none of
these or when the page does not show what it takes."""

from __future__ import annotations

import re

from ..commands import quote
from . import restraint

_NEAR = 14  # what belongs to a line of a list is at its height


def _click(row, over: str = "") -> str:
    return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"\n' + (f"done {quote(over)}" if over else "look")


def _clicks(s) -> list[str]:
    return [line for line in s.ran if line.startswith("click ")]


def _is_playing(s) -> bool:
    return re.search(r"\byoutube\b", s.title, re.I) is not None and any(r[0] == "button" and re.match(r"(?:full ?screen|exit full ?screen|theater mode|play|pause)\b", restraint.plain(r[1])) for r in s.rows)


_QUALITY = re.compile(
    r"(?:(?:set|change|put|turn|switch|make|get|play|watch|show)\s+)?(?:me\s+)?(?:(?:the|this|it|its)\s+)?(?:(?:video\s+)?(?:quality|resolution)|video|it|this)?\s*(?:(?:to|at|in|on|up\s+to)\s+)?(?:the\s+)?"
    r"(?:(?P<n>144|240|360|480|720|1080|1440|2160)\s*p?|(?P<best>highest|best|top|max(?:imum)?|hd|high)|(?P<k>4\s?k)|(?P<low>lowest|worst))(?:\s*p)?(?:\s+(?:video\s+)?(?:quality|resolution|definition))?(?:\s+please)?", re.I
)


def _quality(said: str, s) -> str:
    """The gear of the player, Quality, and the one they want."""
    m = _QUALITY.fullmatch(said)
    if m is None or not _is_playing(s) or not re.search(r"(?i)\b(?:quality|resolution|definition|hd|4\s?k|\d{3,4}\s?p?)\b", said):
        return ""
    sizes = {}
    for r in s.rows:
        if size := re.match(r"(\d{3,4})p", restraint.plain(r[1])):
            sizes.setdefault(int(size[1]), r)
    if sizes and any("quality" in line.lower() for line in _clicks(s)):
        want = 2160 if m["k"] else max(sizes) if m["best"] else min(sizes) if m["low"] else int(m["n"])
        if want in sizes:
            return _click(sizes[want], f"It plays at {want}p.")
        best = max((n for n in sizes if n < want), default=min(sizes))
        return f"say {quote(f'This video has no {want}p. I took {best}p.')}\n" + _click(sizes[best], f"It plays at {best}p.")
    if row := next((r for r in s.rows if restraint.plain(r[1]).startswith("quality")), None):
        return _click(row) if len(_clicks(s)) < 2 else "wait"
    if s.ran:
        return "wait"
    gear = [r for r in s.rows if r[0] == "button" and restraint.plain(r[1]) == "settings"]
    return _click(max(gear, key=lambda r: r[3])) if gear else ""


_OVER = re.compile(r"(?:start|begin|go)\s+(?:over|again)(?:\s+(?:again|from\s+the\s+(?:start|beginning)))?|(?:back\s+to|from)\s+the\s+(?:start|beginning)", re.I)
_MINI = re.compile(r"(?:(?:open|use|go\s+to|switch\s+to|turn\s+on|make\s+it|put\s+it\s+in)\s+)?(?:the\s+|a\s+)?mini\s?player", re.I)
_PAUSE_AT = re.compile(r"(?:pause|stop)\s+(?:(?:it|this|the\s+video)\s+)?(?P<at>(?:at|on)\s+.+)", re.I)
_FEEDS = {"subscriptions": "feed/subscriptions", "subs": "feed/subscriptions", "shorts": "shorts", "playlists": "feed/playlists", "history": "feed/history", "watch history": "feed/history", "library": "feed/you"}
_FEED = re.compile(r"(?:(?:go|take\s+me)\s+to|open|show(?:\s+me)?|see|click(?:\s+on)?|check)\s+(?:my\s+|the\s+)?(?:youtube\s+)?(?P<w>" + "|".join(_FEEDS) + r")(?:\s+(?:page|feed|tab|section|videos))?", re.I)


READ_IT_OUT = re.compile(r"(?:read(?:\s+(?:me|us))?(?:\s+out)?|tell\s+me|what\s+does)\s+(?:the|this|its)\s+(?:video\s+)?description(?:\s+(?:says?|to\s+me|out|please|out\s+loud))*", re.I)
_COMMENT = re.compile(
    r"(?:write|post|leave|add|put|make|type)\s+(?:an?|the)\s+(?:\w+\s+)?comment\s*(?:(?:on\s+(?:it|this|the\s+video)|under\s+(?:it|this|the\s+video)|here|there)\s+)?(?:saying|that\s+says|to\s+say|and\s+say|with|:)\s+(?:that\s+)?(?P<w>\S.*?)"
    r"(?P<keep>\s*,?\s+(?:(?:but|and|just)\s+)*(?:do\s+not|don'?t)\s+(?:post|send|submit|publish)\s+(?:it|that)(?:\s+(?:yet|now))?)?", re.I | re.S
)


_NO_POST = r"\s*[,.;]?\s+(?:(?:but|and|just)\s+)*(?:do\s+not|don'?t)\s+(?:post|send|submit|publish)\s+(?:it|that)(?:\s+(?:yet|now))?"
_IN_COMMENTS = re.compile(
    rf"(?:in\s+the\s+comments?(?:\s+(?:box|section|field))?\s*,?\s+(?:write|put|type|say)\s+(?P<a>\S.*?)|(?:write|put|type|say)\s+(?P<b>\S.*?)\s+(?:in|into)\s+the\s+comments?(?:\s+(?:box|section|field))?)(?P<keep>{_NO_POST})?"
    rf"|comment\s+(?:saying\s+|that\s+says\s+|that\s+)?(?P<c>(?!(?:on|section|box|below|here|under|for|(?:this|that|it)(?!\s+(?:is|was|looks?|sounds?)\b))\b)\S+\s+\S.*?)(?P<keep2>{_NO_POST})?", re.I | re.S
)


# "Click the channel logo of the pasta video", in a list of videos
_LOGO_OF = re.compile(
    r"(?:click(?:\s+on)?|open|go\s+to|show\s+me|press|visit)\s+the\s+(?:channel(?:'s)?(?:\s+(?:logo|icon|picture|photo|name|page))?|(?:logo|icon|profile\s+(?:picture|photo)|name)(?:\s+of\s+the\s+channel)?)\s+(?:of|for|from|on|by|under|next\s+to|behind)\s+"
    r"(?P<what>the\s+\S.*?(?:video|one|clip)|the\s+video\s+\S.*?)", re.I
)


def _logo_of(said: str, s) -> str:
    """The channel's own link beside that video, else the channel from its page."""
    from . import plans

    m = _LOGO_OF.fullmatch(said)
    if m is None:
        return ""
    if s.ran:
        row = restraint._channel(s.rows) if any(r[0] == "button" and restraint.plain(r[1]).startswith(("subscribe", "unsubscribe")) for r in s.rows) else None
        return _click(row, "The channel is open.") if row else plans.WAIT if len(s.ran) < 2 else ""
    found = re.match(r'click (\d+) (\d+) "(.*)"', plans.lines(f"play {m['what']}", s))
    if found is None:
        return ""
    x, y = int(found[1]), int(found[2])
    row = next((r for r in s.rows if (r[2], r[3]) == (x, y)), None)
    def named(r) -> bool:  # its picture is called "Go to channel Pasta Lab"
        name = re.sub(r"(?i)^go to channel\W+", "", r[1])
        return name != r[1] or 0 < len(name.split()) < 6 and name.lower() in row[1].lower()

    beside = [r for r in s.rows if row and "link" in r[0] and r[1] != row[1] and named(r) and abs(r[2] - x) < 260 and -20 <= r[3] - y < 200]
    if beside:
        return _click(min(beside, key=lambda r: abs(r[3] - y)), "The channel is open.")
    return f'click {x} {y} "{found[3]}"\nlook'


LIKE_A_COMMENT = re.compile(r"(?:(?:give\s+)?(?:a\s+)?(?:like|thumbs\s+up)|upvote)\s+(?:to\s+)?the\s+(?P<n>first|top|second|third|fourth|fifth)\s+comment(?:\s+(?:please|too|as\s+well|there))*", re.I)


def _like_a_comment(said: str, s) -> str:
    """The thumb under a comment, never the one of the video."""
    m = LIKE_A_COMMENT.fullmatch(said)
    if m is None or s.ran:
        return ""
    thumbs = sorted((r for r in s.rows if r[0] == "button" and re.match(r"like this comment\b", restraint.plain(r[1]))), key=lambda r: r[3])
    i = 0 if m["n"].lower() == "top" else restraint._NTH.get(m["n"].lower(), 0)
    return _click(thumbs[i], "Liked the comment.") if i < len(thumbs) else f"say {quote('I see no thumb at that comment.')}\ndone {quote('Nothing was pressed.')}"


def _comment(said: str, s) -> str:
    """The words go in the comment box, and its own button posts them."""
    from . import plans

    if m := _IN_COMMENTS.fullmatch(said):
        said = f"write a comment saying {m['a'] or m['b'] or m['c']}{', but don' + chr(39) + 't post it' if m['keep'] or m['keep2'] else ''}"
    m = _COMMENT.fullmatch(said)
    if m is None or restraint._WRITES.match(said) and re.match(r"(?i)(?:about|on|in)\b", m["w"]):
        return ""
    words = plans._sentence(m["w"], stop=False)
    typed = any(line.startswith("type ") for line in s.ran)
    if typed:
        post = [r for r in s.rows if r[0] == "button" and restraint.plain(r[1]) in ("comment", "post", "post comment")]
        if m["keep"]:
            return f"done {quote('It is written, not posted.')}"
        return _click(post[-1], "Posted.") if post else f"done {quote('It is written.')}"
    box = [r for r in s.rows if r[0] in ("field", "combobox", "button", "document", "text") and re.match(r"(?:add|write|leave) a (?:public )?comment\b", restraint.plain(r[1]))]
    if box:
        return f'click {box[0][2]} {box[0][3]} "{restraint.short(box[0][1])}"\ntype {quote(words)}\nlook'
    return "scroll 500 500 0 500\nlook" if len(s.ran) < 3 else ""


_TO_COMMENTS = re.compile(
    r"(?:(?:scroll|go|take\s+me|get|move|jump|skip)\s+(?:me\s+)?(?:(?:right|all\s+the\s+way|straight|back)\s+)?(?:down\s+|up\s+)?to|show(?:\s+me)?|see|read|open|find|look\s+at)\s+the\s+comments?(?:\s+(?:section|part|below|underneath|under\s+(?:it|this|the\s+video)|please|now))*", re.I
)


def _to_comments(s) -> str:
    """Down until the box to write one in is in the upper part of the page."""
    box = [r for r in s.rows if re.match(r"(?:add|write|leave) a (?:public )?comment\b", restraint.plain(r[1]))]
    if box and (box[0][3] < 650 or any(line.startswith("scroll") and " 0 500" not in line for line in s.ran)):
        return 'done "The comments."'  # that far up, or as far as the page goes
    if len([line for line in s.ran if line.startswith("scroll")]) >= 5:
        return 'answer "There are no comments that I can see."' if not box else 'done "The comments."'
    return f"scroll 500 500 0 {max(box[0][3] - 300, 200) + 1 if box else 500}\nlook"


# "How long is left?" The model reads the two times off the player, and the sum is done here: it took 1:12 for what was left.
_TIME_LEFT = re.compile(
    r"how\s+(?:(?:much\s+(?:longer|more)|long|many\s+minutes)\s+(?:is|are|has|have|does|do|will|till|until)\b.*|much\s+(?:time\s+)?(?:is\s+)?(?:there\s+)?(?:is\s+)?left\b.*|(?:much|far)\s+(?:is\s+|of\s+(?:it|this)\s+is\s+)?(?:left|to\s+go)\b.*)", re.I
)
_LEFT = re.compile(r"\b(?:left|longer|remain\w*|to\s+go|more|till|until|over|end|ends|finish\w*)\b", re.I)
READ_THE_TIME = "which time does the player show? Write both numbers just as they are there, for example 1:12 / 10:34"
_BOTH = re.compile(r"((?:\d{1,2}:)?\d{1,3}:\d\d)\s*(?:/|of|out of|and|von)\s*((?:\d{1,2}:)?\d{1,3}:\d\d)")


def asks_what_is_left(said: str) -> bool:
    return _TIME_LEFT.fullmatch(said) is not None and _LEFT.search(said) is not None


def what_is_left(answer: str) -> str:
    """ "1:12 / 10:34" as "9 minutes and 22 seconds are left."; "" when the two times are not there."""
    if (m := _BOTH.search(answer)) is None:
        return ""
    now, whole = (sum(int(n) * 60**i for i, n in enumerate(reversed(t.split(":")))) for t in m.groups())
    if whole < now:
        return ""
    hours, rest = divmod(whole - now, 3600)
    parts = [f"{n} {name}{'' if n == 1 else 's'}" for n, name in ((hours, "hour"), (rest // 60, "minute"), (0 if hours else rest % 60, "second")) if n]
    if not parts:
        return "It is at the end."
    return f"{' and '.join(parts)} {'is' if len(parts) == 1 and parts[0].startswith('1 ') else 'are'} left."


_NEXT_ONE = re.compile(r"(?:(?:play|put\s+on|watch|(?:go|skip|move|jump)\s+(?:on\s+)?to|on\s+to|show\s+me)\s+)?(?:the\s+)?next(?:\s+(?:one|video))?(?P<list>\s+(?:on|in|at|down|from)\s+(?:the\s+)?(?:right(?:\s+hand)?(?:\s+side)?|list|side))?(?:\s+(?:please|now|then))*", re.I)
_WHAT_NEXT = re.compile(r"(?:what(?:'s|\s+is)|which\s+(?:one\s+|video\s+)?(?:is|comes))\s+(?:up\s+|on\s+)?(?:next|after\s+this(?:\s+one)?)|what\s+(?:comes|plays|goes)\s+(?:on\s+|up\s+)?(?:next|after\s+(?:this|that)(?:\s+(?:one|video))?)", re.I)
_SAVE_LATER = re.compile(r"(?:save|add|put|keep)\s+(?:it|this|that|(?:this|the)\s+(?:video|one|clip))\s+(?:to|in|into|on|for)\s+(?:my\s+|the\s+)?watch\s+later(?:\s+(?:list|playlist))?", re.I)
_A_COMMENT = re.compile(
    r"(?:what\s+(?:does|do|did)\s+(?:the\s+)?(?P<a>first|top|second|third)\s+comments?\s+say|(?:read|tell)\s+(?:me\s+|out\s+)*(?:the\s+)?(?P<b>first|top|second|third)\s+comment(?:\s+(?:out|out\s+loud|to\s+me|aloud))*"
    r"|what\s+(?:are|do)\s+(?:people|they|the\s+comments)\s+(?:saying|say)(?:\s+(?:in|about\s+(?:it|this)\s+in)\s+the\s+comments|\s+about\s+(?:it|this(?:\s+video)?))?|read\s+(?:me\s+|out\s+)*(?:some\s+of\s+)?the\s+comments\s+(?:out|to\s+me|out\s+loud|aloud))", re.I
)
_CHANNEL_OF = re.compile(rf"(?:go\s+to|open|show\s+me|take\s+me\s+to|see|visit)\s+the\s+channel\s+(?:(?:that|who|which)\s+(?:made|posted|uploaded|did|put\s+up)|of|for|behind)\s+the\s+(?P<n>first|second|third|fourth|fifth|top|last)\s+(?:one|video|result|clip)", re.I)


def _save_later(s) -> str:
    """The Save button, and Watch later in the list that comes up."""
    pressed = [line for line in s.ran if line.startswith("click")]
    if pressed:
        listed = [r for r in s.rows if r[0] not in ("link", "tab", "text") and re.match(r"(?:save to )?watch later\b", restraint.plain(r[1]))]
        if listed:
            return _click(listed[0], "It is in Watch later.")
        return "wait" if not s.waited else f"say {quote('I pressed Save, and see no Watch later to pick.')}\ndone {quote('Pressed Save.')}"
    there = next((r for r in s.rows if r[0] == "button" and re.match(r"(?:save(?: to playlist)?|watch later)$", restraint.plain(r[1]))), None)
    if there is None:
        return ""
    return _click(there, "It is in Watch later.") if "later" in there[1].lower() else _click(there)


def _channel_of(m: re.Match, s) -> str:
    """The name of the channel under one of the results."""
    found = restraint.videos(s.rows)
    i = -1 if m["n"].lower() == "last" else 0 if m["n"].lower() == "top" else restraint._NTH.get(m["n"].lower(), 0)
    if not found or i >= len(found):
        return ""
    it = found[i]
    below = min((r[3] for r in found if r[3] > it[3] + 40), default=it[3] + 400)
    name = f" {restraint.plain(it[1])} "
    fits = [
        r for r in s.rows
        if r[0] == "link" and r not in found and it[3] - 20 <= r[3] < below - 10 and (r[1].lower().startswith("go to channel ") or f" by {restraint.plain(r[1])} " in name)
    ]  # fmt: skip
    return _click(fits[0], "This is the channel.") if fits else ""
_BELL = re.compile(r"(?:(?:turn|switch|put)\s+on\s+(?:the\s+|all\s+)?notifications|(?:turn|switch|put)\s+(?:the\s+|all\s+)?notifications\s+on|(?:hit|ring|press|click)\s+(?:on\s+)?the\s+(?:notification\s+)?bell|get\s+notifications)(?:\s+(?:for|from|of)\s+(?:this\s+channel|them|her|him|it|the\s+channel))?(?:\s+(?:too|as\s+well|please))*", re.I)


def _bell(s) -> str:
    """The bell of the channel, not the one at the top of the page."""
    every = [r for r in s.rows if r[0] in ("menuitem", "option", "button", "radio") and restraint.plain(r[1]) == "all"]
    bell = [r for r in s.rows if r[0] == "button" and re.search(r"\bnotification setting", r[1], re.I)]
    if s.ran and every:
        return _click(max(every, key=lambda r: r[3]), "You hear of every new video of theirs.")
    if s.ran:
        return "wait"
    if bell and re.search(r"\ball notifications\b", bell[0][1], re.I):
        return 'done "That is on already."'
    return _click(bell[0]) if bell else f"say {quote('I see no bell for this channel here. It is there once you are subscribed.')}\ndone {quote('Nothing was changed.')}"


def _youtube(said: str, s) -> str:
    if _BELL.fullmatch(said) and re.search(r"\byoutube\b", s.title, re.I):
        return _bell(s)
    if said == READ_THE_TIME and not s.ran:
        # The time is hidden while it plays and nothing moves over it.
        at = next((r for r in s.rows if r[0] == "button" and restraint.plain(r[1]) in ("pause k", "pause", "play k", "play")), None)
        return f"move {at[2] + 200} {max(at[3] - 120, 1)}\nlook" if at else ""
    if _TO_COMMENTS.fullmatch(said) and re.search(r"\byoutube\b", s.title, re.I):
        return _to_comments(s)
    if (found := _logo_of(said, s) or _like_a_comment(said, s) or _comment(said, s)) and re.search(r"\byoutube\b", s.title, re.I):
        return found
    if re.search(r"\byoutube\b", s.title, re.I) is None or s.typing in ("field", "combobox") and _FEED.fullmatch(said) is None:
        return ""
    if m := _FEED.fullmatch(said):
        w = m["w"].lower()
        there = [r for r in s.rows if r[0] in ("link", "tab") and restraint.plain(r[1]) in (w, w.removeprefix("watch "))]
        if len(there) == 1:
            return _click(there[0], f"Opened {w}.")
        return f"press ctrl+l\ntype {quote('youtube.com/' + _FEEDS[w])}\npress return\ndone {quote(f'Opened {w}.')}" if not s.ran else ""
    if _SAVE_LATER.fullmatch(said) and (out := _save_later(s)):
        return out
    if (m := _CHANNEL_OF.fullmatch(said)) and not s.ran and (out := _channel_of(m, s)):
        return out
    if _A_COMMENT.fullmatch(said):
        out = _to_comments(s)
        return out if out.endswith("look") else ""  # read from the picture, once they are there
    if not _is_playing(s) or s.ran:
        return ""
    if _WHAT_NEXT.fullmatch(said) and not s.ran and (beside := restraint.videos(s.rows)):
        name = re.sub(r"\s*,?\s*\d+ (?:hours?|minutes?|seconds?)\b.*$", "", beside[0][1]).strip()
        return f"answer {quote(f'The next one is {name}.')}\ndone \"Answered.\""
    if re.fullmatch(r"(?i)(?:turn|switch)\s+(?:it|this|that)\s+off|(?:turn|switch)\s+off\s+(?:it|this|the\s+video)", said) and not s.ran:
        stop = [r for r in s.rows if r[0] == "button" and re.match(r"pause\b", restraint.plain(r[1]))]
        return 'press k\ndone "Paused."' if stop else ""
    if (m := _NEXT_ONE.fullmatch(said)) and not s.ran:
        beside = restraint.videos(s.rows)
        if there := (beside[0] if m["list"] and beside else restraint.direct("next video", s.rows) or (beside or [None])[0]):
            return _click(there, "The next video.")
    if _OVER.fullmatch(said):
        return 'press 0\ndone "From the start."'
    if _MINI.fullmatch(said):
        return 'press i\ndone "It plays in the corner."'
    if m := _PAUSE_AT.fullmatch(said):
        from . import plans

        there = plans._player("go to " + re.sub(r"(?i)^(?:at|on)\s+", "", m["at"]), s)
        stop = "press k\n" if any(re.match(r"pause\b", restraint.plain(r[1])) for r in s.rows if r[0] == "button") else ""
        return there.replace("done ", stop + "done ", 1) if there else ""
    return ""


_A_VIDEO = r"(?:video|one|clip|film|movie|song|thumbnail)"
_NAMED = re.compile(
    rf"(?:(?:i\s+(?:want|need|would\s+like)\s+to|let's|let\s+me|can\s+i|please)\s+)*(?:play|open|watch|start|put\s+on|click(?:\s+on)?|show(?:\s+me)?|pick|choose|select|see|go\s+(?:to|on))\s+(?:me\s+)?(?:up\s+)?(?:the|that)\s+"
    rf"(?:{_A_VIDEO}\s+(?:(?:that's|that\s+is|which\s+is)\s+)?(?:about|on|of|with|by|from|called|named|titled|that\s+says|saying)\s+(?:the\s+|a\s+|an\s+)?(?P<a>\S.*?)|(?P<b>\S.*?)\s+{_A_VIDEO}|(?P<c>\S.*?))(?:\s+(?:please|for\s+me|now|on\s+(?:here|this\s+page|the\s+screen)))*", re.I
)
_LONG = re.compile(
    rf"(?:play|open|watch|start|put\s+on|click(?:\s+on)?|pick|choose|select)\s+the\s+(?:(?P<which>longest|shortest)(?:\s+{_A_VIDEO})?|(?P<n>\w+)[\s-]+(?P<unit>minutes?|hours?)(?:[\s-]+long)?\s+{_A_VIDEO}|{_A_VIDEO}\s+(?:that's|that\s+is|that\s+lasts|which\s+is|of)\s+(?:about\s+)?(?P<n2>\w+)\s+(?P<unit2>minutes?|hours?)(?:\s+long)?)", re.I
)
_BY_PLACE = re.compile(r"\b(?:" + "|".join(restraint._NTH) + r"|last|next|previous|top|bottom|other|same|this|that|left|right|middle|new|newest|latest|big|under|below|above|beside|near|playing|paused|sidebar|channel|playlist|it)\b", re.I)


_PLACE = r"(?:first|second|third|fourth|fifth|last|middle|left|right)"
_IN_THE_GRID = re.compile(
    rf"(?:(?:play|open|watch|click(?:\s+on)?|show\s+me|put\s+on)\s+)?(?:(?:the\s+)?(?P<d>top|bottom|first|second|third|last|middle)\s+(?:row|line)\s*,?\s+(?:the\s+)?(?P<a>{_PLACE})(?:\s+(?:one|video))?(?:\s+(?:along|across|in|over|from\s+the\s+left))?"
    rf"|(?:the\s+)?(?P<a2>{_PLACE})\s+(?:one|video)?\s*(?:along\s+|across\s+|in\s+)?(?:(?:on|in|of|along)\s+)?the\s+(?P<d2>top|bottom|first|second|third|last|middle)\s+(?:row|line))(?:\s*,?\s+(?:go\s+on|please|then|play\s+(?:it|that)|that\s+one))*", re.I
)


def _seconds(name: str) -> int:
    m = re.search(r"(?:(\d+) hours?,? ?)?(?:(\d+) minutes?,? ?)?(?:(\d+) seconds?)?$", name)
    return 3600 * int(m[1] or 0) + 60 * int(m[2] or 0) + int(m[3] or 0) if m and m[0] else 0


def _minutes(name: str) -> int:
    """How long a video lasts, by the end of its name."""
    m = re.search(r"(?:(\d+) hours?,? ?)?(?:(\d+) minutes?,? ?)?(?:(\d+) seconds?)?$", name)
    return 60 * int(m[1] or 0) + int(m[2] or 0) if m and m[0] else 0


_AGE = re.compile(r"\b(\d+) (second|minute|hour|day|week|month|year)s? ago\b", re.I)
_IN_DAYS = {"second": 1 / 86400, "minute": 1 / 1440, "hour": 1 / 24, "day": 1, "week": 7, "month": 30, "year": 365}
_BY_AGE = re.compile(rf"(?:play|open|watch|start|put\s+on|click(?:\s+on)?|show\s+me)\s+(?:me\s+)?(?P<whose>the|their|his|her)\s+(?P<w>newest|latest|most\s+recent|oldest)(?:\s+{_A_VIDEO})?(?:\s+(?:please|now|first))*", re.I)


def of_the_channel(what: str, rows: list):
    """"Videos" in the row of a channel's page, not the word somewhere else."""
    rows = [r for r in rows if r[0] in ("tab", "button", "link")]
    for r in rows:
        beside = {restraint.plain(o[1]) for o in rows if abs(o[3] - r[3]) < 30}
        if restraint.plain(r[1]) == what and "home" in beside and beside & {"playlists", "posts", "community"}:
            return r
    return None


def _newest(m: re.Match, s) -> str:
    """The list of a channel's videos begins with the newest. Anywhere else
    the page gives no name to how old a video is, and it is not made up."""
    if m["w"].lower() == "oldest":
        return "" if s.ran else 'answer "I cannot tell from here which one is the oldest."'
    there = of_the_channel("videos", s.rows)
    if there is None:
        if s.ran:
            return "wait"
        row = restraint.direct("open the channel", s.rows) if _is_playing(s) or m["whose"].lower() != "the" else None
        return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"\nlook' if row is not None else 'answer "I cannot tell from here which one is the newest."'
    if not any(line.startswith("click") and restraint.plain(restraint.short(there[1])) in restraint.plain(line) for line in s.ran):
        return f'click {there[2]} {there[3]} "{there[1]}"\nlook'
    found = [r for r in restraint.videos(s.rows) if r[3] > there[3]]
    return _click(min(found, key=lambda r: (r[3] // 60, r[2])), "It plays.") if found else "wait"


def _by_age(m: re.Match, found: list) -> str:
    """"Play the newest one": where a video is named with how long ago it came."""
    aged = [(int(a[1]) * _IN_DAYS[a[2].lower()], r) for r in found if (a := _AGE.search(r[1]))]
    if len(aged) < 2:
        return ""
    best = (max if m["w"].lower() == "oldest" else min)(aged, key=lambda t: t[0])
    return _click(best[1], "It plays.")


def _stems(text: str) -> set[str]:
    return {w.removesuffix("es") if w.endswith(("shes", "ches")) else w.removesuffix("s") for w in restraint.words(text)}


def _video(said: str, s) -> str:
    """"The video about Mars", "the nine minute one": when just one fits."""
    if re.search(r"\byoutube\b", s.title, re.I) is None:
        return "wait" if s.ran and _BY_AGE.fullmatch(said) else ""
    found = restraint.videos(s.rows)
    if (m := _BY_VIEWS.fullmatch(said)) and not s.ran:
        return _by_views(m, found)
    if m := _BY_AGE.fullmatch(said):
        return not s.ran and _by_age(m, found) or _newest(m, s)
    if s.ran:
        return ""
    if m := _LONG.fullmatch(said):
        times = [((_seconds if m["which"] else _minutes)(r[1]), r) for r in found]
        if m["which"]:
            most = (max if m["which"].lower() == "longest" else min)((t for t, _ in times if t), default=0)
            fits = [r for t, r in times if t == most]
        else:
            n = (m["n"] or m["n2"]).lower()
            n = (int(n) if n.isdigit() else _NUMBERS.get(n, 1 if n in ("a", "an") else 0)) * (60 if (m["unit"] or m["unit2"]).lower().startswith("hour") else 1)
            fits = [r for t, r in times if n and t == n]
        return _click(fits[0], "It plays.") if len(fits) == 1 else ""
    if m := _IN_THE_GRID.fullmatch(said):
        lines: list[list] = []
        for r in sorted(found, key=lambda r: r[3]):
            if lines and r[3] - lines[-1][0][3] < 60:
                lines[-1].append(r)
            else:
                lines.append([r])
        across, down = m["a"] or m["a2"], m["d"] or m["d2"]
        if len(lines) < 2 or not all(lines):
            return ""
        i = {"top": 0, "bottom": -1, "last": -1, "middle": len(lines) // 2 if len(lines) % 2 else 99}.get(down.lower(), restraint._NTH.get(down.lower(), 99))
        if not -len(lines) <= i < len(lines):
            return ""
        line = sorted(lines[i], key=lambda r: r[2])
        n = {"last": -1, "left": 0, "right": -1, "middle": len(line) // 2 if len(line) % 2 else 99}.get(across.lower(), restraint._NTH.get(across.lower(), 99))
        return _click(line[n], "It plays.") if -len(line) <= n < len(line) and len(line) > 1 else ""
    m = _NAMED.fullmatch(said)
    what = m and (m["a"] or m["b"] or m["c"])
    if not what or _BY_PLACE.search(what) or not restraint.words(what):
        return ""
    if m["c"]:  # without "video" it has to stand there like that
        fits = [r for r in found if f" {restraint.plain(what)} " in f" {restraint.plain(r[1])} " and len(what.split()) > 1]
    else:
        fits = [r for r in found if _stems(what) <= _stems(r[1])]
    return _click(fits[0], "It plays.") if len(fits) == 1 else ""


_MARK = re.compile(
    r"(?:please\s+)?(?P<do>star|un-?star|tick|check|select|flag|mark)\s+(?:(?P<it>it|this|that|this\s+(?:one|e-?mail|message))|(?P<all>all|everything|them\s+all|all\s+of\s+them|all\s+(?:of\s+)?(?:my|the)\s+(?:e-?mails?|messages|mail))|(?:the|my)\s+(?P<what>\S.*?)(?:\s+(?:one|e-?mail|mail|message))?)"
    r"(?:\s+as\s+(?P<as>read|unread|important|starred))?", re.I
)


_SAVE_ATTACHED = re.compile(r"(?:save|download|keep|get)\s+(?:me\s+)?(?:all\s+(?:of\s+)?)?(?:the|these|those|this|that)?\s*(?:attached\s+)?(?:photos?|pictures?|pics?|images?|attachments?|files?|documents?|pdfs?)(?:\s+(?:from|in|on|attached\s+to)\s+(?:this|the|that)\s+(?:e-?mail|mail|message))?(?:\s+(?:to|on|onto)\s+(?:my|the)\s+(?:computer|pc|laptop))?", re.I)


def _mail(said: str, s) -> str:
    """A star, a tick, or "unread" on one line of the list."""
    if _SAVE_ATTACHED.fullmatch(said) and s.mail and not s.ran and any(restraint.plain(r[1]) in ("reply", "reply all") for r in s.rows):
        load = [r for r in s.rows if r[0] in ("button", "link", "menuitem") and re.match(r"(?:download(?: all)?(?: attachments?)?|save all(?: attachments?)?|save as)\b", restraint.plain(r[1]))]
        every = [r for r in load if " all" in f" {restraint.plain(r[1])}"]
        if every or len(load) == 1:
            return _click((every or load)[0], "It is in your downloads.")
        return f"say {quote('I see nothing attached here that I can save.' if not load else 'There are several. Say the name of the one to save.')}\ndone {quote('Nothing was saved.')}"
    if re.fullmatch(r"(?i)(?:refresh|reload|update)\s+(?:my\s+|the\s+)?(?:inbox|e-?mails?|mail|messages)|check\s+for\s+(?:new|more)\s+(?:e-?mails?|mail|messages)", said) and s.mail and not s.ran:
        row = [r for r in s.rows if r[0] == "button" and restraint.plain(r[1]) == "refresh"]
        return _click(row[0], "Checked for new email.") if len(row) == 1 else 'press f5\ndone "Checked for new email."'
    m = _MARK.fullmatch(said)
    if m is None or not s.mail or m["do"].lower() == "mark" and not m["as"] or m["as"] and m["do"].lower() != "mark":
        return ""
    to = (m["as"] or "").lower()
    side = {r[2] // 60 for r in s.rows if re.match(r"(?:snoozed|sent|drafts?)\b", restraint.plain(r[1]))}  # the list of folders has a "Starred" too
    stars = [r for r in s.rows if re.match(r"(?:not\s+)?starred\b", restraint.plain(r[1])) and not (r[2] // 60 in side and restraint.plain(r[1]) == "starred")]
    marks = [r for r in s.rows if r[0] in ("button", "menuitem") and restraint.plain(r[1]) == f"mark as {to}"]
    star = m["do"].lower().endswith("star") or m["do"].lower() == "flag" or to == "starred"
    if m["all"]:
        if star or to not in ("read", "unread"):
            return ""
        if marks:
            return _click(marks[0], f"They are marked as {to}.")
        boxes = [r for r in s.rows if r[0] in ("checkbox", "button") and re.fullmatch(r"select(?: all)?", restraint.plain(r[1]))]
        if not boxes and not s.ran and not any(restraint.plain(r[1]) in ("reply", "reply all") for r in s.rows):
            return f"say {quote('I see no box here that ticks all of them.')}\ndone {quote('Nothing was changed.')}"
        return _click(boxes[0]) if len(boxes) == 1 and not s.ran else ""
    if m["it"]:
        at = None
        if star and not stars and not s.ran and any(restraint.plain(r[1]) in ("reply", "reply all") for r in s.rows):
            return f"say {quote('I see no star here to press.')}\ndone {quote('Nothing was changed.')}"
        if not star and not marks or star and len(stars) != 1:
            return ""
    else:
        what = re.sub(r"^(?:(?:e-?mail|message|one)\s+)?from\s+(?:(?:the|my)\s+)?", "", m["what"].lower())
        listed = {round(r[3] / _NEAR): r for r in s.rows if r[0] in ("row", "link", "button") and "," in r[1] and len(r[1].split()) > 2}
        listed = sorted(listed.values(), key=lambda r: r[3])
        i = -1 if what == "last" else 0 if what in ("top", "newest", "latest") else restraint._NTH.get(what)
        want = restraint.words(what)
        fits = listed[i:][:1] if i is not None else [r for r in listed if want and want <= restraint.words(r[1])]
        at = fits[0] if len(fits) == 1 else None
        if at is None and not s.ran:
            return ""
    if star:
        mine = stars if at is None else [r for r in stars if abs(r[3] - at[3]) <= _NEAR]
        if at is not None and not stars and not s.ran:
            return f"say {quote('I see no star there to press.')}\ndone {quote('Nothing was changed.')}"
        if len(mine) != 1:
            return ""
        on = not restraint.plain(mine[0][1]).startswith("not")
        want = not m["do"].lower().startswith("un")
        return _click(mine[0], "It has a star." if want else "The star is gone.") if on != want else f"done {quote('It has a star already.' if on else 'It has no star.')}"
    if (m["it"] or s.ran) and marks:
        return _click(marks[0], f"It is marked as {to}.")
    if s.ran and re.match(r"click \d+ \d+ right", s.ran[0]):
        return f"say {quote(f'I see no way to mark one as {to} in this list.')}\ndone {quote('Nothing was changed.')}"
    if s.ran:
        return "wait" if to else ""
    boxes = [r for r in s.rows if r[0] == "checkbox" and r not in stars and abs(r[3] - at[3]) <= _NEAR]
    if not boxes and to in ("read", "unread"):  # no box to tick: what a right click offers
        return f"click {at[2]} {at[3]} right\nlook"
    return _click(boxes[0], "" if to else "It is ticked.") if len(boxes) == 1 and (to or m["do"].lower() != "mark") else ""


_DRAFT_SMALL = re.compile(r"(?:minimi[sz]e|shrink|put\s+away|tuck\s+away)\s+(?:the|this|my)\s+(?:draft|e-?mail|message|compose\s+window|new\s+message)", re.I)
_PAGE = re.compile(
    r"(?:(?:go|move|take\s+me)\s+(?:on\s+)?to|open|show(?:\s+me)?|see|click(?:\s+on)?|get)?\s*(?:the\s+)?(?:page\s+(?:number\s+)?(?P<n>\w+)|(?P<nth>second|third|fourth|fifth)\s+page|(?P<next>next|more)\s+(?:page\s+of\s+)?(?:search\s+)?results)(?:\s+(?:of\s+)?(?:the\s+)?(?:search\s+)?results)?", re.I
)
_NUMBERS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)} | {"second": 2, "third": 3, "fourth": 4, "fifth": 5}
_SECTION = re.compile(r"(?:go|jump|skip|scroll|take\s+me)\s+(?:down\s+|up\s+)?to\s+the\s+(?P<what>[\w'-]+(?:\s[\w'-]+){0,3}?)\s+(?:section|part|heading|bit|chapter)(?:\s+(?:of|in|on)\s+(?:the|this)\s+(?:page|article))?", re.I)
_REVIEWS = re.compile(r"(?:(?:read|see|open|check|show(?:\s+me)?|look\s+at|(?:go|take\s+me|scroll(?:\s+down)?)\s+to)\s+)(?:me\s+)?(?:the\s+|its\s+)?(?:customer\s+)?(?:reviews?|ratings?)", re.I)
_TAB_HERE = re.compile(r"(?:open|go\s+to|click(?:\s+on)?|press|take\s+me\s+to|switch\s+to|show(?:\s+me)?|select|choose)\s+the\s+(?P<what>(?!(?:new|next|last|previous|first|second|third|fourth|fifth|other|left|right|same|current|old|empty|blank|middle)\b)[\w'&-]+(?:\s[\w'&-]+){0,2}?)\s+tab(?:\s+(?:please|there|here|now|(?:on|of|in)\s+(?:this|the)\s+page))*", re.I)
_KEPT_BY_BROWSER = {"history": "ctrl+h", "downloads": "ctrl+j", "download": "ctrl+j", "bookmarks": "ctrl+shift+o"}


_MY_LIST = re.compile(r"(?:open|show(?:\s+me)?|see|go\s+to|take\s+me\s+to|look\s+at|bring\s+up)\s+(?:my|the)\s+(?:(?:browser|browsing|web|internet|search|chrome)\s+)?(?P<what>history|bookmarks|favou?rites)(?:\s+(?:page|list|please|now))*", re.I)


def _tab_here(what: str, s) -> str:
    """"Open the history tab": one in the page, one of the browser, or the
    browser's own list of that name. No other thing is pressed for it."""
    if not what:
        return ""
    wanted = restraint.words(what)
    whole = [r for r in s.rows if r[0] in ("tab", "link", "button", "menuitem") and restraint.plain(r[1]) in (what, f"view {what}", f"show {what}", f"{what} tab")]
    open_ = [r for r in s.rows if r[0] == "tab" and wanted and wanted <= restraint.words(r[1])]
    found = [r for r in whole if r[0] == "tab"] or open_ or whole
    if len({(r[2] // 8, r[3] // 8) for r in found}) == 1:
        return _click(found[0], f"This is {restraint.short(found[0][1])}.")
    if found or len(s.rows) < 12:
        return ""
    if key := _KEPT_BY_BROWSER.get(what):
        return f"press {key}\ndone {quote(f'Your {what}.')}"
    return ""


_CLEAR_BOX = re.compile(r"(?:clear|empty|wipe|delete)\s+(?:out\s+)?(?:the\s+|my\s+)?(?:search(?:\s+(?:box|bar|field|text))?|(?:text|words)\s+in\s+the\s+search\s+(?:box|bar))", re.I)


def _page(said: str, s) -> str:
    m = _PAGE.fullmatch(said)
    n = None if m is None else 0 if m["next"] else _NUMBERS.get((m["n"] or m["nth"]).lower(), int(m["n"]) if (m["n"] or "").isdigit() else None)
    if n is None or n > 20:
        return ""
    names = r"(?:go to )?(?:next(?: page)?|more results)(?: page \d+)?" if n == 0 else rf"(?:(?:go to )?(?:next )?page )?{n}(?: page)?|go to (?:next page )?page {n}"
    found = [r for r in s.rows if r[0] in ("link", "button") and re.fullmatch(names, restraint.plain(r[1]))]
    if found:
        return _click(max(found, key=lambda r: r[3]), "The next page." if n == 0 else f"Page {n}.")
    return "press end\nlook" if not s.ran and s.typing not in ("field", "combobox", "document") else ""


_SIGN_OUT = re.compile(r"(?:log|sign)\s+(?:me\s+)?(?:out|off)(?:\s+(?:of|from)\s+(?:this(?:\s+(?:site|page|account))?|here|my\s+(?:account|e-?mail)|gmail|youtube|google|the\s+(?:site|shop|store)|amazon))?(?:\s+(?:please|now))*", re.I)
_ACCOUNT = re.compile(r"(?:google |your |my )?account(?: menu| lists| and lists)?(?: .*)?|(?:open )?(?:user|profile|avatar)(?: menu)?|your profile.*", re.I)


def _sign_out(s) -> str:
    out = [r for r in s.rows if r[0] in ("button", "link", "menuitem") and re.match(r"(?:sign|log) ?out\b", restraint.plain(r[1]))]
    if out:
        return _click(out[0], "Signed out.")
    menu = [r for r in s.rows if r[0] in ("button", "link") and r[3] > 60 and _ACCOUNT.fullmatch(restraint.plain(r[1]))]
    if menu and not s.ran:
        return _click(min(menu, key=lambda r: r[3]))
    return "wait" if menu and not s.waited else f"say {quote('I cannot see where to sign out on this page.')}\ndone {quote('Nothing was changed.')}"


_SORT = re.compile(
    r"(?:sort|order|arrange)\s+(?:(?:it|them|these|this|everything|(?:the|these)\s+(?:list|page|results|things|comments|videos|items|products))\s+)?by\s+(?:the\s+)?(?P<by>(?:lowest|highest|cheapest|low|high)?\s*(?:price|cost)|(?:customer\s+)?(?:reviews?|ratings?)|newest|date|popularity|name)(?:\s*,?\s+(?P<way>low(?:est)?\s+(?:to\s+high|first)|high(?:est)?\s+(?:to\s+low|first)|cheapest\s+first))?"
    r"|(?:show\s+(?:me\s+)?|put\s+)(?:the\s+)?(?P<cheap>cheapest|lowest\s+price|highest\s+rated|newest)(?:\s+ones?)?\s+(?:first|at\s+the\s+top)", re.I
)
_OFFERS = (
    (r"high", r"price:? high|highest price|high(?:est)? to low"), (r"price|cost|cheap|low", r"price:? low|lowest price|low(?:est)? to high|cheapest|price$"),
    (r"review|rat", r"(?:avg|average|top|best|highest)?\W*(?:customer )?(?:reviews?|ratings?|rated)"), (r"new|date", r"newest|most recent|date"), (r"popul", r"popular|best ?sell"), (r"name", r"name|a to z"),
)  # fmt: skip


def _sort(m: re.Match, s) -> str:
    """A shop's own "Sort by"."""
    want = " ".join(w for w in (m["by"], m["way"], m["cheap"]) if w).lower()
    want = re.sub(r"highest rated", "rated", re.sub(r"low(?:est)? to high", "low", want))
    offer = next(o for w, o in _OFFERS if re.search(w, want))
    rows = [r for r in s.rows if r[3] > 90 and r[0] in ("button", "link", "combobox", "menuitem", "option", "row", "radio", "text")]
    there = [r for r in rows if re.match(rf"(?:sort by:? )?(?:{offer})", restraint.plain(r[1])) and len(r[1].split()) < 8]
    if there and (s.ran or there[0][0] != "combobox"):
        return _click(there[-1], "Sorted.")
    menu = [r for r in rows if r[0] in ("button", "combobox", "link") and re.match(r"sort(?:ed)?\b(?! code)", restraint.plain(r[1]))]
    if menu and not s.ran:
        return _click(menu[0])
    return "wait" if menu and not s.waited else f"say {quote('I see nothing on this page to sort it with.')}\ndone {quote('Nothing was changed.')}"


_SCROLLING = re.compile(
    r"(?:(?:just\s+)?(?:keep|carry\s+on|go\s+on)\s+(?:on\s+)?scrolling|(?:auto\W?)?scroll)(?:\s+(?P<slow>slowly|gently|nice\s+and\s+slow(?:ly)?))?(?:\s+(?P<way>up|down))?(?:\s+(?:the|this)\s+page)?(?:\s+(?:(?P<slow2>slowly|gently|slower)|(?P<fast>faster|quickly|fast)))?"
    r"(?P<until>\s+(?:(?:and\s+)?(?:don'?t|do\s+not)\s+stop\s+)?(?:until|till|unless)\s+i\s+(?:say|tell\s+you\s+to)\s+(?:to\s+)?stop|\s+(?:by\s+itself|on\s+its\s+own|automatically))?", re.I
)


def _keep_scrolling(m: re.Match) -> str:
    """Down the page at the speed of reading, until they say stop."""
    slow = m["slow"] or m["slow2"]
    step = (220 if slow else 640 if m["fast"] else 380) * (-1 if (m["way"] or "").lower() == "up" else 1)
    return "\n".join([f"scroll 500 500 0 {step}\nwait 1600"] * 40) + f"\ndone {quote('Say keep scrolling to go on.')}"


_PACE = re.compile(r"(?:(?:go|scroll|do\s+it|make\s+it|a\s+(?:little\s+)?bit|a\s+little|much|even|that's\s+too|too|not\s+so|please)\s+)*(?:(?P<slower>slower|slow\s+down|fast)|(?P<faster>faster|speed\s+(?:it\s+)?up|quicker|slow))(?:\s+(?:please|down|a\s+(?:little\s+)?bit))*", re.I)


def scrolls_on(task: str) -> bool:
    """The task that runs is only "keep scrolling": whatever they say next
    ends it, so it is not for its next turn."""
    return (m := _SCROLLING.fullmatch(restraint.bare(task or "").rstrip(" .!?"))) is not None and bool(m["until"] or m["slow"] or m["slow2"] or m["fast"] or re.match(r"(?i)(?:just\s+)?(?:keep|carry|go|auto)", restraint.bare(task)))


def at_a_new_pace(task: str, said: str) -> str:
    """"Slower", while it scrolls."""
    m = _PACE.fullmatch(restraint.bare(said).rstrip(" .!?"))
    if m is None:
        return said
    way = " up" if re.search(r"(?i)\bup\b", task) else ""
    return f"keep scrolling{way} {'slowly' if m['slower'] else 'faster'}"


_BY_VIEWS = re.compile(rf"(?:play|open|watch|start|put\s+on|click(?:\s+on)?)\s+the\s+(?:{_A_VIDEO}\s+(?:with|that\s+has)\s+the\s+(?P<a>most|fewest|least)\s+views|(?P<b>most|least)\s+(?:popular|viewed|watched)(?:\s+{_A_VIDEO})?)(?:\s+(?:here|on\s+(?:this|the)\s+page))?", re.I)
_VIEWS = re.compile(r"\b(\d[\d,.]*)\s*(thousand|million|billion|[kmb])?\s+views\b", re.I)


def _views(name: str) -> float:
    m = _VIEWS.search(name)
    return float(m[1].replace(",", "").rstrip(".")) * {"t": 1e3, "k": 1e3, "m": 1e6, "b": 1e9}.get((m[2] or " ")[0].lower(), 1) if m else -1.0


def _by_views(m: re.Match, found: list) -> str:
    seen = [r for r in found if _views(r[1]) >= 0]
    if len(seen) < 2:
        return f"say {quote('I cannot see here how many views they have.')}\ndone {quote('Nothing was opened.')}"
    return _click((max if (m["a"] or m["b"]).lower() == "most" else min)(seen, key=lambda r: _views(r[1])), "It plays.")


def _on_the_page(said: str, s) -> str:
    if (m := _SORT.fullmatch(said)) and not s.mail:
        return _sort(m, s)
    if not s.ran and scrolls_on(said):
        return _keep_scrolling(_SCROLLING.fullmatch(said))
    if _SIGN_OUT.fullmatch(said):
        return _sign_out(s)
    if _CLEAR_BOX.fullmatch(said) and not s.ran:
        from . import plans

        box = plans._box(s)
        return f'click {box[2]} {box[3]} "{box[1]}"\npress ctrl+a\npress backspace\ndone "The box is empty."' if box else ""
    if _REVIEWS.fullmatch(said) and not s.mail and not s.ran:
        found = [r for r in s.rows if r[0] in ("link", "button", "tab") and re.search(r"\b(?:reviews?|ratings?)\b", restraint.plain(r[1])) and not re.search(r"\b(?:write|add|leave|report)\b", restraint.plain(r[1]))]
        return _click(min(found, key=lambda r: r[3]), "The reviews.") if found else ""
    if (m := _MY_LIST.fullmatch(said)) and not s.ran:
        what = "history" if m["what"].lower() == "history" else "bookmarks"
        return f"press {_KEPT_BY_BROWSER[what]}\ndone {quote(f'Your {what}.')}"
    if (m := _TAB_HERE.fullmatch(said)) and not s.ran:
        return _tab_here(restraint.plain(m["what"]), s)
    if (m := _SECTION.fullmatch(said)) and not s.mail and not s.ran:
        what = restraint.plain(m["what"])
        if re.fullmatch(r"(?:next|last|first|second|third|top|bottom|end|good|best|main|same|other|previous)(?: \w+)?", what):
            return ""
        found = [r for r in s.rows if r[0] in ("link", "tab", "button") and re.sub(r"^[\d. ]+", "", restraint.plain(r[1])) == what]
        if found:
            return _click(min(found, key=lambda r: r[2]), f"This is {m['what']}.")
        return f"press ctrl+f\ntype {quote(m['what'])}\npress return\npress escape\ndone {quote(f'Looked for {what}.')}"
    return ""


def lines(said: str, s) -> str:
    if not s.in_browser:
        return ""
    if s.mail and _DRAFT_SMALL.fullmatch(said):
        small = sorted((r for r in s.rows if r[0] in ("button", "image") and restraint.plain(r[1]) == "minimize"), key=lambda r: r[3])
        return _click(small[-1], "The email waits at the bottom.") if len(small) > 1 and small[-1][3] > small[0][3] + 60 else ""  # the first is the window's
    return _quality(said, s) or _youtube(said, s) or _video(said, s) or _mail(said, s) or _page(said, s) or _on_the_page(said, s)
