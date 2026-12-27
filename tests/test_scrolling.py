"""Scrolling that goes on, however it is said: it used to be one notch."""

import pytest

from freefall.brain import plans, scrolling
from freefall.brain.scrolling import FAST, READING, SLOW


@pytest.mark.parametrize(
    "said",
    [
        "scroll down slowly", "Scroll down the page slowly", "slowly scroll down the page", "Can you slowly scroll down?", "go slowly down the page",
        "scroll down this page a little at a time", "move down the page bit by bit", "scroll down slowly so I can read it", "scroll the page while I read",
        "scroll down at reading speed", "scroll down very slowly please",
    ],
)  # fmt: skip
def test_slowly_goes_on(said):
    want = scrolling.parse(said)
    assert want.on and want.down and want.speed == SLOW and not want.pages
    assert plans.parts(said) == [said]


@pytest.mark.parametrize("said", ["keep scrolling", "keep going down the page", "scroll down and don't stop", "scroll down until I say stop", "autoscroll", "continue scrolling", "start scrolling down", "scroll by itself"])
def test_on_and_on(said):
    want = scrolling.parse(said)
    assert want.on and want.down and want.speed == READING


def test_so_far_and_no_further():
    assert scrolling.parse("scroll down a page slowly") == scrolling.Scroll(True, SLOW, 1.0)
    assert scrolling.parse("scrolldown two pages slowly").pages == 2
    assert scrolling.parse("scroll through the whole page") == scrolling.Scroll(True, FAST, end=True)
    assert scrolling.parse("scroll slowly up to the top") == scrolling.Scroll(False, SLOW, end=True)
    assert scrolling.parse("scroll down until you see the history section").thing == "the history section"
    assert scrolling.parse("scroll down till the comments show up").thing == "the comments"
    assert scrolling.parse("scroll until you reach the bottom").end


@pytest.mark.parametrize(
    "said",
    [
        "scroll down", "scroll up", "scroll down two pages", "scroll to the bottom", "scroll all the way down", "scroll down a little", "go down a bit", "go up",
        "go down the stairs slowly", "how do I scroll slowly", "scroll down to the comments", "scroll down and click history", "go to the next page",
        "keep the page open", "move the window down", "start the video", "page down", "keep going",
    ],
)  # fmt: skip
def test_the_rest_is_not_for_here(said):
    assert scrolling.parse(said) is None


def test_keep_going_after_a_scroll():
    assert scrolling.goes_on("keep going", None) is None
    assert scrolling.goes_on("Keep going please.", (3.0, 0, -360)) == scrolling.Scroll(False, READING, on=True)
    assert scrolling.goes_on("open the second one", (3.0, 0, 360)) is None
