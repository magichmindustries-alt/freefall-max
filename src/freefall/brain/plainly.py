"""Loose talk in plain commands.

People do not say "mute the video". They say "shh, the baby is sleeping, turn
the sound off". A rule for every way to say it is not possible, and a small
model that has to understand the sentence, find the button and write the line
all at once gets the sentence wrong. So when the words are not one of the
requests `plans` and `restraint` know, the model is first asked only for that:
the same request in the fewest plain words, without the picture (0.2 s, most
of it while the user finishes). With the question go the few sentences of
`said` that are most like this one. What comes back is then done like any
other request.

`plain` checks the answer against what was really said. A command that nothing
in the user's words speaks for, a word or a number of the model's own, or a
"don't" that got lost: the user's own words are used as they are.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache

from ..audio import attention
from . import buttons, chords, plans, restraint
from .said import SAID

SYSTEM = """You turn what a person says to their computer into plain commands. Write only the commands, each on its own line, in the order they are to be done. Leave out reasons, greetings, feelings and filler. Never add a command that was not asked for. When they correct themselves, only what they want in the end counts. Keep names, words to search for and words to write exactly as they were said.
Commands to use when one fits (... is what they named):
open ... | open chrome | open the file explorer | open the start menu | close ... | close this window | close all windows | minimize this window | show the desktop | go back to ...
go to ... | go to the ... home page | go back | refresh this page | open a new tab | close this tab | close the ... tab | close all tabs except ... | reopen the closed tab | go to the other tab | make the text bigger | make the text smaller | normal size | find the word ... on this page | print this page | scroll down | scroll up | scroll to the bottom | scroll to the top | click ...
search for ... | search google for ... | search youtube for ... | search wikipedia for ... | search amazon for ...
play the first video | play the last video | play the video about ... | play | pause | mute | unmute | next video | full screen | exit full screen | turn on the captions | turn off the captions
like | unlike | dislike | subscribe | unsubscribe | save this video | share | open the channel | show me the videos of this channel | show me the playlists of this channel | show the full description | show less
open the email from ... | open the email about ... | archive the email from ... | discard this draft | close this draft | reply ... | send an email to ... saying ... | send an email to ... with the subject ... saying ... | send it | open my email | delete this email | archive this email | go to the inbox | open the sent folder
write ... | on the next line write ... | add ... to the list | change ... to ... | delete the last word | delete the ... line | delete everything | fix the spelling | undo | save this file
turn on ... | turn off ... | open the ... folder | open the file ... | rename ... to ... | delete ... | make a new folder called ... | sort by date | sort by size | put this window on the left | put this window on the right
set the quantity to ... | add it to the cart | buy it | go to the cart | empty the cart | what is ...
A question stays as it is. When nothing fits, say it in as few words as you can, with their own words."""

_EXAMPLES = (
    ("YouTube, a video", "My hands are full, could you stop the music for a bit?", "pause"),
    ("YouTube", "I want to see something with dolphins", "search for dolphins"),
    ("the desktop", "What's the capital of Peru?", "What's the capital of Peru?"),
    ("Google", "I'm looking for a blue jacket, can you check on Amazon?", "search amazon for blue jacket"),
    ("Notepad", "It's Maria's turn, no wait, it's Anna's turn", "change Maria's to Anna's"),
    ("Notepad", "This text is wrong, take out the last word", "delete the last word"),
    ("Gmail", "I have to leave soon so just send him an email at joe@example.com that I'm on my way", "send an email to joe@example.com saying I'm on my way"),
    ("YouTube, a video", "How long is this one?", "How long is this one?"),
    ("Settings", "I can't see anything, it's so dark, change to the light look", "turn off dark mode"),
    ("YouTube, a video", "Oh that's a nice song, let me see who sings it, open their channel", "open the channel"),
    ("Shop", "Two of those please, and then take me to the checkout", "set the quantity to 2\nadd it to the cart\ngo to the checkout"),
    ("Notepad", "I don't need that text any more, close it up", "close this window"),
    ("the desktop", "The screen hurts my head, go to settings and make it dark", "open settings\nturn on dark mode"),
    ("the desktop", "Let me see my files", "open the file explorer"),
    ("Notepad", "I need a packing list: socks, shirts and a hat", "write a list with socks, shirts and a hat"),
    ("Gmail, the inbox", "Get me the one about the dentist", "open the email about the dentist"),
    ("Gmail, an open email", "Alright, that's enough, back to my mail", "go to the inbox"),
    ("Gmail, writing an email", "Forget it, I'll call them instead", "discard this draft"),
    ("File Explorer", "That's the wrong folder, up one please", "go back"),
    ("Gmail, the inbox", "Throw out the one from the phone company", "open the email from the phone company\ndelete this email"),
    ("the desktop", "I want to look something up online", "open chrome"),
    ("Gmail, the inbox", "Bin the ones from the gym and from Paul", "open the email from the gym\ndelete this email\nopen the email from Paul\ndelete this email"),
    ("YouTube", "Start the cooking one but keep it paused for now", "play the video about cooking\npause"),
    ("the desktop", "My science report, it's in the school folder I think, can you get it?", "open the school folder\nopen the file science report"),
    ("the desktop", "We're five people and it cost eighty, so get the calculator and split it", "open the calculator\nwhat is 80 divided by 5"),
    ("the desktop", "Where are my songs?", "open the Music folder"),
    ("the desktop", "I had a history essay somewhere, where is it? Open it", "open the file history essay"),
    ("Google", "I have to learn about volcanoes, use Wikipedia", "search wikipedia for volcanoes"),
    ("Gmail, the inbox", "I ought to write to my uncle, sam@example.com, that the parcel came. Only get it ready, I want to look at it first", "write an email to sam@example.com saying the parcel came, don't send it"),
    ("Gmail, writing an email", "Shut this letter but don't lose it, I'll do the rest tomorrow", "close this draft"),
    ("File Explorer", "Which of these is the newest? Put that at the top", "sort by date"),
    ("Google Chrome", "The letters are tiny, I can't see a thing", "make the text bigger"),
    ("YouTube, a video", "Press on that round picture of whoever made this", "click the channel logo"),
    ("YouTube, a video", "What did he say? I didn't get that, go back a bit", "rewind"),
    ("YouTube, a video", "Make that small again and switch the subtitles on while you're there", "exit full screen\nturn on the captions"),
    ("YouTube, a video", "I'm on the bus, so nothing out loud, but keep it running and get the text up so I know what they say", "mute\nturn on the captions"),
    ("YouTube, a video", "I'm back with my coffee, get it going again, and let me hear it now", "play\nunmute"),
    ("Shop", "Have they got garden chairs here? Look for one", "search for garden chairs"),
    ("Google", "Bring up the one from the BBC", "click the BBC one"),
    ("Pictures", "Those three wonky ones are no good, chuck them all out", "delete the three wonky pictures"),
    ("Notepad", "Leave a line and put best wishes", "on the next line write best wishes"),
)  # fmt: skip

# For each command, words of the user's that can mean it. One without an entry
# has to use a word they said.
_SPEAKS_FOR = tuple((re.compile(rf"(?:{a})\b", re.I), re.compile(b, re.I)) for a, b in (
    (r"(?:delete|remove) (?:this|the|that) (?:file|folder|document)$", r"\b(?:delet|remov|trash|bin|recycl)\w*\b.*\b(?:file|folder|document)|\b(?:file|folder|document)\b.*\b(?:delet|remov|trash|bin|recycl)"),
    (r"close this draft", r"\bclos|\bshut|put .*away|\bleave (?:it|this|that)\b|later|\bkeep (?:it|this|that)\b|\bsav|finish"),
    (r"close all windows", r"(?=.*(?:\ball\b|\bevery))(?=.*(?:\bclos|\bshut|\bquit|\brid of))"),
    (r"show less", r"\bless\b|\bshort|\bhide|\bsmall|collaps|too (?:much|long)"),
    (r"reopen the closed tab", r"\btab"),
    (r"make the text (?:a bit )?(?:bigger|smaller)", r"\bdown a (?:little )?bit|\bup a (?:little )?bit|\bbig|\blarg|\bsmall|\bzoom|\bread\b|\btiny|\bhuge|\bsee\b"),
    (r"normal size", r"normal|regular|usual|\bback\b"),
    (r"find the word", r"\bfind|\bsearch|\blook|\bwhere|\bsay"),
    (r"sort by date", r"\bdate|\bnew|\bold|recent|latest|\bsort|\border"),
    (r"sort by size", r"\bsize|\bbig|\blarg|\bsmall|\bsort"),
    (r"rename", r"\brenam|\bcall|\bname"),
    (r"make a new folder", r"\bfolder"),
    (r"put this window", r"\b(?:left|right|side)\b"),
    (r"discard", r"discard|throw|toss|delet|trash|\bbin\b|scrap|cancel|never ?mind|\brid of|forget|\bdrop|don'?t (?:need|want|send)|\bclos"),
    (r"empty the cart", r"don'?t (?:want|need) (?:any|all|them|these|those)\b|(?=.*(?:\bcart\b|basket|\bbag\b|trolley))(?=.*(?:empty|clear|remov|delet|\btake|\brid of|(?<!\bme )\bout\b|nothing|everything|throw))"),
    (r"delete everything", r"everything|\ball\b|\bwhole|\blot\b|clear|clean|\bwip|empty|start (?:over|again)|\btext\b|scratch|blank|what (?:i|i've|i have) (?:wrote|written|typed|put)"),
    (r"delete the last", r"\blast\b|\bfinal\b|just (?:typed|wrote|said)|\bthat word\b"),
    (r"delete|empty|clear|remove", r"delet|remov|eras|trash|\bbin\b|garbage|toss|throw|chuck|ditch|\brid of|don'?t need|don'?t want|clear|clean|wip(?:e|ing)|empty|tak(?:e|ing) .*(?:out|off|away)|discard|scrap|\bdrop|start over|\bgone\b|scratch|without"),
    (r"close this (?:tab|page|window)", r"^(?!.*\bclos\w*\s+(?:this|the|that|my)\s+(?:e-?mail|mail|message|letter|draft|video|menu|box|note|file|folder)\b).*(?:\bclos|\bshut|\bexit|\bquit|\brid of|done with|finished with|don'?t need|\bkill|get out|end it)"),
    (r"close", r"\bclos|\bshut|\bexit|\bquit|\brid of|done with|finished with|don'?t need|\bkill|get out|end it"),
    (r"minimi[sz]e|show the desktop", r"minimi|\bhid|desktop|wallpaper|background|out of the way|put .*away|\bdown\b"),
    (r"subscribe", r"\bsubscri|\bfollow|sign (?:me |us )?up|\bjoin"),
    (r"unsubscribe", r"unsubscri|unfollow|stop following|\bleave\b"),
    (r"like", r"\blik(?:e|ed)\b(?! (?:to|this channel|that channel))|thumbs? up|\blove|\bheart|\bsmash"),
    (r"unlike", r"\bunlik|\b(?:take|took|remov\w*|undo|un-?do|off|back|mean|meant|accident\w*|mistake|wrong|longer|cancel)\b.*\b(?:lik\w*|thumb\w*)|\b(?:lik\w*|thumb\w*)\b.*\b(?:off|back|undo|accident\w*|mistake|away|remov\w*|any ?more)\b"),
    (r"dislike", r"dislike|didn'?t (?:really |much )?like|\bdown\w* (?:the )?thumb|thumbs? down|\bhate|don'?t like"),
    (r"save this video", r"\bsav\w*\b(?![^.,;]{0,20}\b(?:file|page|note|document)\b)|\bkeep\b|later|playlist|\blose\b"),
    (r"save", r"\bsav|\bkeep\b|\blose\b|\bstore"),
    (r"share", r"\bshar"),
    (r"archive", r"archiv|\b(?:put|fil(?:e|ing)|tuck)\b.*away"),
    (r"paste", r"\bpast(?:e|ing)|\bcop(?:y|ied|ies)|\bmov|\bput\b"),
    (r"move", r"\bmov|\bshift|\bput\b|\bbelong|\bshould (?:be|go)\b|\bgoes\b|\bstick|\bdrag|\bpop\b|\bdrop|\btake\b"),
    (r"go to (?:the )?check ?out", r"\bbuy|\border|\bpay|purchas|check ?out|\btills?\b"),
    (r"reply|send|email|write (?:an? )?(?:e-?mail|message)", r"repl|respon|answer|\bwrit|\btell|\bsay|\blet\b|\bsend|mail|messag|\btext|\bask|\bthank"),
    (r"go to (?:the )?check ?out|buy|order", r"\bget (?:me|us) (?:one|it|this|that|two|them)\b.*\b(?:right now|right away|straight away|at once)\b|\bbuy|\border|\bpay|purchas|check ?out"),
    (r"add it to the cart", r"\b(?:pop|put|stick|chuck|bung|throw|toss) (?:them|it|these|those|this|that|one|both|two|three) in\b|\badd (?:them|it|these|those|one|both)\b|\bcart\b|basket|\bbag\b|trolley|take (?:it|this|that|them|one|two)|\b(?:grab|get) (?:me|us)\b|of (?:those|these|them)"),
    (r"go to the cart", r"\bcart\b|basket|\bbag\b|trolley|\bcomes? to\b|altogether|\btotal"),
    (r"(?:open|go to|show) (?:my )?subscriptions", r"subscri|\bi(?:'m)? follow|people i|channels i"),
    (r"set the quantity", r"\b(?:\d+|two|three|four|five|six|seven|eight|nine|ten|twelve|dozen|couple|another|more|less|fewer|one)\b"),
    (r"turn off", r"\boff\b|\blose\b|\bdrop\b|\bditch|disconnect|\bstop|disabl|\bshut|\bkill|no more|\brid of|\blight|bright|without|remov|don'?t want|don'?t need|in the way|annoying"),
    (r"turn on", r"\bon\b|connect|enabl|\bdark|\bwant|\bneed|\bshow|\bput|\buse|\bstart|\bwith\b|\bsee\b|\bread\b"),
    (r"mute", r"\bmut|quiet|silen|sound|noise|\bloud|\bhush|\bshh|shut (?:it|that|this) up|\bvolume|\baudio"),
    (r"unmute", r"unmut|sound|\bgoing\b|\bhear|\baudio|\bvolume|\bon\b"),
    (r"pause", r"\bpaus|\bstop|\bhold|freez|\bwait|\bbreak|moment|minute|second|for a bit|(?:don'?t|not|without) (?:(?:let|make|have) (?:it|that|this) )?(?:play|start)"),
    (r"play the first", r"\bfirst|\btop\b"),  # else it is one they named
    (r"play the last", r"\blast|\bbottom"),
    (r"play the video|play the (?:second|third|fourth|fifth|sixth)", r"\bplay|\bwatch|\bput|\bshow|\bopen|\bsee|\bvideo|\bone\b|\bclick|\bstart"),
    (r"play$|resume|continue", r"\bplay|resum|continu|carry on|\bkeep|\bback\b|\bgo(?:ing)?\b|start|unpaus|\blet it run|don'?t stop"),
    (r"next video", r"\bnext|\bskip|\bbor(?:ed|ing)|\banother|something (?:else|different)|a different one"),
    (r"rewind|go back a", r"rewind|\bback\b|again"),
    (r"full screen", r"\bfull|\bbig|\bwhole|\bfill|\blarge|\bentire"),
    (r"exit full screen", r"\bexit|\bsmall|\bshrink|\bleave|out of|normal|\bback"),
    (r"click the channel logo", r"channel|\bwho\b|made (?:this|it|that)|creator|\bguy|person|youtuber|picture|\blogo|\bicon"),
    (r"open the channel|show me the videos of this channel", r"channel|\bown page|(?:man|woman|guy)'s page|\bwho\b|made (?:this|it|that)|their|\bhis\b|\bher\b|\bthem\b|creator|\bguy|person|youtuber"),
    (r"show the full description", r"descri|\bmore\b|about it|details|chapter|\binfo|\bread\b"),
    (r"open (?:google )?chrome", r"internet|online|\bweb|browser|chrome|\bsurf|\bnet\b"),
    (r"open the file explorer", r"\bfile|folder|explorer|document"),
    (r"open the pictures folder", r"photo|pictur|\bpics|image"),
    (r"open the music folder", r"music|song"),
    (r"open the videos folder", r"video|movie"),
    (r"open the sent", r"\bsent\b|\bi sent\b|did .* (?:go|send)\b"),
    (r"go to the inbox", r"inbox|e?-?mail|\blist|\bback|\bmessages"),
    (r"open the email", r"mail|\bone\b|message|letter|\bopen|\bread|\bshow|from|about"),
    (r"open a new tab", r"\btab"),
    (r"close this tab", r"\btab"),
    (r"go to the other tab", r"\bother\b.*\btab|\btab\b.*\b(?:other|back)\b|\bback\b.*\btab|\bthe other one\b"),
    (r"go back", r"\bback|return|previous|before|\bundo"),
    (r"scroll to the (?:bottom|top)", r"\b(?:end|start|beginning|bottom|top|foot|head)\b|all the way"),
    (r"scroll", r"\b(?:end|start|beginning) of\b|scroll|\bdown|(?<!back )\bup\b|further|lower|higher|\bmore|bottom|\btop"),
    (r"undo", r"\bundo|\bback\b|oops|mistake|didn'?t mean|wrong|before"),
    (r"fix the spelling", r"spell|typo|mistake|misspel|\bcorrect|\bwrong"),
    (r"on the next line write", r"\bline|\benter|below|under|\bnext"),
    (r"\w+", r""),  # by its own words
))  # fmt: skip
# The user's "don't": the commands that would do it all the same.
_DONT = re.compile(
    r"\b(?:(?:don'?t|do not|without|never|not|shouldn'?t|wouldn'?t)\s+(?:(?:want|need|mean|like|wish|plan|say|ask|tell|have|ready|going|trying)\s+(?:(?:you|it|that|this|them|me)\s+)?to\s+)?"
    r"|(?:didn'?t|did not)\s+(?:want|need|mean|say|ask|tell|plan)\s+(?:(?:you|it|that|this|them|me)\s+)?to\s+)(?:(?:let|have|make)\s+(?:it|them|that|this)\s+)?(?:(?:just|even|actually|yet|to|be)\s+)?"
    r"(?!(?:need|want|like|mind|lose|hear|see|know|get|understand|have|care|mean|remember|think|a|an|the|my|really|so|too|very|that|in|on|at|sure|for|if|it)\b)([a-z]{3,})", re.I
)
_ALSO_SAID = {"send": "send|email|reply|write an email|write a message", "buy": "buy|order|go to the check", "pay": "buy|order|go to the check", "order": "buy|order|go to the check", "start": "play", "follow": "subscribe"}
# What the model likes to add of its own: left out when nothing speaks for it.
_OF_ITS_OWN = re.compile(r"(?:show less|normal size|close this draft|unsubscribe|unlike|save this file|make the text bigger|fix the spelling|refresh this page|open (?:google )?chrome|look|done)$")
# Things a page has: named by the user, they are what it is about.
_THINGS = re.compile(
    r"\b(playlist|subscription|histor|comment|shorts|notification|spam|junk|draft|starred|title|subject|attachment|profile|transcript|speed|"
    r"quality|subtitle|caption|bottom|top(?!ic)|setting|folder|channel|cart(?!oon)|basket(?!ball)|inbox|line|list(?!en)|tab(?!le)|refresh|reload|bookmark|download)\w*", re.I
)
# What a command may say that the user did not.
_COMMAND_WORDS = frozenset("move bookmark paste".split()) | frozenset(
    re.findall(r"[a-z]+", SYSTEM.split("Commands to use", 1)[1].split("A question stays", 1)[0].lower())
) - frozenset("science school gym cooking last bottom top".split()) | frozenset("logo remove divided multiply subtract plus minus times result asking second third fourth fifth dark mode wifi settings light bright pictures music documents downloads videos checkout rewind it is list with".split())
_SO_I_DONT = re.compile(r"\bso\s+(?:that\s+)?(?:i|we|it)\s+(?:don'?t|do not|never)\b", re.I)


# "Is there a video on mending them?" wants the video, not a yes.
_A_VIDEO_ON = re.compile(r"\b(?:is|are)\s+there\s+(?:an?|any|some)\s+(?:good\s+)?videos?\s+(?:on|about|of|for|showing|that\s+shows?)\s+\w[^.!?]*\?\W*$", re.I)


# A question, and yet something is to be opened.
_WANTS_IT_SHOWN = re.compile(
    r"\b(?:open|bring|show|put|pull|take|get|play|click)\s+(?:me\s+)?(?:it|that|them|there)\b|\bi'd\s+like\s+to\s+(?:see|watch|hear)\b|^\W*(?:(?:can|could|may)\s+(?:i|we)\s+(?:have|get|see)|have\s+a\s+look|let\s+me\s+see)\b"
    r"|^\W*(?:where\s+(?:do|can)\s+i\s+(?:find|see|get)|where(?:'s|\s+is|\s+are|\s+did)\s+my)\b|^\W*(?:do|have)\s+(?:they|you)\s+(?:got|have|sell|do|stock)\b|\bwhat\s+(?:have|did)\s+i\s+(?:been\s+)?(?:watch|got\s+(?:lying|sitting|on))", re.I
)
# What a question is answered with, and never by doing it: "is the wifi even on?"
_ANSWERS = re.compile(r"(?:search google|what|how|who|when|where|which|is|are)\b", re.I)
_A_QUESTION = re.compile(r"\W*(?:(?:so|and|but|hey|wait|hang\s+on|um+|uh|well|ok|okay|right)[\s,]+)*(what|where|who|whose|which|when|why|how|is|are|was|were|do|does|did|have|has|am|will)\b", re.I)


# A question, and after a comma what is to be done about it.
_THEN_AN_ORDER = re.compile(
    r"^(?:.*[a-z])\s*[,;?.]\s+(?:(?:and|so|just|please|(?:can|could)\s+you)\s+)*(?:show\s+me|open|play|close|shut|go\s+(?:back|to)|look\s+in|keep|leave|put|take\s+me|bring|move|delete|turn|switch|scroll|click|press|get\s+rid\s+of)\s+(?!(?:like|that\s+way)\b)\w+", re.I
)


def worth_asking(task: str) -> bool:
    """Words that may mean something plainer. Not a question, which is
    answered, and not words to write, which stay as they are."""
    said = restraint.bare(task)
    if buttons.plain_click(task):
        return False
    if _A_VIDEO_ON.search(task):
        return said.isascii() and len(said.split()) <= 60
    if attention.wants_to_know(task):
        return False
    if not said.isascii() or not 2 <= len(said.split()) <= 60:
        return False
    if plans._WRITING.match(said) or plans._MESSAGE.match(said) or plans.FIX_SPELLING.fullmatch(said.rstrip(" .!?")):
        return False
    if _WANTS_IT_SHOWN.search(task) and not attention.wants_to_know(task):
        return True  # "where's the calculator, bring it up"
    if _THEN_AN_ORDER.search(said):
        return True  # "do they ever write anything, show me their posts"
    asks = restraint.asks(said) and re.match(r"\W*(?:i|i'd|let|we)\b", task, re.I) is None  # "I need to read about sharks"
    return not asks or re.search(r"[.?!]\s+\S", said) is not None and not restraint.only_asks(task)


_EVERY_DAY = frozenset(
    "the and that this for you can could would please just with from have has had get got was are not but its it's i'm i've i'd i'll what where when how all one ones now then there here them they their him her his she he me my mine our your "
    "want need like know think going gonna will some any out off too very really so is it in on to of a an at up be do did does don't didn't can't".split()
)


@lru_cache(maxsize=1)
def _practice() -> tuple[list[tuple[str, str, str, frozenset]], dict[str, float]]:
    """The sentences of `said`, each with its words, and what a word tells:
    one that is in few of them tells much."""
    out = [(where, text, commands, _telling(text)) for where, text, commands in SAID]
    seen = Counter(w for *_, words in out for w in words)
    return out, {w: math.log((1 + len(out)) / n) for w, n in seen.items()}


def _telling(text: str) -> frozenset:
    words = [w for w in re.findall(r"[a-z']+", text.lower()) if w not in _EVERY_DAY]
    return frozenset([_short(w) for w in words] + [f"{_short(a)} {_short(b)}" for a, b in zip(words, words[1:])])


def _short(word: str) -> str:
    return re.sub(r"(?:'s|ing|ed|es|s)$", "", word) if len(word) > 4 else word


def like_this(task: str, window: str, most: int = 6) -> list[tuple[str, str, str]]:
    """What came nearest to it in practice, the nearest last."""
    practice, tells = _practice()
    mine = _telling(task)
    if not mine:
        return []
    place = window.split(",")[0]
    same = " ".join(task.lower().split())
    found = []
    for where, said, commands, words in practice:
        both = mine & words
        if not both or said.lower() == same:
            continue
        near = sum(tells[w] for w in both) / math.sqrt(sum(tells[w] for w in words) or 1)
        found.append((near * (1.25 if where == window else 1.1 if where.split(",")[0] == place else 1.0), where, said, commands))
    found.sort(key=lambda f: f[0], reverse=True)
    return [f[1:] for f in found[:most] if f[0] >= NEAR][::-1]


NEAR = 1.0


def question(task: str, window: str) -> list[tuple[str, str]]:
    """(role, text) of what the model is asked: the same examples each time,
    which it has read already, then the few that are most like this one."""
    out = [("system", SYSTEM)]
    for where, said, commands in (*_EXAMPLES, *like_this(task, window)):
        out += [("user", f"In front: {where}\nThey say: {said}"), ("assistant", commands)]
    return [*out, ("user", f"In front: {window}\nThey say: {' '.join(task.split())}")]


def where(app: str, title: str, mail: bool, rows: list) -> str:
    """The window in front in a few words."""
    if not app:
        return "the desktop"
    names = [n for n in re.split(r"\s+[-\u2013\u2014|]\s+", title) if n and restraint.plain(n) not in ("google chrome", "microsoft edge", "mozilla firefox")]
    name = names[-1] if names else app
    if mail:
        names = {restraint.plain(r[1]) for r in rows if r[0] in ("button", "link")}
        if any(n.startswith("discard") for n in names):
            return f"{name}, writing an email"
        return f"{name}, {'an open email' if names & {'reply', 'reply all', 'back to inbox'} else 'the inbox'}"
    if any("button" in r[0] and re.match(r"(?:pause|play|full ?screen|theater)\b", restraint.plain(r[1])) for r in rows):
        return f"{name}, a video"
    return name[:60]


def _stem(word: str) -> str:
    word = word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word  # "clocks" is their "clock"
    return word[: 4 if len(word) > 5 else 3]


def _stems(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z]{3,}", text.lower())}


def _numbers(text: str) -> set[str]:
    said = restraint._digits(re.sub(r"['\u2019]s\b|[.,;:!?]+(?=\s|$)", " ", text))
    return {f"{float(n):g}" for n in re.findall(r"(?<![A-Za-z\d.])\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3}\b)", "", said))}


# Words that say nothing a command could lose.
_SAYS_NOTHING = frozenset(
    "page screen thing things stuff bit little one ones please just now right again back up down out off over here there all some any more really "
    "want need like let lets see look get got give take put make have has had do does did would could should will gonna wanna so okay oh "
    "hey uh um well then also too very much let's i'm i'll i'd it's that's them they their his her him she he we us our you your im ive am was were "
    "been not no yes yeah never mind away new whole full first of the and then for with from this that these those they were actually maybe touch tad smidge hair notch instead pop grab flip its whats way once hang sorry".split()
) - {"first"}
_WHICH = re.compile(r"(?<!for a )\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|other|every|both|each|half)\b(?! (?:thing|time|of all|off|an? |the |thoughts?|(?:of )?(?:the |my )?screen)\b)", re.I)
# "Make it bigger, two or three goes": how often, not how many.
_GOES = re.compile(rf"\b(?:{restraint._N}|a few)(?:\s+or\s+{restraint._N})?\s+(?:goes|times|notches|clicks|steps)\b", re.I)
_IN_SENTENCES = re.compile(r"(?<=[.!?;])\s+")


_KEEPS = re.compile(r"\b(?:keep|save|hold on to|don'?t lose)\s+(?:it|this|that|them|what)\b", re.I)


def after_a_remark(task: str) -> str:
    """"Oh, I haven't signed it. Put love from Joan at the bottom.": the
    request is the last sentence, when that one stands by itself."""
    before, _, last = task.strip().rstrip(" .!?").rpartition(". ")
    if not before:
        before, _, last = task.strip().rstrip(" .!?").rpartition("! ")
    if not before and (m := re.fullmatch(r"(?P<a>.+?),\s+(?:and\s+)?so\s*,?\s+(?:(?:uh|um)\s*,?\s+)?(?P<b>(?:please|can (?:you|i|we)|could (?:you|i|we)|let's|just|" + plans._VERB + "|" + plans._ON_OFF + r")\s.+?)[ .!?]*|(?P<a2>.+?),\s+(?:and\s+)?(?P<b2>(?:please|can you|could you|would you)\s.+?)[ .!?]*"
        r"|(?P<a3>(?:i|i'm|i've|i'd|we|we're|we've|it's|he|she|they|there's|my|the)\s[^,;]{8,}?),\s+(?P<b3>(?:open|show me|go to|play|search for|close|find)\s.+?)[ .!?]*", task.strip(), re.I)):
        before, last = m["a"] or m["a2"] or m["a3"], m["b"] or m["b2"] or m["b3"]
    if not before.strip():
        return ""
    whole = plans._talked_round(restraint.bare(last))
    if plans._TWO_SIDES.fullmatch(whole) or plans._DISCARD.fullmatch(whole):
        return whole
    last = plans.without_stays(last)
    said, start = plans._talked_round(restraint.bare(last)), re.compile(rf"\W*(?:(?:please|can you|could you|just|then|and|now|don'?t|do not|never)\s+)*{plans._VERB}\b", re.I)
    if plans.SEND_IT.fullmatch(said) and not re.search(r"\b(?:don'?t|not|never|before|wait|until|unless)\b", before, re.I):
        return said  # "There, that reads very nicely. You can send it off."
    if plans._LET_KNOW.fullmatch(said) or plans._ONS_AND_OFFS.fullmatch(said) or before and (plans._TWO_SIDES.fullmatch(said) or plans._DISCARD.fullmatch(said) or chords._PRINT_BOX.fullmatch(said)):
        return said
    aside = re.sub(r"(?i)\s*,?\s+and\s+send\s+it(?:\s+off)?$|(?<=\S)\s+(?:that|saying|and say)\s.*$", "", said) if plans._MESSAGE.search(plans.parts(said)[-1]) else said
    if not before or len(said.split()) < 2 or start.match(said) is None or re.search(r"\b(?:but|don'?t|do not|not|never)\b", said, re.I):
        return ""
    if any(start.match(restraint.bare(c)) for c in re.split(r"[.!?]\s+", before)) or re.search(rf"[,;]\s+(?:(?:so|and|please|can you|could you|just|then)\s+)*{plans._VERB}\b", before, re.I):
        return ""  # that was a request too
    if re.search(r"\b(?:it|them|there|(?<!first )(?<!next )(?<!last )(?<!second )(?<!third )ones?|him|her|his|their|instead|too|also|as well)\b|\b(?:this|that|these|those)\b(?!\s+(?:page|video|window|tab|song|channel|email|mail|file|letter|text|note|description|site))", aside, re.I):
        return ""
    return said


_GONE = re.compile(r"\b(?:where(?:'s|\s+is|\s+has|\s+did)|gone|vanished|disappeared|lost|(?:bring|get|put)\s+(?:it|that|this|my\s+\w+)\s+back(?:\s+up)?|back\s+up)\b", re.I)


def gone_behind(task: str, windows: list) -> str:
    """"Where's my letter to Mr Khan gone? Bring it back up": the program with
    that name on its window, when it is just behind this one."""
    if _GONE.search(task) is None or re.search(r"\b(?:closed|tab|deleted)\b", task, re.I):
        return ""
    said = {w for w in re.findall(r"[a-z]{4,}", task.lower())} - {"where", "gone", "back", "bring", "this", "that", "just", "with", "google", "chrome", "window", "file"}
    fits = [app for app, title in windows if said & set(re.findall(r"[a-z]{4,}", title.lower()))]
    return fits[0].lower().removesuffix(".exe") if len(fits) == 1 else ""


def before_a_remark(task: str) -> str:
    """"Close this tab, I've read it.": why it is wanted asks for nothing more.
    Not for words to write or to search for, which may go on after a comma."""
    task = re.sub(r"(?i)\s*,\s*please(?=[.?!])", "", task)
    m = re.match(r"(?P<do>[^,.!?]+?)(?:\s*,|[.!?])\s+(?P<why>(?:(?:because|cause|since|as)\s+)?(?:i'm|i\s+am|i've|i\s+have|i|it's|it\s+is|we're|we|he|he's|she|she's|they|they're|my|that's|there's|this\s+is)\b.*)$", task.strip(), re.I | re.S)
    if m is None:
        return ""
    said, why = restraint.bare(m["do"]), m["why"]
    if said.endswith((" please", " thanks")):
        said = said.rsplit(" ", 1)[0]
    if len(said.split()) < 2 or plans._WRITING.match(said) or plans._MESSAGE.search(said) or plans._SEARCHING.match(said) or re.search(r"\b(?:it|them|that|there|(?<!\w )ones?)\b", re.sub(r"(?i)\bthe (?:\w+ ){1,2}ones?\b|\bthe one (?=with\b)|\bwith (?:the|a|my) (?:\w+ ){1,3}(?:on|in) (?:it|there)\b", "", said), re.I) and "that " not in said:
        return ""
    why = re.sub(r"(?i)^i (?:want|need|have|would like) to (?:give|show|send|copy|write|read|keep|put|tell) (?:it|this|that|them)\b[^,.;]*[.!]*$", "", why)  # what it is for
    why = re.sub(r"(?i)\b(?:i|we|he|she|they) (?:really |just )?don'?t (?:really )?(?:like|need|care|know|understand|have|use|even)\b", "", why)
    if re.match(r"copy\b", said, re.I):
        why = re.sub(r"(?i)^i don'?t (?:want|need) to (?:go there|open it|visit it|leave (?:this|here))\b[^.!?]*[.!]*$", "", why)
    if re.search(r"\b(?:want|need to|like|would|should|instead|not|don'?t|but|except|mean|meant|supposed)\b|\bi'd\b", why, re.I):
        return ""
    if any(restraint._ACTS.match(restraint.bare(c)) for c in re.split(r"[,;.!?]\s+(?:(?:so|and|then)\s+)*|\s+(?:and|so|then)\s+", why)):
        return ""  # another request
    return said


def _spoken_for(command: str, task: str) -> bool:
    entry = next((words for sign, words in _SPEAKS_FOR if sign.match(command)), None)
    return entry is not None and entry.search(task) is not None


def _named_after(task: str, command: str) -> bool:
    """"Get rid of the library one. No wait, keep that. It's the photos one I
    want gone": the photos are only named after what is to be kept."""
    said = re.split(r"(?<=[.!?;,])\s+", task)
    kept = max(i for i, c in enumerate(said) if _KEEPS.search(c)) if any(_KEEPS.search(c) for c in said) else -1
    what = {w for w in re.findall(r"[a-z]{3,}", command.lower()) if w not in _COMMAND_WORDS}
    before, after = (set(re.findall(r"[a-z]{3,}", " ".join(part).lower())) for part in (said[: kept + 1], said[kept + 1 :]))
    return kept >= 0 and bool(what) and what <= after and not what & before


def _forbidden(task: str, commands: list[str]) -> bool:
    """"But don't send it", and one of these would."""
    if any(re.match(r"close all windows(?! (?:except|but) \S)|delete everything|empty|clear", c) for c in commands) and re.search(r"\b(?:but|except|apart from|other than)\b", task, re.I):
        return True  # what they want kept is in none of them
    if _KEEPS.search(task) and any(re.match(r"(?:discard|delete|empty|clear)\b", c) and not _named_after(task, c) for c in commands):
        return True
    for verb in _DONT.findall(_SO_I_DONT.sub("", task)):
        verb = re.sub(r"(?<=[a-z]{3})(?:ing|ting|ning)$", "", verb.lower())
        if verb == "play" and any(c.lower().startswith("pause") for c in commands):
            continue
        if any(re.match(rf"(?:{_ALSO_SAID.get(verb, re.escape(verb))})", c, re.I) and not re.search(rf"\bdon'?t {verb}", c, re.I) for c in commands):
            return True
    return False


_SITE_NAMES = tuple(n for n in plans.SITES if n not in ("email", "e-mail", "emails", "mail", "inbox", "target", "scratch", "my gmail") and "." not in n)


# "Quantity six. Don't add it to the cart yet.": nothing about a cart is asked for.
_NOT_THAT = re.compile(r"(?:^|[.,;!]\s+|\s+(?:but|and)\s+)(?:(?:please\s+|just\s+)?(?:do not|don'?t|never)|(?<=but )not)\s+[^.,;!?]*", re.I)
# What a command says without its name.
_GOES_WITHOUT = (
    (r"subscribe", "channel|setting"), (r"captions", "bottom|top|subtitle|caption"), (r"^turn o", "setting"), (r"undo", "last"),
    (r"\b(?:first|second|third|fourth|fifth|sixth|last) (?:video|email|one|result|tab)", "list|top|bottom"), (r"^go back$", "folder|list"), (r"description", "list|chapter|title|part"),
    (r"\bfirst (?:\w+ )?line", "top|title|line"), (r"\bnext line\b", "bottom|line|list"), (r"write a list", "line|title"), (r"channel logo", "profile|top"),
)  # fmt: skip
_ON_A_VIDEO = re.compile(r"(?:full screen|mute|unmute|pause|like|dislike|subscribe|turn on the captions|save this video|share)$")


_TAKES_BACK = re.compile(r"(?:^|[,.;!?]\s+|\s)(?:no|sorry|actually|wait|hang on|hold on|i mean|i meant|make that|or rather)\b", re.I)


def _put_right(task: str, gone: set[str], find) -> set[str]:
    """What is still missing: "divided by eight, sorry, by nine" may lose its eight."""
    if not gone or not (turns := list(_TAKES_BACK.finditer(task))):
        return gone
    before, after = find(task[: turns[-1].start()]), find(task[turns[-1].end() :])
    return gone - (before - after) if after and len(gone) == 1 else gone


def _lost(task: str, commands: list[str], window: str) -> bool:
    """Whether something the user named is in none of the commands. "The second
    email" is not the inbox. In a sentence with a reason in it most words may
    go; in a short request each one counts."""
    text = " ".join(commands).lower()
    if re.search(r"\btwo\b", text) or len(commands) > 1:
        text += " both"
    if "quantity" in text:  # "That's set to three, can you put it down to just one?"
        task = re.sub(rf"(?i)\b(?:it|that|this)(?:'s|\s+is|\s+says)\s+(?:set\s+)?(?:(?:to|at|on)\s+)?{restraint._N}\b", "", task)
        task = re.sub(rf"(?i)\s*,?\s+(?:not|instead\s+of|rather\s+than)\s+{restraint._N}\b", "", task)
        if len(_numbers(task)) > 1:  # "I only need one, so take two off"
            task = re.sub(rf"(?i)\s*,?\s+(?:so\s+)?(?:please\s+)?(?:take|get|leave)\s+{restraint._N}\s+(?:off|out|away)\b", "", task)
        wanted = _numbers(" ".join(c for c in commands if "quantity" in c))
        if (counts := [c for c in _IN_SENTENCES.split(task) if _numbers(c)]) and wanted and wanted <= _numbers(counts[-1]):
            task = " ".join([*(re.sub(r"\d+", "", restraint._digits(c)) for c in counts[:-1]), counts[-1]])  # "There's six of us, no, five. Put five in."
            if len(re.findall(r"\d+", restraint._digits(counts[-1]))) > 1 and re.search(r"\beach\b", counts[-1], re.I):
                task = re.sub(r"(?i)^.*?\beach\b[\s,]*", "", counts[-1])  # "they're twelve fifty each, so make it two"
    if any(c.startswith("make the text") for c in commands):
        task = _GOES.sub("", task)
    task = re.sub(r"(?i)\b(?:only|just)\s+(?:want\s+|need\s+|show\s+)?(?:me\s+)?the\s+(?:list|results)\b", "", _NOT_THAT.sub(" ", task))
    def which(said: str) -> set[str]:
        return {w.lower() for w in _WHICH.findall(re.sub(r"(?i)\b(?:one|thumbs)\b", "", said))}

    if re.search(r"\ball\b", text):
        text += " every each everything"
    if not any(restraint.sum_of(c) for c in commands) and _put_right(task, {w for w in which(task) if w not in text and w not in ("first", "other")}, which):
        return True
    if not all(_FLIP.match(c) for c in commands) and _put_right(task, _numbers(task) - _numbers(text) - {"1"}, _numbers):  # "it's gone eleven at night": no switch takes a number
        return True
    fits = [words for c in commands for command, words in _SPEAKS_FOR if command.match(c) and words.pattern]
    known = "|".join(["$^", *(words for sign, words in _GOES_WITHOUT if re.search(sign, text))])
    if not all(_FLIP.match(c) for c in commands) and any(t[0].lower() not in text and not re.match(known, t[0], re.I) and not any(f.search(t[0]) for f in fits) for t in _THINGS.finditer(task)):
        return True
    if any(re.search(rf"\b{site}\b", task, re.I) and site not in text and site not in window.lower() for site in _SITE_NAMES):
        return True
    said = restraint.bare(task).strip(" .!?")
    if len(said.split()) > 8 or re.search(r"\b(?:add|buy) it\b", text) or re.search(r"[,.;!?]\s|\b(?:because|since|so|but|i|i'm|it's)\b", said, re.I):
        return False
    stems = _stems(text)
    if text.startswith("search"):  # "I need to read about sharks"
        said = re.sub(r"(?i)\b(?:about|read|learn|know|watch|find|hear|check|study|info|information|something|anything|stuff|things?|article|articles|page)\b", "", said)
    here = _stems(window) | (_HERE_TOO & set(re.findall(r"[a-z]+", said.lower())))
    if re.search(r"\b(?:cart|checkout)\b", text):
        here |= {"shopping"}
    if "subscribe" in text:
        here |= {"channel", "guy", "guys", "people", "lot"}
    if text.startswith("open the "):
        here |= _READS
    if text.startswith("put this window on"):
        here |= {"park", "half", "side", "stick", "dock", "snap"}
    if any(restraint.sum_of(c) for c in commands):
        here |= {"hundred", "thousand", "point"}
    for f in fits:  # "a thumbs up", "who made this": all of it is said by the command
        said = re.sub(rf"(?i)(?:{f.pattern})\w*", lambda m: " " if len(m[0].split()) < 4 else m[0], said)
    if fits and not text.startswith("search"):
        here |= _CARRIES  # "switch", "press": the command says what is done
    said = " ".join(w for w in said.split() if not restraint._digits(w.strip(",.")).isdigit())  # they were compared above
    if "open a new tab" in commands:
        here |= {"another", "separate", "fresh"}
    for w in re.findall(r"[a-z][a-z']+", said.lower()):
        if len(w) > 2 and w not in _SAYS_NOTHING and _stem(w) not in stems | here and w not in here and not any(f.search(w) for f in fits):
            return True
    return False


# What a command is about anyway.
_HERE_TOO = frozenset("video window message file".split())
_READS = frozenset("read see look view".split())  # "I want to read the letter": it is opened
_CARRIES = frozenset("switch switching turn turning press pressing hit bring show button whack smash carry open start check find click computer com dot".split())
_THE_ONE = re.compile(
    r"\bthe\s+(?P<who>(?!(?:first|second|third|fourth|fifth|top|last|latest|newest|oldest|next|previous|other|same|new|old|unread|open|only|wrong|right)\b)[\w'&.-]+(?:\s+[\w'&.-]+)?)\s+one\b", re.I
)
_OPEN_ONE = re.compile(r"(?:delete|archive|reply|forward|go to the inbox)\b", re.I)


# "Make it small again": the picture.
_ITS_SIZE = re.compile(r"\b(?:make|put|get|have)\s+(?:it|that|this|the\s+(?:video|picture))\s+(?:back\s+)?(?:to\s+)?(?:(?P<small>small\w*|little|normal\w*)|(?:nice\s+and\s+)?(?:big\w*|large\w*|huge))\b", re.I)
_A_PAGE = re.compile(r"youtube|wikipedia|free encyclopedia|google|shop|amazon|ebay|bing", re.I)


_STAYS_OPEN = re.compile(r"\b(?:leave|keep)\s+(?:this|the)\s+(?:page|one|tab|site)\b|\b(?:don'?t|do\s+not)\s+(?:close|lose|shut)\s+(?:this|the)\s+(?:page|one|tab|site)\b", re.I)
_NO_ENTER = re.compile(r"\b(?:do\s+not|don'?t|without)\s+(?:you\s+)?(?:press(?:ing)?|hit(?:ting)?|search(?:ing)?)\b(?:\s+(?:enter|return|search|it|for\s+it|anything|yet))?", re.I)


_APP_SAID = re.compile(r"\b(note\s?pad|calculator|file\s+explorer|settings|chrome|paint|photos\s+app)\b", re.I)


_SPOKEN_ADDRESS = re.compile(r"\b(?P<name>[a-z0-9][\w-]*(?:\s+dot\s+[\w-]+)*)\s+at\s+(?P<at>[\w-]+(?:\s+dot\s+[a-z]{2,})+)", re.I)


def _whole_address(command: str, task: str) -> str:
    """"Mum at example dot com" is one address: the model wrote to "example dot com"."""
    for m in _SPOKEN_ADDRESS.finditer(task):
        command = re.sub(rf"(?i)(?<!\bat )(?<!@)\b{re.escape(m['at'])}", lambda _: m[0], command) if m["at"].lower() in command.lower() else command
    return command


def plain(task: str, reply: str, window: str = "") -> list[str]:
    """The commands in the model's reply, or [] when they are not what the
    user said."""
    reply = "\n".join(_whole_address(c, task) for c in reply.splitlines())
    keep_it = _KEEP_IT.search(task)
    task = restraint.LIKE_AS_FILLER.sub("", restraint.THE_REST.sub("", task))
    commands = [" ".join(line.split()).strip(" -*") for line in reply.strip().splitlines() if line.strip()]
    commands = [re.sub(r"(?i)^search (\S+) for(?: \.\.\.| (?:this|that|the) (?:video|page|one|tab|window|site)| (?:it|this|that|them))?$", r"go to \1", c) for c in commands]  # "get Wikipedia up"
    if window == "YouTube, a video" and (m := _ITS_SIZE.search(task)) and not re.search(r"\b(?:text|letters?|writing|words|zoom\w*|font|page)\b", task, re.I):
        commands = [{"make the text smaller": "exit full screen", "make the text bigger": "full screen"}.get(c, c) if not m["small"] or c.endswith("smaller") else c for c in commands]
        commands = list(dict.fromkeys(commands))
    commands = [re.sub(r"(?i)^reply (?!(?:to|all|saying|that|with|and|in)\b)([A-Za-z][\w'-]*) saying ", r"reply to \1 saying ", c) for c in commands]
    reply = "\n".join(commands)
    if "the inbox" in window and any(c.startswith("open the email") for c in commands):
        while _OPEN_ONE.match(commands[0]):
            commands.pop(0)  # none is open yet
    elif "the inbox" in window and commands in (["delete this email"], ["archive this email"]) and (m := _THE_ONE.search(task)):
        commands.insert(0, f"open the email from {m['who']}")  # "delete the library one"
    if window.startswith("YouTube") and not re.search(r"\b(?:search|look|find|google)", task, re.I):
        for i, c in enumerate(commands[:-1]):  # "Chess openings. Full screen. Mute it.": that one is to play first
            if (m := re.match(r"search (?:youtube )?for (.+)", c)) and _ON_A_VIDEO.match(commands[i + 1]):
                commands[i] = f"play the video about {m[1]}"
    if window.startswith("YouTube") and len(commands) == 1 and re.search(r"\bthe\s+(?:video|one)\s+(?:that|which|about|with|where|on|of)\b", task, re.I) and not re.search(r"\b(?:search|look|find|google)", task, re.I):
        commands = [re.sub(r"^search (?:youtube )?for (.+)", r"play the video about \1", c) for c in commands]  # it may be one of those in front
    commands = [c for c in commands if len(commands) == 1 or not re.match(r"(?:leave|keep)\b", c)]
    if re.search(r"\b(?:a\s+(?:little(?:\s+bit)?|bit|touch|tad|smidge)|slightly)\b(?!\s+(?:too|small|big|tiny|dark|hard|difficult)\b)", task, re.I):
        commands = [re.sub(r"^make the text (bigger|smaller)$", r"make the text a bit \1", c) for c in commands]
    if _STAYS_OPEN.search(task):  # "YouTube as well, but leave this page where it is"
        commands = [f"{c} in a new tab" if (m := re.match(r"(?:open|go to) (?:the )?(\w+)$", c)) and m[1].lower() in plans.SITES else c for c in commands]
    if m := re.search(r"\b(?:my|the)\s+(?!(?:whole|same|other|first|second|last|next|new|old)\b)([\w'-]+)\s+file\b", task, re.I):  # "play my song file": not whichever
        commands = [re.sub(r"^(play|open|show|delete|copy|find) the file$", lambda c: f"{'open' if c[1] in ('play', 'show') else c[1]} the file {m[1].lower()}", c) for c in commands]
    if any(a == b == "make the text bigger" for a, b in zip(commands, commands[1:])):
        commands = [c for i, c in enumerate(commands) if not i or c != commands[i - 1]]  # it is made as big as they say
    if commands[-1:] == ["go to the cart"] and "add it to the cart" in commands and not re.search(r"\b(?:go|take me|show|see|look|open|view|check)\b", _NOT_THAT.sub(" ", task), re.I):
        commands.pop()  # it is in there: that was all
    if _A_PAGE.search(window) and not re.search(r"\b(?:words?|says?|said|mentions?|mentioned|written|page|text|read|bit|part|where)\b", task, re.I):
        commands = [re.sub(r"^find the word (.+) on this page$", r"search for \1", c) for c in commands]  # "find octopuses": in the site's own box
    if len(commands) > 1:
        commands = [c for c in commands if not _OF_ITS_OWN.match(c) or _spoken_for(c, task)] or commands
    if re.search(r"\bback\s+to\s+the\s+(?:page|one|site)\b", task, re.I):
        commands = [re.sub(r"^(?:go to|open) the (page|one|site)\b", r"go back to the \1", c) for c in commands]
    if re.search(r"\bback\s+to\s+my\s+(?:e-?)?mails?\b", task, re.I) and not re.search(r"\binbox\b", task, re.I):
        commands = [re.sub(r"^go to the inbox$", "go to my email", c) if i else c for i, c in enumerate(commands)]  # from another window: whatever was open there
    if not re.search(r"\bfolder\b", task, re.I):  # "dog pic" is no folder
        commands = [re.sub(r"(?i)^open the folder (.*\b(?:pics?|photos?|pictures?|images?|documents?|docs?|songs?|videos?|files?|letters?|spreadsheets?))$", r"open the \1", c) for c in commands]
    if any(_FLIP.match(c) for c in commands):  # "check the Bluetooth, if it's on turn it off": the switch is looked at anyway
        commands = [c for c in commands if not re.match(r"(?:check|see|look at) (?:if |whether )?(?:the )?(?:wi-?fi|bluetooth|dark mode|night light|airplane mode)\b", c, re.I)] or commands
    if any(re.match(r"search (?:\w+ )?for (?:the|that) (?:one|page|site|link) (?:with|about|that|which|where|from|by)\b", c) for c in commands):
        return []  # one of those on the screen: nobody searches for "the one with the videos"
    if window == "Gmail, writing an email" and len(commands) < 3 and not re.search(r"\b(?:repl|answer|respon|send|write\s+back)", task, re.I):
        commands = [re.sub(r"^(?:reply|write) (?:saying )?(?!to\b)", "write ", c) for c in commands]  # the words go in; nothing was said about sending
    for i, c in enumerate(commands):  # "find a blue water bottle", with a shop open: in there, not at a shop nobody named
        if (m := re.match(r"search (\S+) for (.+)", c)) and m[1] in plans.SITES and m[1] not in ("google", "youtube") and m[1] not in f"{task} {window}".lower():
            commands[i] = f"search for {m[2]}"
    if any(c in ("go back", "undo", "unmute") for c in commands) and re.search(r"\b(?:seconds?|minutes?|louder|quieter)\b", task, re.I):
        return []  # back in the video, not to the page before
    if any(re.match(r"(?:rename|delete|move|copy) the (?:file|folder|picture|document)(?: to\b|$)", c) for c in commands) and re.search(r"\b(?:rename|delete|move|copy)\s+(?:my|the)\s+(?!(?:file|folder|picture|document|this|one)\b)[a-z]", task, re.I):
        return []  # the name they said is lost
    if any(c.startswith("open the file ") for c in commands) and re.match(r"(?:shop|amazon|ebay|youtube|wikipedia|gmail|google|a web page)", window, re.I) and not re.search(r"\b(?:file|document|folder|pictures?|photos?|songs?|essay|letter|report|spreadsheet|pdf|computer|desktop|downloads?|homework|notes?|list|my)\b", task, re.I):
        return []  # "open the mug", with a shop in front of them
    if commands[:1] == ["close all windows"]:
        commands = [c for c in commands if c not in ("show the desktop", "close this window")]
    if any(_FLIP.match(c) for c in commands):
        commands = [c for c in commands if not re.fullmatch(r"(?:open|go to) (?:the )?(?:windows )?settings", c, re.I)]  # turning it on goes there by itself
    if any(re.match(r"open the channel", c) for c in commands) and not re.search(r"\bvideos?\b", task, re.I):
        commands = [c for c in commands if not c.startswith("show me the videos of this channel")]
    if re.match(r"calculator", window, re.I):
        commands = [c for c in commands if not c.startswith(("set the quantity", "add it to the cart", "go to the cart"))]
    if not commands or len(commands) > 6 or any(a == b for a, b in zip(commands, commands[1:])) or "..." in reply:
        return []
    if len(commands) == 1 and restraint.plain(commands[0]) == restraint.plain(task):
        return []
    if keep_it:  # an email they want to read first is never sent, whatever the model left out
        commands = [re.sub(r" saying nothing$", "", c) for c in commands]
        commands = [f"{c}, don't send it" if _A_LETTER.match(c) and "send it" not in c and not plans.START_REPLY.fullmatch(c) else c for c in commands]
    if _forbidden(task, commands):
        return []
    if (kept := restraint.taken_back(task)) and kept & set(re.findall(r"[^\W\d_]{3,}", " ".join(commands).lower())):
        return []  # "the library one. No wait, keep that"
    if any(re.search(r"\bthis video\b", c) for c in commands) and re.match(r"shop|amazon|ebay|gmail|notepad|settings|calculator|file explorer|wikipedia", window, re.I):
        return []  # there is none
    if re.search(r"\b(?:up|down|more|another|less|fewer|off|extra)\b", task, re.I) and re.search(r"\b(?:quantity|number|amount|up|down)\b", task, re.I) and any(c.startswith("set the quantity to") for c in commands) and not re.search(r"\b(?:to|make it|just|only|want|have|get)\b", task, re.I):
        return []  # "quantity up one" is one more than there is
    if re.search(r"\b(?:left|right)\b", task, re.I) and any(re.match(r"(?:close|minimize|maximize) this window$", c) for c in commands) and not re.search(r"\b(?:left|right)\b(?=\s+(?:now|away|here|there|it|as|open|alone|then|so)\b|[,.!])|\bi(?:'ve)? left\b|\ball right\b", task, re.I):
        return []  # "close the left one": it may be the other window
    if (app := _APP_SAID.search(task)) and restraint.plain(app[1]).replace(" ", "") not in restraint.plain(window).replace(" ", "") and any(re.match(r"(?:close|minimize|maximize) this window$", c) for c in commands):
        return []  # "I'm done with the notepad, get rid of it", with another window in front
    if len(commands) == 1 and re.search(r"\bthis\b", commands[0]) and re.search(r"\bthe\s+[\w'-]+\s+(?:ones?\s+)?and\s+the\s+[\w'-]+\s+ones?\b", task, re.I):
        return []  # two were named, and this is neither
    if (m := _A_QUESTION.match(task)) and re.search(r"[.?!]\s+\S", task) is None and any(_ANSWERS.match(c) or m[1].lower() in ("is", "are") and re.match(r"turn (?:on|off)\b", c, re.I) for c in commands):
        return []  # a question: it is answered
    if _NO_ENTER.search(task) and any(re.match(r"(?:search|google|look up)\b", c) for c in commands):
        return []  # only to be typed
    if any(re.search(r"\b(?:for|to|with|from|about|saying|the)$", c) for c in commands):
        return []  # half a command
    if commands[0].startswith("write a list with") and not re.search(r"[,:]|\band\b", task):
        return []  # "a list of three fruits": what goes on it is still to be thought of
    task = plans.without_stays(task)
    said, mine = _stems(task), _numbers(task)
    for c in commands:
        if restraint.sum_of(c) and len(_numbers(c)) > 1 and not _numbers(c) - mine:
            continue  # "seven pounds fifty times six" as "multiply 7.5 by 6"
        entry = next((words for command, words in _SPEAKS_FOR if command.match(c)), None)
        if not _spoken_for(c, task):
            return []
        added = {w for w in re.findall(r"[a-z]{3,}", c.lower()) if w not in _COMMAND_WORDS}
        if any(_stem(w) not in said for w in added) or _numbers(c) - mine:
            return []
        if entry.pattern == "" and not _stems(c) & said:
            return []
    return [] if _lost(task, commands, window) else commands


def whose_email(commands: list[str], task: str, window: str, rows: list) -> list[str]:
    """"The bank's sent me the usual thing. Archive that one": in the list no
    email is "this" one yet, and the bank is one of those who wrote."""
    if "the inbox" not in window or commands not in (["archive this email"], ["delete this email"]):
        return commands
    said = _stems(task)
    who = {re.sub(r"(?i)^unread\W+", "", r[1]).split(",")[0].strip() for r in rows if r[0] in ("row", "button", "link") and "," in r[1]}
    who = [w for w in who if (names := {_stem(n) for n in re.findall(r"[a-z]{3,}", w.lower())}) and names & said]
    return [f"open the email from {who[0]}", *commands] if len(who) == 1 else []


_FLIP = re.compile(r"turn (?:on|off) (?:the )?(?:wi-?fi|bluetooth|dark mode|night light|airplane mode)\b", re.I)
_A_LETTER = re.compile(r"(?:(?:write|send)\s+an?\s+(?:new\s+)?(?:e-?mail|message)|e-?mail|reply|tell)\b", re.I)
_KEEP_IT = re.compile(
    r"\b(?:do\s+not|don'?t|never|without)\s+(?:actually\s+|really\s+)?send(?:ing)?\b|\b(?:read|check|look\s+at|look\s+over|see)\s+it\s+(?:over\s+|through\s+)?(?:first|before)\b"
    r"|\bleave\s+(?:it|the\s+\w+)\s+(?:blank|empty)\b|\bi(?:'ll|\s+will|\s+want\s+to)\s+(?:do\s+the\s+(?:writing|typing)|(?:write|type|fill)\s+(?:it|the\s+rest)(?:\s+in)?\s+myself)\b"
    r"|\b(?:hang|hold)\s+on\s+to\s+it\b|\bas\s+a\s+draft\b|(?<!\bto )\bleave\s+it\s+(?:there|open)\b|(?:[.,;]|\b(?:and|but|so|because|then))\s+(?:(?:and|but|so|because|then)\s+)?i(?:'ll|\s+will)\s+(?:send\s+it(?:\s+off)?(?:\s+(?:myself|later|after|once|when)\b|\W*$)|(?:press|hit|click|push)\s+(?:the\s+)?send)\b", re.I
)


def keeps_it_back(said: str) -> bool:
    """"Get a reply started, but leave it blank": whatever comes, Send is not
    pressed."""
    return _KEEP_IT.search(said or "") is not None
