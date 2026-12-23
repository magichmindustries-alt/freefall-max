"""Timers, alarms and reminders of the app that listens all the time. The app
rings (`say.later`), since no connection stays open between two requests; the
list is kept here, in one small file, so that a restart does not lose them."""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from ..brain.when import Reminder, clock, day_in_words, length_in_words

FILE_NAME = "reminders.json"
MOST = 50
STILL_RINGS = timedelta(minutes=2)
LATE = timedelta(hours=12)  # one that was missed for longer is only dropped


class Reminders:
    def __init__(self, path: Path):
        self.path = path
        self.set: dict[str, Reminder] = {}
        self.rang: tuple[str, Reminder] | None = None  # the last one
        try:
            for key, r in json.loads(path.read_text(encoding="utf-8")).items():
                self.set[str(key)] = Reminder(str(r["kind"]), datetime.fromisoformat(r["due"]), str(r["what"]), int(r["length"]))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass  # none yet, or one that cannot be read

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".new")
            new.write_text(json.dumps({k: {"kind": r.kind, "due": r.due.isoformat(), "what": r.what, "length": r.length} for k, r in self.set.items()}), encoding="utf-8")
            os.replace(new, self.path)
        except OSError:
            pass  # it still rings while the app runs

    def add(self, r: Reminder, now: datetime) -> str:
        self.over(now)
        while len(self.set) >= MOST:
            del self.set[min(self.set, key=lambda k: self.set[k].due)]
        key = uuid.uuid4().hex[:12]
        self.set[key] = r
        self._save()
        return key

    def over(self, now: datetime | None = None) -> None:
        """Those that have rung are no longer kept."""
        now = now or datetime.now()
        gone = sorted(((k, r) for k, r in self.set.items() if r.due <= now), key=lambda x: x[1].due)
        for key, _ in gone:
            del self.set[key]
        if gone:
            self.rang = gone[-1]
            self._save()

    def rings_now(self, now: datetime) -> str:
        """The one that rang a moment ago: "turn the alarm off"."""
        return self.rang[0] if self.rang and now - self.rang[1].due < STILL_RINGS else ""

    def missed(self, now: datetime) -> list[Reminder]:
        """Due while nothing was running to ring them."""
        return [r for r in self.set.values() if now - LATE < r.due <= now and r.kind != "timer"]

    def forget(self, kind: str, words: str, every: bool) -> list[str]:
        """The ones the words are about, the next one to ring when they name none."""
        named = [w for w in words.lower().split() if w not in ("the", "my", "a", "to", "for", "about")]
        found = [k for k, r in sorted(self.set.items(), key=lambda x: x[1].due) if r.kind == kind or kind == "reminder" and r.kind != "timer"]
        if named:
            found = [k for k in found if all(w in f"{self.set[k].what} {length_in_words(self.set[k].length)}".lower() for w in named)]
        gone = found if every else found[:1]
        for k in gone:
            del self.set[k]
        if gone:
            self._save()
        return gone

    def in_words(self, now: datetime) -> str:
        self.over(now)
        if not self.set:
            return "Nothing is set."

        def one(r: Reminder) -> str:
            if r.kind == "timer":
                left = max(1, round((r.due - now).total_seconds()))
                left = left if left < 300 else round(left / 60) * 60
                return f"{length_in_words(left)} left on the timer{' for ' + r.what if r.what else ''}"
            day = day_in_words(r.due.date(), now)
            return f"{r.what or 'an alarm'} {'' if day == 'today' else day + ' '}at {clock(r.due.time())}"

        said = [one(r) for r in sorted(self.set.values(), key=lambda r: r.due)]
        said = said[:5] + ([f"{len(said) - 5} more"] if len(said) > 5 else [])
        text = said[0] if len(said) == 1 else f"{', '.join(said[:-1])} and {said[-1]}"
        return f"{text[:1].upper()}{text[1:]}."
