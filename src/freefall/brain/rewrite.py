"""Changes to the open text that no rule knows.

"Put a title above it", "number those", "it's Kevin, not Colin, all the way
through": the text itself is known (`ax.text`, only when the model runs on
this computer), so the model writes out how it should be afterwards. What it
writes is held against the text and the user's words, and only the places that
differ are typed.
"""

from __future__ import annotations

import difflib
import re
from collections import Counter

from .. import commands
from . import plans, restraint

MOST_LETTERS = 1500  # of a text that is written out again
MOST_PLACES = 12
MOST_BACK = 250  # letters taken away one by one

SYSTEM = """You change the text of an open document for a user who talks to the computer. You get the text and what they say. Write the whole text as it should be afterwards.
Change only what they ask for. Copy everything else letter by letter, with its line breaks: never leave a line or a sentence out that they did not ask to take out. Never add words of your own, no quotes around it and no explanation.
Words like um, no wait, sorry I mean, scratch that are the user putting themselves right: write only what they end up with. What they tell you about themselves is not for the text.
When they do not ask for a change to this text, write only: NO"""

EXAMPLES = (
    ("Buy milk\nCall Dana", "put a heading on it that says to do", "To do\nBuy milk\nCall Dana"),
    ("I saw a dog. It was big. It barked.", "lose the last sentence, that's boring", "I saw a dog. It was big."),
    ("apples\npears", "stick plums in the middle", "apples\nplums\npears"),
    ("Dear Sir,\nthe parcel is late.", "that should be the parcels are late, more than one", "Dear Sir,\nthe parcels are late."),
    ("The meeting is on Monday.", "I want to watch something", "NO"),
    ("I like tea. I like cake. Bye.", "turn the first two sentences round", "I like cake. I like tea. Bye."),
    ("The meeting is on Monday.", "how many people live in Spain", "NO"),
    ("", "write see you at four no sorry at five", "See you at five"),
    ("Rice\nBeans\nSoap", "take the beans off and add salt", "Rice\nSoap\nSalt"),
    ("", "jot this for me, I've got paint all over my fingers. The key is under the pot, and the dog has been fed.", "The key is under the pot, and the dog has been fed."),
    ("The car is ready.", "make the window bigger", "NO"),
    ("My address is 4 Oak Road.", "then on a new line my phone, that's 555 7788", "My address is 4 Oak Road.\n555 7788"),
    ("The train is at nine in the morning.", "Grandma rang, it's ten now, not nine. Put that right in here", "The train is at ten in the morning."),
    ("Give me the report by Friday.", "make that a bit friendlier", "Could you please give me the report by Friday?"),
    ("", "Get this down for me, I can't find my glasses. The gas man came at two, and he wants thirty pounds.", "The gas man came at two, and he wants thirty pounds."),
    ("dan@example.con", "I got the address wrong, it ends in dot com, not dot con", "dan@example.com"),
    ("", "it has no subject, put, broken window, and leave the rest alone", "Broken window"),
    ("Pack the bags", "write, she says yes. No, scratch that, write, she says no.", "Pack the bags\nShe says no."),
)  # fmt: skip

# What may be about the text, and what surely is not.
_EDITS = re.compile(
    r"\b(?:write|type|put|add|insert|stick|jot|note|take|change|swap|replace|switch|move|make|turn|fix|correct|delete|remove|erase|lose|cut|drop|scrap|number|sort|order|"
    r"title|heading|headline|line|lines|sentence|sentences|word|words|paragraph|list|capitals?|upper ?case|lower ?case|comma|full stop|period|question mark|exclamation|bullet|"
    r"top|bottom|end|beginning|middle|between|underneath|instead|not|should|shouldn't|supposed|meant|missed|forgot|spelt|spelled|sign|translate|shorter|longer|polite|politer|"
    r"formal|friendlier|nicer|simpler|rewrite|reword|rephrase|tidy)\b", re.I
)
_NOT_EDITS = re.compile(
    r"\b(?:window|tab|tabs|browser|website|video|videos|song|music|volume|zoom|font|screen|desktop|open|launch|print|save|saved|copy|paste|search|google|youtube|"
    r"scroll|undo|redo|minimi[sz]e|maximi[sz]e|screenshot|read (?:it|this|that) (?:out|back|aloud)|calculator|folder|file|send|e-?mail)\b", re.I
)
# A change of the whole text: its words are the model's.
_FREELY = re.compile(
    r"\b(?:politer?|formal|informal|friendl\w+|casual|professional|shorter|shorten|longer|simpler|simplify|nicer|better|clearer|rewrite|reword|rephrase|summari[sz]e|"
    r"translate|(?:in|into) (?:french|spanish|german|italian|portuguese|dutch|hebrew|yiddish|russian|polish|chinese|japanese|korean|arabic|hindi|latin)|grammar|tidy|clean (?:it|this|that) up)\b", re.I
)
_TAKES_OUT = re.compile(
    r"\b(?:delete|remove|erase|take|lose|get rid|rid of|cut|drop|scrap|scratch|without|no longer|not|isn't|aren't|don't|instead|change|should|meant|replace|leave out|"
    r"swap|switch|correct|wrong|mistake|fix|only|just|clear|wipe|bin|chuck|throw|make it|make that|it's|that's)\b", re.I
)
_ALL_OF_IT = re.compile(r"\b(?:everything|all (?:of )?(?:it|this|that)|the (?:whole|rest)|only|just|keep|except|but|start (?:over|again)|clear|first|last|half)\b", re.I)
_DICTATES = re.compile(r"\W*(?:(?:um|uh|so|and|now|please|can you|could you|just)\W+)*(?:write|type|put|jot|note|take|get)\b(?: (?:this|it|that))?(?: down)?(?: for me)?(?: please)?\W+", re.I)
_TELLS = re.compile(r"\W*(?:(?:um|uh|so|and|now|please|can you|could you|just)\W+)*(?:write|type|put|add|jot|note|take|make|change|number|stick|insert|sign|move)\b", re.I)


_OFF_THE_MAIL = re.compile(r"\b(?:take|remove|delete|drop|get\s+rid\s+of)\s+(?P<who>(?!(?:it|this|that|the|my|a|an|out|them|everything)\b)[\w@.'-]+)\s+(?:off|from|out\s+of)\s+(?:this|the|that|my)\s+(?:e-?mail|message|mail|recipients?|to\s+(?:line|field|box))\b", re.I)


def off_the_mail(said: str) -> str:
    """Who is not to get this email after all."""
    m = _OFF_THE_MAIL.search(said)
    return m["who"] if m else ""


def without_them(who: str, to: str) -> str:
    """The line of addresses without that one, "" when it is not there just once."""
    each = [a for a in re.split(r"\s*[,;]\s*", to.strip()) if a]
    gone = [a for a in each if re.search(rf"(?<![^\W_]){re.escape(who)}(?![^\W_])", a, re.I)]
    return ", ".join(a for a in each if a not in gone) if len(gone) == 1 and len(each) > 1 else ""


_THE_NUMBERS = r"(?:(?:all|both)\s+(?:of\s+)?)?(?:(?:the|my|this|these|those|two|three|four|five|all)\s+)*(?:numbers?|amounts?|prices?|figures?|costs?|sums?|(?<=my )(?:list|note)|(?<=the )(?:list|note)|(?<=this )(?:list|note))"
_IN_MY_NOTE = r"(?:in|on|from)\s+(?:my|the|this)\s+(?:note|notes|notepad|text|file|list|page)"
ADD_UP = re.compile(
    rf"(?:(?:add|sum|total|tot|count)(?:\s+up)?\s+{_THE_NUMBERS}(?:\s+up)?(?P<in>\s+{_IN_MY_NOTE})?(?:\s+up)?|(?:add|sum|total|tot)\s+(?:it|them|this|these|those|that)(?:\s+all)?\s+up"
    rf"|(?:(?:what(?:'s|\s+is)|tell\s+me|work\s+out|give\s+me)\s+(?:the\s+)?(?:total|sum)|how\s+much\s+(?:is|does)\s+(?:it|this|that|all\s+(?:of\s+)?(?:it|this|that))\s+(?:come\s+to|cost|all\s+together|altogether|in\s+total))(?:\s+(?:of\s+)?{_THE_NUMBERS})?(?P<in2>\s+{_IN_MY_NOTE})?"
    rf"|what\s+(?:do|does)\s+(?:it|this|that|they|these|those|(?:{_THE_NUMBERS}|my\s+list|the\s+list)(?P<in3>\s+{_IN_MY_NOTE})?)\s+(?:all\s+)?(?:come\s+to|add\s+up\s+to|make)(?:\s+(?:altogether|all\s+together|in\s+total))?)"
    r"(?P<calc>\s*,?\s+(?:on|with|in|using)\s+(?:the|my)\s+calculator)?", re.I
)
_AMOUNT = re.compile(r"(?<![\w.,:/-])[$\u00a3\u20ac]?(\d[\d,]*(?:\.\d+)?)(?![\w:/%-]|[.,]\d)")


def amounts(text: str) -> list[str]:
    """The number on each line of a list; none when a line has two, for then
    it is not certain which of them is meant."""
    found = [_AMOUNT.findall(line) for line in text.splitlines()]
    return [f[0].replace(",", "").rstrip(".") for f in found if f] if all(len(f) < 2 for f in found) and sum(map(len, found)) > 1 else []


_IT_ALL = r"(?:it|this|that|them|everything|all\s+(?:of\s+)?(?:it|this|that|the\s+text)|the\s+(?:whole\s+)?(?:thing|text|sentences?|note|list|lines?)|my\s+(?:text|note|list|sentences?|writing))"
_BIG = r"(?:all\s+)?(?:(?:in(?:to)?|to)\s+)?(?:all\s+)?(?:caps|capitals|capital\s+letters|upper\s*case|block\s+(?:capitals|letters)|big\s+letters)"
_SMALL = r"(?:all\s+)?(?:(?:in(?:to)?|to)\s+)?(?:all\s+)?(?:lower\s*case|small\s+letters|no\s+capitals)(?:\s+letters)?"
_MAKE = r"(?:(?:can\s+you\s+)?(?:make|put|turn|write|change|get|set)\s+)"
_ORDERED = r"(?:in(?:to)?\s+)?(?:alphabetical(?:ly)?|abc|a\s+to\s+z)(?:\s+order)?"
BY_CODE = {
    "again": re.compile(r"(?:write|type|put|copy|repeat|say)\s+(?:it|that|this|the\s+(?:last\s+|same\s+)?(?:line|sentence|thing))(?:\s+(?:down|in))?\s+(?:(?:again|once\s+more|another\s+time)(?:\s+(?:(?:on|in)\s+(?:the\s+next|a\s+new|another)\s+line|below(?:\s+(?:it|that))?|under(?:neath)?(?:\s+(?:it|that))?))?|(?:on|in)\s+the\s+next\s+line\s+(?:again|too|as\s+well))", re.I),
    "first": re.compile(r"(?:make|put|start|begin|change)\s+(?:the\s+)?(?:very\s+)?(?:first|1st)\s+(?:letter|word)\s+(?:(?:into|in|to|as|with|be)\s+)?(?:an?\s+)?(?:capital(?:i[sz]ed)?|upper\s?case|big)(?:\s+letter)?|capitali[sz]e\s+the\s+first\s+(?:letter|word)|(?:start|begin)\s+(?:it|this|that)\s+with\s+a\s+(?:capital|big)(?:\s+letter)?", re.I),
    "upper": re.compile(rf"{_MAKE}?{_IT_ALL}\s+{_BIG}|capitali[sz]e\s+(?:everything|all\s+(?:of\s+)?(?:it|this|that|the\s+text)|every\s+letter|all\s+the\s+letters|the\s+whole\s+(?:thing|text|sentence|note))", re.I),
    "lower": re.compile(rf"{_MAKE}?{_IT_ALL}\s+{_SMALL}", re.I),
    "title": re.compile(r"capitali[sz]e\s+(?:every|each|all\s+(?:of\s+)?the)\s+words?|(?:put\s+)?a\s+capital\s+(?:letter\s+)?on\s+(?:every|each)\s+word", re.I),
    "sentence": re.compile(r"capitali[sz]e\s+(?:it|this|that|(?:the|my)\s+(?:sentences?|text|note|writing))(?:\s+(?:properly|for\s+me))?|(?:put|add)\s+(?:the\s+|in\s+the\s+)?capitals(?:\s+in)?(?:\s+where\s+(?:they\s+(?:go|belong|should\s+be|need\s+to\s+be)|needed))?|fix\s+(?:the|my)\s+capitals", re.I),
    "numbers": re.compile(rf"{_MAKE}{_IT_ALL}\s+(?:into\s+)?(?:a\s+)?number(?:ed|s)(?:\s+list)?|(?:number|put\s+numbers\s+(?:on|by|next\s+to|in\s+front\s+of))\s+(?:{_IT_ALL}|(?:each|every)\s+(?:line|one|item|thing)|the\s+(?:items|things))", re.I),
    "bullets": re.compile(rf"{_MAKE}{_IT_ALL}\s+(?:into\s+)?(?:a\s+)?(?:bullet(?:ed|s)?(?:\s+(?:list|points))?|bullet\s+points)|(?:put|add)\s+(?:bullets?|bullet\s+points|dashes)\s+(?:on|by|to|next\s+to|in\s+front\s+of)\s+(?:{_IT_ALL}|(?:each|every)\s+(?:line|one|item|thing)|the\s+(?:items|things))", re.I),
    "order": re.compile(rf"(?:put|sort|arrange|get|order|make)\s+(?:{_IT_ALL}\s+)?{_ORDERED}|(?:alphabeti[sz]e)\s+{_IT_ALL}", re.I),
}
SWAP = re.compile(r"(?:swap|switch|swop)\s+(?:(?:the\s+)?words?\s+)?(?:the\s+)?(?P<a>\S.*?)\s+(?:and|with|for)\s+(?:the\s+)?(?P<b>\S.*?)(?:\s+(?:around|round|over|places|please))*", re.I)
HOW_MANY = re.compile(
    r"(?:so\s+)?(?:how\s+many|count(?:\s+up)?(?:\s+(?:all\s+)?(?:the|my|these))?)\s+(?P<w>words|letters|characters|lines|sentences)(?:\s+(?:is|are|have|has|did|do|does|in|on|there|i|we|it|this|that|here|so\s+far|written|write|got|the|my|note|text|page|document|now|be|altogether)\b)*"
    r"|(?:what(?:'s|\s+is)\s+)?(?:the|my)\s+word\s+count(?:\s+(?:now|here|so\s+far))?", re.I
)


def by_code(said: str, text: str) -> str:
    """What the text becomes, where that is plain enough to need no model:
    all capitals, numbers before the lines, two words changed about."""
    how = next((k for k, p in BY_CODE.items() if p.fullmatch(said)), "")
    listed = [line for line in text.splitlines() if line.strip()]
    if how == "upper":
        return text.upper()
    if how == "lower":
        return text.lower()
    if how == "again" and listed:
        return text.rstrip("\r\n ") + "\n" + listed[-1].strip()
    if how == "first":
        return re.sub(r"[^\W\d_]", lambda m: m[0].upper(), text, count=1)
    if how == "title":
        return re.sub(r"(?<![\w'\u2019])[a-z]", lambda m: m[0].upper(), text)
    if how == "sentence":
        return re.sub(r"\bi(?=\b(?!\.\w))", "I", re.sub(r"(?:^|(?<=[.!?])\s+|\n\s*)[a-z]", lambda m: m[0].upper(), text))
    if how in ("numbers", "bullets", "order") and len(listed) > 1:
        plain = [re.sub(r"^\s*(?:\d+[.)]|[-*\u2022])\s+", "", line).strip() for line in listed]
        if how == "order":
            return "\n".join(sorted(listed, key=lambda line: line.strip().lower()))
        return "\n".join(f"{i}. {line}" if how == "numbers" else f"\u2022 {line}" for i, line in enumerate(plain, 1))
    if m := SWAP.fullmatch(said):
        a, b = (re.compile(rf"(?<!\w){re.escape(m[k])}(?!\w)", re.I) for k in "ab")
        there, other = a.findall(text), b.findall(text)
        if len(there) == len(other) == 1 and there[0].lower() != other[0].lower():
            one = re.compile(f"{a.pattern}|{b.pattern}", re.I)
            return one.sub(lambda x: _as_the_other(other[0], x[0]) if x[0].lower() == there[0].lower() else _as_the_other(there[0], x[0]), text)
    return ""


def _as_the_other(new: str, old: str) -> str:
    """Small or capital like the word that stood there."""
    return new[:1].upper() + new[1:] if old[:1].isupper() else new if old.isupper() == new.isupper() and not new[:1].isupper() else new[:1].lower() + new[1:]


def counted(said: str, text: str) -> str:
    """"How many words is that?", counted and not guessed."""
    m = HOW_MANY.fullmatch(said)
    if m is None:
        return ""
    what = (m["w"] or "words").lower()
    n = {
        "words": len(re.findall(r"\w+(?:['\u2019-]\w+)*", text)), "letters": sum(c.isalpha() for c in text), "characters": len(text.replace("\n", "")),
        "lines": sum(bool(line.strip()) for line in text.splitlines()), "sentences": len(re.findall(r"[^.!?\n]*\w[^.!?\n]*", text)),
    }[what]  # fmt: skip
    return f"There {'is' if n == 1 else 'are'} {n} {what[:-1] if n == 1 else what}."


def about_the_text(said: str, mail: bool = False) -> bool:
    """Words that can well be about a text, and about nothing else."""
    said = re.sub(r"(?i)\b(?:do not|don'?t|without) (?:send|sending|sav(?:e|ing)|print) ?(?:it|this|that)?\b", "", said)
    if mail and off_the_mail(said) or mail and re.search(r"(?i)\b(?:subject|address|recipient)\b", said) and _EDITS.search(said):
        return True
    return _EDITS.search(said) is not None and _NOT_EDITS.search(said) is None


_WANTS_WORDS = re.compile(r"\b(?:writ\w*|typ(?:e|ing)|not(?:e|es)|jot|scribble|list|letter|poem|story|title|heading|take\s+(?:this|that|it)\s+down|(?:put|get|have)\s+(?:this|that|it)\s+down|dictat\w*|say(?:s|ing)?|words?|line|sentence|start(?:s|ing)?\s+with|spell\w*)\b", re.I)
_ABOUT_WINDOWS = re.compile(r"\b(?:put|move|get|clear|tidy|take)\b[^.!?]*\b(?:away|aside|out\s+of\s+(?:the|my)\s+way)\b|\b(?:close|minimi[sz]e|maximi[sz]e|hide|windows?|tabs?)\b", re.I)


def wants_words(said: str) -> bool:
    """Asked with nothing written yet: only for words that are to be written."""
    if re.match(r"(?i)\W*(?:please\s+|can\s+you\s+|could\s+you\s+|now\s+)*(?:put|add|write|type|note|jot|make)\b", said) and not _ABOUT_WINDOWS.search(said):
        return True
    return _WANTS_WORDS.search(said) is not None and (not _ABOUT_WINDOWS.search(said) or re.search(r"(?i)\b(?:write|type|jot|take\s+(?:this|that|it)\s+down)\b", said) is not None)


def changes_text(command: str) -> bool:
    """A plain command (plainly.py) that changes what is written."""
    return re.match(r"(?:write|on the next line|add .* to the list|change|delete (?!this (?:file|email|folder))|put|make|fix)\b", command, re.I) is not None


def question(said: str, text: str) -> list[tuple[str, str]]:
    """(role, text) of what the model is asked."""
    out = [("system", SYSTEM)]
    for old, words, new in EXAMPLES:
        out += [("user", _asked(old, words)), ("assistant", new)]
    return [*out, ("user", _asked(text, said))]


def _asked(text: str, said: str) -> str:
    return f"The text:\n{text or '(empty)'}\nThey say: {' '.join(said.split())}"


def _words(text: str) -> list[str]:
    text = re.sub(r"[.,!?;:]+(?=\s|$)", " ", re.sub(r"[\u2018\u2019]", "'", text.lower()))  # "only two." is a number too
    text = restraint._digits(text)
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", text)


def _stem(word: str) -> str:
    return re.sub(r"(?:'s|es|s|ed|ing)$", "", word) if len(word) > 3 else word


def _run(a: list[str], b: list[str]) -> int:
    """The most words that stand in both in one go."""
    return difflib.SequenceMatcher(None, a, b, autojunk=False).find_longest_match().size


def fair(said: str, old: str, reply: str) -> str:
    """The new text in the model's reply, or "" when the user asked for no
    change, or for another one than this."""
    new = reply.strip("\n").rstrip()
    if new.startswith("```"):
        new = re.sub(r"^```\w*\n|\n?```$", "", new)
    if not new or new.strip(" .!\"'").upper() == "NO" or "(empty)" in new or "They say:" in new or not new.replace("\n", "").replace("\t", "").isprintable():
        return ""
    if new.strip() == old.strip():
        return ""
    if not old.strip() and (m := _DICTATES.match(new)) and _DICTATES.match(said) and new[m.end() :].strip():
        if " down" in m[0].lower() or " this" in m[0].lower():  # "take this down for me, my hands are wet. The ..."
            first, _, rest = new.partition(". ")
            new = rest.strip() if rest.strip() and len(first.split()) < 20 else new[m.end() :]
        else:
            new = new[m.end() :]
        new = new[0].upper() + new[1:]
    if _FREELY.search(said):
        return new if len(new) < 3 * len(old) + 200 else ""
    spoken, mine = _words(said), Counter(_words(old))
    theirs = Counter(_words(new))
    known = {_stem(w) for w in [*spoken, *mine]}
    letters = "".join(spoken)
    for word in theirs - mine:
        if _stem(word) in known or word in letters and (len(word) > 3 or word.isdigit()) or re.search(rf"(?m)^\W*{re.escape(word)}[.):]", new) and word.isdigit():
            continue
        return ""
    gone = mine - theirs
    for stays in re.finditer(r"(?i)\b(?:leave|keep)\s+(?:the\s+|my\s+)?([\w'-]{3,})(?!\s+(?:out|off)\b)|\b(?:the|my)\s+([\w'-]{3,})(?:\s+\w+)?\s+(?:can\s+stay|stays)\b", said):
        if gone[(stays[1] or stays[2]).lower()]:
            return ""  # "leave the bank": it went with the gas
    if gone and not _TAKES_OUT.search(said) and any(_stem(w) not in {_stem(v) for v in spoken} for w in gone):
        return ""
    if mine and sum(gone.values()) > 0.6 * sum(mine.values()) and not _ALL_OF_IT.search(said) and sum(mine.values()) > 6:
        return ""
    # What they said is written there in place of the text.
    if sum(gone.values()) > 0.3 * sum(mine.values()) and _run(spoken, _words(new)) >= 6 and _run(spoken, _words(old)) < 6:
        return ""
    # What to do with the words is not one of them.
    if _TELLS.match(said) and " ".join(spoken) in " ".join(_words(new)):
        return ""
    return new if _OF_THE_MARKS.search(said) else _as_it_was(old, new)


_OF_THE_MARKS = re.compile(r"\b(?:caps|(?:big|small|little) letters?|capitals?|upper ?case|lower ?case|punctuat\w*|dots?|full stops?|periods?|commas?|marks?|apostrophes?|quot\w*|sentences?|proper\w*|neat\w*|tid\w+|grammar|fix|correct|mistakes?|spell\w*|title|heading)\b", re.I)


def _as_it_was(old: str, new: str) -> str:
    """The new text with the capitals and the dots of the old one: the model
    likes to put a sentence right that nobody asked about."""
    if not old.strip():
        return new
    a, b = re.findall(r"\s+|\S+", old), re.findall(r"\s+|\S+", new)
    starts = [{0, *(i + 2 for i, w in enumerate(words) if w[-1:] in ".!?" or "\n" in w and i > 0), *(i + 1 for i, w in enumerate(words) if "\n" in w)} for words in (a, b)]
    low = [[re.sub(r"^\W+|\W+$", "", w).lower() or w for w in words] for words in (a, b)]
    for i, j, n in difflib.SequenceMatcher(None, *low, autojunk=False).get_matching_blocks():
        for k in range(n):
            last = i + k == len(a) - 1 and j + k < len(b) - 1  # more comes after it now
            moved = (i + k in starts[0]) != (j + k in starts[1])  # "The big car" without its first word
            if not a[i + k].isspace() and not last and not moved:
                b[j + k] = a[i + k]
    out = "".join(b)
    if len(b) == len(a) and out.endswith(".") and old.rstrip()[-1:] not in ".!?":
        out = out[:-1]
    return out if out.strip() != old.strip() else ""


# ---------------------------------------------------------- only what differs


def places(old: str, new: str) -> list[tuple[int, int, str]]:
    """(from, to, new letters) for every place that differs, first to last.
    Whole words: the caret is put beside one."""
    cut = re.compile(r"\n|[^\S\n]+|[^\W_]+(?:['\u2019.@-][^\W_]+)*|[^\w\s]+|_+")
    a, b = cut.findall(old), cut.findall(new)
    at = [0]
    for w in a:
        at.append(at[-1] + len(w))
    out: list[tuple[int, int, str]] = []
    for how, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if how == "equal":
            continue
        text = "".join(b[j1:j2])
        if out and i1 - _index(at, out[-1][1]) <= 1 and "\n" not in old[out[-1][1] : at[i1]]:
            start, end, before = out.pop()
            out.append((start, at[i2], before + old[end : at[i1]] + text))
        else:
            out.append((at[i1], at[i2], text))
    return out


def _index(at: list[int], offset: int) -> int:
    return at.index(offset)


def _whole(text: str, words: str) -> list[int]:
    """Where the client finds these words (`uia::whole_word`)."""
    out, low, want = [], text.lower(), words.lower()
    i = low.find(want)
    while i >= 0:
        j = i + len(want)
        if not (i and text[i - 1].isalnum()) and not (j < len(text) and text[j].isalnum()):
            out.append(i)
        i = low.find(want, i + max(1, len(want)))
    return out


def beside(text: str, offset: int) -> list[tuple[str, int, bool]]:
    """Words the caret can be put next to for this place in the text: (the
    words, which of all that read so, whether it goes behind them)."""
    out = []
    line = text[text.rfind("\n", 0, offset) + 1 : offset]
    end = text.find("\n", offset)
    after = text[offset : end if end >= 0 else len(text)]
    if line and not line[-1].isspace():
        for n in (3, 1):
            words = re.search(rf"(?:\S+[^\S\n]+){{0,{n - 1}}}\S+$", line)
            if words:
                at = _whole(text, words[0])
                if offset - len(words[0]) in at:
                    out.append((words[0], at.index(offset - len(words[0])), True))
    if after and not after[0].isspace():
        for n in (3, 1):
            words = re.match(rf"\S+(?:[^\S\n]+\S+){{0,{n - 1}}}", after)
            if words and offset in (at := _whole(text, words[0])):
                out.append((words[0], at.index(offset), False))
    return [(w, i, behind) for w, i, behind in dict.fromkeys(out) if len(w) <= 200 and any(c.isalnum() for c in w)]


async def lines(old: str, new: str, find, whole: bool) -> str:
    """The lines that make `new` of the text `old` that has the focus. `find`
    says where words stand on the screen. `whole`: the text may be written
    out again when that cannot be told."""
    if not old.strip():
        return f"press ctrl+end\ntype {commands.quote(new)}" if old else f"type {commands.quote(new)}"
    changes = places(old, new)
    out: list[str] = []
    if len(changes) <= MOST_PLACES and sum(b - a for a, b, _ in changes) <= MOST_BACK:
        for start, end, text in reversed(changes):  # the last one first: the places before it stay where they are
            spot = None
            if end == len(old):
                spot = ["press ctrl+end"]
            elif end == 0:
                spot = ["press ctrl+home"]
            else:
                for words, which, behind in beside(old, end):
                    found = await find(words)
                    if found and len(found) == len(_whole(old, words)):
                        f = found[which]
                        x = f["x2"] - (2 if f["x2"] - f["x1"] > 8 else 0) if behind else f["x1"]
                        spot = [f"click {x} {f['y2'] if behind else f['y1']}"]
                        break
            if spot is None:
                break
            out += [*spot, *["press backspace"] * (end - start), *([f"type {commands.quote(text)}"] if text else [])]
        else:
            return "\n".join([*out, "press ctrl+end"])
    if not whole:
        return ""
    return f"press ctrl+a\ntype {commands.quote(new)}"


# --------------------------------------------- what they end up with, in short

# "At three, no, half past three", "rename it to Summer. No, sorry, Holiday".
CORRECTS = re.compile(
    r"(?:[,.;:!?\u2014-]\s*|\s)(?:(?:oh|um|uh|wait|no|sorry|actually|oops|hang on|hold on)[\s,.]+)*"
    r"(?:no[\s,.]+(?=\S)|no[\s,]+(?:wait|sorry|i mean|actually|make (?:it|that))|wait[\s,]+no|sorry[\s,]+(?:i mean|no|make)|(?<=[,.;] )sorry[\s,]+|scratch that|strike that|i mean[t]?\b|(?<=[,.;] )actually[\s,]+(?:no|make)|or rather|let me start (?:over|again)|make that)", re.I
)
MEANT = """The user speaks to their computer and puts themselves right half way. Write the request once, as they mean it in the end: leave out what they took back and the words they took it back with. Keep all the other words exactly as they are. When nothing is taken back, write the request as it is."""
MEANT_EXAMPLES = (
    ("Write to Dan that we meet on Friday, no, sorry, on Sunday, and send it.", "Write to Dan that we meet on Sunday, and send it."),
    ("Rename the photo to Beach day. No wait, Lake day.", "Rename the photo to Lake day."),
    ("Write, she said no, I won't come.", "Write, she said no, I won't come."),
    ("Type the bus goes at two, no, twenty past two.", "Type the bus goes at twenty past two."),
    ("Set a, um, no, open the, the calculator.", "Open the calculator."),
    ("Reply I am so sorry, I was ill.", "Reply I am so sorry, I was ill."),
    ("Write, I like tea. No, scratch that. Write, I like coffee.", "Write, I like coffee."),
    ("Tell Mum I'll be home at six I mean seven", "Tell Mum I'll be home at seven"),
    ("Search for red shoes. Actually, no, blue boots.", "Search for blue boots."),
)  # fmt: skip


# "She said no, I won't come": that "no" takes nothing back.
_WEAK = re.compile(r"\W*(?:no|sorry|actually)\W*", re.I)
_GOES_ON = re.compile(r"(?:i|i'm|i'll|i've|we|we're|you|you're|he|he's|she|she's|they|they're|it|it's|there|more|less|thanks?|thank|problem|way|one|matter|and|but|for|about|to)\b", re.I)


def _marks(said: str) -> list[int]:
    return [m.start() for m in CORRECTS.finditer(said) if not (_WEAK.fullmatch(m[0]) and _GOES_ON.match(said[m.end() :].lstrip()))]


_LETTERS = re.compile(r"(?<![A-Za-z'])((?:[A-Z] ){2,}[A-Z]|(?:[A-Z][.-] ?){2,}[A-Z]|(?:[A-Z], ){2,}[A-Z])(?![A-Za-z'])")
_SOUND_ALIKE = ({"their", "there", "they're"}, {"your", "you're"}, {"its", "it's"}, {"to", "too", "two"}, {"were", "we're", "where", "wear"}, {"right", "write"}, {"hear", "here"},
                {"no", "know"}, {"new", "knew"}, {"by", "buy", "bye"}, {"for", "four"}, {"our", "are", "hour"}, {"than", "then"}, {"of", "off"}, {"weather", "whether"})  # fmt: skip


def spelled_out(said: str, text: str) -> tuple[str, str] | None:
    """"It should be T H E R E": the word written there that sounds like it or
    looks like it, and the word they spelled."""
    m = _LETTERS.search(said)
    if m is None:
        return None
    new = re.sub(r"[^A-Z]", "", m[1]).lower()
    if new.endswith("i") and any(new[:-1] in words for words in _SOUND_ALIKE):
        new = new[:-1]  # "T H E R E I never get that right"
    there = re.findall(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)?", text)
    alike = next((words for words in _SOUND_ALIKE if new in words), set()) - {new}
    old = [w for w in there if w.lower() in alike]
    if not old:
        near = {w: difflib.SequenceMatcher(None, w.lower(), new).ratio() for w in there if w.lower() != new}
        best = max(near, key=near.get, default="")
        old = [w for w in there if w == best] if near.get(best, 0) >= 0.6 else []
    if not old or alike and len(old) > 1:
        return None
    return old[0], new[:1].upper() + new[1:] if old[0][:1].isupper() else new


COPY_PART = re.compile(
    r"copy\s+(?:just\s+|only\s+)?(?:the|his|her|their|that|my)\s+(?P<what>(?:[\w-]+\s+){0,2}?(?:number|address|e-?mail|(?:post|zip|door|order|access)\s?code|date|time|name|price|total|amount|link|website|title|password))"
    r"(?:\s+(?:out\s+of|from|in|off|on)\s+(?:this|here|it|that|the\s+\w+))?(?:\s*,?\s+(?:and\s+|but\s+)?not\s+.*)?", re.I
)


def part_question(what: str, text: str) -> list[tuple[str, str]]:
    return [
        ("system", "You find one thing in a text and write it letter by letter as it stands there, and nothing else. Write NONE when it is not there."),
        ("user", "The text:\nMeet Tom Hall at 14 Mill Road, ring 555 0142 first.\nFind: the address"), ("assistant", "14 Mill Road"),
        ("user", "The text:\nBuy milk and bread.\nFind: the phone number"), ("assistant", "NONE"),
        ("user", f"The text:\n{text}\nFind: the {what}"),
    ]


# "Tell Dana I can't do it, and ask her if the week after is any good": what
# is asked goes into the message as the question itself.
_ASKS = tuple(re.compile(
    r"(?P<before>(?:(?:open|read|go\s+to|go\s+into)\b[^.!?,;]*?\s+and\s+|(?:.*[.!?,;]\s+)?)(?:(?:so|and|then|um+|uh+|well|anyway|please|just|now|can\s+you|could\s+you|would\s+you|will\s+you)[\s,]+)*)"
    + way + r"\s+(?P<q>(?:if|whether|when|what|where|which|who|how|why|for|to)\b.*?)[.!?\s]*", re.I | re.S
) for way in (
    r"(?P<a>(?:reply|respond|answer|tell|write|send|say|start\s+an?|(?:an?\s+)?new\s+(?:e-?mail|message)|e-?mail|message|let)\b(?:(?!\b(?:and|then|,)\s+(?:open|close|delete|archive)\b).)*?)\s*[,.;]?\s+(?:and\s+)?(?:then\s+)?(?:also\s+)?ask\s+(?P<them>her|him|them)",
    r"(?P<a>(?:write|send|say|start\s+an?|e-?mail|message|reply|respond|answer|tell|let)\b(?:(?!\b(?:and|then|,)\s+(?:open|close|delete|archive)\b).)*?)\s*(?:[,.;]\s+(?:and\s+)?|\s+and\s+)(?:then\s+)?(?:also\s+)?ask(?=\s+(?:if|whether|when|what|where|which|how|for)\b)",
    r"(?:ask\s+(?P<only>her|him|them)|ask\s+(?P<who>(?!(?:her|him|them|me|us|for|if|the|my)\b)[A-Z][\w'-]*))",
))  # fmt: skip


# "Look up nights, I mean the ones with the armour": how it is spelled goes by that.
_EXPLAINED = re.compile(
    r"(?:.*?\s)?(?:search(?:\s+up)?(?:\s+for)?|look\s+(?:up|for)|find(?:\s+me)?|google)\s+(?:up\s+)?(?P<what>\S.{0,40}?)(?:\s+(?:on|in)\s+here)?\s*,?\s+(?:i\s+mean|as\s+in|you\s+know)\s*,?\s+(?:the\s+)?(?P<how>(?:ones?|kind|sort|type|thing|people|men|women|animals?)\b.*?)(?:\s*,?\s+(?:it's|its|it\s+is|this\s+is)\s+for\b.*)?[.!?\s]*", re.I
)


def explained(said: str) -> re.Match | None:
    m = _EXPLAINED.fullmatch(" ".join(said.split()))
    return m if m and len(m["what"].split()) < 6 and len(m["how"].split()) > 2 else None


def what_they_mean(m: re.Match) -> list[tuple[str, str]]:
    return [
        ("system", "A word was heard, and what is meant by it. Another word may sound the same. Write only the word to search for, spelled the way that fits what is meant."),
        ("user", "Heard: flour\nMeant: the ones that grow in a garden"), ("assistant", "flowers"),
        ("user", "Heard: mouse\nMeant: the thing for a computer"), ("assistant", "mouse"),
        ("user", "Heard: sale\nMeant: the one on a boat"), ("assistant", "sail"),
        ("user", f"Heard: {m['what']}\nMeant: the {m['how']}"),
    ]  # fmt: skip


def as_it_sounds(what: str, reply: str) -> str:
    """The word in the model's reply when it can have sounded like that."""
    a, b = what.lower().split(), reply.strip(" .\n\"'").lower().split()
    if len(a) == len(b) and all(difflib.SequenceMatcher(None, x, y).ratio() >= 0.6 for x, y in zip(a, b)):
        return " ".join(b)
    return what


# "... and don't let on that I dropped it in the bath": not for the letter.
_NOT_FOR_THEM = re.compile(r"\s*[,.;]?\s+(?:(?:and|but|um+|uh+|oh|so|please)[\s,]+)*(?:do\s+not|don'?t|never)\s+(?:you\s+)?(?:mention|say|let\s+on|tell|bring\s+up|go\s+on\s+about|write|put|send|press|post)\b[^.!?]*[.!?]*$", re.I)


def asks_them(said: str) -> re.Match | None:
    said = " ".join(said.split())
    if (tail := _NOT_FOR_THEM.search(said)) and re.search(r"\bask\b", said[: tail.start()], re.I):
        said = said[: tail.start()]
    m = next((m for way in _ASKS if (m := way.fullmatch(said))), None)
    return m if m and len(m["q"].split()) <= 40 and (not m.groupdict().get("who") or m["who"][:1].isupper()) else None


_THEY = {"her": ("she", "her", "her"), "him": ("he", "his", "him"), "them": ("they", "their", "them")}


def _to_you(q: str, them: str | None) -> str:
    """"How her mum is" as it is said to her: how your mum is."""
    if them is None:
        m = re.search(r"\b(?:(she|her)|(he|his|him)|(they|their|them))\b", q, re.I)
        them = "them" if m is None or m[3] else "her" if m[1] else "him"
    they, their, theirs = _THEY[them.lower()]
    q = re.sub(rf"(?i)\b{they}\b", "you", q)
    q = re.sub(rf"(?i)\b{their}\b(?=\s+(?!(?:and|or|to|in|on|at|for|from|with|about|if|when|because|so|up|back|out|by|before|after|that|the|a|an|my|now|today|tomorrow|tonight|again|there|here)\b)\w)", "your", q)
    q = re.sub(rf"(?i)\b(?:{theirs}|{their})self\b|\bthemselves\b", "yourself", q)
    return re.sub(rf"(?i)\b(?:{theirs}|{their})\b", "you", q)


def _whom(asks: re.Match) -> str | None:
    got = asks.groupdict()
    return got.get("them") or got.get("only")


def their_question(asks: re.Match) -> list[tuple[str, str]]:
    return [
        ("system", "Write it as the question itself, the way it is put to that person in a letter. Use these words, nothing else."),
        ("user", "if you can bring a chair"), ("assistant", "Can you bring a chair?"),
        ("user", "when the shop opens"), ("assistant", "When does the shop open?"),
        ("user", "for two more days"), ("assistant", "Could I have two more days, please?"),
        ("user", "if the red one's still for sale"), ("assistant", "Is the red one still for sale?"),
        ("user", "to bring your own cup when you gets a minute"), ("assistant", "Can you bring your own cup when you get a minute?"),
        ("user", "what time you gets there"), ("assistant", "What time do you get there?"),
        ("user", "where your brother works now"), ("assistant", "Where does your brother work now?"),
        ("user", "whether you got my letter and if you wants to come on Sunday"), ("assistant", "Did you get my letter, and do you want to come on Sunday?"),
        ("user", _to_you(asks["q"], _whom(asks))),
    ]  # fmt: skip


_OF_QUESTIONS = frozenset("do does did is are was were am can could will would shall should have has had you your yours and or the a it not don't doesn't didn't isn't aren't haven't hasn't can't won't".split())


def with_question(m: re.Match, reply: str) -> str:
    """The whole request with the question in it; "" when the reply has other
    words than theirs."""
    new = " ".join(reply.split()).strip(' "')
    q = re.sub(r"'s\b", "", m["q"])
    known = {_stem(w) for w in [*_words(m["q"]), *_words(q)]} | {w.partition("'")[0] for w in _words(m["q"])} | {w[:3] for w in _words(m["q"]) if len(w) > 2}
    if not new.endswith("?") or len(new.split()) > len(m["q"].split()) + 5:
        return ""
    if re.match(r"for\b", m["q"], re.I):
        known |= {"i", "we", "please", "me", "us"}
    if any(w not in _OF_QUESTIONS and _stem(w) not in known and w[:3] not in known for w in _words(new)):
        return ""
    if (you := re.compile(r"\byou", re.I)).search(_to_you(m["q"], _whom(m))) and not you.search(new):
        return ""  # about her, not to her
    left = {w for w in _words(m["q"]) if len(w) > 4 and w not in ("whether", "could", "would", "should", "might", "they're", "she's")}
    if len([w for w in left if _stem(w) not in {_stem(x) for x in _words(new)}]) > 1:
        return ""
    clauses = re.split(r"[.!?,;]\s+", m["before"])
    before = m["before"] if any(restraint._ACTS.match(restraint.bare(c)) for c in clauses if c.strip()) else ""
    if m.groupdict().get("only"):
        return f"{before}reply saying {new}"
    if m.groupdict().get("who"):
        return f"{before}reply to {m['who']} saying {new}"
    if re.fullmatch(r"(?:reply|respond|answer|write|get)(?:\s+back)?(?:\s+to\s+(?:her|him|them))?", m["a"].strip(" ,.;"), re.I):
        return f"{before}reply saying {new}"
    if n := re.fullmatch(r"(?i:(?:reply|respond|answer|write|get)(?:\s+back)?(?:\s+to)?)\s+(?P<who>[A-Z][\w'-]+)", m["a"].strip(" ,.;")):
        return f"{before}reply to {n['who']} saying {new}"  # "Answer Yosef and ask if ..."
    says = re.search(r"\b(?:say|saying|that|tell|know|reply|respond|answer)\b", m["a"], re.I)
    if not says and re.search(r"\bsubject\b", m["a"], re.I):
        return f"{before}{m['a'].rstrip(' ,.;')}, and say {new}"
    return f"{before}{m['a'].rstrip(' ,.;')}{'.' if says else ' saying'} {new}"


def puts_right(said: str) -> bool:
    return said.isascii() and 4 <= len(said.split()) <= 80 and bool(_marks(said))


def around(said: str) -> tuple[str, str, str]:
    """What stands before the sentences they put themselves right in, those
    sentences, and what comes after: that is left as it was said."""
    said = " ".join(said.split())
    marks = [m for m in CORRECTS.finditer(said) if m.start() in _marks(said)]
    starts = [0, *(m.end() for m in re.finditer(r"(?<=[.!?])\s+(?=\S)", said))]
    if not marks or len(starts) < 2:
        return "", said, ""
    a = max(i for i in starts if i <= marks[0].start())
    b = next((i for i in starts if i >= marks[-1].end()), len(said))
    if restraint.taken_back(said):
        b = len(said)  # "No wait, keep that. It's the photos one I want gone."
    return (said[:a], said[a:b].strip(), " " + said[b:] if said[b:] else "") if len(said[a:b].split()) >= 4 else ("", said, "")


_THE_OTHER = re.compile(
    r"(?:(?:please|can\s+you|could\s+you|would\s+you|just|so|right|ok|okay|um|uh)[\s,]+)*(?P<do>(?:get\s+rid\s+of|delete|remove|bin|trash|close|shut|open|archive|throw\s+(?:out|away)|play|move|copy|print|share)\s+(?:up\s+)?the)\s+"
    r"(?P<x>[\w' -]{2,40}?)(?P<kind>\s+(?:one|tab|e-?mail|message|file|photo|picture|video|window|page|line))?$", re.I
)
_AND_IT_IS = re.compile(
    r"(?:^|.*?[.!?,;]\s+)(?:(?:and|so|but|no|um|uh|just|i\s+mean)[\s,]+)*(?:(?:it's|it\s+is|it\s+was|that's|i\s+(?:want|meant|mean|wanted))\s+)?(?:just\s+|only\s+)?the\s+(?P<y>(?!other\b|same\b|rest\b)[\w'-]+(?:\s(?!is\b)[\w'-]+){0,3}?)"
    r"(?:\s+(?:one|tab|e-?mail|message|file|photo|picture|video|window|page|line))?(?:(?:\s+is|'s)(?:\s+the\s+one)?)?\s+(?:(?:that\s+)?(?:i|we)\s+(?:want(?:ed)?|meant|mean|need)(?:\s+(?:to\s+)?(?:be\s+)?\w+){0,3}|(?:that\s+)?(?:can|should|needs?\s+to|has\s+to|wants?\s+to)\s+\w+(?:\s+\w+)?|that\s+(?:goes|has\s+to\s+go)|instead)\s*(?:[.,;!].*)?$", re.I | re.S
)


_SCRATCHED = re.compile(
    rf"(?P<was>.*?\S)[\s,.!?;\u2014-]+(?:(?:oh|um|uh|er|no|wait|sorry|actually|hang\s+on|hold\s+on)[\s,.]+)*(?:scratch|strike|forget|ignore|cancel)\s+(?:all\s+)?(?:that|what\s+i\s+(?:just\s+)?said)[\s,.!]+"
    rf"(?:(?:and|then|just|please|instead|um|uh)[\s,]+)*(?P<now>{plans._VERB}\b\W+\S.*)", re.I | re.S
)
_WRITES_DOWN = re.compile(r"\W*(?:(?:please|can\s+you|could\s+you|just|so|um|uh)[\s,]+)*(?:write|type|say|reply|tell|note|jot|email|text|message|answer|ask)\b", re.I)
_ONLY_WHY = re.compile(r"\W*(?:(?:please|thanks|thank\s+you|after\s+all|then|though)\W*)*(?:(?:because|cause|since|as|and)?\s*\b(?:i|i'm|i've|i'll|we|we've|we're|he|she|they|it's|there's|someone|somebody|my\s+\w+)\s+(?!(?:want|wanted|need|meant|mean)\b)[^.!?]*[.!?]*)?", re.I)


_SWITCHES = r"(?:wi-?\s?fi|bluetooth|dark\s+mode|night\s+light|airplane\s+mode|captions?|subtitles?|sound|autoplay)"
_A_SWITCH = re.compile(rf"(?:(?:please|can\s+you|could\s+you|just|so|right|ok|okay)[\s,]+)*(?:(?:turn|switch|put)\s+(?:the\s+)?(?:(?P<a>on|off)\s+(?:the\s+)?{_SWITCHES}|{_SWITCHES}\s+(?:back\s+)?(?P<b>on|off))|(?:the\s+)?{_SWITCHES}\s+(?P<c>on|off))", re.I)
_THE_SWITCH = re.compile(rf"\b(?:it's|it\s+is|it\s+was|i\s+(?:mean|meant|want|wanted))\s+(?:the\s+)?(?P<x>{_SWITCHES})\b|\bthe\s+(?P<y>{_SWITCHES})\s+(?:i|we)\s+(?:mean|meant|want|wanted)\b", re.I)


def instead(said: str) -> str:
    """"Get rid of the library one. No wait, keep that. It's the photos one I
    want gone." -> "Get rid of the photos one"."""
    said = " ".join(said.split())
    if m := _SCRATCHED.fullmatch(said):  # "Write, I can't come. No, scratch that. Write, I'll be there."
        before = re.split(r"(?<=[.!?])\s+", m["was"])
        while before and not re.match(rf"(?i)(?:(?:and|then|please|so|um|uh)[\s,]+)*{plans._VERB}\b", before[-1]):
            before.pop()
        return " ".join([*before[:-1], m["now"]]) if before else ""
    m = restraint.keeps_that(said)
    if m is None:
        return ""
    *before, last = re.split(rf"(?i)\s*,?\s+(?:and\s+then|and|then)\s+(?={plans._VERB}\b)|\s*[,;]\s+(?={plans._VERB}\b)", m["was"].strip(" ,"))
    if any(_WRITES_DOWN.match(c) for c in (*before, last)):
        return ""  # those may be words to write
    more = re.sub(r"(?i)^\W*(?:(?:and|then|but|just|please|so|um|uh)\b[\s,]*)*", "", said[m.end() :])
    if len(last.split()) > 1 and (_ONLY_WHY.fullmatch(said[m.end() :]) or re.match(rf"(?i){plans._VERB}\b", more) and not _AND_IT_IS.fullmatch(said[m.end() :].strip())):
        does = [] if _ONLY_WHY.fullmatch(said[m.end() :]) else [more]
        return " ".join([*said[: m.start()].split(), " and ".join([*before, *does])]).strip() or "never mind"  # "Delete the budget file, no, keep it."
    if (sw := _A_SWITCH.fullmatch(m["was"].strip(" ,.;!"))) and (then := _THE_SWITCH.search(said[m.end() :])):
        return f"turn {(sw['a'] or sw['b'] or sw['c']).lower()} the {then['x'] or then['y']}"
    if (first := _THE_OTHER.fullmatch(m["was"].strip(" ,"))) is None or (then := _AND_IT_IS.fullmatch(said[m.end() :].strip())) is None:
        return ""
    return f"{first['do']} {then['y']}{first['kind'] or ''}"


# "A shopping list with milk eggs and bread": two things or three?
_RUNS_ON = re.compile(
    r"(?P<a>(?:(?:please|can\s+you|could\s+you|just)\s+)*(?:(?:write|make|type|create|start)(?:\s+(?:me|down))?\s+(?:a|my|the)\s+(?:\w+\s+){0,2}list\s+(?:with|of|for|that\s+(?:has|says))|(?:add|put)(?=\s.*\blist[\s.!]*$))\s+)"
    r"(?P<items>[a-z' -]+?\s+and\s+[a-z' -]+?)(?P<z>\s+(?:to|on|onto|in)\s+(?:the|my|this)\s+(?:\w+\s+){0,2}list)?[\s.!]*", re.I
)


def runs_on(said: str) -> re.Match | None:
    m = _RUNS_ON.fullmatch(said)
    return m if m and any(" " in w for w in re.split(r"\s+and\s+", m["items"].strip())) and len(m["items"].split()) <= 30 else None


def things_question(m: re.Match) -> list[tuple[str, str]]:
    return [
        ("system", "These are things for a list, said in one breath. Write them again with a comma between two things. Change no word."),
        ("user", "milk eggs and bread"), ("assistant", "milk, eggs, bread"),
        ("user", "orange juice and brown bread"), ("assistant", "orange juice, brown bread"),
        ("user", "cat food washing powder apples and a birthday card"), ("assistant", "cat food, washing powder, apples, a birthday card"),
        ("user", " ".join(m["items"].split())),
    ]  # fmt: skip


def with_commas(m: re.Match, reply: str) -> str:
    """The request with its commas; "" when the reply changed a word."""
    new = " ".join(reply.split()).strip(' ".')
    if [w for w in _words(new) if w != "and"] != [w for w in _words(m["items"]) if w != "and"]:
        return ""
    things = [w for w in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", new) if w]
    return f"{m['a']}{', '.join(things[:-1])} and {things[-1]}{m['z'] or ''}" if len(things) > 1 else ""


def meant_question(said: str) -> list[tuple[str, str]]:
    out = [("system", MEANT)]
    for a, b in MEANT_EXAMPLES:
        out += [("user", a), ("assistant", b)]
    return [*out, ("user", " ".join(said.split()))]


_DONT_DO = re.compile(r"\b(?:don'?t|do\s+not|never)\s+(?:close|delete|send|buy|open|play|move|touch|change|remove|shut|lose|post|save|write|type|press|click|do|make|put|like|subscribe|reply)\b", re.I)


_SPOKEN_AT = re.compile(r"[a-z0-9][\w-]*(?:\s+dot\s+[\w-]+)*\s+at\s+[\w-]+(?:\s+dot\s+[a-z]{2,})+|\S+@\S+\w", re.I)


def meant(said: str, reply: str) -> str:
    """The request without what the user took back, in their own words, or
    `said` as it is."""
    new = " ".join(reply.split()).strip(' "')
    was, now = _words(said), _words(new)
    if not now or len(now) >= len(was) or len(now) < 2:
        return said
    if restraint.taken_back(said) & set(now):
        return said  # the very thing they want to keep
    left = Counter(was) - Counter(now)
    for w in (Counter(now) - Counter(was)).elements():  # "wear she wants them" put right on the way
        alike = next((x for words in _SOUND_ALIKE if w in words for x in words if left[x] > 0), None)
        if alike is None:
            return said
        left[alike] -= 1
    for no in _DONT_DO.finditer(said):  # "get rid of, no, don't close anything, just put them away"
        verb = _words(no[0])[-1]
        if " ".join(_words(no[0])) not in " ".join(now) and (was.count(verb) < 2 or verb in now):
            return said  # not "shut that, no, don't shut it, just minimise it"
    if any(" ".join(at[0].lower().split()) not in " ".join(new.lower().split()) for at in _SPOKEN_AT.finditer(said)):
        return said  # "it's pipes at example dot com" is not "the plumber at example dot com"
    # All that goes stands together with the words it was taken back with.
    marks = _marks(said)
    first = next((i for i, (a, b) in enumerate(zip(was, now)) if a != b), len(now))
    spoken = len(_words(said[: marks[-1]])) if marks else 0
    if marks and first > spoken + 3:
        return said
    return new
