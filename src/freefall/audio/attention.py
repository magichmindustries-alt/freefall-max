"""Was that for me, and are they done talking? (always-listening apps)

An app that hears the room all day drops talk that is not for it, and that
filter also dropped things the user did say to it: its own name, "subscribe to
this channel", "what is 12 times 7". And a fixed 450 ms of quiet cut people
off in the middle of a sentence. The plain rules here know its name, a
sentence that hangs in the air ("search for ..."), a short command that is
whole, and its own voice coming back through the microphone.
"""

from __future__ import annotations

import re

from .utterance import _norm, clean_transcript

LISTENING = "Yes? I'm listening."

# How speech models write "Freefall".
_NAME = r"(?:free|three|freed|fre|frey|re)[\s-]*(?:falls?|fell|fallen|fault)|free[\s-]*for|refall|freefly"
_FULL = r"(?:free|three|freed|fre)[\s-]*(?:falls?|fell|fault)"
_HAILS = (
    r"hey|hi|hello|ok|okay|yo|oi|um|uh|so|well|please|listen|excuse me|are you (?:there|on|listening|awake|working)|"
    r"you there|can you hear me|wake up|come on|do you hear me|help|help me|i need (?:you|help)|hear me|computer|assistant"
)
_BARE = re.compile(rf"(?:(?:{_HAILS})\s+)*(?:{_NAME})(?:\s+(?:{_HAILS}|{_NAME}))*")
_HAIL_ONLY = re.compile(r"(?:hey |hi |hello |ok |okay )?(?:are you (?:there|listening|awake)|can you hear me|do you hear me|computer|assistant)")
_CALLED = re.compile(rf"\b{_FULL}\b", re.I)
_LEADING = re.compile(rf"^\W*(?:(?:hey|hi|hello|ok|okay|yo|so|um|uh)\W+)*{_FULL}\b[\s,.!?:;-]*", re.I)
_TRAILING = re.compile(rf"[\s,]+{_FULL}[\s.!?]*$", re.I)


_RIGHT = re.compile(r"^right[,.]?\s+(?!(?:the|that|this)\s+(?:[\w'-]+\s+){0,3}ones?\b)(?!(?:click|clicked|arrow|side|hand|now|here|there|button|mouse|away|after|before|and)\b)", re.I)


_DO_IT = re.compile(
    r"(?:(?:please|can you|could you|let's|now|so|then)[\s,]+)*(?:open|close|shut|click|press|scroll|go (?:to|back|forward)|play|pause|stop|mute|unmute|search|look (?:up|for)|find|delete|remove|save|send|undo|redo|"
    r"minimi[sz]e|maximi[sz]e|switch|turn|show|type|write|print|copy|paste|select|zoom|subscribe|reply|make (?:it|this|that))\b", re.I
)


# "Chuck one in the basket", with a shop in front of them.
OF_A_CART = re.compile(r"\b(?:add|put|pop|stick|chuck|bung|throw|drop|toss|sling|shove|get|take|remove)\b[^.!?;]*\b(?:in|into|to|out\s+of|from)\s+(?:the|my)\s+(?:shopping\s+)?(?:cart|basket|trolley|bag)\b", re.I)
_THE_X_ONE = re.compile(r"\bthe\s+(?P<which>[\w'-]+(?:\s[\w'-]+)?)\s+one\b", re.I)
_TELLS = re.compile(r"\W*(?i:(?:(?:so|and|um|uh|please|can\s+you|could\s+you|would\s+you|just|then|ok|okay|now)[\s,]+)*(?:tell|let|ask|answer|thank|(?:write|reply|respond|get\s+back)\s+to|say\s+(?:a\s+(?:big\s+)?)?(?:thank\s+you|thanks|sorry|yes|no|hello|hi)\s+to|e-?mail|message)\s+)(?P<who>[A-Z][\w'-]+)")


# "See if they've got a teapot", with a shop in front of them.
IN_STOCK = re.compile(
    r"\W*(?:(?:please|can\s+you|could\s+you|so|and|just|now)[\s,]+)*(?:go\s+and\s+)?(?:see|check|find\s+out|have\s+a\s+look)\s+(?:if|whether)\s+(?:they|there|this\s+(?:shop|site|place))(?:'ve|'s|\s+have|\s+has|\s+sell|\s+sells|\s+do|\s+is|\s+are)\s+(?:got\s+|any\s+|an?\s+|some\s+)+[\w'-]+", re.I
)
AT_HOME = frozenset("mum mom mummy mommy dad daddy nan nana gran grandma grandad grandpa granny auntie uncle everyone everybody".split())


def which_ones(text: str) -> set[str]:
    """The words of "the pasta one": what it is called is on the screen."""
    mine = " . ".join(c for c in re.split(r"[.!?;,]\s+", text) if not _TALK.search(c))
    return {w for m in _THE_X_ONE.finditer(mine) for w in re.findall(r"[^\W\d_]{4,}", m["which"].lower())} - _COMMON


def tells(text: str) -> set[str]:
    """Who is to be told something, whatever was said before it."""
    return {m["who"].lower() for c in re.split(r"[.!?;,]\s+", clean_transcript(text)) if (m := _TELLS.match(c))}


# What follows "Right, ..." and is seldom something to write.
_NOT_WRITTEN = re.compile(
    r"\W*(?:let'?s|i(?:'d|\s+would)?\s+(?:need|want|like|have)(?:\s+you)?\s+to|i(?:'ve|\s+have)\s+got\s+to|i'm\s+(?:done|finished)|(?:where|what|who|how|when|why|which)\b|go\s+on\b|carry\s+on\b|keep\b|(?:so|then|well|ok|okay|anyone|does|do|is|are|shall|should|can|could|would|will)\b|back\s+to|next\b|"
    r"(?:tell|ask|reply|answer|e-?mail|message|put|make|bold|underline|number|sort|move|change|swap|get|give|take|show|bring|turn|have|leave|keep|that's\s+(?:enough|it|all|done|that|better|the|me|us))\b|(?:one|two|three|four|five|six)\s+of\b)", re.I
)
_TWO_TIMES = re.compile(r"\btoo\s+times\b(?=\s*(?:[,.!?]|$|and\b|a\b|for\b|over\b))", re.I)
_BUY_IT = re.compile(r"^(\W*(?:(?:please|can you|could you|ok|okay|just|now|so)[\s,]+)*)(?:by|bye)\s+(it|this|that|them|these|one|two)(?=\s+(?:now|please|for\s+me|then)\b|\W*$)", re.I)
_TO_THE = re.compile(r"(?<!\bme )(?<!\byou )\btoo\s+(?=(?:the|my|our|your|their)\s+\w)", re.I)
# Names a speech model writes in two words.
_ONE_NAME = (
    (re.compile(r"\bblue\s+tooth\b", re.I), "Bluetooth"), (re.compile(r"\b(?:wi|why|wife)\s+fi\b", re.I), "wifi"), (re.compile(r"\byou\s+tube\b", re.I), "YouTube"),
    (re.compile(r"\bate(?=\s+o'?\s?clock\b|\s+(?:am|pm|a\.m|p\.m)\b)", re.I), "eight"), (re.compile(r"\bson\s?flower(?=s?\b)", re.I), "sunflower"), (re.compile(r"\btee\s?pot(?=s?\b)", re.I), "teapot"),
    (re.compile(r"\bg\s+mail\b", re.I), "Gmail"), (re.compile(r"\bwiki\s+pedia\b", re.I), "Wikipedia"),
    (re.compile(r"\b(?P<a>(?:open|close|shut|start|launch|quit|minimi[sz]e|maximi[sz]e|to|into|in|with|on|using)(?:\s+(?:up|down))?\s+(?:the\s+|my\s+)?)note\s+pad\b", re.I), r"\g<a>Notepad"),
)  # fmt: skip
_MAKE_IT_TWO = re.compile(r"\b(make\s+(?:it|that)\s+(?:just\s+)?)too?(?=\s+(?:instead|rather|please|not)\b|\s*[,.!]|\s*$)", re.I)


# "See you at eight o'clock. The number, I mean, not the food.": which word it is, nothing to write.
_WHICH_WORD = re.compile(
    r"\s*[.!,;]\s+(?:(?:that's|as\s+in|i\s+mean|like)\s+)?the\s+(?:number|word|name|day|month|time|person|animal|colou?r|fruit|flower|food|place|country|city|bird|planet|letter)\s*,?\s+(?:(?:i\s+mean|i\s+meant|that\s+is)\s*,?\s+)?not\s+the\s+[\w'-]+\W*$", re.I
)


def as_said(text: str, writes: bool = True) -> str:
    """ "Right, call Dana at five" as "Write call Dana at five": speech models
    hear the word alone before a pause as the other one. "Right, close this
    tab" is what it says, and with no text to write in front of them it always is.
    So is a remark with a request after it ("Right, that's done. Save it"), and
    "make it to instead" is a number."""
    text = _BUY_IT.sub(r"\1buy \2", _TWO_TIMES.sub("two times", _MAKE_IT_TWO.sub(r"\1two", _TO_THE.sub("to ", text))))
    for way, name in _ONE_NAME:
        text = way.sub(name, text)
    text = _WHICH_WORD.sub("", text) or text
    if (m := _RIGHT.match(text)) and any(_DO_IT.match(c) or OF_A_CART.match(c) for c in re.split(r"[.!?;]\s+", text)[1:]):
        return text
    if not writes or (m := _RIGHT.match(text)) is None or _DO_IT.match(text, m.end()) or _NOT_WRITTEN.match(text, m.end()) or quick(text[m.end() :]):
        return text
    return "Write " + text[m.end() :]


# "Look for how to roast a chicken", not "look for your shoes".
LOOK_FOR = re.compile(r"\W*(?:(?:can|could)\s+you\s+|please\s+|just\s+)*(?:have\s+a\s+look|look|hunt|search|find\s+(?:me|us))\s+(?:for\s+)?(?:how\s+to|how\s+you|some\s+(?:videos?|music|songs?)|an?\s+(?:video|recipe|song|film|clip)|videos?|recipes?)\b", re.I)
TELL_THEM = re.compile(r"[,.;!]\s+(?:(?:so|and|oh|please|can\s+you|just)[\s,]+)*tell\s+(?:her|him|them)\s+(?:that|i|i'm|i'll|i'd|i've|we|we're|we'll|yes|no|it's|my|the|not)\b", re.I)
_MARKED = re.compile(r"(?<!\ba)(?<!\ban)(?<!\bthe)(?<!\bis)(?<!\bof)(?<=\S)\s+(?:comma|question\s+mark|exclamation\s+(?:mark|point)|full\s+stop|semi\s?colon|new\s?line|new\s+paragraph)\b", re.I)
_LETTER = re.compile(r"\W*(?:dear|hi|hello)\s+(?!(?:me|oh|god|lord|god's|freefall|computer|there\s*[.!]*$)\b)\w+\b", re.I)


def dictated(text: str) -> bool:
    """"Dear Mum comma new line I hope you are well": nobody says the marks
    but to have them written."""
    said = clean_transcript(text)
    if _DO_IT.match(said) or re.match(r"(?i)\W*(?:put|add|insert|change|replace|take|get|make|start|go|new|and|then|a|the)\b", said):
        return False
    return len(said.split()) > 3 and (_MARKED.search(said) is not None or re.match(r"\W*dear\b", said, re.I) is not None and _LETTER.match(said) is not None and len(said.split()) > 5)


def is_call(text: str) -> bool:
    """Only its name, or "are you there?": it answers, and what is said next is for it."""
    s = _norm(clean_transcript(text))
    return _BARE.fullmatch(s) is not None or _HAIL_ONLY.fullmatch(s) is not None


def names_it(text: str) -> bool:
    """Its name at the start or the end of what was said."""
    s = clean_transcript(text)
    return _LEADING.search(s) is not None or _TRAILING.search(s) is not None


_CALLED_OFF = re.compile(
    r"(?:^|[,.;!?\u2026-]\s*)(?:(?:oh|no|ok|okay|um|uh|actually|you know what|please|wait)[\s,.]+)*(?:never ?mind|forget (?:it|that|about it)|scratch that|cancel that)(?:[\s,]+(?:please|thanks|thank you))?\W*$",
    re.I,
)


def called_off(text: str) -> bool:
    """"Search for dogs. Actually, never mind.": nothing is to be done.
    "Scratch that" by itself is about what was just written, and "play
    Nirvana, Nevermind" is a record."""
    said = clean_transcript(text).strip()
    if re.fullmatch(r"(?i)\W*(?:(?:no|oops|wait|actually|ok|okay)[\s,]+)*scratch that\W*", said):
        return False
    if re.search(r"[a-z],? Nevermind\W*$", said) and re.match(r"(?i)\W*(?:play|put on|listen to|search|find|look up)\b", said):
        return False
    return _CALLED_OFF.search(said) is not None


def before_called_off(text: str) -> str:
    """What was said before it was called off."""
    said = clean_transcript(text).strip()
    m = _CALLED_OFF.search(said)
    return said[: m.start()].strip(" ,.;!-") if m else said


def without_name(text: str) -> str:
    """ "Hey Freefall, open notepad" as "open notepad"."""
    s = _TRAILING.sub("", _LEADING.sub("", text.strip())).strip()
    return s[:1].upper() + s[1:] if s and s != text.strip() else (s or text)


# A sentence that stops on one of these goes on.
_HANGS = re.compile(
    r"(?:^|\s)(?:a|an|the|my|your|his|her|their|our|this|to|for|of|on|in|at|with|from|by|into|onto|about|and|or|but|then|"
    r"that|which|so|because|if|when|while|until|called|named|saying|says|is|are|was|um|uh|er|erm|like|than|as|say|"
    r"search|type|write|find|open|click|go|play|send|put|make|tell|add|set|turn|change|move|drag|want|wants|need|"
    r"please|can|could|will|would|you|i|me to|and also|also|plus|dot|at the|the word|press|look)$"
)


def hangs(text: str) -> bool:
    """Whether the sentence is clearly not over: they are thinking of the next word."""
    raw = clean_transcript(text).strip()
    if raw.endswith((",", "...", "\u2026", "-", ":")):
        return True
    s = _norm(raw)
    if not s:
        return False
    words = s.split()
    if words == ["right"]:
        return True  # "write", as speech models hear it alone
    if raw.endswith(("?", "!")) and len(words) > 2:
        return False
    if len(words) >= 2 and words[-1] in ("like", "that", "this", "in", "on", "you", "is", "are", "as", "at", "look", "play"):
        # "click that", "zoom in", "turn it on", "see how you are", "press play"
        return words[-1] in ("is", "are", "as", "at") and not raw.endswith("?")
    return _HANGS.search(s) is not None


_ASKS = re.compile(r"^\W*(?:who|what|what's|when|where|which|why|how|is|are|was|did|does|do|has|have)\b", re.I)
_NOT_NAMES = frozenset("i i'm i'll i'd i've monday tuesday wednesday thursday friday saturday sunday".split())


# "Dad, what time is the football on, do you know?"
_TO_ONE_OF_US = re.compile(
    r"\W*(?:(?:hey|oi|hi|so|right|and|but|um|oh|ok|okay|well)[\s,]+)*(?:mum|mom|mummy|mommy|dad|daddy|nan|nana|gran|granny|grandma|grandad|grandpa|auntie|uncle|everyone|everybody|guys|kids|darling|sweetheart|honey|love|mate)\b(?:\s*,\s+(?:can|could|do|did|does|are|is|have|has|will|would|shall|should|stop|leave|give)|\s*,?\s+"
    r"(?:what|where|when|why|how|which|(?:can|could|do|did|are|have|will|would)\s+(?:you|we|i)|come|look|guess|don'?t|i|i'm|i'll|i've|we|we're|you|you're|it's|there's))\b", re.I
)
_ANYBODY = re.compile(r"\W*(?:(?:right|so|ok|okay|and|now|well|hey)[\s,]+)*(?:who(?:'s|\s+is)?\s+(?:wants?|wanting|fancies|having|hungry|thirsty|coming)|(?:does\s+)?any(?:one|body)\s+(?:want|fancy|for|hungry|coming|seen))\b", re.I)


def to_one_of_us(text: str) -> bool:
    """Said to somebody in the room, whatever it is about."""
    said = clean_transcript(text)
    return _TO_ONE_OF_US.match(said) is not None or _ANYBODY.match(said) is not None


# "Great stuff, like it and follow them as well", with a video in front of them.
LIKES_IT = re.compile(
    r"\W*(?:(?:please|can\s+you|could\s+you|and|then|just|ok|okay|so|now)[\s,]+)*(?:like|follow|subscribe\s+to)\s+(?:it|this|that|them|him|her)(?:\s+(?:and\s+)?(?:like|follow|subscribe(?:\s+to)?)(?:\s+(?:it|this|that|them|him|her))?)?(?:\s+(?:as\s+well|too|please|for\s+me|also))*\W*", re.I
)


def names_in_question(text: str) -> set[str]:
    """The names in a question ("What does Dana want?"): capitals after the first word."""
    if _ASKS.match(text) is None:
        return set()
    words_ = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", text)[1:]
    return {w.lower().removesuffix("'s") for w in words_ if w[:1].isupper() and w.lower() not in _NOT_NAMES}


_POINTS_BACK = re.compile(r"\b(?:he|she|they|it|it's|this|that|that's|him|her|them|these|those|there)\b", re.I)


# "So she was like, delete my number", "come here, close the window".
_TALK = re.compile(r"\b(?:said|says|told|tells|asked|goes|(?:was|were|is|are|am|'s|'re|'m) like|come (?:here|over|in)|sit down|get up|hurry(?: up)?)\b", re.I)


def clauses(text: str) -> list[str]:
    """"Shh, the baby is sleeping, turn the sound off": the request is the
    last of three. Nothing when one person tells another what was said."""
    if _TALK.search(text):
        return []
    return [c for c in re.split(r"[.!?;,]\s+", clean_transcript(text)) if len(c.split()) > 1 or c.strip(" .!?")]


_WANTS_TO_KNOW = re.compile(
    r"\b(?:(?:wants?|wanted|needs?|like|love|trying|dying|curious) to (?:know|find out|see)|wonder(?:s|ing)?|(?:do you|does anyone) know)\b.{0,16}?\b(?:how|what|who|when|where|why|which|if|whether)\b(?P<it>.*)", re.I
)


def wants_to_know(text: str) -> bool:
    """"My brother wants to know how many legs a spider has": a question about
    the world, not about one of the people in the room."""
    m = _WANTS_TO_KNOW.search(clean_transcript(text))
    return m is not None and len(m["it"].split()) > 1 and re.search(r"\b(?:you|your|we|our|he|she|they|his|her|their|him|them|us|dad|mom|mum)\b", m["it"], re.I) is None


_EDITS = re.compile(
    r"^\W*(?:(?:please|can you|could you|ok|okay|now|just|and|then|no|actually)[\s,]+)*(?:take out|delete|remove|erase|get rid of|cross out|change|replace|fix|correct|move|make it|it should)\b(?P<what>.+)", re.I
)


_COMES_OFF = re.compile(r"\b(?:the|my)\s+(?P<what>[\w' ]{2,40}?)\s*,?\s+(?:(?:so|and)\s+)?(?:(?:that|it|they)(?:\s+one)?\s+)?(?:can|should|could)\s+(?:come\s+off|go\s+now|be\s+(?:crossed|ticked|taken)\s+off)\b", re.I)
_TAKES_OUT = re.compile(r"\W*(?:(?:please|can you|could you|so|just|and|now)[\s,]+)*(?:take\s+out|change|replace|cross\s+out|delete|remove)\s+(?P<what>.+?)(?:\s+(?:and|with|to)\b.*)?[.!?]*$", re.I)


def words_to_edit(text: str) -> list[str]:
    """The words that may stand in the text in front ("take out the bit about dogs")."""
    small = "about that this with from have even just part they them their there word words line instead should".split()
    if m := _EDITS.match(clean_transcript(text)):
        return [w for w in re.findall(r"[^\W\d_]{4,}", m["what"]) if w.lower() not in small][:5]
    if m := _COMES_OFF.search(text):  # "I've paid the gas so that can come off"
        return [w for w in re.findall(r"[^\W\d_]{3,}", m["what"]) if w.lower() not in ("the", "and", "one", "now", "for", "our", "has", "was", *small)][-3:]
    # "I sound like a bank manager. Take out regards and put lots of love instead"
    told = [m for c in re.split(r"(?<=[.!?])\s+", clean_transcript(text)) if not _TALK.search(c) and (m := _TAKES_OUT.match(c))]
    return [w for m in told for w in re.findall(r"[^\W\d_]{4,}", m["what"]) if w.lower() not in small][:3]


def asks_on(text: str) -> bool:
    """"What does she want?" right after "open the one from Dana"."""
    s = clean_transcript(text)
    return _ASKS.match(s) is not None and len(s.split()) <= 10 and _POINTS_BACK.search(s) is not None and re.search(r"\byou(?:r|'re)?\b", s, re.I) is None


# "Tell Dana I can't make it" with a mail in front of them.
TELL = re.compile(
    r"^\W*(?:(?:please|can you|could you|ok|okay|now|just)[\s,]+)*(?:(?:tell|let|ask|thank|write|answer|reply)\s+(?!you\b)\w+"
    r"|(?:put|move|throw|send)\s+(?:this|that|it)\b.*\b(?:trash|bin|garbage|trash can|spam|archive|folder)\W*$)",
    re.I,
)
# "Keep playing" with a video in front of them.
MEDIA = re.compile(
    r"^\W*(?:(?:please|can you|could you|ok|okay|now|just|right|so|well|then|go on then|yeah|yes)[\s,]+)*(?:keep (?:playing|going)|continue(?: (?:playing|watching|with (?:it|this|the \w+)))?|unpause|resume|go on|freeze|stop playing|shut it up|silence(?: it)?|quiet(?: please)?|no (?:sound|audio)|make it (?:be )?quiet|"
    r"(?:carry|keep|go) on(?: (?:playing|watching|with (?:it|this|that|the \w+)))?|keep watching|start over|play it(?: again)?|play that again|rewind(?: it)?|skip (?:it|this|ahead|forward|back|the intro)|go (?:ahead|forward|back) (?:a bit|a little|\w+ seconds?))\W*$",
    re.I,
)
# "It's too loud" with a video in front of them.
TOO_LOUD = re.compile(r"^\W*(?:it(?:'s|\s+is)|that(?:'s|\s+is)|this\s+is)\s+(?:way\s+|a\s+(?:bit|little)\s+|much\s+)?too\s+(?:loud|quiet)\W*$", re.I)
THUMBS = re.compile(r"\W*(?:(?:a|big|give\s+(?:it|this|that)(?:\s+(?:one|video))?\s+a)\s+)*thumbs?[\s-]+(?:up|down)\b", re.I)
PLAYS = re.compile(r"\b(?:youtube|netflix|spotify|hulu|disney\+?|prime video|twitch|vlc|media player|soundcloud|vimeo)\b", re.I)
_POINTS_AT = re.compile(
    r"^\W*(?:(?:please|can you|could you|ok|okay|now|just|let's|i want(?: you)? to)[\s,]+)*(?:put on|play|open|click|pick|choose|show|go to|go on|watch|start|select|press|get|take)\b", re.I
)
_SHORT_ONES = frozenset("the and out you can get put not all for are was has had his her our its who why how now new old too any but off let see say did pdf jpg png txt mp3 doc xls bin".split())
_COMMON = frozenset("this that these those them they with from your what when where some one ones thing please back about over into just video videos".split())


# "Take it out of there again, would you?"
OUT_AGAIN = re.compile(r"(?:(?:take|get|put|throw)\s+(?:it|that|this|them|the\s+\S+(?:\s\S+)?)\s+(?:back\s+)?out(?:\s+of\s+(?:there|it|the\s+\w+|my\s+\w+))?|(?:remove|delete)\s+(?:it|that|this|them))(?:\s+again)?(?:\s*,?\s+(?:would|will|could|can)\s+you)?", re.I)
_OF_A_COMPUTER = re.compile(r"\b(wi-?fi|bluetooth|brightness|volume|battery|dark mode|night light|airplane mode|captions?|subtitles?|autoplay|full ?screen|headphones?|microphone|storage|updates?)\b", re.I)
_OF_THE_SCREEN = re.compile(r"\b(?:on (?:my|the|this) screen|(?:which|what) (?:app|program|website|web ?page|tab|file|folder)s?|(?:this|the) (?:web ?page|website|app|file|tab))\b", re.I)
_OF_A_VIDEO = re.compile(r"\b(?:how (?:long|many (?:views|likes|comments|minutes|subscribers))|who (?:made|makes|posted|uploaded|sings|is (?:this|that|singing|talking))|when (?:was|did) (?:this|that|it|they))\b", re.I)


# "Switch the wifi off, I want the kids off the internet", "Bluetooth on please"
_FLIPS = re.compile(
    r"\W*(?:(?:please|can\s+you|could\s+you|would\s+you|just|so|now|ok|okay|and|then|right)[\s,]+)*(?:(?:turn|switch|put)\s+(?:back\s+)?(?:(?:on|off)\s+)?)?(?:the\s+|my\s+)?"
    r"(?:wi-?\s?fi|bluetooth|dark\s+mode|night\s+light|a(?:ir|ero)plane\s+mode|flight\s+mode|captions|subtitles)(?:\s+(?:back\s+)?(?:on|off))?(?:\s+(?:again|now|please|for\s+(?:me|a\s+(?:bit|while|minute))))*\W*", re.I
)


# What a video, an advert or the TV says through the speakers: "don't forget to like and
# subscribe" must never press Like. Only what nobody says to a computer is here: whoever
# talks to it and is not heard is worse off than whoever watches a video.
_LIKES = r"(?:like|subscrib\w*|follow\s+(?:me|us|the)|bell|notifications?|thumbs)"
_FROM_A_VIDEO = re.compile(
    rf"\b(?:don'?t\s+forget|make\s+sure|be\s+sure|remember)\s+(?:to|you|and)\b[^.!?]*\b{_LIKES}\b"
    r"|\b(?:smash|crush|destroy|punch)\s+(?:that|the)\s+(?:like|subscribe|bell|button)"
    r"|\b(?:hit|ring|tap)\s+(?:that|the)\s+(?:notification\s+)?bell\b"
    r"|\b(?:hit|click|tap)\s+that\s+(?:like|subscribe|thumbs\s+up)\b"
    rf"|\b{_LIKES}\b[^.!?]*\b(?:if\s+you(?:'re|\s+are|\s+haven't|\s+enjoyed|\s+liked|\s+agree|\s+found)|for\s+more\s+(?:videos|content|like\s+this|tips)|so\s+(?:that\s+)?you\s+(?:don'?t|never|won'?t))\b"
    r"|\bif\s+you(?:'re|\s+are)?\s+(?:enjoyed|liked|new\s+here|enjoying|found)\b[^.!?]*\b(?:like|subscribe|thumbs|share|comment)\b"
    r"|\blet\s+(?:me|us)\s+know\s+(?:down\s+)?in\s+the\s+comments?\b|\b(?:leave|drop|post)\b[^.!?]*\bcomments?\b[^.!?]*\bbelow\b|\bcheck\s+out\s+the\s+links?\b|\blink\s+(?:is\s+)?(?:down\s+)?below\s+(?:to|for|and|so|if)\b|\blink\s+in\s+(?:the|my)\s+bio\b"
    r"|\b(?:thanks|thank\s+you)(?:\s+(?:so|very)\s+much)?\s+for\s+(?:watching|listening|tuning\s+in)\b|\bsee\s+you\s+(?:all\s+|guys\s+)?(?:in\s+the\s+)?next\s+(?:one|video|time)\b|\bwelcome\s+(?:back\s+)?to\s+(?:the|my|our|another)\s+(?:channel|show|video|episode|stream)\b"
    r"|\bin\s+(?:today's|this)\s+(?:video|episode)\s*,?\s+(?:we|we're|i'll|i'm\s+going|you'll)\b|^\W*(?:(?:but|and|so|now)\s+)*before\s+we\s+(?:get\s+started|begin|start)\b|\b(?:our|today's|this\s+video's)\s+sponsors?\b|\bsponsored\s+by\b|\bstay\s+tuned\b|^\W*(?:and\s+)?coming\s+up\s+(?:next|after)\b"
    r"|\b(?:interrupt\w*|with|for)\s+(?:\w+\s+){0,3}breaking\s+news\b|\bback\s+to\s+you\s+in\s+the\b|\bcode\s+\w+\s+(?:for|at|to\s+get)\b[^.!?]*\b(?:off|free|discount)\b|\bget\s+(?:one|the\s+second|a\s+second\s+one|another\s+one)\s+(?:completely\s+)?free\b"
    r"|\b(?:order|get|claim)\s+yours\s+(?:now|today)\b|\b(?:call|sign\s+up|join|donate|register)\s+(?:us\s+)?(?:now|today)\b|\b(?:visit|find|search\s+for|follow|join)\s+us\s+(?:on|online|at)\b|\bfollow\s+me\s+on\b|\byour\s+call\s+is\s+important\b|\bpress\s+\w+\s+for\s+(?:english|spanish|more\s+(?:options|information)|customer|sales|support)\b"
    r"|\bfor\s+(?:\w+\s+)?(?:\d+|ten|twenty|thirty|forty|fifty|hundred|thousand|million)\s+points\b|\block\s+in\s+your\s+answer\b"
    r"|\byou(?:'re|\s+are)\s+(?:going\s+to|gonna)\s+want\s+to\b|\b(?:first|next|last)\s+thing\s+you(?:'ll)?\s+want\b|^\W*(?:(?:and|so|now|then|okay|ok)\s+)*once\s+you(?:'ve|\s+have)\s+done\s+(?:that|this)\b"
    r"|\bshare\s+(?:this|it)\s+with\s+(?:a\s+friend|someone|anyone)\s+who\b|\b(?:he|she|they)\s+said\s*,\s+just\b", re.I
)
# "Smash that like button.", "click join now": short, and about a button that is there.
_JUST_THE_BUTTON = re.compile(r"\W*(?:(?:please|and|now|just|go\s+on|can\s+you)[\s,]+)*(?:smash|hit|click|tap|press|ring)\s+(?:on\s+)?(?:(?:that|the)\s+)?\w+(?:\s(?!for\b|if\b|so\b)\w+){0,2}(?:\s+(?:please|for\s+me))?\W*", re.I)
# "Email Dana saying see you next time": words to write or to look for.
_THEIR_WORDS = re.compile(r"\b(?:e-?mail|mail|reply|answer|write|type|tell|say|saying|says|message|send|put|add|note|search|look\s+up|google|find\s+(?:me|the|a|an)|play|open|called)\b", re.I)


def from_a_video(text: str) -> bool:
    text = re.sub(r"[\u2018\u2019]", "'", text)
    m = _FROM_A_VIDEO.search(text)
    return m is not None and len(text.split()) > 2 and _JUST_THE_BUTTON.fullmatch(text) is None and _THEIR_WORDS.search(text[: m.start()]) is None


def flips_a_switch(text: str) -> bool:
    return any(_FLIPS.fullmatch(c) and re.search(r"\b(?:on|off)\b", c, re.I) for c in re.split(r"[.!?;,]\s+", clean_transcript(text)))


TOO_DARK = re.compile(
    r"\W*(?:(?:oh|ugh|god|this|now)[\s,]+)*(?:it's|it\s+is|this\s+is|that's|everything's|everything\s+is)\s+(?:\w+\s+){0,2}?(?:too\s+)?dark(?:\s+(?:on\s+)?(?:here|now))?[\s,.;]+(?:(?:and|so|please|can\s+you|could\s+you|just)[\s,]+)*"
    r"(?:put|turn|make|switch|change|set)\s+(?:it|that|this|everything)\s+(?:back(?:\s+to\s+(?:normal|how\s+it\s+was|the\s+way\s+it\s+was|light))?|to\s+(?:normal|light)|off|light(?:er)?(?:\s+again)?|normal(?:\s+again)?)(?:\s+(?:please|again))*\W*", re.I
)
_SWITCH_OF_A_COMPUTER = re.compile(r"\b(?:wi-?\s?fi|bluetooth|dark\s+mode|night\s+light|a(?:ir|ero)plane\s+mode|flight\s+mode)\b", re.I)
_AND_FLIP_IT = re.compile(r"\b(?:and|so|then|if\s+(?:it|so|not)[\w' ]{0,12}?,?)\s+(?:please\s+)?(?:just\s+)?(?:put|turn|switch)\s+(?:it|that)\s+(?:back\s+)?(?:on|off)\b", re.I)
_LOOKS_IF = re.compile(r"\W*(?:(?:please|can you|could you|so|just|and|now)[\s,]+)*(?:go\s+and\s+)?(?:see|check|look|find\s+out)\s+(?:if|whether)\b", re.I)


def asks_about(text: str, title: str, names: list[str]) -> bool:
    """A question about what stands on the screen in front of them: a switch
    it shows ("is the wifi even on?"), or the video that is open."""
    for c in re.split(r"(?<=[.!?])\s+", clean_transcript(text)):
        if _LOOKS_IF.match(c) and re.search(r"\b(?:he|she|they|we|you)\b", c, re.I) is None:
            c = clean_transcript(text)  # "nothing will load, it must be the wifi. Go and see if it's off"
            if _SWITCH_OF_A_COMPUTER.search(c) and _AND_FLIP_IT.search(c):
                return True  # "... and if it is put it on": wherever that switch is
            if (thing := _OF_A_COMPUTER.search(c)) and any(re.sub(r"\W", "", thing[1].lower()).removesuffix("s") in re.sub(r"\W", "", n.lower()) for n in [title, *names]):
                return True
            continue
        if _ASKS.match(c) is None or re.search(r"\byou(?:r|'re)?\b", c, re.I):
            continue
        thing = _OF_A_COMPUTER.search(c)
        if thing and any(re.sub(r"\W", "", thing[1].lower()).removesuffix("s") in re.sub(r"\W", "", n.lower()) for n in [title, *names]):
            return True
        if _OF_THE_SCREEN.search(c) and re.search(r"\b(?:he|she|they|we|mum|mom|dad|his|her|their|our)\b", c, re.I) is None:
            return True
        if _OF_A_VIDEO.search(c) and _POINTS_BACK.search(c) and PLAYS.search(title):
            return True
    return False


_LOOKED_UP = re.compile(r"\W*(?:(?:so|and|ok|okay|right|now|hey|um+|uh)[\s,]+)*(?:how\s+(?:do|can|to|does|much|many|long|far|old|tall|big|deep|high)|what(?:'s|\s+is|\s+are|\s+was|\s+does|\s+time)|who(?:'s|\s+is|\s+was|\s+invented|\s+wrote)|when(?:'s|\s+is|\s+was|\s+does|\s+did)|where(?:'s|\s+is|\s+can|\s+do)|why\s+(?:is|are|do|does))\b.*", re.I | re.S)


def to_look_up(text: str) -> bool:
    """A question about the world, nothing in it about the people in the room."""
    said = clean_transcript(text)
    return _LOOKED_UP.fullmatch(said) is not None and 4 <= len(said.split()) <= 25 and re.search(r"\b(?:you|your|he|she|they|his|her|their|him|them|us|we|our|dad|mom|mum|dinner|supper|that|this|it)\b", said, re.I) is None


def names_on_screen(text: str, shown: str) -> bool:
    """"Can you put on the pasta one" with a video called "10 minute pasta" in
    front of them: said to the computer."""
    if _POINTS_AT.match(text) is None:
        return False
    said = {w for w in re.findall(r"[^\W\d_]{4,}", text.lower())} - _COMMON
    return bool(said & set(re.findall(r"[^\W\d_]{4,}", shown.lower())))


_SENTENCE = re.compile(r"(?<=[.!?])\s+|[;,]\s+(?:(?:and|so|then|but)\s+)*")
_WRITES_IT = re.compile(r"(?:write|type|jot|scribble|put\s+down|note\s+down|take\s+(?:this|that|it|a\s+note)\s+down|take\s+down|get\s+(?:this|that)\s+down)\b", re.I)
_OF_A_TEXT = re.compile(r"\b(?:sentences?|lines?|words?|paragraphs?|title|heading|headline|full\s+stop|question\s+mark|exclamation\s+mark|comma|capitals?|capital\s+letters?|spelling|text|bullet\s+points?)\b", re.I)
# "Add butter to the bottom of the list", "put that at the very end"
_ENDS_OF_A_TEXT = re.compile(r"\b(?:(?:to|on|at|in)\s+(?:the\s+)?(?:very\s+)?(?:bottom|end|top|start|beginning)(?:\s+(?:of\s+(?:it|this|that|the\s+(?:list|page|note|text|letter|document|file)))|\W*$|\s+saying\b)|to\s+(?:the|my)\s+(?:\w+\s+)?list)\b", re.I)
# "Turn the sound back on", with a video in front of them.
# Words to write, not a thing to put somewhere: "put see you at six".
PUT_WORDS = re.compile(
    r"\W*(?:(?:and|then|now|ok|okay)[\s,]+)*(?:underneath|under|below|beneath)\s+(?:that|this|it)\s*,?\s+(?:(?:can\s+you|please|just)\s+)*(?:put|write|add|type)\s+\w|"
    r"\W*(?:(?:new|next)\s+(?:line|paragraph)\b(?!\s+(?:of|in|for|from)\b)|on\s+(?:a|the)\s+(?:new|next)\s+line\b)|"
    r"\W*(?:(?:please|can\s+you|could\s+you|now|just|and|then|ok|okay)[\s,]+)*put\s+(?!(?:the|an?|some|your|my|his|her|our|their|its?|that|this|them|those|these|him|me|us|you|on|in|off|out|up|down|away|back|more|less|another|one|two|three|"
    r"all|both|everything|something|anything|\w+\s+(?:on|in|off|out|up|down|away|back|to|at|under|over|into|onto|by|with|next)\b(?!\s+(?:six|seven|eight|nine|ten|noon|\d)))\b)\w+(?:\s+\S+){1,}", re.I
)
OF_THE_SOUND = re.compile(r"(?!.*\b(?:radio|telly|tv|television|stereo|phone\s+(?:sound|volume))\b)\b(?:kill|cut|lose)\s+(?:the|that)\s+(?:sound|volume|audio|noise)\b|\bthumbs[\s-]+(?:up|down)\s+(?:for|to|on)\s+(?:this|that|it)\b|\b(?:them|those|the|these)\s+words\s+(?:along|at|across)\s+the\s+bottom\b|"
    r"\b(?:put|get|have|show|turn|switch)\b[^.!?]*\b(?:(?:the|some)\s+)?(?:words|captions?|subtitles?)\s+(?:(?:along|at|on|across|down)\s+(?:the\s+)?(?:bottom|screen)|up|on|back\s+on|off)\b|(?!.*\b(?:radio|telly|tv|television|stereo|phone|speaker|kettle|oven)\b)\b(?:turn|put|switch|get|bring)\s+(?:(?:the|my)\s+)?(?:sound|volume|audio)\s+(?:back\s+)?(?:on|up|down|off)\b|\b(?:turn|put|switch)\s+(?:back\s+)?(?:on|off|up|down)\s+(?:the\s+)?(?:sound|volume|audio)\b", re.I)
_OF_A_MAIL = re.compile(r"\b(?:drafts?|e-?mails?|(?:this|that|the)\s+messages?|subject|inbox|recipient|attachment|reply)\b", re.I)
_ONLY_ON_A_SCREEN = re.compile(r"\b(?:print\s+(?:box|dialog|window|preview|page|thing)|pop-?ups?|dialog(?:ue)?\s*box|tabs?|browser|web\s?(?:page|site)s?|cursor|taskbar|desktop\s+icon|search\s+(?:box|bar)|address\s+bar|scroll\s?bar|screenshot)\b", re.I)
_ON_HERE = re.compile(r"\bon\s+(?:here|this\s+(?:page|site|website|channel)|youtube|google|amazon|wikipedia)\b", re.I)
_LOOKS = re.compile(r"(?:see|check|find|look|search|tell\s+me|show\s+me|get\s+me|is\s+there|are\s+there)\b", re.I)
_WITH_FILES = re.compile(r"(?:chuck|throw|bin|toss|trash|delete|remove|get\s+rid|rename|copy|move|put|stick|open|call|zip|sort)\b", re.I)
_TO_SOMEBODY = re.compile(r"\b(?:you|your|yourself|yours)\b", re.I)
_AN_ADDRESS = re.compile(r"\S@\S+\.\w|\b\w+\s+at\s+\w+\s+dot\s+(?:com|org|net|edu|co)\b", re.I)
_LETS_KNOW = re.compile(r"(?:let|tell|write|e-?mail|send|ask|invite|message|forward|drop|remind|thank|answer|reply)\b", re.I)


def fits_the_front(text: str, app: str, writes: bool, mail: bool, names: list[str]) -> bool:
    """A request in the middle of a remark that only makes sense for what is
    in front of them: "Take the last sentence out, I'd rather not bring it up"
    with a letter open, "those blurry ones, chuck them out" among files."""
    from ..brain import plans, restraint

    if _TALK.search(text):
        return False
    said = [restraint.bare(c).strip(" .!?") for c in _SENTENCE.split(clean_transcript(text))]
    said = [c for c in said if c and not _TO_SOMEBODY.search(re.sub(r"(?i)\b(?:can|could|would|will) you\b|\bwould you\W*$", "", c))]
    asks = [c for c in said if re.match(rf"(?:{plans._VERB}|stick|chuck|bin|toss|throw|lose|jot|get rid|take|bring|wipe|clear|erase|scrap|rub)\b", c, re.I)]
    if any(_LETS_KNOW.match(c) for c in said) and _AN_ADDRESS.search(text):
        return True
    if (writes or mail) and any(_WRITES_IT.match(c) for c in said) or writes and any(_OF_A_TEXT.search(c) for c in asks):
        return True
    if writes and any(re.search(r"\b(?:off|from|to|on)\s+(?:this|the|my|that)\s+(?:\w+\s+)?list\b", c, re.I) or plans._CLEAR.fullmatch(c) for c in asks):
        return True  # "take Derek off this list", "wipe the lot"
    if (writes or mail) and any(re.match(r"(?:add|put|stick|write)\b", c, re.I) and (_ENDS_OF_A_TEXT.search(c) or _OF_A_TEXT.search(c)) for c in asks):
        return True
    if mail and any(_WITH_FILES.match(c) or re.match(r"(?:archive|mark|star|answer)\b", c, re.I) for c in asks):
        # "Put the bank one and the library one in the trash": both are listed.
        mine = {w.removesuffix("s") for c in asks for w in re.findall(r"[^\W\d_]{4,}", c.lower())} - _COMMON
        if len(mine & {w.removesuffix("s") for n in names for w in re.findall(r"[^\W\d_]{4,}", n.lower())}) > 0 and any(re.search(r"\bones?\b|\bfrom\b", c, re.I) for c in asks):
            return True
    if mail and any(_OF_A_MAIL.search(c) for c in asks) or app and any(_ONLY_ON_A_SCREEN.search(c) for c in asks):
        return True
    if TOO_DARK.fullmatch(text) and any("dark mode" in n.lower() for n in names):
        return True
    if app and any(_LOOKS.match(c) and _ON_HERE.search(c) for c in said):
        return True
    if app == "explorer" and any(_WITH_FILES.match(c) for c in said):
        mine = {w.removesuffix("s") for w in re.findall(r"[^\W\d_]{3,}", text.lower())} - _COMMON - _SHORT_ONES
        return bool(mine & {w.removesuffix("s") for n in names for w in re.findall(r"[^\W\d_]{3,}", n.lower())})
    return False


def plain_question(text: str) -> str:
    """"We're having an argument. Which planet's the biggest?": the question,
    when it is about nobody in the room."""
    *before, last = re.split(r"(?<=[.!?])\s+", clean_transcript(text).strip())
    if not before or _ASKS.match(last) is None or len(last.split()) < 3:
        return ""
    return "" if re.search(r"\b(?:you|your|we|our|us|he|she|they|his|her|their|him|them|my|mum|mom|dad|it|this|that)\b", last, re.I) else last


def words_asked_about(text: str) -> list[str]:
    """What a question at the end names, to look for in the open text."""
    last = re.split(r"(?<=[.!?])\s+", clean_transcript(text).strip())[-1]
    if _ASKS.match(last) is None or re.search(r"\b(?:you|your|he|she|they)\b", last, re.I):
        return []
    small = _COMMON | frozenset("which where when does have need want much many long time will about would should could there their next first last".split())
    return [w for w in re.findall(r"[^\W\d_]{4,}", last) if w.lower() not in small][:4]


_QUICK = re.compile(
    r"(?:(?:please|now|ok|okay)\s+)*(?:"
    # Not "click the channel" (... logo) or "close this" (... tab): more may come.
    r"(?:click|press|tap|hit)(?: on)? (?:the |my |that |this )?\w+ (?:button|link|icon)|"
    r"(?:mute|unmute|pause|resume|like|dislike|subscribe|unsubscribe|refresh|reload|skip|stop|undo|redo)"
    r"(?: (?:it|the (?:video|song|music|tab|window|page|file|ad)|this (?:video|song|tab|window|page|file|channel|ad)|to this channel))|"
    r"(?:play|close|minimi[sz]e|maximi[sz]e) (?:it|this (?:video|song|tab|window|page|file))|"
    r"(?:mute|unmute|pause|resume|undo|redo|refresh|reload|enter|escape|backspace)|"
    r"(?:scroll|page) (?:up|down)|scroll to the (?:top|bottom)|go (?:back|forward)|(?:next|previous) (?:video|song|tab|page|slide)|"
    r"(?:open|close|launch|start) (?:the )?(?:notepad|calculator|chrome|google chrome|settings|paint|spotify|word|excel|powerpoint|outlook|gmail|youtube|file explorer|a new tab|this tab)|"
    r"(?:go to|take me to|open up|switch to|go back to) (?:the )?(?:youtube|gmail|wikipedia|netflix|chrome|notepad|spotify|settings)|"
    r"(?:turn (?:it|the volume|the sound|the music) (?:up|down)|louder|quieter|full ?screen|exit full ?screen|show (?:me )?(?:the |my )?desktop)|"
    r"new tab|full screen|zoom (?:in|out)|volume (?:up|down)|(?:go |take me )?back to (?:my|the) (?:inbox|emails?|mail)"
    r")(?:\s+please)?"
)


BACK_TO_MAIL = re.compile(r"\W*(?:(?:so|and|now|please|ok|okay|right)[\s,]+)*(?:(?:go|take\s+me|get\s+me)\s+)?back\s+to\s+(?:my|the)\s+(?:inbox|e-?mails?|mail)(?:\s+(?:please|now|then))*\W*", re.I)
# "Close the tab" is whole, and it is the start of "close the tab with the
# recipe": these start after a somewhat longer quiet.
_UNLESS_MORE = re.compile(r"(?:(?:please|now|ok|okay)\s+)*(?:play|close|minimi[sz]e|maximi[sz]e) the (?:video|song|music|tab|window|page|file)(?:\s+please)?")


def quick_unless_more(text: str) -> bool:
    return _UNLESS_MORE.fullmatch(_norm(without_name(clean_transcript(text)))) is not None


def quick(text: str) -> bool:
    """A short command that is whole for sure: no need to wait for more quiet."""
    from ..brain import plans

    said = without_name(clean_transcript(text))
    return _QUICK.fullmatch(_norm(said)) is not None or (not hangs(said) and plans.closed(said))


def _follows(words: list[str], said: list[str]) -> list[bool]:
    """Which of `words` are in `said`, in its order."""
    at, out = 0, []
    for w in words:
        found = w in said[at:]
        if found:
            at = said.index(w, at) + 1
        out.append(found)
    return out


def without_echo(text: str, spoken: list[str]) -> str:
    """What the user said in a recording made while Freefall read `spoken`
    aloud: its own words at the start, back through the microphone, are left
    out. "" when all of it was Freefall."""
    raw = clean_transcript(text).split()
    words = [_norm(w) for w in raw]
    best = 0
    for said in spoken:
        own = _norm(said).split()
        if words == own:
            return ""
        if words and words[0] not in own and _DO_IT.match(" ".join(words)):
            continue  # "delete the last word", over "Deleted the last word."
        hits = _follows(words, own)
        for n in range(len(words), 1, -1):
            if hits[n - 1] and sum(hits[:n]) >= max(2, 0.75 * n):
                best = max(best, n)
                break
    return " ".join(raw[best:]).lstrip(" ,.-") if best else text


ADDRESSED_PROMPT = """You are the ears of a computer that is run by voice. A microphone hears everything in the room. Decide whether the words were said to the computer.
The computer has a screen, a mouse, a keyboard, speakers and the internet. It has no hands, no body and no family: it cannot fetch, clean, cook, wash, lift, touch, go anywhere or look after anybody, and it does not control lights, ovens or doors.
yes: a request, a command or a question that it can carry out on its screen or answer, also when it is short, clumsy or misheard: apps, pages, videos, buttons, files, mail, shopping sites and carts, typing, facts, sums, the weather, music.
no: anything said to a person or to oneself: about people, feelings, food, the house, things to carry or fetch, what someone did or said, plans for the day, a remark or an opinion with no request in it, a phone call, a video or a song playing.
Answer with one word: yes or no."""
_EXAMPLES = (
    ("subscribe to this channel", "yes"),
    ("yeah I told him we would be there at eight", "no"),
    ("what's twelve times seven", "yes"),
    ("did you eat already?", "no"),
    ("yes the one with the red car", "yes"),
    ("this movie is great", "no"),
    ("and so today we're going to look at how bridges work", "no"),
    ("I want to hear some jazz", "yes"),
    ("bring me the scissors please", "no"),
    ("no the other tab", "yes"),
    ("Mom, can you come here for a second?", "no"),
    ("where are you going tonight?", "no"),
    ("I can't read this, it's too small", "yes"),
    ("lunch was ten dollars", "no"),
    ("ouch, don't do that", "no"),
    ("go wash your hands", "no"),
    ("tell her I said thanks", "no"),
    ("put the milk back in the fridge", "no"),
    ("put this video in my playlist", "yes"),
    ("remove the lamp from my basket", "yes"),
    ("answer him okay thanks", "yes"),
    ("turn the fan on", "no"),
    ("turn the brightness down", "yes"),
    ("show grandpa your drawing", "no"),
    ("show me the photos from June", "yes"),
    ("did you call the doctor?", "no"),
    ("what did the teacher tell you?", "no"),
    ("sweep the floor", "no"),
    ("call your sister", "no"),
    ("get me a fork", "no"),
    ("hi, who is this?", "no"),
    ("the party was moved to Sunday", "no"),
    ("the game got cancelled", "no"),
    ("where did I leave my glasses?", "no"),
    ("okay goodnight", "no"),
    ("hand it to her", "no"),
    ("did the package arrive?", "no"),
    ("don't forget to follow the channel, see you in the next one", "no"),
    ("be quiet, the baby is sleeping", "no"),
)


def addressed_question(text: str, window: str, last: str) -> str:
    lines = [f'"{t}" -> {a}' for t, a in _EXAMPLES]
    if window:
        lines.append(f"(on the screen now: {window[:120]})")
    if last:
        lines.append(f"(the last thing it was asked: {last[:120]})")
    said = " ".join(text.split())[:300].replace('"', "'")
    return "\n".join([*lines, f'"{said}" ->'])
