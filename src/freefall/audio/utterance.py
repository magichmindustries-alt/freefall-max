"""What a push-to-talk recording asks for, before anything is planned.

  heard_speech(pcm, rate)   False for silence: nothing is transcribed (or sent
                            to a cloud speech service) for a recording without
                            a single loud enough moment
  clean_transcript(text)    drops the non-speech tags speech-to-text writes for
                            noise ("[BLANK_AUDIO]", "(coughing)", "[gunshot]", "♪")
  is_stop(text)             True when the whole utterance is a stop word
                            ("stop", "arrête", "توقف" ...): the session stops
                            the running task instead of starting a new one

  is_short_command(text, t) True for a few words that are for the computer
                            though they hold no verb ("next", "skip the ad"),
                            and right after a request, "the second one"

Stop words are whole utterances only, so "stop the timer" stays a task.
"""

from __future__ import annotations

import re
import sys
import unicodedata
from array import array

from .vad import rms_dbfs

# Quieter than this in every 30 ms window: digital or near silence. Far below
# speech from any microphone (about -40 to -15 dBFS), so a quiet speaker
# still gets through; a noisy room does too and is left to the transcript check.
SILENCE_DBFS = -65.0  # a whisper is well over this
_WINDOW_S = 0.03


def heard_speech(pcm: bytes, rate: int) -> bool:
    step = max(2, int(rate * _WINDOW_S) * 2)
    return any(rms_dbfs(pcm[i : i + step]) > SILENCE_DBFS for i in range(0, len(pcm), step))


_QUIET_PEAK, _LOUD_PEAK, _MOST_GAIN = 8_000, 16_000, 40


def louder(pcm: bytes) -> bytes:
    """A whisper or a far microphone, turned up to the level of ordinary
    speech for the speech model. Loud enough audio is left as it is."""
    samples = array("h", pcm[: len(pcm) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    # The peak without the odd click: one in a thousand samples is over it.
    peak = sorted(map(abs, samples))[len(samples) * 999 // 1000] if samples else 0
    if not 0 < peak < _QUIET_PEAK:
        return pcm
    gain = min(_MOST_GAIN, _LOUD_PEAK / peak)
    out = array("h", (max(-32768, min(32767, round(x * gain))) for x in samples))
    if sys.byteorder == "big":
        out.byteswap()
    return out.tobytes()


# [BLANK_AUDIO], [ Silence ], (coughs), (music), *laughs*, ♪ ... ♪
_TAGS = re.compile(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|[♪♫]+")


def clean_transcript(text: str) -> str:
    """The spoken words only; "" when the transcript holds nothing but noise tags."""
    words = _TAGS.sub(" ", text or "")
    if not any(unicodedata.category(ch)[0] in "LN" for ch in words):
        return ""
    return " ".join(words.split())


def _norm(text: str) -> str:
    """Lower case, no punctuation except ' and -, no combining marks (Arabic
    short vowels, decomposed accents), single spaces."""
    s = unicodedata.normalize("NFD", text.replace("’", "'").lower())
    s = "".join(
        " " if unicodedata.category(ch)[0] == "P" and ch not in "'-" else ch
        for ch in s
        if unicodedata.category(ch) != "Mn"
    )
    return " ".join(s.split()).strip(" '-")


_STOP_WORDS = {
    # English
    "stop",
    "stop it",
    "stop now",
    "stop that",
    "stop stop",
    "cancel",
    "cancel that",
    "cancel it",
    "abort",
    "halt",
    "never mind",
    "nevermind",
    "freeze",
    # French
    "arrête",
    "arrete",
    "arrêtez",
    "arretez",
    "arrête-toi",
    "arrête toi",
    "arrête ça",
    "stoppe",
    "annule",
    "annuler",
    # Spanish, Portuguese
    "para",
    "pare",
    "detente",
    "alto",
    "cancela",
    "basta",
    "parar",
    # German
    "stopp",
    "abbrechen",
    "aufhören",
    "hör auf",
    # Arabic (with and without the article and hamza forms)
    "توقف",
    "وقف",
    "قف",
    "أوقف",
    "اوقف",
    "كفى",
    "إلغاء",
    "الغاء",
    "ألغ",
    "الغ",
    # Hindi, Chinese, Japanese, Korean, Russian
    "रुको",
    "बंद करो",
    "रुक जाओ",
    "停",
    "停止",
    "停下",
    "别动",
    "取消",
    "止めて",
    "やめて",
    "ストップ",
    "止まれ",
    "멈춰",
    "그만",
    "정지",
    "стоп",
    "остановись",
    "хватит",
    "отмена",
}
_STOP_WORDS = {_norm(w) for w in _STOP_WORDS}
_POLITE = r"hey|ok|okay|please|freefall|s'il te plait|por favor|bitte|من فضلك"
_LEAD = re.compile(rf"^(?:(?:{_POLITE})\s+)+")
_TRAIL = re.compile(rf"(?:\s+(?:{_POLITE}))+$")


def is_stop(text: str) -> bool:
    s = _norm(clean_transcript(text))
    s = _TRAIL.sub("", _LEAD.sub("", s)).strip()
    if s in _STOP_WORDS:
        return True
    # "stop, stop" / "arrête arrête"
    parts = s.split()
    return len(parts) in (2, 3) and len(set(parts)) == 1 and parts[0] in _STOP_WORDS


# Short things a user of the voice app says to the computer that hold no verb
# the decider knows ("next", "skip the ad", "full screen"): whole utterances.
_SHORT_COMMAND = re.compile(
    r"(?:(?:the )?(?:next|previous|last)(?: (?:one|page|tab|video|song|track|slide))?|"
    r"skip(?: (?:it|this|that|the ads?|ads?|this one|ahead|forward|back|the intro))?|"
    r"(?:exit |leave )?full ?screen|(?:a (?:bit|little) )?(?:louder|quieter|softer|bigger|smaller|faster|slower)|"
    r"(?:un)?mute(?: (?:it|this|that))?|volume (?:up|down)|"
    r"thumbs (?:up|down)|(?:un)?subscribe|(?:un)?like (?:it|this|that|this video|that video|the video)|"
    r"new (?:tab|window|line|paragraph|slide)|refresh|reload|undo(?: (?:it|that))?|redo(?: (?:it|that))?|"
    r"copy|paste|(?:page|scroll) (?:up|down)|(?:keep|stop) scrolling|scroll (?:back|all the way|a (?:bit|little)|further|right) (?:back )?(?:up|down)|"
    r"(?:scroll |go )?(?:all the way |back )?(?:up |down )?to the (?:top|bottom)|(?:a (?:bit|little) )?further (?:up|down)|enter|submit|sign in|log in)"
)
# Said within moments of a request, a few words that point at what it did
# ("the second one", "no, the other one", "only videos") go on with it.
FOLLOW_UP_S = 30.0
_POINTS_BACK = re.compile(
    r"(?:no|not|and|then|now|also|instead|only|just|this|that|the|those|these|another|one|more|less|in|on|from|with|by)\b"
)
_JUST_TALK = re.compile(
    r"\b(?:is|was|are|were|am|be|been|s|re|m|i|you|we|they|he|she|us|them|my|our|his|her|their|think|thought|know|said|"
    r"say|way|did|does|do|has|have|had|will|would|could|funny|nice|great|cool|awesome|wow|good|bad)\b"
)


def is_short_command(text: str, since_request_s: float | None = None) -> bool:
    """A few words that are for the computer though no verb says so. With
    `since_request_s`, the seconds since the last request ended, also the ones
    that only make sense right after it."""
    s = _norm(clean_transcript(text))
    s = _TRAIL.sub("", _LEAD.sub("", s)).strip()
    if _SHORT_COMMAND.fullmatch(s):
        return True
    if since_request_s is None or not 0 <= since_request_s <= FOLLOW_UP_S:
        return False
    return 2 <= len(s.split()) <= 6 and _POINTS_BACK.match(s) is not None and not _JUST_TALK.search(s)


# Spoken answers to a confirmation the app shows ("Send the email?"): an
# always-listening app has no keyboard to press Enter on. Whole utterances
# only; anything longer is a new request, never an answer.
_YES = {
    _norm(w)
    for w in (
        # Not "go", "continue" or "correct": a room says those to itself.
        "yes", "yeah", "yep", "yup", "sure", "ok", "okay", "go ahead", "do it", "confirm", "approve",
        "yes please", "yes do it", "yes go ahead", "go for it", "sounds good", "that's right",
        "send it", "proceed", "allow", "sí", "si", "oui", "ja",
    )
}
_NO = {
    _norm(w)
    for w in (
        "no", "nope", "nah", "don't", "do not", "don't do it", "no don't", "no thanks", "never mind",
        "nevermind", "deny", "refuse", "skip", "skip it", "not now", "wait", "hold on", "no stop",
        "cancel", "cancel it", "non", "nein",
    )
}


def spoken_answer(text: str) -> bool | None:
    """True for a spoken yes ("yes", "go ahead", "do it"), False for a no
    ("no", "cancel", "never mind"), None for anything else."""
    s = _norm(clean_transcript(text))
    s = _TRAIL.sub("", _LEAD.sub("", s)).strip()
    if s in _YES:
        return True
    if s in _NO:
        return False
    return None
