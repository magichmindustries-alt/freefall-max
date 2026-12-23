"""Changes to the open text that the model writes out, and "at three, no, at four"."""

import asyncio

import pytest

from freefall.brain import plans, rewrite

LIST = "Milk\nEggs\nBread"
LETTER = "Dear Mrs Bell,\nWe come on Saturday, at ten. The train gets in at ten.\nJoan and Peter"


class Page:
    """A text field that does what the lines say."""

    def __init__(self, text, hidden=()):
        self.text, self.at, self.hidden = text, len(text), hidden

    async def find(self, words):
        # Where a letter stands is its index: x1 the start, x2 the end.
        return [dict(x1=i * 100, y1=1, x2=(i + len(words)) * 100, y2=1) for i in rewrite._whole(self.text, words) if words not in self.hidden]

    def run(self, lines):
        for line in lines.split("\n"):
            verb, _, rest = line.partition(" ")
            if verb == "click":
                self.at = round(int(rest.split()[0]) / 100 + 0.4)
            elif verb == "type":
                new = rest[1:-1].replace("\\n", "\n").replace('\\"', '"')
                if self.at < 0:
                    self.text, self.at = "", 0
                self.text = self.text[: self.at] + new + self.text[self.at :]
                self.at += len(new)
            elif rest == "backspace":
                self.text, self.at = self.text[: self.at - 1] + self.text[self.at :], self.at - 1
            elif rest in ("ctrl+home", "ctrl+end"):
                self.at = 0 if "home" in rest else len(self.text)
            elif rest == "ctrl+a":
                self.at = -1
            else:
                raise AssertionError(line)
        return self.text


@pytest.mark.parametrize("old, new", [
    (LIST, "Saturday shopping\n" + LIST),
    (LIST, "Bread\nMilk\nEggs"),
    (LIST, "Milk\nBread"),
    (LIST, "Milk\nEggs"),
    (LIST, "Eggs\nBread"),
    (LIST, "1. Milk\n2. Eggs\n3. Bread"),
    (LIST, "Milk, Eggs, Bread"),
    (LIST, "Milk\nEggs\nHam\nBread"),
    (LETTER, LETTER.replace("Saturday", "Sunday")),
    (LETTER, LETTER.replace("in at ten", "in at eleven")),
    (LETTER, LETTER.replace(" The train gets in at ten.", "")),
    (LETTER, LETTER.replace(" and Peter", "")),
    (LETTER, LETTER.replace("Dear", "DEAR").replace("ten.\n", "ten.\n\nLove,\n")),
    ("Are you coming on Friday.", "Are you coming on Friday?"),
    ("", "See you at five"),
])  # fmt: skip
def test_only_what_differs_is_typed(old, new):
    page = Page(old)
    lines = asyncio.run(rewrite.lines(old, new, page.find, whole=False))
    assert lines and "ctrl+a" not in lines
    assert page.run(lines) == new


def test_a_text_that_is_partly_out_of_sight_is_written_out_again_or_left():
    old = LETTER
    new = LETTER.replace("Saturday", "Sunday")
    hidden = [w for w, _, _ in rewrite.beside(old, old.index("Saturday,") + len("Saturday"))]
    page = Page(old, hidden)
    assert asyncio.run(rewrite.lines(old, new, page.find, whole=False)) == ""
    assert page.run(asyncio.run(rewrite.lines(old, new, page.find, whole=True))) == new


@pytest.mark.parametrize("said, old, reply, want", [
    ("put a title above it, Saturday shopping", LIST, "Saturday shopping\n" + LIST, True),
    ("number those", LIST, "1. Milk\n2. Eggs\n3. Bread", True),
    ("the milk's done, take it off", LIST, "Eggs\nBread", True),
    ("that wants a capital", "hello", "Hello", True),
    ("make it more polite", "Come at ten.", "Could you please come at ten?", True),
    ("put a title above it", LIST, LIST, False),  # nothing changed
    ("I want to watch something", LIST, "NO", False),
    ("put a title above it", LIST, "Groceries for the week\n" + LIST, False),  # the model's own words
    ("add jam", LIST, "Milk\nJam", False),  # and two that nobody took off
    ("The sofa men rang, it's Tuesday now, not Monday. Change that in here", "The sofa is coming on Monday morning.", "The sofa men rang, it's Tuesday now, not Monday.", False),
    ("Take this down for me, my hands are wet. The man came at ten.", "", "Take this down for me, my hands are wet. The man came at ten.", "The man came at ten."),
])  # fmt: skip
def test_what_the_model_wrote_is_held_against_the_words(said, old, reply, want):
    got = rewrite.fair(said, old, reply)
    assert got == (reply if want is True else want or "")


@pytest.mark.parametrize("said, reply, want", [
    ("Rename the list to Summer books. No, sorry, Holiday books.", "Rename the list to Holiday books.", True),
    ("Write, the party starts at three, no, half past three.", "Write, the party starts at half past three.", True),
    ("Go to the second tab, no, the third", "Go to the third tab.", True),
    ("Write back see you on Monday sorry I mean Tuesday", "Write back see you on Tuesday", True),
    ("Rename the list to Summer books. No, sorry, Holiday books.", "Rename the list to Winter books.", False),
    ("Rename the list to Summer books. No, sorry, Holiday books.", "Holiday", False),
])  # fmt: skip
def test_what_they_took_back_is_left_out(said, reply, want):
    assert rewrite.puts_right(said)
    assert rewrite.meant(said, reply) == (reply if want else said)


@pytest.mark.parametrize("said", [
    "Tell Anna no, I can't come", "Write, she said no, it's too late", "Reply sorry I missed you", "Open the calculator and do two times three",
    "Write my name is Sam, no more, no less", "Actually open YouTube",
])  # fmt: skip
def test_a_no_that_takes_nothing_back(said):
    assert not rewrite.puts_right(said)


def test_a_mail_they_want_to_send_themselves():
    steps = plans.parts("Write to hr@example.com that I'm off sick today, but hang on to it, I'll press send myself once I've had a look.")
    assert steps == ["Write to hr@example.com that I'm off sick today, don't send it"]
    assert plans.parts("Email dan@example.com that the parcel is late") == ["Email dan@example.com that the parcel is late"]
