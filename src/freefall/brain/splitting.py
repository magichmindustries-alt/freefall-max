"""A long request in steps. The rules of `plans.parts` cut at the joints they
know; what is left in one piece ("reply that I will be there at seven, then go
back to the inbox, delete the one from the bank and open the one about photos")
the model cuts, in 0.2 s and without a picture. Its steps count only when they
are the user's own words, all of them and in order."""

from __future__ import annotations

import re

from . import plans, restraint

SYSTEM = (
    "Split what a person asked their computer to do into single steps, one step on each line, in order. Use their own words exactly as they said them: "
    "change nothing, add nothing, leave nothing out except the joining words (and, then, after that). Words to be written, a message, a search and a list "
    "of things stay together with their step. Do not number the lines."
)
_EXAMPLES = (
    (
        "Open the email from Tom, reply that I will come at five, then go back to the inbox and delete the one from the shop.",
        "Open the email from Tom\nreply that I will come at five\ngo back to the inbox\ndelete the one from the shop",
    ),
    ("Reply that I can't come because I have to pick up the kids and drive to the airport, then archive it", "Reply that I can't come because I have to pick up the kids and drive to the airport\narchive it"),
    ("Write a note that says buy milk, call mom and open the shop at nine, then save it", "Write a note that says buy milk, call mom and open the shop at nine\nsave it"),
)
_DO = rf"(?:{plans._VERB}|copy|paste|run|make|add|put|insert|change|name|call|reply|email|draw|move|drag|fill|enter|zoom|rotate|duplicate|close|export|list|work\s+out|look\s+up)"
_MORE = re.compile(rf"(?:,|;|\.|\band\b|\bthen\b|\bafter\s+that\b)\s*(?:(?:and|then|after\s+that|also|finally|next|now|please)[\s,]+)*{_DO}\b\s+\S", re.I)


def worth(step: str) -> bool:
    """There may be more than one thing left in it."""
    said = restraint.bare(step)
    if not said.isascii() or len(said.split()) < 6 or len(said) > 900:
        return False
    joints = [m[0].lower() for m in _MORE.finditer(said)]
    # One comma is often only a remark before it: "that's a nice one, open their page".
    return len(joints) > 1 or bool(joints) and re.match(rf"{_DO}\b", said, re.I) is not None or any(re.search(r"\b(?:and|then|after)\b", j) for j in joints)


def question(said: str) -> list[tuple[str, str]]:
    out = [("system", SYSTEM)]
    for a, b in _EXAMPLES:
        out += [("user", a), ("assistant", b)]
    return [*out, ("user", said)]


def steps(said: str, reply: str) -> list[str]:
    """The steps of the reply, cut out of what was said: only where the model
    cuts counts, not how it puts it. [] when that cannot be told."""
    lines = [re.sub(r"^\s*(?:\d+[.)]\s+|[-*]\s+)", "", line).strip(" ,;.") for line in reply.strip().split("\n")]
    lines = [re.sub(r"(?i)^(?:(?:and|then|after\s+that|finally|next)[\s,]+)+", "", line) for line in lines if line.strip()]
    if not 2 <= len(lines) <= 25:
        return []
    cuts, at = [0], 0
    for line in lines[1:]:
        start = _begins(said, line, at)
        if start < 0:
            return []
        cuts.append(start)
        at = start + 1
    out = [said[a:b] for a, b in zip(cuts, [*cuts[1:], len(said)])]
    if not all(_JOINT.search(part) for part in out[:-1]):
        return []  # in the middle of something
    # A step that came back much shorter lost words: then nothing is sure.
    if any(len(line.split()) < 0.6 * len(_JOINT.sub("", part).split()) for line, part in zip(lines, out)):
        return []
    return _whole_texts([_JOINT.sub("", part).strip(" ,;.") for part in out], [_JOINT.search(part)[0] for part in out[:-1]])


_JOINT = re.compile(r"(?:[\s,;.]+|(?<=[\s,;.])(?:and|then|after\s+that|afterwards|finally|next|also|now|please|when\s+(?:you're|you\s+are)\s+done|once\s+(?:that|it)'?s\s+done)\b)+$", re.I)


def _begins(said: str, line: str, at: int) -> int:
    """Where in `said` this step begins."""
    first = [re.escape(w) for w in line.split()[:3]]
    for n in range(len(first), 0, -1):
        if m := re.compile(r"(?<![\w'])" + r"\W+".join(first[:n]) + r"(?![\w'])", re.I).search(said, at):
            return m.start() if n > 1 or len(line.split()) == 1 else -1
    return -1


_NOW_THIS = re.compile(r"\b(?:then|after\s+that|afterwards|finally|next)\b|[.;]")
_WITH_IT = re.compile(r"(?:save|send|close|print|share|archive|delete)(?:\s+(?:it|this|that))?(?:\s+(?:as|to|in)\b.*)?|(?:open|go\s+to)\s+(?:the\s+)?(?P<app>[\w ]+)", re.I)


_ON_THE_COMPUTER = re.compile(r"(?:go\s+(?:back\s+)?to|(?:add|make|insert|create)\s+(?:a|an|another|one\s+more)\s+(?:\w+\s+)?slide|start\s+the|click|scroll|archive|(?:delete|open|search|close)\s+(?:the|my|for|a)|switch\s+to|turn\s+(?:on|off))\b", re.I)


def _whole_texts(lines: list[str], joints: list[str]) -> list[str]:
    """"Tell Dana I'm on my way and open the door": what comes after a message
    or a text with a mere "and" may well be more of it."""
    out = lines[:1]
    for line, joint in zip(lines[1:], joints):
        text = plans._MESSAGE.search(out[-1]) or plans._WRITING.match(out[-1])
        m = _WITH_IT.fullmatch(line)
        if text and not _NOW_THIS.search(joint.lower()) and not ("," in joint and _ON_THE_COMPUTER.match(line)) and not (m and (not m["app"] or plans._named(m["app"])[1] in plans.APPS or plans._named(m["app"])[1] in plans.SITES)):
            out[-1] += joint + line
        else:
            out.append(line)
    return out if len(out) > 1 else []
