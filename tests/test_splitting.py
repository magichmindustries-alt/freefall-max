"""Long requests, one step after the other. The model only says where to cut:
the words stay the user's."""

import pytest

from freefall.brain import plans, splitting


def cut(said, *lines):
    return splitting.steps(said, "\n".join(lines))


def test_the_steps_of_a_long_request():
    said = "reply that I will be there at seven, then go back to the inbox, delete the one from the bank and open the one about photos."
    assert splitting.worth(said)
    assert cut(said, "Reply that I will be there at seven", "Go back to the inbox", "Delete the email from the bank", "Open the one about photos") == [
        "reply that I will be there at seven", "go back to the inbox", "delete the one from the bank", "open the one about photos",
    ]  # fmt: skip


@pytest.mark.parametrize(
    "said, lines",
    [
        ("Tell Dana I'm on my way and open the door", ["Tell Dana I'm on my way", "open the door"]),
        ("Email joe@example.com that the parcel came and open it when you get home", ["Email joe@example.com that the parcel came", "open it when you get home"]),
        ("look up bridges, copy the first paragraph and close it", ["look up bridges", "delete the disk", "close it"]),
        ("Search for how to open and close a file in python", ["Search for how to open and close a file in python"]),
        ("look up bridges, copy the first paragraph and close it", []),
    ],
)
def test_left_whole(said, lines):
    assert cut(said, *lines) == []


def test_a_text_and_what_is_done_with_it():
    assert cut("write a poem about the sea, save it as sea and close Notepad", "write a poem about the sea", "save it as sea", "close Notepad") == ["write a poem about the sea", "save it as sea", "close Notepad"]
    said = "tell him thanks for the pictures, go back to the inbox and archive the one from the library"
    assert cut(said, "tell him thanks for the pictures", "go back to the inbox", "archive the email from the library") == ["tell him thanks for the pictures", "go back to the inbox", "archive the one from the library"]


def test_short_ones_are_not_asked_about():
    for said in ("open notepad", "oh nice, let me see who makes these, open their page", "click the copy button", "what is the capital of France"):
        assert not splitting.worth(said), said


def test_nothing_hangs_on_to_a_step():
    assert plans.parts("Like it, make it full screen and then after that go to the channel.")[-2:] == ["make it full screen", "go to the channel."]
