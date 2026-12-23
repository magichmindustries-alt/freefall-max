"""What time it is somewhere else, and how many days it is until a day.

Worked out here, off this computer's own clock: a small model makes both up
("it is 12:30 in London" in the middle of the night). Only places whose rules
for summer time are known here; anywhere else is looked up on the web."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

# Hours from UTC in winter, and whose summer time it keeps.
_PLACES: dict[str, tuple[float, str]] = {
    **dict.fromkeys(("london", "england", "the uk", "uk", "britain", "scotland", "edinburgh", "manchester", "wales", "ireland", "dublin", "portugal", "lisbon"), (0, "eu")),
    **dict.fromkeys(
        ("paris", "france", "berlin", "germany", "munich", "rome", "italy", "milan", "madrid", "spain", "barcelona", "amsterdam", "the netherlands", "holland", "brussels", "belgium", "vienna",
         "austria", "zurich", "geneva", "switzerland", "stockholm", "sweden", "oslo", "norway", "copenhagen", "denmark", "warsaw", "poland", "prague", "budapest", "hungary"), (1, "eu")
    ),
    **dict.fromkeys(("athens", "greece", "helsinki", "finland", "kyiv", "kiev", "ukraine", "bucharest", "romania", "bulgaria", "sofia"), (2, "eu")),
    **dict.fromkeys(("israel", "jerusalem", "tel aviv", "haifa"), (2, "il")),
    **dict.fromkeys(("johannesburg", "cape town", "south africa"), (2, "")),
    **dict.fromkeys(("moscow", "istanbul", "turkey", "saudi arabia", "riyadh", "nairobi", "kenya"), (3, "")),
    "dubai": (4, ""), "pakistan": (5, ""), "karachi": (5, ""),
    **dict.fromkeys(("india", "delhi", "new delhi", "mumbai", "bangalore"), (5.5, "")),
    **dict.fromkeys(("bangkok", "thailand", "vietnam", "hanoi", "jakarta"), (7, "")),
    **dict.fromkeys(("china", "beijing", "shanghai", "hong kong", "singapore", "taiwan", "taipei", "manila", "the philippines", "perth"), (8, "")),
    **dict.fromkeys(("japan", "tokyo", "osaka", "korea", "south korea", "seoul"), (9, "")),
    "brisbane": (10, ""), **dict.fromkeys(("sydney", "melbourne", "canberra", "tasmania"), (10, "au")),
    **dict.fromkeys(("new zealand", "auckland", "wellington"), (12, "nz")),
    **dict.fromkeys(
        ("new york", "new york city", "nyc", "boston", "washington", "washington dc", "miami", "florida", "atlanta", "philadelphia", "detroit", "toronto", "montreal", "new jersey", "baltimore", "ohio",
         "cleveland", "pittsburgh", "the east coast", "east coast"), (-5, "us")
    ),
    **dict.fromkeys(("chicago", "dallas", "houston", "texas", "austin", "minneapolis", "new orleans", "nashville", "memphis", "st louis", "milwaukee", "winnipeg"), (-6, "us")),
    **dict.fromkeys(("denver", "colorado", "utah", "salt lake city", "calgary"), (-7, "us")),
    **dict.fromkeys(("phoenix", "arizona", "tucson"), (-7, "")),
    **dict.fromkeys(("los angeles", "la", "california", "san francisco", "san diego", "seattle", "portland", "las vegas", "vancouver", "the west coast", "west coast"), (-8, "us")),
    **dict.fromkeys(("alaska", "anchorage"), (-9, "us")), **dict.fromkeys(("hawaii", "honolulu"), (-10, "")),
    **dict.fromkeys(("mexico city",), (-6, "")), **dict.fromkeys(("buenos aires", "argentina", "sao paulo", "rio", "rio de janeiro"), (-3, "")),
}  # fmt: skip
_ELSEWHERE = re.compile(
    r"(?:(?:can|could)\s+you\s+)?(?:tell\s+me\s+|do\s+you\s+know\s+)?(?:what(?:'s|s|\s+is)?\s+(?:the\s+)?time(?:\s+is\s+it|\s+it\s+is)?|what\s+time(?:\s+is\s+it|\s+it\s+is)?|the\s+time)\s+(?:right\s+now\s+|now\s+)?(?:in|over\s+in|at)\s+(?P<where>[a-z][\w .']*?)(?:\s+(?:right\s+now|now|at\s+the\s+moment|please))*", re.I
)


def _nth_sunday(year: int, month: int, n: int) -> date:
    """The nth Sunday of the month; n = 0 is the last."""
    if n:
        first = date(year, month, 1)
        return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))
    last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() + 1) % 7)


def _summer(rule: str, winter: datetime) -> bool:
    """Whether the clocks there are an hour ahead; `winter` is what they would
    show without it."""
    y, hour = winter.year, timedelta(hours=1)

    def at(day: date, h: float) -> datetime:
        return datetime(day.year, day.month, day.day) + timedelta(hours=h)

    if rule == "us":
        return at(_nth_sunday(y, 3, 2), 2) <= winter < at(_nth_sunday(y, 11, 1), 1)
    if rule == "eu":  # at one in the morning, UTC, everywhere: close enough in hours of the winter clock
        return at(_nth_sunday(y, 3, 0), 1) <= winter < at(_nth_sunday(y, 10, 0), 1)
    if rule == "il":
        return at(_nth_sunday(y, 3, 0) - timedelta(days=2), 2) <= winter < at(_nth_sunday(y, 10, 0), 2) - hour
    if rule == "au":
        return not at(_nth_sunday(y, 4, 1), 2) <= winter < at(_nth_sunday(y, 10, 1), 2)
    if rule == "nz":
        return not at(_nth_sunday(y, 4, 1), 2) <= winter < at(_nth_sunday(y, 9, 0), 2)
    return False


def elsewhere(said: str, utc: datetime) -> str:
    """"What's the time in London?"; "" for a place that is not known here."""
    m = _ELSEWHERE.fullmatch(said)
    where = " ".join(m["where"].lower().replace(".", "").split()) if m else ""
    if where not in _PLACES:
        return ""
    off, rule = _PLACES[where]
    utc = utc.replace(tzinfo=None)
    there = utc + timedelta(hours=off)
    if _summer(rule, utc + timedelta(hours=0 if rule == "eu" else off)):
        there += timedelta(hours=1)
    name = " ".join(w if w == "the" else w.upper() if w in ("uk", "la", "nyc", "dc") else w[:1].upper() + w[1:] for w in where.split())
    return f"It is {there.hour % 12 or 12}:{there.minute:02} {'AM' if there.hour < 12 else 'PM'} on {there:%A} in {name}."


_MONTHS = {w: i for i, w in enumerate("january february march april may june july august september october november december".split(), 1)}
_DAYS = {w: i for i, w in enumerate("monday tuesday wednesday thursday friday saturday sunday".split())}
_ORDINALS = {
    w: i for i, w in enumerate(
        "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(), 1)
} | {f"twenty {w}": 20 + i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth".split(), 1)} | {"thirtieth": 30, "thirty first": 31}  # fmt: skip
_UNTIL_DAY = re.compile(
    r"(?:tell\s+me\s+)?how\s+(?:many\s+(?P<unit>days|weeks|sleeps)|long)\s+(?:(?:is|are|there|it|do|have|we|i|left|more|got|to\s+go)\s+)*(?:until|till|til|to|before)\s+(?:it's\s+|it\s+is\s+)?(?P<what>\S.*?)(?:\s+from\s+(?:now|today))?", re.I
)


def _next(month: int, day: int, today: date) -> date | None:
    for year in range(today.year, today.year + 5):
        try:
            if (d := date(year, month, day)) >= today:
                return d
        except ValueError:
            continue  # the 29th of February
    return None


def _easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    n = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = h + n - 7 * ((a + 11 * h + 22 * n) // 451) + 114
    return date(year, m // 31, m % 31 + 1)


def _day_called(what: str, today: date) -> date | None:
    what = re.sub(r"[^\w\s]", "", what.lower()).strip()
    if later := re.search(r"\s+(?:in\s+)?(next\s+year|(?:20)\d\d)$", what):
        year = today.year + 1 if later[1].startswith("next") else int(later[1])
        return _day_called(what[: later.start()], date(year, 1, 1)) if year >= today.year else None
    if m := re.fullmatch(r"easter(?:\s+sunday)?|good\s+friday|easter\s+monday", what):
        off = {"good friday": -2, "easter monday": 1}.get(m[0], 0)
        return next(d for y in (today.year, today.year + 1) if (d := _easter(y) + timedelta(days=off)) >= today)
    what = re.sub(r"^(?:the|next|this)\s+(?!fourth\b|\w*th\b)", "", " ".join(what.split()))
    fixed = {
        r"new\s?years?(?:\s+day)?|the new year|january 1st": (1, 1), r"new years eve": (12, 31), r"christmas(?:\s+day)?|xmas": (12, 25), r"christmas eve": (12, 24), r"boxing day": (12, 26),
        r"hall?owe?en": (10, 31), r"valentines(?:\s+day)?": (2, 14), r"st patricks day|saint patricks day": (3, 17), r"(?:the )?(?:fourth|4th) of july|independence day": (7, 4),
        r"april fools(?:\s+day)?": (4, 1), r"veterans day": (11, 11), r"groundhog day": (2, 2), r"juneteenth": (6, 19),
    }  # fmt: skip
    for name, (month, day) in fixed.items():
        if re.fullmatch(name, what):
            return _next(month, day, today)
    if what == "tomorrow":
        return today + timedelta(days=1)
    if what in _DAYS:
        return today + timedelta(days=(_DAYS[what] - today.weekday()) % 7 or 7)
    for month, weekday, n, name in ((11, 3, 4, r"thanksgiving(?:\s+day)?"), (5, 6, 2, r"mothers day"), (6, 6, 3, r"fathers day"), (9, 0, 1, r"labou?r day")):
        if re.fullmatch(name, what):
            for year in (today.year, today.year + 1):
                first = date(year, month, 1)
                if (d := first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))) >= today:
                    return d
    month = "|".join(_MONTHS)
    nth = r"\d{1,2}(?:st|nd|rd|th)?|" + "|".join(sorted(_ORDINALS, key=len, reverse=True))
    m = re.fullmatch(rf"(?P<m>{month})(?:\s+the)?\s+(?P<d>{nth})|(?:the\s+)?(?P<d2>{nth})\s+(?:of\s+)?(?P<m2>{month})|(?P<m3>{month})", what)
    if m is None:
        return None
    said = m["d"] or m["d2"] or "first"
    return _next(_MONTHS[m["m"] or m["m2"] or m["m3"]], _ORDINALS.get(said) or int(re.sub(r"\D", "", said)), today)


def days_until(said: str, today: date) -> str:
    """"How many days until New Year?"; "" for a day that is not known here."""
    m = _UNTIL_DAY.fullmatch(said)
    day = _day_called(m["what"], today) if m else None
    if day is None:
        return ""
    n, what = (day - today).days, m["what"].strip()
    if n == 0:
        return f"It is today: {what}."
    weeks, over = divmod(n, 7)
    count = f"{n} day{'' if n == 1 else 's'}"
    if (m["unit"] or "").lower() == "weeks" or n > 27:
        in_weeks = f"{weeks} week{'' if weeks == 1 else 's'}" + (f" and {over} day{'' if over == 1 else 's'}" if over else "") if weeks else count
        count = f"{count}, that is {in_weeks}," if weeks else count
    return f"{count} until {what}. That is on {day:%A, %B} {day.day}."


_WHICH_DAY = re.compile(
    r"(?:(?:can|could)\s+you\s+)?(?:please\s+)?(?:tell\s+me\s+)?(?:"
    r"(?P<today>(?:what(?:'s|\s+is)\s+)?(?:today's\s+date|the\s+date(?:\s+(?:of\s+)?today)?|what\s+day\s+today\s+is))"
    r"|(?:what(?:'s|\s+is)|what\s+was|what)\s+(?:the\s+)?(?:day|date)(?:\s+of\s+the\s+week)?(?:\s+(?:is|was|will)(?:\s+(?:it|be))?)?\s+(?:on\s+)?(?P<near>tomorrow|yesterday)|what(?:'s|\s+is|\s+was)\s+(?P<near2>tomorrow|yesterday)'s\s+date"
    r"|(?:what|which)\s+(?P<part>year|month)\s+(?:is\s+(?:it|this)|are\s+we\s+in)(?:\s+now)?"
    r"|(?:what|which)\s+(?:day|date)(?:\s+of\s+the\s+week)?\s+(?:is|does|will)\s+(?P<what>(?!(?:it|today|this|that|tomorrow|the\s+day)\b)\S.*?)(?:\s+(?:fall|falls|land|be)(?:\s+on)?)?(?:\s+(?:on|this\s+year|next))?"
    r"|when(?:'s|\s+is)\s+(?P<when>\S.*?)(?:\s+this\s+year)?)(?:\s+(?:please|again))*", re.I
)


def which_day(said: str, today: date) -> str:
    """"What day is Christmas?", "what's the date tomorrow?", "what year is it?"."""
    m = _WHICH_DAY.fullmatch(said)
    if m is None:
        return ""

    def full(d: date) -> str:
        return f"{d:%A, %B} {d.day}"

    if m["today"]:
        return f"Today is {full(today)}, {today.year}."
    if near := (m["near"] or m["near2"] or "").lower():
        return f"Tomorrow is {full(today + timedelta(days=1))}." if near == "tomorrow" else f"Yesterday was {full(today - timedelta(days=1))}."
    if m["part"]:
        return f"It is {today.year}." if m["part"].lower() == "year" else f"It is {today:%B}."
    what = (m["what"] or m["when"]).strip()
    day = None if what.lower() in _DAYS or what.lower() in _MONTHS else _day_called(what, today)
    if day is None and m["what"] and (n := re.fullmatch(r"(?i)the\s+(\d{1,2})(?:st|nd|rd|th)|the\s+(.+)", what)):
        number = int(n[1]) if n[1] else _ORDINALS.get(n[2].lower().replace("-", " "))
        if number:  # "the fourteenth": the next one there is
            days = (today + timedelta(days=i) for i in range(62))
            day = next((d for d in days if d.day == number), None)
    if day is None:
        return ""
    return f"{what[:1].upper()}{what[1:]} is {'today' if day == today else 'on ' + full(day)}{'' if day.year == today.year else f', {day.year}'}."


# What changes, and what a small model has long out of date or never knew.
_CHANGES = re.compile(
    r"(?:(?:can|could)\s+you\s+)?(?:tell\s+me\s+)?(?P<q>how\s+old\s+(?:is|are)\s+(?!(?:it|this|that|these|those|he|she|they|we|you|i|my|our|his|her|their|the\s+(?:page|video|article|e-?mail|file|one|person|man|woman|site|website))\b)\S.*"
    r"|who(?:'s|\s+is)\s+(?:the\s+)?(?:current\s+|new\s+|now\s+)?(?:president|prime\s+minister|king|queen|mayor|governor|chancellor|pope|ceo|head\s+coach|manager)\b.*?)(?:\s+(?:now|right\s+now|at\s+the\s+moment|these\s+days|please))*", re.I
)


# Days that move with the moon or are set anew each year.
_MOVES = re.compile(
    r"(?:when(?:'s|\s+is|\s+does|\s+do|\s+are)?|what\s+(?:day|date)\s+(?:is|does)|how\s+(?:long|many\s+\w+)\s+(?:is\s+it\s+)?(?:until|till|to))\s+(?:the\s+)?(?:first\s+(?:day|night)\s+of\s+)?"
    r"(?:passover|pesach|c?hanuk?kah|rosh\s+has?hanah?|yom\s+kippur|sukkot|sukkos|purim|shavuot|shavuos|simchat\s+torah|tisha\s+b'?av|lag\s+ba'?omer|tu\s+b'?shvat|ramadan|eid|diwali|lent|chinese\s+new\s+year|lunar\s+new\s+year"
    r"|mardi\s+gras|(?:the\s+)?super\s?bowl|election\s+day|(?:the\s+)?clocks?\s+(?:change|go)|daylight\s+savings?|shabbat|shabbos|sunset|sunrise|the\s+next\s+(?:full\s+moon|eclipse))\b.*", re.I
)


def looked_up(said: str) -> str:
    """What to look up for a place or a day that is not known here, or ""."""
    if _MOVES.fullmatch(said):
        return said
    if m := _ELSEWHERE.fullmatch(said):
        return f"time in {m['where'].strip()}"
    if (m := _UNTIL_DAY.fullmatch(said)) and m["unit"]:
        return f"how many {m['unit'].lower()} until {m['what'].strip()}"
    return m["q"].strip() if (m := _CHANGES.fullmatch(said)) else ""
