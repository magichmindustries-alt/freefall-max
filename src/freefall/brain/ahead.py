"""Thinking while the user finishes: the first reply of the model, asked for
in the quiet after the last word, before it is sure that it was the last.

An always-listening app waits most of a second of quiet before it says that
an utterance is over. What was said is known well before that, so the model
is asked in that time, and nothing it answers runs. When the quiet holds and
the request turns out to be just that, on a screen that says the same, its
reply is there already. When they talk on, or the screen reads otherwise, it
is dropped and the model is asked as always.

Only for a model on this computer: words that may not be meant for Freefall
never leave it, and a dropped question costs nothing.
"""

from __future__ import annotations

import asyncio
import time

# After this the screen may have changed in ways its words do not tell.
GOOD_FOR_S = 6.0


class Ahead:
    """One question asked early, and the reply as far as it is there."""

    def __init__(self, provider, messages, images, max_tokens: int):
        self.provider, self.key, self.at = provider, words_of(messages), time.monotonic()
        self._chunks: list = []
        self._more, self._over, self._error = asyncio.Event(), False, None
        self._task = asyncio.ensure_future(self._read(provider.stream(messages, images=images, max_tokens=max_tokens)))

    async def _read(self, stream) -> None:
        try:
            async for chunk in stream:
                self._chunks.append(chunk)
                self._more.set()
        except Exception as exc:
            self._error = exc
        finally:
            self._over = True
            self._more.set()

    def fits(self, messages) -> bool:
        return self._error is None and time.monotonic() - self.at < GOOD_FOR_S and words_of(messages) == self.key

    async def reply(self):
        """The whole reply, from its first word on."""
        i = 0
        while True:
            while i < len(self._chunks):
                yield self._chunks[i]
                i += 1
            if self._over:
                if self._error is not None:
                    raise self._error
                return
            self._more.clear()
            await self._more.wait()

    async def drop(self) -> None:
        """Take the question back: the model is free for the next one."""
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)


def words_of(messages) -> tuple:
    return tuple((m.role, m.content) for m in messages)


class AheadProvider:
    """The planner's provider, whose first reply may be there already."""

    def __init__(self, provider, ahead: Ahead):
        self._provider, self._ahead = provider, ahead

    def __getattr__(self, name):
        return getattr(self._provider, name)

    async def stream(self, messages, images=None, max_tokens=1024, **more):
        ahead = self._ahead
        if ahead is not None and len(messages) > 1 and words_of(messages[:1]) != ahead.key[:1]:
            ahead = None  # a question of another kind: the early reply is still to be used
        else:
            self._ahead = None
        if ahead is not None and ahead.fits(messages):
            self._provider = ahead.provider  # its timing is the one that counts
            async for chunk in ahead.reply():
                yield chunk
            return
        if ahead is not None:
            await ahead.drop()
        async for chunk in self._provider.stream(messages, images=images, max_tokens=max_tokens, **more):
            yield chunk
