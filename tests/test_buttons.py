"""Which button is meant: "Copy code" was pressed for "copy", and the last of
four without a word."""

import pytest
from PIL import Image

from freefall.brain import buttons
from freefall.server import icons

CHAT = [
    ("button", "Edit message", 1600, 100), ("button", "Copy code", 1500, 200), ("button", "Copy", 280, 300), ("button", "Share", 340, 300),
    ("button", "Copy code", 1500, 500), ("button", "Copy", 280, 600), ("button", "Share", 340, 600),
]  # fmt: skip
PEOPLE = [row for i, name in enumerate(["Anna Berg", "Ben Cole", "Carla Diaz"]) for row in (("row", name, 300, 200 + 60 * i), ("button", "Copy", 700, 201 + 60 * i), ("button", "Delete", 780, 199 + 60 * i))]


def test_several_of_one_name():
    one, them = buttons.asked("Click the copy button", CHAT)
    assert one is None and them == [CHAT[2], CHAT[5]]
    assert buttons.asked("click copy code", CHAT)[1] == [CHAT[1], CHAT[4]]
    assert buttons.asked("click the edit message button", CHAT)[0] == CHAT[0]
    assert buttons.asked("click the paste button", CHAT) == (None, [])


@pytest.mark.parametrize(
    "said, at",
    [
        ("click the second copy button", 5), ("click the last copy button", 5), ("press the first copy button please", 2), ("click the copy button on the second one", 5),
        ("click the top share button", 3), ("click copy code in the last message", 4),
    ],
)  # fmt: skip
def test_the_number_they_said(said, at):
    assert buttons.asked(said, CHAT)[0] == CHAT[at]


def test_beside_what_they_named():
    assert buttons.asked("click the copy button next to Carla", PEOPLE)[0] == PEOPLE[7]
    assert buttons.asked("click delete for Ben Cole", PEOPLE)[0] == PEOPLE[5]
    one, them = buttons.asked("click the copy button next to David", PEOPLE)
    assert one is None and len(them) == 3


@pytest.mark.parametrize("said, at", [("Two.", 1), ("number three", 2), ("the first one", 0), ("the last one please", -1), ("click the second one", 1), ("2", 1)])
def test_the_answer(said, at):
    them = [PEOPLE[1], PEOPLE[4], PEOPLE[7]]
    assert buttons.said_which(said, them) == them[at]


@pytest.mark.parametrize("said", ["ten", "open notepad", "two sugars in my tea", "scroll down"])
def test_no_answer(said):
    assert buttons.said_which(said, [PEOPLE[1], PEOPLE[4]]) is None


def test_plain_enough_for_the_model():
    assert buttons.plain_click("Click the change button for the payment")
    assert not buttons.plain_click("press on that round picture of whoever made this")
    assert not buttons.plain_click("click copy and then paste it in the note")


def test_the_pictures_on_a_sheet():
    them = [(20 + 40 * i, 30) for i in range(9)]
    assert [len(g) for g in icons.groups(them)] == [5, 4]
    assert sorted(sum(icons.groups(them), [])) == them
    made = icons.sheet(Image.new("RGB", (1280, 720), "white"), them[:5])
    assert (made["width"], made["height"]) == (512, 256) and made["jpeg"][:2] == b"\xff\xd8"
    assert "a trash can" in icons.question("trash can", 3) and "shows" not in icons.question("frobnicate", 3)
