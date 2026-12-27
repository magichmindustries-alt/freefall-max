"""Requests said another way.

"Have a look for candles in here" is "search for candles", "show me the
videos I've liked" is "open liked videos". Each entry is a way to say it and
the commands `plans` has a rule for. `plans` asks here before it cuts a
request up; None means that it is none of these.
"""

from __future__ import annotations

import re

from . import restraint

_AT = r"(?:\S+@[^\s,;]+|[a-z0-9][\w-]*(?:\s+dot\s+[\w-]+)*\s+at\s+[\w-]+(?:\s+dot\s+[a-z]{2,})+)"
_DAY_WORDS = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split()
_MONTH = r"january|february|march|april|may|june|july|august|september|october|november|december"


def _date(said: str) -> str:
    """"The third of March" as 3 March; anything else as it was said."""
    m = re.fullmatch(rf"(?:the\s+)?(?P<d>[a-z]+|\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m>{_MONTH})(?P<y>,?\s+\d{{4}})?", said.strip(), re.I)
    if m is None:
        return said[:1].upper() + said[1:]
    day = m["d"].lower()
    n = int(day) if day.isdigit() else _DAY_WORDS.index(day) + 1 if day in _DAY_WORDS else 0
    return f"{n} {m['m'].capitalize()}{m['y'] or ''}" if n else said[:1].upper() + said[1:]


def _window(name: str) -> str:
    """Their email and a web page are windows of the browser."""
    return "the browser" if re.fullmatch(r"(?:e-?)?mails?|inbox|website|page|internet|article|video", name.strip(), re.I) else name


def _videos_i(m: re.Match) -> list[str]:
    return [{"liked": "open liked videos", "saved": "open watch later", "watched": "open history"}[m["how"].lower()]]


_AN_APP = re.compile(r"(?i)note\s?pad|calculator|settings|file\s+explorer|explorer|chrome|browser|word|excel|power\s?point|spotify|paint")


def _side_by_side(m: re.Match) -> list[str] | None:
    a, b = m["a"], m["b"]
    if not _AN_APP.fullmatch(a) or not _AN_APP.fullmatch(b):
        return None
    if m["x"]:
        if m["x"].lower() not in (a.lower(), b.lower()):
            return None
        first = (m["x"].lower() == a.lower()) == (m["side"].lower() == "left")
    left, right = (a, b) if not m["x"] or first else (b, a)
    return [f"open {a}", f"open {b}", f"put {_window(left)} on the left", f"put {_window(right)} on the right"]


def _to_the_bar(m: re.Match) -> list[str] | None:
    """"Type youtube dot com in the address bar and press enter"."""
    if not re.search(r"(?i)\b(?:address|url)\s+(?:bar|box|field)\b", m[0]):
        return None
    what = re.sub(r"(?i)\s+dot\s+", ".", m["w"].strip(" '\""))
    if not re.search(r"(?i)\s(?:press|hit)\s+(?:enter|return|go)$", m[0]):
        return [f"type {what} in the address bar"]
    return [f"go to {what}" if re.fullmatch(r"[\w-]+(?:\.[\w-]+)+(?:/\S*)?", what) else f"google {what}"]


def _sends(m: re.Match) -> list[str]:
    asks = m.groupdict().get("asks")
    return [f"send an email to {m['to']} {'asking' if asks else 'saying'} {m['body']}"]


def _also_to(m: re.Match) -> list[str] | None:
    # An address by itself can be something to write down.
    if re.search(r"\b(?:cc|copy|(?:on|to)\s+(?:this|the\s+(?:e-?mail|message|recipients))|as\s+well|too|also|next\s+to|beside)\b", m[0], re.I) is None:
        return None
    return [f"add {m['to']} to this email"]


_IN_FOLDER = r"(?:my\s+|the\s+)?(?P<f>downloads|documents|desktop|pictures|photos|music|videos)(?:\s+folder)?"
_ITS_BOX = r"(?:(?:google|search|google\s+search|search\s+google)\s+(?:box|bar|field)|box\s+(?:at|on)\s+(?:the\s+)?(?:top|google))"


def _that_file(m: re.Match) -> list[str]:
    rest = re.sub(r"(?i)\s*,?\s+(?:please\b|(?:and|but)\s+(?:leave|keep|don'?t|do\s+not)\b.*)", "", m["rest"]).rstrip(" .,!?")
    return [f"open the {m['f'].lower()} folder", f"{m['do']} the {m['what']}{rest}"]


_PROGRAM = r"(?:(?:file\s+explorer|settings|calculator|notepad|chrome|edge|firefox|the\s+browser|browser|word|excel|powerpoint|outlook|paint|spotify|photos|(?:my\s+)?files)(?:\s+(?:window|app|program))?)"

_FINE = r"(?:(?:that|this|it)(?:'?s|\s+is|\s+looks|\s+sounds)?\s+(?:all\s+)?(?:(?:just|really|very)\s+)?(?:good|fine|great|perfect|lovely|brilliant|right|ready|done|ok|okay)|perfect|lovely|great|brilliant|good)"


def _their_present(m: re.Match) -> list[str]:
    more = (m["more"] or "").strip(" ,")
    who = "" if m["who"].lower() in ("him", "her", "them", "everyone", "you", "god", "me") else f" to {m['who']}"
    return [f"reply{who} saying Thank you for {m['what'].strip(' ,')}" + (f". {more[:1].upper() + more[1:]}" if more else "")]


def _found_again(m: re.Match) -> list[str] | None:
    if re.fullmatch(_PROGRAM, m["what"], re.I):
        return [f"open {m['what']}"]
    return [f"go back to my {m['what']}"] if re.fullmatch(r"(?i)e-?mails?|mail|inbox|gmail|youtube(?:\s+video)?|video|wikipedia(?:\s+page)?", m["what"]) else None


def _in_folder_now(m: re.Match) -> list[str] | None:
    return None if re.search(r"\b(?:it|them|that|this)\b", m["what"], re.I) else [f"{'copy' if m['do'].lower() == 'copy' else 'move'} {m['what']} to the {m['f']} folder"]


_BY_WHAT = {"kind": "type", "sort": "type", "old": "date", "new": "date", "recent": "date", "big": "size", "large": "size"}


def _filed(m: re.Match) -> list[str]:
    """"File Dana's invite away out of the inbox, but I want to keep it": archived."""
    if theirs := re.match(r"(?:the\s+)?([A-Z][\w-]+)'s\b", m["what"]):
        return [f"archive the email from {theirs[1]}"]
    return ["archive this email" if re.fullmatch(r"(?:this|that|it)(?:\s+(?:one|e-?mail|message))?", m["what"], re.I) else f"archive {m['what']}"]


_SECS = r"(?:an?|\d+|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty|fifty|sixty)(?:\s+(?:couple(?:\s+of)?|few))?\s+(?:seconds?|secs?|minutes?|mins?|bit)"
_AT_HOME = r"(?:mom|mum|mommy|mummy|mama|dad|daddy|papa|grandma|grandpa|granny|grandad|nan|nana|bubby|zaidy|zeidy|savta|saba)"

_WAYS = (
    # "I wanna watch something funny"
    (r"(?:(?:i\s+(?:want|wanna|need|feel\s+like|fancy|would\s+like)|i'd\s+like|let's|can\s+(?:i|we)|let\s+me|find\s+(?:me|us)|show\s+(?:me|us)|put\s+on|give\s+(?:me|us)|find|play)\s+)(?:(?:to\s+)?(?:watch(?:ing)?|see(?:ing)?)\s+)?something\s+(?P<w>funny|scary|relaxing|interesting|exciting|educational|cute|cool|calming|silly|sad|spooky|happy)(?:\s+(?:to\s+watch|on\s+youtube|please|now|for\s+the\s+kids|tonight|on))*", lambda m: [f"search youtube for {m['w']} videos", *(["play the first video"] if re.match(r"(?i)(?:put|play)\b", m[0]) else [])]),
    (r"(?:(?:i'm|i\s+am|we're)\s+(?:so\s+|really\s+)?bored\s*[,.;]?\s+)?(?:so\s+)?(?:please\s+)?(?:put|stick|get)\s+(?:me\s+)?something\s+(?P<w>funny|scary|relaxing|interesting|exciting|educational|cute|cool|calming|silly|sad|spooky|happy)\s+on(?:\s+(?:please|now|for\s+(?:me|us|the\s+kids)|tonight|youtube))*", lambda m: [f"search youtube for {m['w']} videos", "play the first video"]),
    # "What's new in my subscriptions"
    (r"(?:(?:show|tell)\s+me\s+|see\s+|check\s+)?(?:what(?:'s|\s+is)|anything|is\s+there\s+anything)\s+new\s+(?:in|on|from)\s+(?:my\s+)?(?:subscriptions|subs|subscription\s+(?:feed|page))(?:\s+(?:today|please))?", lambda m: ["go to my subscriptions"]),
    # "Archive and go to the next one"
    (r"(?P<do>archive|delete)(?:\s+(?:it|this|that|this\s+(?:one|e-?mail)))?\s*,?\s+(?:and|then|and\s+then)\s+(?:(?:go|move)\s+(?:on\s+)?to|open|show\s+me|on\s+to)\s+the\s+next\s+(?:e-?mail|mail|message)", lambda m: [f"{m['do'].lower()} this email", "open the email after the one that went"]),
    # "What other videos does this guy have?", "what else has she made"
    (r"(?:(?:what|which)\s+(?:other|more)\s+(?:videos|stuff|things|ones)|what\s+else)\s+(?:does|do|did|has|have)\s+(?:(?:this|that|the)\s+(?:guy|person|channel|man|woman|lady|creator|youtuber|one)|he|she|they|this)\s+(?:have|has|make|made|got|do|done|post|posted|upload|uploaded|put\s+up)(?:\s+(?:on\s+here|got|before|too))*", lambda m: ["show me their other videos"]),
    # "Skip the intro": nobody but the maker of the video knows how long it is
    (r"(?:skip|jump|get)\s+(?:past\s+|over\s+)?(?:the|this|that|his|her|their)\s+(?:(?:whole|long|boring)\s+)*(?:intro(?:duction)?|beginning|(?:boring\s+)?(?:part|bit)|opening|talking)(?:\s+(?:please|now))*", lambda m: ["skip ahead 30 seconds"]),
    # "Copy this and open a new note and paste it"
    (r"copy\s+(?:this|it|that|everything|all\s+(?:of\s+)?(?:this|it))\s*,?\s+(?:and\s+)?(?:then\s+)?(?:open|make|start|create)\s+a\s+(?:new\s+)(?:note|document|page|file|one)\s*,?\s+(?:and\s+)?(?:then\s+)?paste\s+(?:it|this|that)(?:\s+(?:in|there|in\s+there|into\s+it|in\s+it))?", lambda m: ["copy everything", "open a new note", "paste it"]),
    # "Open the comments and like the first one"
    (r"(?P<a>(?:open|show(?:\s+me)?|go\s+(?:down\s+)?to|scroll\s+(?:down\s+)?to|read)\s+the\s+comments)\s*,?\s+(?:and\s+)?(?:then\s+)?(?:like|give\s+a\s+(?:like|thumbs\s+up)\s+to)\s+the\s+(?P<n>first|top|second|third)(?:\s+(?:one|comment))?", lambda m: ["go to the comments", f"like the {m['n']} comment"]),
    # "Email dana happy birthday"
    (r"(?:e-?mail|write\s+to)\s+(?P<who>(?!(?:me|him|her|them|my|the|back|this|that|it|to|a|an|us|you|down|in|out|dear|hello|hi)\b)[a-z]+)\s+(?P<b>(?:happy|merry|good\s+(?:luck|morning|night)|congrat\w*|thanks|thank\s+you|sorry|hello|get\s+well|see\s+you|i\s+(?!said|copied)|i'm|i'll|we're|we'll)\b.*)", lambda m: [f"email {m['who'].capitalize()} saying {m['b']}"]),
    # "I want to learn how to juggle"
    (r"i(?:'d\s+(?:like|love)|\s+(?:want|need|would\s+like))\s+to\s+learn\s+(?:about\s+(?P<a>\S.*)|how\s+to\s+(?P<h>\S.*))", lambda m: [f"search for {m['a'] or 'how to ' + m['h']}"]),
    # "Skip ahead like thirty seconds"
    (rf"(?P<a>(?:skip|go|jump|fast[\s-]?forward|rewind|move|wind)\b[\w\s]{{0,24}}?)\s+(?:by\s+)?(?:like|about|maybe|around|roughly|say|approximately)\s+(?P<b>{_SECS})(?:\s+or\s+so)?", lambda m: [f"{m['a']} {m['b']}"]),
    # "Go back, I missed that"
    (r"(?:(?:go|skip|jump|wind|take\s+(?:it|me)|put\s+it)\s+back|rewind)(?:\s+(?:it|that|please))?(?:\s+a\s+(?:(?:little|tiny)\s+)?(?:bit|little|second|sec|moment))?\s*[,.;]?\s+(?:(?:because|cause|cos)\s+)?(?:i|we)\s+(?:(?:just|totally|completely)\s+)?(?:missed|didn'?t\s+(?:hear|catch|get|see))\s+(?:that|it|what\s+(?:he|she|they|it)\s+(?:just\s+)?said|a\s+bit|(?:the|that)\s+(?:last\s+)?\w+|some(?:\s+of\s+(?:it|that))?)(?:\s+(?:bit|part))?", lambda m: ["go back a bit"]),
    # "Turn it way down"
    (r"(?:turn|put|bring|crank)\s+(?:it|that|this|the\s+(?:sound|volume|music|video))\s+(?:way|right|loads|much|a\s+whole\s+lot)\s+(?P<d>up|down)|(?:turn|bring|crank)\s+(?P<d2>up|down)\s+(?:the\s+(?:sound|volume|music))\s+(?:loads|a\s+whole\s+lot|much|heaps)", lambda m: [f"turn it {(m['d'] or m['d2']).lower()} a lot"]),
    # "Not that, search ltt videos instead"
    (r"(?:no\s*,?\s+)?not\s+(?:that|this|those|these)(?:\s+one)?\s*[,.;]?\s+(?P<do>(?:search|look|find|google|play|open|click|go|show|type|write|watch)\s+(?!(?:that|this)\b).+?)(?:\s+instead)?", lambda m: [m["do"]]),
    # "Send my mom an email saying ...", "email mom that ..."
    (rf"(?:send|write|drop|shoot)\s+(?P<w>(?:my|our|the)\s+\w+(?:\s+\w+)?|{_AT_HOME})\s+an?\s+(?:quick\s+)?(?:e-?mail|mail|message)\s+(?:saying|that\s+says|that|to\s+say|telling\s+(?:him|her|them)|and\s+(?:say|tell\s+(?:him|her|them)))\s+(?:that\s+)?(?P<b>.+)", lambda m: [f"email {m['w'] if ' ' in m['w'] else 'my ' + m['w']} saying {m['b']}"]),
    (rf"(?:send\s+an?\s+)?(?:e-?mail|mail)\s+(?:to\s+)?(?P<w>{_AT_HOME})\s+(?:saying|that\s+says|that|to\s+say|telling\s+(?:him|her)|and\s+(?:say|tell\s+(?:him|her)))\s+(?:that\s+)?(?P<b>.+)", lambda m: [f"email my {m['w']} saying {m['b']}"]),
    # "Save this page for later"
    (r"save\s+(?:this|the)\s+(?:page|website|site|web\s*page|article)(?:\s+(?:for\s+(?:later|me|tomorrow|another\s+time)|so\s+(?:that\s+)?(?:i|we)\s+can\s+.+|to\s+(?:read|look\s+at)\s+later|please))*", lambda m: ["bookmark this page"]),
    # "Go to cool math games dot com": said word by word, written in one
    (r"(?:(?:go|get|take\s+me|head|bring\s+me)\s+(?:on\s*)?(?:to|onto)|(?:go|get)\s+on|open(?:\s+up)?|visit|load)\s+(?:the\s+)?(?P<w>(?!up\b)[a-z0-9]+(?:\s+(?!(?:and|then|go|to|type|search)\b)[a-z0-9]+){1,4})\s+dot\s+(?P<t>com|org|net|gov|edu|io|co|tv|info|me|uk)(?:\s+(?:website|site|please))*", lambda m: [f"go to {re.sub(r'(?i)^www(?:dot)?', '', re.sub(r'\s+', '', m['w']))}.{m['t'].lower()}"]),
    # "Delete the email from the bank and the one from the library"
    (
        r"(?P<do>delete|archive|star|open|bin|trash|get\s+rid\s+of|remove)\s+the\s+(?:e-?mail\s+|one\s+)?from\s+(?P<a>(?:the\s+|my\s+)?[\w'-]+)\s*(?:,\s*|\s+)(?:and\s+)?(?:also\s+)?the\s+(?:(?:e-?mail|one)\s+from\s+(?P<b>(?:the\s+|my\s+)?[\w'-]+)|(?P<c>[\w'-]+)\s+one)",
        lambda m: [f"{(do := 'delete' if re.match(r'(?i)bin|trash|get|remove', m['do']) else m['do'].lower())} the email from {m['a']}", f"{do} the email from {m['b'] or 'the ' + m['c']}"],
    ),
    # "Make the volume half"
    (r"(?:make|put|turn|set|have|bring)\s+(?:the|my)\s+(?:volume|sound)\s+(?:up\s+|down\s+)?(?:to\s+|at\s+)?(?:about\s+)?(?:(?P<h>half(?:\s?way)?(?:\s+volume)?|fifty(?:\s+percent)?)|(?P<q>(?:a\s+)?quarter|twenty\s?five(?:\s+percent)?)|(?P<t>three\s+quarters|seventy\s?five(?:\s+percent)?))", lambda m: [f"set the volume to {50 if m['h'] else 25 if m['q'] else 75}"]),
    # "Translate good morning into Spanish"
    (r"translate\s+(?:the\s+words?\s+)?(?P<w>(?!(?:it|this|that|everything|all|my|the)\b)\S.*?)\s+(?:in|into|to)\s+(?P<l>spanish|french|german|italian|hebrew|yiddish|russian|portuguese|arabic|chinese|mandarin|japanese|korean|dutch|polish|latin|greek|hindi|english)(?:\s+(?:please|for\s+me))*", lambda m: [f"how do you say {m['w'].strip(' \"')} in {m['l'].capitalize()}"]),
    # "Press the like thingy"
    (r"(?:press|click(?:\s+on)?|hit|push|tap|smash)\s+(?:the|that)\s+(?P<w>[\w-]+(?:\s[\w-]+)?)\s+(?:thing|thingy|thingamajig|thingummy|doodad|whatsit|doohickey|gizmo)(?:\s+(?:please|there|for\s+me))*", lambda m: [f"press the {m['w'].lower()} button"]),
    # "Wifi on, Bluetooth off"
    (r"(?:the\s+|my\s+)?(?P<a>wi-?fi|bluetooth|dark\s+mode|night\s+light|airplane\s+mode|sound|captions|subtitles)\s+(?P<x>on|off)\s*(?:,\s*(?:and\s+)?|\s+and\s+)(?:the\s+|my\s+)?(?P<b>wi-?fi|bluetooth|dark\s+mode|night\s+light|airplane\s+mode|sound|captions|subtitles)\s+(?P<y>on|off)(?:\s+please)?", lambda m: [f"turn the {m['a'].lower()} {m['x'].lower()}", f"turn the {m['b'].lower()} {m['y'].lower()}"]),
    # "Send Dana an email saying happy birthday"
    (
        r"(?:send|write|shoot|drop)\s+(?P<who>(?!(?:me|us|it|this|that|the|an?|him|her|them|my)\b)[a-z][\w'-]*(?:\s+[A-Z][\w'-]*)?|my\s+(?:mom|mum|dad|teacher|boss|brother|sister|friend|wife|husband|grandma|grandpa|aunt|uncle))\s+an?\s+(?:quick\s+|short\s+|new\s+)?(?:e-?mail|message|mail|line|note)\s*[,:]?\s+(?:saying|that\s+says|which\s+says|to\s+say|and\s+say|telling\s+(?:her|him|them)|that)\s+(?:that\s+)?(?P<b>\S.*)",
        lambda m: [f"send an email to {m['who'] if m['who'].lower().startswith('my ') else m['who'][:1].upper() + m['who'][1:]} saying {m['b']}"],
    ),
    # "Reply to the bank saying thank you"
    (r"(?P<do>reply|respond|write\s+back|answer)(?:\s+to)?\s+the\s+(?P<who>(?!(?:e-?mail|mail|message|one|last|first|top|newest|latest|question)\b)[\w'-]+)\s*,?\s+(?:and\s+)?(?P<how>say(?:ing)?|tell(?:ing)?\s+them|that)\s+(?:that\s+)?(?P<b>\S.*)", lambda m: [f"reply to {m['who'][:1].upper() + m['who'][1:]} saying {m['b']}"]),
    # "Delete the last email in the list"
    (r"(?P<do>delete|archive|star|bin|trash|get\s+rid\s+of|remove)\s+the\s+(?:(?:last|bottom)\s+(?:e-?mail|mail|message|one)\s+(?:in|on|of|at)\s+(?:the\s+|my\s+)?(?:list|page|inbox|bottom)|(?:e-?mail|mail|message|one)\s+at\s+the\s+(?:very\s+)?bottom(?:\s+of\s+(?:the|my)\s+(?:list|page|inbox))?|bottom\s+(?:e-?mail|mail|message))", lambda m: ["open the bottom email", f"{'delete' if re.match(r'(?i)bin|trash|get|remove', m['do']) else m['do'].lower()} this email"]),
    # "Play me the newest video from Key Notes"
    (
        r"(?:(?:play|open|watch|show|put\s+on|find|get)\s+)(?:me\s+)?(?:the\s+|their\s+)?(?:newest|latest|most\s+recent)\s+(?:(?:video|one|upload|clip)\s+(?:from|by|of|on)\s+(?:the\s+)?(?P<a>(?!(?:this|that|the|my|a|here|youtube)\b)[\w'&.-]+(?:\s[\w'&.-]+){0,3}?)(?:\s+channel)?|(?P<b>(?!(?:video|one|song|e-?mail|mail|news|file|picture|photo|message|download|comment|ones|videos)\b)[\w'&.-]+(?:\s[\w'&.-]+){0,3}?)\s+video)",
        lambda m: [f"go to the {m['a'] or m['b']} channel", "play the newest video"],
    ),
    # "Make it louder and full screen"
    (r"(?P<do>make|turn|put)\s+(?:it|this|that|the\s+video)\s+(?P<a>louder|quieter|up|down|bigger|smaller|faster|slower)\s+and\s+(?:in\s+|make\s+it\s+|put\s+it\s+(?:on|in)\s+|go\s+)?(?P<b>full\s?screen|louder|quieter|bigger|smaller|faster|slower)", lambda m: [f"{m['do'].lower()} it {m['a'].lower()}", "full screen" if re.match(r"(?i)full", m["b"]) else f"make it {m['b'].lower()}"]),
    # "Play my song file, the mp3 one"
    (r"(?P<do>play|open|show\s+me|delete|copy)\s+(?:my|the)\s+(?P<w>[\w'-]+(?:\s[\w'-]+)?)\s+file\s*,\s+(?:the|it's\s+(?:the|an?))\s+(?:mp3|mp4|pdf|word|excel|jpe?g|png|text|txt|docx?|xlsx?)(?:\s+(?:one|file))?(?:\s+please)?", lambda m: [f"{'open' if m['do'].lower() in ('play', 'show me') else m['do'].lower()} the {m['w']} file"]),
    # "Email sam at example dot com and tell him I got the parcel"
    (rf"(?:e-?mail|message|write\s+to|write)\s+(?P<to>{_AT})\s*,?\s+(?:and\s+)?(?:tell\s+(?:him|her|them)|let\s+(?:him|her|them)\s+know|say)\s+(?:that\s+)?(?P<b>\S.*)", lambda m: [f"send an email to {m['to']} saying {m['b']}"]),
    # "Actually don't send it, close it": the email, not the browser
    (r"(?:(?:actually|no|wait|oh|ok(?:ay)?)[\s,]+)*(?:don't|do\s+not)\s+send\s+(?:it|this|that)(?:\s+(?:yet|now))?\s*[,.;]?\s+(?:and\s+|just\s+)*(?:close|shut)\s+(?:it|this|that)(?:\s+(?:for\s+now|please))?", lambda m: ["close this email but keep it"]),
    # "Send her a thumbs up"
    (r"(?:send|give)\s+(?:her|him|them)\s+a\s+(?P<w>thumbs\s+up|heart|smiley(?:\s+face)?)(?:\s+(?:back|emoji|please))*", lambda m: ["reply saying " + {"t": "\U0001f44d", "h": "\u2764\ufe0f", "s": "\U0001f642"}[m["w"][0].lower()]]),
    # "Write buy milk on one line and call mum on the next"
    (r"(?:write|type|put)\s+(?P<a>\S.*?)\s+on\s+(?:one|the\s+first)\s+line\s*,?\s+(?:and\s+)?(?:then\s+)?(?P<b>\S.*?)\s+on\s+the\s+(?:next|second|other|one\s+(?:below|after|under(?:neath)?))(?:\s+(?:one|line))?", lambda m: [f"write {m['a']}", f"on the next line write {m['b']}"]),
    # "I don't want it any more take it out"
    (r"(?:i|we)\s+(?:don'?t|do\s+not)\s+(?:want|need)\s+(?:it|this|that)(?:\s+any\s?more)?\s*[,.;]?\s+(?:so\s+|please\s+|just\s+)*(?P<do>take|get|kick)\s+(?:it|this|that)\s+(?:back\s+)?out(?:\s+again)?", lambda m: ["take it out"]),
    # "Carry on with the video"
    (r"(?:(?:let's\s+|let\s+us\s+)?(?:carry\s+on|go\s+on|continue|keep\s+going|get\s+on)\s+with|resume|continue|get\s+back\s+to|unpause)\s+(?:playing\s+|watching\s+)?(?:the|this|my)\s+(?:video|film|movie|clip|show)", lambda m: ["play the video"]),
    # "Say no politely"
    (r"(?:(?:politely|nicely|kindly)\s+(?:say\s+no|decline|refuse|turn\s+(?:it|him|her|them)\s+down)|(?:say|tell\s+(?:him|her|them)|reply|answer)\s+no\s+(?:politely|nicely|kindly|in\s+a\s+(?:nice|polite|kind)\s+way)|(?:decline|turn\s+(?:it|him|her|them)\s+down)\s+(?:politely|nicely|kindly))", lambda m: ["reply saying Thank you so much for asking, but I'm afraid I can't this time."]),
    (r"(?:(?:politely|nicely|kindly)\s+(?:say\s+yes|accept(?:\s+it)?)|(?:say|tell\s+(?:him|her|them)|reply|answer)\s+yes\s+(?:politely|nicely|kindly|in\s+a\s+(?:nice|polite|kind)\s+way)|accept(?:\s+it)?\s+(?:politely|nicely|kindly))", lambda m: ["reply saying Yes, thank you so much for asking."]),
    # "Write on the next line eggs"
    (r"(?:write|type|put|add)\s+(?:(?:down|in)\s+)?on\s+(?:the\s+next|a\s+new)\s+line\s*,?\s+(?P<a>\S.*)", lambda m: [f"on the next line write {m['a']}"]),
    # "Look for anything about the boiler"
    (r"(?P<do>look\s+for|search\s+for|search\s+up|google|look\s+up)\s+(?:me\s+)?(?:anything|something|stuff|things)\s+(?:about|on)\s+(?:the\s+)?(?P<w>(?!(?:here|this|that|it)\b)\S.*)", lambda m: [f"{m['do'].lower()} {m['w']}"]),
    # "Search for something else, guitar lessons"
    (r"(?:(?:search|look)\s+for|look\s+up|find|try)\s+something\s+(?:else|different|new)\s*[,:;.]\s+(?:like\s+|maybe\s+|how\s+about\s+|let's\s+say\s+)?(?P<w>\S.*)", lambda m: [f"search for {m['w']}"]),
    # "Copy it all and email it to Dana"
    (r"(?:copy\s+(?:it\s+all|all\s+(?:of\s+)?(?:it|this)|everything|this|the\s+(?:note|text|list)))\s*,?\s+(?:and\s+)?(?:then\s+)?(?:e-?mail|send)\s+it\s+to\s+(?P<w>\S.*)", lambda m: [f"send this note to {m['w']}"]),
    # "It's far too dark, put it back to normal"
    (r"(?:(?:it's|it\s+is|this\s+is|that's|everything's|the\s+screen's|the\s+screen\s+is)\s+(?:far\s+|way\s+|much\s+|a\s+bit\s+)?too\s+dark\s*[,.]?\s+)(?:so\s+)?(?:(?:put|change|turn|switch|make)\s+it\s+(?:back(?:\s+to\s+(?:normal|light|how\s+it\s+was))?|normal(?:\s+again)?|light(?:\s+again)?|lighter)|(?:turn|switch)\s+(?:off\s+)?(?:the\s+)?dark\s+mode(?:\s+off)?)(?:\s+please)?", lambda m: ["turn off dark mode"]),
    # "Type out the alphabet"
    (r"(?:type|write|put|do)\s+(?:out\s+|down\s+)?(?:me\s+|us\s+)?(?:the\s+)?(?:whole\s+|entire\s+)?(?:alphabet|abc'?s?)(?:\s+(?:out|down|for\s+me|here|please))*", lambda m: ["write ABCDEFGHIJKLMNOPQRSTUVWXYZ"]),
    (r"(?P<d>type|write)\s+out\s+(?P<w>\S.*)", lambda m: None if restraint.makes_up(m[0]) else [f"{m['d']} {m['w']}"]),
    # "Save it to my desktop as cat story"
    (r"save\s+(?P<it>it|this|that|(?:the|this|my)\s+(?:file|note|document|text|letter))\s+(?:to|on|in|onto|into)\s+(?:my\s+|the\s+)?(?P<f>desktop|documents|downloads|pictures|music|videos)(?:\s+folder)?\s*,?\s+(?:as|called|named|and\s+(?:call|name)\s+it|under(?:\s+the\s+name)?|with\s+the\s+name)\s+(?P<n>\S.*)", lambda m: [f"save {m['it']} as {m['n']} in {m['f'].lower()}"]),
    # "Open the last thing I downloaded"
    (r"(?:open|show(?:\s+me)?|play|look\s+at|get)\s+(?:the\s+|that\s+)?(?:(?:last|latest|newest|most\s+recent)\s+(?:thing|file|one|document|picture|photo|pdf|song)\s+(?:that\s+)?(?:i|we)(?:'ve|\s+have)?\s+(?:just\s+)?downloaded|(?:last|latest|newest|most\s+recent)\s+download|(?:thing|file)\s+(?:that\s+)?(?:i|we)(?:'ve|\s+have)?\s+just\s+downloaded)", lambda m: ["open the downloads folder", "open the first file"]),
    # "My husband's on the phone, kill the sound for a minute"
    (r"(?:kill|cut|lose|drop)\s+(?:the|that)\s+(?:sound|volume|audio|noise)(?:\s+(?:for\s+(?:a|one|two)\s+(?:\w+\s+)?(?:minutes?|seconds?|secs?|moments?|bit|while)|for\s+now|please|will\s+you|would\s+you))*", lambda m: ["mute"]),
    # "Them words along the bottom are in the way"
    (r"(?:them|those|the|these|that|this)\s+(?:(?:words|writing|text|letters|lines)\s+(?:along|at|on|across|down\s+at)\s+the\s+(?:bottom|picture|video)|captions?|subtitles?)(?:\s+of\s+(?:the|my)\s+(?:screen|video|picture))?\s+(?:are|is|keeps?|get)\s+(?:(?:getting|really|always|right|so|just|very)\s+)*"
     r"(?:in\s+(?:the|my)\s+way|covering\b.*|blocking\b.*|annoying\b.*|distracting\b.*|driving\s+me\b.*|putting\s+me\s+off)", lambda m: ["turn off the captions"]),
    # "Right, back to the internet please"
    (r"(?:(?:right|ok|okay|so|now|well)[\s,]+)*(?:(?:can|could)\s+(?:you|we)\s+)?(?:(?:go|take\s+me|get\s+me|switch|let's\s+go)\s+)?back\s+(?:on\s*)?to\s+(?:the|my)\s+(?:internet|web|browser)(?:\s+(?:now|then|please|again))*", lambda m: ["go to the browser"]),
    # "Stop me getting this channel's videos, I've gone off it"
    (r"(?:stop\s+(?:me\s+(?:getting|seeing)|(?:showing|sending|giving)\s+me|following)|i\s+don'?t\s+want\s+(?:to\s+(?:see|get|follow)\s+)?(?:any\s+more\s+(?:of\s+)?)?)\s*(?:(?:this|that|their|his|her|the)\s+(?:channel|guy|man|woman|person)(?:'?s)?(?:\s+(?:videos|stuff|new\s+ones))?|(?:videos|stuff)\s+from\s+(?:this|that)\s+(?:channel|guy|man|woman|person))(?:\s+(?:any\s?more|now|please))*"
     r"(?:\s*,?\s+(?:because\s+)?i(?:'ve|'m|\s+have|\s+am|\s+don'?t)\b.*)?", lambda m: ["unsubscribe"]),
    # "Go back to where all the videos are, the YouTube main page"
    (r"(?:(?:go|take\s+me|get\s+me)\s+)?back\s+to\s+where\s+(?:all\s+)?(?:the|my)\s+(?:other\s+)?videos\s+(?:all\s+)?(?:are|were)(?:\s*,?\s+(?:to\s+)?the\s+(?:youtube\s+)?(?:main|home|front|first)\s+(?:page|screen))?", lambda m: ["go to the youtube home page"]),
    (r"close\s+(?P<it>(?:this|the|that)\s+(?:e-?mail|message|mail|letter))\s*,?\s+(?:and\s+)?(?:show|take|get|let)\s+(?:me\s+)?(?:see\s+)?(?:back\s+)?(?:to\s+)?(?:all\s+)?(?:the|my)\s+(?:others?|rest|other\s+ones|list|inbox)(?:\s+(?:again|now|please))*", lambda m: ["go back to the inbox"]),
    # "What's that tunnel bit on this page, click it"
    (r"what(?:'s|\s+is)\s+(?:that|this|the)\s+(?P<what>[\w'-]+(?:\s[\w'-]+){0,2}?)\s+(?:bit|thing|link|word|one|button)(?:\s+(?:on\s+(?:this|the)\s+page|(?:down|up|over)?\s*(?:here|there)))?\s*[,.?]?\s+(?:and\s+|please\s+|can\s+you\s+)*(?:click|open|press|tap)\s+(?:on\s+)?(?:it|that)(?:\s+(?:for\s+me|please))*", lambda m: [f"click {m['what']}"]),
    # "How do I make a lasagne, look it up"
    (r"(?P<q>(?:how|what|who|when|where|why|which|is|are|does|do|did|can)\b.{4,}?)\s*[,.?;]?\s+(?:(?:i've|i\s+have|i|we)\s+(?:no\s+idea|(?:really\s+)?don'?t\s+know|can'?t\s+remember|(?:always\s+|keep\s+)?forget(?:ting)?|never\s+know|haven'?t\s+a\s+clue)\s*[,.;]?\s+)?(?:(?:can|could|would)\s+you\s+|please\s+|just\s+|go\s+and\s+)*(?:look\s+(?:it|that|this)\s+up(?:\s+(?:online|on\s+google|on\s+the\s+internet))?|google\s+(?:it|that|this)|search\s+(?:for\s+)?(?:it|that)(?:\s+on\s+google)?)(?:\s*,?\s+(?:for\s+me|please|would\s+you|will\s+you|can\s+you|could\s+you))*", lambda m: [f"search google for {m['q'].strip(' ,')}"]),
    (r"(?:what(?:'s|\s+is)(?:\s+been)?\s+(?:happening\s+)?(?:in|on)\s+the\s+news|what(?:'s|\s+is)\s+the\s+(?:latest\s+)?news|(?:is\s+there\s+)?any\s+news|(?:show|tell|give|get|read)\s+me\s+(?:the\s+)?(?:latest\s+)?(?:news|headlines))(?P<when>\s+(?:today|this\s+(?:morning|evening|week)|tonight))?(?:\s+(?:please|then))*", lambda m: [f"search google for news{m['when'] or ' today'}"]),
    # "First tab again please", "move one tab along to the right"
    (r"(?:(?:(?:can\s+i\s+)?have|give\s+me|back\s+to)\s+)?(?:the\s+)?(?P<n>first|second|third|fourth|fifth|last)\s+tab(?:\s+(?:again|please|now|then))*", lambda m: [f"go to the {m['n'].lower()} tab"]),
    (r"(?:move|go|hop|jump|skip|shift|step)\s+(?:along\s+)?(?:one|a|1)\s+tab(?:\s+(?:along|over|across|on|up|down))?(?:\s+to\s+the)?(?:\s+(?P<way>left|right|back))?(?:\s+(?:please|now|then|again))*", lambda m: ["previous tab" if (m["way"] or "").lower() in ("left", "back") else "next tab"]),
    (r"star\s+(?:this|the)\s+(?:web\s?)?(?:page|site|website)(?:\s+(?:for\s+(?:me|later)|please|in\s+(?:chrome|the\s+browser)))*", lambda m: ["bookmark this page"]),
    (r"(?:i\s+want|i'd\s+like|get\s+me|(?:can\s+i\s+)?have|put|open)\s+(?P<site>youtube|google|wikipedia|gmail|amazon|my\s+(?:e-?mails?|inbox))\s+(?:(?:up|open)\s+)?(?:as\s+well|too|also)(?:\s*,?\s+(?:and\s+|but\s+)?(?:please\s+)?(?:(?:leave|keep)\s+(?:this|the)\s+(?:page|one|tab|site)\b.*|(?:don'?t|do\s+not)\s+(?:close|lose|shut)\s+(?:this|the)\b.*))?", lambda m: [f"open {m['site']} in a new tab"]),
    # "Make a new folder on my desktop called trips"
    (r"(?:make|create|add|put|start)\s+(?:me\s+)?a\s+(?:new\s+)?folder\s+(?:on|in)\s+(?:my\s+|the\s+)?(?P<w>desktop|documents|downloads|pictures|music|videos)(?:\s+folder)?\s*,?\s+(?:(?:and\s+)?(?:called|named|call\s+it|name\s+it)|for)\s+(?P<name>\S.*)"
     r"|(?:make|create|add|put|start)\s+(?:me\s+)?a\s+(?:new\s+)?folder\s+(?:(?:called|named)|for)\s+(?P<name2>\S.*?)\s+(?:on|in)\s+(?:my\s+|the\s+)?(?P<w2>desktop|documents|downloads|pictures|music|videos)(?:\s+folder)?",
     lambda m: [f"open the {(m['w'] or m['w2']).lower()} folder", f"make a new folder called {m['name'] or m['name2']}"]),
    # "Can I have a new folder named holiday"
    (r"(?:(?:i\s+(?:want|need)|i'd\s+like|(?:(?:can|could)\s+(?:i|we)\s+|let's\s+)?have|give\s+me)\s+)?a\s+(?:new\s+)?folder(?:\s+(?:in\s+)?here)?\s+(?:named|called|for)\s+(?P<name>\S.{0,40}?)(?:\s+(?:in\s+here|please))*", lambda m: [f"make a new folder called {m['name']}"]),
    # "Park this on the left half"
    (r"(?:park|stick|pop|dock|snap|shove|pin|have|keep)\s+(?:this(?:\s+(?:one|window))?|it)\s+(?:over\s+)?(?:on|to|in)\s+the\s+(?P<x>left|right)(?:[\s-]+hand)?(?:\s+(?:half|side))?(?:\s+of\s+(?:the|my)\s+screen)?(?:\s+(?:please|for\s+(?:me|now)))*", lambda m: [f"put this window on the {m['x'].lower()}"]),
    (r"(?:make\s+(?:this|the)\s+window\s+small(?:er)?\s*[,;.]?\s+(?:and\s+)?)?(?:put|send|drop|pop|tuck)\s+(?:it|this|this\s+(?:window|one))\s+(?:away\s+)?(?:down\s+)?(?:on|to|in|into|onto)\s+the\s+task\s?bar(?:\s+(?:please|for\s+(?:me|now|a\s+\w+)))*", lambda m: ["minimize this window"]),
    # "No internet, sort it out"
    (r"(?:there(?:'s|\s+is)\s+no|(?:i've|we've|i\s+have|we\s+have)\s+(?:got\s+)?no|no|(?:the|my)\s+(?:internet|wi-?\s?fi)(?:'s|\s+is|\s+has|\s+isn'?t)(?:\s+(?:not|gone|off|down|stopped|broken|working|dropped))*)(?:\s+(?:internet|wi-?\s?fi)(?:\s+connection)?)?(?:\s+(?:here|again|any\s?more))*\s*[,.;]?\s+(?:(?:can|could)\s+you\s+|please\s+|so\s+|and\s+)*(?:sort|fix|get|put|turn|switch)\s+(?:it|that|this)(?:\s+(?:out|back|on|working|up|again))*(?:\s+(?:for\s+me|please|will\s+you|would\s+you))*", lambda m: ["turn on the wifi"] if re.search(r"internet|wi-?\s?fi", m[0], re.I) else None),
    # "Thank Yosef for the pictures and then go back to the list": the last part is no part of the message
    (r"(?P<msg>(?:thank|tell|reply|answer|e-?mail|write|say|let)\b.{4,}?)\s*[,.]?\s+(?:and\s+)?then\s+(?P<next>(?:go|take\s+me|get\s+me)\s+(?:straight\s+|right\s+)?back\s+to\s+(?:the|my)\s+(?:list|inbox|e-?mails?|others?|others\s+list)|close\s+(?:it|this|the|that)(?:\s+(?:tab|window|e-?mail))?)(?:\s+(?:please|again))*", lambda m: [m["msg"], "go back to the inbox" if "back" in m["next"].lower() else m["next"]]),
    (r"(?:have\s+a\s+(?:quick\s+)?look|look|check|see)\s+(?:in|inside|through)?\s*(?:the|my)\s+(?P<f>trash|bin|spam|junk|drafts?|sent)(?:\s+(?:folder|box|mail))?(?:\s+(?:please|for\s+me))*(?:\s*,?\s+(?:because\s+|cos\s+)?i\s+(?:think|might|may|must|reckon|binned|deleted|threw|lost)\b.*)?", lambda m: [f"open the {({'bin': 'trash', 'junk': 'spam', 'draft': 'drafts'}).get(m['f'].lower(), m['f'].lower())} folder"]),
    (r"where\s+(?:do|can|did)\s+i\s+(?:find|see|put|keep|save)\s+(?:the|my)\s+(?:(?:e-?mails?|messages?|letters?|ones)\s+(?:that\s+)?i\s+(?:never|haven'?t|didn'?t|have\s+not)\s+(?:finish(?:ed)?|sen[dt]|yet\s+sent)|(?:unfinished|unsent)\s+(?:e-?mails?|messages?|ones)|drafts?)(?:\s+yet)?", lambda m: ["open the drafts folder"]),
    # "Where's the calculator, bring it up", "where did my downloads go, open that"
    (r"where(?:'s|\s+is|\s+are|\s+did|\s+have|\s+has)\s+(?P<what>(?:the|my)\s+[\w'-]+(?:\s[\w'-]+){0,3}?)(?:\s+(?:gone|go|got\s+to|vanished|disappeared))?\s*[,.?;]?\s+(?:(?:can|could)\s+you\s+|please\s+|and\s+|just\s+)*(?:open\s+(?:it|that|them)|show\s+(?:me\s+)?(?:it|that|them)|(?:bring|pull|get|put)\s+(?:it|that|them)\s+(?:back\s+)?(?:up|on))(?:\s+(?:up|for\s+me|please|again))*",
     lambda m: [f"open the {re.sub('(?i)^(?:the|my) ', '', m['what'])} folder" if re.fullmatch(r"(?i)(?:the|my)\s+(?:downloads|documents|pictures|photos|music|videos|desktop)", m["what"]) else f"open {m['what']}"]),
    (r"(?:(?:can|could|may)\s+(?:i|we)\s+)?(?:have|get|give\s+me|i\s+(?:want|need)|open|get\s+me|i'd\s+like)\s+an?\s+(?:new\s+|nice\s+)?(?:blank|new|empty|fresh|clean|another)\s+tab(?:\s+(?:please|open|up|here))*", lambda m: ["open a new tab"]),
    (r"(?:(?:show|tell)\s+me\s+)?what\s+(?:have\s+i|do\s+i\s+have|i(?:'ve|\s+have))\s+(?:got\s+)?(?:(?:lying|sitting|hanging|knocking)\s+(?:around|about)\s+)?(?:on|in)\s+(?:my|the)\s+(?P<f>desktop|documents|downloads|pictures|music|videos)(?:\s+folder)?(?:\s+(?:right\s+now|then|at\s+the\s+moment))*", lambda m: [f"open the {m['f'].lower()} folder"]),
    (r"(?:show\s+me\s+)?what\s+(?:have\s+i\s+been\s+watching|did\s+i\s+watch|have\s+i\s+watched|i(?:'ve|\s+have)\s+been\s+watching|i\s+watched)(?:\s+(?:lately|recently|before|yesterday|last\s+(?:night|week|time)|today|this\s+week|on\s+here|so\s+far))*", lambda m: ["open history"]),
    (r"(?:(?:open|click(?:\s+on)?|play|show\s+me|go\s+to|pick|try|i\s+want|give\s+me)\s+)?the\s+(?:very\s+)?(?P<w>top|bottom)\s+one(?:\s+(?:please|there|here|of\s+(?:them|those|these)|on\s+(?:the|this)\s+(?:page|list)))*", lambda m: [f"open the {'first' if m['w'].lower() == 'top' else 'last'} one"]),
    (r"(?:take\s+me|go|jump|skip|get\s+me|get|scroll)\s+(?:right\s+|straight\s+|all\s+the\s+way\s+)?(?:down\s+|up\s+)?to\s+the\s+(?:very\s+)?(?P<w>end|bottom|start|top|beginning)\s+of\s+(?:this|the)\s+(?:whole\s+)?(?:article|page|web\s?page|site|story|text|thing|recipe)(?:\s+(?:please|now|then))*", lambda m: ["scroll to the " + ("bottom" if m["w"].lower() in ("end", "bottom") else "top")]),
    (r"(?:half\s+and\s+half\s*,?\s+)?(?:(?:with|and|put|have|i\s+want)\s+)*this\s+(?:one|window)\s+(?:on|to)\s+the\s+(?P<x>left|right)(?:[\s-]+hand)?(?:\s+(?:half|side))?(?:\s+(?:please|now))*", lambda m: [f"put this window on the {m['x'].lower()}"]),
    (r"(?:let's|let\s+me|let\s+us|i\s+want\s+to|i'll)?\s*(?:have\s+a\s+(?:quick\s+)?|take\s+a\s+(?:quick\s+)?)?(?:peek|look|glance|nose)\s+(?:inside|in|at|into)\s+(?:my|the)\s+(?:shopping\s+)?(?:cart|basket|bag|trolley)(?:\s+(?:please|first|now|then))*", lambda m: ["go to the cart"]),
    (r"(?:(?:that's\s+(?:me\s+)?(?:done|it|everything|all|the\s+lot)|i'm\s+done|all\s+done)\s*[,.]?\s+)?(?:(?:so\s+|and\s+|then\s+|now\s+)*(?:i'm\s+|let's\s+(?:go\s+)?|we're\s+)?)?(?:off|over|on|straight|along)\s+to\s+the\s+(?:tills?|check\s?out)(?:\s+(?:then|now|please|with\s+(?:me|this|it|that)))*", lambda m: ["go to the checkout"]),
    (r"(?:get|take)\s+me\s+out\s+of\s+(?:the|my|this)\s+(?:cart|basket|trolley|bag)\s*,?\s+(?:and\s+)?(?:(?:back\s+)?(?:on)?to|go\s+(?:back\s+)?to)\s+(?:the\s+)?(?:shop'?s?|store'?s?|site'?s?)?\s*(?:own\s+)?(?:home|main|front)\s*(?:page|screen)?(?:\s+please)?", lambda m: ["go to the home page"]),
    (r"(?:one|1)\s+(?:fewer|less)(?:\s+than\s+(?:that|this|it\s+says))?\s*,?\s+(?:and\s+|then\s+)+(?:add|put|pop|stick|chuck)\s+(?:them|it|those|these|that)(?:\s+(?:in|on|to|into)(?:\s+(?:the|my)\s+(?:cart|basket|trolley|bag))?)?(?:\s+(?:please|for\s+me))*", lambda m: ["take one off", "add it to the cart"]),
    (r"(?:(?:so|and)\s+)?(?:do|have)\s+they\s+(?:have|got|sell|do|stock)\s+(?:any\s+|some\s+|an?\s+)?(?P<what>(?!(?:it|this|that|them|one|more|to|a\s+lot)\b)[\w'-]+(?:\s[\w'-]+){0,3}?)(?:\s+(?:here|in\s+(?:here|stock)|on\s+(?:here|this\s+(?:site|page)))|\s*\?)*", lambda m: [f"search for {m['what']}"]),
    (r"(?:.*,\s+)?(?:so\s+)?(?:let|tell)\s+me\s+(?:know\s+)?when(?:ever)?\s+(?:they|he|she|this\s+(?:channel|guy|person|one))\s+(?:posts?|uploads?|puts?\s+(?:out|up)|releases?|brings?\s+out)\s+(?:anything|something|a|an|another|more|new)\b[^,;.]*", lambda m: ["subscribe"]),
    (r"(?:(?:flight|a(?:ir|ero)plane)\s+mode\s*(?:basically|really|please)?\s*,?\s+)?(?:so\s+|i\s+want\s+)?no\s+wi-?\s?fi\s+(?:and|or)\s+(?:no\s+)?bluetooth(?:\s+(?:please|now|for\s+(?:now|a\s+(?:bit|while))))*", lambda m: ["turn off the wifi", "turn off bluetooth"]),
    # "Sign me up to this channel so I get all the new ones"
    (r"sign\s+(?:me|us)\s+up\s+(?:to|for|with)\s+(?:this|that|his|her|their|the)\s+(?:channel|one|guy|man|woman|lady)(?:'s\s+channel)?(?:\s*,?\s+so\s+(?:that\s+)?(?:i|we)\b.*)?", lambda m: ["subscribe"]),
    (r"paste\s+(?:it|this|that|them|those)\s+(?:in|into|to|onto|on|in\s+to)\s+(?:the|my)\s+(?P<f>[\w'-]+(?:\s[\w'-]+)?)\s+folder", lambda m: [f"open the {m['f']} folder", "paste"]),
    # "Make me a copy of the dog picture in my downloads", "show me what's on the desktop"
    (rf"(?:make|do|get|put|give)\s+(?:me\s+)?a\s+copy\s+of\s+(?P<what>(?:the|my|that|this)\s+\S.{{0,40}}?)\s+(?:in|into|to|on|over\s+in)\s+{_IN_FOLDER}(?:\s+(?:please|too|as\s+well))*", lambda m: [f"copy {m['what']} to the {m['f']} folder"]),
    (r"(?:(?:let\s+me\s+)?see|show\s+me|have\s+a\s+look\s+at|look\s+at)\s+(?:what's|what\s+is|what\s+i(?:'ve|\s+have)(?:\s+got)?|everything)\s+on\s+(?:the|my)\s+desktop(?:\s+please)?", lambda m: ["show the desktop"]),
    (r"file\s+(?P<what>\S.{0,40}?)\s+away(?:\s+(?:out\s+of|from)\s+(?:the|my)\s+(?:inbox|list|way))?(?:\s*,?\s+(?:but\s+|because\s+|and\s+)?(?:i\s+(?:want|need|might|may|have)|don'?t\s+(?:delete|bin|lose))\b.*)?", _filed),
    # "Yes I want it, order it for me now please"
    (r"(?:(?:yes|yeah|yep|ok|okay|right|go\s+on(?:\s+then)?)[\s,]+)*(?:i\s+(?:do\s+)?want\s+(?:it|this|one)\s*[,.;]?\s+)?(?:(?:so|and|please|just)\s+)*order\s+(?:it|this|one)(?:\s+(?:for\s+me|now|please|then|today|right\s+away))*", lambda m: ["buy it"]),
    # "Let me have a look at my shopping basket", "take me to the till"
    (r"(?:(?:let\s+me|can\s+i|could\s+i|i\s+want\s+to|i'd\s+like\s+to)\s+)?(?:(?:have|take)\s+a\s+(?:quick\s+)?look\s+(?:at|in)|see|look\s+(?:at|in)|check|view)\s+(?:what's\s+in\s+)?(?:my|the)\s+(?:shopping\s+)?(?:cart|basket|trolley|bag)(?:\s+(?:please|now|first|again))*", lambda m: ["go to the cart"]),
    (r"(?:(?:that's|that\s+is|that'll\s+be)\s+(?:everything|all|it|the\s+lot)(?:\s+(?:now|then|i\s+need|for\s+(?:me|today)))?\s*[,.;]?\s+(?:(?:so|and|now)\s+)*)?(?:take\s+me|get\s+me|go|let's\s+go|head|off)\s+to\s+the\s+(?:tills?|checkouts?|cash\s+desk|cashier)(?:\s+(?:please|now|then))*", lambda m: ["go to the checkout"]),
    # "It mentions a river further down, take me to that"
    (r"(?:it|this|the\s+(?:page|article))\s+(?:mentions|talks\s+about|says\s+something\s+about|has\s+(?:a\s+bit|something)\s+(?:about|on))\s+(?:an?\s+|the\s+|some\s+)?(?P<what>[\w'-]+(?:\s(?!(?:further|lower|a|somewhere|down|below|here|there|near|at|in|on)\b)[\w'-]+)?)(?:\s+(?:further|lower|a\s+bit|somewhere|down|below|here|there|near|at|the|end|bottom|top|up))*\s*[,.;]\s+(?:(?:so|and|can\s+you|could\s+you|please)\s+)*"
     r"(?:take\s+me\s+to|open|go\s+to|click(?:\s+on)?|show\s+me|get)\s+(?:that|it)(?:\s+(?:page|one|link|article))?(?:\s+up)?(?:\s+(?:please|for\s+me))*", lambda m: [f"click {m['what']}"]),
    # "Line them all up by what type they are"
    (r"(?:line|sort|put|group|arrange|order|list)\s+(?:them|these|those|everything|it|the\s+files)\s+(?:all\s+)?(?:(?:up|out|in\s+order)\s+)?(?:by|according\s+to)\s+(?:what\s+|which\s+|how\s+)(?P<by>type|kind|sort|size|date|old|new|recent|big|large)(?:\s+of\s+\w+)?\s+(?:they|it|each\s+one)(?:'re|\s+are|\s+is|'s)", lambda m: [f"sort by {_BY_WHAT.get(m['by'].lower(), m['by'].lower())}"]),
    # "That letter belongs with my homework stuff, shift it over there"
    (r"(?:that|the|this|my)\s+(?P<what>(?!(?:one|thing)\b)[\w'-]+(?:\s(?!(?:belongs|should|goes|ought|needs|wants)\b)[\w'-]+)?)\s+(?:belongs|should\s+(?:be|go|live)|goes|ought\s+to\s+be|needs\s+to\s+(?:be|go)|wants\s+to\s+be)\s+(?:with|in|under|among)\s+(?:my\s+|the\s+)?(?P<f>[\w'-]+)(?:\s+(?:stuff|things|folder|files|bits|ones|papers))?"
     r"\s*[,.;]\s+(?:(?:so|and|please|can\s+you|could\s+you|just)\s+)*(?:shift|move|put|stick|pop|drop|drag|get|chuck)\s+(?:it|that)\s+(?:over\s+)?(?:in\s+)?(?:there|over|across|where\s+it\s+belongs|in|in\s+it)(?:\s+(?:please|for\s+me))*", lambda m: [f"move the {m['what']} to the {m['f']} folder"]),
    # "Underneath that put pick up the dry cleaning"
    (r"(?:underneath|under|below|beneath)\s+(?:that|this|it|there)\s*,?\s+(?:(?:can\s+you|please|just)\s+)*(?:put|write|add|type)\s+(?P<what>\S.*)", lambda m: [f"on the next line write {m['what']}"]),
    # "The dark screen is giving me a headache, normal please"
    (r"(?:the|this|that)\s+(?:dark|black)\s+(?:screen|mode|theme|background|look|thing)(?:'s|\s+is|\s+hurts|\s+gives|\s+does|\s+makes)\b(?:(?!\b(?:lovely|nice|good|better|great|keep|leave|love|like)\b).)*[,.;]\s+(?:.*\b)?(?:normal|light|white|bright|off|back|rid|change)\b.*", lambda m: ["turn off dark mode"]),
    # "Pop open the settings thing for me", "can I have a calculator"
    (rf"(?:pop\s+open|fire\s+up|(?:(?:can|could|may)\s+(?:i|we)\s+(?:please\s+)?)?(?:have|get)|give\s+me|get\s+me|let\s+me\s+have)\s+(?:up\s+)?(?:the|my|a)\s+(?P<what>{_PROGRAM})(?:\s+(?:thing|thingy|screen|page|bit))?(?:\s+(?:up|open|for\s+me|please|for\s+a\s+(?:second|minute|sec|bit|moment)|now))*", lambda m: [f"open {m['what']}"]),
    # "Yep, that's good, send it off."
    (rf"(?:(?:yep|yes|yeah|yup|ok|okay|right|alright|so|now)[\s,.]+)*{_FINE}(?:\s+(?:now|then|enough|to\s+me|as\s+it\s+is|like\s+that))*\s*[,.;]?\s+(?:(?:so|and|you\s+can|now|just|please|go\s+ahead\s+and)\s+)*(?P<do>send\s+(?:it|that)|save\s+(?:it|that)|print\s+(?:it|that))(?:\s+(?:off|out|now|away|then|for\s+me|please))*", lambda m: [m["do"].lower().replace("that", "it")]),
    # "Say thank you to Yosef for the photos, and tell him the beach one is my favourite."
    (r"(?:(?:say|send)\s+(?:a\s+(?:big\s+)?)?(?:thank\s+you|thanks)\s+to|thank)\s+(?P<who>(?!you\b)[A-Z][\w'-]+)\s+for\s+(?P<what>(?:(?!\b(?:and|then)\s+(?:tell|say|ask|let)\b)[^.;])+?)(?:\s*[,.;]?\s+(?:and\s+)?(?:tell|say\s+to|let)\s+(?:him|her|them)\s+(?:know\s+)?(?:that\s+)?(?P<more>(?!about\b)\S.*))?", _their_present),
    # "How tall does a sunflower get, google it for me"
    (r"(?P<what>\S.{5,90}?)\s*[,.;?]\s+(?:(?:and|so|can\s+you|could\s+you|please|just)\s+)*(?:google|look\s+(?:it|that)\s+up\s+on\s+google|search\s+google\s+for)(?:\s+(?:it|that|this))?(?:\s+(?:for\s+me|please|will\s+you|would\s+you))*", lambda m: [f"search google for {m['what']}"] if not restraint._ACTS.match(restraint.bare(m["what"])) and not re.search(r"[.!?;]\s|^(?:i|i'm|we|he|she|they|you)\b|\b(?:it|this|that|them|those|these|he|she|they)\b", m["what"], re.I) else None),
    # "Where's my email gone? I had it open a minute ago. Go back to it, please."
    (r"where(?:'s|\s+has|\s+is|\s+did)\s+my\s+(?P<what>[\w'-]+(?:\s[\w'-]+)?)\s+(?:gone|go|got\s+to|disappeared(?:\s+to)?|vanished(?:\s+to)?)\b.*[,.;!?]\s+(?:(?:so|and|please|just|can\s+you|could\s+you)\s+)*(?:go\s+back\s+to|take\s+me\s+(?:back\s+)?to|get|bring|show\s+me|go\s+to|put)\s+(?:it|that)(?:\s+(?:back|up|again|please|for\s+me))*", _found_again),
    (r"(?P<do>open|start|get|give\s+me|make)\s+(?:me\s+)?(?:up\s+)?one\s+of\s+(?:those|these|the|them)\s+(?P<kind>private|incognito)(?:\s+(?:windows?|tabs?|things|ones))?", lambda m: ["open a private window"]),
    # A link of the page beside the page.
    (r"(?:open|show\s+me|put|get|bring\s+up|click)\s+(?:me\s+)?the\s+(?P<what>[\w'-]+(?:\s[\w'-]+){0,3}?)\s+(?:link|page|article|one)(?:\s+up)?\s+in\s+(?:another|a\s+(?:new|separate|different|second|fresh)|its\s+own)\s+tab(?:\s*[,.;]\s+(?:(?:because|since|as|so)\s+)?(?:i|i'm|i'd|we|that\s+way)\b.*|\s+(?:so|because|as)\s+(?:that\s+)?i\b.*)?", lambda m: [f"open the {m['what']} link in a new tab"]),
    # "Could you move the budget out of here and into the Desktop folder?"
    (r"(?P<do>move|get|take|put|copy|shift)\s+(?P<what>(?:the|my|that)\s+\S.{0,40}?)\s+out\s+of\s+(?:here|this(?:\s+(?:folder|place))?|there)\s*,?\s+(?:and\s+)?(?:(?:put|move)\s+it\s+)?(?:in\s?to|in|to|over\s+to)\s+(?:the\s+|my\s+)?(?P<f>[\w'-]+(?:\s[\w'-]+)??)(?:\s+folder)?", _in_folder_now),
    # "That letter's really a complaint, so change its name to complaint."
    (r"(?:that|the|this|my)\s+(?P<what>(?!(?:one|thing)\b)[\w'-]+?(?:\s(?!(?:was|is|has|should|really)\b)[\w'-]+)?)(?:'s|\s+(?:is|was|has|should))\b[^.!?]*?[,.;\s]+(?:(?:so|and|please|can\s+you|could\s+you|just|you\s+can)\s+)+(?:change\s+its\s+name\s+to|rename\s+(?:it|that)(?:\s+(?:to|as))?|call\s+(?:it|that)|give\s+it\s+the\s+name)\s+(?P<name>\S.*?)(?:\s+(?:instead|please|then))*", lambda m: [f"rename the {m['what']} to {m['name']}"]),
    # "Which one did I get last? Put them in order of date for me."
    (r"(?:which|what)\b[^.?!]*\?\s+(?:(?:so|and|please|just|can\s+you|could\s+you)\s+)*(?:put|sort|arrange|list|order)\s+(?:them|these|those|it|the\s+files|everything|all\s+of\s+(?:them|it))\s+(?:all\s+)?(?:by|in\s+order\s+of|in)\s+(?:the\s+)?(?P<by>name|date|size|type|kind)(?:\s+order)?(?:\s+(?:for\s+me|please))*", lambda m: [f"sort by {m['by'].lower()}"]),
    # "Hide everything except what I'm writing, but don't close anything."
    (r"(?:hide|minimi[sz]e|put\s+away|get\s+rid\s+of|tuck\s+away)\s+(?:everything|all\s+(?:of\s+)?(?:it|this|the\s+windows))\s+(?:except|but|apart\s+from|other\s+than|besides)\s+(?:for\s+)?(?:what|the\s+(?:thing|one|window|page))\s+(?:that\s+)?i'?(?:m|\s+am)\s+(?:\w+ing)(?:\s+(?:on|at|in|now|with|right|here))*(?P<more>\s*,?\s+(?:but|and)\s+(?:do\s+not|don'?t)\s+(?:close|shut)\s+(?:anything|any\s+of\s+(?:it|them)|them))?", lambda m: ["minimize everything but this window"] if m["more"] or re.match(r"(?:hide|mini|put|tuck)", m[0], re.I) else None),
    # "Take me through to the checkout, I'll do the paying myself."
    (r"(?:go|take\s+me|get\s+me|bring\s+me|head|move|proceed|continue|on)\s+(?:(?:on|through|straight|over|along|now)\s+)*to\s+(?:the\s+)?check\s?out(?:\s+(?:page|bit|part))?(?:\s*[,.;]?\s+(?:and\s+|but\s+|because\s+|then\s+)*(?:i'll|i\s+will|i\s+can|i\s+want\s+to|let\s+me)\s+(?:do|handle|sort(?:\s+out)?|see\s+to|take\s+care\s+of|pay|put|type|fill|enter|finish)\b.*)?", lambda m: ["go to the checkout"]),
    # "See if they've got a teapot, just a little one."
    (r"(?:see|check|find\s+out|have\s+a\s+look)\s+(?:if|whether)\s+(?:they(?:'ve|\s+have|\s+do|\s+sell|\s+stock)|there(?:'s|\s+is|\s+are)|this\s+(?:shop|place|site)\s+(?:has|sells|does))(?:\s+(?:got|have|sell|stock|do))?\s+(?:an?|any|some)\s+(?P<what>(?!(?:[\w'-]+\s+){0,2}ones?\b)(?!(?:more|one|other|others|left|way|chance|news|e-?mails?|messages?|answer|reply|problem|update|updates)\b)[\w'-]+(?:\s(?!(?:left|on|in|here|for|that|which|with|under|and|or)\b)[\w'-]+){0,2})(?:\s+left)?(?:\s+(?:here|on\s+here|in\s+here|in\s+stock))?(?:\s*[,.;]\s+(?:just|only|nothing|not|i|i'm|we|it's|there's|my|for)\b.*)?", lambda m: [f"search for {m['what']}"]),
    # A name and an address, and what it is to say.
    (rf"(?:write|send\s+(?:an?\s+)?(?:e-?mail|message|note)|e-?mail|message)\s+(?:to\s+)?(?:my\s+|the\s+)?[\w'-]+(?:\s[A-Z][\w'-]*)?\s*,\s+(?:at\s+|(?:it's|that's)\s+)?(?P<to>{_AT})\s*,?\s+(?:and\s+)?thank\s+(?:her|him|them)\s+(?P<body>for\s+\S.*)", lambda m: [f"send an email to {m['to']} saying Thank you {m['body']}"]),
    (rf"(?:tell|let)\s+(?:my\s+)?[A-Z][\w'-]*\s+(?:know\s+)?(?:that\s+)?(?P<body>(?!(?:to|about)\b)\S.*?)\s*[.;]\s+(?:(?:he|she|they)(?:'s|'re|\s+is|\s+are)|(?:his|her|their)\s+(?:e-?mail|address)(?:\s+address)?\s+is|it's|that's)\s+(?:at\s+|on\s+)?(?P<to>{_AT})", lambda m: [f"send an email to {m['to']} saying {m['body'][:1].upper() + m['body'][1:]}"]),
    # "Take Rob off this email. Meg can stay, and after that it's ready to go."
    (r"(?P<do>(?:take|remove|drop|delete)\s+[\w@.'-]+\s+(?:off|from)\s+(?:this|the|that)\s+(?:e-?mail|message|list))\b.*?[,.;]\s+(?:.*\b(?:and|then|that)\s*,?\s+)?(?:it's|that's|it\s+is|it\s+can)\s+(?:be\s+)?(?:(?:ready|good|fine|okay|ok)\s+to\s+)?(?:go|send|be\s+sent|sent)(?:\s+(?:off|out|now))?", lambda m: [m["do"], "send it"]),
    # To be typed, not looked up: they press Enter themselves.
    (rf"(?:just\s+)?(?:put|type|write|enter|stick)\s+(?P<what>\S.*?)\s+(?:in|into|in\s+to)\s+(?:the|that|this)\s+{_ITS_BOX}(?P<more>\b.*)?", lambda m: [f"type {m['what']} in the search box"] if not (m["more"] or "").strip(" .,!?") or re.search(r"\b(?:don'?t|do\s+not|without|leave|that's\s+all|only|nothing)\b", m["more"], re.I) else None),
    (r"(?P<do>close|shut|get\s+rid\s+of|go\s+(?:back\s+)?to|switch\s+to|show\s+me)\s+the\s+tab\s+(?:with|that\s+has|that's\s+got|which\s+has)\s+(?:all\s+)?(?:the\s+|my\s+|those\s+)?(?P<what>[\w'-]+(?:\s[\w'-]+)?)(?:\s+(?:on|in|up|open)(?:\s+(?:it|there))?)?(?:\s*,?\s+please)?", lambda m: [f"{'close' if m['do'].lower() in ('shut', 'get rid of') else m['do']} the {m['what']} tab"]),
    (r"(?P<do>(?:close|shut|get\s+rid\s+of|quit)\s+(?:the|my|that|this)\s+\S.{0,30}?)\s+(?:altogether|completely|entirely|for\s+good)", lambda m: [m["do"]]),
    # Files: where it is said first, what to do with it after that.
    (rf"there(?:'s|\s+is|\s+should\s+be)\s+(?:an?|the|my)\s+(?P<what>\S.*?)\s+(?:in|on)\s+{_IN_FOLDER}\s*[.,;]\s+(?:(?:can|could|would|will)\s+you\s+|please\s+|so\s+|and\s+|just\s+)*(?P<do>open|delete|move|copy|rename|play|get\s+rid\s+of|bin|put|show\s+me)\s+(?:it|that)(?P<rest>\b.*)?", _that_file),
    (rf"(?:.*[\s,.])?(?:the|my)\s+(?P<what>(?!same\b)[\w'-]+(?:\s[\w'-]+){{0,3}}?)\s*[.,;]\s+(?:.*[.,;]\s+)?(?:it's|it'll\s+be|it\s+is|it\s+will\s+be|it\s+should\s+be|it\s+must\s+be)\s+in\s+{_IN_FOLDER}\s*[.,;]\s+(?:(?:so|and|please|just|can\s+you|could\s+you)\s+)*(?P<do>open|show\s+me)\s+(?:it|that)(?:\s+up)?(?:\s*[,.;]\s+(?:don'?t|do\s+not|leave)\b.*)?", lambda m: [f"open the {m['f'].lower()} folder", f"open the {m['what']} file"]),
    # "Get rid of the two with numbers after them, the plain one stays."
    (r"(?:delete|remove|bin|trash|throw\s+(?:out|away)|get\s+rid\s+of|chuck(?:\s+out)?)\s+(?:(?:the|all|both|those)\s+)+(?:(?P<n>two|three|four)\s+)?(?:(?:ones?|files?)\s+)?(?:with|that\s+have|that've\s+got)\s+(?:the\s+|an?\s+)?(?:numbers?|brackets)\b(?:(?!\b(?:move|open|copy|rename)\b).)*",
     lambda m: [f"delete the {m['n'] + ' ' if m['n'] else ''}ones with numbers"]),
    # "I've paid the gas so that can come off": its line in the list.
    (r"(?:(?:i|we|he|she|they)(?:'ve|\s+have|'s|\s+has)?\s+(?:already\s+)?\w+(?:\s+(?:up|for|back|out))?\s+)?(?:the|my)\s+(?P<what>[\w'-]+)\s*,?\s+(?:(?:so|and)\s+)?(?:(?:that|it)(?:\s+one)?\s+)?(?:can|should)\s+(?:come\s+off|be\s+(?:crossed|ticked|taken)\s+off)(?:\s+(?:now|the\s+list|my\s+list|this\s+list))*(?:\s*,?\s+(?:and|but)\s+(?:leave|keep)\s+.*|\s*,?\s+and\s+(?:the\s+)?\w+\s*,?\s+no\b.*|\s*[.,;]\s+(?:so\s+)?(?:it's\s+)?just\s+the\s+(?P=what)\b.*)?", lambda m: [f"delete the {m['what']} line"]),
    # "Clear everything off the screen so I can see my desktop"
    (r"(?:clear|get|move|take|put)\s+(?:everything|all\s+(?:of\s+)?(?:it|this|these|the\s+windows)|the\s+lot|it\s+all)\s+(?:off|out\s+of\s+the\s+way|away)(?:\s+(?:of\s+)?(?:the|my)\s+screen)?\s*,?\s+(?:so\s+(?:that\s+)?)?(?:i\s+(?:can|could|want\s+to|need\s+to)\s+(?:see|get\s+to)|and\s+show\s+me)\s+(?:the|my)\s+desktop", lambda m: ["show the desktop"]),
    # "Have a look at what I've sent"
    (r"(?:(?:can|could|may)\s+i\s+)?(?:please\s+)?(?:have\s+a\s+look\s+at|take\s+a\s+look\s+at|look\s+at|see|show\s+me|go\s+to|open|check)\s+(?:what|everything|all|all\s+the\s+(?:e-?mails|messages|ones)|the\s+(?:e-?mails|messages|ones|things))\s+(?:that\s+)?i(?:'ve|\s+have)?\s+(?:already\s+)?(?P<do>sent|binned|deleted|starred)(?:\s+(?:already|lately|recently|so\s+far))?", lambda m: [f"go to {'trash' if m['do'].lower() in ('binned', 'deleted') else m['do'].lower()}"]),
    # "Start an email to tom@example.com, then type hi tom in the body": they say every step, and none says send.
    (rf"(?P<a>(?:(?:write|start|open|compose|make|create|begin)\s+)?(?:an?\s+)?(?:new\s+)?e-?mail\s+to\s+{_AT}(?:\s*,?\s+(?:with\s+)?(?:the\s+)?subject\s+(?:(?!\b(?:type|write|put)\b).)+?)?)\s*,?\s+(?:and\s+)?(?:then\s+)?(?P<b>(?:type|write|put)\s+\S.*?\s+(?:in|into)\s+the\s+(?:body|message|main\s+(?:text|part)|text\s+box))",
     lambda m: [re.sub(r"(?i)^(?:write|compose|make|create|begin)\b", "start", m["a"]), m["b"]]),
    # "Don't subscribe, just like it"
    (r"(?:please\s+)?(?:don'?t|do\s+not)\s+(?:(?!\b(?:just|only)\b)[\w']+\s*){1,6}?[,.;]?\s*\b(?:just|only)\s+(?P<do>(?:like|open|play|pause|click|press|scroll|mute|unmute|close|minimi[sz]e|archive|save|add|read|show|copy|star|follow|subscribe)\b.*)", lambda m: [m["do"]]),
    # "Go on to the next clip"
    (r"(?:(?:go|move|skip|jump|on)\s+(?:on\s+)?(?:to\s+)?|play\s+|put\s+on\s+)the\s+next\s+(?:clip|video|film)(?:\s+(?:please|then|now))*", lambda m: ["next video"]),
    # "Put the letter in the recycle bin"
    (r"(?:put|drop|drag|move|throw|chuck|stick|bung|send|toss)\s+(?P<w>(?:the|my|this|that|both)\s+\S.*?)\s+(?:in|into|to)\s+the\s+(?:recycle|recycling|rubbish)\s+bin", lambda m: [f"delete {m['w']}"]),
    # "Open Notepad and the calculator and put them side by side, Notepad on the left"
    (r"open\s+(?:up\s+)?(?:the\s+|my\s+)?(?P<a>[\w]+(?:\s\w+)??)\s+and\s+(?:the\s+|my\s+)?(?P<b>[\w]+(?:\s\w+)??)\s*,?\s+(?:and\s+)?(?:then\s+)?(?:put|place|have|snap|line|show)\s+(?:them|both)(?:\s+(?:up|both))?\s+(?:side\s+by\s+side|next\s+to\s+each\s+other|beside\s+each\s+other)(?:\s*,?\s+(?:with\s+|and\s+)?(?:the\s+)?(?P<x>[\w]+(?:\s\w+)?)\s+on\s+the\s+(?P<side>left|right))?", _side_by_side),
    # "Copy the budget to the desktop and then delete it from here"
    (r"copy\s+(?P<w>\S.*?)\s+(?:over\s+)?(?:to|into)\s+(?P<to>(?:the|my)\s+\S.*?)\s*,?\s+(?:and\s+)?(?:then\s+)?(?:delete|remove|get\s+rid\s+of)\s+(?:it|the\s+(?:old|original|first)(?:\s+one)?|that\s+one|this\s+one)(?:\s+(?:from|in)\s+(?:here|this\s+folder)|\s+here)", lambda m: [f"move {m['w']} to {m['to']}"]),
    # "Type dear grandma, press enter twice and type thank you"
    (r"(?P<a>(?:type|write)\s+\S.*?)\s*,?\s+(?:and\s+)?(?:then\s+)?(?P<k>(?:press|hit)\s+(?:the\s+)?(?:enter|return|tab)(?:\s+key)?(?:\s+(?:once|twice|\w+\s+times))?)\s*,?\s+(?:and\s+)?(?:then\s+)?(?P<b>(?:type|write)\s+\S.*)", lambda m: [m["a"], m["k"], m["b"]]),
    # "I had a shop open somewhere, where's it gone, can you go back to it"
    (r"(?:i|we)\s+had\s+(?:an?|the|my|some)\s+(?P<w>[\w'-]+(?:\s[\w'-]+)?)\s+(?:open|up)(?:\s+(?:somewhere|here|before|earlier|just\s+now|a\s+(?:minute|moment|second)\s+ago))*\s*[,.;]?\s+.*?\b(?:(?:go|get|take\s+me|switch)\s+back\s+to\s+(?:it|that)|bring\s+(?:it|that)\s+(?:back|up)|find\s+(?:it|that)|show\s+(?:it|that|me\s+it))(?:\s+(?:please|for\s+me|again))*", lambda m: [f"switch to {_window(m['w'])}" if _AN_APP.fullmatch(m["w"]) else f"go to the {m['w']} tab"]),
    # "I can't see my video, the Notepad's sitting on top of it"
    (r"(?:.*?[,.;]\s+)?(?:(?:because|cause)\s+)?(?:the\s+|my\s+|that\s+|this\s+)?(?P<w>[\w]+(?:\s\w+)?)(?:'s|\s+is)\s+(?:(?:sitting|sat|right|stuck|just|all)\s+)*(?:on\s+top\s+of|in\s+front\s+of|covering(?:\s+up)?|blocking|hiding|in\s+the\s+way(?:\s+of)?|over)(?:\s+(?:it|everything|(?:my|the)\s+\w+))?", lambda m: [f"minimize {m['w']}"] if _AN_APP.fullmatch(m["w"]) else None),
    # "Mum says clear out the downloads, so just the song, keep the photo"
    (r"(?:(?:my\s+)?\w+\s+says\s+(?:to\s+|i\s+(?:should|have\s+to)\s+)?)?(?:clear|clean|tidy|sort)\s+(?:(?:out|up)\s+)?(?:the|my|these|this)\s+\w+(?:\s+folder)?(?:\s+(?:out|up))?\s*[,.;]\s+(?:(?:so|but|and)\s+)?(?:just|only)\s+(?:delete\s+|bin\s+)?the\s+(?P<what>[\w'-]+(?:\s(?!and\b)[\w'-]+)?)\s*[,.;]?\s+(?:(?:and|but)\s+)?(?:keep|leave)\s+(?:the|my)\s+[\w' -]+",
     lambda m: [f"delete the {m['what']}"]),
    # "That's enough of the Notepad, get rid of it but keep the calculator open"
    (r"(?:(?:that's|that\s+is|that'll\s+be|i've\s+had|i\s+have\s+had|we've\s+had|had)\s+)?(?:enough\s+of|it\s+for)\s+(?:the\s+|my\s+|this\s+|that\s+)?(?P<what>(?!(?:it|this|that|them)\b)[\w'-]+(?:\s(?!(?:for|now|today)\b)[\w'-]+)?)(?:\s+(?:for\s+)?(?:now|today))*\s*[,.;]?\s+(?:(?:so|and|you\s+can|can\s+you|could\s+you|please|just|now)\s+)*(?P<do>get\s+rid\s+of|close|shut|quit|exit)\s+(?:it|that)(?:\s+(?:down|away|now|off))*(?:\s*,?\s+(?:but|and)\s+(?:keep|leave)\s+(?:the\s+|my\s+)?[\w' -]+)?",
     lambda m: [f"close {'this window' if re.fullmatch(r'(?i)notes?|text|page|document|letter|list|window|app|program|thing', m['what']) else m['what']}"]),
    # "Headphones time, bluetooth please"
    (r"(?:[^,.;]{2,40}[,.;]\s+)?(?:the\s+)?(?P<what>wi-?\s?fi|bluetooth|dark\s+mode|night\s+light)(?:\s+(?P<x>on|off))?(?:\s*,?\s+please)?", lambda m: [f"turn {(m['x'] or 'on').lower()} {m['what'].lower()}"]),
    # "Click search, type tiger sharks and press enter": one search.
    (r"(?:click|press|tap|go)(?:\s+(?:on|in|into|to))?\s+(?:the\s+)?search(?:\s+(?!(?:for|up)\b)[\w']+){0,2}\s*,?\s+(?:and\s+)?(?:then\s+)?(?:type|write|enter|put)\s+(?:in\s+)?(?P<w>\S.*?)\s*,?\s+(?:and\s+)?(?:then\s+)?(?:press|hit|click|tap)\s+(?:on\s+)?(?:the\s+)?(?:enter|return|search|go)(?:\s+(?:key|button))?", lambda m: [f"search for {m['w']}"]),
    # The address bar.
    (r"(?:(?:click(?:\s+(?:on|in))?|go\s+to|select)\s+the\s+(?:address|url|web\s+address)\s+(?:bar|box|field)\s*,?\s+(?:and\s+)?(?:then\s+)?)?(?:type|write|enter|put)\s+(?:in\s+)?(?P<w>\S.*?)(?:\s+(?:in|into|on|to)\s+the\s+(?P<bar>address|url|web\s+address)\s+(?:bar|box|field))?(?:\s*,?\s+(?:and\s+)?(?:then\s+)?(?:press|hit)\s+(?:enter|return|go))?", _to_the_bar),
    # "I'm done with the Notepad, get rid of it", "That song was only for the party, so get rid of it, but not the mug photo"
    (r"(?:i'm|i\s+am|we're)\s+(?:all\s+)?(?:done|finished)\s+with\s+(?:the\s+|my\s+|this\s+|that\s+)?(?P<what>(?!(?:it|this|that|them)\b)[\w'-]+(?:\s[\w'-]+)?)(?:\s+now)?\s*[,.;]?\s+(?:(?:so|and|you\s+can|can\s+you|could\s+you|please|just|now)\s+)*(?P<do>get\s+rid\s+of|close|shut|quit|exit|minimi[sz]e|hide|put)\s+(?:it|that)(?:\s+(?:down|away|now|off))*", lambda m: [f"{'close' if m['do'].lower().startswith(('get', 'shut', 'quit', 'exit')) else 'minimize' if m['do'].lower() in ('hide', 'put') else m['do'].lower()} {'this window' if re.fullmatch(r'(?i)notes?|text|page|document|letter|list|window|app|program|thing', m['what']) else m['what']}"]),
    (r"(?:that|the|this|my)\s+(?P<what>(?!(?:one|thing)\b)[\w'-]+(?:\s(?!(?:was|is|has|were)\b)[\w'-]+)?)(?:'s|\s+(?:was|is|has|were))\s+[^.!?]*?[\s,]+(?:so|and)\s+(?:(?:please|can\s+you|could\s+you|just|you\s+can)\s+)*(?P<do>get\s+rid\s+of|delete|bin|throw\s+away|chuck)\s+(?:it|that)(?:\s+(?:out|away|now|please))*(?:\s*,?\s+(?:but\s+)?not\s+(?:the|my)\s+(?P<not>[\w' -]+))?", lambda m: [f"delete the {m['what']}"] if not m["not"] or not restraint.words(m["what"]) & restraint.words(m["not"]) else None),
    # "Email sam@example.com and wish him a happy birthday"
    (rf"(?:(?:quick|quickly)\s*,?\s+)?(?:e-?mail|write\s+(?:an\s+e-?mail\s+)?to|message|send\s+(?:an\s+e-?mail|a\s+message)\s+to)\s+(?P<who>{_AT}|[A-Z][\w'-]+)\s*,?\s+(?:and\s+)?(?:to\s+)?wish\s+(?:him|her|them)\s+(?:an?\s+)?(?P<w>(?:(?:very|really)\s+)?(?:happy|merry|good|lovely)\s+[\w ]{{3,40}}?)", lambda m: [f"send an email to {m['who']} saying {m['w']}"]),
    # "It must be the wifi. Go and see if it's off, and if it is put it on": already on, it stays as it is.
    (r"(?:.*?\b(?:the|my)\s+(?P<a>wi-?\s?fi|bluetooth|dark\s+mode|night\s+light)\b.*?[\s,.;!?]+)?(?:(?:can|could|will|would)\s+you\s+)?(?:please\s+)?(?:go\s+and\s+)?(?:see|check|look|find\s+out)\s+(?:if|whether)\s+(?:it's|it\s+is|that's|(?:the\s+|my\s+)?(?P<b>wi-?\s?fi|bluetooth|dark\s+mode|night\s+light)(?:'s|\s+is))\s+(?:switched\s+|turned\s+)?(?P<is>on|off)\s*[,;.]?\s+(?:and\s+|so\s+)?(?:then\s+)?(?:if\s+(?:it\s+is|so|it's\s+(?P=is))\s*,?\s+)?(?:then\s+)?(?:please\s+)?(?:just\s+)?(?:put|turn|switch)\s+(?:it|that)\s+(?:back\s+)?(?!(?P=is)\b)(?P<to>on|off)", lambda m: [f"turn the {m['b'] or m['a']} {m['to']}"] if m["a"] or m["b"] else None),
    # "Delete them, go back to the mug and then add just the one."
    (r"(?:delete|remove|take\s+out|get\s+rid\s+of)\s+(?:them|these|those|all\s+(?:of\s+them|three|four)|the\s+lot)\s*,?\s+(?:and\s+)?(?:then\s+)?go\s+back\s+to\s+the\s+(?P<what>[\w'-]+(?:\s[\w'-]+)?)\s*,?\s+(?:and\s+)?(?:then\s+)?add\s+(?:just\s+|only\s+)?(?:the\s+)?one(?:\s+(?:of\s+them|to\s+(?:the|my)\s+(?:cart|basket)))?", lambda m: ["empty the cart", f"go back to the page with the {m['what']}", "add one to the cart"]),
    # A window on one half of the screen.
    (r"(?:put|move|get|drag|shift|slide)\s+(?P<what>\S.{0,30}?)\s+(?:over\s+)?(?:so\s+(?:that\s+)?(?:it|that)\s+)(?:fills?|takes?\s+up|covers?|is\s+on|sits\s+on)\s+(?:just\s+|only\s+)?the\s+(?P<side>left|right)(?:[\s-]+hand)?(?:\s+(?:half|side))?(?:\s+of\s+(?:the|my)\s+screen)?", lambda m: [f"put {m['what']} on the {m['side'].lower()}"]),
    (r"(?:(?:my|the)\s+)?(?P<a>(?!(?:put|move|show|snap|have|open|get|and|write|type|add|note|say|tell|search|find|it|that|this)\b)[\w-]+(?:\s[\w-]+)?)\s+on\s+the\s+(?P<x>left|right)\s*,?\s+(?:and\s+)?(?:(?:my|the)\s+)?(?P<b>[\w-]+(?:\s[\w-]+)?)\s+on\s+the\s+(?P<y>left|right)(?:\s*,?\s+and\s+(?:(?:my|the)\s+)?(?P<c>[\w-]+)\s*,?\s+(?:you\s+can\s+)?(?:just\s+)?(?:minimi[sz]e(?:\s+(?:it|that))?|minimi[sz]ed|(?:put|tuck)\s+(?:it|that)\s+away|away|out\s+of\s+the\s+way|hide\s+(?:it|that)))?",
     lambda m: [f"put {_window(m['a'])} on the {m['x'].lower()}", f"put {_window(m['b'])} on the {m['y'].lower()}", *([f"minimize {_window(m['c'])}"] if m["c"] else [])] if m["x"].lower() != m["y"].lower() else None),
    (r"(?:(?:go|take\s+me)\s+to|open|show\s+me|find(?:\s+me)?|get(?:\s+me)?|see|bring\s+up)\s+(?:(?:the|that|my|a)\s+)?(?:list\s+(?:of|with)\s+)?(?:all\s+)?(?:(?:of\s+)?(?:the|my)\s+)?(?:videos?|ones|songs)\s+(?:that\s+)?"
     r"i(?:'ve|\s+have)?\s+(?:already\s+)?(?P<how>liked|saved|watched)(?:\s+(?:before|already|so\s+far))?", _videos_i),
    (r"(?:(?:just|only)\s+)*(?:show(?:\s+me)?|see(?:ing)?|list(?:ing)?)\s+(?:(?:just|only)\s+)*(?:the\s+)?(?:ones|videos|episodes)\s+(?:that\s+)?i(?:'ve\s+not|\s+haven'?t|\s+have\s+not)\s+(?:watched|seen)(?:\s+(?:yet|before))?", lambda m: ["click unwatched"]),
    (r"(?:have|take|do)\s+a\s+(?:quick\s+|good\s+)?(?:look|search)(?:\s+(?:around|round))?\s+(?:(?:on|in)\s+(?:here|there)\s+)?for\s+(?!(?:a|one)\s+(?:sec|second|moment|minute|bit|while)\b|me\b|it\b|them\b|myself\b|yourself\b)(?P<what>\S.*?)(?:\s+(?:in|on)\s+(?:here|there|this\s+(?:shop|site|website|page)))?", lambda m: [f"search for {m['what']}"] if not re.match(r"(?:one|some|it|that|them|any)\b", m["what"], re.I) else None),
    # "Show me the tunnel page for a second and then come back to this one."
    (r"(?P<do>(?:show|open|go\s+(?:to|on)|take\s+me\s+to|let\s+me\s+see|get|bring\s+up|click|switch\s+to|visit)\s\S.*?)\s+(?:for\s+a\s+(?:second|moment|minute|bit|sec)|quickly|briefly)\s*,?\s+(?:and|then|and\s+then)\s+(?:(?:come|go|get|bring\s+me|take\s+me)\s+(?:straight\s+|right\s+)?back)(?:\s+(?:to\s+)?(?:here|this(?:\s+(?:one|page|article|site))?|where\s+(?:i|we)\s+(?:am|are|was|were)))?", lambda m: [m["do"], "go back"]),
    (r"(?P<do>(?:search|look|google|find)\b\S*\s\S.*?)(?:\s+(?:for\s+me|instead|please))*\s+(?:for\s+me\s+instead|instead\s+for\s+me|instead\s+please|for\s+me\s+please)", lambda m: [m["do"]]),
    # "I'm finished with my note, get rid of it": the window, not the words.
    (r"(?:i'm|i\s+am|we're|we\s+are|all)\s+(?:all\s+)?(?:finished|done|through)\s+with\s+(?:my|this|the|that)\s+(?:note|notes|notepad|letter|window|page|document|program|app|calculator|thing|one)\s*(?:now)?\s*[,.;]\s+(?:(?:so|and|you\s+can|please|now|just)[\s,]+)*(?:get\s+rid\s+of|close|shut|put\s+away|put|get)\s+(?:it|that|this)(?:\s+(?:away|down|up|out\s+of\s+(?:the|my)\s+way|off\s+(?:the|my)\s+screen))?", lambda m: ["close this window"]),
    # An address said after the name.
    (rf"(?:send|write|drop)\s+(?:my\s+)?[\w'-]+(?:\s[A-Z][\w'-]*)?\s+an?\s+(?:(?:quick|short|little|new)\s+)*(?:e-?mail|message|note|line)\s*,?\s+(?:at\s+|to\s+|(?:it's|that's)\s+)?(?P<to>{_AT})\s*,?\s+(?:and\s+)?(?:to\s+say|saying|say|to\s+tell\s+(?:her|him|them)|(?:tell|telling)\s+(?:her|him|them)|that\s+says)\s+(?:that\s+)?(?P<body>\S.*)", _sends),
    (rf"(?:send|write)\s+an?\s+(?:(?:quick|short|little|new)\s+)*(?:e-?mail|message|note)\s+to\s+(?:my\s+|the\s+)?[\w'-]+(?:\s[A-Z][\w'-]*)?\s*,\s+(?:at\s+|(?:it's|that's)\s+)?(?P<to>{_AT})\s*,?\s+(?:and\s+)?(?:to\s+say|saying|say|to\s+tell\s+(?:her|him|them)|(?:tell|telling)\s+(?:her|him|them)|that\s+says)\s+(?:that\s+)?(?P<body>\S.*)", _sends),
    (rf"(?:e-?mail|message|write\s+to|send\s+an?\s+(?:e-?mail|message)\s+to)\s+(?:my\s+|the\s+)?[\w'-]+(?:\s[\w'-]+)?\s*,?\s+(?:it's|that's|that\s+is|it\s+is|(?:his|her|their|the)\s+(?:address|e-?mail)\s+is|at)\s+(?P<to>{_AT})\s*,?\s+(?:and\s+)?(?:say|saying|to\s+say|tell\s+(?:her|him|them))\s+(?:that\s+)?(?P<body>\S.*)", _sends),
    (rf"(?:e-?mail|message|write\s+to|send\s+an?\s+(?:e-?mail|message)\s+to)\s+(?:my\s+|the\s+)?[\w'-]+(?:\s[\w'-]+)?\s*,?\s+(?:it's|that's|that\s+is|it\s+is|(?:his|her|their|the)\s+(?:address|e-?mail)\s+is|at)\s+(?P<to>{_AT})\s*,?\s+(?:and\s+)?(?:to\s+)?(?P<asks>ask)\s+(?:(?:her|him|them)\s+)?(?P<body>(?:if|whether|when|what|where|how|which|who)\s+\S[^?]*)", _sends),
    # "This is so good, save it and give it a like too."
    (r"(?:(?:this|that|it)(?:'s|\s+is)\s+[^,.]{1,30},\s+)?save\s+(?:it|this|(?:this|the)\s+video)\s*,?\s+and\s+(?:give\s+(?:it|this)\s+a\s+(?:like|thumbs\s+up)|like\s+(?:it|this))(?:\s+(?:too|as\s+well|also))?", lambda m: ["save this video", "like this video"]),
    # "Shut Settings and File Explorer, the other two can stay."
    (rf"(?:close|shut|quit|exit)\s+(?:the\s+|my\s+)?(?P<a>{_PROGRAM})\s+and\s+(?:the\s+|my\s+)?(?P<b>{_PROGRAM})", lambda m: [f"close {m['a']}", f"close {m['b']}"]),
    # "Take them out of the cart and go back to the page with the mug on it."
    (r"(?:take|get)\s+(?:them|these|those|it\s+all|everything|the\s+lot|all\s+of\s+(?:it|them|these))(?:\s+all)?\s+(?:back\s+)?out\s+of\s+(?:the|my)\s+(?:cart|basket|trolley)\s*,?\s+(?:and\s+)?(?:then\s+)?go\s+back\s+to\s+the\s+(?P<what>page\s+with\s+the\s+[\w'-]+(?:\s[\w'-]+)?\s+on(?:\s+it)?|[\w'-]+(?:\s[\w'-]+)?\s+page|[\w'-]+)", lambda m: ["empty the cart", f"go back to the {m['what']}"]),
    # Somebody else on the email that is being written.
    (rf"(?:(?:put|add|include|copy(?:\s+in)?|cc)\s+)(?:(?!an?\b|the\b)[A-Z][\w'-]*\s*,?\s+)?(?:(?:on|to|in|into)\s+(?:this|it|that|the\s+(?:e-?mail|message|list))(?:\s+one)?\s*,?\s+)?(?:(?:as\s+well|too|also)\s*,?\s+)?(?:(?:it's|that's|at)\s+)?(?P<to>{_AT})(?:\s*,?\s+(?:to|on|in|into)\s+(?:this|it|that|the\s+(?:e-?mail|message|recipients|to\s+(?:box|field|line))))?"
     r"(?:\s*,?\s+(?:as\s+well|too|also))?(?:\s*,?\s+(?:next\s+to|beside|along\s*(?:with|side)|with)\s+[A-Z][\w'-]*)?", _also_to),
    (r"(?:put|write|add|stick)\s+(?:in\s+)?(?:the|today's|a)\s+date\s+(?P<at>(?:at|on|in)\s+the\s+(?:very\s+)?(?:top|bottom|end|start))\s*,?\s+(?:it's|it\s+is|which\s+is|that's|that\s+is)\s+(?P<d>[^,.;]+)", lambda m: [f"add {_date(m['d'])} {m['at']}"]),
    (r"(?:close|shut|get\s+rid\s+of)\s+(?:both\s+)?the\s+(?P<a>\w+)(?:\s+tab)?\s+and\s+(?:the\s+)?(?P<b>\w+)(?:\s+tabs?)?\s*,?\s+(?:and\s+|but\s+)?(?:leave|keep)(?:\s+me)?\s+(?:with\s+)?(?:the\s+)?(?:other(?:s|\s+(?:one|two|three|ones|tabs?))|rest)(?:\s+(?:open|alone|there|up))?", lambda m: [f"close the {m['a']} tab", f"close the {m['b']} tab"]),
    # "Don't close anything, just put the other two away so I can see my page."
    (r"(?:.*\bdon'?t\s[^,.]*[,.]\s+(?:(?:just|and|but|please)\s+)*)?(?:put|move|get|tuck|minimi[sz]e|hide)\s+(?:all\s+)?(?:of\s+)?the\s+(?:others|other\s+(?:one|two|three|ones|windows?|things|stuff))(?:\s+(?:windows?|ones|things|programs|apps))?(?:\s+(?:away|down|to\s+one\s+side|aside|out\s+of\s+(?:the|my)\s+way))?(?:\s*,?\s+so\s+(?:that\s+)?(?:i|we)\s+can\s+(?:see|read|get\s+(?:back\s+)?(?:to|at))\s+(?:my|the|this)\s+(?P<keep>\w+)\b.*)?",
     lambda m: [f"minimize everything but {'the browser' if (m['keep'] or '').lower() in ('page', 'site', 'website', 'video', 'article', 'browser', 'tab') else 'this window' if not m['keep'] or m['keep'].lower() in ('window', 'screen', 'one') else 'the ' + m['keep']}"]),
)  # fmt: skip
# Why it is wanted, after the request: "..., I'm not paying today"
_WHY = r"(?:\s*[,.;]?\s+(?:so|because|since|'?cause)\s+[^.!?]*|\s*[,.;]\s+(?:i|i'm|i've|i'd|we|we're|we've|it's|he's|she's|they|they're|my|that's)\s+(?!(?:want|need|like)\b(?!\s+to\b))[^.!?]*)?"
# "..., leave the others alone"
_THE_OTHERS = r"(?:\s*[,.;]?\s+(?:and\s+|but\s+)?(?:(?:leave|keep)\s+(?:the\s+)?(?:others?|rest|other\s+(?:ones?|two|three|four))(?:\s+(?:alone|there|as\s+(?:they|it)\s+(?:are|is)|where\s+(?:they|it)\s+(?:are|is)))?))?"
_SUM_N = r"(?:\d[\d,.]*|(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundred|thousand|and)(?:[\s-]+(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundred|thousand|and(?=\s+\w+ty|\s+(?:one|two|three|four|five|six|seven|eight|nine|ten))))*)"
_HOW_MANY = r"(?:\d{1,2}|an?|another|one|two|three|four|five|six|seven|eight|nine|ten)"
_NTH = r"(?:first|second|third|fourth|fifth|sixth|last|top|bottom|next)"


def _times(m: re.Match, name: str = "n") -> int:
    said = (m[name] or "one").lower()
    return min(10, int(said) if said.isdigit() else restraint._COUNT_WORDS.get(said, 1))


def _top_ones(m: re.Match) -> list[str]:
    """"Archive the top two": the list moves up each time."""
    do = "archive" if m["do"].lower() == "archive" else "delete"
    return ["open the first email", f"{do} this email"] * _times(m)


def _back_to_list(m: re.Match) -> list[str]:
    return ["go back", *([f"play {re.sub(r'(?i)^the ', 'the ', m['w'])} video"] if m["w"] else [])]


def _titled(name: str) -> str:
    """"Doctor khan" as it is written at the top of a letter."""
    short = {"doctor": "Dr", "mister": "Mr", "missus": "Mrs", "professor": "Professor"}
    return " ".join(short.get(w.lower(), w[:1].upper() + w[1:]) for w in name.split())


def _more_than(m: re.Match) -> list[str] | None:
    return [f"{m['sum']} on the calculator"] if restraint.sum_of(m["sum"]) else None


# What a request only makes sense with, on the screen or in the title.
_TAKES = (
    (re.compile(r"\b(?:cart|quantity|checkout|add it to my list)\b"), re.compile(r"\b(?:cart|basket|trolley|bag)\b", re.I)),
    (re.compile(r"\b(?:youtube home page|pause the video|next video|captions|thumbs down|unlike)\b"), re.compile(r"\b(?:youtube|vimeo|netflix|video)\b", re.I)),
    (re.compile(r"^(?:minus|divided by) \d"), re.compile(r"\bcalculator\b|\bdisplay is\b", re.I)),
    (re.compile(r"\b(?:recipient|this email|first email)\b"), re.compile(r"\b(?:gmail|inbox|e-?mail|outlook|mail)\b", re.I)),
)


def has_what_it_takes(steps: list[str], shown: str) -> bool:
    """"One for me and one for my sister" is about a cart only where there is
    one on the screen."""
    said = " | ".join(steps)
    return all(there.search(shown) for about, there in _TAKES if about.search(said))


def _the_sum(m: re.Match) -> list[str] | None:
    """"Work out 8 times 75 on the calculator and email the answer to Nick"."""
    came = restraint.sum_of(m["sum"])
    return [f"{m['sum']} on the calculator" if m["calc"] else m["sum"], f"send an email to {m['to']} saying {came}"] if came else None


def _tell_both(m: re.Match) -> list[str]:
    first = re.sub(r"(?i)^(?:(?:ooh|oh|ah|aw|um|uh|well)[\s,]+)+", "", m["a"]).rstrip(" ,.;")
    return [f"reply saying {first[:1].upper()}{first[1:]}. {m['b'][:1].upper()}{m['b'][1:]}"]


# "The calculator's hiding behind something, I can't get at it"
HIDDEN = re.compile(
    rf"(?:where(?:'s|\s+is|\s+has)\s+)?(?:the|my)\s+(?P<what>(?!word\b){_PROGRAM})(?:(?:'s|\s+is|\s+has|\s+got|\s+must\s+be|\s+keeps)\s+)?(?:gone\s+and\s+)?(?:hiding|hidden|hid|stuck|gone|lost|got\s+lost|buried|sitting|disappeared|vanished)(?:\s+(?:itself|somewhere|again))*"
    r"(?:\s+(?:behind|under(?:neath)?|beneath|in\s+back\s+of)\s+(?:something|everything|all\s+(?:this|that|these|those|of\s+(?:it|this))|this|that|it|the\s+(?:other\s+)?\w+|my\s+\w+))?(?:\s+(?:else|now|again))?"
    r"(?:\s*[,.;]?\s+(?:and\s+|so\s+)?(?:i\s+(?:can'?t|cannot)\s+(?:get\s+(?:at|to)|see|find|reach)\s+it|(?:can|could)\s+you\s+(?:get|bring|fetch)\s+it(?:\s+(?:back|out|up|for\s+me))*|(?:bring|get)\s+it\s+(?:back|out|up|to\s+the\s+front)))?", re.I
)

_MORE_WAYS = (
    # "Put the piano one on, nice and big so I can see it from the sink"
    (r"(?:put|play|stick|pop|get|have)\s+(?:on\s+)?the\s+(?P<w>\S.*?)\s+(?:one|video|film)(?:\s+on)?\s*,?\s+(?:and\s+)?(?:make\s+it\s+)?(?:nice\s+and\s+(?:big|large)|really\s+big|as\s+big\s+as\s+(?:it\s+goes|you\s+can|possible|it\s+will\s+go)|big|(?:in\s+)?full\s+screen|on\s+the\s+(?:whole|full)\s+screen)" + _WHY, lambda m: [f"play the {m['w']} video", "full screen"]),
    # "Those Key Notes people are usually good, play theirs"
    (r"(?:those|these|the|that)\s+(?P<w>\w+(?:\s\w+)?)\s+(?:people|guys?|lot|folks|lads|man|woman|lady)\b.*?[,.;]\s+(?:(?:so|and|please|can\s+you|just)\s+)*(?:play|put\s+on|watch|open|stick\s+on)\s+(?:theirs|his|hers|(?:their|his|her)\s+(?:one|video)|one\s+of\s+(?:theirs|his|hers))(?:\s+(?:on|please))?", lambda m: [f"play the {m['w']} video"]),
    # "There's music coming from somewhere, make it stop"
    (r"(?:there's|there\s+is|where's|where\s+is|i\s+(?:can\s+)?hear)\s+(?:some\s+|that\s+|this\s+|a\s+|the\s+)?(?:music|sound|noise|song|video|something|talking|someone\s+talking)(?:\s+(?:playing|coming|going|on))*(?:\s+(?:from|in))?(?:\s+(?:somewhere|another\s+(?:tab|window)|one\s+of\s+(?:the|my|these)\s+tabs|the\s+background))?(?:\s+from)?"
     r"\s*[,.;?]\s+(?:(?:and|so|please|can\s+you|could\s+you|just)\s+)*(?:make\s+it\s+stop|stop\s+it|turn\s+it\s+off|shut\s+it\s+(?:up|off)|switch\s+it\s+off|kill\s+it|pause\s+it)", lambda m: ["pause the music"]),
    # "I forgot to put who it's for, it's Adam at example dot com, so put that in and then it can go"
    (rf"(?:.*?\b(?:forgot|forgotten|haven't|didn't|never|not)\b.*?\b(?:who\s+(?:it's|it\s+is|this\s+is|it)\s*(?:for|to|going\s+to|goes\s+to)?|(?:the|an?|his|her|their)\s+address|who\s+to\s+send\s+it\s+to)\b.*?)(?<![\w@.-])(?P<to>{_AT})(?P<rest>.*)", lambda m: [f"change the recipient to {m['to']}", *(["send it"] if re.search(r"(?i)\b(?:(?:it|that)\s+can\s+go|(?<!don't )(?<!not )send\s+it|off\s+it\s+goes|let\s+it\s+go)\b", m["rest"]) else [])]),
    # "There's seven children, so seven of these in the cart, and then let me see the cart"
    (rf"(?:(?:i|we)(?:'ll)?\s+(?:need|want|take|have)\s+|(?:i|we)'d\s+like\s+|put\s+|stick\s+|pop\s+|chuck\s+)?(?P<n>{_HOW_MANY})\s+of\s+(?:these|those|them)\s+(?:in|into)\s+(?:the|my)\s+(?:cart|basket|bag|trolley)(?P<see>\s*,?\s+(?:and\s+)?(?:then\s+)?(?:let\s+me\s+see|show\s+me|go\s+to|open|take\s+me\s+to)\s+(?:the|my)\s+(?:cart|basket|bag|trolley))?", lambda m: [f"put {_times(m)} in the cart", *(["go to the cart"] if m["see"] else [])]),
    # "The handle's come off my old one, so I'm after a saucepan, just a little one"
    (r"(?:i'm|i\s+am|we're|we\s+are)\s+(?:after|on\s+the\s+look\s?out\s+for|in\s+the\s+market\s+for|hunting\s+for|shopping\s+for)\s+(?:(?:an?|some|any)\s+(?:new\s+)?|new\s+)(?P<w>\w[^,.;]*?)(?:\s*[,.;]\s+(?:just|only|nothing|and|but|it|doesn't|don't)\b[^.!?]*)?", lambda m: [f"search for {m['w']}"]),
    # "They've cancelled the swimming, so that can come off, the other two are still right"
    (r"(?:they|we|i|she|he)?(?:'ve|'s|\s+have|\s+has)?\s*(?:just\s+|already\s+)?(?:cancell?ed|called\s+off|finished|done|sorted(?:\s+out)?|bought|got|paid)\s+(?P<w>(?:the\s+)?(?!(?:it|that|this|them|and)\b)[\w'-]+(?:\s[\w'-]+)?)\s*,?\s+so\s+(?:(?:that|it|you|we)\s+can\s+)(?:come\s+off|go|take\s+(?:it|that)\s+off|cross\s+(?:it|that)\s+(?:off|out)|be\s+(?:crossed|taken)\s+off)(?:\s+(?:the|my)\s+list)?"
     r"(?:\s*[,.;]?\s+(?:and\s+|but\s+)?(?:(?:leave|keep)\s+)?(?:the\s+)?(?:others?|rest|other\s+(?:ones?|two|three|four))\b[^.!?]*)?", lambda m: [f"take {m['w']} off the list"]),
    # "That's not really a song, it's my gran telling a story, so give it a better name, story time"
    (r"(?:that's|it's|this\s+is|that\s+is|it\s+is)\s+not\s+(?:really\s+|actually\s+)?an?\s+(?P<w>\w+)\b.*?[,.;]\s+(?:(?:so|and|please|can\s+you|could\s+you)\s+)*(?:give\s+it\s+a\s+(?:better|new|proper|different|good)\s+name|rename\s+it|call\s+it\s+something\s+(?:better|else))\s*[,:;]?\s+(?:(?:to|like|say|call\s+it|something\s+like)\s+)?(?P<n>\S.*)", lambda m: [f"rename the {m['w']} to {m['n']}"]),
    # "Start an answer to Dana saying thanks for asking us, but don't send it, my husband has to see it first"
    (r"(?:start|begin|write|draft|get|do|make)\s+(?:me\s+)?(?:an?|the|my)\s+(?:answer|reply|response)\s+to\s+(?P<who>(?!(?:it|this|that|her|him|them|the)\b)[A-Za-z][\w'-]*)\s+(?:saying|that\s+says|to\s+say)\s+(?P<b>\S.*?)\s*,?\s+(?:but|and)\s+(?:don'?t|do\s+not)\s+send\s+it(?:\s+(?:off|yet|now))*(?:\s*[,.;]\s+.*)?", lambda m: [f"reply to {m['who'][:1].upper() + m['who'][1:]} saying {m['b']}, don't send it"]),
    # "Copy this and look it up on Google"
    (r"copy\s+(?P<w>this|that|it|(?:all\s+(?:of\s+)?(?:this|it)|everything|the\s+(?:whole\s+)?(?:text|note)))\s*,?\s+and\s+(?:then\s+)?(?:look\s+(?:it|that)\s+up|search\s+(?:for\s+)?(?:it|that)|google\s+(?:it|that)|(?:put|paste|stick)\s+(?:it|that)\s+in(?:to)?\s+google)(?:\s+(?:on|in)\s+(?:google|the\s+(?:internet|web)))?", lambda m: ["copy this" if m["w"].lower() in ("this", "that", "it") else "copy all", "search google for what i copied"]),
    # "Work out 8 times 75 on the calculator and email the answer to Nick at example dot com"
    (rf"(?:work\s+out|calculate|do|figure\s+out|add\s+up|what(?:'s|\s+is))\s+(?P<sum>\S.*?)(?P<calc>\s+(?:on|in|with)\s+the\s+calculator)?\s*,?\s+and\s+(?:then\s+)?(?:e-?mail|send|mail)\s+(?:(?:the\s+)?(?:answer|result|total)|it)\s+to\s+(?P<to>{_AT})", _the_sum),
    # "Ooh yes, I'd love to, tell her that, oh and tell her I don't eat fish"
    (r"(?P<a>\S+\s\S.*?)\s*,?\s+tell\s+(?:her|him|them)\s+that\s*[,.;]?\s+(?:oh\s*,?\s+)?(?:and\s+)?(?:also\s+)?(?:tell\s+(?:her|him|them)\s+)?(?:that\s+)?(?P<b>(?:i|i'm|i'll|i've|i'd|we|we're|we'll|my|our|it's|the)\s+\S.*)", _tell_both),
    (HIDDEN.pattern, lambda m: [f"open {m['what']}"]),
    # "Hold it there a moment, I've got to let the dog out"
    (r"(?:just\s+)?(?:hold|stop|pause|freeze)\s+(?:it|that|this|the\s+video)\s+(?:right\s+)?there(?:\s+(?:for\s+)?(?:a|one|two)\s+(?:\w+\s+)?(?:moments?|minutes?|seconds?|secs?|ticks?|bit|mo))?(?:\s+please)?" + _WHY, lambda m: ["pause the video"]),
    # "Skip this one and the one after it as well"
    (r"skip\s+(?:this|that)(?:\s+(?:one|video))?\s+and\s+the\s+(?:one\s+after(?:\s+(?:it|that|this))?|next(?:\s+(?:one|video))?)(?:\s+(?:as\s+well|too|also|please))*", lambda m: ["next video", "next video"]),
    # "Not this one, go back to the list I had and put the chess on"
    (r"(?:not\s+(?:this|that)\s+one\s*[,.;]?\s+)?(?:(?:go|take\s+me)\s+)?back\s+to\s+the\s+(?:list|results|page|videos|ones?)\s+(?:i|we)\s+(?:just\s+)?(?:had|was|were|came\s+from)(?:\s+(?:on|in|at|before|just\s+now))*(?:\s*,?\s+and\s+(?:then\s+)?(?:put|play|open|stick|click|watch)\s+(?:on\s+)?(?P<w>the\s+\S.*?)(?:\s+(?:one|video))?(?:\s+on)?)?", _back_to_list),
    # "I've given him the thumbs down by mistake, take it off again would you"
    (r"(?:.*?[,.;]\s+)?(?:(?:i|he|she|we|they)(?:'ve|'s|\s+have|\s+has)?\s+)?(?:just\s+|accidentally\s+)*(?:given|gave|put|pressed|hit|clicked|got)\s+(?:(?:him|her|it|this|them|that|the)\s+)*(?:a\s+|the\s+)?(?P<w>thumbs?\s+(?:down|up)|dislike|like)(?:\s+button)?(?:\s+(?:by\s+(?:mistake|accident)|accidentally|on\s+(?:it|this)))*"
     r"\s*[,.;]?\s+(?:(?:and|so|can\s+you|could\s+you|please|now)\s+)*(?:(?:take|get|turn|remove|put)\s+(?:it|that)(?:\s+(?:off|back|away))?|undo\s+(?:it|that))(?:\s+again)?(?:\s+(?:would|could|can|will)\s+you|\s+please)*", lambda m: ["take the thumbs down off" if re.search(r"down|dis", m["w"], re.I) else "unlike"]),
    (r"(?:take|remove|undo|get\s+rid\s+of)\s+(?:the|my|that)\s+(?:thumbs?\s+down|dislike)(?:\s+(?:off|away|again))*", lambda m: ["take the thumbs down off"]),
    # "Go to the chess people's channel and sign me up to it"
    (r"(?P<a>(?:go|take\s+me|get\s+me)\s+to\s+.*?\bchannel)\s*,?\s+and\s+(?:then\s+)?(?:sign\s+me\s+up|follow\s+(?:it|them)|subscribe)(?:\s+to\s+(?:it|them|that))?(?:\s+please)?", lambda m: [m["a"], "subscribe"]),
    # "Have any of the people I follow put anything new up, have a look"
    (r"(?:(?:show\s+me|see|check|look\s+at)\s+)?(?:(?:have|has|did|do|is|are|what(?:'s|\s+have|\s+has)?|if|whether|anything|any\s?thing|any|the)\b.*?)\b(?:people|channels?|ones|anyone|anybody|youtubers)\s+(?:(?:that|who)\s+)?(?:i|we)(?:'m|\s+am)?\s+(?:follow|subscribed?\s+to|sub\s+to)\b.*", lambda m: ["go to my subscriptions"]),
    # "Did that message to the school ever go, look in the place where the sent ones are"
    (r"(?:.*?[,.?;]\s+)?(?:(?:can|could)\s+you\s+|please\s+)?(?:look|check|have\s+a\s+look|go|see)\s+(?:in|at|to|through)\s+(?:the\s+|my\s+)?(?:(?:place|folder|bit|box|part)\s+)?(?:where\s+)?(?:the\s+|my\s+)?sent(?:\s+(?:ones|items|e-?mails?|messages|mail|folder|box|stuff|things))?(?:\s+(?:are|go|end\s+up))?", lambda m: ["go to sent"]),
    (r"(?:go\s+(?:in)?to|open(?:\s+up)?|show\s+me|take\s+me\s+to|check|see|look\s+(?:in|at))\s+(?:the|my)\s+(?P<w>sent|drafts?|spam|junk|starred|snoozed|scheduled)\s+(?:folder|box|items|e-?mails?|mail|messages|list)(?:\s+please)?", lambda m: [f"go to {({'junk': 'spam', 'draft': 'drafts'}).get(m['w'].lower(), m['w'].lower())}"]),
    # "You can archive the top two, I've sorted those out"
    (rf"(?:(?:you|we)\s+can\s+)?(?P<do>archive|delete|trash|bin|get\s+rid\s+of|remove)\s+the\s+(?:top|first)\s+(?P<n>two|three|four|five|[2-5])(?:\s+(?:e-?mails?|messages?|ones?))?(?:\s+(?:now|please))*" + _WHY, _top_ones),
    # "The bank one wants archiving, leave the others alone"
    (r"the\s+(?P<w>\S+(?:\s\S+){0,2}?)\s+(?:one|e-?mail|message)\s+(?:wants|needs|can\s+do\s+with)\s+(?P<do>archiv|delet|binn|trash|throw)ing(?:\s+(?:out|away))?" + _THE_OTHERS, lambda m: [f"{'archive' if m['do'].lower() == 'archiv' else 'delete'} the email from the {m['w']}"]),
    # "Tell X ... " in a mail that goes to the wrong one
    (rf"(?:(?:that|this|it)(?:'s|\s+is)\s+(?:going|addressed|written)\s+to\s+the\s+wrong\s+(?:person|address|one|lady|man)\s*[,.;]?\s+)?(?:(?:so|please|can\s+you)\s+)*(?:make\s+it\s+out|address\s+it|change\s+(?:it|the\s+address|the\s+to(?:\s+(?:box|field))?|who\s+it(?:'s|\s+is)\s+(?:to|for|going\s+to)))\s+to\s+(?P<to>{_AT})"
     r"(?:\s*[,.;]?\s+(?:and|but)\s+(?:leave|keep)\s+(?:what\s+i(?:'ve|\s+have)\s+(?:written|got|put|typed|said)|the\s+(?:rest|words|text|message))(?:\s+(?:alone|there|as\s+it\s+is))?)?" + _WHY, lambda m: [f"change the recipient to {m['to']}"]),
    # "Send Kath at example dot com a message saying ..."
    (rf"(?:send|write|drop|shoot|ping)\s+(?P<to>{_AT})\s+an?\s+(?:(?:quick|short|little|new)\s+)*(?:e-?mail|message|note|line)\s+(?:saying|that\s+says|to\s+say|telling\s+(?:him|her|them))\s+(?:that\s+)?(?P<body>\S.*)", lambda m: [f"send an email to {m['to']} saying {m['body']}"]),
    # "Pop a P.S. on the end, the cake's in the blue tin, and then send it off"
    (r"(?:pop|add|put|stick|write|type|bung)\s+(?:on\s+|in\s+)?(?:an?\s+)?p\.?\s*s\.?(?:\s+(?:on|at|to)\s+(?:the\s+)?(?:very\s+)?(?:end|bottom)|\s+(?:on|to)\s+(?:it|this)|\s+there)?\s*[,:.]?\s+(?:saying\s+|that\s+says\s+|that\s+)?(?P<t>\S.*?)(?:\s+(?:at|on|to)\s+the\s+(?:very\s+)?(?:end|bottom)(?:\s+of\s+(?:it|this|that|(?:my|the|this)\s+(?:letter|e-?mail|note|message|page)))?)?(?P<send>\s*,?\s+and\s+(?:then\s+)?send\s+it(?:\s+(?:off|away))?)?", lambda m: [f"on the next line write P.S. {m['t']}", *(["send it"] if m["send"] else [])]),
    # "Knock two off that and put what's left in the basket"
    (rf"(?P<a>(?:take|knock)\s+{_HOW_MANY}\s+off)(?:\s+(?:that|it|this|the\s+quantity))?\s*,?\s+(?:and\s+)?(?:then\s+)?(?:put|pop|stick|add|chuck|bung)\s+(?:what(?:'s|\s+is)\s+left|the\s+rest|the\s+others|it|them|those)\s+(?:in|into|to)\s+(?:the|my)\s+(?:shopping\s+)?(?:cart|basket|bag|trolley)", lambda m: [f"{m['a']} the quantity", "add it to the cart"]),
    # "There's only one in there and I need three"
    (rf"there(?:'s|\s+is|\s+are)\s+only\s+{_HOW_MANY}\s+in\s+(?:there|the\s+\w+)\s*,?\s+(?:and|but)\s+(?:i|we)\s+(?:need|want|wanted|asked\s+for)\s+(?P<n>{_HOW_MANY})(?:\s*[,.;]\s+.*)?", lambda m: [f"set the quantity to {_times(m)}"]),
    # "One for me and one for my sister, then straight to the till"
    (rf"(?P<a>{_HOW_MANY})\s+for\s+(?:me|us|(?:my|the|our)\s+\w+|[A-Z]\w+)\s*,?\s+and\s+(?P<b>{_HOW_MANY})\s+for\s+(?:me|us|(?:my|the|our)\s+\w+|[A-Z]\w+)(?:\s+please)?(?P<till>\s*,?\s+(?:and\s+)?(?:then\s+)?(?:(?:go|take\s+me)\s+)?(?:(?:straight|right|off|on)\s+)*to\s+the\s+(?:till|check\s?out))?", lambda m: [f"put {_times(m, 'a') + _times(m, 'b')} in the cart", *(["go to the checkout"] if m["till"] else [])]),
    (r"(?:(?:right|ok|okay|now|and|then)[\s,]+)*(?:(?:take|get|bring|send)\s+me\s+|go\s+|let's\s+go\s+)?(?:(?:straight|right|up|on|over|off|along|back|through)\s+)*to\s+the\s+(?:tills?|check\s?out)(?:\s+(?:please|now|then))*", lambda m: ["go to the checkout"]),
    # "Open the bottom one in another tab so I don't lose this list"
    (rf"open\s+(?:up\s+)?the\s+(?P<n>{_NTH})\s+(?:one|link|result|article|page)\s+in\s+(?:another|a\s+new|a\s+different|a\s+separate|its\s+own)\s+(?:tab|page)" + _WHY, lambda m: [f"open the { {'top': 'first', 'bottom': 'last'}.get(m['n'].lower(), m['n'].lower())} result in a new tab"]),
    # "Keep going down a bit, I've read this"
    (r"(?:keep|carry\s+on)\s+(?:going|scrolling|moving)\s+(?P<d>down|up)\s+a\s+(?:little\s+)?bit(?:\s+(?:please|(?:on\s+)?the\s+page))*" + _WHY, lambda m: [f"scroll {m['d'].lower()}"]),
    # "Go right down to the end of it"
    (r"(?:go|take\s+me|get|scroll|move)\s+(?:(?:right|all\s+the\s+way|straight|way)\s+)*(?:down|up|back\s+up)\s+to\s+the\s+(?:very\s+)?(?P<e>end|bottom|start|top|beginning)(?:\s+of\s+(?:it|this|that|the\s+(?:page|article|list|results)))?(?:\s+(?:please|now))*", lambda m: [f"scroll to the {'bottom' if m['e'].lower() in ('end', 'bottom') else 'top'}"]),
    # "Write this down, close the window and lock the back door before bed"
    (r"(?:write|note|jot|take|get|put)\s+this\s+down\s*[,:;.]?\s+(?:please\s*[,:]?\s+)?(?P<t>\S+\s+\S.*)", lambda m: [f"write {m['t']}"]),
    # "That should be the number two, not too as in too many"
    (r"(?:that|it|this)\s+should\s+(?:be|say|have\s+been)\s+(?:the\s+(?:number|word|letter)\s+)?(?P<a>\w+)(?:\s+as\s+in\s+[^,]+?)?\s*,?\s+(?:and\s+)?not\s+(?:the\s+(?:number|word|letter)\s+)?(?P<b>\w+)\s+as\s+in\s+.*", lambda m: [f"change {m['b']} to {m['a']}"]),
    # "We've got cheese and we've got crisps, cross those two off"
    (r"(?:i|we)(?:'ve|\s+have)\s+(?:already\s+)?got\s+(?:the\s+|some\s+)?(?P<a>[\w' ]+?)\s+and\s+(?:(?:i|we)(?:'ve|\s+have)\s+(?:already\s+)?got\s+)?(?:the\s+|some\s+)?(?P<b>[\w' ]+?)\s*[,.;]?\s+(?:so\s+)?(?:(?:you|we)\s+can\s+|please\s+)?(?:cross|take|tick|strike|knock)\s+(?:those|them|these|both)(?:\s+(?:two|both|of\s+them))*\s+off(?:\s+(?:the|my)\s+list)?", lambda m: [f"take {m['a']} off the list", f"take {m['b']} off the list"]),
    (r"(?:i|we)(?:'ve|\s+have)\s+(?:already\s+)?got\s+(?:the\s+|some\s+)?(?P<a>\w+(?:\s\w+)?)\s*[,.;]?\s+(?:so\s+)?(?:(?:you|we)\s+can\s+|please\s+)?(?:cross|take|tick|strike|knock)\s+(?:it|that|them|those)\s+off(?:\s+(?:the|my)\s+list)?", lambda m: [f"take {m['a']} off the list"]),
    # "Go to just after Monday and type evening"
    (r"(?:(?:go|move|jump|get)\s+(?:to\s+)?|(?:put|move)\s+(?:me|the\s+cursor|it)\s+)(?:(?:just|right|straight|directly)\s+)(?P<w>after|before)\s+(?:the\s+word\s+)?(?P<x>\S+(?:\s\S+){0,3}?)(?:\s*,?\s+and\s+(?:then\s+)?(?P<do>(?:type|write|add|put|say)\s+\S.*))?", lambda m: [f"write {re.sub(r'(?i)^(?:type|write|add|put|say) ', '', m['do'])} {m['w'].lower()} {m['x']}" if m["do"] else f"put the cursor {m['w'].lower()} {m['x']}"]),
    # "Do they ever write anything or is it all films, show me their posts"
    (r"\S.*?[,.?;]\s+(?:(?:and|so|please|just|can\s+you)\s+)*(?:show\s+me|open|go\s+to|take\s+me\s+to|let\s+me\s+see)\s+(?:their|his|her)\s+(?P<w>posts|videos|shorts|playlists)(?:\s+(?:page|tab|please))*", lambda m: [f"show me their {m['w'].lower()}"]),
    # "The maths has been marked so that can go in the bin, keep the other two"
    (r"the\s+(?P<w>[\w'-]+(?:\s[\w'-]+){0,2}?)(?:(?:'s|\s+has|\s+have|\s+is|\s+are|\s+was|\s+were)\s+[^,;.]*?\s*,?\s+so\s+(?:that|it|they|those))?\s+can\s+(?:all\s+)?(?:go|be\s+(?:put|thrown))\s+in(?:to)?\s+the\s+(?:bin|trash|recycle\s+bin|recycling|rubbish)" + _THE_OTHERS, lambda m: [f"delete the {m['w']}"]),
    # "There's a song in my downloads, ..., so can you change its name to first dance"
    (rf"(?:(?:there(?:'s|\s+is)|i(?:'ve|\s+have)\s+got)\s+an?\s+)(?P<w>[\w'-]+(?:\s[\w'-]+)?)\s+in\s+{_IN_FOLDER}\b.*?[,.;]\s+(?:(?:so|and|can\s+you|could\s+you|please|now)\s+)*(?:change\s+(?:its|the)\s+name\s+to|rename\s+it(?:\s+(?:to|as))?|call\s+it)\s+(?P<n>\S.*)", lambda m: [f"open the {m['f']} folder", f"rename the {m['w']} to {m['n']}"]),
    # "The one that's all numbers, call it sports day"
    (r"(?:(?:do\s+you\s+)?see\s+)?(?P<w>(?:the|that)\s+(?:one|file|picture|photo)\s+(?:that's|with|that\s+is|called)\s+[^,;.]+?)\s*[,.;]\s+(?:(?:and|so|can\s+you|please)\s+)*(?:call\s+it|rename\s+it(?:\s+(?:to|as))?|name\s+it|change\s+(?:its|the)\s+name\s+to)\s+(?P<n>\S.*)", lambda m: [f"rename {m['w']} to {m['n']}"]),
    # "Put a copy of the letter in with my homework"
    (r"(?:put|make|stick|pop|drop)\s+a\s+copy\s+of\s+(?P<w>\S.*?)\s+(?:in(?:to)?|on)\s+(?:with\s+)?(?:the\s+|my\s+)?(?P<to>[\w'-]+(?:\s[\w'-]+)?)(?:\s+(?:folder|files|stuff|things))?", lambda m: None if re.match(r"(?:it|here|there|this|that|new|bottom|end)\b", m["to"], re.I) else [f"copy {m['w']} to the {m['to']} folder"]),
    # "I want two new folders in here, one called Mum and one called Dad"
    (r"(?:(?:i|we)\s+(?:want|need|would\s+like)|i'd\s+like|make(?:\s+me)?|create|can\s+(?:i|we|you)\s+(?:have|make)|give\s+me|set\s+up)\s+(?:two|2)\s+(?:new\s+)?folders(?:\s+(?:in\s+)?here)?\s*,?\s+(?:one\s+)?(?:called|named|for)\s+(?P<a>\S.*?)\s*,?\s+and\s+(?:(?:one|another(?:\s+one)?|the\s+other(?:\s+one)?)\s+)?(?:(?:called|named|for)\s+)?(?P<b>\S.*)", lambda m: [f"make a new folder called {m['a']}", f"make a new folder called {m['b']}"]),
    # "That receipt should be in documents with the letter and the budget, can you move it"
    (rf"(?:that|the|this)\s+(?P<w>[\w'-]+(?:\s[\w'-]+){{0,2}}?)\s+(?:should|ought\s+to|needs\s+to|wants\s+to|has\s+to)\s+(?:be|go|live)\s+in(?:to)?\s+{_IN_FOLDER}(?:\s+with\s+[^,;.]+?)?(?:\s*[,.;]?\s+(?:so\s+|and\s+)?(?:(?:can|could|would)\s+you\s+|please\s+)?(?:move|put|stick|pop)\s+it(?:\s+(?:there|in\s+there|over|across))?)?", lambda m: [f"move the {m['w']} to the {m['f']} folder"]),
    # "Is forty eight times six more than three hundred, put it in the calculator and let's see"
    (r"is\s+(?P<sum>\S.*?)\s+(?:more|less|bigger|smaller|over|under|greater)\s+(?:than\s+)?\S.*?\s*[,.?;]?\s+(?:and\s+)?(?:put|do|work|type|pop|try)\s+(?:it|that)\s+(?:in(?:to)?|on|out\s+on)\s+the\s+calculator\b.*", _more_than),
    # "Shut this one and put me on the first tab"
    (rf"(?:shut|close)\s+(?:this|it|this\s+(?:one|tab))\s*,?\s+and\s+(?:then\s+)?(?:(?:put|take|get|bring)\s+me\s+(?:back\s+)?(?:on|to|onto|in)|go\s+(?:back\s+)?to|show\s+me)\s+the\s+(?P<n>{_NTH})\s+tab", lambda m: ["close this tab", f"go to the {m['n']} tab"]),
    # "Why have I got three YouTubes open, keep one and shut the other two"
    (rf"(?:(?:why|how)\s+(?:have|do)\s+(?:i|we)\s+(?:got|have)|(?:i|we)(?:'ve|\s+have)\s+got|there(?:'s|\s+are))\s+{_HOW_MANY}\s+(?P<w>[\w-]+?)s?(?:\s+(?:tabs|pages|windows))?(?:\s+open)?\s*[,.?;]?\s+(?:just\s+)?(?:keep|leave)\s+(?:just\s+)?one(?:\s+(?:of\s+them|open))?\s*,?\s+(?:and\s+)?(?:shut|close|get\s+rid\s+of)\s+the\s+(?:other\s+\w+|others?|rest)", lambda m: [f"close the extra {m['w']} tabs"]),
    # "See what's in that second tab and then come straight back here"
    (rf"(?:see|look\s+at|check|show\s+me|look\s+and\s+see)\s+what(?:'s|\s+is)\s+(?:in|on)\s+(?:that|the|my)\s+(?P<n>{_NTH})\s+tab(?P<b>\s*,?\s+(?:and\s+)?(?:then\s+)?(?:come|go|bring\s+me|get)\s+(?:straight\s+|right\s+)?back(?:\s+(?:here|to\s+(?:this|here)(?:\s+(?:one|tab|page))?))?)?", lambda m: [f"go to the {m['n']} tab", *(["come back here"] if m["b"] else [])]),
    # "That's massive, bring it down two notches"
    (rf"(?:that|this|it|everything)(?:'s|\s+is|\s+looks)\s+(?:(?:all|just|way|far|much|a\s+bit|really|so)\s+)*(?:too\s+)?(?P<big>massive|huge|enormous|giant|gigantic|big|large|tiny|small|minute|teeny)\s*[,.;]?\s+(?:(?:so|and|can\s+you|please)\s+)*(?:bring|take|put|turn|make)\s+(?:it|that|this)\s+(?P<way>down|up)\s+(?P<n>{_HOW_MANY})\s+(?:notch(?:es)?|sizes?|steps?|goes|clicks|points?)(?:\s+please)?", lambda m: [f"zoom {'out' if m['way'].lower() == 'down' else 'in'} {_times(m)} times"]),
    # "I only want to see the calculator, put the other two away but don't shut them"
    (r"(?:i\s+)?(?:only|just)\s+(?:want|need)\s+(?:to\s+see\s+)?(?:the\s+)?(?P<w>[\w]+(?:\s\w+)?)(?:\s+(?:showing|open|on\s+(?:the|my)\s+screen))?\s*[,.;]?\s+(?:(?:and|so|please|can\s+you)\s+)*(?:put|move|hide|tuck|get|minimi[sz]e)\s+the\s+(?:other\s+\w+|others?|rest)(?:\s+(?:away|out\s+of\s+the\s+way|down))?(?:\s*,?\s+but\s+(?:don'?t|do\s+not)\s+(?:shut|close|quit)\s+(?:them|any(?:\s+of\s+them)?|it))?", lambda m: [f"minimize everything except {m['w']}"] if _AN_APP.fullmatch(m["w"]) else None),
    # "Shut the folders, I'm finished in there, but I still need the calculator"
    (r"(?:shut|close|put\s+away)\s+(?:all\s+)?(?:the|my|those|these)\s+folders?(?:\s+(?:window|windows|thing))?(?:\s+(?:now|please))*(?:\s*[,.;]\s+i(?:'m|'ve|\s+am|\s+have)\s+(?:finished|done)[^,.;]*)?(?:\s*[,.;]?\s+but\s+(?:i\s+(?:still\s+)?(?:need|want)|keep|leave)\s+[^.!?]*)?", lambda m: ["close the file explorer"]),
    # "Make it louder please, I'm a bit deaf"
    (r"(?P<a>(?:(?:turn|put)\s+(?:it|that|this|the\s+(?:sound|volume))\s+(?:up|down)|make\s+(?:it|that|this)\s+(?:an?\s+\w+\s+)?(?:louder|quieter|softer))(?:\s+an?\s+(?:little\s+)?(?:bit|touch|tad|notch|smidge|little|lot))?)(?:\s+(?:please|for\s+me|now))*" + _WHY, lambda m: [m["a"]]),
    # "Put some music on", "play a bit of jazz"
    (r"(?:(?:can|could)\s+(?:you|we)\s+|let's\s+)?(?:put|play|stick|pop|throw|whack|get|have|listen\s+to)\s+(?:on\s+)?(?:me\s+|us\s+)?(?:some|a\s+(?:bit|little)(?:\s+bit)?(?:\s+of)?)\s+(?!(?:more|of|it|that|this|them|water|text|words?|space|time|money|help)\b)(?P<w>(?:(?:nice|good|quiet|relaxing|happy|soft|loud|old|jewish|classical|\w+)\s+){0,3}(?:music|jazz|rock|pop|songs?|tunes?|piano|classical|opera|blues|reggae|country|klezmer|beats|lullab(?:y|ies)))(?:\s+on)?(?:\s+(?:please|for\s+(?:me|us|the\s+(?:kids|baby|children))|in\s+the\s+background|now))*", lambda m: [f"search youtube for {m['w']}", "play the first video"]),
    # "What did they say just then, go back a bit"
    (r"(?:(?:sorry\s*,?\s+)?what\s+(?:did|was|were)\s+(?:that|(?:he|she|they|it)(?:\s+(?:just\s+)?(?:say|saying|said))?)(?:\s+(?:just\s+(?:then|now)|there|about|again))*|(?:i\s+)?(?:missed|didn'?t\s+(?:hear|catch|get))\s+(?:that|it|what\s+(?:he|she|they)\s+said))(?:\s+(?:bit|part|last\s+bit))?\s*[,.?;]?\s+(?:(?:so|and|can\s+you|please|just)\s+)*(?:go|skip|jump|wind|take\s+it|rewind)\s+(?:it\s+)?back(?:\s+(?:a\s+(?:(?:little|tiny|wee)\s+)?(?:bit|little|second|sec|moment|touch)))?(?:\s+(?:please|for\s+me))*", lambda m: ["go back a bit"]),
    # "No, send it to Ben at example dot com instead"
    (rf"(?:(?:no|actually|wait|oh|sorry)[\s,]+)*(?:send|address|make)\s+(?:it|this|that)\s+(?:out\s+)?to\s+(?P<to>{_AT})\s+instead(?:\s+please)?", lambda m: [f"change the recipient to {m['to']}"]),
    (r"(?:(?:i'll|i|let's|let\s+me|we'll|can\s+(?:i|we)|please|right|ok|okay|now)[\s,]+)*check\s?-?\s?out(?:\s+(?:now|please|then|with\s+(?:this|that|these|those|it|them)))*", lambda m: ["go to the checkout"]),
    (r"(?:save|keep)\s+(?:this|the|that)\s+(?:e-?mail|message|mail)\s+for\s+(?:later|another\s+(?:day|time)|tomorrow)(?:\s+please)?" + _WHY, lambda m: ["star this email"]),
    (r"(?:close|shut|leave|exit|get\s+(?:me\s+)?out\s+of|come\s+out\s+of)\s+(?:this|the|that)\s+(?:video|clip|film)(?:\s+(?:now|please))*" + _WHY, lambda m: ["go to the youtube home page"]),
    # "Make hello there bold"
    (r"(?:make|put|turn|set)\s+(?:the\s+words?\s+)?(?P<w>(?!(?:it|this|that|these|those|them|everything|all|the\s+(?:selection|text|title|heading|whole|first|second|third|last|top|bottom|row|column)|row|column)\b)\S+(?:\s\S+){0,4}?)\s+(?:in\s+|into\s+)?(?P<h>bold|italics?|underlined?)(?:\s+please)?", lambda m: [f"{'bold' if m['h'].lower() == 'bold' else 'underline' if m['h'].lower().startswith('under') else 'italicize'} the words {m['w']}"]),
    # "Say yes to her", "put it back to unread", "find that video about the clock"
    (r"(?:say|tell)\s+(?P<w>yes(?:\s+please)?|no(?:\s+thanks?|\s+thank\s+you)?|thanks?|thank\s+you|ok(?:ay)?|sure)\s+to\s+(?P<who>her|him|them|it|this|that|this\s+one|[A-Z][\w'-]+)(?:\s+(?:please|for\s+me))*", lambda m: [f"reply{'' if m['who'].lower() in ('it', 'this', 'that', 'this one', 'her', 'him', 'them') else ' to ' + m['who']} saying {m['w']}"]),
    (r"(?:put|set|turn|make|leave|keep)\s+(?:it|this|that|(?:this|that|the)\s+(?:e-?mail|message|one))\s+(?:back\s+)?(?:to|as)\s+(?:being\s+)?un\s?read(?:\s+(?:again|please|so\s+[^.!?]*))*", lambda m: ["mark it as unread"]),
    (r"(?:find|get)\s+(?:me\s+)?(?:that|the)\s+(?P<k>video|clip|film)\s+(?P<h>about|with|on|of)\s+(?P<w>\S.*?)(?:\s+(?:again|please|for\s+me))*", lambda m: [f"play the {m['k']} {m['h']} {m['w']}"]),
    # "He's a doctor not a mister, so dear Doctor Khan please"
    (r"(?P<why>.*?[,.;]\s+(?:so\s+)?)?(?:(?P<do>put|make|write|say)\s+(?:it\s+)?)?(?P<g>dear|hello|hi)\s+(?P<n>(?:doctor|dr|mister|mr|missus|mrs|miss|ms|professor|rabbi|sir|madam)\b(?:\s+[\w'-]+){0,2}?)(?P<end>(?:\s+(?:please|instead|then|at\s+the\s+(?:top|start)))*)", lambda m: [f"change the greeting to {m['g'].capitalize()} {_titled(m['n'])}"] if m["end"] or m["why"] and re.search(r"(?i)\bnot an?\b|\bso\b|\bwrong\b", m["why"]) else None),
    # "Take thirty off that and then share it between three"
    (rf"(?:(?:right|ok|okay|now|so|and|then)[\s,]+)*(?P<way>take|knock)\s+(?P<a>{_SUM_N})\s+(?:off|away\s+from|from)\s+(?:that|it|this)\s*,?\s+(?:and\s+)?(?:then\s+)?(?:share|split|divide)\s+(?:it|that|what(?:'s|\s+is)\s+left|the\s+rest)\s+(?:between|among|by|into)\s+(?P<b>{_SUM_N})(?:\s+(?:of\s+us|people|ways|kids|children|parts))?", lambda m: [f"minus {restraint._digits(m['a']).strip()}", f"divided by {restraint._digits(m['b']).strip()}"]),
    (rf"(?:(?:right|ok|okay|now|so|and|then)[\s,]+)*(?:share|split)\s+(?:it|that|this)\s+(?:between|among)\s+(?:the\s+)?(?P<b>{_SUM_N})(?:\s+(?:of\s+us|people|ways|kids|children|parts))?", lambda m: [f"divided by {restraint._digits(m['b']).strip()}"]),
    # "Put six in the basket and show me what that comes to"
    (rf"(?P<a>(?:put|pop|stick|add|chuck|bung)\s+(?:{_HOW_MANY}|it|this|that|them)(?:\s+(?:of\s+(?:them|these|those)))?\s+(?:in|into|to)\s+(?:the|my)\s+(?:cart|basket|bag|trolley))\s*,?\s+and\s+(?:then\s+)?(?:show|tell|let)\s+me\s+(?:see\s+|know\s+)?(?:what|how\s+much)\s+(?:that|it|they|the\s+lot)(?:'s|'ll|\s+will|\s+all)*\s+(?:come(?:s)?\s+to|cost(?:s)?|add(?:s)?\s+up\s+to|total(?:s)?|is|are)(?:\s+(?:altogether|in\s+total|all\s+together))?", lambda m: [m["a"], "go to the cart"]),
    # "My purse is upstairs, so just put it on the list thing for now"
    (r"(?:put|pop|stick|add|save|chuck)\s+(?:it|this|that|this\s+one)\s+(?:on|to|onto|in)\s+(?:the|my|that)\s+(?:list\s+(?:thing|bit)|wish\s?list|wants?\s+list|shopping\s+list|list)(?:\s+(?:for\s+(?:now|later)|instead|please))*", lambda m: ["add it to my list"]),
    # "Start an answer saying I'd love to, but leave it sitting there, ..."
    (r"(?:start|begin|write|draft|get|do)\s+(?:me\s+)?(?:an?|the|my)\s+(?:answer|reply)(?:\s+(?:to\s+(?:it|this|that|her|him|them)|ready|going|started))?\s+(?:saying|that\s+says|to\s+say)\s+(?P<b>\S.*?)\s*,?\s+(?:but|and)\s+(?:then\s+)?(?:(?:just\s+)?(?:leave|keep)\s+it\s+(?:sitting\s+|just\s+|open\s+|up\s+)*(?:there|here|open|for\s+(?:now|me)|as\s+(?:it\s+is|a\s+draft))|(?:don'?t|do\s+not)\s+send\s+it(?:\s+(?:off|yet))*)(?:\s*[,.;]?\s+.*)?", lambda m: [f"reply saying {m['b']}, don't send it"]),
    # "Let Yosef know the pictures came through"
    (r"let\s+(?P<who>(?!(?:me|us|it|them|him|her|this|that|the|my)\b)[A-Za-z][\w'-]*)\s+know\s+(?:that\s+)?(?P<b>(?!.*(?:@|\bat\s+\S+\s+dot\s))\S.*)", lambda m: [f"tell {m['who'][:1].upper() + m['who'][1:]} {m['b']}"]),
    # "Put the words on"
    (r"(?:put|get|have|turn|switch|show(?:\s+me)?)\s+(?:the|some)\s+(?:words|writing)(?:\s+(?:back\s+)?(?:on|up)|\s+(?:at|along|on)\s+the\s+bottom)(?:\s+(?:again|please|for\s+me))*" + _WHY, lambda m: ["turn on the captions"]),
    (r"(?P<a>(?:keep|leave)\s+(?:it|this|that)\s+(?:on|in)\s+(?:the\s+)?(?:full\s?screen|big\s+screen)\s*,?\s+(?:but|and)\s+)(?:lose|drop|ditch|kill|get\s+rid\s+of|take\s+off|turn\s+off|hide)\s+the\s+(?:subtitles?|captions?|words|writing)", lambda m: ["turn off the captions"]),
)

_KNOWN = tuple((re.compile(way, re.I), to) for way, to in (*_MORE_WAYS, *_WAYS))


# After a comma it has to be one: "new line, thank you for the jumper" is to be written.
_REMARK = re.compile(r"\b(?:is|are|was|were|has|have|had|can|can'?t|got|need|want|keeps?|yes|no|yeah|yep|ok|okay|please|right|well|oh|sorry|\w+(?:'s|'m|'re|'ve|n't))\b", re.I)
_NEXT_CLAUSE = re.compile(r"[.!?]\s+|\s*[,;]\s+(?:and\s+)?so\s+|\s*[,;]\s+")


_SECRET = re.compile(r"\s*,?\s+(?:and|but)\s+(?:please\s+)?(?:whatever\s+you\s+do\s+)?(?:don'?t|do\s+not|never)\s+(?:mention|say|tell\s+(?:him|her|them)|let\s+on|let\s+(?:him|her|them)\s+know|bring\s+up)\b[^.!?]*$", re.I)
# "... and tell him about it": what to tell him was said before that.
_NO_MESSAGE = re.compile(r"\bsaying\s+(?:(?:all\s+)?about\b.*|(?:it|this|that|so|the\s+same|what\s+(?:i|we)\b.*|why\b.*|how\s+(?:i|we)\b.*))$", re.I)


# "Add two hundred and fifty, a hundred and seventy five and seventy five"
_ADDED_UP = re.compile(r"(?P<calc>(?:(?:use|get|on|with|open)\s+)?(?:(?:the|my|a)\s+)?calculator(?:\s+please)?\s*[,:.;]?\s+(?:and\s+|to\s+)?)?(?:(?:add(?:\s+(?:up|together))?|total(?:\s+up)?|sum(?:\s+up)?|(?:what(?:'s|\s+is)|how\s+much\s+is))\s+(?P<n>.+?)(?:\s+(?:together|up|added\s+(?:up|together)|altogether|all\s+together))?|(?P<n2>.+?)\s+(?:added\s+(?:up|together)))", re.I)


def _added_up(said: str) -> str:
    """Only numbers, three or more, or two with "and": "250 plus 175 plus 75"."""
    pieces = [p for p in re.split(r"\s*,\s*(?:and\s+)?", restraint.bare(said)) if p]
    numbers = [n for p in pieces for n in re.split(r"\s+and\s+", restraint._digits(p).strip())]
    if len(pieces) < 2 and len(numbers) < 3 or not all(re.fullmatch(r"\d+(?:\.\d+)?", n) for n in numbers) or len(numbers) > 12:
        return ""
    return " plus ".join(numbers)


# "I missed that, go back ten seconds", "sorry what did he say, rewind a bit"
_MISSED = re.compile(
    r"(?:(?:oh|oops|sorry|wait|hang\s+on)[\s,]+)*(?:(?:i\s+)?(?:missed|didn'?t\s+(?:hear|catch|get))\s+(?:that|it|what\s+(?:he|she|they)\s+said)(?:\s+(?:bit|part))?|what\s+did\s+(?:he|she|they)\s+(?:just\s+)?say)\s*[,.?;]?\s+(?:(?:so|and|can\s+you|please|just)\s+)*(?=(?:go|skip|jump|rewind|wind)\b)", re.I
)
# "Make it louder please it's too quiet": why they want it, with no comma before
_NO_COMMA = re.compile(r"\s+(?:please\s+)?(?:it's|it\s+is|this\s+is|they're|i\s+can(?:'?t|not)|i\s+can\s+(?:hardly|barely)|my\s+eyes)\s+(?:(?:way\s+|far\s+|a\s+(?:bit|little)\s+)?(?:too|so|very|really)\s+\w+|hard\s+to\s+\w+|(?:hear|see|read)\b|hurt\w*).*", re.I)
_HAS_WORDS = re.compile(r"\b(?:write|type|say|saying|says|e-?mail|mail|message|reply|tell|send|search|add|put\s+(?:the\s+)?words?|dictate|that\s+says|comment|subject|note|remind|answer)\b", re.I)


_DO_LATER = re.compile(r"\s(?:press|click|hit|open|close|turn|play|make|zoom|scroll|pause|stop)\s+(?:the|it|this|that|on|in|down|up|my)\b", re.I)


def plainer(said: str) -> list[str] | None:
    if (m := _MISSED.match(said)) and len(said[m.end() :].split()) > 1:
        return plainer(said[m.end() :]) or [said[m.end() :]]
    if (why := _NO_COMMA.search(said)) and len(said[: why.start()].split()) > 1 and _HAS_WORDS.search(said) is None and restraint._ACTS.match(restraint.bare(said)) and _DO_LATER.search(said[why.start() :]) is None and re.match(r"(?i)(?:text|call|name|rename|title|i|what|why|who|is|are)\b", said) is None:
        short = said[: why.start()]
        return plainer(short) or [short]
    said = re.sub(r"(?i)^\s*(?:(?:please|so|ok|okay|hi|hey)[\s,]+)*(?:(?:would|will|are|might)\s+you\s+)?(?:be\s+)?able\s+to\s+", "", said).strip().rstrip(" .!?")
    if (secret := _SECRET.search(said)) and re.search(r"\b(?:e-?mail|write|message|reply|tell|send|let\s+[\w'-]+\s+know)\b", said[: secret.start()], re.I):
        said = said[: secret.start()]  # "... and don't let on that I forgot"
    if m := _ADDED_UP.fullmatch(said):
        if sum_ := _added_up(m["n"] or m["n2"]):
            return [*(["open the calculator"] if m["calc"] else []), sum_]
    said = re.sub(r"(?i)^only\s+(?=(?:delete|archive|open|play|click|press|close|print|copy|send|move|rename|select|tick|mark|star|save|bin)\b)", "", said)
    said = re.sub(r"(?i)^(?:(?:right|ok|okay|well|now|so|anyway|alright|yeah|yes|yep|oh|please)[\s,]+)+(?=(?:go|take|get|bring|head|move|see|check|open|show|hide|minimi|put|sort|where|how|print)\b)", "", said)
    if steps := _known(said):
        return steps
    # "My son's choosing this himself, so just put ... in the Google box": what
    # comes before is a remark when nothing is asked for in it.
    for cut in _NEXT_CLAUSE.finditer(said):
        before, rest = said[: cut.start()], restraint.bare(said[cut.end() :])
        if cut[0].strip() == "," and _REMARK.search(before) is None:
            continue
        if any(restraint._ACTS.match(restraint.bare(c)) for c in re.split(r"[.!?,;]\s+(?:(?:so|and|then)\s+)*", before)):
            break
        if re.fullmatch(r"(?i)(?:the\s+|my\s+)?[\w-]+(?:\s[\w-]+)?\s+(?:on|off)", before.strip()):
            break  # "wifi on, bluetooth off": two things
        if len(rest.split()) > 2 and (steps := _known(rest)):
            return steps
    # "..., please? She's got enough to do.": so is what comes after.
    for cut in re.finditer(r"\s*,?\s*(?:please)?[.!?]\s+", said):
        after = said[cut.end() :]
        if not re.search(r"\b(?:not|don'?t|never|but|instead|actually|except|only|also|then|want|need|would|should|can you|could you|please)\b", after, re.I) and not any(
            restraint._ACTS.match(restraint.bare(c)) for c in re.split(r"[.!?,;]\s+(?:(?:so|and|then)\s+)*", after)
        ) and (steps := _known(restraint.bare(said[: cut.start()]))):
            return steps
    return None


def _known(said: str) -> list[str] | None:
    for way, to in _KNOWN:
        if (m := way.fullmatch(said)) and (steps := to(m)) and not any(_NO_MESSAGE.search(c) for c in steps):
            return steps
    return None
