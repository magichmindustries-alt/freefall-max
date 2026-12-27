"""Requests whose lines are certain (voice app on Windows).

"Go to YouTube", "search for llt videos", "open notepad", "switch to Chrome",
"type hello world": what to do is plain from the words and from what is on the
screen, so the lines are written here, at once and with exactly the words the
user said. A small model takes half a second for the same lines, and now and
then corrects a name, searches in the wrong place or stops after the first
half. Whatever is not certain is left to the model ("").

  parts(task)     "open chrome, go to youtube and search for jazz" as three
                  requests, done one after the other
  lines(task, s)  the lines for one of them, given the screen `s`
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field, replace
from datetime import datetime

from ..commands import quote
from ..instant import spoken_marks
from ..open_links import instant_link
from . import chords, clocks, restraint, scrolling, sites, slides, when, wordings
from .restraint import Shown, bare, plain

# ------------------------------------------------------------------ the parts

_VERB = (
    r"(?:click|double[- ]click|right[- ]click|press|tap|hit|open|go|head|navigate|visit|search|look up|google|find|type|write|play|"
    r"pause|resume|subscribe|unsubscribe|like|dislike|save|send|close|select|choose|pick|copy|paste|cut|scroll|read|tell|show|"
    r"add|delete|remove|turn|put|set|download|watch|start|launch|stop|mute|unmute|share|reply|answer|minimi[sz]e|maximi[sz]e|"
    r"e-?mail(?=\s+(?!(?:it|that|this|them|address|from|about|tab|folder|one|app|page|is|was)\b)\w)|submit|print|rename|bookmark|check|uncheck|change|switch|clear|refresh|reload|archive|undo|redo|zoom|make (?:it|the|this|that|my|an?\s+(?:new\s+)?folder)|create an?\s+(?:new\s+)?folder|shrink|take(?=\s+(?:the\s+)?(?:subtitles?|captions?)\b)|come(?=\s+back\b)|"
    r"hide|get rid of|shut(?=\s+(?:the|this|that|it|my)\b)|take me to|get me|bring up|follow|unfollow|skip|exit|log ?in|sign ?in|get on(?:to)?|hop on|look for|shop for|put on|watch|calculate|solve|work out|do(?=\s+\d))"
)
_NEW_LINE_NEXT = r"|(?:\s*[,;.]\s*|\s+)(?:and\s+then|and|then)\s+(?=(?:on|in)\s+(?:the|a)\s+(?:next|new)\s+line\b)"
_JOIN = re.compile(
    rf"(?:\s*[,;.]\s*|\s+)(?:and\s+then|and\s+after\s+that|after\s+that|and\s+also|and|then|also)\s+(?:then\s+|also\s+|please\s+|just\s+)*(?={_VERB}\b)"
    rf"|\s*[,;.]\s+(?:please\s+)?(?={_VERB}\b){_NEW_LINE_NEXT}",
    re.I,
)
# After words to write, only these can be the next thing to do.
_AFTER_TEXT = re.compile(
    r"(?:\s*[,;.]\s*|\s+)(?:and\s+then|and\s+after\s+that|after\s+that|then)\s+(?:please\s+)?(?=" + _VERB + r"\b)"
    r"|(?:\s*[,;.]\s*|\s+)and\s+(?=(?:press|hit)\s+(?:the\s+)?(?:enter|return|tab|escape)\b|(?:save|send|post|submit|print)\s+(?:it|this|that|the\s+(?:file|note|document|e-?mail|message|letter))\b|(?:close|delete)\s+(?:it|this|that)\b)" + _NEW_LINE_NEXT,
    re.I,
)
_AFTER_SEARCH = re.compile(
    r"(?:\s*[,;.]\s*|\s+)(?:and\s+then|and\s+after\s+that|after\s+that|then)\s+(?:please\s+)?(?=" + _VERB + r"\b)"
    r"|(?:\s*[,;.]\s*(?:and\s+)?|\s+and\s+)(?=(?:play|open|click|select|choose|pick|watch|buy|add|show|read|go|like|save|download|scroll|tell)\s+"
    r"(?:on\s+|to\s+|down\b|me\b)*(?:the|a|an|one|it|that|this|first|second|third|last|top|to|me)?\b)",
    re.I,
)
_WRITING = re.compile(r"^(?:type|write|jot|note down|enter|put down)\b", re.I)
_SEARCHING = re.compile(r"^(?:search|look up|google|find)\b", re.I)
# A request that cannot be cut: what it says about when, how often and which
# holds for all of it, or one key is held while something else is done.
_WHOLE = re.compile(
    r"\b(?:if|when|whenever|unless|until|while|every|each|all of|keep|both|holding|hold|instead|at the same time|"
    r"times|again and again|repeat\w*)\b",
    re.I,
)
# A message is one thing from "write to Dana" to Send, whatever it says.
_MESSAGE = re.compile(
    r"^(?:reply|respond|answer|e-?mail|message|text|tell|ask|send|compose|draft|forward|write\s+back|get\s+back\s+to|new\s+(?:e-?mail|message))\b|"
    r"^write\s+to\b|^(?:type|write|make|create)\b(?!\s+(?:an?\s+)?(?:new\s+)?folder\b).*\b(?:e-?mail|message|reply|letter|comment|post|tweet)\b",
    re.I,
)
MOST_PARTS = 8


def _whole(said: str) -> bool:
    """What holds for all of a request keeps it in one piece; "every day" in
    the words of a note does not."""
    return _WHOLE.search(said if _WRITING.match(said) else _THEN_WORDS.split(said, maxsplit=1)[0]) is not None


_THEN_WORDS = re.compile(r"\s*,?\s+(?:and\s+then|and|then)\s+(?=(?:write|type|note\s+down|jot\s+down)\s+\S)", re.I)


# "Turn the bluetooth on and the wifi off"
_TWO_SWITCHES = re.compile(
    r"(?P<verb>turn|switch|put)\s+(?P<a>.+?)\s+(?P<x>on|off)\s+and\s+(?P<b>(?!turn|switch|put)\S.*?)\s+(?P<y>on|off)\W*", re.I
)
_IN_SETTINGS = re.compile(r"(?P<what>(?:turn|switch|enable|disable|change|set|show|find)\b.+?)\s+(?:in|from)\s+(?:the\s+|my\s+)?(?:windows\s+|computer\s+)?settings\W*", re.I)
# "Delete the email from the bank": it is opened first.
_MAIL_FROM = re.compile(
    r"(?P<verb>delete|archive|forward|read(?:\s+me)?(?:\s+out)?|reply\s+to|answer|respond\s+to)\s+(?P<mail>(?:the|that)\s+(?:e-?mail|mail|message)\s+(?:from|about)\s+(?:(?!\s(?:and|then)\s+(?:then\s+)?(?:delete|archive|open|read|reply|answer|mark|star|forward|go|put|get|send|tell|write|close|search|save|turn|play)\b).)+?|(?:the|my)\s+(?:first|second|third|fourth|fifth|top|last|latest|newest|most\s+recent)\s+(?:e-?mail|mail|message)(?=\s+(?:saying|and|that|with)\b|$))"
    r"(?P<say>\s+(?:saying|and\s+say|and\s+tell|that\s+says|with)\b.+)?",
    re.I,
)


_PLAY_ABOUT = re.compile(
    r"(?:play|watch|put\s+on|show)(?:\s+me)?\s+(?:a|an|some|any)\s+(?:\w+\s+)?(?:videos?|clips?|movies?|songs?)\s+(?:about|of|on|with|by|from)\s+(?P<a>.+?)(?:\s+(?:on|from)\s+youtube)?"
    r"|(?:play|watch|put\s+on)(?:\s+me)?\s+(?:some\s+|a\s+|an\s+)?(?P<b>.+?)\s+(?:on|from)\s+youtube",
    re.I,
)
_FIND_VIDEO = re.compile(
    r"(?:find|get|look\s+for|search\s+for|look\s+up)(?:\s+me)?\s+(?:a|an|some|any)\s+(?:videos?|clips?)\s+(?:about|of|on)\s+(?P<what>.+?)(?:\s+(?:on|from)\s+youtube)?(?P<play>\s*,?\s+and\s+(?:then\s+)?(?:play|watch|open|start|put\s+on)\s+(?:it|one|that|the\s+(?:first|top)(?:\s+(?:one|video|result))?))?", re.I
)
_MAKE_NOTE = re.compile(
    r"(?:make|write|create|take|leave|add|open)(?:\s+(?:me|down))?\s+a\s+(?:new\s+|quick\s+)?note(?:\s+(?:in|on)\s+notepad)?\s*(?:that\s+says|saying|and\s+(?:write|say)|to|that|:)\s+(?P<what>.+)",
    re.I | re.S,
)
_TAKE_DOWN = re.compile(
    r"(?:(?:take|write|jot|note)\s+(?:this|that)(?:\s+down)?(?:\s+for\s+me)?(?:\s*,\s+(?:will\s+you|please|(?:(?:because|since)\s+)?(?:my\s+hands|i(?:'m|\s+am)\s+(?:driving|cooking|holding|busy|in\s+the)|i\s+can'?t|before\s+i\s+forget))\b[^.:]*)?|take\s+(?:a\s+letter|dictation)|(?:here's|here\s+is|this\s+is)\s+what\s+(?:to\s+write|i\s+want\s+(?:you\s+)?to\s+(?:write|say)))\s*[:.,]\s+(?:please\s+)?(?P<what>\S.*)",
    re.I | re.S,
)
_FIND_FOLDER = re.compile(
    r"(?:find|look\s+for|locate|search\s+for)\s+(?P<what>(?:my|the)\s+.+?\s+(?:folder|file|document))\s+and\s+(?:then\s+)?open\s+it", re.I
)
_FROM_FOLDER = re.compile(
    r"(?:open|show\s+me|play)(?:\s+up)?\s+(?P<what>(?:my|the)\s+.+?)\s+(?:from|in|inside|that(?:'s|\s+is)\s+in)\s+(?P<where>(?:my|the)\s+\S+(?:\s+\S+)?\s+folder)", re.I
)
# "Open the letter that's in my documents"
_IN_THEIRS = re.compile(
    r"(?:open|show\s+me|play)(?:\s+up)?\s+(?P<what>(?:my|the|that)\s+(?:(?!\b(?:in|from)\b)[\w' -])+?)\s+(?:from|in|inside|(?:that's|that\s+is|which\s+is)\s+in)\s+(?:my|the)\s+(?P<where>documents|downloads|pictures|music|videos)(?:\s+folder)?(?:\s+please)?", re.I
)
_KEEP_PLAYING = re.compile(r"(?:keep\s+playing|unpause|continue|resume)(?:\s+(?:it|this|that|playing|watching|(?:the|this|my)\s+(?:video|movie|song|music|show)))*", re.I)
_TRASH = re.compile(r"(?:put|move|throw|send)\s+(?P<what>(?:this|that|the)(?:\s+(?:e-?mail|mail|message|one))?|it)\s+(?:in|into|to|in\s+to)\s+(?:the\s+|my\s+)?(?:trash|bin|garbage|trash\s+can)", re.I)
# "Archive the bank email", not "delete the first email" and not "delete the sent mail".
_NAMED_MAIL = re.compile(
    r"(?P<verb>delete|archive|get\s+rid\s+of|bin|trash|throw\s+(?:out|away)|remove)\s+(?:the|that)\s+(?P<who>(?!(?:first|second|third|fourth|fifth|top|last|latest|newest|oldest|next|previous|open|new|whole|entire|old|unread|sent|draft|spam|junk|other|same|current|selected)\b)[\w'&.-]+(?:\s+[\w'&.-]+)?)\s+(?:e-?mail|mail|message)", re.I
)
# "I have to finish my essay, it's in homework somewhere, can you open it?"
_ITS_IN = re.compile(
    r"(?:.*?\s)?(?:my|the|our)\s+(?P<what>[\w'-]+(?:\s[\w'-]+){0,3}?)\s*[,.]?\s+(?:it's|it\s+is|which\s+is|that's)\s+(?:somewhere\s+)?in(?:side)?\s+(?:my\s+|the\s+)?(?P<where>[\w'-]+(?:\s[\w'-]+)?)(?:\s+folder)?"
    r"(?:\s+(?:somewhere|i\s+think|maybe|i\s+guess|probably))*\s*[,.]?\s+(?:(?:so|and|then|can\s+you|could\s+you|please|just)\s+)*(?:open|find|get|show\s+me|bring\s+up|pull\s+up)\s+(?:it|that)(?:\s+(?:up|for\s+me|please))*", re.I
)
_OPEN_ITS_IN = re.compile(
    r"(?:open|play|find|get|show\s+me|pull\s+up|bring\s+up)(?:\s+up)?\s+(?P<what>(?:my|the|that)\s+[\w'-]+(?:\s[\w'-]+){0,3}?)\s*[,.]?\s+(?:it's|it\s+is|it\s+should\s+be|which\s+is|i\s+think\s+it's)\s+(?:somewhere\s+)?in(?:side)?\s+(?:my\s+|the\s+)?"
    r"(?P<where>[\w'-]+(?:\s[\w'-]+)?)(?:\s+folder)?(?:\s+(?:somewhere|i\s+think|maybe|i\s+guess|probably))*", re.I
)
_CLEAR_AND_WRITE = re.compile(
    r"(?:delete|clear|erase|remove|wipe|get\s+rid\s+of|scrap)\s+(?:everything|it\s+all|(?P<that>it|that|this)|all\s+(?:of\s+)?(?:it|this|that))\s*,?\s+(?:and|then|and\s+then)\s+"
    r"(?:write|type|put)\s+(?P<what>.+?)(?:\s+instead)?", re.I | re.S
)
# "Make it six, not five, and Sunday instead of Saturday".
_NOT = r"(?:\s*,?\s+(?:not|instead\s+of|rather\s+than)\s+)"
_NOT_BUT = re.compile(rf"(?:make\s+(?:it|that)|(?:it|that)\s+should\s+(?:say|be)|change\s+(?:it|that)\s+to|put)\s+(?P<a>\S.*?){_NOT}(?P<b>\S.*?)\s*,?\s+and\s+(?P<c>\S.*?){_NOT}(?P<d>\S.*)", re.I)
_MY_MAIL = re.compile(r"(?:check|open(?:\s+up)?|see|read|show\s+me|look\s+at|look\s+in|go\s+(?:in)?to|go\s+through|pull\s+up|get)\s+(?:my|our)\s+(?:e-?mails?|mail|inbox)", re.I)
_THE_NET = re.compile(r"(?:close|quit|exit|shut|get\s+out\s+of)(?:\s+down)?\s+the\s+(?:internet|web|net|web\s+browser)", re.I)
_THE_FILE = re.compile(r"open\s+(?:up\s+)?the\s+(?:file|document)\s+(?:(?:called|named)\s+)?(?P<what>(?!(?:explorer|menu|manager|tab|folder|from|in|on|about|that|with|i|we)\b)\S.*)", re.I)
_THEIR_VIDEOS = re.compile(
    r"(?:open|show(?:\s+me)?|see|go\s+to|list)\s+(?:all\s+)?(?:(?:of\s+)?(?:the\s+)?(?P<a>videos|playlists|shorts|posts)\s+(?:of|from|on|by)\s+(?:this|the|that)\s+(?:channel|creator|youtuber)|(?:of\s+)?(?:their|his|her|this\s+channel's|the\s+channel's)\s+(?:other\s+)?(?P<b>videos|playlists|shorts|posts))", re.I
)
_WANT_MODE = re.compile(r"(?:i\s+want|give\s+me|use|switch\s+to|go\s+to|change\s+to)\s+(?:the\s+)?(?P<way>dark|light)\s+(?:mode|theme)", re.I)
_ALL_DARK = re.compile(r"make\s+(?:it(?=\s+(?:dark|light)(?:\s+(?:mode|theme))?$)|everything|the\s+screen|my\s+(?:screen|computer)|windows|the\s+computer)\s+(?P<way>dark|light)(?:er)?(?:\s+(?:mode|theme))?", re.I)
# "Search for dogs, I mean cats": the words after it take the place of as many before it.
_I_MEAN = re.compile(
    r"\s*[,.;:\u2014-]*\s+(?:(?:no|oh|oops|wait|sorry|actually)[\s,.]+)*(?:i\s+mean|i\s+meant)(?:\s+to\s+say)?[\s,.:]+"
    r"|\s*[,.;]\s*(?:(?:no|oh|oops|wait|sorry)[\s,.]+)*(?:no\s+wait|wait\s+no|scratch\s+that|no|sorry|oops|actually)[\s,.]+(?:(?:make|do)\s+(?:it|that)\s+)?",
    re.I,
)


# "Search for, um, never mind, just go to Gmail"
_NEVER_MIND = re.compile(
    rf".*?\b(?:never\s?mind(?:\s+(?:that|about\s+that))?|forget\s+(?:it|that|about\s+(?:it|that))|on\s+second\s+thought)[\s,.;:-]+(?:(?:just|please|instead|and|let's|can\s+you|actually|you\s+can)[\s,]+)*(?P<then>{_VERB}\s+\S.*)",
    re.I | re.S,
)


# "Budget spreadsheet. Open it.", "Gmail, new tab."
_THING_FIRST = re.compile(
    r"(?:(?:the|my|that)\s+)?(?P<what>(?!(?:i|it|this|that|these|those|he|she|we|you|they|there|here|what|who|where|when|why|how|is|are|no|yes|ok|okay|please|now|so|and|but|a|an|not|let|"
    rf"thanks?|sorry|wait|hey|yeah|yep|yup|sure|perfect|great|good|fine|done|right|nice|cool|awesome|alright|oops|oh|um|uh|well|actually|look|never|{_VERB})\b)[\w'&-]+(?:\s+[\w'&-]+){{0,4}})\s*[.,:!?]\s+(?:(?:please|now|just|can\s+you|could\s+you)\s+)*"
    r"(?P<do>open|play|start|launch|show\s+me|find|close|delete|put\s+on|watch|bring\s+up|pull\s+up|search\s+for|look\s+up)\s+(?:it|that|this)(?:\s+(?:up|please|now|for\s+me))*", re.I
)
_IN_A_NEW_TAB = re.compile(r"(?P<what>[\w.']+(?:\s[\w.']+){0,2})\s*[,.:]\s+(?:in\s+)?(?:an?\s+|the\s+)?(?:new|another|separate)\s+tab(?:\s+please)?", re.I)
# "Two of those in the cart. Actually, no, make that three."
_N = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|a\s+couple)"
_MAKE_THAT = re.compile(rf"(?P<a>.+?)\s*[.,;]\s+(?:(?:no|oh|oops|wait|sorry|actually|hang\s+on|hmm|well)[\s,.]+)+(?:(?:make|do)\s+(?:that|it|them)\s+)?(?P<n>{_N})[.!]*", re.I)
# What is asked for at the end is only that something stays as it is.
_STAYS = re.compile(
    r"\s*[,.;?!]?\s+(?:(?:and|but|please|just)\s+)*(?:(?:leave|keep)\s+(?:all\s+)?(?:of\s+)?the\s+(?:rest(?:\s+of\s+them)?|others|other\s+(?:ones|e-?mails))(?=\W*$)|the\s+(?:others?|rest)(?:\s+(?:one|two|three|four|ones))?\s+(?:can\s+stay|stays?|(?:is|are)\s+(?:staying|fine|ok(?:ay)?))\b|(?:leave|keep)\s+the\s+(?:two|three|rest|others?|other\s+(?:one|two|ones))(?:\s+(?:in\s+the\s+middle|open|there|alone|as\s+they\s+are|where\s+they\s+are))+|(?:leave|keep)\s+(?:the|that)\s+(?:answer|result|sum|number|total)\s+(?:up|there|showing|on(?:\s+(?:the|my)\s+screen)?)|(?:leave|keep)\s+the\s+(?:one|original)(?:\s+(?:that's\s+)?in\s+here)?\s+(?:where\s+it\s+is|as\s+it\s+is|alone|there)|(?:stay|remain)\s+(?:on|in|at)\s+(?:this|the|that)\s+(?:one|page|tab|window)|(?:leave|keep)\s+(?:this|the|that|my)\s+(?:\w+\s+)?(?:page|tab|window|one|site|video|app)\s+(?:open|there|alone|as\s+it\s+is|where\s+it\s+is)|(?:leave|keep)\s+(?:the\s+|my\s+)?(?P<app>[\w'-]+(?:\s[\w'-]+)?)\s+(?:alone|as\s+it\s+is|where\s+it\s+is|the\s+way\s+it\s+is|open|on(?!\s+(?:the|my|this|that|top|it)\b)|off)(?:\s+(?:for|because|so\s+that|so|since|as)\s+[^.!?]*)?"
    r"|(?:whatever\s+you\s+do\s*,?\s+)?(?:do\s+not|don'?t)\s+(?P<not>close|save|delete|print|share|post|lose|quit|add|buy|order|touch|change|(?:fiddle|mess|muck|meddle|tinker)(?:\s+(?:about|around))?\s+with)\s+(?:it|this|that|anything|the\s+\w+|this\s+\w+)\b"
    rf"(?:(?!\s+(?:and|then)\s+(?:then\s+)?{_VERB}\b)[^.!?])*)(?:\s*[,.]\s+(?:i|i'm|i've|we|we're|it's|that's|there's)\b[^.!?]*)?[.!?]*$", re.I | re.S
)
_ALL_BUT = re.compile(r"\b(?:all|every\w*|each)\b", re.I)


# "..., but don't actually print it yet, I want to see how many pages it is."
_BUT_DONT = re.compile(
    r"\s*[,.;]?\s+(?:(?:but|and|just|please|only)\s+)+(?:do\s+not|don'?t)\s+(?:(?:actually|really|quite|just|go\s+and)\s+)?(?P<not>print|check\s*out|buy|order|pay|send|submit|post|publish|save|close|delete|share|start|play|book|call|put\s+(?:any\s?thing|something|stuff)\s+in|log\s+out|sign\s+out|go\s+to\s+(?:the\s+)?checkout)\b"
    rf"(?:(?!\s+(?:and|then)\s+(?:then\s+)?{_VERB}\b)[^.!?])*[.!?]*$", re.I
)
_MYSELF = re.compile(r"\s*[,.;]\s+(?:and\s+)?(?:i'll|i\s+will|let\s+me|i\s+can)\s+(?:just\s+)?(?:type|write|do|finish|fill\s+(?:in|out)|add|say|take\s+care\s+of)\s+(?:the\s+rest|everything\s+else|what\s+it\s+says|the\s+(?:text|message|words|body))(?:\s+(?:of\s+(?:it|that)|myself|later|from\s+(?:there|here)))*[.!?]*$", re.I)


def leaves_no_trace(said: str) -> bool:
    """Done right, and the screen looks as before: that is no reason to try
    again (a second click on the star takes the bookmark away)."""
    said = bare(said).rstrip(" .!?")
    return any(p.fullmatch(said) for p in (_COPY_LINK, _BOOKMARK, _COPY_ALL))


_CLOSE_UNSAVED = re.compile(
    r"(?P<do>(?:close|quit|exit|shut)(?:\s+(?:out\s+of|down))?\s+\S.*?)\s*,?\s+(?:without\s+saving(?:\s+(?:it|this|that|anything|(?:the|any|my)\s+changes))?"
    r"|(?:(?:and|but|please|just)\s+)*(?:do\s+not|don'?t)\s+(?:save|keep)(?:\s+(?:it|this|that|anything|any\s+of\s+it|(?:the|any|my)\s+(?:changes|file|document|note|text)))?)", re.I
)


def _close_unsaved(said: str, s: Screen) -> str:
    """"Close Notepad and don't save it": the question it asks is answered."""
    m = _CLOSE_UNSAVED.fullmatch(said)
    if m is None or s.mail or _CLOSE_ALL.fullmatch(m["do"]):
        return ""
    ask = [r for r in s.rows if r[0] == "button" and re.match(r"don'?\s?t save\b|discard\b", plain(r[1]))]
    if ask:
        return f'click {ask[0][2]} {ask[0][3]} "{ask[0][1]}"\n' + _done("Closed it without saving.")
    if s.ran:
        return _done("Closed it.")
    first = [line for line in lines(m["do"], s).split("\n") if line and not line.startswith(("done", "look"))]
    return "\n".join([*first, "look"]) if first else ""


_OF_WRITING = re.compile(r"\b(?:write|e-?mail|mail|message|tell|let|reply|respond|answer|draft|compose|text|ready)\b", re.I)


# "... with the subject Tuesday, and leave the rest, I'll write that myself"
_REST_MYSELF = re.compile(r"\s*[,.;]?\s+(?:and|but)\s+(?:you\s+can\s+)?leave\s+the\s+(?:rest|message|body)(?:\s+(?:to|for)\s+me|\s+(?:blank|empty))?(?:\s*[,.;]?\s+(?:and\s+|because\s+)?(?:i'll|i\s+will|let\s+me|i\s+want\s+to|i'd\s+like\s+to)\b[^.!?]*)?[.!?]*$", re.I)


# "Get rid of the song, but not the mug photo."
_BUT_NOT_THE = re.compile(r"\s*,?\s+(?:but|and)\s+(?:definitely\s+)?not\s+(?:the|my)\s+(?P<x>[\w'-]+(?:\s[\w'-]+){0,2}?)(?:\s+one)?(?:\s+(?:though|please))*[.!]*$", re.I)


# "Put one in the cart and stop there, I'm not paying today"
_AND_NO_MORE = re.compile(
    r"\s*(?:[,.;]\s*(?:and\s+)?|\s+and\s+)(?:then\s+)?(?:(?:just\s+)?(?:stop|leave\s+it)\s+(?:there|at\s+that)|(?:and\s+)?that(?:'s|\s+is|'ll\s+be)\s+(?:it|all|enough|everything|the\s+lot)|nothing\s+(?:else|more)|(?:do\s+)?no(?:thing)?\s+more(?:\s+than\s+that)?)"
    r"(?:\s*[,.;]?\s+(?:and\s+)?(?:don'?t|do\s+not)\s+(?:actually\s+)?(?:pay|buy|order|press|click|do|touch|send|go\s+(?:any\s+)?further)\b[^.!?]*)?"
    r"(?:\s+(?:i\s+(?:want|need)|for\s+(?:now|today)|thanks?|thank\s+you|please|really|then))*(?:\s*[,.;]\s+(?:i|i'm|i've|we|we're|it's|there's)\b[^.!?]*)?[.!?]*$", re.I
)


def without_stays(said: str) -> str:
    """"Open Gmail in a new tab, leave this page open": the second half asks
    for nothing. Words of a mail are left alone."""
    if (m := _AND_NO_MORE.search(said)) and len(said[: m.start()].split()) > 1 and not _WRITING.match(said) and not _MESSAGE.search(said):
        said = said[: m.start()]
    if (m := _REST_MYSELF.search(said)) and re.match(r"(?:start|write|compose|open|begin|make|do|get)\b", said, re.I) and len(said[: m.start()].split()) > 3:
        return said[: m.start()]
    if (m := _BUT_NOT_THE.search(said)) and re.match(rf"(?:(?:so|and|please|just)\s+)*{_VERB}\b", said, re.I) and not _WRITING.match(said) and not _MESSAGE.search(said) and not _ALL_BUT.search(said[: m.start()]) and not restraint.words(m["x"]) & restraint.words(said[: m.start()]):
        said = said[: m.start()]
    if m := _CLOSE_UNSAVED.fullmatch(said.rstrip(" .!?")):
        return f"{m['do']} without saving"
    if (m := _MYSELF.search(said)) and len(said[: m.start()].split()) > 3:
        return said[: m.start()]
    if _MESSAGE.search(said):
        return said
    if (m := _BUT_DONT.search(said)) and m["not"].lower() in ("send", "submit", "post", "publish") and _OF_WRITING.search(said[: m.start()]):
        return said  # an email that is only to be got ready: that must not get lost
    if (m := _BUT_DONT.search(said)) and len(said[: m.start()].split()) > (2 if _SEARCHING.match(said) else 1) and not re.fullmatch(r"(?i)(?:search|look|find|google)(?:\s+(?:up|for))*", said[: m.start()]) and not _WRITING.match(said) and not _ALL_BUT.search(said[: m.start()]) and not re.match(rf"{m['not']}\b", said, re.I):
        return said[: m.start()].rstrip(" ,;")
    m = _STAYS.search(said)
    if m is None or re.search(r"\b(?:i|we|they|you|to)\W*$", said[: m.start()], re.I) or _ALL_BUT.search(said[: m.start()]) or len(said[: m.start()].split()) < 2 or m["not"] and re.match(rf"{m['not']}\b", said, re.I):
        return said
    if _WRITING.match(said) and not re.match(r"\s*[,.;]?\s+(?:and|but)\b.*\b(?:save|print|share|post|close|delete)\s+(?:it|this|that|anything)\b", m[0], re.I | re.S):
        return said  # "write don't lose the keys"
    return said[: m.start()].rstrip(" ,;")


# "... but hang on to it, I'll press send myself", "keep it as a draft".
_HOLDS_ON = re.compile(
    r"\s*[,.;]?\s+(?:(?:but|and|just|please|only)\s+)*(?:(?:hang|hold)\s+on\s+to\s+(?:it|that)|(?:keep|leave)\s+(?:it|that)\s+(?:open|there|here|in\s+(?:the\s+)?drafts?|as\s+a\s+draft|for\s+now|ready|with\s+me)"
    r"|(?:get|have)\s+it\s+ready|(?:i'll|i\s+will|let\s+me)\s+(?:(?:press|hit|click|push)\s+(?:the\s+)?send|send\s+it\s+(?:off\s+)?myself)"
    r"|(?:let\s+me|i\s+(?:want|need|have|'?d\s+like)\s+to|i'd\s+like\s+to|i'll)\s+(?:read|check|see|look\s+at|look\s+over|look\s+through|have\s+a\s+look\s+at)\s+it\s+(?:over\s+|through\s+)?first)\b.*$", re.I | re.S
)


def number_put_right(said: str) -> bool:
    """"Two of those. No, make that three." outside of words to write."""
    said = bare(said)
    return _MAKE_THAT.fullmatch(said) is not None and corrected(said) != said


def corrected(said: str) -> str:
    """The request as the user meant it, when they put it right themselves."""
    if _MESSAGE.search(said) and (m := _HOLDS_ON.search(said)) and len(said[: m.start()].split()) > 4 and _NOT_YET.search(said) is None:
        return f"{said[: m.start()].rstrip(' ,.;')}, don't send it"
    if (left := without_stays(said)) != said:
        return corrected(left)
    if (m := _THING_FIRST.fullmatch(said.rstrip(" .!?"))) and not _WRITING.match(said):
        name = _named(m["what"])[1]
        known = name in APPS or name in SITES
        return f"{m['do']} {'' if known or m['do'].lower() in ('search for', 'look up') else 'the '}{m['what']}"
    if (m := _IN_A_NEW_TAB.fullmatch(said.rstrip(" .!?"))) and _address(_named(m["what"])[1]):
        return f"open {m['what']} in a new tab"
    if _WRITING.match(said) or _MESSAGE.search(said):
        return said  # these may be the words to write
    if m := _NEVER_MIND.fullmatch(said):
        return m["then"].strip()
    if (m := _MAKE_THAT.fullmatch(said)) and len(was := re.findall(rf"\b{_N}\b", m["a"], re.I)) == 1:
        n = m["n"] if m["a"].lower().find(was[0].lower()) else m["n"][:1].upper() + m["n"][1:]
        return re.sub(rf"\b{re.escape(was[0])}\b", n, m["a"], count=1)
    *before, last = _I_MEAN.split(said)
    last = last.strip()
    if before and (m := re.search(r"(?i)\s*[,.;]\s+(?:there's|there\s+are|it's|i'm|i've|we|we're|we've|they|they're|he|she|because|since)\b[^.!?]*[.!?]*$", last)) and last[: m.start()].strip():
        last = last[: m.start()].strip()  # "... no wait, a chicken, there's only two of us"
    if not before or not last or not before[-1].strip():
        return said
    was = re.fullmatch(_VERB + r"\s+(?P<what>\S.*)", before[-1].strip(" .,"), re.I)
    if was and (_named(was["what"])[1] in APPS or _named(was["what"])[1] in SITES) and (it := re.fullmatch(_VERB + r"\s+(?P<it>it|that|this)", last.rstrip(" .!"), re.I)):
        return last[: it.start("it")] + was["what"]  # "close notepad, sorry, minimize it"
    if re.match(_VERB + r"\s+\S", last, re.I) or _KEEP_PLAYING.fullmatch(last.rstrip(" .!")) or re.fullmatch(restraint._SAME_VERB, last.rstrip(" .!"), re.I):
        return last
    head, n = before[-1].split(), len(last.split())
    if len(head) <= n or not re.match(r"(?:search|look|google|find|open|go|play|switch|click)\b", head[0], re.I):
        return said
    return " ".join([*head[:-n], last])


# "Wikipedia front page"
_ITS_MAIN_PAGE = re.compile(r"(?:the\s+)?(?P<a>[\w-]+(?:\s[\w-]+)?)(?:'s)?\s+(?:main|home|front|start)\s*page(?:\s*,?\s+please)?", re.I)
# "Take me back to the main YouTube page", "back to the homepage".
_MAIN_PAGE = re.compile(
    r"(?:(?:go|return|head|get|jump|(?:take|bring|get|send)\s+me)\s+)?(?:back\s+)?(?:over\s+)?to\s+(?:the\s+|my\s+)?(?:(?P<a>\S+?(?:\s\S+?)?)(?:'s)?\s+)??"
    r"(?:(?:main|home|front|start(?:ing)?|landing)\s*(?:\s(?P<b>\S+(?:\s\S+)?)\s+)?page)(?:\s+(?:of|on|for)\s+(?P<c>\S+(?:\s\S+)?))?", re.I
)


_PC_SETTINGS = re.compile(
    r"(?:open(?:\s+up)?|go\s+to|show\s+me|bring\s+up|get\s+me(?:\s+to)?|take\s+me\s+to|launch)\s+(?:(?:the|my|this)\s+)?(?:"
    r"(?:computer|pc|laptop|system|windows)(?:'s)?\s+settings|settings\s+(?:on|of|for)\s+(?:my|the|this)\s+(?:computer|pc|laptop|machine))", re.I
)


_QUIET = re.compile(r"(?:shut\s+(?:it|that|this|him|her|them)\s+up|silence(?:\s+(?:it|this|that|the\s+video))?|(?:no|kill\s+the|cut\s+the|turn\s+off\s+the|lose\s+the)\s+(?:sound|audio|noise)|make\s+it\s+(?:be\s+)?quiet|quiet)(?:\s+please)?", re.I)
# "YouTube minecraft houses": the site's name is the verb.
_SITE_FOR = re.compile(r"(?:youtube|you\s+tube)\s+(?P<what>(?!(?:is|isn'?t|was|has|won'?t|does|doesn'?t|keeps|just|music|kids|tv|shorts?|studio|home|main|page|premium|app|website|videos?|please|dot|channel|and|for|then)\b)\S.+)", re.I)
_THEN_UNDER = re.compile(r"(?P<a>\S.*?)\s*,?\s+(?:and\s+)?(?:then\s+)?(?:under(?:neath)?|below|beneath)\s+(?:that|it|this)\s*,?\s+(?:(?:write|type|put|add|say)\s+)?(?P<b>\S.*)", re.I | re.S)
_ON_NEXT = re.compile(r"(?:(?:go|move|skip)\s+(?:down\s+)?(?:to|on\s+to|onto)\s+(?:the|a)\s+(?:next|new)\s+line|(?:skip|leave|go\s+down|start|make|add)\s+(?:a|one)\s+(?:new\s+|blank\s+|empty\s+)?line|new\s+line)\s*,?\s+(?:and\s+|then\s+|and\s+then\s+)?(?P<do>(?:write|type|put|say)\s+.+)", re.I | re.S)
_USE_CALC = re.compile(r"use\s+(?:the|my|a)\s+calculator\s+to\s+(?P<sum>.*\S)", re.I)
_LIGHT_MODE = re.compile(r"turn\s+(?P<way>on|off)\s+(?:the\s+)?light\s+(?:mode|theme|look)", re.I)
_CALC_SUM = re.compile(r"(?:(?:please\s+)?(?:use|get|on|with|open|try)\s+)?(?:(?:the|my|a)\s+)?calculator(?:\s+(?:please|for\s+(?:this|me)))*\s*[,:.;]?\s+(?P<sum>.+)", re.I)
_HIDE = re.compile(r"(?:hide|put\s+away|get\s+rid\s+of|tuck\s+away)\s+(?:this|the|that|my)\s+window", re.I)


# "Put Notepad out of the way for a minute".
_PUT_AWAY = re.compile(r"(?:put|move|get|take|keep)\s+(?P<what>\S.{0,30}?)\s+(?:out\s+of\s+(?:the|my)\s+way|(?:to\s+the\s+side|away|aside)(?=\s+for\b))(?:\s+for\s+(?:a|now|the)\b.*)?", re.I)
# "Put Notepad on the left and Chrome on the right", "Notepad and Chrome side by side".
_TWO_SIDES = re.compile(
    r"(?:put|snap|move|show|have|open)\s+(?P<a>\S.*?)\s+(?:on|to)\s+the\s+(?P<x>left|right)(?:\s+(?:side|half))?\s*,?\s+(?:and\s+)?(?P<b>\S.*?)\s+(?:on|to)\s+the\s+(?P<y>left|right)(?:\s+(?:side|half))?"
    r"(?:\s*,?\s+side\s+by\s+side)?|(?:put|snap|show|have|open)\s+(?P<a2>\S.*?)\s+and\s+(?P<b2>\S.*?)\s+(?:side\s+by\s+side|next\s+to\s+each\s+other|beside\s+each\s+other)", re.I
)
# "Put 5 in A1 and 6 in A2"
_CELLS = re.compile(r"(?P<do>write|type|put|enter)\s+(?P<all>\S.*?\s+(?:in|into)\s+(?:cell\s+)?[a-z]\s?\d{1,3}(?:\s*,?\s+(?:and\s+(?:then\s+)?)?\S.*?\s+(?:in|into)\s+(?:cell\s+)?[a-z]\s?\d{1,3})+)", re.I)
_FIND_AND_OPEN = re.compile(
    r"(?:find|locate|look\s+for|search\s+for|where\s+is)\s+my\s+(?P<what>(?!.*\b(?:videos?|songs?|page|site|links?|e-?mails?|messages?|tabs?|channel|recipes?|folder|cart|orders?|inbox|phone|keys?)\b)[\w'-]+(?:\s[\w'-]+){0,3}?)(?:\s+(?:file|document))?\s*,?\s+and\s+(?:then\s+)?open\s+(?:it|that)(?:\s+up)?", re.I
)
_CONNECT = re.compile(
    r"(?:(?P<off>disconnect|deactivate|shut\s+off|cut)|connect|reconnect|activate)(?:\s+(?:me\s+)?(?:from|to))?\s+(?:the\s+|my\s+)?(?P<what>wi-?\s?fi|bluetooth|internet|airplane\s+mode|night\s+light)", re.I
)


_TO_FOLDER = re.compile(
    r"(?P<do>copy|move|drag(?:\s+and\s+drop)?|drop)\s+(?:the\s+|my\s+)?(?:file\s+(?:called\s+)?)?(?P<what>\S.*?)(?:\s+file)?\s+(?:in|on)?to\s+(?:the\s+|my\s+)?(?:(?P<known>desktop|documents|downloads|pictures|photos|music|videos)(?:\s+folder)?|(?P<folder>\S.*?)\s+folder)", re.I
)


_ON_THIS = re.compile(r"(?P<sum>.*\d.*?)\s+(?:on|in|with)\s+(?:this(?:\s+(?:one|thing))?|here|there|it|(?:the|this|my)\s+calculator)", re.I)
_NEED_UP = re.compile(r"(?:i\s+(?:need|want)|get\s+me|give\s+me|have|get|see|bring|pull)\s+(?:me\s+)?(?:the|my)\s+(?P<what>(?!(?:volume|sound|text|window|tab|page|browser)\b)\S.*?)\s+up(?:\s+(?:here|on\s+(?:the|my)\s+screen))?", re.I)


_SUBTITLES_OFF = re.compile(r"take\s+(?:the\s+|those\s+|these\s+)?(?:subtitles?|captions?)\s+(?:off|away)(?:\s+again)?", re.I)
_COPY_TO_MAIL = re.compile(
    r"(?P<copy>copy\s+(?:everything|all(?:\s+of\s+(?:it|this))?|it\s+all|the\s+(?:whole\s+)?(?:note|text|thing|lot))(?:\s+(?:in|from|on)\s+(?:this|the|my)\s+\w+)?)\s*,?\s+(?:and|then|and\s+then)\s+paste\s+(?:it|that|this)(?:\s+all)?\s+(?:in|into|to)\s+"
    r"(?:the|my|that)\s+(?:new\s+)?(?:e-?mail|message|draft|mail)\b[^.,;]*(?:[.,;]\s+(?:but\s+|and\s+)?(?:do\s+not|don'?t)\s+send\s+(?:it|that)\b.*)?", re.I | re.S
)
_DO_THEY = re.compile(
    r"(?:do|have|does|did|has)\s+(?:they|you(?=\s+(?:sell|stock)\b)|this\s+(?:shop|store|site|place))\s+(?:sell|have|stock|got|do|carry)\s+(?:any\s+|some\s+|an?\s+)?(?P<what>[\w' -]+?)(?:\s+(?:here|in\s+here|on\s+here))?\s*[?.,]\s+(?:(?:can|could)\s+you\s+|please\s+|just\s+|if\s+so\s*,?\s+)*"
    r"(?:do\s+a\s+search|have\s+a\s+(?:look|search)|search|look|find)(?:\s+for)?(?:\s+(?:one|some|them|it|any))?(?:\s+(?:in|on|here)\b.*)?", re.I
)


_ORDER = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "last": 99}
_CLOSE_TWO_TABS = re.compile(rf"(?P<do>close|shut|get\s+rid\s+of)\s+the\s+(?P<a>{'|'.join(_ORDER)})(?:\s+(?:tab|one))?\s*,?\s+and\s+(?:the\s+)?(?P<b>{'|'.join(_ORDER)})\s+(?:tabs?|ones?)", re.I)
_SETTINGS_PAGE = re.compile(r"(?:open(?:\s+up)?|go\s+to|show\s+me|bring\s+up)\s+(?:the\s+|my\s+)?(?P<what>wi-?\s?fi|bluetooth|display|sound|mouse|keyboard|battery|power|network|internet|printer|language|date\s+and\s+time|night\s+light|dark\s+mode|(?:windows\s+)?update|notification|storage)s?\s+settings", re.I)
_ALL_AWAY = re.compile(r"select\s+(?:all|everything|it\s+all)(?:\s+(?:the|of\s+the)\s+text)?\s*,?\s+(?:and|then|and\s+then)\s+(?:delete|erase|remove)(?:\s+(?:it|them|that|everything|it\s+all))?", re.I)
_UNDER_IT = re.compile(r"(?:write|type|put|add)\s+(?P<a>\S.*?)\s+(?:under(?:neath)?|below|beneath)\s+(?:it|that|this|there)", re.I)
_MAIL_FOLDER = re.compile(r"(?:open|go\s+to|show\s+me)\s+(?:the\s+|my\s+)?(?P<what>sent|inbox|spam|trash|starred|drafts?)(?:\s+(?:mail|e-?mails?|folder|box))+", re.I)
_THEIR_MAIL = re.compile(r"(?P<do>open|read|show\s+me)\s+(?P<who>[A-Z][\w'-]*?)'s\s+(?:(?:last|latest|newest|new)\s+)?(?:e-?mail|mail)")
_NEWEST_MAIL = re.compile(r"(?P<do>open|show\s+me)\s+(?:the|my)\s+(?:newest|latest|most\s+recent|top)\s+(?:e-?mail|mail)", re.I)
_OPEN_SOME = re.compile(r"(?:open|start|launch|bring\s+up|get|fire\s+up)(?:\s+up)?\s+(?:me\s+)?(?:both\s+)?(?P<some>\S.*?(?:\s*,\s*|\s+)and\s+\S.*?)(?:\s+(?:for\s+me|please|too))*", re.I)
_CLOSE_SOME = re.compile(r"(?:close|shut|quit|exit)(?:\s+down)?\s+(?:both\s+)?(?P<some>\S.*?(?:\s*,\s*|\s+)and\s+\S.*)", re.I)


_NUM = r"(?:\$?\d[\d,]*(?:\.\d+)?|(?:(?:an?|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|and|point)(?:[\s-]+|\b))+)"
_VERB_SUM = re.compile(
    rf"(?:(?:what(?:'s|\s+is|\s+(?:do|would|will)\s+(?:i|you|we)\s+(?:get|have)|\s+happens|\s+comes\s+out)|how\s+much\s+(?:is\s+(?:it|that)|do\s+i\s+get))\s+(?:if|when)\s+(?:i|you|we)\s+)?"
    rf"(?P<verb>multiply|divide|split|add|subtract|take(?:\s+away)?)\s+(?P<a>{_NUM})\s*(?P<j>by|and|with|to|from|off|between|among)\s+(?P<b>{_NUM})(?:\s*(?:people|ways|of\s+us))?"
    r"(?:\s*[.,?!;]?\s+(?:and\s+)?(?:(?:can|could)\s+you\s+)?(?:work|figure|add|do|try)\s+(?:it|that)(?:\s+out)?(?P<on>\s+(?:on|in)\s+(?:here|there|it|this|the\s+calculator))?(?:\s+(?:for\s+me|please))*)?", re.I
)
# "I'm getting two of them at eighteen pounds ninety nine each. What does that come to?"
_PRICE = r"[£$€]?\d[\d,]*(?:\.\d+)?(?:\s*(?:pounds?|dollars?|euros?))?|(?:[\w-]+\s+){0,4}?(?:pounds?|dollars?|euros?|quid|bucks?|pence|cents?)(?:\s+(?:and\s+)?(?!each\b)[\w-]+(?:\s(?!each\b)[\w-]+)?(?:\s+(?:pence|cents?))?)?"
_COMES_TO = r"(?:what\s+(?:does|do|will|would)\s+(?:that|it|they|this)(?:\s+all)?\s+(?:come\s+to|cost|make|add\s+up\s+to|be)|how\s+much\s+(?:is|does|will|would)\s+(?:that|it|they|this)(?:\s+(?:come\s+to|cost|be|altogether|in\s+total|all\s+together))*|what(?:'s|\s+is)\s+(?:that|the\s+total|it)(?:\s+(?:altogether|in\s+total|come\s+to))*|work\s+(?:it|that)\s+out|work\s+out\s+(?:the\s+total|what\s+(?:that|it)\s+comes\s+to))"
_EACH_OF = re.compile(
    rf"(?:(?:i'm|we're|i\s+am|we\s+are|i|we|he|she|they)\s+(?:\w+\s+)?(?:getting|buying|having|want|need|bought|got|ordering|get|buy|taking)\s+(?P<n>{_NUM})\s*(?:(?:of\s+(?:them|these|those)|[\w'-]+(?:\s[\w'-]+)?)\s+)?(?:at|for)\s+(?P<p>{_PRICE})\s+each"
    rf"|(?:they're|they\s+are|it's|it\s+is)\s+(?P<p2>{_PRICE})\s+each\s*(?:,|\band\b)+\s*(?:i'm|we're|i|we)\s+(?:\w+\s+)?(?:getting|buying|having|want|need|get|buy|taking)\s+(?P<n2>{_NUM})(?:\s*of\s+(?:them|these|those))?)"
    rf"\s*[,.;]?\s+(?:so\s+|and\s+)?(?P<ask>{_COMES_TO}\b.*)", re.I
)
_PARTS_OF = {"half": 2, "a half": 2, "a third": 3, "one third": 3, "a quarter": 4, "one quarter": 4, "a fifth": 5, "one fifth": 5, "a tenth": 10, "one tenth": 10, "an eighth": 8, "three quarters": 0.75, "two fifths": 0.4, "three fifths": 0.6}
_PART_OF = re.compile(
    rf"(?:(?:what(?:'?s|\s+is)|how\s+much\s+is|work\s+out|calculate|tell\s+me|do)\s+)?(?P<part>{'|'.join(sorted((re.escape(p).replace(chr(92) + ' ', '[ -]') for p in _PARTS_OF), key=len, reverse=True))})\s+of\s+(?P<n>{_NUM})(?:\s+(?:on\s+(?:here|this|there|it|the\s+calculator)|please|for\s+me))*", re.I
)
_LEFT_OVER = re.compile(r"\b(?:what(?:'s|\s+is|\s+do\s+(?:i|we)\s+have|\s+have\s+(?:i|we)\s+got|\s+(?:i|we)\s+have)|how\s+(?:much|many)(?:\s+(?:is|are|do\s+(?:i|we)\s+have|have\s+(?:i|we)\s+got|(?:i|we)\s+have|\w+\s+are))?)\s+left\b", re.I)
_GONE_OF_IT = re.compile(r"\b(?:spent|spend|paid|pay|used|gave|given|lost|ate|eaten|sold|sent|took|taken|costs?)\b", re.I)


def _sum_in_words(said: str) -> list[str] | None:
    """"What do I get if I multiply 48 by 17?", "I had 250 dollars and I've
    spent 86, what's left?" as "48 times 17" and "250 minus 86"."""

    def number(text: str) -> str:
        n = restraint._digits(text.strip().lstrip("$").lower())
        return n if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", n) else ""

    if m := _VERB_SUM.fullmatch(said):
        a, b, verb, j = number(m["a"]), number(m["b"]), m["verb"].lower().split()[0], m["j"].lower()
        way = {"multiply": "times", "divide": "divided by", "split": "divided by", "add": "plus", "subtract": "minus", "take": "minus"}[verb]
        fits = {"times": ("by", "and", "with"), "divided by": ("by", "between", "among"), "plus": ("and", "to", "with"), "minus": ("from", "off")}[way]
        if a and b and j in fits:
            if way == "minus":
                a, b = b, a
            return [f"{a} {way} {b}" + (" on the calculator" if m["on"] else "")]
    if (m := _EACH_OF.fullmatch(said)) and (n := number(m["n"] or m["n2"])) and (price := number(re.sub(r"[£$€]|\s*(?:pounds?|dollars?|euros?|quid|bucks?|pence|p|cents?)$", "", restraint._MONEY.sub(r"\1.\2", restraint._digits((m["p"] or m["p2"]).lower())))).strip()):
        return [f"{price} times {n}" + (" on the calculator" if re.search(r"\bon\s+(?:here|this|there|it|the\s+calculator)\b", m["ask"], re.I) else "")]
    if m := _PART_OF.fullmatch(said):
        n, part = number(m["n"]), re.sub(r"[\s-]+", " ", m["part"].lower())
        if n:
            return [f"{n} times {_PARTS_OF[part]}" if part.startswith(("two", "three")) else f"{n} divided by {_PARTS_OF[part]}"]
    if (left := _LEFT_OVER.search(said)) and _GONE_OF_IT.search(said):
        found = [n for t in re.finditer(_NUM, said[: left.start()], re.I) if (n := number(re.sub(r"(?i)^(?:and|an?|point)\s+(?!hundred|thousand|million)|\s+(?:and|point)\s*$", "", t[0].strip())))]
        if len(found) == 2 and float(found[0].replace(",", "")) >= float(found[1].replace(",", "")):
            calc = "calculator" in said.lower()
            return [*(["open the calculator"] if calc else []), f"{found[0]} minus {found[1]}" + (" on the calculator" if calc else "")]
    return None


_LET_KNOW = re.compile(
    rf"[Ll]et\s+(?P<who>[A-Za-z][\w'-]*(?:\s+[A-Z][\w'-]*)?)\s+know\s+(?:that\s+)?(?P<body>\S.*?)\s*[,.]\s+(?:that's|that\s+is|it's|(?:her|his|their)\s+(?:e-?mail|address)(?:\s+address)?\s+is|(?:she|he|they)(?:'s|'re|\s+is|\s+are)\s+(?:at|on))\s+(?P<to>\S+@[^\s,;]+|(?i:{'' }[a-z0-9][\w-]*(?:\s+dot\s+[\w-]+)*\s+at\s+[\w-]+(?:\s+dot\s+[a-z]{{2,}})+))"
    r"(?:\s*,?\s+and\s+(?:say|tell\s+(?:him|her|them))\s+(?P<more>\S.*?))?[.!]*", re.S
)
_STARTS_MAIL = re.compile(r"(?:start|open|begin|do|make|get)\s+(?:me\s+)?an?\s+(?:new\s+)?(?:blank\s+)?(?:e-?mail|message)\s+to\b", re.I)
# "A new email to the school, that's office@example.com": the address, not the name.
_THATS_AT = re.compile(r"\bto\s+(?:the\s+|my\s+)?[\w'-]+(?:\s+[\w'-]+){0,3}?\s*,\s+(?:(?:that's|that\s+is|it's|which\s+is|(?:her|his|their|the)\s+(?:e-?mail\s+)?(?:address|e-?mail)\s+is)\s+)?(?P<to>\S+@[^\s,;]+)", re.I)
# "Write to Ruth that the meeting moved to Monday, subject meeting"
_SUBJECT_LAST = re.compile(
    r"(?P<to>(?:(?:write|send|compose|do|make)\s+)?(?:(?:an?\s+)?(?:new\s+)?(?:e-?mail|mail|message)\s+)?(?:to\s+)?(?:(?!\b(?:saying|that|subject)\b).)+?)\s+(?:that\s+says|saying(?:\s+that)?|that|and\s+say(?:\s+that)?)\s+(?P<body>(?:(?!\bsubject\b).)+?)"
    r"\s*[,.;]\s*(?:and\s+)?(?:with\s+)?(?:the\s+)?subject\s+(?:line\s+)?(?:(?:is|of|to\s+be|should\s+be|being)\s+)?(?P<subject>(?!line\b)\S(?:(?!\b(?:saying|subject)\b).)*)", re.I | re.S
)
_AND_SUBJECT = re.compile(r"\s*[,.]?\s+(?:and\s+)?(?:(?:put|write|use|have)\s+(?P<a>\S.*?)\s+(?:for|as|in|on)\s+the\s+subject(?:\s+line)?|(?:make|set)\s+the\s+subject\s+(?:line\s+)?(?:to\s+)?(?P<b>\S.*?)|(?:and\s+)?the\s+subject\s+is\s+(?P<c>\S.*?))(?=\s*[,.;]|\s*$|\s+and\s+(?:say|tell|write|ask)\b)", re.I)
_LINE_SAYING = re.compile(
    r"(?:add|put|write|stick)\s+(?:in\s+)?(?:a|another|one\s+more)\s+(?:new\s+|short\s+|last\s+)?(?:line|sentence|bit)\s+(?:(?:on|at|to|in)\s+the\s+(?:very\s+)?(?:end|bottom)(?:\s+of\s+(?:it|this|that|the\s+\w+))?\s+)?(?:saying|that\s+says|to\s+say)\s+(?:that\s+)?(?P<what>\S.*)", re.I | re.S
)
_THE_ONES = re.compile(r"(?P<do>put|throw|move|get\s+rid\s+of|delete|remove|bin|trash|archive)\s+the\s+(?P<a>\w[\w'-]*(?:\s\w[\w'-]*)?)\s+one\s*,?\s+and\s+(?:also\s+)?the\s+(?P<b>\w[\w'-]*(?:\s\w[\w'-]*)?)\s+one(?P<where>\s+(?:in(?:to)?|to|out|away)\b(?:\s+(?:the|my)\s+(?:\w+\s+)?(?:trash|bin|garbage))?)?", re.I)
_MAIL_FOR = re.compile(r"(?:look|search|go|check)\s+(?:in|through|on)?\s*(?:my|our|the|all\s+my)\s+(?:e-?mails?|mail|inbox|messages)\s+(?:for|to\s+find|to\s+see\s+if\s+there's)\s+(?:me\s+)?(?:(?:anything|something|any\s+e-?mails?|e-?mails?|everything|the\s+(?:one|e-?mail))\s+(?:about|from|on|to\s+do\s+with|with)\s+)?(?:the\s+|my\s+)?(?P<what>\S.*)", re.I)
# What stands on the page, or is not said: nothing to search for.
_NOT_LOOKED_UP = re.compile(
    r"(?:out|where|when|how|who|which|what|the\s+(?:word|words|bit|part|place|button|link|one|comments?|description|menu|settings|price|reviews?|channel|captions?|subtitles?|search\s+\w+|first|second|third|last|next|top)"
    r"|it|this|that|them|my|rid|to|back|something|anything)\b", re.I
)
_FIND_THERE = re.compile(r"find\s+(?:me\s+)?(?:(?:out|something|anything|everything|stuff|information|info|facts|the\s+(?:page|article)|an?\s+(?:page|article))\s+(?:about|on|for)\s+)?(?P<what>\S.*?)", re.I)
_FIND_HERE = re.compile(r"(?:find|get)\s+(?:me\s+)?(?P<what>\S.*?)\s+on\s+(?:here|this\s+(?:site|website))", re.I)
_THAT_UP = re.compile(
    r"(?:(?:i'm|we're|i\s+am|we\s+are|they're|he's|she's|my\s+\w+(?:'s|\s+is))\s+(?:all\s+)?(?:doing|learning|studying|reading|writing|into|interested\s+in|looking\s+into|curious|talking|supposed\s+to\s+(?:learn|read|write))\s*(?:about|on|up\s+on)?|(?:it's|this\s+is|the\s+\w+\s+is)\s+(?:all\s+)?(?:about|on|called))\s+(?P<what>\S.*?)"
    r"\s*[.,!;]\s+(?:so\s+)?(?:(?:can|could|would)\s+(?:you|we)\s+|please\s+|let's\s+)*(?:look|search|google|find)\s+(?:for\s+)?(?:that|it|them|this|him|her)(?:\s+up)?(?:\s+(?:on|in)\s+here|\s+for\s+me|\s+please)*[.!?]*", re.I
)


# "Sound off and captions on."
_ON_OFF = r"(?:the\s+)?(?:sound|volume|audio|captions?|subtitles?|wi-?fi|bluetooth|dark\s+mode|full\s?screen|autoplay|night\s+light)\s+(?:back\s+)?(?:on|off)"
_ONS_AND_OFFS = re.compile(rf"{_ON_OFF}(?:\s*,?\s+(?:and\s+)?{_ON_OFF})*", re.I)
# "... and find octopuses, I'm doing a project"
_HOMEWORK = re.compile(
    r"\s*[,.]?\s+(?:(?:because|cause|cos|since|as)\s+)?(?:i'm|i\s+am|we're|we\s+are|i've\s+got|i\s+have|it'?s\s+for|this\s+is\s+for)\s+(?:(?:doing|writing|making|working\s+on|to\s+do)\s+)?(?:an?|my|our|some)\s+(?:[\w'-]+\s+){0,3}?"
    r"(?:project|report|essay|homework|presentation|assignment|class|lesson|school)\b[^.!?]*[.!]*$", re.I
)


_FIRST_ONES = re.compile(r"(?:open|click(?:\s+on)?)\s+(?:up\s+)?the\s+(?:first|top)\s+(?P<n>two|three|four|five|[2-5])\s+(?P<what>result|link|article|page|video)s\s+(?:each\s+|all\s+|both\s+)?in\s+(?:(?:two|three|four|five)\s+)?(?:new|separate|their\s+own|different|other)\s+tabs(?:\s+please)?", re.I)
_TWO_NAMES = re.compile(r"(?:rename|change\s+the\s+names?\s+of)\s+(?P<a>(?:the|my|that)\s+(?:(?!\bto\b)[\w'.-]+\s+){1,4}?)to\s+(?P<b>\S(?:(?!\band\s+(?:the|my|that)\b).)*?)\s*,?\s+and\s+(?:rename\s+)?(?P<c>(?:the|my|that)\s+(?:(?!\bto\b)[\w'.-]+\s+){1,4}?)to\s+(?P<d>\S.*)", re.I)


_ONLY = re.compile(r"(?i)only\s+(?=(?:delete|archive|open|play|click|press|close|print|copy|send|move|rename|select|tick|mark|star|save|bin)\b)")


def _two_in_one(said: str) -> list[str] | None:
    if m := _ONLY.match(said):  # "only delete the bank one"
        return _two_in_one(said[m.end() :]) or [said[m.end() :]]
    if (again := wordings.plainer(said)) and not any(_named(c.removeprefix("close the ").removesuffix(" tab"))[1] in APPS for c in again if c.endswith(" tab")):
        return [step for c in again for step in (_two_in_one(c) if c != said else None) or [c]]
    if m := _FIRST_ONES.fullmatch(said):  # "open the first two results in new tabs"
        n = int(m["n"]) if m["n"].isdigit() else {"two": 2, "three": 3, "four": 4, "five": 5}[m["n"].lower()]
        return [f"open the {nth} {m['what'].lower()} in a new tab" for nth in ("first", "second", "third", "fourth", "fifth")[:n]]
    if m := _TWO_NAMES.fullmatch(said):  # "rename the beach photo to spain and the dog photo to bella"
        return [f"rename {m['a'].strip()} to {m['b']}", f"rename {m['c'].strip()} to {m['d']}"]
    if _ONS_AND_OFFS.fullmatch(said):
        return [f"turn {'' if t.lower().startswith('the ') else 'the '}{t}" for t in re.findall(_ON_OFF, said, re.I)]
    if (m := _HOMEWORK.search(said)) and (_SEARCHING.match(said) or re.match(r"find\b", said, re.I)) and len(said[: m.start()].split()) > 1:
        return _two_in_one(said[: m.start()]) or [said[: m.start()]]
    if sums := _sum_in_words(said):
        return sums
    if m := _LET_KNOW.fullmatch(said):
        body = m["body"][:1].upper() + m["body"][1:]
        more = f". {m['more'][:1].upper() + m['more'][1:]}" if m["more"] else ""
        return [f"send an email to {_spoken_address(m['to'])} saying {body}{more}"]
    if m := _THEM_ABOUT.fullmatch(said):
        return [f"send an email to {m['who']} about {m['topic']}"]
    if (m := _SUBJECT_LAST.fullmatch(said)) and (_MESSAGE.search(said) or _STARTS_MAIL.match(said) or "@" in _spoken_address(m["to"].split(" to ")[-1])):
        return [f"{m['to']} with the subject {m['subject'].rstrip(' .,')} saying {m['body']}"]
    if (_MESSAGE.search(said) or _STARTS_MAIL.match(said)) and ((at := _THATS_AT.search(said)) or _AND_SUBJECT.search(said)) and not re.search(r"\bsubject\b.*\bsaying\b|\bsaying\b.*\bsubject\b", said, re.I):
        left = said[: at.start()] + f"to {at['to']}" + said[at.end() :] if at else said
        if (m := _AND_SUBJECT.search(left)) and re.search(r"\bto\s+\S|\S@\S", left[: m.start()]):
            after = re.sub(r"(?i)^\s*,?\s+(?:and\s+)?(?:say|write|tell\s+(?:him|her|them))\s+(?:that\s+)?(?=\S)", " saying ", left[m.end() :])
            left = f"{left[: m.start()]} with the subject {m['a'] or m['b'] or m['c']}{after}"
        if left != said:
            return [re.sub(r"(?i)^(?:start|begin|open|do|make|get)\s+(?:me\s+)?an?\s+(?:new\s+|blank\s+)?(?=(?:e-?mail|message)\b.*\bsaying\b)", "write an ", left.rstrip(" .,"))]
    if m := _LINE_SAYING.fullmatch(said):
        what = m["what"].strip()
        whole = len(what.split()) > 3
        return [f"on the next line write {what[:1].upper() + what[1:]}" + ("." if whole and what[-1:] not in ".!?" else "")]
    if (m := _THE_ONES.fullmatch(said)) and (m["do"].lower() not in ("put", "throw", "move") or m["where"]):
        verb = "archive" if m["do"].lower() == "archive" else "delete"
        return [f"{verb} the {m['a']} one", f"{verb} the {m['b']} one"]
    if (m := _FIND_HERE.fullmatch(said)) and _NOT_LOOKED_UP.match(m["what"]) is None:
        return [f"search for {m['what']}"]
    if m := _MAIL_FOR.fullmatch(said):
        return [f"search my email for {m['what']}"]
    if (m := _THAT_UP.fullmatch(said)) and not _POINTS.fullmatch(m["what"]):
        what = re.sub(r"(?i)\s+(?:(?:in|for|at)\s+(?:my\s+|our\s+)?(?:science|maths?|history|geography|english|biology|physics|chemistry|art|music|school|class|college|homework|a\s+project)\b|and\s+(?:i|i've|we|we've|it's)\b).*$", "", m["what"])
        if len(what.split()) <= 6:
            return [f"search for {re.sub('(?i)^the ', '', what)}"]
    if _ALL_AWAY.fullmatch(said):
        return ["delete everything"]
    if (m := _UNDER_IT.fullmatch(said)) and not _ABOUT_TEXT.search(m["a"]):
        return [f"on the next line write {m['a']}"]
    if m := _MAIL_FOLDER.fullmatch(said):
        return [f"go to {'drafts' if m['what'].lower() == 'draft' else m['what'].lower()}"]
    if m := _THEIR_MAIL.fullmatch(said):
        return [f"open the email from {m['who']}", *(["read me what this email says"] if m["do"] == "read" else [])]
    if _NEWEST_MAIL.fullmatch(said):
        return ["open the first email"]
    if m := _CLOSE_TWO_TABS.fullmatch(said):  # the one further back first: closing one moves the rest up
        return [f"close the {n} tab" for n in sorted((m["a"].lower(), m["b"].lower()), key=_ORDER.get, reverse=True)]
    if m := _CLOSE_SOME.fullmatch(said):
        some = [n for n in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", m["some"]) if n]
        if all(APPS.get(_named(n)[1]) for n in some):
            return [f"close {n}" for n in some]
    if m := _OPEN_SOME.fullmatch(said):  # "open the calculator and notepad"
        some = [n for n in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+(?:then\s+)?(?:(?:open|start)\s+(?:up\s+)?)?", m["some"]) if n]
        if len(some) > 1 and all(APPS.get(_named(n)[1]) for n in some):
            return [f"open {n}" for n in some]
    if _SUBTITLES_OFF.fullmatch(said):
        return ["turn off the captions"]
    if m := _COPY_TO_MAIL.fullmatch(said):
        return [m["copy"], "paste it into my email"]
    if m := _DO_THEY.fullmatch(said):
        return [f"search for {m['what'].strip()}"]
    if (m := _MANY_TABS.fullmatch(said)) and len(names := _names_in(m["a"] or m["b"])) > 1:
        return [f"open {n} in a new tab" for n in names]
    if m := _SEND_LINK.fullmatch(said):
        return ["copy everything" if m["text"] else "copy the link", f"email {m['to']} the link i copied"]
    if m := _TWO_TABS.fullmatch(re.sub(r"(?i)^keep\s+(?:this|the)\s+(?:page|tab|one)(?:\s+open)?\s*[,.;]\s+(?:and\s+)?", "", said)):
        return [f"open {m['a']} in a new tab", f"open {m['b']} in a new tab"]
    if (m := _ON_THIS.fullmatch(said) or _ON_THIS.fullmatch(restraint._digits(said))) and restraint.sum_of(m["sum"]):
        return ["open the calculator", m["sum"]] if re.search(r"\bcalculator$", said, re.I) else [m["sum"]]
    if (m := _NEED_UP.fullmatch(said)) and not m["what"].lower().endswith(" back"):
        return [f"open {m['what']}"]
    if (m := _TOO.fullmatch(said)) and len(said.split()) < 12:
        return _two_in_one(m["do"]) or [m["do"]]
    if m := _TO_FOLDER.fullmatch(said):
        return [f"{'copy' if m['do'].lower() == 'copy' else 'cut'} the file {m['what']}", f"open the {m['known'] or m['folder']} folder", "paste"]
    if m := _CONNECT.fullmatch(said):
        return [f"turn {'off' if m['off'] else 'on'} the {re.sub('(?i)internet', 'wifi', m['what'])}"]
    if _QUIET.fullmatch(said):
        return ["mute the video"]
    if m := _SITE_FOR.fullmatch(said):
        return [f"search youtube for {m['what']}"]
    if m := _THEN_UNDER.fullmatch(said):
        first = m["a"] if re.match(r"(?:write|type|put|add)\b", m["a"], re.I) else ""
        if first or _NEXT_LINE.fullmatch(m["a"]):
            return [m["a"], f"on the next line write {m['b'].strip()}"]
    if m := _ON_NEXT.fullmatch(said):
        return [f"on the next line {m['do']}"]
    if (m := _CALC_SUM.fullmatch(said)) and restraint.sum_of(m["sum"]):
        return ["open the calculator", m["sum"]]
    if (m := _USE_CALC.fullmatch(said)) and restraint.sum_of(m["sum"]):
        return ["open the calculator", m["sum"]]
    if m := _LIGHT_MODE.fullmatch(said):
        return [f"turn {'off' if m['way'].lower() == 'on' else 'on'} dark mode"]
    if re.fullmatch(r"(?i)hide\s+(?:this|it|that)", said):
        return ["minimize this window"]
    if _HIDE.fullmatch(said) and not said.lower().startswith("get rid"):
        return ["minimize this window"]
    if _PC_SETTINGS.fullmatch(said):
        return ["open windows settings"]
    if (m := _ITS_MAIN_PAGE.fullmatch(said)) and plain(m["a"]) in SITES:
        return [f"go to the {plain(m['a'])} home page"]
    if m := _MAIN_PAGE.fullmatch(said):
        site = plain(m["a"] or m["b"] or m["c"] or "")
        if not site or site in SITES or site in ("shop", "store"):
            return [f"go to the {site} home page".replace("  ", " ")]
    if (m := _FIND_VIDEO.fullmatch(said)) and not _POINTS.fullmatch(m["what"]):
        return [f"search youtube for {m['what']}", *(["play the first video"] if m["play"] else [])]
    if (m := _PLAY_ABOUT.fullmatch(said)) and not _POINTS.fullmatch(m["a"] or m["b"]) and not (
        re.search(rf"\bon\s+{re.escape(m['a'] or m['b'])}$", said, re.I) and (_named(m["a"] or m["b"])[1] in APPS or _named(m["a"] or m["b"])[1] in SITES)
    ):  # not "play some songs on Spotify"
        return [f"search youtube for {m['a'] or m['b']}", "play the first video"]
    if m := _MAKE_NOTE.fullmatch(said):
        return ["open notepad", f"write {m['what']}"]
    if m := _TWO_SIDES.fullmatch(said):
        a, b = m["a"] or m["a2"], m["b"] or m["b2"]
        if all(_named(n)[1] in APPS or _named(n)[1] in SITES or re.fullmatch(r"(?:this|the)\s+window|this|it", n, re.I) for n in (a, b)):
            return [f"put {a} on the {(m['x'] or 'left').lower()}", f"put {b} on the {(m['y'] or 'right').lower()}"]
    if m := _CELLS.fullmatch(said):
        each = re.findall(r"(?i)(\S.*?\s+(?:in|into)\s+(?:cell\s+)?[a-z]\s?\d{1,3})(?:\s*,?\s+(?:and\s+(?:then\s+)?)?|$)", m["all"])
        return [f"{m['do']} {re.sub(r'(?i)^(?:write|type|put|enter) ', '', e)}" for e in each]
    if m := _FIND_AND_OPEN.fullmatch(said):
        return [f"open the {m['what']} file"]
    if m := _TAKE_DOWN.fullmatch(said):
        return [f"write {m['what']}"]
    if m := _PUT_AWAY.fullmatch(said):
        name = _named(m["what"])[1]
        if name in APPS and APPS[name] or re.fullmatch(r"(?:this|the|that)(?:\s+window)?|it", m["what"], re.I):
            return [f"minimize {m['what'] if name in APPS else 'this window'}"]
    if m := _FIND_FOLDER.fullmatch(said):
        return [f"open {m['what']}"]
    if m := _ITS_IN.fullmatch(said) or _OPEN_ITS_IN.fullmatch(said):
        return [f"open the {re.sub(r'(?i) folder$', '', m['where'])} folder", f"open {m['what']}"]
    if (m := _IN_THEIRS.fullmatch(said)) and not re.fullmatch(r"(?i)(?:the|my|all\s+(?:the|my))\s+(?:photos|pictures|files|songs|documents|videos|things|stuff|folders?)", m["what"]):
        return [f"open the {m['where'].lower()} folder", f"open {m['what']}"]
    if m := _FROM_FOLDER.fullmatch(said):
        return [f"open {m['where']}", f"open {m['what']}"]
    if _KEEP_PLAYING.fullmatch(said):
        return ["play the video"]
    if _TRASH.fullmatch(said):
        return ["delete this email"]
    if m := _CLEAR_AND_WRITE.fullmatch(said):
        return ["delete everything" if not m["that"] else "scrap that text" if re.match(r"scrap\b", said, re.I) else "delete that", f"write {m['what']}"]
    if (m := _NOT_BUT.fullmatch(said)) and all(len(m[k].split()) < 5 for k in "abcd"):
        return [f"change {m['b']} to {m['a']}", f"change {m['d']} to {m['c']}"]
    if _MY_MAIL.fullmatch(said):
        return ["open my email"]
    if _THE_NET.fullmatch(said):
        return ["close the browser"]
    if m := _THE_FILE.fullmatch(said):
        return [f"open {m['what']}" if _KIND.search(plain(m["what"])) else f"open the {re.sub('(?i)^(?:the|my) ', '', m['what'])} file"]
    if m := _NAMED_MAIL.fullmatch(said):
        return [f"open the email from {m['who']}", f"{'archive' if m['verb'].lower() == 'archive' else 'delete'} this email"]
    if m := _ALL_DARK.fullmatch(said) or _WANT_MODE.fullmatch(said):
        return [f"turn {'on' if m['way'].lower() == 'dark' else 'off'} dark mode"]
    if m := _TWO_SWITCHES.fullmatch(said):
        return [f"{m['verb']} {m['x']} {m['a']}", f"{m['verb']} {m['y']} {m['b']}"]
    if m := _IN_SETTINGS.fullmatch(said):
        return ["open settings", m["what"]]
    if m := _MAIL_FROM.fullmatch(said.rstrip(" .!")):
        verb, say = m["verb"].split()[0].lower(), (m["say"] or "").strip()
        mail = re.sub(r"(?i)\b(?:last|latest|newest|most\s+recent)(?=\s+\S+$)", "first", m["mail"])  # the newest one is at the top
        if verb in ("reply", "answer", "respond"):
            return [f"open {mail}", f"reply {say}" if say else "reply to this email"]
        if verb == "forward" and (to := re.fullmatch(r"(?s)(.*\S)\s+to\s+(\S.*)", mail)):
            return [f"open {to[1]}", f"forward this email to {to[2]}"]
        return [f"open {mail}", "read me what this email says" if verb == "read" else f"{verb} this email"]
    return None


_UM = re.compile(r"(?:\s*,)?(?:(?<=[\s,.])|^)\s*(?:u+m+|u+h+m*|erm+|hmm+)\b[,.]?\s*", re.I)
# "..., will you, I'm looking for a present": asks for nothing.
_WILL_YOU = re.compile(r"\s*,\s*(?:will|would|could|can|won'?t)\s+you(?:\s+please)?(?=\s*(?:[,.?!]|$))|\s*,?\s+while\s+you(?:'re|\s+are)\s+(?:at\s+it|there|about\s+it)\b", re.I)
_SO_I_CAN = re.compile(r"\s*,?\s+so\s+(?:that\s+)?(?:i|we)\s+can\b(?!\s+(?:see|get\s+to)\s+(?:the|my)\s+desktop\b)[^.!?]*(?=[.!?]*$)", re.I)
# "Open the July invoice. Not June, that one's been paid."
_NOT_THAT_ONE = re.compile(r"[.,;]\s+(?:and\s+)?not\s+(?:the\s+)?[\w'-]+(?:\s+(?:one|ones))?(?:\s*[,.]\s*(?:that|it|this)\b[^.!?]*)?[.!?]*$", re.I)
_A_FOLDER_CALLED = re.compile(r"(?:make|create|add|start)\b.*\bfolder\b.*?\b(?:called|named|call\s+it|name\s+it)\s+(?P<name>\S.*?)(?:\s+(?:in\s+)?here)?", re.I)
_PUT_IN_IT = re.compile(r"(?:put|move|stick|drop|drag)\s+(?P<what>\S.*?)\s+(?:(?:in|inside|into)\s+(?:it|that|there|that\s+(?:one|folder)|the\s+new\s+(?:one|folder))|in\s+there|inside)", re.I)
_AT_DOT = r"[a-z0-9][\w-]*(?:\s+dot\s+[\w-]+)*\s+at\s+[\w-]+(?:(?:\s+dot\s+|\.)(?!(?:and|saying|say|that|with)\b)[a-z]{2,})+"  # "sam at example dot com"
# "Open three tabs with youtube gmail and wikipedia"
_MANY_TABS = re.compile(
    r"open\s+(?:up\s+)?(?:(?:two|three|four|five|some|a\s+few|\d)\s+)?(?:more\s+|new\s+|different\s+|separate\s+)*tabs\s*[,:]?\s+(?:with|for|of)\s+(?P<a>\S.*)"
    r"|open\s+(?:up\s+)?(?P<b>\S.*?)\s+(?:all\s+)?(?:in|on)\s+(?:(?:two|three|four|five|\d)\s+)?(?:new\s+|different\s+|separate\s+|their\s+own\s+)*tabs", re.I
)
# "Send this video to Dana"
_SEND_LINK = re.compile(
    rf"(?:send|e-?mail|share|forward)\s+(?:me\s+)?(?:(?:the\s+)?link\s+(?:to|of|for)\s+)?(?:this|the|that)\s+(?:(?P<text>note|list|text|letter|poem|document)|link|video|page|article|song|site|web\s?site|url|recipe|story|clip|movie)\s+(?:to|with)\s+(?P<to>\S+@[^\s,;]+|{_AT_DOT}|my\s+(?:mom|mum|dad|teacher|boss|brother|sister|friend|wife|husband|grandma|grandpa|aunt|uncle|cousin|son|daughter)|(?!(?:the|my|a|an|me|all|every|everyone|full|half)\b)[a-z][\w'-]*(?:\s+(?!(?:and|but|then|please|now|saying)\b)[a-z][\w'-]*)?)(?:\s+(?:please|by\s+e-?mail|in\s+an?\s+e-?mail))*", re.I
)


def _names_in(said: str) -> list[str]:
    """The sites in a list of them, [] when one of the words is none."""
    left, names = [w for w in re.split(r"[\s,]+", said.strip(" .!")) if w.lower() not in ("and", "one", "with", "for")], []
    while left:
        n = next((n for n in (3, 2, 1) if _address(" ".join(left[:n]).lower())), 0)
        if not n:
            return []
        names.append(" ".join(left[:n]))
        left = left[n:]
    return names


_TWO_TABS = re.compile(
    r"open\s+(?:up\s+)?(?:two|2)\s+(?:more\s+|new\s+|other\s+|extra\s+)*tabs?\s*[,:]?\s+(?:one\s+)?(?:with|for|on)\s+(?P<a>\S.*?)\s*,?\s+and\s+(?:(?:one|another|the\s+other)\s+)?(?:(?:one\s+)?(?:with|for|on)\s+)?(?P<b>\S.*)", re.I
)
# "Press print, I'm not near the computer."
_I_CANT = re.compile(r"\s*,\s+(?:(?:because|since|as|cause)\s+)?(?:i'm\s+(?:not|too|late|lost|busy|tired|nearly|almost|in\s+(?:the\s+wrong|an?\s+(?:hurry|rush|meeting|call))|on\s+(?:my\s+way|the\s+(?:phone|bus|train))|running\s+(?:late|out)|about\s+to)|i\s+can'?t|i\s+don'?t\s+(?!want|need)|i\s+haven'?t|i've\s+(?:got\s+)?(?:no|my))\b[^.!?,]*[.!?]*$", re.I)
_TOO = re.compile(r"(?P<do>(?:click|press|hit|tap|open|close|shut|turn|mute|play|like|save|minimi[sz]e)\b.*?)\s+(?:as\s+well|too|also)", re.I)


def _talked_round(said: str) -> str:
    """Without the "um"s, the "will you"s and what it is wanted for."""
    out = " ".join(restraint.LIKE_AS_FILLER.sub("", _UM.sub(" ", said)).split())
    if _WRITING.match(bare(out)) or _MESSAGE.search(out):
        return out.strip() or said
    out = _WILL_YOU.sub("", out)
    for more in (_SO_I_CAN, _NOT_THAT_ONE, *(() if _SEARCHING.match(bare(out)) and not re.search(r"\band\s+(?:then\s+)?(?:open|play|show|delete|move)\s+(?:it|that|them)\b", out, re.I) else (_I_CANT,))):
        if (m := more.search(out)) and len(out[: m.start()].split()) > 2 and re.match(_VERB + r"\b|(?:i\s+(?:need|want)|bring|get|give)\b", bare(out), re.I):
            out = out[: m.start()]
    return out.strip() or said


_MY_NUMBER = re.compile(r"(?P<do>.*\b(?:write|type|put|add)\s+)(?:my|the|our|his|her|their)\s+(?:\w+\s+)?(?:number|address|e-?mail|name|postcode|zip\s+code)\s*[,:]\s*(?:it'?s|it\s+is|which\s+is|that'?s|that\s+is)\s+(?P<x>\S.*)", re.I | re.S)


# "Type pete at example dot com": nobody writes it out like that.
_WRITE_ADDRESS = re.compile(r"(?P<do>\W*(?:please\s+)?(?:write|type|put|enter|add)\s+(?:in\s+|down\s+)?)(?P<x>[a-z0-9][\w-]*(?:\s+dot\s+[\w-]+)*\s+at\s+[\w-]+(?:\s+dot\s+[a-z]{2,})+)[.!]*", re.I)
# "Make a folder called Holiday and move the beach photo into it"
_FOLDER_AND_IN = re.compile(r"(?:(?:can|could|will|would)\s+you\s+|please\s+)*(?P<make>(?:make|create|add|start)\b(?:(?!\bfolder\b).)*\bfolder\b.*?\b(?:called|named|call\s+it|name\s+it)\s+(?P<name>\S.*?))\s*,?\s+(?:and\s+then|and|then)\s+(?P<rest>(?:put|move|stick|drop|drag)\s+\S.*)", re.I)


# "Delete Dana's email", "what does the email from the bank say"
_OF_THEIRS = re.compile(
    r"(?P<do>delete|archive|trash|open|read(?:\s+me)?|show\s+me|forward|reply\s+to|answer|respond\s+to|star|get\s+rid\s+of|what\s+(?:does|did))\s+(?P<the>(?:the|my)\s+)?"
    r"(?P<who>(?!(?:today|yesterday|tomorrow|it|that|there|what|who|this|let|here|he|she|one)'s\b)[A-Za-z][\w-]*(?:\s+[A-Z][\w-]*)?)'s\s+(?:(?:last|latest|newest|new|recent)\s+)?(?:e-?mail|mail|message)\b(?!\s+(?:address|account|app)\b)(?P<rest>.*)", re.I | re.S
)
_WHAT_IT_SAYS = re.compile(r"what\s+(?:does|did)\s+(?P<mail>(?:the|that)\s+(?:e-?mail|mail|message)\s+(?:from|about)\s+\S.*?)\s+say", re.I)


def _whose(said: str) -> str:
    if m := _OF_THEIRS.fullmatch(said):
        said = f"{m['do']} the email from {m['the'] or ''}{m['who']}{m['rest']}"
    if m := _WHAT_IT_SAYS.fullmatch(said.rstrip(" .!?")):
        return f"read me {m['mail']}"
    return said


def parts(task: str) -> list[str]:
    """The requests in a request, in order; [task] when it is one, or when it
    cannot be told apart for sure."""
    whole = " ".join((task or "").split())
    if (cut := slides.cut(whole)) is not None:
        return [step for part in cut for step in ([part] if slides.asks(part) else parts(part))]
    if scrolling.parse(whole) is not None:
        return [task]
    if whole.isascii() and (short := _talked_round(whole)) != whole:
        task = whole = short
    if (theirs := _whose(whole)) != whole:
        task = whole = theirs
    if when.event(whole, datetime.now()) is not None:
        return [task]  # "lunch with Dana and Tom on Friday"
    if (m := _FOLDER_AND_IN.fullmatch(whole.rstrip(" .!?"))) and (n := _PUT_IN_IT.fullmatch(m["rest"])):
        return [m["make"], *parts(f"move {n['what']} to the {m['name'].strip(' .,')} folder")]
    steps = [m["do"] + m["x"] if (m := _MY_NUMBER.fullmatch(step)) else step for step in _parts(task, whole)]
    steps = [m["do"] + _spoken_address(m["x"]) if (m := _WRITE_ADDRESS.fullmatch(step)) else step for step in steps]
    for i, (a, b) in enumerate(zip(steps, steps[1:])):
        if (m := _SAME_AGAIN.fullmatch(bare(b))) and (n := _SOUGHT.fullmatch(bare(a))):
            steps[i + 1] = f"search {(m['a'] or m['b']).lower()} for {n['q']}"
    for i, (a, b) in enumerate(zip(steps, steps[1:])):  # "find a video about volcanoes, play it": the first one, not an advert's "Watch"
        if _PLAY_WHAT_I_FOUND.fullmatch(bare(b).rstrip(" .!?")) and _A_VIDEO_IS_SOUGHT.search(bare(a)):
            steps[i + 1] = "play the first video"
    for i, (a, b) in enumerate(zip(steps, steps[1:])):
        if (m := _A_FOLDER_CALLED.fullmatch(bare(a).rstrip(" .!"))) and (n := _PUT_IN_IT.fullmatch(bare(b).rstrip(" .!"))):
            return [*steps[: i + 1], *parts(f"move {n['what']} to the {m['name'].strip(' .,')} folder"), *steps[i + 2 :]]
    return steps


_A_VIDEO_IS_SOUGHT = re.compile(r"^(?:find|get|look|search)\b.*\b(?:videos?|clips?|youtube)\b", re.I)
_PLAY_WHAT_I_FOUND = re.compile(r"(?:play|watch|open|start|put\s+on|click(?:\s+on)?)\s+(?:it|one|that(?:\s+(?:one|video))?|the\s+(?:video|result))", re.I)

# The last of several things, after a remark that starts with no verb.
_AND_SEND_IT = re.compile(r"(?P<first>.+?)\s*[,.;]?\s+(?:and\s+then|and|then)\s+(?P<do>send\s+it(?:\s+(?:off|away|now))*|save\s+(?:it|this)|print\s+it)[.!]*", re.I | re.S)


# "New line, thank you for the jumper"
_LINE_THEN = re.compile(rf"(?:on\s+(?:a|the)\s+)?(?:new|next)\s+(?P<k>line|paragraph)\s*[,.:;]\s*(?!\s|(?:(?:and|then|please)\s+)*{_VERB}\b)(?P<text>\S.*)", re.I | re.S)


_THEN_ELSEWHERE = re.compile(r"(?P<a>\S+\s.+?)\s*,?\s+(?:and\s+then|then|after\s+that)\s+(?P<b>(?:(?:go|take\s+me|get\s+me|come|switch)\s+(?:back\s+)?(?:on\s+)?to|open(?:\s+up)?|close|minimi[sz]e|start)\s+(?:up\s+)?(?:the\s+|my\s+)?(?P<app>[\w][\w .'-]{1,24}))", re.I | re.S)


# "Tell Dana I'm on my way, then close the email tab but keep YouTube"
_THEN_THE_TAB = re.compile(r"(?P<a>\S+\s.+?)\s*,?\s+(?:and\s+then|then|after\s+that)\s+(?P<b>(?:close|shut)\s+(?:the|this|that|my)\s+(?:[\w-]+\s+){0,2}tab)(?:\s+(?:but|and)\s+(?:keep|leave)\s+[^,.;]+)?", re.I | re.S)


# "Tell Dana I can come, then open Notepad and write dinner at seven every week"
_THEN_IN_IT = re.compile(
    r"(?P<a>\S+\s.+?)\s*,?\s+(?:and\s+then|then|after\s+that)\s+(?P<open>(?:open|start|launch)(?:\s+up)?\s+(?:the\s+|my\s+)?(?P<app>[a-z][\w]*(?:\s[\w]+)?))\s*,?\s+and\s+(?:then\s+)?"
    r"(?P<b>(?:write|type|put|add|note|search|look\s+up|google|find|work\s+out|calculate)\s+\S.*)", re.I | re.S
)
# "Google how cheese is made and then search for the same thing on YouTube"
_SOUGHT = re.compile(r"(?:search(?:\s+(?:google|youtube|wikipedia|amazon|the\s+(?:web|internet)))?\s+for|google|look\s+up|look\s+for|search)\s+(?P<q>\S.*?)(?:\s+on\s+(?:google|youtube|wikipedia|amazon|the\s+(?:web|internet)))?[.!?]*", re.I | re.S)
_SAME_AGAIN = re.compile(
    r"(?:search(?:\s+for)?|look(?:\s+(?:up|for))?|find|google|check)\s+(?:the\s+(?:very\s+)?same(?:\s+(?:thing|words?))?|that|it)(?:\s+up)?\s+(?:on|in)\s+(?P<a>youtube|google|wikipedia|amazon|ebay)(?:\s+(?:as\s+well|too|instead))?[.!?]*"
    r"|(?:search|try|check)\s+(?P<b>youtube|google|wikipedia|amazon|ebay)\s+for\s+(?:the\s+(?:very\s+)?same(?:\s+(?:thing|words?))?|that|it)(?:\s+(?:as\s+well|too|instead))?[.!?]*", re.I
)


_AND_SAME = re.compile(rf"(?P<a>\S+\s.+?)\s*,?\s+(?:and\s+then|and|then)\s+(?P<b>{re.sub('[(][?]P<[ab]>', '(?:', _SAME_AGAIN.pattern)})", re.I | re.S)


# "Put a check next to milk", in a list that is being written
_MARK_IT = re.compile(
    r"(?:put|add|make|stick|draw|write|type)\s+(?:an?|the)\s+(?P<k>check(?:\s*mark)?|tick|star|asterisk|x|ex|dash|bullet(?:\s+point)?)\s+(?:next\s+to|beside|by|in\s+front\s+of|against|before)\s+(?P<w>\S.*)"
    r"|(?:check|tick|cross|mark)\s+(?:off\s+(?P<w2>\S.*)|(?P<w3>(?:the\s+)?\w+(?:\s+\w+)?)\s+off)", re.I
)
_ITS_MARK = {"star": "\u2605", "asterisk": "*", "x": "X", "ex": "X", "dash": "-", "bullet": "\u2022"}


def marked_line(said: str) -> str:
    """The same as "put (a sign) before milk"."""
    m = _MARK_IT.fullmatch(said)
    if m is None:
        return ""
    what = re.sub(r"(?i)^(?:the|my)\s+|\s+(?:on|in|off|from)\s+(?:the|my|this)\s+list$", "", m["w"] or m["w2"] or m["w3"])
    sign = "X" if said.lower().startswith("cross") else _ITS_MARK.get((m["k"] or "check").lower().split()[0], "\u2713")
    return f"put {sign} before {what}"


def _parts(task: str, whole: str) -> list[str]:
    said = bare(whole)
    if re.match(r"(?i)(?:\w+[\s,]+)?(?:don't|do\s+not)\s+send\b", said) and (kept := wordings.plainer(said)):
        return kept
    if said.isascii() and (m := _AND_SAME.fullmatch(said)) and _SOUGHT.fullmatch(m["a"]):
        return [m["a"], m["b"]]
    if said.isascii() and (m := _THEN_IN_IT.fullmatch(said)) and (_named(m["app"])[1] in APPS or _named(m["app"])[1] in SITES) and not re.search(r"\bif\b|\bwhen\b|\buntil\b", m["a"], re.I):
        return [*parts(m["a"]), m["open"], *([m["b"]] if _WRITING.match(m["b"]) else parts(m["b"]))]
    if said.isascii() and (m := _THEN_THE_TAB.fullmatch(said.rstrip(" .!?"))) and _MESSAGE.search(said):
        return [*parts(m["a"]), re.sub(r"(?i)^shut", "close", m["b"])]
    if said.isascii() and (m := _LINE_THEN.fullmatch(said)) and len(m["text"].split()) > 1:
        return [*(["new line"] if m["k"].lower() == "paragraph" else []), f"on the next line put {m['text'].rstrip(' .') if m['text'].count('.') < 2 else m['text']}"]
    if said.isascii() and (right := corrected(said)) != said:
        return parts(right)
    if said.isascii() and (two := _two_in_one(said.rstrip(" .!?"))):
        return two
    if said.isascii() and (m := _THEN_ELSEWHERE.fullmatch(said.rstrip(" .!?"))) and _MESSAGE.search(said) and (address_of(m["b"]) or _named(m["app"] or "")[1] in APPS):
        return [*parts(m["a"]), m["b"]]  # "... and then go to YouTube" is no part of the message
    less = bare(without_stays(said).rstrip(" .!?,"))  # "Shut the tab with the videos, please? The others are fine."
    if said.isascii() and less != said.rstrip(" .!?") and (two := wordings.plainer(less)):
        return [step for c in two for step in _two_in_one(c) or [c]]
    if (m := _AND_A_SUM.fullmatch(said)) and restraint.sum_of(m["sum"]):
        first = re.sub(r"(?i)^(?:get|bring|pull)\s+(.*calculator)\s+(?:up|out)$|^use\s+(.*calculator)$", r"open \1\2", m["first"].strip())
        return [*parts(first), m["sum"]]
    if not said or not said.isascii() or len(said) > 400 or _whole(said) or _TYPE_ENTER.fullmatch(said.rstrip(" .!?")):
        return [task]
    out, rest = [], said
    while rest and len(out) < MOST_PARTS:
        cut = None
        if not _MESSAGE.search(rest):
            joint = _AFTER_TEXT if _WRITING.match(rest) else _AFTER_SEARCH if _SEARCHING.match(rest) else _JOIN
            cut = next((m for m in joint.finditer(rest) if _is_joint(rest, m)), None)
        if cut is None:
            out.append(rest)
            rest = ""
        else:
            out.append(rest[: cut.start()].strip(" ,;."))
            rest = rest[cut.end() :].strip()
    if rest or len(out) < 2 or not all(out) or not re.match(_VERB + r"\b|take me\b|bring\b|pull\b", out[0], re.I):
        if (m := _AND_SEND_IT.fullmatch(said)) and not _MESSAGE.search(said) and not _WRITING.search(said) and not re.search(r"\bwrite\b|\bemail\b", said, re.I):
            return [m["first"], m["do"]]
        return [task]
    out = [re.sub(r"(?i)(?:[\s,]+(?:and|then|after\s+that))+$", "", part) or part for part in out]  # "make it full screen and then after that ..."
    return [step for part in map(without_stays, out) for step in _two_in_one(part.rstrip(" .!?")) or [part]]


# "Open the calculator and do 25 times 4": "times" is no reason to keep it whole.
_AND_A_SUM = re.compile(r"(?P<first>(?:open|start|launch|bring|pull|get|go\s+to|use)\b.+?)\s*,?\s+and\s+(?:then\s+)?(?P<sum>(?:do|calculate|work\s+out|solve|figure\s+out|tell\s+me)\s+.*\d.*|.*\b(?:plus|minus|times|divided)\b.*)", re.I)


_LIKES_IT = re.compile(r"like(?:\s+(?:it|this|that|(?:this|that|the)\s+(?:\w+\s+)?(?:video|song|one|comment|post|clip|short|movie|picture|photo)))?\s*(?:$|[,.!]|(?:and|then)\b)", re.I)


def _is_joint(text: str, m: re.Match) -> bool:
    before, after = text[: m.start()], text[m.end() :]
    if not before.strip() or before.count('"') % 2:
        return False
    if re.match(r"like\b", after, re.I) and not _LIKES_IT.match(after):
        return False  # "make it big, like the whole screen"
    if re.search(r"\b(?:called|named|titled)\b", before, re.I) and "then" not in m[0].lower():  # but see _FOLDER_AND_IN
        return False  # "the video called stop and go"
    # A verb alone is a request only when it is the name of a button.
    return " " in after.strip() or re.fullmatch(rf"(?:{restraint._SAME_VERB}|undo|redo|enter)\W*", after.strip(), re.I) is not None


# --------------------------------------------------------------- places to go

SITES = {
    "youtube music": "music.youtube.com", "youtube kids": "youtubekids.com", "youtube": "youtube.com", "you tube": "youtube.com", "google": "google.com", "gmail": "mail.google.com",
    "g mail": "mail.google.com", "google mail": "mail.google.com", "my gmail": "mail.google.com",
    "google docs": "docs.google.com", "google drive": "drive.google.com", "google slides": "slides.google.com",
    "google sheets": "sheets.google.com", "google maps": "maps.google.com", "google calendar": "calendar.google.com",
    "google classroom": "classroom.google.com", "google translate": "translate.google.com", "google photos": "photos.google.com",
    "google meet": "meet.google.com", "google news": "news.google.com", "google images": "images.google.com",
    "wikipedia": "wikipedia.org", "amazon": "amazon.com", "ebay": "ebay.com", "reddit": "reddit.com",
    "facebook": "facebook.com", "twitter": "x.com", "github": "github.com", "bing": "bing.com", "yahoo": "yahoo.com",
    "duckduckgo": "duckduckgo.com", "bbc": "bbc.com", "cnn": "cnn.com", "espn": "espn.com", "imdb": "imdb.com",
    "new york times": "nytimes.com", "linkedin": "linkedin.com", "pinterest": "pinterest.com", "twitch": "twitch.tv",
    "netflix": "netflix.com", "hulu": "hulu.com", "disney plus": "disneyplus.com", "walmart": "walmart.com",
    "target": "target.com", "best buy": "bestbuy.com", "etsy": "etsy.com", "canva": "canva.com",
    "khan academy": "khanacademy.org", "quizlet": "quizlet.com", "duolingo": "duolingo.com", "stack overflow": "stackoverflow.com",
    "chatgpt": "chatgpt.com", "chat gpt": "chatgpt.com", "claude": "claude.ai", "instagram": "instagram.com",
    "tiktok": "tiktok.com", "tik tok": "tiktok.com", "whatsapp": "web.whatsapp.com", "whatsapp web": "web.whatsapp.com",
    "spotify": "open.spotify.com", "discord": "discord.com/app", "roblox": "roblox.com", "weather.com": "weather.com",
    "email": "mail.google.com", "e-mail": "mail.google.com", "emails": "mail.google.com", "mail": "mail.google.com",
    "inbox": "mail.google.com", "craigslist": "craigslist.org", "paypal": "paypal.com", "zillow": "zillow.com", "scratch": "scratch.mit.edu",
}  # fmt: skip
# Of these there is an app too: "open spotify" means that one, "go to spotify" the site.
_APP_FIRST = frozenset(
    "spotify whatsapp discord netflix instagram tiktok facebook roblox claude chatgpt linkedin hulu".split()
) | {"chat gpt", "tik tok", "disney plus"}

# Spoken name: what to type in Start, and the programs its windows belong to.
SIDE_BY_SIDE = re.compile(
    r"(?:put|get|have|show|arrange|line\s+up|place|snap)\s+(?:me\s+)?(?:these|those|them|both|(?:these|the|my|both|those)\s+(?:two\s+|open\s+)?(?:windows|programs|apps|two|both)|both\s+of\s+them)(?:\s+(?:up|here))?\s+(?:(?:right\s+)?(?:side\s+by\s+side|next\s+to\s+each\s+other|beside\s+each\s+other|half\s+and\s+half))"
    r"(?:\s+(?:please|on\s+(?:the|my)\s+screen|so\s+[^.!?]*))*", re.I
)
APPS: dict[str, tuple[str, ...]] = {
    "notepad": ("notepad",), "calculator": ("calculatorapp", "calculator"), "paint": ("mspaint",),
    "word": ("winword",), "microsoft word": ("winword",), "excel": ("excel",), "microsoft excel": ("excel",),
    "powerpoint": ("powerpnt",), "microsoft powerpoint": ("powerpnt",), "power point": ("powerpnt",),
    "outlook": ("olk", "outlook"), "onenote": ("onenote", "onenoteim"), "settings": ("systemsettings",),
    "file explorer": ("explorer",), "task manager": ("taskmgr",), "control panel": (), "snipping tool": ("snippingtool",),
    "sticky notes": (), "camera": ("windowscamera",), "photos": ("photos",), "clock": ("time",), "media player": (),
    "microsoft store": ("winstore.app",), "sound recorder": (), "voice recorder": (),
    "google chrome": ("chrome",), "chrome": ("chrome",), "microsoft edge": ("msedge",), "edge": ("msedge",), "firefox": ("firefox",),
    "brave": ("brave",), "opera": ("opera",), "spotify": ("spotify",), "discord": ("discord",), "steam": ("steam", "steamwebhelper"),
    "teams": ("ms-teams", "teams"), "microsoft teams": ("ms-teams", "teams"), "zoom": ("zoom",), "slack": ("slack",),
    "whatsapp": ("whatsapp", "whatsapp.root"), "netflix": (), "instagram": (), "tiktok": (), "telegram": ("telegram",),
    "obs": ("obs64",), "vlc": ("vlc",), "blender": ("blender",), "photoshop": ("photoshop",), "visual studio code": ("code",),
    "vs code": ("code",), "itunes": ("itunes",), "minecraft": ("minecraft", "javaw"), "roblox": ("robloxplayerbeta",),
    "claude": ("claude",), "chatgpt": ("chatgpt",), "epic games": ("epicgameslauncher",), "clipchamp": ("clipchamp",),
    "powershell": ("windowsterminal", "powershell", "pwsh"), "windows powershell": ("windowsterminal", "powershell"), "terminal": ("windowsterminal",),
    "windows terminal": ("windowsterminal",), "command prompt": ("windowsterminal", "cmd"),
}  # fmt: skip
_CALLED = {"bin": "recycle bin", "trash": "recycle bin", "trash can": "recycle bin", "rubbish bin": "recycle bin", "recycling bin": "recycle bin",
           "power point": "powerpoint", "files": "file explorer", "my files": "file explorer", "windows settings": "settings",
           "the settings": "settings", "computer settings": "settings", "system settings": "settings", "vscode": "vs code",
           "explorer": "file explorer", "browser": "chrome", "my browser": "chrome", "web browser": "chrome", "calc": "calculator",
           "the browser": "chrome", "internet": "chrome", "the internet": "chrome", "note pad": "notepad", "google": "google",
           "power shell": "powershell", "cmd": "command prompt", "command line": "terminal", "console": "terminal"}  # fmt: skip

_IN_BROWSER = re.compile(r"\s+(?:in|on|using|with)\s+(?:(?:my|the|a|google)\s+)?(?:browser|chrome|google chrome|edge|firefox|internet|web)\b", re.I)
_NEW_TAB = re.compile(r"\s+in\s+(?:a|another)(?:\s+new)?\s+tab\b", re.I)
_BACK_TO = re.compile(r"(?:go\s+back|switch(?:\s+back)?|change|jump(?:\s+back)?|flip|return|get\s+back)\s+(?:over\s+)?to\s+(.+)", re.I)
_GO_TO = re.compile(
    r"(?:(?:go|get|hop|jump|head|navigate|browse)(?:\s+over)?\s+(?:to|onto|on\s+to|on|into|in\s+to)|(?:take|bring|get)\s+me\s+(?:over\s+)?to|visit|pull\s+up|bring\s+up|load)\s+(.+)", re.I
)
_OPEN = re.compile(r"(?:open(?:\s+up)?|launch|start(?:\s+up)?|run|bring\s+up|pull\s+up|show\s+me)\s+(.+)", re.I)
_TRIM = re.compile(r"^(?:the|my|a)\s+|\s+(?:app|application|program|website|web\s*site|site|home\s*page|page|window)$", re.I)


# The end of a file's name: nobody says it.
_KIND = re.compile(r" (?:docx?|pptx?|xlsx?|pdf|txt|rtf|csv|jpe?g|png|gif|heic|mp3|mp4|mov|wav|m4a|zip|html?|lnk)$")
WAIT = "wait"  # the page is not there yet: ask again in a moment


@dataclass
class Screen:
    """What is known of the screen when the lines are written."""

    app: str = ""  # the program in front ("chrome"), "" on the desktop
    title: str = ""
    rows: list[Shown] = field(default_factory=list)
    windows: list[tuple[str, str]] = field(default_factory=list)  # the other open ones (app, title)
    on: dict = field(default_factory=dict)  # (x, y) of a row: whether that switch is on, where it can be told
    ran: list[str] = field(default_factory=list)  # this request's lines so far
    typing: str = ""  # the role of what has the focus
    mail: bool = False
    went: str = ""  # the address the step before this one went to
    browser: str = "chrome"  # the one to open when none is in front
    minimized: str = ""  # the program whose window Freefall minimized last
    typing_in: str = ""  # the name of the field that has the focus
    picked: tuple = ()  # (name, x, y) of the file that was clicked last
    before: str = ""  # the request before this one, when that was a moment ago
    last_row: tuple = ()  # (name, x, y, role) of the line of a list that was clicked last
    after: str = ""  # what was written just before, and the caret still stands behind it
    did: str = ""  # the steps of this request before this one
    more: bool = False  # something else is asked for after this step
    waited: bool = False  # WAIT was the answer until time was up: the last chance to say what is missing
    began: str = ""  # the title of the window when this step began
    width: int = 0  # of the picture

    @property
    def in_browser(self) -> bool:
        return self.app.lower() in restraint.BROWSERS

    @property
    def in_body(self) -> bool:
        """The text of a mail has the focus, not its To or Subject."""
        return self.mail and self.typing in ("field", "document", "combobox") and restraint.BODY.search(self.typing_in) is not None

    def next_to(self, text: str) -> str:
        """The text with a space before it, when it goes on where the last one stopped."""
        return " " + text if self.after.strip() and self.after[-1:] not in " \n" and text[:1] not in ".,;:!?)" else text

    def typed(self, text: str) -> bool:
        return any(line.startswith("type " + quote(text)) for line in self.ran)


def address_of(task: str) -> str:
    """Where "go to youtube" goes, or ""."""
    said = _IN_BROWSER.sub("", _NEW_TAB.sub("", bare(task)))
    m = _BACK_TO.fullmatch(said) or _GO_TO.fullmatch(said) or _OPEN.fullmatch(said)
    return _address(_named(m[1])[1]) if m else ""


def lines(task: str, s: Screen) -> str:
    """The lines for one request, "" when they are not certain. They end in
    `done`, or in `look` when there is a next step on a screen not seen yet
    (this is asked again then, with the lines that ran in `s.ran`)."""
    said = bare(task)
    if not said or not said.isascii() or len(said) > 1000:
        return ""
    short = said.rstrip(" .!")
    if short.lower() == "never mind":
        return _done("Nothing was changed.")  # all of it was taken back
    found = _lines(said, short, s)
    if not found and short.endswith("?") and not restraint._QUESTION.match(said):  # "could you copy the link?"
        found = _lines(said, short.rstrip(" ?"), s)
    return found


def _lines(said: str, short: str, s: Screen) -> str:
    return (
        _named_folder(said.rstrip(" .!?"), s)
        or _back_to_one(short, s)
        or _back_to_tab(short, s)
        or chords.lines(said.rstrip(" .!?"), s)
        or _search(said, s)
        or _nth_result(short, s)
        or _the_x_one(short, s)
        or _go(said, s)
        or _close_unsaved(short, s)
        or _close(short, s)
        or _volume(short)
        or _bring_back(short, s)
        or _full_screen(short, s)
        or _player(short, s)
        or _this_page(short, s)
        or _checkout(short, s)
        or _buy_or_keep(short, s)
        or _shop_on(short, s)
        or _home_page(short, s)
        or _settings_page(short, s)
        or _toggle(short, s)
        or _thumb_off(short, s)
        or _is_on(said, s)
        or _more(short, s)
        or _clear(short, s)
        or _empty_cart(short, s)
        or _out_of_the_cart(short, s) or _on_their_list(short, s)
        or _discard(short, s)
        or _their_videos(short, s)
        or _close_tabs(short, s)
        or _from_results(short, s)
        or _new_document(short, s)
        or _new_note(short, s)
        or _brightness(short, s)
        or _directions(short, s)
        or _mail_the_link(short, s)
        or _calendar(short, s)
        or sites.lines(short, s)
        or _edit(short, s)
        or _type_enter(short, s)
        or _folder(short, s)
        or _write(said, s)
        or _add_to_list(short, s)
        or _add_item(short, s)
        or _back_up(short, s)
        or _copy_and_paste(short, s)
        or _beside(short, s)
        or _by_the_one(short, s)
        or _mail(short, s)
        or _of_today(short, s)
        or _open_what_is_there(short, s)
    )


_OPEN_THING = re.compile(r"(?:open|click(?:\s+on)?|show\s+me|look\s+at|go\s+(?:to|on))\s+the\s+(?P<w>[a-z][\w'-]*(?:\s[\w'-]+){0,2})", re.I)


# On the page of a thing, and nothing a shop would find: "show me the reviews".
_PART_OF_PAGE = re.compile(r"\b(?:pictures?|photos?|images?|buttons?|reviews?|ratings?|stars|sizes?|colou?rs?|description|details?|prices?|links?|icons?|logo|box|specs|specifications|dimensions|ingredients|instructions|questions?|answers?|next|previous|first|second|third|last|one|other|top|bottom)\b", re.I)
_A_SHOP = re.compile(r"\b(?:amazon|ebay|etsy|walmart|target|ikea|costco|best buy|shop|store)\b", re.I)


def _open_what_is_there(said: str, s: Screen) -> str:
    """"Open the mug", and one thing on this page is a mug."""
    m = _OPEN_THING.fullmatch(said)
    if m is None or not s.in_browser or s.mail or s.ran or restraint._CART.fullmatch(plain(said)) or _named(m["w"])[1] in {**SITES, **APPS} or re.search(r"\b(?:tab|window|page|site|folder|file|app|menu|settings|comments?|description|channel|video|first|second|third|fourth|fifth|last|next|previous|one)\b", m["w"], re.I):
        return ""
    want = restraint.words(m["w"])
    fits = {plain(r[1]): r for r in s.rows if r[0] in ("link", "button", "picture link") and r[3] > 90 and want and want <= restraint.words(r[1]) and not restraint._ACTS.match(r[1])}
    names = sorted(fits, key=len)
    box = next((r for r in s.rows if r[0] in ("combobox", "field") and plain(r[1]).startswith("search")), None)
    if not names and any(re.match(r"add to (?:\w+ )?(?:cart|basket|bag)\b", plain(r[1])) for r in s.rows) and (want <= restraint.words(s.title) or any(want <= restraint.words(r[1]) for r in s.rows if r[0] in ("text", "heading"))):
        return _done(f"The {m['w']} is open already.")
    if not names and box and _A_SHOP.search(s.title) and not re.match(r"(?i)click", said) and not _PART_OF_PAGE.search(m["w"]):
        return f'click {box[2]} {box[3]} "{restraint.short(box[1])}"\ntype {quote(m["w"])}\npress return\n' + _done(f"This is what they have for {m['w']}.")
    if not names or any(names[0] not in n for n in names[1:]):  # its picture and its title are two links to one thing
        return ""
    row = fits[names[0]]
    return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"\n' + _done(f"Opened the {m['w']}.")


# What changes from day to day: a model on this computer can only make it up.
_WHEN = r"(?:today|tonight|tomorrow|now|right\s+now|this\s+(?:morning|afternoon|evening|week|weekend)|(?:on|this|next)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))"
_OF_TODAY = re.compile(
    r"(?:(?:can|could)\s+you\s+)?(?:(?:please\s+)?(?:tell\s+me|show\s+me|check|see|find\s+out|look\s+up)\s+)?(?P<q>"
    r"(?:what(?:'?s|\s+is|\s+will)|how(?:'?s|\s+is)|is|will|if|whether)?\s*(?:the\s+)?(?:weather|forecast|temperature\s+(?:outside|in|today|tomorrow))\b.*"
    rf"|(?:is\s+it|will\s+it|if\s+it(?:'s|\s+is|\s+will)?|whether\s+it(?:'s|\s+is|\s+will)?)\s+(?:be\s+|going\s+to\s+(?:be\s+)?|gonna\s+(?:be\s+)?)?(?:rain|snow|hot|cold|warm|sunny|windy|dry|wet|icy|raining|snowing)\b.*"
    r"|do\s+(?:i|we)\s+need\s+(?:an?\s+|my\s+|our\s+)?(?:umbrella|coat|raincoat|sun\s?cream)\b.*"
    r"|who(?:'s|\s+is)?\s+(?:won|winning|playing\s+in)\s+(?:the\s+|in\s+the\s+)?\S.*|what(?:'?s|\s+is|\s+was)\s+the\s+(?:final\s+)?score\s+(?:in|of|for|at)\s+\S.*"
    rf"|(?:what\s+time|when)\s+(?:does|do|will)\s+(?!(?:it|this|that|they|he|she|we|you|i)\b)(?:the\s+)?[\w' -]{{2,40}}?\s+(?:open|close|shut)(?:\s+(?:until|till))?(?:\s+{_WHEN})?|is\s+(?!(?:it|this|that|the)\b)[\w' -]{{2,40}}?\s+(?:still\s+)?open\s+{_WHEN}"
    r"|(?:what(?:'?s|\s+is)|how\s+(?:much|high)\s+(?:is|are))\s+(?:the\s+)?(?:[\w' -]{2,30}?\s+)?(?:share\s+price|stock\s+price|shares|exchange\s+rate|bitcoin)\b.*"
    r"|(?:what(?:'?s|\s+is)|how\s+much\s+(?:is|are))\s+[\w' ]{1,30}?\s+(?:pounds?|dollars?|euros?|yen|rupees|shekels)\s+(?:in|to|into)\s+(?:\w+\s+)?(?:pounds?|dollars?|euros?|yen|rupees|shekels))", re.I
)
_FROM_THE_SCREEN = re.compile(r"\b(?:on|in|to|from)\s+(?:this|the|that|my)\s+(?:page|video|screen|article|e-?mail|letter|note|text|file|calendar)\b|\bsays?\b|\bdo\s+(?:they|you)\s+think\b|\b(?:19|20)\d\d\b", re.I)


def _of_today(said: str, s: Screen) -> str:
    if (what := clocks.looked_up(said.rstrip(" .!?"))) and not s.ran:
        return _search(f"search google for {what}", s)
    return _of_today_there(said, s)


def _of_today_there(said: str, s: Screen) -> str:
    """The weather, who won, when a shop closes: looked up, unless it is in
    front of them already."""
    m = _OF_TODAY.fullmatch(said.rstrip(" .!?"))
    if m is None or _FROM_THE_SCREEN.search(said) or re.search(r"[.!?]\s+\S", said):
        return ""
    asked = restraint.words(m["q"])
    if s.ran and s.typed(m["q"]) or not s.ran and len(asked & restraint.words(s.title)) > 1 or re.search(r"\bweather\b", said, re.I) and re.search(r"\b(?:weather|forecast)\b", s.title, re.I):
        return ""
    what = re.sub(r"(?i)^(?:if|whether)\s+it(?:'s|\s+is)\b", "is it", m["q"])
    what = re.sub(r"(?i)^(?:if|whether)\s+it\s+will\b", "will it", what)
    lines = _search(f"search google for {re.sub('(?i)^(?:if|whether) ', '', what)}", s)
    if re.search(r"\bgoogle(?: search)?(?: - google chrome)?$|^new tab\b", s.title, re.I) and "youtube" not in s.title.lower():
        return lines
    return lines.replace("press ctrl+l\n", "press ctrl+t\n", 1)  # the video that is on stays


def _named(rest: str) -> tuple[str, str]:
    """The name as it was said, and in plain words."""
    rest = rest.strip(" .,!?")
    for _ in range(3):
        rest = _TRIM.sub("", rest).strip()
    low = " ".join(rest.lower().split())
    return rest, _CALLED.get(low, low)


def _address(name: str) -> str:
    """The address of a site that was named, "" for anything else."""
    if name in SITES:
        return SITES[name]
    spoken = re.sub(r"\s+(?:dot)\s+|\s+\.\s*|\.\s+", ".", name)
    if re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?", spoken) and (link := instant_link(spoken)):
        if link.startswith("https://"):
            return spoken
    return ""


def _enter(address: str, new_tab: bool = False) -> list[str]:
    return ["press ctrl+t" if new_tab else "press ctrl+l", f"type {quote(address)}", "press return"]


# "Notepad - 2 running windows pinned", "Spotify pinned"
_BUTTON = re.compile(r"(.+?)(?: - (\d+) running windows?)?(?: pinned)?", re.I)


def _browser_first(s: Screen) -> str:
    """No browser is in front: that comes first, the rest once it is there."""
    return "\n".join([*_bring(s.browser, s), "look"])


_BRING_BACK = re.compile(r"(?:(?:bring|get|put)\s+(?:me\s+)?(?:the\s+|my\s+)?(?P<a>\S.*?)\s+(?:back(?:\s+up)?|(?:back\s+)?(?:up\s+)?(?:to|in)\s+(?:the\s+)?front|up\s+again|back\s+(?:on\s+(?:the|my)\s+screen|here))|(?:bring|get)\s+back\s+(?:the\s+|my\s+)?(?P<b>\S.*?))(?:\s+(?:for\s+me|please))*", re.I)


def _bring_back(said: str, s: Screen) -> str:
    """"Bring the browser back up", for a program that has a window."""
    m = _BRING_BACK.fullmatch(said.rstrip(" .!?"))
    spoken, name = _named(m["a"] or m["b"]) if m else ("", "")
    if name in APPS and s.app.lower() in APPS[name] and not s.ran:
        return _done(f"{spoken[:1].upper() + spoken[1:]} is in front already.")
    if name not in APPS or not _open_window(name, s):
        return ""
    way = _bring(name, s)
    return "\n".join([*way, _done(f"{spoken[:1].upper() + spoken[1:]} is back.")]) if way[0] != "press win" and not s.ran else ""


def _bring(name: str, s: Screen) -> list[str]:
    """The lines that put an app in front: its button on the taskbar when it
    has a window, else its name in the Start menu."""
    wanted = {"edge": "microsoft edge", "chrome": "google chrome", "msedge": "microsoft edge", "code": "visual studio code"}.get(name, name)
    fits = []
    for role, label, x, y in s.rows:
        m = _BUTTON.fullmatch(label) if role == "taskbar" else None
        if m is None:
            continue
        own = plain(m[1])
        if own in (plain(wanted), plain(name)) or own.startswith(plain(name) + " ") or own.endswith(" " + plain(name)):
            fits.append((m[2], f'click {x} {y} "{label}"'))
    if fits:
        # A Chrome with profiles has its window under a button of its own
        # ("Work - Chrome - 1 running window"); the plain icon starts another.
        open_, click = next((f for f in fits if f[0]), fits[0])
        # Of several windows, Ctrl with the click brings the one used last.
        return [click] if (open_ or "1") == "1" else ["hold ctrl", click, "release ctrl"]
    return ["press win", f"type {quote(wanted if name in ('msedge', 'edge') else name)}", "press return"]


def _done(what: str) -> str:
    return f"done {quote(what)}"


def _go(said: str, s: Screen) -> str:
    new_tab = _NEW_TAB.search(said) is not None
    said = _NEW_TAB.sub("", said)
    in_browser = _IN_BROWSER.search(said) is not None
    said = _IN_BROWSER.sub("", said)
    back, go, start = _BACK_TO.fullmatch(said), _GO_TO.fullmatch(said), _OPEN.fullmatch(said)
    m = back or go or start
    if m is None:
        return ""
    spoken, name = _named(m[1])
    if not name or len(name) > 60:
        return ""
    here = [r for r in s.rows if r[0] in restraint._PRESSABLE | {"row", "treeitem"} and plain(r[1]) in (plain(name), plain(spoken))]
    if not here and s.app.lower() in ("", "explorer"):  # "my essay" is Essay.docx
        here = [r for r in s.rows if r[0] == "row" and _KIND.sub("", plain(r[1])) in (plain(name), plain(spoken))]
    if name == "settings" and any(plain(r[1]).startswith(("theater mode", "full screen")) for r in s.rows):
        here = []  # the gear of a video player: not what "open settings" means
    if len(here) == 1 and back is None and not (new_tab or in_browser or s.ran):
        # Something on the screen is called just that: it is what was meant.
        return f'click {here[0][2]} {here[0][3]} "{here[0][1]}"\n' + _done(f"Opened {spoken}.")
    if name == "desktop folder":
        return _known_folder("Desktop", s)
    if folder := _FOLDERS.get(re.sub(r"\s+folder$", "", name)):
        if name.endswith("folder") or not s.in_browser or folder in ("Downloads", "Documents"):
            return _known_folder(folder, s)
    address = _address(name)
    if name in ("email", "e-mail", "emails", "mail", "inbox"):
        if s.mail or re.search(r"\b(?:the|this|that|an?|new) \S+$", m[1].strip(" ."), re.I):
            return ""  # "open the email": one of those in the list
        if _open_window("outlook", s):
            name = "outlook"
    site = address and (in_browser or new_tab or name not in APPS or name not in _APP_FIRST or go is not None)
    if back is not None and not (in_browser or new_tab or s.ran) and not (name in APPS and _open_window(name, s)):
        # "Go back to youtube": the tab or the window it is open in.
        if s.in_browser and plain(name) in plain(s.title):
            return _done(f"{spoken[:1].upper() + spoken[1:]} is open already.")
        tabs = [r for r in s.rows if r[0] == "tab" and plain(name) in plain(r[1])]
        if tabs and plain(name) not in plain(s.title):
            return f'click {tabs[0][2]} {tabs[0][3]} "{tabs[0][1]}"\n' + _done(f"Went back to {spoken}.")
        if app := next((a for a, title in s.windows if plain(name) in plain(title)), ""):
            way = _bring(app.lower(), s)
            return "\n".join([*way, _done(f"Went back to {spoken}.")]) if way[0] != "press win" else ""
    if site and not (back is not None and name in APPS and _open_window(name, s)):
        if s.typed(address):
            return _done(f"Opened {spoken}.")
        if not s.in_browser:
            # Tried once: what came instead of the browser is for the model to see.
            return "" if s.ran else _browser_first(s)
        return "\n".join([*_enter(address, new_tab), _done(f"Opened {spoken}.")])
    if start is not None and (said_ := _open_file(name, s)):
        return said_
    if name in APPS and not s.ran:
        if s.app.lower() in APPS[name]:
            return _done(f"{spoken[:1].upper() + spoken[1:]} is open already.")
        if name == "google chrome":
            name = "chrome"
        return "\n".join([*_bring(name, s), _done(f"Opened {spoken}.")])
    if start is not None and s.typing != "document" and (not s.in_browser and s.app.lower() in ("", "explorer") or s.ran) and _MAYBE_A_FILE.match(said) and not _NO_FILE.search(name):
        if s.ran and s.typed(stem := plain(name)) and not any(re.match(re.escape(stem) + r"\b", plain(r[1])) for r in s.rows if r[0] in ("row", "button")):
            return "press escape\n" + _done(f"I found nothing called {spoken}.")
        return _open_file(f"{name} file", s)
    return ""


# "Open the reading list", with the desktop in front: no program is called so.
_MAYBE_A_FILE = re.compile(r"open\s+(?:up\s+)?(?:the|my)\s+[\w'-]+(?:\s[\w'-]+){0,3}$", re.I)
_NO_FILE = re.compile(
    r"\b(?:menu|start|bar|window|tab|folder|bin|trash|settings?|app|program|computer|laptop|screen|desktop|taskbar|browser|internet|web|site|page|email|mail|inbox|message|video|song|music|game|store|shop|calendar|clock|camera|one|ones|first|second|third"
    r"|fourth|fifth|last|next|other|right|left|top|bottom|middle|drive|usb|link|door|window|box|list\s+of|panel|keyboard|mouse|terminal|prompt|manager)\b", re.I
)


# "The words they say under the picture", "the big picture": no file is called that.
_NO_STEM = re.compile(r"\b(?:they|i|we|you|he|she|it|that|this|these|those|there|under|on|of|with|who|what|where|says?|first|second|third|fourth|fifth|last|next|previous|other|big(?:ger|gest)?|small(?:er|est)?|top|bottom|left|right|same|main|whole|new|whichever|any|some)\b", re.I)
_A_FILE = re.compile(r"(?P<stem>\S.*?)\s+(?:spreadsheet|workbook|document|doc|file|pdf|presentation|powerpoint|slideshow|picture|photo|pic|snap|image|recording)", re.I)


def _open_file(name: str, s: Screen) -> str:
    """"Open the budget spreadsheet": the file called that, where it shows,
    else what the search of the Start menu finds for it."""
    if (m := _A_FILE.fullmatch(name)) is None or name in APPS or _NO_STEM.search(m["stem"]) or len(m["stem"].split()) > 6:
        return ""
    if s.in_browser and re.search(r"\b(?:picture|photo|image)$", name, re.I) or s.in_browser and re.search(r"\b(?:drive|docs|sheets|slides|onedrive|sharepoint|dropbox)\b", s.title, re.I):
        return ""
    stem = plain(re.sub(r"(?i)(?<=\S)\s+(?:pics?|photos?|pictures?|images?|snaps?|docs?|documents?)$", "", m["stem"]))  # "the file dog pic"
    if re.fullmatch(r"(?:middle|centre|center|first|second|third|fourth|fifth|last|top|bottom|other|next)", stem):
        return ""  # where it is, not what it is called
    if s.app.lower() in ("", "explorer") and not s.typed(stem):
        here = [r for r in s.rows if r[0] == "row" and _KIND.sub("", plain(r[1])) == stem]
        if not here and " " in stem:  # "the July invoice" is Invoice July.pdf
            here = [r for r in s.rows if r[0] == "row" and sorted(_KIND.sub("", plain(r[1])).split()) == sorted(stem.split())]
        if len(here) == 1:
            return f'click {here[0][2]} {here[0][3]} "{here[0][1]}"\n' + _done(f"Opened {here[0][1]}.")
    if not s.ran:
        return f"press win\ntype {quote(stem)}\nlook"
    if s.typed(stem) and not any(line.startswith(("click", "press return")) for line in s.ran):
        found = [r for r in s.rows if r[0] in ("row", "button") and re.match(re.escape(stem) + r"\b.*\b(?:docx?|pptx?|xlsx?|pdf|txt|rtf|csv|jpe?g|png|document|worksheet|file)\b", plain(r[1]))]
        if found:
            return f'click {found[0][2]} {found[0][3]} "{restraint.short(found[0][1])}"\n' + _done(f"Opened {m['stem']}.")
        shown = [plain(r[1]) for r in s.rows if r[0] in ("row", "button", "listitem", "link")]
        ours = [n for n in shown if restraint.words(stem) <= restraint.words(n) and not re.search(r"\b(?:web|online|internet|search)\b", n)]
        if not ours:  # Return would look for it on the web
            return "press escape\n" + _done(f"I found nothing called {m['stem']}.") if s.waited else WAIT
        return "press return\n" + _done(f"Opened {m['stem']}.")
    return ""


def _named_folder(said: str, s: Screen) -> str:
    """"Open the Homework folder": the one on the screen, else what the search
    of the Start menu calls a folder, else the one on the desktop. The next
    step waits until it is open."""
    m = chords._OPEN_FOLDER.fullmatch(said)
    if m is None or s.app not in ("", "explorer") or plain(m["what"]) in _FOLDERS or plain(m["what"]) == "desktop":
        return ""
    name = m["what"]
    over = _done(f"Opened {name}.")
    if s.app == "explorer" and plain(s.title).startswith(plain(name)) and (s.ran or s.more):
        return over
    if any(line.startswith(("double", "click")) for line in s.ran):
        return WAIT
    shown = any("win+d" in line or "cmd+d" in line for line in s.ran)  # the desktop
    if s.typed(name) and not shown:  # one click opens what the search found
        found = [r for r in s.rows if r[0] in ("row", "button", "listitem") and re.match(re.escape(plain(name)) + r"\b.*\bfolder\b", plain(r[1]))]
        if found:
            return f'click {found[0][2]} {found[0][3]} "{restraint.short(found[0][1])}"\n' + ("look" if s.more else over)
        if not any(r[0] in ("row", "button", "listitem") and plain(name) in plain(r[1]) for r in s.rows):
            return WAIT  # it is still searching
        return "press escape\npress win+d\nlook"
    if row := chords._only(name, chords._that_kind("folder", s.rows), frozenset({"row", "cell"})):
        return f'double {row[2]} {row[3]} "{row[1]}"\n' + ("look" if s.more else over)
    side = [r for r in s.rows if r[0] in restraint._PRESSABLE | {"treeitem", "listitem"} and plain(r[1]) == plain(name)]
    if s.app == "explorer" and len(side) == 1:
        return f'click {side[0][2]} {side[0][3]} "{side[0][1]}"\nlook'
    if not s.typed(name) and (s.app == "explorer" or s.ran):
        return f"press win\ntype {quote(name)}\nlook"
    return ""


# Folders every Windows computer has: the address bar of a folder window knows them by name.
_FOLDERS = {n.lower(): n for n in ("Pictures", "Documents", "Downloads", "Music", "Videos")} | {
    "photos": "Pictures", "pics": "Pictures", "images": "Pictures", "songs": "Music", "movies": "Videos", "files": "Documents",
}  # fmt: skip


def _known_folder(folder: str, s: Screen) -> str:
    if s.app.lower() == "explorer" and plain(s.title).startswith(plain(folder)):
        return _done(f"Opened {folder}.")
    if s.typed(folder):
        return WAIT
    if s.app.lower() == "explorer":
        return f"press ctrl+l\ntype {quote(folder)}\npress return\nlook"
    return WAIT if s.ran else "press win+e\nlook"


def _open_window(name: str, s: Screen) -> bool:
    return any(app.lower() in APPS.get(name, ()) for app, _ in s.windows)


_CLOSE = re.compile(r"(?:close|quit|exit|shut)(?:\s+(?:out\s+of|down))?\s+(.+)", re.I)


_CLOSE_FRONT = re.compile(r"(?:close|shut|quit|exit|get\s+out\s+of)(?:\s+down)?\s+(?:this|the|that)\s+(?:window|app|program|application)", re.I)
_CLOSE_IT = re.compile(r"(?:close|shut|quit|exit)(?:\s+(?:out\s+of|down))?\s+(?:it|this|that)(?:\s+(?:down|now))?", re.I)
_CLOSE_ALL = re.compile(
    r"(?:close|quit|exit|shut)(?:\s+down)?\s+(?:(?:all|every)(?:\s+(?:of\s+)?(?:my|the|these|single|open))*\s+(?:open\s+)?(?:windows?|apps?|programs?|applications?)|everything)(?:\s+(?:down|up|that(?:'s|\s+is)\s+open))?", re.I
)
_CLOSE_ALL_BUT = re.compile(
    r"(?:close|quit|exit|shut)(?:\s+down)?\s+(?:(?:all|every)(?:\s+(?:of\s+)?(?:my|the|these|single|open|other))*\s+(?:open\s+)?(?:windows?|apps?|programs?|applications?)|everything(?:\s+else)?)\s*,?\s+"
    r"(?:(?:except|but|apart\s+from|other\s+than)(?:\s+for)?|(?:but\s+|and\s+)?(?:please\s+)?(?:keep|leave|do\s+not\s+close|don'?t\s+close|not))\s+(?:keep\s+|leave\s+|do\s+not\s+close\s+|don'?t\s+close\s+)?"
    r"(?P<keep>\S.*?)(?:\s+(?:open|there|alone|running))?", re.I
)
_HIDE_APP = re.compile(r"(?:minimi[sz]e|hide|put\s+away)\s+(?P<what>.+)", re.I)
MOST_WINDOWS = 15


def _close_all_but(what: str, s: Screen) -> str:
    """Each of the others is brought to the front and closed."""
    keep = _app_named(what, s)[1]
    stays = (s.app.lower(),) if re.fullmatch(r"(?:this|that)(?:\s+(?:one|window))?", what, re.I) and not s.ran else APPS.get(keep, ())
    if not stays or not s.windows and not s.app:
        return ""
    if any(plain(r[1]).startswith(("dont save", "don t save", "don't save")) for r in s.rows if r[0] == "button"):
        return _done("There is something that is not saved yet. Should I save it?")
    if s.app and s.app.lower() not in stays:
        return "press alt+f4\nlook" if len(s.ran) < 2 * MOST_WINDOWS else ""
    away = next((app.lower().removesuffix(".exe") for app, _ in s.windows if app.lower().removesuffix(".exe") not in stays), "")
    if not away:
        return _done("The others are closed.")
    name = next((n for n, exes in APPS.items() if away in exes), "")
    way = _bring(name, s) if name else ["press win"]
    return "\n".join([*way, "look"]) if way[0] != "press win" and len(s.ran) < 2 * MOST_WINDOWS else ""


def _close_all(said: str, s: Screen) -> str:
    """One window after the other, each seen before it is closed: on the empty
    desktop Alt+F4 would shut the computer down. A window that asks about
    unsaved work is left for the user."""
    if m := _CLOSE_ALL_BUT.fullmatch(said):
        return _close_all_but(m["keep"], s)
    if _CLOSE_ALL.fullmatch(said) is None:
        return ""
    names = {plain(r[1]) for r in s.rows if r[0] == "button"}
    if any(n.startswith(("dont save", "don t save", "don't save")) for n in names):
        return _done("There is something that is not saved yet. Should I save it?")
    if not s.app and s.windows:
        app = s.windows[0][0].lower().removesuffix(".exe")
        name = next((n for n, exes in APPS.items() if app in exes), "")
        way = _bring(name, s) if name else ["press win"]
        return "\n".join([*way, "look"]) if way[0] != "press win" and len(s.ran) < 2 * MOST_WINDOWS else ""
    if not s.app:
        return _done("Everything is closed.")
    return "press alt+f4\nlook" if len(s.ran) < 2 * MOST_WINDOWS else ""


_THE_BROWSER = re.compile(r"(?:web\s*|internet\s*)?browser|internet|web|net", re.I)


def _app_named(rest: str, s: Screen) -> tuple[str, str]:
    """As `_named`; "the browser" is the one in front, else one that is open."""
    spoken, name = _named(rest)
    if _THE_BROWSER.fullmatch(spoken):
        opened = [app.lower().removesuffix(".exe") for app, _ in s.windows]
        app = s.app if s.in_browser else s.browser if s.browser in opened else next((a for a in opened if a in restraint.BROWSERS), s.browser)
        name = next((n for n, exes in APPS.items() if app.lower() in exes), name)
    return spoken, name


_HIDE_REST = re.compile(r"(?:minimi[sz]e|hide|put\s+away)\s+(?:everything|all(?:\s+(?:the|my))?(?:\s+(?:other\s+)?windows)?)(?:\s+else)?\s*,?\s+(?:but|except|apart\s+from|other\s+than)(?:\s+for)?\s+(?P<keep>\S.*)", re.I)


def _hide_app(said: str, s: Screen) -> str:
    """"Minimize Notepad", also when it is behind another window."""
    if m := _HIDE_REST.fullmatch(said):  # Windows+Home minimizes all but the one in front
        name = _app_named(m["keep"], s)[1]
        if re.fullmatch(r"(?:this|that|it)(?:\s+(?:window|one))?", m["keep"], re.I) or name in APPS and s.app and s.app.lower() in APPS[name]:
            return "press win+home\n" + _done("The others are out of the way.") if s.app else ""
        way = _bring(name, s) if name in APPS and not s.ran and _open_window(name, s) else ["press win"]
        return "\n".join([*way, "look"]) if way[0] != "press win" else ""
    m = _HIDE_APP.fullmatch(said)
    spoken, name = _app_named(m["what"], s) if m else ("", "")
    if name not in APPS or not APPS[name]:
        return ""
    if s.app.lower() in APPS[name]:
        row = next((r for r in s.rows if r[0] == "button" and plain(r[1]) in ("minimize", "minimise")), None)
        return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done(f"{spoken[:1].upper() + spoken[1:]} is out of the way.") if row else ""
    if s.ran or not _open_window(name, s):
        return "" if s.ran or not s.windows else _done(f"{spoken[:1].upper() + spoken[1:]} is not open.")
    way = _bring(name, s)
    return "\n".join([*way, "look"]) if way[0] != "press win" else ""


_SIDE_ONE = re.compile(
    r"(?P<do>close|shut|exit|quit|get\s+rid\s+of|minimi[sz]e|hide|put\s+away|maximi[sz]e)\s+(?:the\s+(?P<a>left|right)(?:[\s-]+hand)?\s+(?:one|window|side|half|program|app)|the\s+(?:one|window|program|app|thing)\s+on\s+the\s+(?P<b>left|right)(?:[\s-]+hand)?(?:\s+side)?)", re.I
)


WHICH_SIDE = re.compile(r"\bthe\s+(?P<a>left|right)(?:[\s-]+hand)?\s+(?:one|window|side|half|program|app)\b|\bon\s+the\s+(?P<b>left|right)\b", re.I)


def side_of(rows: list, width: int) -> str:
    """The half of the screen the window in front fills, "" when it is not
    on one half."""
    xs = [r[2] for r in rows if r[0] != "taskbar"]
    if not xs or not width:
        return ""
    return "left" if max(xs) <= width * 0.52 else "right" if min(xs) >= width * 0.48 else ""


def _side_one(said: str, s: Screen) -> str:
    """"Close the left one", with two windows side by side."""
    m = _SIDE_ONE.fullmatch(said)
    if m is None or not s.app or not (front := side_of(s.rows, s.width)):
        return ""
    if front != (m["a"] or m["b"]).lower():
        return "" if s.ran else "press alt+tab\nlook"
    do = m["do"].lower()
    if do.startswith("maxim"):
        return "press win+up\n" + _done("Made it big.")
    if do.startswith("minim") or do in ("hide", "put away"):
        row = next((r for r in s.rows if r[0] == "button" and plain(r[1]) in ("minimize", "minimise")), None)
        return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("Put it away.") if row else ""
    return "press alt+f4\n" + _done("Closed it.")


_SWAP_SIDES = re.compile(r"(?:swap|switch|flip)\s+(?:(?:these|the|those|my|both)\s+)?(?:two|both|these|windows|sides)(?:\s+(?:windows|programs|apps|of\s+them))?(?:\s+(?:round|around|over|sides|places))*", re.I)


def to_side(side: str, s: Screen) -> str:
    """The keys that put the window in front on that half. From the other
    half the first press only lets go of it, so there is a look after it."""
    since = [line for line in s.ran if "win+" in line or "alt+tab" in line]
    while since and any("alt+tab" in line for line in since):
        since.pop(0)
    return f"press win+{side}\nlook" if side_of(s.rows, s.width) != side and len(since) < 2 else ""


def _swap_sides(said: str, s: Screen) -> str:
    """"Swap these two round", with two windows side by side."""
    if _SWAP_SIDES.fullmatch(said) is None or not s.app:
        return ""
    keys = [line for line in s.ran if "win+" in line]
    front = side_of(s.rows, s.width)
    if not keys and not front or not s.windows:
        return ""
    first = ("left" if "win+left" in keys[0] else "right") if keys else {"left": "right", "right": "left"}[front]
    over = any("alt+tab" in line for line in s.ran)
    want = first if not over else {"left": "right", "right": "left"}[first]
    if way := to_side(want, s):
        return way
    if front != want:
        return ""
    return _done("Swapped them.") if over else "press alt+tab\nlook"


_CLOSE_KIND = re.compile(r"(?:close|shut|exit|leave|get\s+out\s+of)\s+(?:down\s+)?(?:the|that|this|my)\s+(?P<kind>video|movie|clip|film|e-?mail|mail|note|picture|photo|image|song|music)(?:\s+(?:now|again|please|down|up))*", re.I)
_OPEN_KINDS = (
    (r"video|movie|clip|film", r"youtube|video|netflix|vimeo|movie|vlc|disney|prime|twitch|\.mp4|\.mov|media player"),
    (r"e-?mail|mail", r"gmail|outlook|mail|thunderbird|olk"),
    (r"note", r"notepad|note|keep|onenote|sticky"),
    (r"picture|photo|image", r"photos?|paint|pictures?|images?|\.jpe?g|\.png|\.gif|\.webp|viewer"),
    (r"song|music", r"spotify|music|itunes|player|youtube|soundcloud|vlc"),
)


def _close_kind(said: str, s: Screen) -> str:
    """"Close the email" with a video in front had closed the browser."""
    m = _CLOSE_KIND.fullmatch(said)
    if m is None or s.ran or s.mail and "mail" in m["kind"].lower():
        return ""
    kind = plain(m["kind"])
    fits = next(there for name, there in _OPEN_KINDS if re.fullmatch(name, kind))
    if re.search(rf"(?i){fits}", f"{s.app} {s.title}") or any(re.match(r"(?:play|pause)\b", plain(r[1])) for r in s.rows) and kind in ("video", "movie", "clip", "film", "song", "music"):
        return ""
    if kind == "note" and any(app.lower().removesuffix(".exe") == "notepad" for app, _ in s.windows):
        return lines("close notepad", s)
    return f"say {quote(f'I see no {kind} open here.')}\n" + _done("Nothing was closed.")


def _close(said: str, s: Screen) -> str:
    """"Close notepad": it is brought to the front first."""
    if way := _close_kind(said, s):
        return way
    if way := _side_one(said, s) or _swap_sides(said, s):
        return way
    if way := _close_all(said, s) or _hide_app(said, s):
        return way
    if _CLOSE_IT.fullmatch(said) and s.in_browser and not s.ran and not (s.mail and any(re.match(r"(?:discard|save (?:&|and) close)\b", plain(r[1])) for r in s.rows)):
        # The page, and not the browser with all the other tabs. A box on the
        # page has a button of its own for it.
        if any(r[0] == "button" and r[3] > 90 and re.match(r"(?:close|dismiss|no thanks)\b(?! tab)", plain(r[1])) for r in s.rows):
            return ""
        back = next((r for r in s.rows if s.mail and r[0] != "tab" and re.match(r"back to inbox\b", plain(r[1]))), None)
        return f'click {back[2]} {back[3]} "{back[1]}"\n' + _done("Back in the list.") if back else "press ctrl+w\n" + _done("Closed it.")
    if not s.app and not s.ran and s.rows and (_CLOSE_FRONT.fullmatch(said) or _CLOSE_IT.fullmatch(said)):
        return f"say {quote('Nothing is open in front.')}\n" + _done("Nothing was closed.")
    if _CLOSE_FRONT.fullmatch(said) or s.app and not s.in_browser and _CLOSE_IT.fullmatch(said):
        # Nothing in front: on the empty desktop this key shuts the computer
        # down. A second Close button: something in the window is meant, maybe.
        if s.ran or not s.app or sum(r[0] == "button" and plain(r[1]) == "close" for r in s.rows) > 1 or s.app.lower() == "explorer" and s.title in ("", "Program Manager"):
            return ""
        return "press alt+f4\n" + _done("Closed it.")
    m = _CLOSE.fullmatch(said)
    if m is None:
        return ""
    spoken, name = _app_named(m[1], s)
    if name not in APPS or not APPS[name] or re.search(r"\b(?:tab|all)\b", said, re.I):
        return ""
    if s.app.lower() in APPS[name]:
        return "press alt+f4\n" + _done(f"Closed {spoken}.")
    if s.ran:
        return ""  # it did not come to the front
    if not _open_window(name, s):
        return _done(f"{spoken[:1].upper() + spoken[1:]} is not open.") if s.windows or s.app else ""
    way = _bring(name, s)
    return "\n".join([*way, "look"]) if way[0] != "press win" else ""


# ------------------------------------------------------- sound, picture, switches

_LOUDER = re.compile(
    r"(?:turn|put)\s+(?:it|(?:the|my)\s+(?:volume|sound|music|audio))\s+(?P<way>up|down)(?:\s+(?P<much>an?\s+(?:little|bit|lot|touch|tad|notch|smidge|fraction)(?:\s+bit)?|more|all the way))?"
    r"|turn\s+(?P<way2>up|down)\s+(?:the|my)\s+(?:volume|sound|music|audio)(?:\s+(?P<much2>an?\s+(?:little|bit|lot|touch|tad|notch|smidge|fraction)(?:\s+bit)?|more|all the way))?"
    r"|(?:make\s+(?:it|this|that|the\s+(?:sound|volume))\s+)?(?P<much3>(?:an?\s+(?:little|bit|lot|touch|tad|notch|smidge|fraction)|much)(?:\s+bit)?\s+)?(?P<way3>louder|quieter|softer)|volume\s+(?P<way4>up|down)"
    r"|(?:raise|increase|lower|decrease|reduce)\s+(?:the|my)\s+(?:volume|sound)",
    re.I,
)
_ALL_THE_WAY = re.compile(
    r"(?:turn|put|crank)\s+(?:it|(?:the|my)\s+(?:volume|sound|music))\s+(?:all\s+the\s+way|fully)\s+(?P<way>up|down)"
    r"|(?:turn|put|crank)\s+(?P<way2>up|down)\s+(?:the|my)\s+(?:volume|sound|music)\s+all\s+the\s+way|(?P<max>full|max(?:imum)?)\s+volume|volume\s+(?P<max2>max|full|all\s+the\s+way\s+up)",
    re.I,
)
_LEVEL = re.compile(r"(?:set|turn|put|change)\s+(?:the|my)\s+(?:volume|sound)\s+(?:up\s+|down\s+)?(?:to|at)\s+(\d{1,3})(?:\s*%|\s+percent)?|volume\s+(\d{1,3})(?:\s*%|\s+percent)?", re.I)
_MUTE_ALL = re.compile(r"(?:un)?mute\s+(?:the\s+|my\s+)?(?:computer|pc|laptop|volume|speakers?|sound|audio|everything)", re.I)


def _volume(said: str) -> str:
    """The keyboard's own volume keys: each press is 2 percent."""
    if m := _LEVEL.fullmatch(said):
        level = min(100, int(m[1] or m[2]))
        return "\n".join(["press volumedown"] * 50 + ["press volumeup"] * round(level / 2) + [_done(f"The volume is {level}.")])
    if _MUTE_ALL.fullmatch(said):
        return "press mute\n" + _done("Muted." if not said.lower().startswith("un") else "Sound on.")
    if m := _ALL_THE_WAY.fullmatch(said):
        down = "down" in (m["way"], m["way2"])
        return "\n".join([f"press volume{'down' if down else 'up'}"] * 50 + [_done("As quiet as it goes." if down else "As loud as it goes.")])
    if re.fullmatch(r"(?:it(?:'s|\s+is)|that(?:'s|\s+is)|this\s+is)\s+(?:way\s+|a\s+bit\s+|much\s+)?too\s+(?:loud|quiet)", said, re.I):
        return _volume("turn it " + ("down" if said.lower().endswith("loud") else "up"))
    m = _LOUDER.fullmatch(said)
    if m is None:
        return ""
    way = (m["way"] or m["way2"] or m["way3"] or m["way4"] or said.split()[0]).lower()
    much = (m["much"] or m["much2"] or m["much3"] or "").lower()
    up = way in ("up", "louder", "raise", "increase")
    times = 50 if "all" in much else 12 if "lot" in much or "much" in much else 3 if much and "more" not in much else 5
    return "\n".join([f"press volume{'up' if up else 'down'}"] * times + [_done("Louder." if up else "Quieter.")])


_FULL = re.compile(r"(?:(?:make|put|show|play|turn)\s+(?:it|this|that|(?:the|this)\s+(?:video|movie|clip))\s+(?:in\s+|on\s+|to\s+|into\s+)?|(?:go|enter|open)\s+(?:in\s+|into\s+|to\s+)?)?full\s*screen", re.I)
_UNFULL = re.compile(r"(?:exit|leave|close|stop|get\s+out\s+of|go\s+out\s+of|turn\s+off)\s+(?:the\s+)?full\s*screen", re.I)


_SECONDS = re.compile(
    rf"(?:(?:(?:skip|go|jump|move|fast\s?-?\s?forward|forward)(?:\s+(?:it|the\s+video))?\s*(?P<way>ahead|forwards?|on|back(?:wards?)?)?)|(?P<rw>rewind|wind\s+back|back\s+up)(?:\s+(?:it|the\s+video))?)(?:\s+(?:by|about))?"
    rf"(?:\s+(?P<n>{_N}|half\s+a|an?(?:\s+couple(?:\s+of)?)?)\s+(?P<unit>seconds?|secs?|minutes?|mins?|bit|little|little\s+bit))(?:\s+(?P<way2>ahead|forwards?|back(?:wards?)?))?", re.I
)
_BACK_ON = re.compile(rf"(?:(?P<back>rewind|wind\s+back)|fast\s?-?\s?forward)(?:\s+(?:it|the\s+video|this))?|(?:(?:go|skip|jump)\s+)?(?:(?P<back2>back)|ahead|forward)\s+(?P<n>{_N}|a\s+bit|a\s+little)", re.I)
_TO_MINUTE = re.compile(rf"(?:go|skip|jump)\s+to\s+(?:(?:the\s+)?(?P<n>{_N})[\s-]minutes?(?:\s+mark)?|minute\s+(?P<n2>{_N}))(?:\s+(?:in|into\s+(?:it|the\s+video)))?", re.I)
_AGAIN = re.compile(r"(?:play|watch|start)\s+(?:it|this|that|(?:the|this|that)\s+(?:video|song|one))\s+again|replay(?:\s+(?:it|this|that|(?:the|this|that)\s+(?:video|song|one)))?", re.I)
_RATE = re.compile(
    r"(?:(?:play|put|run|set|make)\s+(?:(?:it|this|the\s+video|the\s+speed)\s+)?)?(?:(?:at|on|to|back\s+to|in)\s+)?(?:(?P<half>half)|(?P<more>one\s+and\s+a\s+half|one\s+point\s+five|1[.,]5)|(?P<bit>one\s+point\s+two\s+five|1[.,]25)|(?P<two>double|twice\s+the|two\s+times|2\s*x|2(?=\s*(?:times|speed)))"
    r"|(?P<one>normal|regular|(?:its|the)\s+normal))(?:\s*(?:x|times))?(?P<speed>\s+(?:the\s+)?(?:normal\s+)?speed)?(?:\s+(?:please|again))*", re.I
)
_FROM_START = re.compile(
    r"(?:(?:play|start|watch)\s+(?:it|this|that|(?:the|this)\s+video)\s+)?(?:again\s+)?from\s+the\s+(?:very\s+)?(?:start|beginning|top)|(?:start|play)\s+(?:it|this|the\s+video)\s+(?:all\s+)?over(?:\s+again)?|restart\s+(?:it|(?:the|this)\s+video)"
    r"|(?:go|skip|jump|rewind)(?:\s+(?:it|back))*\s+to\s+the\s+(?:very\s+)?(?:start|beginning)(?:\s+of\s+(?:it|(?:the|this)\s+video))?", re.I
)
_TO_THE_END = re.compile(r"(?:go|skip|jump)\s+to\s+the\s+(?:very\s+)?end(?:\s+of\s+(?:it|(?:the|this)\s+video))?", re.I)
_SPEED = re.compile(
    r"(?:(?P<up>speed\s+(?:it|this|the\s+video)\s+up|speed\s+up(?:\s+(?:the|this)\s+video)?|(?:play|make|run|go)\s+(?:(?:it|this|the\s+video)\s+)?(?:a\s+(?:bit|little)\s+)?(?:faster|quicker)|faster)"
    r"|(?P<down>slow\s+(?:it|this|the\s+video)\s+down|slow\s+down(?:\s+(?:the|this)\s+video)?|(?:play|make|run|go)\s+(?:(?:it|this|the\s+video)\s+)?(?:a\s+(?:bit|little)\s+)?slower|slower))(?:\s+(?:a\s+(?:bit|little)|please|again))*", re.I
)
_SKIP_AD = re.compile(r"(?:skip|close|get\s+rid\s+of|get\s+past)\s+(?:the|this|that|these|those)\s+(?:ads?|adverts?|advertisements?|commercials?)|skip\s+ads?", re.I)
_SKIP_IT = re.compile(r"skip(?:\s+(?:it|that|this)(?:\s+(?:one|video|song|clip|movie))?|\s+the\s+video)?", re.I)
_NUMBER = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {"fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "a couple": 2}


_TO_A_TIME = re.compile(r"(?:go|skip|jump|move|fast\s?-?\s?forward|rewind)\s+(?:it\s+|back\s+|forward\s+|ahead\s+|on\s+)?to\s+(?:the\s+)?(?P<t>\S.*?)(?:\s+(?:mark|in|into\s+(?:it|the\s+video)))?", re.I)


def _a_time_in_it(said: str) -> int:
    """"Go to one minute thirty", "skip to 2:10" in seconds, else 0."""
    m = _TO_A_TIME.fullmatch(said)
    if m is None:
        return 0
    text = " ".join(restraint._digits(re.sub(r"(?i)\band\s+a\s+half\s+minutes?\b", "minutes 30", m["t"])).lower().split())
    if t := re.fullmatch(r"(\d{1,2}):(\d\d)", text):
        return 60 * int(t[1]) + int(t[2])
    if t := re.fullmatch(r"(\d{1,2}) minutes?,? (?:and )?(\d{1,2})(?: seconds?)?", text):
        return 60 * int(t[1]) + int(t[2])
    if t := re.fullmatch(r"(\d{1,2}) minutes?", text):
        return 60 * int(t[1])
    if t := re.fullmatch(r"(\d{1,3}) seconds?", text):
        return int(t[1])
    return 0


def _player(said: str, s: Screen) -> str:
    """The keys of the YouTube player. Not while something is being typed."""
    if not s.in_browser or re.search(r"\byoutube\b", s.title, re.I) is None:
        return ""
    if _SKIP_AD.fullmatch(said):
        row = next((r for r in s.rows if r[0] == "button" and re.fullmatch(r"skip(?: ads?)?", plain(r[1]))), None)
        return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("Skipped it.") if row else ""
    if _SKIP_IT.fullmatch(said):
        row = next((r for r in s.rows if r[0] in ("button", "link") and re.match(r"next(?: \(?shift\b|$)", plain(r[1]))), None)
        return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("The next one.") if row else ""
    if s.typing in ("field", "combobox") or not any(r[0] == "button" and re.match(r"(?:full ?screen|exit full ?screen|theater mode|play|pause)\b", plain(r[1])) for r in s.rows):
        return ""
    def seconds(n: int, back: bool = False) -> list[str]:
        return [("j" if back else "l")] * (n // 10) + [("left" if back else "right")] * ((n % 10 + 2) // 5)

    buttons = " | ".join(plain(r[1]) for r in s.rows if r[0] == "button")
    paused = [] if re.search(r"(?:^|\| )(?:pause|replay)\b", buttons) or not re.search(r"(?:^|\| )play\b(?! all)", buttons) else ["k"]
    if _AGAIN.fullmatch(said):
        return "".join(f"press {k}\n" for k in ["0", *paused]) + _done("From the start.")
    if (at := _a_time_in_it(said)) and 0 < at <= 1200:
        minutes, over = divmod(at, 60)
        return "".join(f"press {k}\n" for k in ["0", *seconds(at)]) + _done(f"At {minutes}:{over:02}." if over else f"At {minutes} minutes.")
    if m := _TO_MINUTE.fullmatch(said):
        n = (m["n"] or m["n2"]).lower()
        n = int(n) if n.isdigit() else _NUMBER.get(n, 0)
        return "".join(f"press {k}\n" for k in ["0", *seconds(60 * n)]) + _done(f"At {n} minutes.") if 0 < n <= 20 else ""
    if m := _BACK_ON.fullmatch(said):
        back, n = bool(m["back"] or m["back2"]), (m["n"] or "a bit").lower()
        n = 10 if n.startswith("a ") else int(n) if n.isdigit() else _NUMBER.get(n, 0)
        keys = seconds(n, back) if 0 < n <= 120 else []
        return "".join(f"press {k}\n" for k in keys) + _done("Went back." if back else "Went forward.") if keys else ""
    if (m := _RATE.fullmatch(said)) and (m["speed"] or not m["one"] and re.match(r"(?:play|run|set|put)\b", said, re.I)):
        # All the way up (twice the speed) and a quarter down at a time.
        down = 0 if m["two"] else 2 if m["more"] else 3 if m["bit"] else 6 if m["half"] else 4
        return "press shift+.\n" * 8 + "press shift+,\n" * down + _done("Normal speed." if m["one"] else "That speed.")
    if m := _SECONDS.fullmatch(said):
        back = bool(m["rw"]) or (m["way"] or m["way2"] or "").lower().startswith("back")
        unit, n = m["unit"].lower(), " ".join(m["n"].lower().split())
        if unit.startswith(("bit", "little")):
            n = 10
        elif n.startswith("half"):
            n = 30 if unit.startswith("min") else 0
        else:
            n = 1 if n in ("a", "an") else 2 if "couple" in n else int(n) if n.isdigit() else _NUMBER.get(n, 0)
            n *= 60 if unit.startswith("min") else 1
        if not 0 < n <= 900:
            return ""
        keys = seconds(n, back)
        return "".join(f"press {k}\n" for k in keys) + _done("Went back." if back else "Went forward.") if keys else ""
    if _FROM_START.fullmatch(said):
        return "".join(f"press {k}\n" for k in ["0", *(paused if re.match(r"(?:play|start|watch)", said, re.I) else [])]) + _done("From the start.")
    if _TO_THE_END.fullmatch(said):
        return "press end\n" + _done("At the end.")
    if m := _SPEED.fullmatch(said):
        return ("press shift+.\n" if m["up"] else "press shift+,\n") + _done("Faster." if m["up"] else "Slower.")
    return ""


_COPY_LINK = re.compile(r"copy\s+(?:me\s+)?(?:the|this)\s+(?:page\s+)?(?:link|address|url|web\s?address)(?:\s+(?:to|of|for|from)\s+(?:this|the)\s+(?:page|video|article|site|website))?(?:\s+(?:up\s+)?(?:at|from|along)\s+the\s+top)?", re.I)
_BOOKMARK = re.compile(r"bookmark\s+(?:it|this|that|(?:this|the)\s+(?:page|site|website|tab|video|article))|(?:add|save)\s+(?:it|this|(?:this|the)\s+page)\s+to\s+(?:my\s+)?(?:bookmarks|favou?rites)", re.I)


_KEEP_SHOPPING = re.compile(r"(?:(?:keep|continue|carry\s+on|go\s+on)\s+(?:with\s+)?(?:the\s+|my\s+)?shopping|(?:go\s+|get\s+|take\s+me\s+)?back\s+to\s+(?:the\s+|my\s+)?(?:shop|shopping|store)|(?:let\s+me\s+)?(?:look\s+around|shop)\s+some\s+more)", re.I)
_LINK_TO = re.compile(r"(?:copy|get|grab)\s+(?:me\s+)?(?:the\s+|that\s+)?(?:link|url|web\s?address|address)\s+(?:to|of|for)\s+(?:the\s+|that\s+)?(?P<what>(?!(?:this|that|the|it)\b)\S.*?)(?:\s+(?:page|article|link|one|site|video|story))?", re.I)


_EVENT_PAGE = "calendar.google.com/calendar/render"


def _calendar(said: str, s: Screen) -> str:
    """"Put soccer practice on my calendar for tomorrow at five": Google's own
    page for a new entry, filled in, and its Save button."""
    now = datetime.now()
    entry = when.event(said, now)
    if entry is None or not entry.title:
        return ""
    if not any(_EVENT_PAGE in line for line in s.ran):
        if not s.in_browser:
            return "" if any(line.startswith("type ") for line in s.ran) else _browser_first(s)
        return f"press ctrl+t\ntype {quote(entry.address())}\npress return\nlook"
    if re.search(r"\bsign in\b|google accounts", s.title, re.I):
        return f"say {quote('Google wants you to sign in first. Say it again after that.')}\n" + _done("It is not in the calendar yet.")
    row = next((r for r in s.rows if r[0] == "button" and plain(r[1]) == "save"), None) if re.search(r"calendar", s.title, re.I) else None
    return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done(f"In your calendar: {entry.in_words(now)}.") if row else WAIT


_NEW_NOTE = re.compile(r"(?:open|make|start|create|begin|get)(?:\s+(?:me|up))?\s+(?:a|another)\s+(?:(?:new|blank|empty|fresh|clean)\s+)+(?:note|notepad(?:\s+(?:page|tab|file|note))?)(?:\s+(?:in|on)\s+notepad)?", re.I)


def _new_note(said: str, s: Screen) -> str:
    """One more note, beside those that are open."""
    if _NEW_NOTE.fullmatch(said) is None or s.app != "notepad":
        return ""
    return "press ctrl+n\n" + _done("Here is a new note.")


_BRIGHT = re.compile(
    r"(?:make|turn|set|get)\s+(?:the|my|this)\s+(?:screen|monitor|display|picture)\s+(?:(?:an?\s+(?:little|bit|touch|tad|lot)(?:\s+bit)?|much|slightly|less|more)\s+)?(?P<a>dimmer|darker|brighter|lighter|bright)"
    r"|(?P<b>dim|brighten)(?:\s+up)?\s+(?:the|my|this)\s+(?:screen|monitor|display)(?:\s+an?\s+(?:little|bit|touch|tad)(?:\s+bit)?)?"
    r"|(?:turn|bring|put|lower|raise|reduce|increase|decrease)\s+(?:(?P<c>up|down)\s+)?(?:the\s+|my\s+)?(?:screen\s+)?brightness(?:\s+(?:of\s+(?:the|my)\s+(?:screen|monitor)))?(?:\s+(?P<d>up|down))?(?:\s+an?\s+(?:little|bit|touch|tad)(?:\s+bit)?)?", re.I
)


def _brightness(said: str, s: Screen) -> str:
    """The slider in Windows' quick settings. Many monitors have none: only
    the buttons on the monitor change those."""
    m = _BRIGHT.fullmatch(said)
    if m is None:
        return ""
    if not s.ran:
        return "press win+a\nwait 700\nlook"
    slider = next((r for r in s.rows if r[0] == "slider" and "brightness" in plain(r[1])), None)
    if slider is None:
        return f"press esc\nsay {quote('Windows cannot change the brightness of this screen. The buttons on the monitor can. I can turn on dark mode or night light, if that helps.')}\n" + _done("Nothing was changed.")
    up = re.search(r"\b(?:bright(?:er|en)?|lighter|up|raise|increase)\b", re.sub(r"(?i)\bbrightness\b", "", said), re.I) is not None
    return "\n".join([f'click {slider[2]} {slider[3]} "{slider[1]}"', *[f"press {'right' if up else 'left'}"] * 10, "press esc", _done("It is brighter now." if up else "It is dimmer now.")])


_DIRECTIONS = re.compile(
    r"(?:(?:i\s+(?:need|want)|give\s+me|get(?:\s+me)?|show(?:\s+me)?|find(?:\s+me)?|look\s+up|can\s+i\s+(?:get|have))\s+)?(?:the\s+|some\s+)?(?:driving\s+|walking\s+)?directions\s+(?:from\s+(?P<from>\S.*?)\s+)?to\s+(?P<to>\S.*?)(?:\s+from\s+(?P<from2>\S.*?))?(?:\s+(?:on|in)\s+(?:google\s+)?maps)?(?:\s+please)?", re.I
)


def _directions(said: str, s: Screen) -> str:
    """The way there, on the map."""
    m = _DIRECTIONS.fullmatch(said)
    if m is None:
        return ""
    start = m["from"] or m["from2"] or ""
    start = "" if re.fullmatch(r"(?i)(?:here|home|my\s+(?:house|home|place)|where\s+i\s+am)", start) else start
    where = "google.com/maps/dir/" + "/".join(re.sub(r"\s+", "+", re.sub(r"[^\w\s,.'&-]", "", p).strip()) for p in (start, m["to"]))
    if s.typed(where):
        return ""
    return _search(f"search google for {m['to']}", s).replace(f"type {quote(m['to'])}", f"type {quote(where)}").replace(f"Searched for {m['to']}", f"The way to {m['to']}")


_NEW_DOC = re.compile(r"(?:start|create|make|open|begin)\s+(?:me\s+)?(?:a|another)\s+(?:new\s+|blank\s+|empty\s+)*(?P<g>google\s+)?(?P<k>docs?|document|sheets?|spreadsheet|slides?|presentation|slide\s?show)", re.I)


def _new_document(said: str, s: Screen) -> str:
    """A new Google document has an address of its own."""
    m = _NEW_DOC.fullmatch(said)
    at = re.search(r"\bGoogle (?:Docs|Sheets|Slides|Drive)\b", s.title) or re.match(r"(?:docs|sheets|slides|drive)\.google\.com", s.went)
    if m is None or not (m["g"] or at) or not s.in_browser or s.ran:
        return ""
    kind = {"d": "docs", "s": "sheets", "p": "slides"}["p" if re.match(r"(?i)slide|pres", m["k"]) else m["k"][0].lower()]
    return "\n".join([*_enter(f"{kind}.new"), _done("It is a new one.")])


_FROM_RESULTS = re.compile(r"open the (?P<w>.+) site from the results", re.I)


def _from_results(said: str, s: Screen) -> str:
    """The result whose address has the name in it: no address is made up."""
    m = _FROM_RESULTS.fullmatch(said)
    if m is None or not s.in_browser:
        return ""
    name = re.sub(r"[^a-z0-9]", "", m["w"].lower())
    links = [r for r in s.rows if r[0] == "link" and r[3] > 120]
    found = [r for r in links if re.search(rf"(?:https?://|\b)(?:www\.)?{re.escape(name)}\.[a-z]{{2,}}", r[1], re.I)]
    if found:
        top = min(found, key=lambda r: r[3])
        return f'click {top[2]} {top[3]} "{restraint.short(top[1])}"\n' + _done(f"Opened {m['w']}.")
    if re.search(r"\bGoogle Search\b", s.title) or len(links) > 2:
        return _done(f"These are the results for {m['w']}.")
    return WAIT


def _keep_shopping(said: str, s: Screen) -> str:
    if not s.in_browser or _KEEP_SHOPPING.fullmatch(said) is None or not re.search(r"\b(?:cart|basket|bag|trolley|checkout)\b", s.title, re.I):
        return ""
    row = next((r for r in s.rows if r[0] in ("button", "link") and re.match(r"(?:continue|keep|back to|return to)\s+(?:the\s+)?(?:shopping|shop|store)\b", plain(r[1]))), None)
    return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("Back in the shop.") if row else "press alt+left\n" + _done("Back in the shop.")


_CHECKOUT = re.compile(r"(?:go|proceed)\s+to\s+(?:the\s+)?check\s?out", re.I)


_BROWSER_NAME = re.compile(r"\s+[-\u2013\u2014]\s+(?:Google Chrome|Microsoft\S* Edge|Mozilla Firefox)$")
_HOME_PAGE = re.compile(r"(?:(?:go|take\s+me|get\s+me|back)\s+)+(?:to\s+)?(?:the\s+|its\s+)?(?:[\w-]+(?:'s)?\s+)?(?:home|main|front|start)\s?page(?:\s+of\s+(?:the|this)\s+(?:shop|site|website|web\s+site|store|place))?(?:\s+(?:please|again))*", re.I)


_SHOP_ON = re.compile(r"(?:(?:carry|keep|go)\s+on|keep|continue)\s+(?:with\s+(?:the|my)\s+)?shopping", re.I)


def _shop_on(said: str, s: Screen) -> str:
    """"Carry on shopping" is a link on many a cart."""
    if s.ran or not s.in_browser or _SHOP_ON.match(said) is None:
        return ""
    there = [r for r in s.rows if r[0] in ("link", "button") and re.match(r"(?:continue|keep|carry on) shopping\b|back to (?:the )?(?:shop|store)\b", plain(r[1]))]
    return f'click {there[0][2]} {there[0][3]} "{there[0][1]}"\n' + _done("Back in the shop.") if there else "press alt+left\n" + _done("Went back.")


def _home_page(said: str, s: Screen) -> str:
    """The link every site has at the top: its own name, or "Home"."""
    if s.ran or not s.in_browser or _HOME_PAGE.fullmatch(said) is None:
        return ""
    site = plain(re.split(r"\s+[-|\u2013\u2014]\s+", _BROWSER_NAME.sub("", s.title))[-1])
    if m := re.search(r"\b([\w-]+)(?:'s)?\s+(?:home|main|front|start)\s?page", said, re.I):
        if m[1].lower() not in ("the", "its", "to", "a", "shop", "shop's", "site", "store", "website", site.split()[0] if site else ""):
            return ""  # another site's
    names = {"home", "homepage", "home page", *((site, f"{site} home", f"{site} homepage", f"{site} home page") if site else ())}
    rows = sorted((r for r in s.rows if r[0] in ("button", "link") and plain(r[1]) in names), key=lambda r: (r[3], r[2]))
    return f'click {rows[0][2]} {rows[0][3]} "{rows[0][1]}"\n' + _done("This is the front page.") if rows else ""


def _checkout(said: str, s: Screen) -> str:
    """As far as the checkout, by way of the cart. Never on to Buy."""
    if not s.in_browser or _CHECKOUT.fullmatch(said) is None:
        return ""
    if row := next((r for r in s.rows if r[0] in ("button", "link") and re.fullmatch(r"(?:(?:go|proceed|continue) to )?(?:the )?(?:secure )?check ?out(?: now)?", plain(r[1]))), None):
        return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("This is the checkout. Nothing has been paid.")
    cart = next((r for r in s.rows if r[0] in ("button", "link") and re.fullmatch(r"(?:(?:my|your|go to|view|the|shopping|open) )*(?:cart|basket|bag|trolley)(?: \W?\d+\W?)?(?: items?)?|\d+ items? in (?:the |your )?(?:cart|basket)", plain(r[1]))), None)
    return f'click {cart[2]} {cart[3]} "{cart[1]}"\nlook' if cart and not s.ran else ""


_BUY = re.compile(r"(?:buy|order|purchase)\s+(?:it|this|that|one|this\s+one|that\s+one|the\s+one\s+here)(?:\s+(?:now|right\s+now|please|for\s+me))*", re.I)
_KEEP_FOR_LATER = re.compile(r"(?:save|keep)\s+(?:it|this|that|this\s+one|that\s+one|this\s+video)(?:\s+for\s+(?:later|another\s+(?:day|time)))?", re.I)


def _buy_or_keep(said: str, s: Screen) -> str:
    """"Buy it" is the one button for that (the question comes before the
    press); "save this for later" in a shop is its list, not a bookmark."""
    if not s.in_browser or s.ran or re.search(r"\byoutube\b", s.title, re.I):
        return ""
    if _BUY.fullmatch(said):
        fits = [r for r in s.rows if r[0] in ("button", "link") and re.fullmatch(r"buy(?: it)?(?: now)?|order now|purchase(?: now)?", plain(r[1]))]
        return f'click {fits[0][2]} {fits[0][3]} "{fits[0][1]}"\n' + _done("Pressed it.") if len(fits) == 1 else ""
    if _KEEP_FOR_LATER.fullmatch(said):
        fits = [r for r in s.rows if r[0] in ("button", "link") and re.match(r"(?:add|save) to (?:my |your |the )?(?:wish ?)?(?:list|favou?rites)\b|save for later\b|add to favou?rites\b", plain(r[1]))]
        return f'click {fits[0][2]} {fits[0][3]} "{restraint.short(fits[0][1])}"\n' + _done("Saved for later.") if len(fits) == 1 else ""
    return ""


def _link_to(said: str, s: Screen) -> str:
    """The link of something on the page, without going there."""
    m = _LINK_TO.fullmatch(said)
    if m is None or not s.in_browser:
        return ""
    if s.ran:
        item = next((r for r in s.rows if re.match(r"copy link(?: address)?$|copy link location$", plain(r[1]))), None)
        return f'click {item[2]} {item[3]} "{item[1]}"\n' + _done(f"Copied the link to {m['what']}.") if item else WAIT
    want = restraint.words(m["what"])
    fits = [r for r in s.rows if r[0] in ("link", "picture link") and r[3] > 60 and want and want <= restraint.words(r[1])]
    exact = [r for r in fits if plain(r[1]) == plain(m["what"])] or fits
    return f"click {exact[0][2]} {exact[0][3]} right\nlook" if len({plain(r[1]) for r in exact}) == 1 else ""


_COPY_A_PART = re.compile(r"copy\s+(?:only\s+|just\s+)?(?:the|this|that)\s+(?:(?:first|second|third|last|top)\s+)?(?:sentence|paragraph|line|word|bit|part|section|quote)s?(?:\s+(?:of|on|from|about)\s+\S.*)?", re.I)
_COPY_TITLE = re.compile(r"copy\s+(?:only\s+|just\s+)?the\s+(?:title|heading|headline|name)(?:\s+of\s+(?:this|the)\s+(?:page|article|video|story))?", re.I)


def _this_page(said: str, s: Screen) -> str:
    if s.in_browser and not s.mail and _COPY_A_PART.fullmatch(said) and not s.ran and s.typing != "field":
        return f"say {quote('I can copy the link of this page, all of it, or what you have selected. That part I can put in a note for you.')}\n" + _done("Nothing was copied.")
    if s.in_browser and _COPY_TITLE.fullmatch(said) and not s.ran:
        return f"say {quote('I can copy the link of this page, all of it, or what you have selected, but not only its title.')}\n" + _done("Nothing was copied.")
    if found := _keep_shopping(said, s) or _link_to(said, s):
        return found
    if not s.in_browser:
        return ""
    if _COPY_LINK.fullmatch(said):
        return "press ctrl+l\npress ctrl+c\npress escape\n" + _done("Copied the link.")
    if _BOOKMARK.fullmatch(said):
        return "press ctrl+d\npress return\n" + _done("Bookmarked.")
    return ""


def _settings_page(said: str, s: Screen) -> str:
    m = _SETTINGS_PAGE.fullmatch(said)
    if m is None or s.ran:
        return ""
    return f"press win\ntype {quote(' '.join(m['what'].lower().replace('-', '').split()) + ' settings')}\npress return\n" + _done(f"Opened {m['what']} settings.")


_SMALL_AGAIN = re.compile(r"(?:.{0,30}\bbig\s+enough\s*[,.;]\s+)?(?:put\s+it\s+|go\s+)?back\s+to\s+(?:how|the\s+way|what)\s+it\s+was(?:\s+before)?|(?:the\s+)?(?:normal|usual|small)\s+size|(?:shrink|make|put|get)\s+(?:it|this|that|the\s+video)(?:\s+(?:back|small(?:er)?|normal(?:\s+size)?|down|again|to|the\s+way\s+it\s+was))+|(?:back\s+to\s+)?(?:small|normal)(?:\s+size)?\s+again", re.I)


def _full_screen(said: str, s: Screen) -> str:
    out = _UNFULL.fullmatch(said) is not None or _SMALL_AGAIN.fullmatch(said) is not None and any(r[0] == "button" and re.match(r"exit full ?screen", plain(r[1])) for r in s.rows)
    if not out and _FULL.fullmatch(said) is None:
        return ""
    wanted = "exit full screen" if out else "full screen"
    row = next((r for r in s.rows if r[0] == "button" and plain(r[1]).replace("fullscreen", "full screen").startswith(wanted)), None)
    if row is not None:
        return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("Full screen." if not out else "Left full screen.")
    if not out and s.app and s.app.lower() not in restraint.BROWSERS and s.app.lower() != "explorer" and not s.ran and len(s.rows) > 3 and not any(plain(r[1]).startswith(("full", "enter full")) for r in s.rows):
        return "press win+up\n" + _done("It is as big as it goes.")  # Calculator has no full screen
    return "press escape\n" + _done("Left full screen.") if out else ""


_SWITCH = re.compile(
    r"(?:turn|switch|put)\s+(?:back\s+)?(?P<a>on|off)\s+(?P<what>.+)|(?:turn|switch|put)\s+(?P<what2>.+?)\s+(?:back\s+)?(?P<b>on|off)|(?P<c>enable|disable)\s+(?P<what3>.+)"
    r"|(?:the\s+)?(?P<what4>wi-?\s?fi|bluetooth|dark\s+mode|night\s+light|airplane\s+mode|captions|subtitles|autoplay)\s+(?:back\s+)?(?P<d>on|off)",
    re.I,
)
_ALSO_CALLED = {"wifi": "wi fi", "subtitles": "captions", "subtitle": "captions", "caption": "captions", "closed captions": "captions",
                "cc": "captions", "dark theme": "dark mode", "auto play": "autoplay"}  # fmt: skip
# What Windows itself switches, and the words for its page in the Start menu.
_IN_WINDOWS = {"wi fi": "wifi settings", "bluetooth": "bluetooth settings", "dark mode": "dark mode settings",
               "night light": "night light settings", "airplane mode": "airplane mode settings"}  # fmt: skip


def attention_too_dark(said: str) -> bool:
    from ..audio import attention

    return attention.TOO_DARK.fullmatch(said) is not None


_ALL_OF = r"(?:(?:all|both)(?:\s+(?:two|three|four|five|six))?(?:\s+of)?\s+(?:these|those|them|the\s+switches|this)|all\s+(?:two|three|four|five|six)(?:\s+switches)?|everything(?:\s+(?:here|on\s+(?:here|this\s+page)))?|(?:these|them)\s+all|both|every\s+(?:switch|one\s+of\s+(?:these|them)))"
_ALL_SWITCHES = re.compile(rf"(?:turn|switch|put)\s+(?:(?P<a>on|off)\s+{_ALL_OF}|{_ALL_OF}\s+(?P<b>on|off))(?:\s+please)?", re.I)


def _all_switches(said: str, s: Screen) -> str:
    """"Turn all three of these on": one that is on already is left alone."""
    m = _ALL_SWITCHES.fullmatch(said)
    rows = [r for r in s.rows if r[0] == "switch"]
    if m is None or s.in_browser or not 0 < len(rows) < 9 or any((r[2], r[3]) not in s.on for r in rows):
        return ""
    want = (m["a"] or m["b"]).lower() == "on"
    turn = [f'click {x} {y} "{restraint.short(name)}"' for _, name, x, y in rows if s.on[(x, y)] != want]
    return "\n".join([*turn, _done(f"They are all {m['a'] or m['b']}." if len(rows) > 2 else f"Both are {m['a'] or m['b']}.")])


_IT_ON_OFF = re.compile(r"(?:turn|switch|put)\s+(?:(?:it|this|that)\s+(?:back\s+)?(?P<a>on|off)|(?:back\s+)?(?P<b>on|off)\s+(?:it|this|that))(?:\s+(?:again|please|now))*", re.I)


def _it_on_off(said: str, s: Screen) -> str:
    """"Turn it off" among several switches: the one just spoken of. The
    model had taken the first one, and that was the wifi."""
    m = _IT_ON_OFF.fullmatch(said)
    rows = [r for r in s.rows if r[0] == "switch"]
    if m is None or s.in_browser or not rows or s.ran:
        return ""
    way, near = (m["a"] or m["b"]).lower(), re.sub(r"[\W_]", "", f"{s.did} {s.before}".lower())
    fits = [r for r in rows if re.sub(r"[\W_]", "", r[1].lower()) in near] if near else []
    if len(fits) != 1 and len(rows) != 1:
        return f"say {quote(f'Turn what {way}? Say its name.')}\n" + _done("Nothing was changed.")
    _, name, x, y = (fits if len(fits) == 1 else rows)[0]
    if s.on.get((x, y)) is (way == "on"):
        return _done(f"{name} is {way} already.")
    return f'click {x} {y} "{restraint.short(name)}"\n' + _done(f"{name} is {way}.")


def _toggle(said: str, s: Screen) -> str:
    """"Turn on the captions": a switch whose state the client can tell is
    pressed only when it is not that way already."""
    if it := _it_on_off(said, s):
        return it
    if all_ := _all_switches(said, s):
        return all_
    if attention_too_dark(said):
        said = "turn off dark mode"
    m = _SWITCH.fullmatch(said)
    if m is None:
        return ""
    want = (m["a"] or m["b"] or m["d"] or ("on" if m["c"].lower() == "enable" else "off")).lower() == "on"
    spoken, name = _named(m["what"] or m["what2"] or m["what3"] or m["what4"])
    name = _ALSO_CALLED.get(name, plain(name))
    now = _done(f"{spoken[:1].upper() + spoken[1:]} is {'on' if want else 'off'}.")
    fits = [r for r in s.rows if r[0] in restraint._PRESSABLE and re.search(rf"\b{re.escape(name)}\b", plain(r[1]))]
    if want and len(fits) == 1 and re.search(r"\bun?available\b", plain(fits[0][1])):
        return _done(f"There are no {spoken} here.")
    known = [r for r in fits if (r[2], r[3]) in s.on and "unavailable" not in plain(r[1])]
    if len(known) == 1:
        role, label, x, y = known[0]
        return now if s.on[(x, y)] == want else f'click {x} {y} "{label}"\n' + now
    if not fits and name in _IN_WINDOWS and not s.ran:
        return "\n".join(["press win", f"type {quote(_IN_WINDOWS[name])}", "press return", "look"])
    return ""


_THUMB_OFF = re.compile(r"(?:take\s+the\s+)?(?P<w>like|dislike|thumbs?\s+(?:up|down))\s+off|un(?P<w2>like|dislike)(?:\s+(?:it|this|that|(?:this|the)\s+video))?", re.I)


def _thumb_off(said: str, s: Screen) -> str:
    """A thumb is taken off again by pressing the same one, never the other,
    and only when it is on."""
    m = _THUMB_OFF.fullmatch(said)
    if m is None or not s.in_browser:
        return ""
    down = re.search(r"down|dis", m["w"] or m["w2"], re.I) is not None
    rows = [r for r in s.rows if r[0] in restraint._PRESSABLE and re.match(r"dislike\b" if down else r"(?:un)?like\b(?! to\b)", plain(r[1]))]
    if len(rows) != 1 or (rows[0][2], rows[0][3]) not in s.on:
        return ""
    _, name, x, y = rows[0]
    return f'click {x} {y} "{restraint.short(name)}"\n' + _done("Taken off again.") if s.on[(x, y)] and not s.ran else _done("That thumb is off.")


_LESS = re.compile(
    r"(?:show|see)(?:\s+me)?\s+less(?:\s+of\s+(?:it|this|that|the\s+description))?|(?:hide|collapse|close|fold(?:\s+up)?|shorten|shrink)\s+(?:the|that|this)\s+(?:full\s+|long\s+|whole\s+)?description"
    r"|make\s+(?:the|that|this)\s+description\s+(?:short|small)(?:er)?(?:\s+again)?", re.I
)


_IS_ON = re.compile(r"(?:(?:tell\s+me|check|see)\s+(?:if|whether)\s+)?(?:is|are)?\s*(?:(?:the|my)\s+)?(?P<what>\S.*?)\s+(?:(?:is|are)\s+)?(?:(?:even|still|already|actually|really|currently)\s+)*(?:(?:switched|turned)\s+)?(?P<way>on|off)(?:\s+or\s+(?:on|off|not))?", re.I)


def _is_on(said: str, s: Screen) -> str:
    """"Is the wifi even switched on?", with its switch on the screen."""
    last = re.split(r"(?<=[.!?])\s+", said.strip())[-1]
    m = _IS_ON.fullmatch(bare(last).rstrip(" .!?"))
    if m is None or not restraint.asks(last) and not last.lower().startswith(("tell", "check", "see")):
        return ""
    name = _ALSO_CALLED.get(m["what"].lower(), plain(m["what"]))
    known = [r for r in s.rows if (r[2], r[3]) in s.on and re.search(rf"\b{re.escape(name)}\b", plain(r[1]))]
    if len(known) != 1:
        return ""
    on = s.on[known[0][2:]]
    says = f"{'Yes' if on == (m['way'].lower() == 'on') else 'No'}, the {m['what']} is {'on' if on else 'off'}."
    return f"answer {quote(says)}\n" + _done("Answered.")


def _more(said: str, s: Screen) -> str:
    """"Show me the full description": the button for it is often just below
    what the window shows."""
    if s.in_browser and _LESS.fullmatch(said):
        if row := next((r for r in s.rows if r[0] in ("button", "link") and plain(r[1]) in ("show less", "less", "see less")), None):
            return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("Made it short.")
        return "" if sum(line.startswith("scroll") for line in s.ran) >= 2 else "scroll 500 500 0 300\nlook"
    if s.in_browser and sites.READ_IT_OUT.fullmatch(said):
        if s.ran or (row := restraint.direct("show more", s.rows)) is None:
            return ""  # all of it can be seen: the model reads it out
        return f'click {row[2]} {row[3]} "{row[1]}"\nlook'
    if not s.in_browser or restraint._MORE.fullmatch(said) is None:
        return ""
    if (row := restraint.direct(said, s.rows)) is not None:
        return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("Opened it.")
    if any(plain(r[1]) in ("show less", "less") for r in s.rows):
        return _done("It is open already.")
    return "" if sum(line.startswith("scroll") for line in s.ran) >= 2 else "scroll 500 500 0 300\nlook"


_CLEAR = re.compile(
    r"(?:delete|clear|erase|remove|wipe|scrap|rub\s+out|get\s+rid\s+of)\s+(?:everything|the\s+(?:whole\s+)?lot|it\s+all|all\s+(?:of\s+)?(?:it|that|this)|all(?:\s+(?:of\s+)?(?:the|this|my))?\s+(?:text|words|writing|notes?))"
    r"(?:\s+(?:in|from|on)\s+(?:notepad|here|this\s+(?:file|page|note|document)|the\s+(?:file|page|note|document)))?",
    re.I,
)
_REPLACE_ALL = re.compile(r"replace\s+(?:everything|it\s+all|all\s+(?:of\s+)?the\s+text)\s+with\s+(?:the\s+(?:words?|text)\s+)?(?P<what>(?!(?:an?|some|something|one|two|three|the)\b.*\b(?:about|of|in|that|which|poem|story|list|joke|version|summary)\b).+)", re.I | re.S)


_COPY_ALL = re.compile(r"(?P<verb>copy|cut)\s+(?:everything|it\s+all|all\s+of\s+(?:it|this|that)|all(?:\s+(?:of\s+)?the)?\s+text|the\s+whole\s+(?:thing|page|text|document))", re.I)
_LAST = re.compile(r"(?:delete|remove|erase|backspace|take\s+out|get\s+rid\s+of)\s+(?:the|that|my)\s+last\s+(?P<what>word|line|sentence|letter|character)", re.I)
_AT_THE_END = re.compile(
    r"(?:write|type|put|add|insert|stick)\s+(?P<a>.+?)\s+(?:at|to|on|in)\s+the\s+(?P<x>(?:very\s+)?(?:end|bottom|top|beginning|start))(?:\s+of\s+(?:it|this|that|(?:the|this|my)\s+\w+))?"
    r"|(?:at|on)\s+the\s+(?P<y>(?:very\s+)?(?:end|bottom|top|beginning|start))(?:\s+of\s+(?:it|this|that|(?:the|this|my)\s+\w+))?\s*,?\s+(?:write|type|put|add|insert)\s+(?P<b>.+)",
    re.I | re.S,
)
# "New line", "next paragraph", "skip a line".
_BREAK = re.compile(
    r"(?:(?:start|make|add|insert|put|give\s+me|begin|do)\s+)?(?:(?:go|move|jump)\s+(?:down\s+)?(?:to|on\s+to|onto)\s+)?(?:an?\s+|the\s+)?(?:new|next)\s+(?:line|paragraph)(?:\s+(?:here|there))?"
    r"|(?:(?:add|insert|put)\s+)?(?:an?\s+)?line\s+break|(?:skip|leave|add)\s+(?:a|one)(?:\s+(?:blank|empty))?\s+line|(?:insert|put(?:\s+in)?|type)\s+(?:a|an|one)\s+(?:blank|empty)\s+line|go\s+down\s+(?:a|one)\s+line|two\s+new\s+lines", re.I
)
_TWO_LINES = re.compile(r"paragraph|skip|blank|empty|two", re.I)
_NEXT_LINE = re.compile(
    r"(?:on|in)\s+(?:the|a)\s+(?:next|new)\s+line(?:\s+(?:underneath|below|under\s+(?:it|that|this)))?\s*,?\s+(?:write|type|put|add|say)\s+(?P<a>.+)"
    r"|(?:write|type|put|add)\s+(?P<b>.+?)(?<!\beach)\s+(?:(?:at|to)\s+the\s+(?:very\s+)?(?:end|bottom)\s*,?\s+)?(?:on|in)\s+(?:the\s+next|an?\s+new|its\s+own|the\s+last|an?\s+separate)\s+line(?:\s+(?:at|down\s+at)\s+the\s+(?:very\s+)?(?:end|bottom))?",
    re.I | re.S,
)


_WHICH = r"(?P<the>(?:the|my)\s+)?(?:(?P<which>first|last|second|every|all(?:\s+(?:of\s+)?the)?)\s+)?"
_THE_WORD = r"(?P<word>(?:words?|names?|part|bit|phrase|sentence)\s+(?:that\s+says\s+|called\s+|(?P<about>about\s+))?)?"
_CHANGE_WORD = re.compile(
    rf"(?!sw\w+\s.*\sto\s)(?:change|replace|swap|switch|correct|fix)\s+(?:it\s+from\s+)?{_WHICH}{_THE_WORD}(?P<old>.+?)\s+(?:to|with|for|into|by)\s+(?:the\s+words?\s+)?(?P<new>.+)", re.I | re.S
)
_SHOULD_SAY = re.compile(r"(?:(?:it|that|this)\s+(?:should|is\s+supposed\s+to|was\s+supposed\s+to)\s+(?:say|be)|make\s+(?:it|that|this)(?:\s+say)?|write|put)\s+(?P<new>.+?)\s*,?\s+(?:instead\s+of|not|and\s+not|rather\s+than)\s+(?P<old>.+)", re.I | re.S)
_DELETE_WORD = re.compile(rf"(?:delete|remove|erase|take\s+out|get\s+rid\s+of|cross\s+out|rub\s+out|strike\s+out|scrub)\s+{_WHICH}{_THE_WORD}(?P<old>.+?)", re.I | re.S)
# "Take Anna off the list": her line, or her name where all stand in one line.
_OFF_LIST = re.compile(
    rf"(?:delete|remove|erase|take|cross|strike|scratch|get\s+rid\s+of)\s+(?:out\s+)?(?:the\s+(?=(?:words?|names?)\b))?{_THE_WORD}(?P<old>\S.*?)\s+(?:off(?:\s+of)?|from|out\s+of)\s+(?:the|my|this|that|our)\s+(?:\w+\s+)?list", re.I
)
# "It's a Thursday now, not Wednesday": said of what is written.
_NOW_NOT = re.compile(
    r"\b(?:it's|it\s+(?:is|was)|that's|that\s+(?:is|was)|it\s+should\s+be|should\s+be|it's\s+(?:actually|really))\s+(?:an?\s+|on\s+|at\s+|in\s+)?(?P<new>(?!not\b)[\w:.']+(?:\s(?!now\b)[\w:.']+)?)(?:\s+now)?\s*,?\s+(?:and\s+)?not\s+"
    r"(?:an?\s+|on\s+|at\s+|in\s+)?(?P<old>[\w:']+(?:\s[\w:']+)?)(?=\s*(?:[,.!]|$|\bany\s?more\b))", re.I
)
_DELETE_LINE = re.compile(
    r"(?:delete|remove|erase|take\s+out|get\s+rid\s+of|cross\s+out)\s+the\s+(?:(?P<old>(?!(?:last|first|second|third|next|previous|whole|top|bottom|blank|empty|subject|current)\b)\S.*?)\s+line"
    r"|line\s+(?:that\s+says|with|about|saying|that\s+has)\s+(?P<old2>\S.*))", re.I
)
_INSERT_WORD = re.compile(rf"(?:add|insert|put|write|type|stick)\s+(?:(?:in\s+)?the\s+words?\s+)?(?P<new>.+?)(?:\s+(?:straight|right|just|directly|immediately|in))?\s+(?P<side>before|after|under(?:neath)?|below|above)\s+{_WHICH}{_THE_WORD}(?P<old>.+)", re.I | re.S)
_CAPITAL = re.compile(rf"capitali[sz]e\s+{_WHICH}{_THE_WORD}(?P<old>.+)", re.I)
_PICK_WORD = re.compile(rf"(?P<do>select|highlight|double[\s-]*click(?:\s+on)?|bold|underline|italici[sz]e)\s+{_WHICH}(?P<word>(?:words?|phrase|sentence)\s+)(?P<old>.+)", re.I)
# Things a text has that are not words in it.
_NOT_A_WORD = re.compile(
    r"(?:it|this|that|these|those|them|everything|something|line|word|sentence|paragraph|page|selection|(?:the\s+)?(?:last|first|next|selected|whole)\b.*)"
    r"|(?:the\s+)?(?:\w+\s+)?(?:font|size|colou?r|text|title|name|background|spacing|margins?|zoom|language|view|heading|header|footer|slide|"
    r"picture|image|table|chart|column|row|cell|link|bullets?|style|theme|layout|spelling|grammar|mistakes?|typos?|volume|sound|brightness|quantity|amount|number|mode|speed|quality|tab|window|desktop)",
    re.I,
)


@dataclass
class WordEdit:
    """A change to words that are written already."""

    old: str
    new: str = ""  # "" for a word that is deleted or picked
    do: str = "change"  # change, delete, before, after, select, bold, underline, italic
    which: str = "last"  # first, second, last, all
    sure: bool = False  # "the word ...": nothing else can be meant
    the: bool = False  # "the picture": it can be a thing
    about: bool = False  # "the bit about dogs": of "cats and dogs" the "and" goes too
    maybe: bool = False  # said in passing: only when the old words are written there


# "It's not Tuesday, it's Friday."
_NOT_NOW = re.compile(
    r"(?:(?:no|wait|sorry|oops|oh|actually)[\s,.]+)*(?:it|that|this|(?:the|my)\s+[\w'-]+)(?:(?:'s|\s+is|\s+was)\s+not|\s+(?:isn't|wasn't|is\s+no\s+longer))\s+(?:(?:at|on|in|for|called|by)\s+)?"
    r"(?P<old>(?!(?:right|good|correct|true|working|that|what|it|here|there|this|how|fair|bad|very|too|so|the|a|an|my|your|loud|quiet|on|off)\b)[\w:'-]+(?:\s[\w:'-]+){0,2}?)[\s,.;]+(?:but\s+)?(?:it's|it\s+is|that's|it\s+was)\s+"
    r"(?:(?:at|on|in|for|called|by|now)\s+)?(?P<new>(?!(?:the|a|an|too|so|very|just|not)\b)[\w:'-]+(?:\s[\w:'-]+){0,2})", re.I
)


# "Select from dear to regards", "copy everything from cat to the end"
SELECT_FROM = re.compile(
    r"(?P<do>select|highlight|copy|cut)\s+(?:(?:everything|all(?:\s+(?:of\s+)?the)?(?:\s+(?:text|words))?|the\s+(?:text|words|bit|part))\s+)?from\s+(?:(?P<top>the\s+(?:very\s+)?(?:start|beginning|top))|(?:the\s+words?\s+)?(?P<a>(?!(?:here|this|there)\b)\S.*?))\s+"
    r"(?:(?:right\s+|all\s+the\s+way\s+)?(?:up|down)\s+)?(?:to|until|till|through\s+to)\s+(?:(?P<end>the\s+(?:very\s+)?(?:end|bottom))|(?:the\s+words?\s+)?(?P<b>\S.*?))(?:\s+of\s+(?:it|(?:the|this)\s+(?:text|note|page|document|file|letter)))?", re.I
)


def select_from(said: str):
    return SELECT_FROM.fullmatch(bare(said).strip().rstrip(".!"))


def select_lines(m: re.Match, first: list[dict], last: list[dict]) -> str:
    """The text between two words, by the mouse with Shift held."""
    after = [f for f in last if not first or (f["y1"], f["x1"]) >= (first[0]["y1"], first[0]["x1"])]
    if m["a"] and not first or m["b"] and not after:
        return ""
    out = [f"click {first[0]['x1']} {first[0]['y1']}"] if m["a"] else ["press ctrl+home"]
    out += ["hold shift", f"click {after[0]['x2']} {after[0]['y2']}", "release shift"] if m["b"] else ["press ctrl+shift+end"]
    key = {"copy": ["press ctrl+c"], "cut": ["press ctrl+x"]}.get(m["do"].lower(), [])
    return "\n".join([*out, *key, _done({"copy": "Copied it.", "cut": "Cut it."}.get(m["do"].lower(), "Selected it."))])


# "Put quotes around cat", "put the word dog in brackets"
_PAIRS = (
    (r"(?:double\s+)?(?:quotes|quotation\s+marks|speech\s+marks|inverted\s+commas)", '""'), (r"single\s+quotes", "''"), (r"(?:round\s+)?(?:brackets|parenthes[ei]s)", "()"),
    (r"square\s+brackets", "[]"), (r"(?:stars|asterisks)", "**"), (r"dashes", "--"), (r"underscores", "__"),
)  # fmt: skip
_AROUND = re.compile(
    r"(?:put|add|write|type|place)\s+(?P<a>[a-z]+(?:\s+[a-z]+)?)\s+(?:round|around)\s+(?:the\s+)?(?:words?\s+)?(?P<x>\S.*)|(?:put|wrap|place|enclose)\s+(?:the\s+)?(?:words?\s+)?(?P<y>\S.*?)\s+in(?:side)?\s+(?P<b>[a-z]+(?:\s+[a-z]+)?)", re.I
)
# "Put the cursor after cat", "click before the word dog": nothing is written there.
_CARET_AT = re.compile(
    r"(?:(?:put|place|move|set|get|bring|take)\s+(?:(?:the|my|your|a)\s+)?(?:cursor|caret|insertion\s+point|mouse|pointer|blinking\s+line)|click)\s+(?:to\s+)?(?:(?:right|just|straight|directly)\s+)?(?P<side>before|after|in\s+front\s+of|behind|on(?=\s+the\s+(?:first\s+|second\s+|last\s+)?words?\s))\s+"
    r"(?:the\s+)?(?:(?P<which>first|second|last)\s+)?(?P<word>words?\s+)?(?P<old>(?!(?:it|this|that|the|line|word|paragraph)$)\S.*)", re.I
)


def word_edit(task: str) -> WordEdit | None:
    """"Change cat to dog", "take out the word pears", "put very before
    happy", or None."""
    said = bare(task).strip().rstrip(".!")
    if not said or len(said) > 400 or _RECIPIENT.fullmatch(said) or _CLEAR.fullmatch(said):
        return None
    if (m := _AROUND.fullmatch(said)) and (pair := next((p for name, p in _PAIRS if re.fullmatch(name, m["a"] or m["b"], re.I)), None)):
        old = (m["x"] or m["y"]).strip(' "\'')
        return WordEdit(old, pair[0] + old + pair[1], "change", "last", True, True) if not _NOT_A_WORD.fullmatch(old) else None
    if m := _CARET_AT.fullmatch(said):
        return WordEdit(m["old"].strip(' "\''), "", "caret before" if m["side"].lower().startswith(("before", "in front")) else "caret after", (m["which"] or "last").lower(), bool(m["word"]), True)
    m = _SHOULD_SAY.fullmatch(said) or _CHANGE_WORD.fullmatch(said)
    do = "change"
    if m is None and (m := _INSERT_WORD.fullmatch(said)):
        do = {"underneath": "under", "below": "under"}.get(m["side"].lower(), m["side"].lower())
    if m is None and (m := _CAPITAL.fullmatch(said)):
        do = "capital"
    if m is None and (m := _PICK_WORD.fullmatch(said)):
        do = "select" if re.match(r"highlight|double", m["do"], re.I) else m["do"].lower()
    if m is None and (m := _OFF_LIST.fullmatch(said)):
        do = "off list"
    if m is None and (m := _DELETE_LINE.fullmatch(said)):
        do = "line"
    if m is None and (m := _DELETE_WORD.fullmatch(said)):
        do = "delete"
    if m is None and (m := _NOT_NOW.fullmatch(said)):
        return WordEdit(m["old"], m["new"], maybe=True)
    if m is None and not _WRITING.match(said) and not _MESSAGE.search(said) and (m := _NOW_NOT.search(said)):
        return WordEdit(m["old"], m["new"], maybe=True)
    if m is None:
        return None
    got = m.groupdict()
    got["old"] = got["old"] or got.get("old2") or ""
    old, new = got["old"].strip(' "\'.,!?'), (got.get("new") or "").strip(' "')
    if not old or len(old) > 200 or _NOT_A_WORD.fullmatch(old) or do in ("change", "before", "after", "under", "above") and not new:
        return None
    if do == "capital":
        do, new = "change", old[:1].upper() + old[1:]
    if do in ("before", "after") and (mark := _MARKS.get(plain(re.sub(r"(?i)^(?:an?|the)\s+", "", new)))):
        do, new = ("mark", mark) if do == "after" else ("change", mark.strip() + old)  # "put a comma after Sam"
    which = (got.get("which") or "last").lower()
    literal = do in ("change", "under", "above") and re.match(r"(?:write|put)\b", said, re.I) is not None  # "write it's nine not ten" can be the words to write
    return WordEdit(old, new, do, "all" if which.startswith(("all", "every")) else which, bool(got.get("word")), bool(got.get("the")), bool(got.get("about")), literal)


# "Delete that" right after "write see you on Monday": those words.
TAKE_BACK = re.compile(
    r"(?:(?:no|oops|wait|sorry|actually)[\s,]+)*(?:(?:delete|erase|remove|scratch|get\s+rid\s+of)\s+(?P<what>that|it|this)|scrap\s+that\s+text|take\s+(?:that|it|this)\s+(?:out|back|away|off)"
    r"|(?:delete|erase|remove|scratch|take\s+(?:out|back)|get\s+rid\s+of)\s+(?:(?:what|the\s+(?:thing|part|bit|text|words))\s+(?:i|you)\s+(?:just\s+)?(?:said|wrote|typed|put|added)"
    r"|(?:the|that)\s+last\s+(?:part|bit|thing)(?:\s+(?:i|you)\s+(?:just\s+)?(?:said|wrote|typed|put|added))?))(?:\s+again)?", re.I
)
MOST_EDITS = 20


# "Fix the spelling": the model names the words, each is then changed in its place.
FIX_SPELLING = re.compile(
    r"(?:fix|correct|check|repair)\s+(?:up\s+)?(?:(?:all|the|my|any|this|these|every)\s+)*(?:(?:spelling|typos?|typing)(?:\s+(?:and\s+grammar|mistakes?|errors?))?|mistakes?|misspell?ed\s+words?|misspellings?)"
    r"(?:\s+(?:in|on|of|for)\s+(?:it|this|that|(?:the|my|this)\s+\S+))?|spell\s*check(?:\s+(?:it|this|that|(?:the|my|this)\s+\S+))?",
    re.I,
)
SPELLING_PROMPT = (
    "You read the text in the open document and find misspelled words. Write one line for each: wrong -> right. "
    "Copy the wrong word letter by letter as it stands there. Names are not wrong. Write none when every word is right."
)


FIRST_LINE_PROMPT = "You read what is written on the page of the text editor in front, below its menu bar. Copy the first line letter by letter."


def misspelled(reply: str) -> list[tuple[str, str]]:
    pairs = re.findall(r"^\W*([^\W\d_][\w' -]*?)\W*(?:->|\u2192|=>|=)\W*([^\W\d_][\w' -]*?)\W*$", reply, re.M)
    return list(dict.fromkeys((a, b) for a, b in pairs if a != b and len(b) < 40))[:12]


def misread(wrong: str, right: str) -> list[str]:
    """How the wrong word may really be written: as the model read it, then
    the right word with a letter left out, doubled or two of them swapped."""
    near = [wrong, wrong.replace(" ", "")]
    for i in range(len(right)):
        near += [right[:i] + right[i + 1 :], right[: i + 1] + right[i:], right[:i] + right[i + 1 : i + 2] + right[i : i + 1] + right[i + 2 :]]
    return [w for w in dict.fromkeys(near) if len(w) > 1 and w != right][:40]


_NUMBER_WORDS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()


def other_ways(words: str) -> list[str]:
    """How else a number may be written there: "nine" as "9"."""
    digits = restraint._digits(words)
    if m := _CLOCK.fullmatch(digits.strip()):  # "four p.m." is 4pm, 4 pm, 4 p.m.
        hour, half = m["h"], m["m"] or ""
        return [w for at in dict.fromkeys((f"{hour}{half}", hour if half == ":00" else f"{hour}{half or ':00'}")) for w in (f"{at}{m['x']}m", f"{at} {m['x']}m", f"{at} {m['x']}.m.", f"{at}{m['x']}.m.") if w.lower() != words.lower()]
    spelled = " ".join(_NUMBER_WORDS[int(w)] if w.isdigit() and int(w) <= 20 else w for w in words.split())
    return [w for w in dict.fromkeys((digits, spelled)) if w.lower() != words.lower()]


_CLOCK = re.compile(r"(?P<h>1[0-2]|[1-9])(?P<m>:\d\d)?\s*(?P<x>[ap])\.?\s?m\.?", re.I)
_CLOCK_WORDS = re.compile(r"(?:(?P<past>half|quarter)\s+(?P<way>past|to)\s+)?(?P<h>\d{1,2})(?:[\s:](?P<m>\d\d))?(?:\s*(?P<x>[ap])\.?\s?m\.?)?", re.I)


def _time_like(new: str, old: str) -> str:
    """"Half past four" where 4pm stands: 4:30pm."""
    was, m = _CLOCK.fullmatch(old), _CLOCK_WORDS.fullmatch(restraint._digits(new).strip())
    if was is None or m is None or not 1 <= int(m["h"]) <= 12 or m["past"] and m["m"]:
        return ""
    hour, minutes = int(m["h"]), m["m"] or ""
    if m["past"]:
        minutes = "30" if m["past"].lower() == "half" else "15" if m["way"].lower() == "past" else "45"
        hour = hour if m["way"].lower() == "past" else (hour - 2) % 12 + 1
    tail = old[was.end("m") if was["m"] else was.end("h") :]
    if m["x"]:
        tail = re.sub(r"(?i)[ap](?=\.?\s?m)", m["x"].upper() if re.search("[AP]", tail) else m["x"].lower(), tail, count=1)
    return f"{hour}{':' + minutes if minutes else ''}{tail}"


def like_that(new: str, old: str) -> str:
    """The new number written the way the old one is."""
    if at := _time_like(new, old):
        return at
    if re.search(r"\d", old):
        return restraint._digits(new)
    return other_ways(new)[-1] if re.fullmatch(r"\d+", new) and other_ways(new) else new


def edit_lines(e: WordEdit, found: list[dict]) -> str:
    """The lines for it where the words stand: the caret behind them, as many
    backspaces as they have letters, the new words."""
    if e.which == "all" and len(found) > MOST_EDITS:
        return ""
    if e.which == "second" and len(found) < 2:
        return ""
    spots = {"first": found[:1], "second": found[1:2], "all": found[::-1]}.get(e.which, found[-1:])  # the last one first: the places before it stay where they are
    out = []
    for f in spots:
        x = f["x2"] - (2 if f["x2"] - f["x1"] > 8 else 0)
        n = len(e.old)
        if e.do == "before":
            out += [f"click {f['x1']} {f['y1']}", f"type {quote(e.new + ' ')}"]
            continue
        if e.do.startswith("caret"):
            return f"click {f['x1']} {f['y1']}\n" + _done("It is before that.") if e.do.endswith("before") else f"click {x} {f['y2']}\n" + _done("It is after that.")
        out.append(f"click {x} {f['y2']}")
        there = f.get("there") or ""
        new = e.new[:1].upper() + e.new[1:] if there[:1].isupper() and e.old[:1].islower() else e.new  # the first word of a sentence stays one
        if e.do == "mark":
            out.append(f"type {quote(e.new)}")
        elif e.do == "after":
            out.append(f"type {quote(' ' + e.new)}")
        elif e.do == "under":
            out += ["press end", "press return", f"type {quote(e.new)}"]
        elif e.do == "above":
            out += ["press home", f"type {quote(e.new + chr(10))}"]  # a Return by itself, after words, is held back
        elif e.do in ("select", "bold", "underline", "italicize", "italicise"):
            out += ["press shift+left"] * n
            if e.do != "select":
                out.append(f"press ctrl+{e.do[0]}")
        elif e.do == "line":
            out += ["press home", "press shift+end", "press backspace", "press backspace"]
        elif e.do == "delete":
            out += ["press backspace"] * (n + f["before"])
            if f["after"] and not f["before"]:
                out.append("press delete")
        else:
            out += ["press backspace"] * n + [f"type {quote(new)}"]
    if e.do != "select":
        out.append("press ctrl+end")
    what = {"line": "Deleted the line.", "change": f"Changed {e.old} to {e.new}.", "delete": f"Deleted {e.old}.", "select": f"Selected {e.old}."}
    return "\n".join([*out, _done(what.get(e.do, "Done."))])


_PUNCTUATION = re.compile(r"(?:add|put|type|insert|end\s+(?:it\s+)?with)\s+(?:in\s+)?(?:an?\s+)?(?P<mark>[a-z]+(?:\s+[a-z]+)?)(?:\s+(?:there|at\s+the\s+(?:very\s+)?end|(?:to|after)\s+(?:it|that)))?", re.I)
_MARKS = {
    "exclamation mark": "!", "exclamation point": "!", "question mark": "?", "period": ".", "full stop": ".", "comma": ",",
    "colon": ":", "semicolon": ";", "dash": " -", "smiley": " :)", "smiley face": " :)", "space": " ",
}  # fmt: skip


# "Type an at sign": one character, where the cursor is.
_SYMBOLS = {
    "at": "@", "hash": "#", "hashtag": "#", "dollar": "$", "percent": "%", "per cent": "%", "ampersand": "&", "asterisk": "*", "star": "*", "underscore": "_", "forward slash": "/", "slash": "/",
    "backslash": "\\", "open bracket": "(", "close bracket": ")", "open parenthesis": "(", "close parenthesis": ")", "quote": '"', "quotation": '"', "apostrophe": "'", "plus": "+", "equals": "=",
    "euro": "\u20ac", "hyphen": "-", "pipe": "|", "tilde": "~", "greater than": ">", "less than": "<", "degree": "\u00b0", "copyright": "\u00a9",
}  # fmt: skip
_SYMBOL = re.compile(r"(?:type|write|put|insert|add|press|enter)\s+(?:in\s+)?(?:an?\s+|the\s+)?(?P<sign>[a-z]+(?:\s+[a-z]+){0,2})", re.I)


def _in_a_mail(said: str) -> str:
    """Words for the end or the start of the message that is being written."""
    if (m := _PUNCTUATION.fullmatch(said)) and (mark := _MARKS.get(plain(m["mark"]))):
        return f"press ctrl+end\ntype {quote(mark)}\n" + _done("Done.")
    if _BREAK.fullmatch(said):
        return "press ctrl+end\n" + "press return\n" * (2 if _TWO_LINES.search(said) else 1) + _done("New line.")
    if m := _NEXT_LINE.fullmatch(said):
        return f"press ctrl+end\npress return\ntype {quote(m['a'] or m['b'])}\n" + _done("Written.")
    m = _AT_THE_END.fullmatch(said)
    text, where = (m["a"] or m["b"]).strip(' "'), (m["x"] or m["y"]).lower().split()[-1]
    if where in ("top", "beginning", "start"):
        return f"press ctrl+home\ntype {quote(text + ' ')}\n" + _done("Written.")
    return f"press ctrl+end\n{'press return' + chr(10) if where == 'bottom' else ''}type {quote(text if where == 'bottom' else ' ' + text)}\n" + _done("Written.")


# "Write one two three, each on its own line."
_A_DATE = re.compile(r"\d{1,2}(?:st|nd|rd|th)?\s+[A-Z][a-z]{2,}(?:,?\s+\d{4})?")
_EACH_LINE = re.compile(r"(?:write|type|put(?:\s+down)?|add|list)\s+(?P<what>\S.*?)\s*,?\s+(?:each(?:\s+(?:one|of\s+them))?|all|every\s+one)\s+(?:on|in)\s+(?:its|their|a|an?\s+separate|a\s+new)(?:\s+(?:own|separate|new|different))?\s+lines?", re.I)


_WRITE_AGAIN = re.compile(r"(?:write|type|put|say)\s+(?:it|that|this)\s+(?:again|once\s+more)\b.*", re.I)


def _edit(said: str, s: Screen) -> str:
    if _WRITE_AGAIN.fullmatch(said):
        return ""  # the line that is there, not the words "it again"
    writes = s.typing == "document" or (s.app, s.typing) == ("notepad", "field")
    if (m := _EACH_LINE.fullmatch(said)) and writes and not s.in_browser:
        items = [w for w in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", m["what"]) if w]
        if "," not in m["what"] and len(m["what"].split()) <= 12:
            items = [w for item in items for w in item.split()]
        return f"type {quote(chr(10).join(items))}\n" + _done("Written.")
    if (m := _COPY_ALL.fullmatch(said)) and (writes or s.app):
        return f"press ctrl+a\npress ctrl+{'x' if m['verb'].lower() == 'cut' else 'c'}\n" + _done("Copied it all.")
    if s.mail and not s.ran and not s.in_body and (body := _row(s, restraint.BODY)) and (_NEXT_LINE.fullmatch(said) or _AT_THE_END.fullmatch(said) or _BREAK.fullmatch(said) or (m := _PUNCTUATION.fullmatch(said)) and _MARKS.get(plain(m["mark"]))):
        return f'click {body[2]} {body[3]} "{body[1]}"\n' + _in_a_mail(said)
    if s.mail and not s.ran and (m := chords._LAST_FEW.fullmatch(said)) and re.match(r"(?i)delete|remove|erase|take", m["do"]) and re.match(r"(?i)word|letter|char", m["what"]) and (body := _row(s, restraint.BODY)):
        key = "ctrl+backspace" if m["what"].lower().startswith("word") else "backspace"
        return f'click {body[2]} {body[3]} "{body[1]}"\npress ctrl+end\n' + f"press {key}\n" * chords._n(m["n"]) + _done("Deleted.")
    if s.in_body and not s.ran and (_AT_THE_END.fullmatch(said) or (m := _PUNCTUATION.fullmatch(said)) and _MARKS.get(plain(m["mark"]))):
        return _in_a_mail(said)
    if s.in_body and not s.ran:
        if _BREAK.fullmatch(said):
            return "press return\n" * (2 if _TWO_LINES.search(said) else 1) + _done("New line.")
        if m := _NEXT_LINE.fullmatch(said):
            return f"press return\ntype {quote(m['a'] or m['b'])}\n" + _done("Written.")
    if not writes or s.in_browser:
        return ""
    if (m := _SYMBOL.fullmatch(said)) and (sign := _SYMBOLS.get(re.sub(r"\s+(?:sign|symbol|mark)$", "", plain(m["sign"])))):
        return f"type {quote(sign)}\n" + _done("Typed it.")
    if (m := _PUNCTUATION.fullmatch(said)) and (mark := _MARKS.get(plain(m["mark"]))):
        return f"press ctrl+end\ntype {quote(mark)}\n" + _done("Done.")
    if m := _BREAK.fullmatch(said):
        return "press return\n" * (2 if _TWO_LINES.search(said) else 1) + _done("New line.")
    if m := _NEXT_LINE.fullmatch(said):
        return f"press ctrl+end\npress return\ntype {quote(m['a'] or m['b'])}\n" + _done("Written.")
    if (m := _AT_THE_END.fullmatch(said)) and (_A_DATE.fullmatch(m["a"] or m["b"]) or not _ABOUT_TEXT.search(re.sub(r"(?i)^the\s+words?\s+(?=\S)", "", m["a"] or m["b"]))):
        text, where = re.sub(r"(?i)^the\s+words?\s+(?=\S)", "", m["a"] or m["b"]).strip(' "'), (m["x"] or m["y"]).lower().split()[-1]
        if where in ("top", "beginning", "start"):
            return f"press ctrl+home\ntype {quote(text + chr(10))}\n" + _done("Written.")
        below = where == "bottom" or re.search(r"\blist\b", said[-24:], re.I) is not None  # a list has a line for each
        return "press ctrl+end\n" + ("press return\n" if below else "") + f"type {quote(text if below else ' ' + text)}\n" + _done("Written.")
    if m := _LAST.fullmatch(said):
        end = ["press ctrl+end"] if s.app == "notepad" else []
        keys = {"word": ["press ctrl+backspace"], "line": ["press shift+home", "press backspace"]}.get(m["what"].lower(), ["press backspace"])
        return "" if m["what"].lower() == "sentence" else "\n".join([*end, *keys, _done(f"Deleted the last {m['what']}.")])
    return ""


_EMPTY_CART = re.compile(
    r"(?:(?:empty|clear)(?:\s+out)?|(?:remove|delete|take)\s+(?:everything|all\s+(?:of\s+)?(?:it|the\s+items|the\s+things))\s+(?:from|in|out\s+of))\s+(?:the\s+|my\s+)?(?:shopping\s+)?(?:cart|basket|bag|trolley)", re.I
)


_ONE_OUT = re.compile(r"(?:take|remove|delete|get|put|kick|throw)\s+(?:it|this|that|this\s+one|that\s+one)\s+(?:back\s+)?(?:out\s+of|from|off|out\s+from)\s+(?:the|my)\s+(?:cart|basket|bag|trolley)", re.I)


def _in_the_cart(s: Screen) -> list[Shown] | None:
    """The buttons that take one thing out of the cart, None on another page."""
    title = restraint.plain(re.split(r"\s+[-\u2013\u2014|]\s+", s.title)[0])
    if not re.search(r"\b(?:cart|basket|bag|trolley)\b", title) and not any(r[0] == "heading" and re.search(r"\b(?:cart|basket|bag|trolley)\b", plain(r[1])) for r in s.rows):
        return None
    later = min((r[3] for r in s.rows if re.match(r"(?:your )?(?:saved (?:for later|items)|save for later \(|recommended|you may also like|recently viewed)\b", plain(r[1])) and r[0] not in ("button", "link")), default=10**6)
    return [r for r in s.rows if r[3] < later and r[0] in ("button", "link") and re.match(r"(?:delete|remove)\b(?!.*\b(?:all|account|address|card|coupon|code|save|saved|later)\b)", plain(r[1]))]


def _on_their_list(said: str, s: Screen) -> str:
    if s.app.lower() in ("", "explorer", *restraint.BROWSERS) and not s.mail and not s.ran and _THEIR_LIST.fullmatch(said) and not re.search(r"(?i)\b(?:docs|sheets|keep|notion|to do|todoist|trello|shop|store|amazon)\b", s.title):
        return f"say {quote('I see no list here. Open it first, or say open notepad.')}\n" + _done("Nothing was written.") if s.waited or not s.did else WAIT
    if said.lower() != "add it to my list" or s.ran or not s.in_browser:
        return ""
    put = [r for r in s.rows if r[0] in ("button", "link") and re.fullmatch(r"(?:add|save) (?:it )?(?:to|for) (?:my |your )?(?:list|wish ?list|favou?rites|later|shopping list)", plain(r[1]))]
    return f'click {put[0][2]} {put[0][3]} "{put[0][1]}"\n' + _done("It is on your list.") if len({plain(r[1]) for r in put}) == 1 and len(put) == 1 else ""


def _out_of_the_cart(said: str, s: Screen) -> str:
    """"Take it out of the cart", with just that one in it."""
    if (_ONE_OUT.fullmatch(said) or re.fullmatch(r"(?i)(?:take|get|kick|throw)\s+(?:it|this|that)\s+(?:back\s+)?out(?:\s+again)?|remove\s+(?:it|this|that)", said)) is None or s.ran or (out := _in_the_cart(s)) is None or len(out) > 1:
        return ""
    return f'click {out[0][2]} {out[0][3]} "{restraint.short(out[0][1])}"\n' + _done("It is out of the cart.") if out else _done("There is nothing in the cart.")


def _empty_cart(said: str, s: Screen) -> str:
    """Delete is pressed for one thing after the other, on the page of the
    cart itself; "Remove" beside a coupon or on another page is not touched."""
    if _EMPTY_CART.fullmatch(said) is None:
        return ""
    pressed = sum(1 for line in s.ran if line.startswith("click"))
    out = _in_the_cart(s)
    if out is None:
        row = restraint.direct("go to the cart", s.rows)
        return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"\nlook' if row is not None and not pressed else ""
    if not out:
        return _done("The cart is empty.")
    return f'click {out[0][2]} {out[0][3]} "{restraint.short(out[0][1])}"\nlook' if pressed < 30 else ""


FIRST_LETTER = re.compile(r"(?:(?:make|turn)\s+(?:the\s+)?first\s+letter\s+(?:(?:into|to|in)\s+)?(?:an?\s+)?(?:big|capital|upper\s*case|capitali[sz]ed)(?:\s+letter)?|capitali[sz]e\s+the\s+first\s+letter)", re.I)


_CLOSE_TAB = re.compile(r"(?:close|shut|get\s+rid\s+of)\s+(?:the|my|that)\s+(?P<which>(?!(?:other|current|first|last|next|previous|second|third|new)\b)\S.*?)\s+tab", re.I)
_TO_KIND = re.compile(r"(?:(?:go|switch|change|move|jump|get|take\s+me|bring\s+me)(?:\s+(?:back|over))?\s+to|open|show(?:\s+me)?|back\s+to)\s+(?:the|my)\s+(?P<which>shop(?:ping)?|videos?|music|maps?)(?:\s+again)?", re.I)
_TO_TAB = re.compile(r"(?:(?:go|switch|change|move|jump|get)(?:\s+(?:back|over))?\s+to|open|show(?:\s+me)?)\s+(?:the|my)\s+(?P<which>(?!(?:other|current|first|last|next|previous|second|third|fourth|new)\b)\S.*?)\s+tab(?:\s+again)?", re.I)
_CLOSE_OTHERS = re.compile(
    r"close\s+(?:all|every(?:thing)?)(?:\s+(?:of\s+)?(?:the|my|these|them))?(?:\s+(?:other\s+)?tabs?)?\s+(?:except|but|apart\s+from|other\s+than)(?:\s+for)?\s+(?:the\s+|my\s+)?(?P<keep>.+?)(?:\s+(?:tab|one))?"
    r"|close\s+(?:all\s+)?(?:of\s+)?(?:the|my)\s+(?:other\s+(?:tabs|ones)|others)", re.I
)


_TAB_KINDS = tuple((re.compile(a, re.I), re.compile(b, re.I)) for a, b in (
    (r"(?:e-?)?mails?|inbox|letters?", r"\bgmail\b|\binbox\b|\boutlook\b|\bmail\b"),
    (r"shop(?:ping|s)?|cart|basket|store", r"\bshop\b|\bamazon\b|\bebay\b|\betsy\b|\bwalmart\b|\bcart\b|\bbasket\b|\bstore\b"),
    (r"videos?", r"\byoutube\b|\bvimeo\b|\bnetflix\b"), (r"music|songs?", r"\bspotify\b|\bsoundcloud\b|\bmusic\b"),
    (r"maps?|directions", r"\bmaps\b"), (r"(?:google\s+)?search|results?", r"\bgoogle search\b"),
))  # fmt: skip


def _of_kind(which: str, tabs: list[Shown]) -> list[Shown]:
    """"The shopping" is the tab with a shop in it, when there is just one."""
    has = next((names for word, names in _TAB_KINDS if word.fullmatch(which.strip())), None)
    fits = [r for r in tabs if has and has.search(r[1])]
    return fits if len(fits) == 1 else []


_CLOSE_SIDE = re.compile(
    r"(?:close|shut|get\s+rid\s+of)\s+(?:all\s+(?:of\s+)?|every\s+|any\s+)?(?:(?:the|my|those|these)\s+)?(?:other\s+)?(?:tabs?|ones|everything|pages)\s+(?:that\s+are\s+|which\s+are\s+)?(?:to|on|at|over\s+(?:to|on))\s+(?:the|my)\s+(?P<side>right|left)(?:[\s-]+hand)?(?:\s+side)?"
    r"(?:\s+(?:of|from)\s+(?:(?:this|the|that|it|me)(?:\s+(?:one|tab|page))?|(?:the\s+)?one\s+i(?:'m|\s+am)\s+(?:on|in)))?", re.I
)
_CLOSE_EXTRA = re.compile(r"close\s+the\s+extra\s+(?P<which>\S.*?)\s+tabs", re.I)


def _in_front(tabs: list[Shown], s: Screen) -> Shown | None:
    """The tab that is open: the one with the title of the window."""
    title = plain(_BROWSER_NAME.sub("", s.title))
    fits = [r for r in tabs if title and (plain(r[1]).startswith(title) or len(plain(r[1])) > 8 and title.startswith(plain(r[1].rstrip("\u2026. "))))]
    chosen = [r for r in fits if s.on.get((r[2], r[3]))]
    return fits[0] if len(fits) == 1 else chosen[0] if len(chosen) == 1 else None


def _close_some(said: str, s: Screen, tabs: list[Shown]) -> str:
    """The tabs to the right of this one, or all but one of the same kind.
    The middle button closes each, and what is in front stays there."""
    side, extra = _CLOSE_SIDE.fullmatch(said), _CLOSE_EXTRA.fullmatch(said)
    if not side and not extra or len(s.ran) > 30:
        return ""
    front = _in_front(tabs, s)
    if side:
        if front is None:
            return f"say {quote('I cannot tell which tab is open, so nothing was closed.')}\n" + _done("Nothing was closed.") if not s.ran else ""
        away = sorted((r for r in tabs if (r[2] > front[2] if side["side"].lower() == "right" else r[2] < front[2])), key=lambda r: r[2])
    else:
        same = [r for r in tabs if restraint.words(extra["which"]) <= restraint.words(r[1])] or _of_kind(extra["which"], tabs)
        away = [r for r in same if r != (front if front in same else same[0])]
    if not away:
        return _done("Closed those tabs." if s.ran else "There are no other tabs there.")
    return f"click {away[-1][2]} {away[-1][3]} middle\nlook"


_OTHER_NAMES = ((re.compile(r"(?i)\b(?:kosel|kotel|wailing\s+wall)\b"), "western wall"), (re.compile(r"(?i)\bearth\s+cam\b"), "earthcam"))


def _nearest_tab(which: str, tabs: list) -> list:
    """"The EarthCam Kosel live YouTube tab" is "EarthCam Live: Western Wall
    - YouTube": the one tab that has most of those words. Only to go there,
    never to close one."""
    for other, name in _OTHER_NAMES:
        which = other.sub(name, which)
    wanted = restraint.words(which)
    if not wanted:
        return []
    ranked = sorted(((len(wanted & restraint.words(r[1])), i) for i, r in enumerate(tabs)), reverse=True)
    best = ranked[0][0]
    alone = len(ranked) < 2 or ranked[1][0] < best
    return [tabs[ranked[0][1]]] if alone and best * 2 >= len(wanted) and best else []


def _close_tabs(said: str, s: Screen) -> str:
    """One tab by its name, or all but one: each is brought to the front and closed."""
    if s.in_browser and (some := _close_some(said, s, [r for r in s.rows if r[0] == "tab" and r[3] < 60])):
        return some
    one, others, to = _CLOSE_TAB.fullmatch(said), _CLOSE_OTHERS.fullmatch(said), _TO_TAB.fullmatch(said)
    if not to and (kind := _TO_KIND.fullmatch(said)) and _of_kind(kind["which"], [r for r in s.rows if r[0] == "tab" and r[3] < 60]):
        to = kind
    tabs = [r for r in s.rows if r[0] == "tab" and r[3] < 60]  # those of the browser, not of the page
    if not s.in_browser or not tabs or not (one or others or to):
        return ""
    if to:
        there = [r for r in s.rows if r[0] in ("tab", "link", "button") and r[3] >= 60 and plain(r[1]) == plain(to["which"])]
        if len(there) == 1 and not any(restraint.words(to["which"]) <= restraint.words(r[1]) for r in tabs):  # "the Videos tab" of a channel
            return f'click {there[0][2]} {there[0][3]} "{there[0][1]}"\n' + _done(f"Opened {there[0][1][:40]}.")
        fits = [r for r in tabs if restraint.words(to["which"]) and restraint.words(to["which"]) <= restraint.words(r[1])] or _of_kind(to["which"], tabs) or _nearest_tab(to["which"], tabs)
        return f'click {fits[0][2]} {fits[0][3]} "{restraint.short(fits[0][1])}"\n' + _done(f"Went to {fits[0][1][:40]}.") if fits else ""
    if one:
        fits = [r for r in tabs if restraint.words(one["which"]) and restraint.words(one["which"]) <= restraint.words(r[1])] or _of_kind(one["which"], tabs)
        if len(fits) != 1 or s.ran:
            return ""
        x, y, name = fits[0][2], fits[0][3], fits[0][1]
        front = plain(re.sub(r"\s+[-\u2013\u2014]\s+(?:Google Chrome|.*Edge|Mozilla Firefox)$", "", s.title))
        if front and plain(name).startswith(front):
            return f'click {x} {y} "{restraint.short(name)}"\npress ctrl+w\n' + _done(f"Closed {name[:40]}.")
        return f"click {x} {y} middle\n" + _done(f"Closed {name[:40]}.")  # what they are looking at stays in front
    keep = plain(others["keep"] or "")
    if s.ran and (first := re.match(r'click \d+ \d+ "(.*?)"', s.ran[0])):
        keep = plain(first[1].rstrip("\u2026. "))  # as it was when this began: closing one brings its neighbour up
    elif keep in ("", "this", "this one", "that one"):
        keep = plain(re.sub(r"\s+[-\u2013\u2014]\s+(?:Google Chrome|.*Edge|Mozilla Firefox)$", "", s.title))
    stay = [r for r in tabs if keep in plain(r[1])]
    if not stay or len(s.ran) > 60:
        return ""
    if away := [r for r in tabs if r not in stay]:
        first = [] if s.ran else [f'click {stay[0][2]} {stay[0][3]} "{restraint.short(stay[0][1])}"']
        return "\n".join([*first, f'click {away[0][2]} {away[0][3]} "{restraint.short(away[0][1])}"', "press ctrl+w", "look"])
    return _done("Closed the other tabs.")


_CHANNEL_OF = re.compile(r"(?:(?:go|head|get|jump|(?:take|bring|get)\s+me)\s+(?:over\s+)?to|open(?:\s+up)?|show\s+me|visit|find(?:\s+me)?)\s+(?:the\s+)?(?P<who>(?!(?:this|that|their|his|her|my|the|its?|your|a|an|youtube|same|next|other|video'?s?)\b|(?:videos|playlists|shorts|posts)\s+(?:of|from|on|by|in)\b)\S.{0,40}?)(?:'s)?\s+(?:youtube\s+)?channel(?:\s+on\s+youtube)?", re.I)


def _channel_of(said: str, s: Screen) -> str:
    """"Take me to the Rook Club channel": by its name on the page, else by
    way of a video of theirs, else by looking for them."""
    m = _CHANNEL_OF.fullmatch(said)
    if m is not None and s.in_browser and s.ran and re.match(r"(?i)loading\b|untitled\b", s.title):
        return WAIT
    if m is None or not s.in_browser or not re.search(r"\byoutube\b", s.title, re.I):
        return ""
    who = plain(m["who"])
    if (about := re.fullmatch(r"(?:the )?(?P<w>\S+(?: \S+)?) (?:people|persons?|guys?|man|woman|lady|folks?|ones?|lot)(?: s)?", re.sub(r"'s\b", "", who))) and not s.ran:
        fits = [r for r in restraint.videos(s.rows) if sites._stems(about["w"]) and sites._stems(about["w"]) <= sites._stems(r[1])]
        return f'click {fits[0][2]} {fits[0][3]} "{restraint.short(fits[0][1])}"\nlook' if len(fits) == 1 else ""
    if about := re.fullmatch(r"(?:the )?\S+(?: \S+)? (?:people|persons?|guys?|man|woman|lady|folks?|ones?|lot)(?: s)?", who):
        there = restraint.direct("open the channel", s.rows)
        return f'click {there[2]} {there[3]} "{restraint.short(there[1])}"\n' + _done("This is their channel.") if there is not None and len(s.ran) == 2 else WAIT if len(s.ran) < 4 else ""
    named = [r for r in s.rows if r[0] in ("link", "button", "picture link") and plain(r[1]) in (who, f"go to channel {who}", f"{who} channel")]
    if named and "tab" not in named[0][0]:
        return f'click {named[0][2]} {named[0][3]} "{named[0][1]}"\n' + _done(f"This is {m['who']}.")
    pressed = [line for line in s.ran if line.startswith("click ")]
    theirs = [r for r in s.rows if r[0] in ("link", "button", "row") and re.search(rf"\bby {re.escape(who)}\b", plain(r[1]))]
    if theirs and len(pressed) < 2 and not any(line.startswith(f"click {theirs[0][2]} {theirs[0][3]}") for line in pressed):
        return f'click {theirs[0][2]} {theirs[0][3]} "{restraint.short(theirs[0][1])}"\nlook'
    if pressed:
        there = re.match(r"(?i)loading\b", s.title) is None and len(restraint.videos(s.rows)) > 1 and s.typed(m["who"])
        return f"say {quote('I see no channel with the name ' + m['who'] + '. These are the videos for it.')}\n" + _done("No channel was opened.") if there and len(s.ran) > 2 else WAIT
    box = _box(s)
    return f'click {box[2]} {box[3]} "{box[1]}"\ntype {quote(m["who"])}\npress return\nlook' if box is not None else ""


def _their_videos(said: str, s: Screen) -> str:
    if found := _channel_of(said, s):
        return found
    """The Videos tab of the channel, by way of its page."""
    if (m := _THEIR_VIDEOS.fullmatch(said)) is None:
        return ""
    what = (m["a"] or m["b"]).lower()
    if r := sites.of_the_channel(what, s.rows):
        return f'click {r[2]} {r[3]} "{r[1]}"\n' + _done(f"Their {what}.")
    row = None if s.ran else restraint.direct("open the channel", s.rows)
    return f'click {row[2]} {row[3]} "{restraint.short(row[1])}"\nlook' if row is not None else WAIT if s.ran else ""


_DISCARD = re.compile(
    r"(?:discard|delete|trash|bin|throw(?:\s+(?:away|out))?|toss|chuck|get\s+rid\s+of|cancel|scrap)\s+(?:this|the|my|that)\s+(?:draft|e-?mail|mail|message|reply)(?:\s+(?:away|out))?"
    r"(?:\s*[,.]?\s+(?:and\s+|please\s+)?(?:do\s+not|don'?t)\s+(?:keep|send|save)\s+(?:it|that|this))*", re.I
)


_THROW_IT = re.compile(r"(?:discard|delete|trash|bin|toss|scrap|cancel|get\s+rid\s+of)\s+(?:it|this|that)|throw\s+(?:it|this|that)\s+(?:away|out)|(?:forget|scrap)\s+(?:the|this|that)\s+(?:e-?mail|message|draft)", re.I)
_KEEP_DRAFT = re.compile(
    r"(?:(?:close|put\s+away|leave|shut)\s+(?:this|the|my|that)\s+(?:draft|e-?mail|mail|message|reply)|save\s+(?:this|the|my|that|it)(?:\s+(?:e-?mail|mail|message|reply|draft))?\s+(?:as\s+a\s+draft|for\s+later))"
    r"(?:\s*,?\s+(?:but|and)\s+(?:keep|save)\s+(?:it|this|that)|\s+(?:for\s+(?:now|later)|without\s+sending(?:\s+it)?))*", re.I
)


def _discard(said: str, s: Screen) -> str:
    """The message that is being written, when one is."""
    if s.mail and not s.ran and _KEEP_DRAFT.fullmatch(said) and any(r[0] == "button" and re.match(r"discard\b", plain(r[1])) for r in s.rows):
        out = [r for r in s.rows if r[0] == "button" and re.match(r"(?:save (?:and |& )?close|close (?:draft|message))\b", plain(r[1]).replace("  ", " "))]
        return f'click {out[0][2]} {out[0][3]} "{restraint.short(out[0][1])}"\n' + _done("It is in your drafts.") if len(out) == 1 else ""
    if _THROW_IT.fullmatch(said) and s.mail and not s.ran and not any(plain(r[1]) in ("reply", "reply all", "back to inbox") for r in s.rows):
        said = "discard this draft"  # "never mind, delete it", over a new email
    if not s.mail or _DISCARD.fullmatch(said) is None:
        return ""
    if re.match(r"(?:delete|trash|throw|get\s+rid)\b.*\b(?:e-?mail|mail|message)\b", said, re.I) and any(plain(r[1]) in ("reply", "reply all", "back to inbox") for r in s.rows):
        return ""  # an open mail is what they mean, not the one half written beside it
    out = [r for r in s.rows if r[0] == "button" and re.match(r"discard\b", plain(r[1]))]
    return f'click {out[0][2]} {out[0][3]} "{restraint.short(out[0][1])}"\n' + _done("Discarded it.") if len(out) == 1 else ""


_COPY_NOTE = re.compile(r"copy\s+(?:everything|all(?:\s+of\s+(?:it|this))?|it\s+all|the\s+(?:whole\s+)?(?:note|text|thing|lot))(?:\s+(?:in|from|on)\s+(?:this|the|my)\s+\w+)?", re.I)
_PASTE_MAIL = re.compile(r"paste\s+(?:it|this|that)(?:\s+all)?\s+(?:in|into)\s+(?:the|my|this|that)\s+(?:new\s+)?(?:e-?mail|message|draft|mail)\b.*", re.I)


_PASTE_HERE = re.compile(r"paste(?:\s+(?:it|this|that|them|those))?(?:\s+(?:right\s+)?(?:in\s+)?here|\s+(?:in|into|to)\s+(?:this|here)(?:\s+(?:folder|one|page|note|document|box|field))?|\s+in)?", re.I)


def _copy_and_paste(said: str, s: Screen) -> str:
    """The whole text, and the mail that is being written, also when that is
    in a window behind."""
    if _COPY_NOTE.fullmatch(said) and restraint.takes_text(s.typing, s.app) is True and s.typing != "combobox" and s.app not in ("", "explorer"):
        return "press ctrl+a\npress ctrl+c\n" + _done("Copied it.")
    if _PASTE_HERE.fullmatch(said) and not s.ran:
        return "press ctrl+v\n" + _done("Pasted it.")
    if _PASTE_MAIL.fullmatch(said) is None:
        return ""
    if s.mail:
        body = _row(s, restraint.BODY)
        return f'click {body[2]} {body[3]} "{body[1]}"\npress ctrl+v\n' + _done("It is in the mail.") if body else WAIT if s.ran else ""
    from ..safety import email_only

    apps = [app.lower().removesuffix(".exe") for app, title in s.windows if email_only.is_mail(app.lower().removesuffix(".exe"), title)]
    name = next((n for n, exes in APPS.items() if apps and apps[0] in exes), "")
    way = _bring(name, s) if name and not s.ran else ["press win"]
    return "\n".join([*way, "look"]) if way[0] != "press win" else ""


_BACK_TO_ONE = re.compile(
    r"(?:go|take\s+me|get\s+me|get|bring\s+me)\s+(?:straight\s+|right\s+)?back\s+to\s+(?:the\s+)?(?:page|one|site|tab|thing)\s+(?:with|about|that\s+(?:had|has|showed|shows))\s+(?:(?:the|my|all\s+the)\s+)?(?P<what>[^\s,.;][^,.;]*?)(?:\s+on(?:\s+(?:it|there))?)?"
    r"(?:\s*[,.;]\s+(?:i|it|that|we|you)(?:'d|'ll|'s|\s+(?:had|was|saw|want|need|liked|is|were|have|still))\b.*)?", re.I
)


_BACK_TO_TAB = re.compile(
    r"(?:(?:go|take\s+me|get\s+me|bring\s+me|jump|flip|hop|get)\s+(?:straight\s+|right\s+)?back\s+to|return\s+to|switch(?:\s+(?:back|over))?\s+to|(?:open|go\s+to|show\s+me|check|take\s+me\s+to)(?=\s+(?:my\s+)?(?:e-?mails?|gmail|inbox|mail)\b))\s+(?:my\s+|the\s+)?(?P<what>[\w'.-]+(?:\s[\w'-]+)?)(?:\s+(?:please|now|again))*", re.I
)
_MAIL_TAB = re.compile(r"\b(?:gmail|inbox|outlook|mail)\b", re.I)


def _back_to_tab(said: str, s: Screen) -> str:
    """"Go back to my email", and it is open in another tab: that tab, not the
    address typed over the page that is open now."""
    m = _BACK_TO_TAB.fullmatch(said)
    if m is None or not s.in_browser or s.ran:
        return ""
    name = _named(m["what"])[1]
    address = SITES.get(name, "")
    if not address:
        return ""
    sign = _MAIL_TAB if "mail" in address else re.compile(rf"\b{re.escape(name)}\b", re.I)
    tabs = [r for r in s.rows if r[0] == "tab" and r[3] < 60 and sign.search(re.split(r"\s+[-\u2013\u2014|]\s+", r[1])[-1])]
    if sign.search(re.sub(r"\s+-\s+(?:Google Chrome|Microsoft\S* Edge|Mozilla Firefox)$", "", s.title).split(" - ")[-1]) or len(tabs) != 1:
        return ""  # it is in front of them, or nobody knows which one
    return f'click {tabs[0][2]} {tabs[0][3]} "{tabs[0][1]}"\n' + _done(f"Back to {m['what']}.")


def _back_to_one(said: str, s: Screen) -> str:
    """"Go back to the one with the mug on it": the tab that says so, else the
    page before this one."""
    m = _BACK_TO_ONE.fullmatch(said)
    if m is None or not s.in_browser or s.ran:
        return ""
    words = restraint.words(m["what"])
    tabs = [r for r in s.rows if r[0] == "tab" and words and words <= restraint.words(r[1])]
    if len(tabs) == 1 and plain(tabs[0][1]) not in plain(s.title):
        return f'click {tabs[0][2]} {tabs[0][3]} "{tabs[0][1]}"\n' + _done("That tab is in front.")
    return "press alt+left\n" + _done("Went back.") if not tabs and not words <= restraint.words(s.title) else ""


_BY_ONE = re.compile(
    r"(?:.*?\bthe\s+(?P<what>[\w'-]+(?:\s[\w'-]+){0,3}?)\s+one\b[^.;]*[.,;]\s+(?:.*?[\s,])??)?(?:(?:open|play|click(?:\s+on)?|show\s+me|watch|pick|get|put\s+on)\s+)?(?:the\s+)?(?:one|video|e-?mail|file)\s+(?:that's\s+|which\s+is\s+)?(?:just\s+|right\s+|directly\s+)?"
    r"(?P<way>under(?:neath)?|below|beneath|above|over|after|before|next\s+to|beside|to\s+the\s+right\s+of|to\s+the\s+left\s+of)\s+(?:(?P<it>it|that(?:\s+one)?|this(?:\s+one)?)|the\s+(?P<what2>\S.*?)(?:\s+(?:one|video|e-?mail|file))?)", re.I
)


def by_the_one(said: str) -> bool:
    return _BY_ONE.fullmatch(restraint.bare(said).rstrip(" .!?")) is not None


def _by_the_one(said: str, s: Screen) -> str:
    """"The pasta one. No, I've watched that, the one just under it.": by the
    place of the one that was named."""
    m = _BY_ONE.fullmatch(said)
    if m is None or s.ran and not s.mail:
        return ""
    way = m["way"].lower()
    if (name := m["what2"] or m["what"]) is None:
        return _by_the_open_mail(way, s)
    words = restraint.words(name)
    listed = restraint.videos(s.rows) if s.in_browser and not s.mail else []
    listed = listed or [r for r in s.rows if r[0] in ("link", "row", "button") and len(r[1].split()) > 1 and (not s.mail or "," in r[1])]
    here = [r for r in listed if words and words <= restraint.words(re.sub(r"[._-]", " ", r[1]))]
    if (n := {"first": 0, "top": 0, "second": 1, "third": 2, "fourth": 3, "last": -1, "bottom": -1}.get(name.lower())) is not None and not here:
        here = sorted(listed, key=lambda r: (r[3], r[2]))[n:][:1]
    if len(here) != 1 or s.ran:
        return ""
    _, _, x, y = here[0]
    others = sorted((r for r in listed if r is not here[0]), key=lambda r: (r[3], r[2]))
    column = [r for r in others if abs(r[2] - x) < 120]
    line = [r for r in others if abs(r[3] - y) < 40]
    fits = (
        [r for r in column if r[3] > y + 15] if way.startswith(("under", "below", "beneath"))
        else [r for r in column if r[3] < y - 15][::-1] if way in ("above", "over")
        else [r for r in line if r[2] < x][::-1] if "left" in way or way == "before" and line
        else [r for r in line if r[2] > x] or ([r for r in others if r[3] > y + 15] if way == "after" else []) if way != "before"
        else [r for r in others if r[3] < y - 15][::-1]
    )
    if not fits:
        return _done(f"There is nothing {way} it here.")
    return f'click {fits[0][2]} {fits[0][3]} "{restraint.short(fits[0][1])}"\n' + _done("Opened it.")


def _by_the_open_mail(way: str, s: Screen) -> str:
    """The mail after or before the open one: Gmail's own buttons for it, else
    by its place in the list."""
    if not s.mail or way in ("next to", "beside") or "of" in way:
        return ""
    down = way not in ("above", "over", "before")
    buttons = {plain(r[1]): r for r in s.rows if r[0] in ("button", "link")}
    is_open = "back to inbox" in buttons or "reply" in buttons
    if is_open and not s.ran:
        if row := buttons.get("older" if down else "newer") or buttons.get("next message" if down else "previous message"):
            return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("Opened it.")
        row = buttons.get("back to inbox")
        return f'click {row[2]} {row[3]} "{row[1]}"\nlook' if row and s.title else ""
    subject = restraint.plain(re.split(r"\s+[-\u2013\u2014|]\s+", s.began)[0])
    if is_open or not s.ran or len(s.ran) > 1 or not subject:
        return WAIT if is_open and len(s.ran) == 1 else ""
    listed = sorted((r for r in s.rows if r[0] in ("button", "link", "row") and "," in r[1] and len(r[1].split()) > 2), key=lambda r: r[3])
    at = [i for i, r in enumerate(listed) if subject in plain(r[1])]
    i = at[0] + (1 if down else -1) if len(at) == 1 else -1
    if not listed:
        return WAIT
    if not 0 <= i < len(listed):
        return _done("There is no other one there.") if len(at) == 1 else ""
    return f'click {listed[i][2]} {listed[i][3]} "{restraint.short(listed[i][1])}"\n' + _done("Opened it.")


_NEXT_MAIL = re.compile(r"(?:(?:open|read(?:\s+me)?|show\s+me)\s+(?:up\s+)?|(?:go|move)\s+(?:on\s+)?to\s+|on\s+to\s+)?(?:the\s+)?(?P<way>next|previous)(?:\s+(?:one|e-?mail|mail|message))?(?:\s+(?:please|now))*", re.I)
_BESIDE = re.compile(r"(?:open|read|click(?:\s+on)?|show\s+me)\s+the\s+(?:one|next\s+one|e-?mail|mail|message)\s+(?:right\s+|just\s+|directly\s+|that's\s+)?(?P<way>underneath|below|beneath|under|after|above|over|before)(?:\s+(?:it|that|this)(?:\s+one)?)?", re.I)


def _beside(said: str, s: Screen) -> str:
    """"Open the one underneath it": beside the mail or file that was clicked
    last. When that one is gone, what stands in its place is the next."""
    if s.mail and (said == "open the email after the one that went" or _NEXT_MAIL.fullmatch(said) and re.search(r"(?i)\b(?:archive|delete)\b", s.did.rpartition(";")[2])) and not s.last_row and not s.ran:
        if any(plain(r[1]) in ("reply", "reply all", "back to inbox") for r in s.rows):
            return WAIT
        # The one that came after it stands where it stood; which place that was
        # is not known when they opened it themselves: from the top, then.
        return lines("open the first email", s)
    m = _BESIDE.fullmatch(said)
    if m is None and s.mail and (m := _NEXT_MAIL.fullmatch(said)):
        back = next((r for r in s.rows if r[0] != "tab" and re.match(r"back to inbox\b", plain(r[1]))), None)
        older = next((r for r in s.rows if r[0] == "button" and plain(r[1]) in (("newer", "previous") if m["way"].lower() == "previous" else ("older", "next"))), None)
        if back is not None and older is not None and not s.ran:
            return f'click {older[2]} {older[3]} "{older[1]}"\n' + _done("Opened it.")
        if not s.last_row:
            return "" if s.ran else f"say {quote('Which one? Tell me whose it is.')}\n" + _done("No other email was opened.")
        if back is not None:
            return "" if s.ran else f'click {back[2]} {back[3]} "{back[1]}"\nlook'
        if not s.ran and re.match(r"(?i)read\b", said):
            return re.sub(r"\ndone .*", "\nlook", _beside("open the one after it", s))  # and then it is read out
        s = replace(s, ran=[])
    if m is None or not s.last_row or s.ran:
        return ""
    name, x, y, role = s.last_row
    rows = sorted((r for r in s.rows if r[0] == role and abs(r[2] - x) < 60 and (role in ("row", "cell") or len(r[1].split()) > 3)), key=lambda r: r[3])
    here = next((i for i, r in enumerate(rows) if r[1] == name and abs(r[3] - y) < 30), None)
    down = m["way"].lower() not in ("above", "over", "before", "previous")
    if here is None:
        after = next((i for i, r in enumerate(rows) if r[3] > y - 15), None)
        i = after if down else (len(rows) if after is None else after) - 1
    else:
        i = here + (1 if down else -1)
    if i is None or not 0 <= i < len(rows):
        return WAIT if not rows else ""
    return f'click {rows[i][2]} {rows[i][3]} "{restraint.short(rows[i][1])}"\n' + _done("Opened it.")


def _clear(said: str, s: Screen) -> str:
    """Only where text is written: "delete everything" said to a list of files is not this."""
    if said.lower() == "scrap that text" and s.mail and not s.in_body and not s.ran and (body := _row(s, restraint.BODY)) is not None:
        return f'click {body[2]} {body[3]} "{body[1]}"\npress ctrl+a\npress delete\n' + _done("Cleared it.")
    if restraint.takes_text(s.typing, s.app) is not True or s.typing == "combobox" or s.app in ("", "explorer"):
        return ""
    if _CLEAR.fullmatch(said) or said.lower() == "scrap that text":  # what was not written just now: `TAKE_BACK` comes first
        return "press ctrl+a\npress delete\n" + _done("Cleared it.")
    if (m := _REPLACE_ALL.fullmatch(said)) and not _POINTS.fullmatch(m["what"]):
        return f"press ctrl+a\ntype {quote(m['what'])}\n" + _done("Replaced it.")
    return ""


# ------------------------------------------------------------------ searching

_ON_SITE = r"(?:on|in|at|using)\s+(?:the\s+)?(?P<site>[\w. ]{2,24}?)(?:\s+(?:website|site))?"
_SEARCH = re.compile(rf"(?:search(?:\s+up)?(?:\s+(?:for|four|4))?|look\s+up|look(?:ing)?\s+for|shop\s+for|i\s+(?:need|want)(?=\s+(?:an?|some|new)\b(?!\s+(?:help|time|minute|break)))|do\s+a\s+search\s+for)\s+(?P<what>.+?)(?:\s+{_ON_SITE})?", re.I | re.S)
_SEARCH_SITE = re.compile(r"(?:search|look\s+(?:on|in))\s+(?:on\s+|in\s+)?(?P<site>[\w. ]{2,24}?)\s+for\s+(?P<what>.+)", re.I | re.S)
_GOOGLE = re.compile(r"google\s+(?P<what>.+)", re.I | re.S)
# "Search for it", "search for the word I selected": not the words to type.
_POINTS = re.compile(r"(?:it|this|that|these|those|them|him|her|something|anything|what|whatever|the (?:same|word|name|text|title|first|last)\b.*)", re.I)
_ELSEWHERE = re.compile(r"\b(?:in|on|through)\s+(?:my|this|these|that|the|our)\s+\w+(?:\s+\w+)?$", re.I)
_WEB = frozenset({"google", "the web", "web", "the internet", "internet", "online", "my browser", "the browser", "browser", "chrome"})


_WHAT_I_COPIED = re.compile(r"search\s+(?P<site>google|youtube)\s+for\s+what\s+i\s+copied", re.I)
_COPIED = "zqcopiedzq"  # stands for what is on the clipboard, which nobody reads


def _search(said: str, s: Screen) -> str:
    if m := _WHAT_I_COPIED.fullmatch(said):
        ran = [line.replace("press ctrl+v", f'type "{_COPIED}"') for line in s.ran]
        found = _search(f"search {m['site']} for {_COPIED}", replace(s, ran=ran))
        return found.replace(f'type "{_COPIED}"', "press ctrl+v").replace(_COPIED, "it")
    site, m = "", _GOOGLE.fullmatch(said)
    if m is not None and _address("google " + plain(m["what"])):
        return ""  # "google maps"
    if m is not None:
        site, what = "google", m["what"]
    elif m := _SEARCH_SITE.fullmatch(said):
        site, what = m["site"].strip(" .").lower(), m["what"]
        if site not in _WEB and not _address(site):
            return ""  # "search the page for cats", "search my mail for the invoice"
    elif m := re.fullmatch(r"change\s+(?:the|my|this)\s+search\s+to\s+(?P<what>.+)", said, re.I | re.S):
        what = m["what"]
    elif m := _SEARCH.fullmatch(said):
        what, site = m["what"], (m["site"] or "").strip(" .").lower()  # speech puts a full stop at the end
        if site and site not in _WEB and not _address(site):
            site, what = "", said[m.start("what") :]  # "bridges in France"
    elif s.went and s.in_browser and (there := _FIND_THERE.fullmatch(said)) and _NOT_LOOKED_UP.match(there["what"]) is None:
        m, what = there, there["what"]  # "go on wikipedia and find octopuses"
    if m is None:
        return ""
    what = what.strip().strip('"').rstrip(".!?").strip()
    what = re.sub(r"(?i)\s+(?:on|in)\s+(?:here|this\s+(?:site|website|page|channel))$", "", what)
    what = re.sub(r"(?i)(?<=\S)\s+instead$", "", what)  # "search for bees instead"
    what = re.sub(r"(?i)(?<=\S)(?<!out)(?<!over)(?<!up)(?<!hello)(?<!hi)\s+there(?:\s+(?:as\s+well|too|also))$|(?<=\w\w\w)\s+as\s+well$", "", what)  # "... and search for volcanoes there as well"
    if s.went:
        what = re.sub(r"(?i)(?<=\w\w\w)(?<!out)(?<!over)(?<!hello)\s+there$", "", what)
    if not what or len(what) > 200 or _POINTS.fullmatch(what) or (not site and _ELSEWHERE.search(what)):
        return ""
    if what.lower().startswith(("for ", "up ")):
        what = what.split(" ", 1)[1]
    if re.match(r"(?:look(?:ing)?|shop) for\b|i (?:need|want)\b", said, re.I):
        if re.match(r"i ", said, re.I) and not _SHOP.search(s.title):
            return ""
        if not s.in_browser or _box(s) is None and not s.went:
            return ""  # "look for my file"
        what = re.sub(r"^(?:an?|some|any)\s+", "", what, flags=re.I)
    over = _done(f"Searched for {what}.")
    if s.typed(what):
        return over
    if site in _WEB:
        if not s.in_browser:
            return "" if any(line.startswith("type ") for line in s.ran) else _browser_first(s)
        address = what if not restraint.is_address(what) else "google.com/search?q=" + what
        return "\n".join([*_enter(address), over])
    if site:
        address = _address(site)
        if not _on_site(address, site, s):
            coming = s.went.split("/")[0] == address.split("/")[0] and not s.ran and re.match(rf"(?:loading|new tab|untitled|about:blank|{re.escape(address.split('/')[0])})(?:\W|$)", s.title.strip(), re.I)
            if s.typed(address) or coming:
                return WAIT  # still loading; when it takes too long the model takes a look
            if not s.in_browser:
                return "" if s.ran else _browser_first(s)
            return "\n".join([*_enter(address), "look"])
    box = _box(s)
    if box is None:
        if site or (s.went and s.in_browser and s.went.split("/")[0] not in ("google.com", "bing.com")):
            return WAIT  # the page that was opened just before this: its own box
        opens = [
            r for r in s.rows
            if r[0] in restraint._PRESSABLE and re.fullmatch(r"(?:open |show )?search(?: button| bar| box| the site| this site)?", plain(r[1]))
        ]
        if s.in_browser and s.typing in ("field", "combobox") and s.ran:
            return "\n".join([f"type {quote(what)}", "press return", over])
        if s.in_browser and opens and not s.ran:  # the box comes when its button is pressed
            return f'click {opens[0][2]} {opens[0][3]} "{opens[0][1]}"\nlook'
        if s.in_browser:
            return "\n".join([*_enter(what if not restraint.is_address(what) else "google.com/search?q=" + what), over])
        return "" if s.ran else _browser_first(s)
    _, name, x, y = box
    return "\n".join([f'click {x} {y} "{name}"', f"type {quote(what)}", "press return", over])


_THE_X_ONE = re.compile(r"(?:(?:open|click(?:\s+on)?|go\s+(?:to|on)|press|pick|choose|take|show\s+me|get\s+me)\s+(?:up\s+)?)?the\s+(?P<what>(?!(?:first|second|third|fourth|fifth|last|next|other|same|top|right|wrong)\b)[\w'.-]+(?:\s[\w'.-]+){0,2}?)\s+(?:one|result|link|(?P<page>page|article))", re.I)
_RESULTS = re.compile(r"\b(?:google search|bing|duckduckgo|yahoo search|search results)\b", re.I)


def _the_x_one(said: str, s: Screen) -> str:
    """"Open the Wikipedia one" among what a search found."""
    m = _THE_X_ONE.fullmatch(said)
    if m is None or not s.in_browser or s.mail or s.ran:
        return ""
    want = restraint.words(m["what"])
    fits = [r for r in s.rows if r[0] in ("link", "picture link", "button" if _RESULTS.search(s.title) else "link") and want and want <= restraint.words(r[1]) and len(r[1].split()) < 30]
    if m["page"]:
        fits = [r for r in fits if plain(r[1]) == plain(m["what"])]
        if len({plain(r[1]) for r in fits}) != 1:
            return ""
    if not fits:
        empty = re.fullmatch(r"(?i)(?:new tab|google|bing|duckduckgo|yahoo)(?:\s+[-\u2013\u2014|]\s.*)?", s.title.strip()) is not None
        return WAIT if s.went or empty or not any(r[0] == "link" for r in s.rows) else ""
    if len({plain(r[1]) for r in fits}) > 1 and _RESULTS.search(s.title) is None:
        return ""
    first = min(fits, key=lambda r: (r[3], r[2]))
    return f'click {first[2]} {first[3]} "{restraint.short(first[1])}"\n' + _done(f"Opened the {m['what']} one.")


_NTH_RESULT = re.compile(
    r"(?:open|click(?:\s+on)?|go\s+(?:to|on)|press|pick|choose|try|show\s+me)\s+(?:the\s+)?(?:very\s+)?(?P<n>\w+)\s+(?:(?:search\s+)?result|link|one|page|site|website)(?:\s+(?:that\s+)?(?:comes\s+up|(?:in|on|from)\s+(?:the\s+)?(?:list|page|google|results|search)))?", re.I
)
_SITE_IN_NAME = re.compile(r"(?:https?://|\bwww\.|\b[\w-]+\.(?:com|org|net|edu|gov|io|co|uk|us|info|tv|app|dev|ca|au|de|fr|il)\b)", re.I)


def _nth_result(said: str, s: Screen) -> str:
    """"Click the first result": what a search found names its site, the
    links around it do not."""
    m = _NTH_RESULT.fullmatch(said)
    i = None if m is None else -1 if m["n"].lower() == "last" else 0 if m["n"].lower() == "top" else restraint._NTH.get(m["n"].lower())
    if i is None or not s.in_browser or s.ran:
        return ""
    if (re.search(r"(?i)\bresult\b", said) or re.match(r"(?i)loading\b|untitled\b", s.title)) and not any(r[0] in ("link", "picture link") for r in s.rows):
        return WAIT  # the search was only just made
    if re.match(r"(?i)loading\b", s.title):
        return WAIT
    if _RESULTS.search(s.title) is None:
        return ""
    box = _box(s)
    fits = {plain(r[1]): r for r in sorted(s.rows, key=lambda r: -r[3]) if r[0] == "link" and _SITE_IN_NAME.search(r[1]) and len(r[1].split()) > 1 and (box is None or r[3] > box[3] + 20)}
    found = sorted(fits.values(), key=lambda r: r[3])
    if not -len(found) <= i < len(found):
        return ""
    return f'click {found[i][2]} {found[i][3]} "{restraint.short(found[i][1])}"\n' + _done("Opened it.")


def _on_site(address: str, name: str, s: Screen) -> bool:
    if not s.in_browser:
        return False
    title = plain(s.title)
    return plain(name) in title or plain(address.split(".")[-2] if "." in address else address) in title


def _box(s: Screen) -> Shown | None:
    """The one search box of the page or the app in front."""
    fits = [
        r for r in s.rows
        if r[0] in ("field", "combobox") and re.search(r"\b(?:search|find|what do you want to (?:play|listen))\b", r[1], re.I)
        and not restraint._BAR.search(r[1]) and not restraint._NOT_THE_BOX.search(r[1])
    ]
    if len(fits) > 1:  # "Search" next to "Search in this playlist": the page's own is the plain one, higher up
        plainest = [r for r in fits if len(plain(r[1]).split()) <= 2] or fits
        fits = sorted(plainest, key=lambda r: r[3])[:1]
    return fits[0] if fits else None


# -------------------------------------------------------------------- writing

_WRITE = re.compile(r"(?P<verb>type|write|jot|note|put|enter)(?:\s+(?:down|out|in))?\s*[:,]?\s+(?P<text>.+)", re.I | re.S)
# "Write a poem", "write my name", "write three reasons": words about the
# text, not the text itself.
# "Write how are you" is a question to write, "write how it works" is not.
_ABOUT_TEXT = re.compile(
    r"^(?!(?:how|why|when|where)\s+(?:are|is|was|were|do|does|did|don'?t|can|could|will|would|should|have|has|am|about\s+(?:we|you|i))\b|(?:what|who)\s+(?:are|do|did|time|day|were)\s+(?:you|we|they|is|are|do|can|should)\b)"
    r"(?:an?|the|some|my|me|us|it|its|this|that|these|those|something|anything|another|one|two|three|four|five|six|seven|eight|"
    r"nine|ten|\d+|more|about|to|for|back|your|his|her|their|our|here|there|what|whatever|everything|all|each|every|in|on|down|"
    r"whether|how|why|who|code|instructions|directions|notes|ideas|reasons|facts)\b"
    r"|\babout\b|\b(?:in|into|on|at|under|below|above|next to|after|before)\s+(?:the|my|this|that)\s+(?:\w+\s+)?"
    r"(?:box|field|bar|document|doc|note|notes|notepad|file|page|list|line|cell|slide|title|column|row|end|top|bottom)\b",
    re.I,
)
_NOT_TEXT = re.compile(r"\b(?:poem|story|essay|paragraph|summary|haiku|song|joke|recipe|sentence|letter|e-?mail|reply|message)\b", re.I)


_LIST_WITH = re.compile(r"(?:write|make|type|create|start)(?:\s+(?:me|down))?\s+(?:a|my)\s+(?:\w+\s+){0,2}list\s+(?:with|that\s+(?:has|says)|:)\s*(?P<items>.+)", re.I | re.S)


_IN_CAPITALS = re.compile(r"(?P<a>.+?)\s*,?\s+(?:in|with|all\s+in)\s+(?:all\s+)?(?P<how>caps|capitals|capital\s+letters|upper\s*case|big\s+letters|lower\s*case|small\s+letters)(?:\s+letters)?", re.I | re.S)


_NO_WAIT = re.compile(r"(?P<a>.+?)\s*[,.]?\s+(?:no[\s,]+wait|wait[\s,]+no|scratch\s+that|no[\s,]+i\s+mean|i\s+mean(?=,))[\s,]+(?P<b>.+)", re.I | re.S)
_KINDS = (
    re.compile(r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|tomorrow|today|tonight", re.I),
    re.compile(r"jan\w*|feb\w*|march|april|may|june|july|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*", re.I),
    re.compile(r"\d[\d:.,]*|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|noon|midnight|\w+teen|\w+ty", re.I),
)


# "Tuesday, no, hang on, that's the bins, Wednesday any time"
_HANG_ON = re.compile(
    r"(?P<a>.*?)\b(?P<x>\w+)\s*(?:[,.]?\s+no\s*,?\s+(?:(?:hang|hold)\s+on|wait)|,?\s+(?:(?:hang|hold)\s+on|wait))\s*[,.]?\s+(?:no\s*,?\s+)?(?:(?:that's|that\s+is|it's|that\s+was)\s+(?:the\s+|my\s+|when\s+\S+\s+)?(?!(?:mon|tues|wednes|thurs|fri|satur|sun)day)\w+\s*[,.]?\s+)?(?P<b>(?P<y>\w+)\b.*)", re.I | re.S
)


_DIGIT = {"oh": "0", "o": "0", "nought": "0", "naught": "0", **{w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine".split())}}
_A_NUMBER = re.compile(rf"\b(?:(?:double|triple|treble)\s+)?(?:{'|'.join(_DIGIT)})(?:[\s,-]+(?:(?:double|triple|treble)\s+)?(?:{'|'.join(_DIGIT)})){{4,}}\b", re.I)


def in_digits(text: str) -> str:
    """"Oh seven seven double oh nine double oh one two three": a phone number
    is written in digits. Five of them with an "oh" or a "double" among them,
    or seven; "one two three" stays as it is."""

    def digits(m: re.Match) -> str:
        out, by = "", 1
        for w in re.findall(r"[a-z]+|,", m[0].lower()):
            if w == ",":
                out += " "
            elif w in ("double", "triple", "treble"):
                by = 2 if w == "double" else 3
            else:
                out, by = out + _DIGIT[w] * by, 1
        said = sum(c.isdigit() for c in out)
        return out if said >= 7 or said >= 5 and re.search(r"\b(?:double|triple|treble|oh|o|nought|zero)\b", m[0], re.I) else m[0]

    return _A_NUMBER.sub(digits, text)


def put_right(text: str) -> str:
    """"The bus leaves at eight, no wait, at nine" as it is meant to be written."""
    if (m := _HANG_ON.fullmatch(text)) and any(k.fullmatch(m["x"]) and k.fullmatch(m["y"]) for k in _KINDS):
        return m["a"] + m["b"]
    m = _NO_WAIT.fullmatch(text)
    if m is None:
        return text
    a, b = m["a"].split(), m["b"].split()
    first = b[0].strip(".,!?").lower()
    if len(b) > 1:
        at = next((i for i in range(len(a) - 1, max(-1, len(a) - 8), -1) if a[i].strip(".,!?").lower() == first), None)
        if at is not None:
            return " ".join([*a[:at], *b])
    kind = next((k for k in _KINDS if k.fullmatch(first)), None)
    at = next((i for i in range(len(a) - 1, -1, -1) if kind and kind.fullmatch(a[i].strip(".,!?"))), None)
    return " ".join([*a[:at], *b, *([] if len(b) > 1 else a[at + 1 :])]) if at is not None else text


# Drawn there, not typed; or only the place for it.
_ON_MY_SCREEN = re.compile(r"\s(?:(?:on|across|over)\s+(?:my|the)\s+screen|(?:under(?:neath)?|below|beneath|above|beside|next\s+to|before|after)\s+(?:it|that|this))\W*$", re.I)


_IN_THE_BODY = re.compile(
    r"(?P<all>\S.*?)\s+(?:in|into|to)\s+the\s+(?:body|message(?:\s+body)?|e-?mail(?:\s+body)?|main\s+(?:text|part|body)|text\s+(?:box|area)|note|notepad|document)(?:\s+of\s+the\s+(?:e-?mail|message))?", re.I | re.S
)


def _write(said: str, s: Screen) -> str:
    if _WRITE_AGAIN.fullmatch(said):
        return ""  # the line that is there, not the words "it again"
    if (m := _LIST_WITH.fullmatch(said.rstrip(" .!"))) and not s.app and not _ABOUT_TEXT.search(m["items"]):
        # Nothing to write in is open: a new note.
        return 'press win\ntype "notepad"\npress return\nlook' if not s.ran else WAIT
    if m and s.app == "notepad" and s.typed("notepad") and s.typing not in ("document", "field"):
        return WAIT  # it was only just opened
    if m and not s.mail and s.typing == "document" and not s.in_browser:
        items = [w.strip() for w in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", m["items"]) if w.strip()]
        text = "\n".join(items)
        if len(items) > 1 and len(text) < 300 and text.replace("\n", "").isprintable() and not _ABOUT_TEXT.search(m["items"]):
            return _done("Written.") if s.typed(text) else f"type {quote(text)}\n" + _done("Written.")
    m, start = _WRITE.fullmatch(said), ""
    if m is not None and (inside := _IN_THE_BODY.fullmatch(said.rstrip(" ."))) and (s.mail or s.typing in ("document", "field")):
        # "Type hi Tom in the body": where it goes is no part of it.
        body = _row(s, restraint.BODY) if s.mail and not s.in_body and not s.ran else None
        if s.mail and not s.in_body and body is None:
            return ""
        said, start = inside["all"], f'click {body[2]} {body[3]} "{body[1]}"\n' if body else ""
        m = _WRITE.fullmatch(said)
    if m is None or s.mail and not s.in_body and not start or _ON_MY_SCREEN.search(m["text"]):
        return ""
    literal = re.match(r"\w+(?:\s+(?:down|out|in))?\s*[:,]", said) is not None  # "Write, the bus leaves at nine"
    text = put_right(m["text"].strip())
    quoted = re.fullmatch(r'["\u201c](.+)["\u201d]', text, re.S)
    if quoted:
        text = quoted[1]
    elif literal:
        text = re.sub(r"(?<=\w)\.$", "", text) if text.count(".") == 1 else text
    elif m["verb"].lower() in ("put", "enter", "note", "jot"):
        return ""
    elif _ABOUT_TEXT.search(text) or (m["verb"].lower() == "write" and _NOT_TEXT.search(text)):
        return ""
    elif text.count(".") == 1 and text.endswith(".") and not re.search(r"[?!,;:]", text):
        text = text[:-1]  # speech ends in a full stop, a note does not
    if not quoted:
        text = in_digits(text)
    if m2 := _IN_CAPITALS.fullmatch(text):
        text = m2["a"].upper() if re.match(r"cap|upper|big", m2["how"], re.I) else m2["a"].lower()
    if not text or len(text) > 900 or "\n" in text or not text.isprintable():
        return ""
    if not quoted:
        text = spoken_marks(text)
    if "\n" in text and not (s.in_body or not s.in_browser and s.typing == "document"):
        return ""  # Return in a chat or a search box sends it
    if s.typed(text) or s.typed(" " + text):
        return _done("Written.")
    if start:
        return f"{start}press ctrl+end\ntype {quote(text)}\n" + _done("Written.")
    if restraint.takes_text(s.typing, s.app) is not True:
        return ""
    if s.in_body or not s.in_browser and (s.typing == "document" or s.app == "notepad"):
        text = s.next_to(text)
    return f"type {quote(text)}\n" + _done("Written.")


SEARCHED_SITE = re.compile(r"\b(?:YouTube|Google|Amazon|eBay|Wikipedia|Bing|Netflix|Spotify|Pinterest)\b")
_SHOP = re.compile(r"\b(?:amazon|ebay|walmart|target|etsy|best buy|costco|home depot|ikea|aliexpress|temu|shein|shop|store|market)\b", re.I)
_TYPE_ENTER = re.compile(r"(?:type|write|enter|put)(?:\s+in)?\s+(?P<what>.+?)\s*,?\s+(?:and|then|and\s+then)\s+(?:press|hit)\s+(?:enter|return)", re.I | re.S)


_IN_THE_BOX = re.compile(r"(?:type|write|enter|put)\s+(?P<what>\S.*?)\s+in(?:to)?\s+the\s+search\s+(?:box|bar|field)", re.I)


_IN_THE_BAR = re.compile(r"(?:type|write|enter|put)\s+(?P<what>\S.*?)\s+in(?:to)?\s+the\s+address\s+bar", re.I)


def _type_enter(said: str, s: Screen) -> str:
    if (m := _IN_THE_BOX.fullmatch(said)) and not s.ran and (box := _box(s)) is not None:
        return f'click {box[2]} {box[3]} "{box[1]}"\ntype {quote(m["what"])}\n' + _done("It is in the box.")
    if (m := _IN_THE_BAR.fullmatch(said)) and s.in_browser and not s.ran:
        return f"press ctrl+l\ntype {quote(m['what'])}\n" + _done("It is in the address bar.")
    m = _TYPE_ENTER.fullmatch(said)
    if m is None or len(m["what"]) > 300 or s.typed(m["what"]):
        return ""
    lines_ = [f"type {quote(m['what'])}", "press return", _done("Done.")]
    if restraint.takes_text(s.typing, s.app) is True:
        return "\n".join(lines_)
    box = _box(s)
    return "\n".join([f'click {box[2]} {box[3]} "{box[1]}"', *lines_]) if box is not None else ""


_FOLDER = re.compile(r"(?:open|show\s+me|go\s+to|find)\s+(?:up\s+)?(?:my|the)\s+(?P<name>.+?)\s+(?:folder|file|document)", re.I)


def _folder(said: str, s: Screen) -> str:
    """A folder or a file that no window shows: it may lie on the desktop."""
    m = _FOLDER.fullmatch(said)
    if m is None or not s.app or s.app == "explorer" or s.ran:
        return ""
    name = restraint.words(m["name"])
    return "" if any(name & restraint.words(r[1]) for r in s.rows) else "press win+d\nlook"


_ADD = re.compile(
    r"(?:(?:add|put)|(?:write|jot|stick|note)(?:\s+down)?(?=.*\blist$))\s+(?P<what>.+?)\s+(?:to|on|onto|in|at)\s+(?:the\s+(?:very\s+)?(?:end|bottom)\s+of\s+)?(?:the|my|this|that)\s+(?:\w+\s+)?(?P<where>list|notes?|file|document)", re.I
)


def _add_to_list(said: str, s: Screen) -> str:
    """"Add milk and eggs to the list" with that list open in an editor."""
    m = _ADD.fullmatch(said.rstrip(" .!?"))
    if m is None or s.typing != "document" or s.in_browser or s.mail or s.ran or _ABOUT_TEXT.search(m["what"]):
        return ""
    what = m["what"].strip(' "')
    items = [what]
    if m["where"].lower() == "list":
        items = [w for w in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", what) if w]
    if not items or len(what) > 300 or not what.isprintable():
        return ""
    return "\n".join(["press ctrl+end", "press return", f"type {quote(chr(10).join(items))}", _done(f"Added {what}.")])


# "Add eggs", said to a text that is being written: one more line of it.
_ADD_ITEM = re.compile(r"(?:(?:also|and|now|then)\s+)*(?:add|put(?:\s+down)?)\s+(?P<what>(?!(?:it|this|that|them|these|those|more|some\s+(?:more|text|words|space))\b)\S+(?:\s+\S+){0,4}?)(?:\s*,?\s+(?:too|as\s+well|also))?", re.I)
_A_PART = re.compile(
    r"\b(?:pictures?|images?|photos?|videos?|tables?|titles?|pages?|slides?|headers?|headings?|footers?|links?|charts?|shapes?|lines?|paragraphs?|sentences?|words?|spaces?|"
    r"comments?|bullets?|columns?|rows?|poems?|story|joke|numbers?|date|time|signature|emoji|borders?|colou?r|before|after|between|under|above|top|bottom|end|start|beginning|to|in|on)\b", re.I
)


_NO_ITEM = re.compile(r"\b(?:away|up|down|back|aside|louder|quieter|off|bold|italics?|underlin\w*|volume|sound|music|window)\W*$", re.I)


def _add_item(said: str, s: Screen) -> str:
    m = _ADD_ITEM.fullmatch(said)
    if m is None or s.in_browser or s.mail or s.ran or not (s.typing == "document" or (s.app, s.typing) == ("notepad", "field")):
        return ""
    if _A_PART.search(m["what"]) or _ABOUT_TEXT.search(m["what"]) or not m["what"].isprintable():
        return ""
    if _NO_ITEM.search(m["what"]) or _named(re.sub(r"(?i)\s+(?:and|,).*", "", m["what"]))[1] in APPS:
        return ""  # "put notepad away", "put the volume up", "add bold"
    if re.match(r"(?i)(?:because|but|so|since|unless|until|although|though|if|when|while|which|or)\s+\w", m["what"]):  # it goes on with what is there
        return f"press ctrl+end\ntype {quote(' ' + m['what'])}\n" + _done(f"Added {m['what']}.")
    items = [w for w in re.split(r"\s*,\s*(?:and\s+)?(?:then\s+)?|\s+and\s+(?:then\s+)?", m["what"].strip(' "')) if w]
    return "\n".join(["press ctrl+end", "press return", f"type {quote(chr(10).join(items))}", _done(f"Added {m['what']}.")])


_BACK_UP = re.compile(r"(?:bring|put|get|pull)\s+(?:it|that|the\s+window|this)\s+back(?:\s+up)?|(?:restore|un-?minimi[sz]e|reopen)\s+(?:it|that|the\s+window)|(?:open|show)\s+(?:it|that|the\s+window)\s+(?:back\s+up|again)", re.I)


def _back_up(said: str, s: Screen) -> str:
    """"Bring it back", after a window was minimized."""
    if _BACK_UP.fullmatch(said) is None or not s.minimized or s.ran or s.minimized not in [app.lower().removesuffix(".exe") for app, _ in s.windows]:
        return ""
    name = next((n for n, exes in APPS.items() if s.minimized in exes), s.minimized)
    return "\n".join([*_bring(name, s), _done("It is back.")])


_MAY_GO_ON = frozenset("photos pictures email mail music videos documents downloads files folder calendar messages".split())


def closed(task: str) -> bool:
    """A request that is whole as it stands ("go to wikipedia", "turn on the
    captions"): it can start in the first short quiet, and what comes after
    it ("... and search for bridges") is a step more."""
    said = bare(task).rstrip(" .!")
    if not said or not said.isascii():
        return False
    last = parts(said)[-1].rstrip(" .!")
    if _volume(last) or _FULL.fullmatch(last) or _UNFULL.fullmatch(last):
        return True
    if m := _SWITCH.fullmatch(last):
        name = _named(m["what"] or m["what2"] or m["what3"])[1]
        name = _ALSO_CALLED.get(name, plain(name))
        return name in _IN_WINDOWS or name in _ALSO_CALLED.values()
    m = _BACK_TO.fullmatch(last) or _GO_TO.fullmatch(last) or _OPEN.fullmatch(last)
    if m is None:
        return False
    name = _named(m[1])[1]
    if name in _MAY_GO_ON:
        return False  # "open the email ... from Dana"
    known = [*SITES, *APPS]
    # Not "google" (docs), "microsoft" (word).
    return name in known and not any(other.startswith(name + " ") for other in known if name != "youtube")  # YouTube Music is the rare one


# ----------------------------------------------------------------------- mail

_WHO = rf"(?P<to>\S+@[^\s,;]+|(?i:{_AT_DOT})|[A-Za-z][\w'-]*(?:\s+[A-Z][\w'-]*)?)"
_NEW_MAIL = re.compile(
    rf"(?i:(?:(?:(?:send|write|compose)\s+)?(?:an?\s+)?(?:new\s+)?(?:e-?mail|mail|message)|write)\s+to|e-?mail(?=\s+(?:\S+@|{_AT_DOT})))\s+{_WHO}"
    r"(?:\s*,?\s+(?:with\s+(?:the\s+|a\s+)?|(?:the\s+)?)subject\s+(?:line\s+)?(?:of\s+|is\s+)?(?P<subject>.+?))?"
    r"\s*,?\s+(?:and\s+)?(?:(?:just|then|please)\s+)*(?:saying|say|that\s+says|that|write|with\s+the\s+(?:message|text|words))\s+(?:that\s+)?(?P<body>.+)"
    rf"|(?i:e-?mail)\s+(?P<to2>\S+@[^\s,;]+|(?i:{_AT_DOT})|[A-Z][\w'-]*)\s+(?:that|saying|and\s+say)\s+(?:that\s+)?(?P<body2>.+)",
    re.S,
)
# "Send Dana an email about the school trip"
_THEM_ABOUT = re.compile(rf"(?:send|write|drop|shoot|compose|do)\s+(?P<who>\S+@[^\s,;]+|{_AT_DOT}|(?!(?:me|us|my|our|your|an?|the|it|this|that|out|up|him|her|them|new)\b)[a-z][\w'-]*(?:\s+(?!an?\b)[a-z][\w'-]*)?)\s+an?\s+(?:quick\s+|short\s+|new\s+)?(?:e-?mail|mail|message)\s+(?:about|regarding)\s+(?P<topic>\S.*)", re.I | re.S)
_MAIL_ABOUT = re.compile(
    rf"(?i:(?:(?:send|write|compose|draft|start|make|do)\s+)?(?:an?\s+)?(?:new\s+)?(?:e-?mail|mail|message)\s+to|write\s+to|e-?mail(?=\s+(?:\S+@|{_AT_DOT})))\s+{_WHO}\s+(?:about|regarding)\s+(?P<topic>.+?)"
    r"(?:\s*,?\s+(?:(?:but|and|just)\s+)*(?:do\s+not|don'?t)\s+send(?:\s+(?:it|this|that))?(?:\s+(?:yet|now))?)?",
)
_REPLY = re.compile(
    r"(?:reply|respond|answer|write\s+back|get\s+back)(?:\s+to\s+(?:it|this|that|him|her|them|(?:this|the)\s+(?:e-?mail|message)"
    r"|(?P<who>(?!(?:the|my|a|an|all|every)\b)[a-z][\w'-]*)(?=\s*,?\s+(?:and\s+)?(?:say|tell|that)\w*\b)))?\s*[,:]?\s+"
    r"(?:(?:that|saying|(?:and\s+)?say(?:\s+that)?|(?:and\s+)?tell(?:ing)?\s+(?:him|her|them)(?:\s+that)?|with|by\s+saying)\s+)?(?P<body>.+)"
    r"|tell\s+(?P<who2>(?!me\b|us\b|the\b|my\b)[a-z][\w'-]*)\s+(?:that\s+)?(?P<body2>(?:i|i'm|i'll|i've|i'd|we|we're|we'll|it|it's|yes|no|thanks?|thank|happy|sorry|the|my|our|there|to|that|that's|this|you|you're|today|tonight|tomorrow|next|no|not|ok|okay|great|can|could|sure|(?:mon|tues|wednes|thurs|fri|satur|sun)days?(?:'s)?|\d+)\b.+)",
    re.I | re.S,
)
# Words about the answer, or about somebody ("telling her he is late"): the model puts them right.
_NOT_THE_WORDS = re.compile(
    r"^(?:to|for|about|politely|nicely|the|an?|yes or no|something|this|it|him|her|them|that)\b|\b(?:he|she|they)(?:'s|'re)?\b|(?<!how )(?<!what )\babout\b|\bdon'?t send\b|\bwithout sending\b",
    re.I,
)


# "Reply all", "reply later", "reply in French": no words to send yet.
_NO_WORDS = re.compile(r"(?:to\s+)?(?:all|everyone|everybody|later|tomorrow|tonight|now|soon|again|quickly|back|in\s+(?:english|french|german|spanish|italian|hebrew|dutch|portuguese|russian|yiddish))\W*", re.I)
_REPLY_ALL = re.compile(r"(?:reply|respond|answer|write\s+back)\s+(?:to\s+)?(?:all|everyone|everybody)(?:\s+of\s+them)?(?:\s*,?\s+(?:and\s+)?(?:saying|say|that|with|tell\s+them)\s+(?:that\s+)?(?P<body>.+))?", re.I | re.S)
_ABOUT_SOMEBODY = re.compile(
    r"^(?:to|for|about|something|anything)\b|\b(?:he|she|they)(?:'s|'re)?\b|\babout (?:it|that|this|the)\b|\bdon'?t send\b|\bwithout sending\b", re.I
)


_OPEN_MAIL = re.compile(
    r"(?:open(?:\s+up)?|show(?:\s+me)?|click(?:\s+on)?|get(?:\s+me)?|pull\s+up|bring\s+up|go\s+to)\s+(?:the|that|my)\s+(?:e-?mail|mail|message|one)\s+(?P<how>from|about)\s+(?:the\s+|my\s+)?(?P<what>[\w'&.-]+(?:\s[\w'&.-]+){0,3})", re.I
)


def _open_mail(how: str, what: str, s: Screen) -> str:
    """The one mail in the list that is from them, or about it."""
    meant = restraint.words(what)
    listed = [r for r in s.rows if r[0] in ("button", "link", "row") and "," in r[1] and len(r[1].split()) > 1]
    fits = [r for r in listed if meant and meant <= restraint.words(r[1])]
    if how == "from":  # who sent it stands first: "unread, Dana, Thursday"
        fits = [r for r in fits if meant <= restraint.words(re.sub(r"(?i)^(?:un)?read\s*,\s*", "", r[1]).split(",")[0])]
    if len(fits) != 1:
        return ""
    return f'click {fits[0][2]} {fits[0][3]} "{restraint.short(fits[0][1])}"\n' + _done(f"Opened the email {how} {what}.")


_SEND_IT = re.compile(r"(?:(?:ok(?:ay)?|now|and|yes|alright)[\s,]+)*(?:send|submit)(?:\s+(?:it|this|that|(?:the|my|this|that)\s+(?:e-?mail|mail|message|reply)))?(?:\s+(?:off|now|please|away))*", re.I)
SEND_IT = _SEND_IT
_BLANK_MAIL = re.compile(r"(?:write|compose|start|open|create|make|begin|draft|new)\s*(?:me\s+)?(?:an?\s+)?(?:new\s+|blank\s+|empty\s+)*(?:e-?mail|mail|message|draft)", re.I)


# "... but don't send it yet, I want to read it first": what comes after is no part of the letter.
_NOT_YET = re.compile(
    r"\s*[,.;]?\s+(?:(?:but|and|just|please)\s+)*(?:do\s+not|don'?t)\s+(?:actually\s+)?send(?:\s+(?:it|this|that))?(?:\s+(?:off|yet|now|right\s+away|right\s+now))*(?:\s*[,.;]\s.*|\s+(?:until|till|because|so|before)\b.*)?\W*$", re.I | re.S
)


# "Get a reply started, but leave it blank": the words are theirs to write.
START_REPLY = re.compile(
    r"(?:(?:start|begin|open|set\s+up)\s+(?:me\s+)?(?:up\s+)?(?:a|an\s+empty|a\s+blank|the|my)\s+(?:new\s+)?reply|(?:get|have)\s+(?:me\s+)?(?:a|the|my)\s+reply\s+(?:started|open|ready|going|set\s+up)"
    r"|(?:hit|press|click)\s+(?:on\s+)?reply|reply)(?:\s+to\s+(?:it|this|that|her|him|them|(?:this|that|the)\s+(?:e-?mail|mail|message|one)|(?P<who>[A-Z][\w'-]*)))?(?:\s+(?:saying|with)\s+nothing(?:\s+in\s+it)?)?"
    r"(?:\s*,?\s+(?:(?:but|and|just)\s+)*(?:leave|keep)\s+it\s+(?:blank|empty|open)\b.*)?", re.I | re.S
)
_ALSO_TO = re.compile(
    rf"(?:add|put|include|cc|copy(?:\s+in)?)\s+(?P<to>\S+@[^\s,;]+|{_AT_DOT})(?:\s+(?:to|on|in|into)\s+(?:this|it|that|the)(?:\s+(?:e-?mail|message|list|recipients|to(?:\s+(?:box|field|line))?))?)?(?:\s*,?\s+(?:as\s+well|too|also))?", re.I
)
_AWAY = re.compile(r"(?P<do>delete|remove|trash|bin|ditch|scrap|toss|chuck|throw|archive|get\s+rid\s+of|put)\s+(?:out\s+|away\s+)?(?:it|this|that)(?:\s+(?:one|e-?mail|mail|message))?(?:\s+(?:out|away|in\s+the\s+(?:trash|bin)))?", re.I)
_MAIL_SEARCH = re.compile(r"(?:search|look|go)\s+(?:in|through\s+)?\s*(?:my|the|our)\s+(?:e-?mails?|mail|inbox|messages)\s+for\s+(?:the\s+word\s+)?(?P<what>\S.*)", re.I)
_MAILS_ABOUT = re.compile(
    r"(?:(?:can|could)\s+you\s+)?(?:find|look\s+for|search\s+for|show|get|bring\s+up|see)\s+(?:me\s+)?(?:(?:anything|everything|whatever)(?:\s+(?:i\s+(?:got|have)|that\s+(?:came|is)|there\s+is))?|(?:all\s+(?:of\s+)?)?(?:(?:the|my|any)\s+)?(?:e-?mails|messages|mail))"
    r"\s+(?:from|about|to\s+do\s+with|on)\s+(?:the\s+|my\s+)?(?P<what>\S.*)", re.I
)
_SEE_MAIL = re.compile(r"(?:open|check|show\s+me|go\s+to)\s+(?:my|the)\s+(?:e-?mails?|mail)", re.I)
_MAIL_ONE = re.compile(r"(?P<do>delete|archive|remove|trash|bin|ditch|toss|chuck(?:\s+out)?|throw\s+(?:out|away)|get\s+rid\s+of)\s+the\s+(?P<what>(?!(?:first|second|third|fourth|fifth|last|next|top|other|same|open|old|new)\b)\S.*?)\s+one", re.I)
_MAIL_EMPTY = re.compile(
    rf"(?i:(?:(?:send|write|compose|start|open|make|create|begin|do)\s+)?(?:an?\s+)?(?:new\s+)?(?:e-?mail|mail|message)\s+to)\s+(?P<to>\S+@[^\s,;]+|(?i:{_AT_DOT})|[A-Z][\w'-]*)"
    r"(?i:\s*,?\s+(?:with\s+(?:the\s+|a\s+)?|(?:the\s+)?)subject\s+(?:line\s+)?(?:of\s+|is\s+)?(?P<subject>(?:(?!\bsaying\b|\bthat\s+says\b|\band\s+say\b|\bbody\b|\bmessage\b|(?:,|\band)\s+(?:and\s+)?(?:then\s+)?(?:ask|tell|say|let|thank|remind|invite|write|wish)\b).)+))?", re.S
)


# "Type jo at example dot com in the To box"
_IN_THE_FIELD = re.compile(rf"(?:type|write|put|enter)\s+(?:in\s+)?(?P<to>\S+@[^\s,;]+|{_AT_DOT})\s+(?:in|into|on|to)\s+(?:the\s+)?(?P<f>to|bcc|cc|recipients?)(?:\s+(?:box|field|line|bar))?", re.I)


def _another_wrote(who: str, s: Screen) -> bool:
    """The open mail says who it is from, and it is not them."""
    if who.lower() in ("him", "her", "them", "everyone", "everybody"):
        return False
    texts = [r[1] for r in s.rows if r[0] not in ("tab", "taskbar", "field", "combobox")]
    return not any(re.search(rf"\b{re.escape(who)}\b", t, re.I) for t in [s.title, *texts]) and any(
        re.search(r"\S@\S+\.\w", t) and re.search(r"[A-Z]\w+", t) or re.match(r"(?i)(?:from|reply to)\s+[A-Z]", t) for t in texts
    )


# "Change the subject to site visit", with the email open
NEW_SUBJECT = re.compile(
    r"(?:change|set|make|edit|fix|switch|turn|rename|call)\s+the\s+subject(?:\s+line)?\s+(?:(?:to(?:\s+(?:say|be|read))?|so\s+(?:that\s+)?it\s+(?:says|reads)|into|as)\s+)?(?P<a>\S.*)"
    r"|(?:put|write|type|use)\s+(?P<b>\S.*?)\s+(?:as|for|in|into)\s+the\s+subject(?:\s+line)?"
    r"|the\s+subject(?:\s+line)?\s+(?:should|has\s+to|needs\s+to|must)\s+(?:be|say|read)\s+(?P<c>\S.*)", re.I
)
_NOT_WORDS = re.compile(r"(?:some\s?thing|any\s?thing|nothing|blank|empty|shorter|longer|better|clearer|nicer|less|more|a\s+bit|bold|in\s+capitals|it|this|that|the\s+same)\b", re.I)


_RECIPIENT = re.compile(rf"(?:change|set)\s+the\s+recipient\s+to\s+(?P<to>\S+@[^\s,;]+|{_AT_DOT})", re.I)
IN_THE_MAIL = ", and among my emails: "  # what goes before it brings them up
MAIL_IN_A_NOTE = "copy the open email into a note"
MAIL_TO_NOTE = re.compile(
    r"(?:(?:make|take|write|leave)\s+(?:me\s+)?a\s+note\s+(?:of|about|out\s+of|from)\s+(?:this|that|it|(?:this|that|the)\s+(?:e-?mail|mail|message))(?:\s+(?:in|on)\s+(?:my\s+)?(?:notes?|note\s?pad))?"
    r"|(?:put|copy|save|write|get)\s+(?:down\s+)?(?:this|that|it|(?:this|that|the|what\s+(?:this|that|the))\s+(?:e-?mail|mail|message)(?:\s+says)?|what\s+(?:this|it)\s+says)\s+(?:down\s+)?(?:in|into|to|on)\s+(?:a\s+(?:new\s+)?note|(?:my\s+)?(?:notes|note\s?pad)))(?:\s+(?:for\s+me|please))*", re.I
)
_FORWARD = re.compile(
    rf"(?:forward|send|pass)\s+(?:it|this|that|(?:this|that|the)\s+(?:e-?mail|mail|message|one))\s+(?P<on>on\s+)?to\s+(?P<to>\S+@[^\s,;]+|{_AT_DOT}|(?:my|our)\s+(?!(?:e-?mail|phone|account|address|computer)\b)[a-z][\w'-]*|(?!(?:the|my|our|a|an|me|all|every)\b)[a-z][\w'-]*(?:\s+(?!(?:and|but|then|please|now)\b)[a-z][\w'-]*)?)"
    r"(?P<keep>\s*,?\s+(?:but|and)\s+(?:do\s+not|don'?t)\s+send\s+it(?:\s+(?:off|yet|now))*)?", re.I
)
# "Write an email to my teacher saying ...": who that is only they can tell.
_MAIL_TO_MY = re.compile(
    r"(?:(?:send|write|compose|start|draft|do)\s+)?(?:an?\s+)?(?:new\s+)?(?:e-?mail|mail|message)\s+(?:to\s+)?(?P<who>(?:my|our|the)\s+(?!(?:same|last|first|other|one)\b)[\w'-]+(?:\s+(?!(?:saying|that|and|about|to|telling)\b)[\w'-]+)?)\s*,?\s+(?:saying|that(?:\s+says)?|to\s+say|telling\s+(?:him|her|them)|and\s+(?:say|tell\s+(?:him|her|them)))\s+(?:that\s+)?(?P<body>\S.*)", re.I | re.S
)
# "It's miss klein at school dot org", after that question
_JUST_ADDRESS = re.compile(rf"(?:(?:it's|it\s+is|that's|that\s+is|(?:his|her|their|the)\s+(?:e-?mail\s+)?address\s+is|to|send\s+it\s+to|it\s+goes\s+to|for)\s+)?(?P<to>\S+@[^\s,;]+|(?:(?:miss|mister|mrs?|ms|doctor|dr|rabbi|coach|[a-z])\s+)?{_AT_DOT})", re.I)
# "What does Dana want?", with a mail of hers in the list
_WHAT_THEY_WANT = re.compile(
    r"(?:(?:so|and|ok(?:ay)?|right|well)[\s,]+)*what(?:'s|\s+is|\s+does|\s+did|\s+do)\s+(?:(?:the|my)\s+)?(?P<who>[\w'-]+)\s+(?:want|say|write|need|ask|mean|saying|asking|after|on\s+about|want(?:ing)?)(?:\s+(?:me\s+)?(?:for|from\s+me|about|this\s+time|now|of\s+me|to\s+do|with\s+me))*", re.I
)


_NTH_MAIL = re.compile(r"(?:open|read|show(?:\s+me)?|click(?:\s+on)?|go\s+to)\s+(?:the\s+|my\s+)?(?P<n>last\s+but\s+one|(?:second|next)\s+to\s+(?:the\s+)?last|second\s+last|first|second|third|fourth|fifth|last|top|bottom|newest|latest)\s+(?P<of>e-?mail|mail|message|one)(?:\s+(?:in\s+the\s+list|there|please))*", re.I)
_JUNK = re.compile(r"(?:delete|empty|clear(?:\s+out)?|get\s+rid\s+of|bin|trash|wipe)\s+(?:all\s+(?:of\s+)?)?(?:the|my)\s+(?:junk|spam)(?:\s+(?:folder|e-?mails?|mail|box|stuff|messages))?", re.I)
_UNREAD = re.compile(r"mark\s+(?:it|this|that|(?:this|the)\s+(?:e-?mail|message|one))\s+as\s+unread", re.I)


def _of_theirs(said: str, s: Screen, body: Shown | None) -> str:
    """Forward the open mail to somebody, or open the one mail of theirs to
    tell what is in it."""
    if (m := _RECIPIENT.fullmatch(said)) and body is not None and not s.ran:
        to = _row(s, re.compile(r"^to\b|\brecipients?\b", re.I))
        who = _spoken_address(m["to"])
        return f'click {to[2]} {to[3]} "{to[1]}"\npress ctrl+a\ntype {quote(who)}\npress return\n' + _done(f"It goes to {who} now.") if to else ""
    if (m := _JUST_ADDRESS.fullmatch(said)) and body is not None:
        to = _row(s, re.compile(r"^to\b|\brecipients?\b", re.I))
        who = _spoken_address(re.sub(r"^([\w-]+) (?=[\w-]+ at )", r"\1", m["to"], flags=re.I))  # "miss klein at school dot org"
        return f'click {to[2]} {to[3]} "{to[1]}"\npress end\ntype {quote(who)}\npress return\n' + _done(f"It goes to {who}.") if to and not s.ran else ""
    if (m := _MAIL_TO_MY.fullmatch(said)) and not any(re.search(rf"\b{re.escape(m['who'].split()[-1])}\b", r[1], re.I) for r in s.rows if r[0] in ("row", "link", "button")):
        wait = _NOT_YET.search(m["body"])
        text = _sentence(m["body"][: wait.start()] if wait else m["body"])
        if s.typed(text):
            return f"say {quote('It is written. What is the address of ' + re.sub(r'(?i)^my ', 'your ', m['who']) + '?')}\n" + _done("It is ready, not sent yet.")
        if body is not None:
            return f'click {body[2]} {body[3]} "{body[1]}"\ntype {quote(text)}\nlook'
        new = next((r for r in s.rows if r[0] in ("button", "link") and re.match(r"(?:compose|new (?:mail|e-?mail|message))\b", plain(r[1]))), None)
        return f'click {new[2]} {new[3]} "{new[1]}"\nlook' if new and not s.ran else WAIT if new and len(s.ran) < 3 else ""
    if (m := _FORWARD.fullmatch(said)) and (said.lower().startswith("forward") or m["on"] or s.ran or body is None and any(plain(r[1]) in ("reply", "reply all") for r in s.rows)):
        who = _spoken_address(m["to"])
        who = who if "@" in who else who[:1].upper() + who[1:]
        mine = re.match(r"(?i)(?:my|our)\s", who)  # who that is only they can tell
        if mine and s.ran and _row(s, re.compile(r"^to\b|\brecipients?\b", re.I)) is not None:
            return f"say {quote('It is ready to go. What is the address of ' + re.sub(r'(?i)^my ', 'your ', who) + '?')}\n" + _done("It is ready, not sent yet.")
        if s.typed(who):
            return (not m["keep"] and _send(s)) or _done("It is ready, not sent yet.")
        # Not the arrow of the browser, which has the same name.
        pressed = sorted((r for r in s.rows if r[0] in ("button", "link") and plain(r[1]) == "forward" and (r[3] > 90 or not s.in_browser)), key=lambda r: r[3])
        if not s.ran:
            return f'click {pressed[-1][2]} {pressed[-1][3]} "{pressed[-1][1]}"\nlook' if pressed and body is None else ""
        to = _row(s, re.compile(r"^to\b|\brecipients?\b", re.I))
        if to is not None:
            return f'click {to[2]} {to[3]} "{to[1]}"\ntype {quote(who)}\npress return\nlook'
        return WAIT if len(s.ran) < 3 else f"say {quote('I pressed Forward, but there is no place to say who it goes to.')}\n" + _done("Not sent.")
    if (m := _NTH_MAIL.fullmatch(said)) and body is None and not s.ran and not any(plain(r[1]) in ("reply", "reply all") for r in s.rows):
        listed = sorted({r[3] // 20: r for r in s.rows if r[0] in ("button", "link", "row") and "," in r[1] and len(r[1].split()) > 2 and r[3] > 90}.values(), key=lambda r: r[3])
        newest = m["of"].lower() != "one" and "list" not in said.lower()  # "my last email" is the one that came last
        i = {"last": 0 if newest else -1, "bottom": -1, "top": 0, "newest": 0, "latest": 0}.get(m["n"].lower(), -2 if " " in m["n"] else restraint._NTH.get(m["n"].lower(), 99))
        return f'click {listed[i][2]} {listed[i][3]} "{restraint.short(listed[i][1])}"\n' + _done("Opened it.") if len(listed) > 1 and -len(listed) <= i < len(listed) else ""
    if _JUNK.fullmatch(said):
        gone = [r for r in s.rows if r[0] in ("button", "link") and re.match(r"(?:delete all spam|empty (?:spam|junk))", plain(r[1]))]
        if gone:
            return f'click {gone[0][2]} {gone[0][3]} "{restraint.short(gone[0][1])}"\n' + _done("Asked for all of it to go.")
        there = [r for r in s.rows if r[0] in ("button", "link", "row", "treeitem") and re.match(r"(?:spam|junk(?: e?mail)?)\b", plain(r[1])) and len(plain(r[1]).split()) < 4]
        there = there or [r for r in s.rows if r[0] in ("button", "link") and plain(r[1]) in ("more", "more labels") and r[2] < 400] * (not s.ran)
        if there and len(s.ran) < 2 and not any(line.startswith(f"click {there[0][2]} {there[0][3]}") for line in s.ran):
            return f'click {there[0][2]} {there[0][3]} "{there[0][1]}"\nlook'
        if not s.ran:
            return f"say {quote('I do not see a junk folder here.')}\n" + _done("Nothing was deleted.")
        return f"say {quote('This is the junk folder. I see no button that empties it.')}\n" + _done("Nothing was deleted.") if s.ran else ""
    if _UNREAD.fullmatch(said) and not s.ran and not any(re.match(r"mark as unread\b", plain(r[1])) for r in s.rows):
        return f"say {quote('I see no button here to mark it as unread.')}\n" + _done("Nothing was changed.") if any(plain(r[1]) in ("reply", "reply all") for r in s.rows) else ""
    if (m := _WHAT_THEY_WANT.fullmatch(bare(said))) and body is None and not s.ran and not any(plain(r[1]) in ("reply", "reply all") for r in s.rows):
        theirs = [r for r in s.rows if r[0] in ("button", "link", "row") and "," in r[1] and re.match(rf"(?:(?:un)?read\W+)?(?:the\s+)?{re.escape(re.sub(r'(?i).s$', '', m['who']) if m['who'].lower().endswith(chr(39) + 's') else m['who'])}\b", r[1], re.I)]
        if len({(r[1], r[3] // 20) for r in theirs}) == 1:
            return f'click {theirs[0][2]} {theirs[0][3]} "{restraint.short(theirs[0][1])}"\nlook'
    return ""


_ALL_BUT_THEIRS = re.compile(
    r"(?P<do>delete|trash|bin|archive|remove|get\s+rid\s+of|chuck(?:\s+out)?|clear(?:\s+out)?)\s+(?:everything|all(?:\s+(?:of\s+)?(?:them|these|those|(?:the|my)\s+(?:others?|rest|e-?mails?|messages?)))?|the\s+(?:rest|lot|others))(?:\s+(?:in\s+(?:here|my\s+inbox)))?\s*,?\s+"
    r"(?:except|but|apart\s+from|other\s+than)(?:\s+for)?\s+(?:the\s+(?:one|e-?mail|message)s?\s+(?:from|of)\s+)?(?:(?:the|my)\s+)?(?P<who>[\w-]+)(?:'s|s')?(?:\s+(?:ones?|e-?mails?|messages?))?", re.I
)


_ALL_THEIRS = re.compile(
    r"(?P<do>delete|trash|bin|archive|remove|get\s+rid\s+of|chuck(?:\s+out)?|clear(?:\s+out)?)\s+(?:(?:everything|anything|every\s+(?:e-?mail|message))|(?:all|both)(?:\s+(?:of\s+)?(?:the|my))?(?:\s+(?:e-?mails?|mail|messages?|ones?))?|the\s+(?:e-?mails|messages|ones))"
    r"\s+(?:that\s+(?:are|came|is)\s+)?from\s+(?:(?:the|my)\s+)?(?!(?:inbox|trash|bin|spam|junk|sent|drafts?|list|today|yesterday|this|that|last|here|there|now|before|january|february|march|april|may|june|july|august|september|october|november|december|\w+day)\b)(?P<who>[\w-]+)", re.I
)


def _all_but_theirs(m: re.Match, s: Screen) -> str:
    """"Trash everything except Dana's": one by one, with only a short list in
    front, and only when hers is in it."""
    who = m["who"].lower()
    verb = "archive" if m["do"].lower() == "archive" else "delete"
    if any(plain(r[1]) in ("reply", "back to inbox") for r in s.rows):  # one is open
        back = next((r for r in s.rows if r[0] in ("button", "link") and plain(r[1]) == "back to inbox"), None)
        if back and not s.ran:
            return f'click {back[2]} {back[3]} "{back[1]}"\nlook'  # to the list first
        if back and s.ran[-1].startswith(f"click {back[2]} {back[3]} "):
            return WAIT
        gone = [r for r in s.rows if r[0] == "button" and re.match(verb + r"\b", plain(r[1])) and "draft" not in plain(r[1])]
        return f'click {gone[0][2]} {gone[0][3]} "{gone[0][1]}"\nlook' if len(gone) == 1 and s.ran and s.ran[-1].startswith("click ") else ""
    listed = {r[3] // 20: r for r in s.rows if r[0] in ("row", "link", "button") and r[1].count(",") >= 1 and len(r[1].split()) > 2 and r[3] > 90}
    theirs = {k for k, r in listed.items() if re.match(rf"(?:(?:un)?read\W+)?(?:the\s+)?{re.escape(who.removesuffix('s') if who.endswith('s') and len(who) > 4 else who)}", r[1], re.I)}
    if m.re is _ALL_THEIRS:
        if not theirs and s.ran:
            return _done("They are gone.")
        away = [r for k, r in sorted(listed.items()) if k in theirs]
    else:
        away = [r for k, r in sorted(listed.items()) if k not in theirs]
    if not theirs:
        return f"say {quote('I do not see one from ' + m['who'] + ' here, so nothing was done.')}\n" + _done("Nothing was done.") if not s.ran else ""
    if not away:
        return _done("Only that one is left." if s.ran else "There are no others.")
    if len(away) > 10 or len(s.ran) > 24:
        return f"say {quote('Those are a lot of emails. Tell me which ones, or whose.')}\n" + _done("Nothing was done.") if not s.ran else ""
    return f'click {away[0][2]} {away[0][3]} "{restraint.short(away[0][1])}"\nlook'


_SHUT_MAIL = re.compile(r"(?:close|shut|leave|exit|(?:come|get|go)\s+(?:back\s+)?out\s+of)\s+(?:this|the|that)\s+(?:e-?mail|mail|message|letter|one)(?:\s+(?:now|again|please))*", re.I)


_AN_EMAIL = re.compile(
    r"(?:(?:please\s+)?(?:open|read(?:\s+(?:me|out))?|show(?:\s+me)?|delete|archive|star|unstar|forward|print|mark|reply\s+to|answer|respond\s+to|find(?:\s+me)?|pull\s+up|bring\s+up|get\s+rid\s+of|trash|bin|look\s+at|check)\s+"
    r"(?:(?:the|that|my|any|all)\s+)+(?:(?!to\b|in\b|on\b|of\b|about\b)[\w']+\s+){0,3}?e-?mails?\b(?!\s+(?:address|app|tab|page|window|web\s?site|site|program|button|link|box|field|list))"
    r"|(?:open|read(?:\s+me)?|delete|archive)\s+(?:the|that|my)\s+(?:e-?mail|mail|message)\s+(?:from|about)\s+(?!(?:me|here|this)\b)\S"
    r"|(?:do|have)\s+i\s+(?:have|got|get)\s+(?:any|some)\s+(?:new\s+|unread\s+|more\s+)?e-?mails?\b|(?:are\s+there\s+)?any\s+(?:new|unread)\s+e-?mails?\b"
    r"|(?:what\s+(?:does|did)|who\s+(?:is|was)|when\s+(?:is|was))\s+(?:the|that|my)\s+(?:[\w']+\s+){0,2}?e-?mail\b(?!\s+(?:address|app))).*", re.I
)


def about_an_email(said: str) -> bool:
    """"Open the email from the bank", "do I have any new emails"."""
    said = _whose(" ".join(bare(said).split()))
    if re.search(r"(?i)\b(?:from|about|with|first|second|third|fourth|fifth|last|latest|newest|new|unread|top|any|all|does|did|who|when|\w+'s)\b", said) is None:
        return False  # "delete the email": which one is not said
    first = (parts(said) or [""])[0]
    if first == "open my email":
        return False
    return bool(_AN_EMAIL.fullmatch(bare(said).strip().rstrip(" .!?"))) or bool(_AN_EMAIL.fullmatch(first)) and first.split()[0].lower() == (bare(said).split() or [""])[0].lower()


_REPLIES_TO = re.compile(r"(?:reply|respond|write\s+back)\s+to\s+(?P<who>(?!(?:The|This|That|It|My|Him|Her|Them|Everybody|Everyone|All)\b)[A-Z][\w'-]+)(?:\s+(?:saying|that|and|to\s+say|with)\b.*)?", re.S)


def replies_to(said: str) -> str:
    """Dana, in "reply to Dana saying yes"."""
    m = _REPLIES_TO.fullmatch(re.sub(r"^([A-Z])", lambda c: c[1].lower(), bare(said).strip().rstrip(" .!?")))
    return m["who"] if m else ""


_THEIR_LIST = re.compile(r"(?:add|put|write|stick|pop)\s+(?!(?:it|this|that|them|these|those)\b)(?P<what>\S.*?)\s+(?:to|on|onto|in)\s+(?:my|the|our)\s+(?P<name>(?!(?:play|wish|watch|mailing|contact|cart)\s?-?lists?\b)(?:[\w'-]+\s+){0,2}?list)", re.I)


def list_elsewhere(said: str, s: Screen) -> str:
    """"Add eggs to my shopping list" while a video is in front: the list
    first, open or from its file."""
    m = _THEIR_LIST.fullmatch(bare(said).strip().rstrip(" .!?"))
    if m is None or s.mail or s.app.lower() in ("notepad", "winword", "wordpad", "excel", "onenote") or re.search(r"(?i)\b(?:docs|sheets|keep|notion|to do|todoist|trello|shop|store|amazon)\b", s.title):
        return ""
    if any(app.lower().removesuffix(".exe") == "notepad" for app, _ in s.windows):
        return f"open notepad, then add {m['what']} to the list"
    return f"open the {m['name']} file, then add {m['what']} to the list" if m["name"].lower() != "list" else ""


_THAT_VIDEO = re.compile(
    r"(?:play|watch|put\s+on|start)\s+(?:me\s+)?(?:the|that)\s+(?P<x>(?!(?:first|second|third|fourth|fifth|sixth|last|next|previous|same|other|whole|full|top|bottom|new|newest|latest|current|middle|one)\b)[\w'-]+(?:\s+(?!(?:about|from|by|on|with)\b)[\w'-]+){0,3})\s+(?:video|clip)", re.I
)


def video_elsewhere(said: str, s: Screen) -> str:
    """"Play the pasta video" while the email is in front."""
    m = _THAT_VIDEO.fullmatch(bare(said).strip().rstrip(" .!?"))
    if m is None or s.in_browser and (re.search(r"(?i)\byoutube\b|\bvideos?\b", s.title) or restraint.videos(s.rows) or any(restraint.words(m["x"]) <= restraint.words(r[1]) for r in s.rows if "link" in r[0])):
        return ""
    return f"search youtube for {m['x']}, then play the first video"


_TO_THE_MAIL = re.compile(r'(?:press ctrl\+[tla]\b|press return\b|wait\b|look\b|type "mail\.google\.com"|click \d+ \d+ "(?:[^"]*running windows?|[^"]*\b(?:Gmail|Chrome|Edge|Firefox|Brave|Opera|Vivaldi)\b|Inbox|Mail|Outlook)[^"]*").*', re.I)
_MAILS_THEM = re.compile(r"(?:send|write|drop|shoot|compose)\b.{0,40}?\b(?:e-?mail|mail)\b|(?:e-?mail|mail)\s+(?!(?:it|this|that|from|about|address|app)\b)\S", re.I)


def _to_their_mail(said: str, s: Screen) -> str:
    """"Email Mum that we are having pasta" while a video is in front: the
    mail is brought up first, and the page they are on stays."""
    m = _NEW_MAIL.fullmatch(said)
    if m is None or _MAILS_THEM.match(said) is None:
        return ""
    if any('type "mail.google.com"' in line for line in s.ran):
        return WAIT
    shown = any(r[0] == "tab" and re.search(r"\bGmail\b|\bOutlook\b", r[1]) for r in s.rows)
    found = lines("go to my email" if shown or not s.in_browser else "open gmail in a new tab", s)
    return "\n".join([line for line in found.split("\n") if not line.startswith(("done", "look"))] + ["look"]) if found and found != WAIT else found


_OPEN_THEIRS = re.compile(r"open\s+the\s+(?:e-?mail|mail|message)\s+(?:from|about)\s+(?P<who>\S.*)", re.I)


def _other_mail(said: str, s: Screen, body: Shown | None) -> str:
    """"Open the email from the library" while the bank's is open: the list first."""
    m = _OPEN_THEIRS.fullmatch(said)
    back = next((r for r in s.rows if r[0] != "tab" and re.match(r"back to inbox\b", plain(r[1]))), None)
    if m is None or back is None or body is not None or s.ran:
        return ""
    want = restraint.words(m["who"])
    shown = {w for text in [s.title, *(r[1] for r in s.rows if r[0] != "tab")] for w in re.findall(r"[^\W\d_]+", text.lower())}
    return "" if want and want <= shown else f'click {back[2]} {back[3]} "{back[1]}"\nlook'


_THEIR_LINK = re.compile(r"e-?mail\s+(?P<to>\S.*?)\s+the\s+link\s+i\s+copied", re.I)
_COPIED_IN = re.compile(rf'type "[^"]*{_COPIED}[^"]*"', re.I)


def _mail_the_link(said: str, s: Screen) -> str:
    """"Send this video to Dana": the link that was just copied, in an email."""
    m = _THEIR_LINK.fullmatch(said)
    if m is None:
        return ""
    ran = [re.sub(r"^press ctrl\+v", f'type "{_sentence(_COPIED)}"', line) for line in s.ran]
    to = m["to"][:1].upper() + m["to"][1:]
    if to.lower().startswith("my "):  # no name yet: it is asked for when the rest is there
        to = f"my {to[3:]}" if s.mail else "Someone"
    return _COPIED_IN.sub("press ctrl+v", _mail(f"email {to} saying {_COPIED}", replace(s, ran=ran)))


def _mail(said: str, s: Screen) -> str:
    """A mail whose words the user said: to whom, the subject and the text
    each in their field, then Send (which asks the user first)."""
    if not s.mail:
        return _to_their_mail(said, s)
    if s.ran and _MAILS_THEM.match(said) and _TO_THE_MAIL.match(s.ran[0]):  # coming here is no part of writing it
        s = replace(s, ran=list(itertools.dropwhile(lambda line: _TO_THE_MAIL.match(line) is not None, s.ran)))
    if re.fullmatch(r"(?:(?:go|take\s+me|get|switch)\s+)?(?:back\s+)?to\s+(?:my|the)\s+inbox|(?:open|show(?:\s+me)?)\s+(?:my|the)\s+inbox", said, re.I):
        for name in ("back to inbox", "inbox"):
            if row := next((r for r in s.rows if r[0] != "tab" and re.match(name + r"\b", plain(r[1]))), None):
                return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("Back in the inbox.")
    body = _row(s, restraint.BODY)
    if other := _other_mail(said.rstrip(" .!?"), s, body):
        return other
    if of_theirs := _of_theirs(said.rstrip(" .!?"), s, body):
        return of_theirs
    if body is None and not s.ran and _SHUT_MAIL.fullmatch(said) and (row := next((r for r in s.rows if r[0] != "tab" and re.match(r"back to inbox\b", plain(r[1]))), None)):
        return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("Back in the inbox.")
    if m := _IN_THE_FIELD.fullmatch(said.rstrip(" .")):
        at = _row(s, re.compile({"t": r"^to\b|\brecipients?\b", "c": r"^cc\b", "b": r"^bcc\b"}[m["f"][0].lower()], re.I))
        who = _spoken_address(m["to"])
        return f'click {at[2]} {at[3]} "{at[1]}"\npress end\ntype {quote(who)}\npress return\n' + _done(f"{who} is in there.") if at and not s.ran and not s.typed(who) else ""
    if body is None and not s.ran and MAIL_TO_NOTE.fullmatch(said) and not any(plain(r[1]) in ("reply", "reply all") for r in s.rows):
        return f"say {quote('Tell me which email to open first, then I can put it in a note.')}\n" + _done("Nothing was written.")
    if body is None and (m := _ALL_BUT_THEIRS.fullmatch(said) or _ALL_THEIRS.fullmatch(said)):
        return _all_but_theirs(m, s)
    if m := _ALSO_TO.fullmatch(said):
        to = _row(s, re.compile(r"^to\b|\brecipients?\b", re.I))
        who = _spoken_address(m["to"])
        return f'click {to[2]} {to[3]} "{to[1]}"\npress end\ntype {quote(", " + who)}\npress return\n' + _done(f"It goes to {who} too.") if to and body and not s.ran else ""
    if body is not None and (m := NEW_SUBJECT.fullmatch(said.rstrip(" ."))) and (at := _row(s, re.compile(r"\bsubject\b", re.I))):
        new = next(x for x in (m["a"], m["b"], m["c"]) if x).strip(" ,'\"")
        return "" if s.ran or _NOT_WORDS.match(new) else f'click {at[2]} {at[3]} "{at[1]}"\ntype {quote(_sentence(new, stop=False))}\n' + _done("Changed the subject.")
    if (m := _AWAY.fullmatch(said)) and body is None and not s.ran:
        # An open mail has a Delete button and no list beside it to choose from.
        put = m["do"].lower() == "put"
        if put and not re.search(r"\b(?:away|trash|bin)$", said, re.I):
            return ""
        verb = "archive" if m["do"].lower() == "archive" or put and said.lower().endswith("away") else "delete"
        gone = [r for r in s.rows if r[0] == "button" and re.match(verb + r"\b", plain(r[1])) and "draft" not in plain(r[1])]
        is_open = any(plain(r[1]) in ("reply", "reply all", "forward", "back to inbox") for r in s.rows)
        return f'click {gone[0][2]} {gone[0][3]} "{gone[0][1]}"\n' + _done("Archived it." if verb == "archive" else "Deleted it.") if len(gone) == 1 and is_open else ""
    if m := _MAIL_SEARCH.fullmatch(said) or _MAILS_ABOUT.fullmatch(said):
        box = next((r for r in s.rows if r[0] in ("field", "combobox") and re.match(r"search\b.*\b(?:mail|inbox|messages)\b", plain(r[1]))), None)
        if box is None:
            return ""
        return f'click {box[2]} {box[3]} "{box[1]}"\ntype {quote(m["what"].rstrip(" .?!"))}\npress return\n' + _done(f"Searched your email for {m['what'].rstrip(' .?!')}.")
    if _SEE_MAIL.fullmatch(said) and body is None and sum(r[0] in ("row", "link", "button") and "," in r[1] for r in s.rows) > 2:
        return _done("Your email is open.")
    if m := _MAIL_ONE.fullmatch(said):
        verb = "archive" if m["do"].lower() == "archive" else "delete"
        gone = next((r for r in s.rows if r[0] == "button" and re.match(verb + r"\b", plain(r[1])) and "draft" not in plain(r[1])), None)
        if s.ran:
            return f'click {gone[2]} {gone[3]} "{gone[1]}"\n' + _done("Archived it." if verb == "archive" else "Deleted it.") if gone else ""
        listed = [r for r in s.rows if r[0] in ("button", "link", "row") and "," in r[1] and restraint.words(m["what"]) and restraint.words(m["what"]) <= restraint.words(r[1])]
        return f'click {listed[0][2]} {listed[0][3]} "{restraint.short(listed[0][1])}"\nlook' if len(listed) == 1 and body is None else ""
    if m := START_REPLY.fullmatch(said.rstrip(" .!?")):
        if body is not None:
            return _done("The reply is open for your words.")
        reply = [r for r in s.rows if r[0] in ("button", "link") and plain(r[1]) == "reply"]
        if not reply or m["who"] and _another_wrote(m["who"], s):
            return ""
        return "" if s.ran else f'click {reply[-1][2]} {reply[-1][3]} "{reply[-1][1]}"\n' + _done("The reply is open for your words.")
    if body is not None and _SEND_IT.fullmatch(said.rstrip(" .!")):
        return _send(s)
    if _BLANK_MAIL.fullmatch(said):
        if body is not None:
            return _done("The new email is open. Who is it for?")
        new = next((r for r in s.rows if r[0] in ("button", "link") and re.match(r"(?:compose|new (?:mail|e-?mail|message))\b", plain(r[1]))), None)
        return f'click {new[2]} {new[3]} "{new[1]}"\n' + _done("The new email is open. Who is it for?") if new and not s.ran else ""
    if body is None and not s.ran and (m := _OPEN_MAIL.fullmatch(said)):
        return _open_mail(m["how"].lower(), m["what"], s)
    wait = _NOT_YET.search(said) if _NEW_MAIL.fullmatch(said) or _REPLY.fullmatch(said) else None
    if wait and len(said[: wait.start()].split()) > 3:
        said = said[: wait.start()].rstrip(" ,.;")
    to_all = _REPLY_ALL.fullmatch(said)
    if to_all and not to_all["body"]:
        rows = [r for r in s.rows if r[0] in ("button", "link") and plain(r[1]) == "reply all"]
        return f'click {rows[-1][2]} {rows[-1][3]} "{rows[-1][1]}"\n' + _done("What should it say?") if rows and body is None and not s.ran else ""
    m = _REPLY.fullmatch(said if not to_all else f"reply saying {to_all['body']}")
    if m and m["body"] and _NO_WORDS.fullmatch(m["body"]):
        return ""
    if m and (m["who2"] or m["who"]) and body is None and _another_wrote(m["who2"] or m["who"], s):
        return ""  # "tell Dana ..." with a mail from Bob open
    if m and not (_NOT_THE_WORDS.search(m["body"]) if m["body"] else _ABOUT_SOMEBODY.search(m["body2"])):
        text = _sentence(m["body"] or m["body2"])
        if s.typed(text):
            return _done("It is ready, not sent yet.") if wait else _send(s)
        reply = [r for r in s.rows if r[0] in ("button", "link") and plain(r[1]) == ("reply all" if to_all else "reply")]
        who = m["who"] or m["who2"]
        if body is None and not reply and not s.ran and who:  # "write back to Dana and say ...": hers is opened first
            theirs = [r for r in s.rows if r[0] in ("button", "link", "row") and re.match(rf"(?:unread\W+)?{re.escape(who)}\b", r[1], re.I) and "," in r[1]]
            if theirs or m["who"]:
                return f'click {theirs[0][2]} {theirs[0][3]} "{restraint.short(theirs[0][1])}"\nlook' if theirs else ""
        if body is None and not reply and not s.ran and re.match(r"inbox\b", plain(s.title)) and sum(r[0] in ("row", "button", "link") and "," in r[1] for r in s.rows) > 2:
            return f"say {quote('Which email? Open it first, or say who it is from.')}\n" + _done("Nothing was sent.")
        if body is None and not (s.ran and s.typing == "field"):
            if not reply or any(line.startswith(f"click {reply[-1][2]} {reply[-1][3]}") for line in s.ran) or s.ran and not who:
                return ""
            _, name, x, y = reply[-1]
            return f'click {x} {y} "{name}"\nlook'
        first = [f'click {body[2]} {body[3]} "{body[1]}"'] if body is not None else []
        return "\n".join([*first, f"type {quote(text)}", "look"])
    if m := _MAIL_ABOUT.fullmatch(said):
        # To whom and about what is all they said: nothing is made up (the
        # model had written "at 12 PM", and how great the trip was).
        # "... about Sunday lunch, but I'll finish it later": the last part is for this app.
        about = re.split(r"(?i)\s*,?\s+(?:but|and)\s+(?=(?:i|i'll|i'm|we'll|do\s+not|don'?t|leave|keep|hold|please|then|send|just|save)\b)", m["topic"])[0]
        to, text, subject = m["to"], _sentence(f"I'm writing about {about}"), about
        wait = wait or re.search(r"(?i)\b(?:do\s+not|don'?t)\s+send\b", said) or re.match(r"(?i)(?:write|compose|draft|start|make|do|an?|new)\b", said)
    elif _NEW_MAIL.fullmatch(said) is None and (m := _MAIL_EMPTY.fullmatch(said)) and (m["subject"] or "@" in _spoken_address(m["to"])):
        # The rest is for them to say, or to type.
        to, text, subject = m["to"], "", m["subject"]
        if any(line.startswith("type ") for line in s.ran):
            return _done("It is ready for your words.")
    elif (m := _NEW_MAIL.fullmatch(said)) is None or _ABOUT_SOMEBODY.search(re.sub(r"(?i)^(?:he|she|they)\b", "", m["body"]) if m["body"] and "@" in said and re.search(r"(?i)\bsaying\s+" + re.escape(m["body"][:12]), said) else m["body"] or m["body2"]):
        return ""
    else:
        to, text, subject = m["to"] or m["to2"], _sentence(m["body"] or m["body2"]), m["subject"]
    if text and s.typed(text):
        return _done("It is ready, not sent yet.") if wait else _send(s)
    if s.typed(to):
        return ""  # it went wrong half way: the model takes a look
    to = _spoken_address(to)
    field_to = _row(s, re.compile(r"^to\b|\brecipients?\b", re.I))
    if body is None or field_to is None:
        new = next((r for r in s.rows if r[0] in ("button", "link") and re.match(r"(?:compose|new (?:mail|e-?mail|message))\b", plain(r[1]))), None)
        if new is None and not s.ran:
            return WAIT if s.went.startswith("mail.") else ""
        if new is None or s.ran:
            return ""
        return f'click {new[2]} {new[3]} "{new[1]}"\nlook'
    lines_ = [f'click {field_to[2]} {field_to[3]} "{field_to[1]}"', f"type {quote(to)}", "press return"]
    if subject:
        row = _row(s, re.compile(r"\bsubject\b", re.I))
        if row is None:
            return ""
        lines_ += [f'click {row[2]} {row[3]} "{row[1]}"', f"type {quote(_sentence(subject, stop=False))}"]
    return "\n".join([*lines_, f'click {body[2]} {body[3]} "{body[1]}"', *([f"type {quote(text)}"] if text else []), "look"])


def _spoken_address(to: str) -> str:
    """"accounts at example dot com" as it is written."""
    if re.fullmatch(_AT_DOT, to, re.I) is None:
        return to
    return re.sub(r"\s+dot\s+", ".", re.sub(r"\s+at\s+", "@", to.lower(), count=1))


def _row(s: Screen, name: re.Pattern) -> Shown | None:
    return next((r for r in s.rows if r[0] in ("field", "combobox", "document") and name.search(r[1])), None)


def _send(s: Screen) -> str:
    row = next((r for r in s.rows if r[0] == "button" and restraint.is_send(r[1])), None)
    return f'click {row[2]} {row[3]} "{row[1]}"\n' + _done("Sent.") if row else ""


# "Can you send me the pages": a question gets its mark.
_A_QUESTION = re.compile(
    r"(?:(?:hi|hello|hey|dear|thanks|sorry|yes|no|ok|okay|also|and|but|so)\b[^.!?]{0,30}?,\s+)?(?:(?:can|could|would|do|does|did|are|have|has|shall|should|may)\s+(?:you|i|we|they|he|she|anyone|anybody|someone|somebody)|(?:will|is|was|were)\s+(?:you|it|he|she|they|there|that|this|your)"
    r"|(?:what|when|where|who|why|how|which)(?:'s|\s+(?:is|are|do|does|did|was|were|can|could|will|would|should|much|many|long|about|time|day)))\b[^.!?]*", re.I
)


def _sentence(text: str, stop: bool = True) -> str:
    text = in_digits(put_right(" ".join(text.split())))
    text = spoken_marks(re.sub(r"\bi\b", "I", " ".join(text.split()).strip(' "')))
    text = re.sub(r"(?<![\w@.-])(?:mon|tues|wednes|thurs|fri|satur|sun)day(?=s?\b(?![@.]\w))", lambda d: d[0].capitalize(), text)
    text = text[:1].upper() + text[1:]
    return text + ("?" if _A_QUESTION.fullmatch(text) else ".") if stop and text[-1:] not in ".!?" else text
