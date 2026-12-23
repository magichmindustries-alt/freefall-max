"""Days and times as people say them, and what is asked for then: a timer, a
reminder (`reminder`), an entry in their calendar (`event`). Worked out here,
off this computer's clock, and not left to the model."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from urllib.parse import quote_plus

from .restraint import _CLOCK_HOURS, bare, clock_time

_DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_MONTHS = "january february march april may june july august september october november december".split()
_NTHS = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth "
         "twenty-first twenty-second twenty-third twenty-fourth twenty-fifth twenty-sixth twenty-seventh twenty-eighth twenty-ninth thirtieth thirty-first").split()  # fmt: skip
_COUNTS = {**_CLOCK_HOURS, "a": 1, "an": 1, "fifteen": 15, "twenty": 20, "twenty five": 25, "thirty": 30, "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60, "ninety": 90, "a couple of": 2, "a few": 3}
_COUNT = "|".join(sorted((*_COUNTS, r"\d{1,3}(?:\.\d)?"), key=len, reverse=True))
_UNIT_S = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}
_LENGTH = rf"(?:half\s+an\s+hour|(?:{_COUNT})\s+and\s+a\s+half\s+(?:hours?|minutes?)|(?:{_COUNT})[\s-]+(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)(?:\s+(?:and\s+)?(?:a\s+half|(?:{_COUNT})[\s-]+(?:seconds?|secs?|minutes?|mins?)))?)"
_NTH = "|".join(w.replace("-", r"[\s-]") for w in reversed(_NTHS)) + r"|\d{1,2}(?:st|nd|rd|th)"
_HOUR = r"(?:\d{1,2}|" + "|".join(_CLOCK_HOURS) + ")"
_HALF = r"(?:\s*(?:[ap]\.?\s?m\b\.?|in\s+the\s+(?:morning|afternoon|evening)|at\s+night|o'?clock))*"
_CLOCK = rf"(?:(?:half|(?:a\s+)?quarter|ten|twenty|five|twenty\s+five|\d{{1,2}})(?:\s+minutes?)?\s+(?:past|after|to|till|before)\s+{_HOUR}{_HALF}|{_HOUR}(?::\d\d|\s+(?:thirty|fifteen|forty\s+five))?{_HALF}|(?:twelve\s+)?noon|midday|midnight)"
_PART = r"(?:\s+(?P<part>morning|afternoon|evening|night))?"
_DAY = (
    rf"(?:on\s+|for\s+)?(?:(?P<which>this|next|this\s+coming|coming)\s+)?(?:(?P<name>{'|'.join(_DAYS)})|(?P<rel>today|tonight|tomorrow|(?:the\s+)?day\s+after\s+tomorrow|this\s+(?=morning|afternoon|evening))){_PART}(?:(?:\s*,)?\s+(?:the\s+)?(?P<also>{_NTH})(?!\s+(?:of|grade)))?"
    rf"|(?:on\s+|for\s+)?(?:the\s+)?(?:(?P<m1>{'|'.join(_MONTHS)})\s+(?:the\s+)?(?P<d1>{_NTH}|\d{{1,2}})|(?P<d2>{_NTH})\s+of\s+(?P<m2>{'|'.join(_MONTHS)}))(?:\s*,?\s+(?P<y>20\d\d))?"
    rf"|(?:on\s+|for\s+)the\s+(?P<d3>{_NTH})(?!\s+(?:of|grade|floor|time))"
    rf"|in\s+(?P<n>{_COUNT})\s+(?P<u>days?|weeks?)(?:'?\s+time)?"
)
_DAY = re.compile(rf"(?<!\w)(?:{_DAY})(?!\w)", re.I)
_AT = re.compile(rf"(?<!\w)(?:(?:at|for|by|from|around|about)\s+(?:about\s+|around\s+)?(?P<c>{_CLOCK})(?:\s*(?:to|until|till|-)\s*(?P<e>{_CLOCK}))?|(?P<c2>{_HOUR}(?::\d\d)?\s*[ap]\.?\s?m\b\.?|{_HOUR}:\d\d))(?!\w)", re.I)
_EVENING = re.compile(r"\b(?:dinner|supper|party|movie|concert|show|tonight|evening|night|date|drinks|bedtime)\b", re.I)
_MORNING = re.compile(r"\b(?:breakfast|morning|wake|school|brunch)\b", re.I)


@dataclass
class When:
    day: date | None = None
    at: time | None = None
    end: time | None = None
    part: str = ""


def _number(word: str) -> int:
    word = " ".join(word.lower().replace("-", " ").split())
    if m := re.match(r"\d+", word):
        return int(m[0])
    names = [n.replace("-", " ") for n in _NTHS]
    return names.index(word) + 1 if word in names else int(_COUNTS.get(word, 0))


def seconds(said: str) -> int:
    """"Ten minutes", "an hour and a half", "half an hour" in seconds; 0 when it is none."""
    said = " ".join(said.lower().replace("-", " ").split())
    if re.fullmatch(_LENGTH, said) is None:
        return 0
    if said == "half an hour":
        return 1800
    total, unit = 0.0, 60
    for n, u in re.findall(rf"({_COUNT})\s+(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b", re.sub(rf"({_COUNT}) and a half (hour|minute)s?", r"\1 \2 and a half", said)):
        unit = _UNIT_S[u.rstrip("s")]
        total += (float(n) if n[0].isdigit() else _COUNTS[n]) * unit
    return round(total + (unit / 2 if said.endswith("and a half") or " and a half " in said else 0))


def length_in_words(s: int) -> str:
    parts = [f"{n} {name}{'' if n == 1 else 's'}" for n, name in ((s // 3600, "hour"), (s % 3600 // 60, "minute"), (s % 60, "second")) if n]
    return " and ".join(parts) if len(parts) < 3 else f"{parts[0]}, {parts[1]} and {parts[2]}"


def _date(m: re.Match, today: date) -> date | None:
    g = m.groupdict()
    if name := g["name"]:
        ahead = (_DAYS.index(name.lower()) - today.weekday()) % 7
        if (g["which"] or "").lower() == "next":  # the one of the week after this
            ahead = 7 - today.weekday() + _DAYS.index(name.lower())
        day = today + timedelta(ahead or 7)
        if g["also"] and day.day != _number(g["also"]):  # "Friday the 8th", which is not the coming one
            day = next((d for i in range(60) if (d := today + timedelta(i)).day == _number(g["also"]) and d.weekday() == _DAYS.index(name.lower())), None)
        return day
    if rel := g["rel"]:
        return today + timedelta(2 if "after" in rel.lower() else 1 if rel.lower() == "tomorrow" else 0)
    try:
        if month := g["m1"] or g["m2"]:
            day = date(int(g["y"] or today.year), _MONTHS.index(month.lower()) + 1, _number(g["d1"] or g["d2"]))
            return day if g["y"] or day >= today else day.replace(year=day.year + 1)
        if g["d3"]:
            n = _number(g["d3"])
            for i in range(3):
                month = today.month - 1 + i
                day = date(today.year + month // 12, month % 12 + 1, n)
                if day >= today:
                    return day
        if g["n"]:
            return today + timedelta(_number(g["n"]) * (7 if g["u"].lower().startswith("week") else 1))
    except ValueError:
        return None  # "February 30th"
    return None


def _time(said: str, when: When, about: str, now: datetime) -> time | None:
    at = clock_time(re.sub(r"(?i)\s+o'?clock\b", "", said))
    if at is None:
        return None
    hour, minute, half = at
    if hour > 12 or hour == 0:
        return time(hour % 24, minute)
    half = half or {"morning": "am", "afternoon": "pm", "evening": "pm", "night": "pm"}.get(when.part.lower(), "")
    if not half:
        today = when.day is None or when.day == now.date()
        if today:  # the next time the clock shows it
            half = next((h for h in ("am", "pm") if time(hour % 12 + (12 if h == "pm" else 0), minute) > now.time()), "am")
        elif _EVENING.search(about) and hour < 12:
            half = "pm"
        elif _MORNING.search(about) and 4 < hour < 12:
            half = "am"
        else:
            half = "am" if 7 <= hour < 12 else "pm"
    return time(hour % 12 + (12 if half == "pm" else 0), minute)


def moment(said: str, now: datetime) -> tuple[When, str]:
    """The day and the time in `said`, and `said` without them."""
    when, rest = When(), said
    if m := _DAY.search(rest):
        when.day = _date(m, now.date())
        if when.day is not None:
            when.part = m["part"] or ("night" if "tonight" in m[0].lower() else "")
            rest = f"{rest[: m.start()]} {rest[m.end() :]}"
    if m := _AT.search(rest):
        clock = m["c"] or m["c2"]
        when.at = _time(clock, when, said, now)
        if when.at is not None:
            if m["e"] and (end := clock_time(m["e"])):
                late = end[0] % 12 + (12 if end[2] == "pm" or not end[2] and when.at.hour > end[0] % 12 else 0)
                when.end = time(late, end[1])
            rest = f"{rest[: m.start()]} {rest[m.end() :]}"
            if when.day is None:
                today = datetime.combine(now.date(), when.at) > now
                when.day = now.date() if today else now.date() + timedelta(1)
    return when, " ".join(rest.split()).strip(" ,.-")


def names_a_day(said: str) -> bool:
    return _DAY.search(said) is not None


def apart(said: str) -> tuple[str, str]:
    """"Dinner on Thursday at 7 PM" as "Dinner" and "on Thursday at 7 PM"."""
    m = _DAY.search(said)
    return (said[: m.start()].strip(" ,"), said[m.start() :].strip()) if m else (said, "")


def clock(at: time) -> str:
    return f"{at.hour % 12 or 12}:{at.minute:02} {'AM' if at.hour < 12 else 'PM'}"


def day_in_words(day: date, now: datetime) -> str:
    ahead = (day - now.date()).days
    return {0: "today", 1: "tomorrow"}.get(ahead) or f"on {day:%A}, {day:%B} {day.day}"


# --- Timers and reminders ----------------------------------------------------

_PLEASE = r"(?:\s*,?\s+(?:please|for\s+me|thanks|thank\s+you|now|ok|okay))*"
_TIMER = re.compile(
    rf"(?:(?:set|start|put\s+on|make|give\s+me|i\s+need|run)\s+(?:me\s+)?(?:a|an|the|another)?\s*)?(?:(?P<a>{_LENGTH})\s+timer|timer(?:\s+(?:for|of|to))?\s+(?P<b>{_LENGTH}))(?:\s+(?:for|called|named)\s+(?:the\s+|my\s+)?(?P<what>(?!me\b)\S.*?))?{_PLEASE}"
    rf"|(?:time|count\s+down)\s+(?:me\s+)?(?:for\s+)?(?P<c>{_LENGTH}){_PLEASE}|(?:tell\s+me|let\s+me\s+know|call\s+me|say\s+something|give\s+me\s+a\s+shout|shout)\s+(?:when\s+)?(?:in\s+)?(?P<d>{_LENGTH})(?:\s+(?:is|are)\s+(?:up|over)|\s+(?:have|has)\s+(?:passed|gone\s+by)|\s+from\s+now)?{_PLEASE}",
    re.I,
)
_ALARM = re.compile(rf"(?:(?:set|put)\s+(?:me\s+)?an?\s+alarm|set\s+(?:my|the)\s+alarm|alarm|wake\s+me(?:\s+up)?)\s+(?P<t>(?:(?:for|at|in|on|tomorrow|tonight|by)\b).*?){_PLEASE}", re.I)
_REMIND = re.compile(rf"(?:(?:can|could|will)\s+you\s+)?(?:please\s+)?(?:remind\s+me|set\s+(?:me\s+)?a\s+reminder|give\s+me\s+a\s+reminder|don'?t\s+let\s+me\s+forget|make\s+sure\s+i\s+(?:remember|don'?t\s+forget))\s*(?P<x>.*?){_PLEASE}", re.I)
_IN = re.compile(rf"(?<!\w)in\s+(?:about\s+)?(?P<n>{_LENGTH})(?:\s+(?:from\s+now|time))?(?!\w)", re.I)
_NOT_US = re.compile(r"\b(?:alexa|siri|cortana|hey\s+google|ok(?:ay)?\s+google)\b", re.I)
FORGET = re.compile(
    r"(?:cancel|stop|delete|remove|forget(?:\s+about)?|turn\s+off|clear|end|kill|drop)\s+(?:(?P<all>all)\s+(?:of\s+)?)?(?:the|my|that|this|every|all\s+my|all\s+the)?\s*(?:(?P<w>\S.*?)\s+)?(?P<k>timers?|alarms?|reminders?)(?:\s+(?:about|for|to)\s+(?:the\s+|my\s+)?(?P<w2>\S.*?))?" + _PLEASE, re.I
)
LEFT = re.compile(
    r"how\s+(?:long|much(?:\s+time)?|many\s+minutes)(?:\s+(?:is|are|do\s+i\s+have|have\s+i\s+got|does\s+it\s+have))?\s+(?:left\s+)?(?:left\s+)?(?:on|in|for|until|till)\s+(?:the|my)\s+timer(?:\s+(?:ends|goes\s+off|is\s+up|is\s+over|rings))?|how'?s\s+(?:the|my)\s+timer(?:\s+doing)?"
    r"|(?:what|which)\s+(?:timers?|reminders?|alarms?)\s+(?:do\s+i\s+have|are\s+(?:there|on|set)|did\s+i\s+set)(?:\s+(?:on|set|left))?|(?:do\s+i\s+have|are\s+there|have\s+i\s+got)\s+any\s+(?:timers?|reminders?|alarms?)(?:\s+(?:on|set))?|(?:show\s+me|list|read\s+me)\s+my\s+(?:timers|reminders|alarms)", re.I
)


@dataclass
class Reminder:
    kind: str  # "timer", "alarm" or "reminder"
    due: datetime
    what: str = ""  # "call grandma"
    length: int = 0

    def set_so(self, now: datetime) -> str:
        """What is said when it is set: the time that was understood."""
        if self.kind == "timer" and self.length:
            return f"{length_in_words(self.length).capitalize()}, starting now."
        day = day_in_words(self.due.date(), now)
        at = clock(self.due.time())
        when = f"at {at}" if day == "today" else f"{day} at {at}"
        return f"I'll {'wake you' if self.kind == 'alarm' else 'remind you'} {when}{': ' + self.what if self.what else ''}."

    def now_due(self) -> str:
        if self.kind == "timer":
            return f"Time's up{': ' + self.what if self.what else ''}. {length_in_words(self.length).capitalize()} {'is' if self.length in (1, 60, 3600) else 'are'} over."
        if self.kind == "alarm":
            return f"It's {clock(self.due.time())}. Time to get up."
        return f"Reminder: {self.what}." if self.what else f"It's {clock(self.due.time())}. You asked me to remind you."


def _thing(said: str) -> str:
    said = re.sub(r"(?i)^(?:to|that|about|of|for)\s+", "", said.strip(" ,."))
    said = re.sub(r"(?i)^(?:i\s+(?:have|need|got|should|must)\s+(?:to\s+)?)", "", said)
    swap = {"my": "your", "i": "you", "me": "you", "i'm": "you're", "mine": "yours", "myself": "yourself"}
    return re.sub(r"(?i)\b(?:i'm|myself|mine|my|me|i)\b", lambda m: swap[m[0].lower()], said).strip(" ,.")


_NO_TIME = re.compile(rf"(?:set|start|put\s+on|make|give\s+me|i\s+need)\s+(?:me\s+)?(?:a|an|the)\s+(?P<k>timer|alarm|reminder){_PLEASE}|remind\s+me\s+to\s+(?P<x>\S.*?){_PLEASE}", re.I)


def when_then(said: str) -> str:
    """"Set a timer", "remind me to call grandma": what is still missing."""
    m = _NO_TIME.fullmatch(bare(said).rstrip(" .!?"))
    if m is None or _NOT_US.search(said):
        return ""
    if m["x"]:
        return f"When? Say it with the time: remind me to {m['x']} at six."
    return {"timer": "For how long? Say: set a timer for ten minutes.", "alarm": "For what time? Say: set an alarm for seven."}.get(m["k"].lower(), "Of what, and when? Say: remind me to call grandma at six.")


def reminder(said: str, now: datetime) -> Reminder | None:
    """A timer, an alarm or a reminder, when the words give its time."""
    said = bare(said).rstrip(" .!?")
    if _NOT_US.search(said):
        return None
    if m := _TIMER.fullmatch(said):
        s = seconds(m["a"] or m["b"] or m["c"] or m["d"])
        return Reminder("timer", now + timedelta(seconds=s), (m["what"] or "").strip(), s) if 0 < s <= 86400 else None
    m, kind = _ALARM.fullmatch(said), "alarm"
    if m is None:
        m, kind = _REMIND.fullmatch(said), "reminder"
    if m is None:
        return None
    words = m["t"] if kind == "alarm" else m["x"]
    if (after := _IN.search(words)) and (s := seconds(after["n"])):
        what = _thing(f"{words[: after.start()]} {words[after.end() :]}")
        return Reminder(kind, now + timedelta(seconds=s), what if kind == "reminder" else "", 0) if kind == "alarm" or what else None
    when, rest = moment(words, now)
    if when.at is not None and said.lower().startswith("wake") and now.hour >= 12 and not re.search(r"(?i)[ap]\.?\s?m\b|\d\d\s*:|noon|afternoon|evening|night|today", words) and when.day == now.date() and 16 <= when.at.hour < 24:
        when.at, when.day = time(when.at.hour - 12, when.at.minute), now.date() + timedelta(1)  # nobody gets up at seven in the evening
    if when.at is None and when.part in ("morning", "evening", "night", "afternoon") and when.day is not None:
        when.at = {"morning": time(9), "afternoon": time(14), "evening": time(18), "night": time(20)}[when.part]
    if when.at is None and kind == "reminder" and when.day is not None and when.day > now.date():
        when.at = time(9)
    if when.at is None or when.day is None or kind == "alarm" and rest and _thing(rest):
        return None
    due, what = datetime.combine(when.day, when.at), _thing(rest)
    if due <= now or kind == "reminder" and not what:
        return None
    return Reminder(kind, due, what if kind == "reminder" else "")


# --- The calendar ------------------------------------------------------------

_CAL = r"(?:my|the|our)\s+(?:google\s+)?(?:calendar|diary|schedule)"
_TO_CALENDAR = re.compile(rf"(?:add|put|write|stick|enter|save|note|place|get|schedule|set)\s+(?P<x>\S.*?)\s+(?:in|on|to|into|onto)\s+{_CAL}(?P<y>\s.*?)?{_PLEASE}", re.I)
_CALENDAR_FIRST = re.compile(rf"(?:add|put|write|stick|enter|save|place)\s+(?:in|on|to|into|onto)\s+{_CAL}\s*[,:]?\s+(?:that\s+)?(?P<x>\S.*?){_PLEASE}", re.I)
_NEW_EVENT = re.compile(rf"(?:schedule|make|create|add|set\s+up|book|plan)\s+(?P<x>(?:me\s+)?(?:an?|the|my)\s+(?:new\s+)?(?:calendar\s+)?(?:event|appointment|meeting|entry|call|lunch|dinner)\b.*?){_PLEASE}", re.I)
_OF_A_CALENDAR = re.compile(r"\b(?:calendar|diary|schedule|event|appointment|meeting|entry|call|lunch|dinner)\b", re.I)
_THIS_ONE = re.compile(r"(?:it|this|that|the\s+(?:date|event|dinner|lunch|meeting|party|appointment|time)|this\s+(?:event|e-?mail|date))", re.I)


@dataclass
class Event:
    title: str = ""  # "" = what is in front of them ("add it to my calendar")
    day: date | None = None
    at: time | None = None
    end: time | None = None
    about: str = ""  # "put the library book on my calendar": the day is in front of them

    def address(self) -> str:
        """Google Calendar's own link for an entry that is filled in."""
        if self.at is None:
            dates = f"{self.day:%Y%m%d}/{self.day + timedelta(1):%Y%m%d}"
        else:
            start = datetime.combine(self.day, self.at)
            end = datetime.combine(self.day, self.end) if self.end and self.end > self.at else start + timedelta(hours=1)
            dates = f"{start:%Y%m%dT%H%M%S}/{end:%Y%m%dT%H%M%S}"
        return f"calendar.google.com/calendar/render?action=TEMPLATE&text={quote_plus(self.title)}&dates={dates}"

    def in_words(self, now: datetime) -> str:
        return f"{self.title}, {day_in_words(self.day, now)}{f' at {clock(self.at)}' if self.at else ''}"


def event(said: str, now: datetime) -> Event | None:
    """"Put soccer practice on my calendar for tomorrow at five"."""
    if len(said) > 300 or _OF_A_CALENDAR.search(said) is None:
        return None
    said = bare(said).rstrip(" .!?")
    m = _TO_CALENDAR.fullmatch(said) or _CALENDAR_FIRST.fullmatch(said)
    words = f"{m['x']} {m.groupdict().get('y') or ''}".strip() if m else ""
    if not words and (m := _NEW_EVENT.fullmatch(said)):
        words = m["x"]
    if not words:
        return None
    when, title = moment(words, now)
    if _THIS_ONE.fullmatch(title) and when.day is None:
        return Event()
    title = re.sub(r"(?i)^(?:me\s+)?(?:an?|the|my)\s+(?:new\s+)?(?:calendar\s+)?(?:event|entry)\s*(?:called|named|for|saying|that\s+says|about|:)?\s*", "", title)
    title = re.sub(r"(?i)^(?:a|an|the|my|that|i\s+have|there'?s|there\s+is)\s+(?:(?:a|an)\s+)?|^me\s+an?\s+|\s+(?:on|at|for|from|in)$", "", title).strip(" ,.\"'")
    if when.day is None and title and len(title.split()) < 7 and re.search(rf"(?i)\b(?:in|on|to|into|onto)\s+{_CAL}$", said):
        return Event(about=title)
    if when.day is None or not title or len(title) > 120:
        return None
    return Event(title[:1].upper() + title[1:], when.day, when.at, when.end)
