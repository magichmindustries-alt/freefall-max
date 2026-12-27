"""Slide shows, from one sentence."""

import pytest

from freefall.brain import plans, slides
from freefall.brain.slides import Show


@pytest.mark.parametrize(
    "said, show",
    [
        ("Make a slide show about volcanoes", Show("volcanoes")), ("make me a 5 slide presentation about dogs for my class", Show("dogs for my class", 5)),
        ("create a powerpoint about the history of the internet with eight slides", Show("the history of the internet", 8)), ("make 5 slides about cats", Show("cats", 5)),
        ("can you make a presentation in google slides about space?", Show("space", google=True)), ("add another slide about lava", Show("lava", 1, one=True)), ("make a slide show", Show("")),
    ],
)  # fmt: skip
def test_asked_for(said, show):
    assert slides.asks(said) == show


@pytest.mark.parametrize("said", ["slide the window over", "open the presentation", "present it", "add a slide", "how do I make a slide show"])
def test_not_a_new_one(said):
    assert slides.asks(said) is None


def test_what_comes_before_and_after():
    assert plans.parts("Make a slide show about bees and then save it as bees") == ["Make a slide show about bees", "save it as bees"]
    assert plans.parts("open powerpoint and make a presentation about trees") == ["open powerpoint", "make a presentation about trees"]
    whole = "make a slideshow about my summer, with a slide about the beach and one about my grandparents"
    assert plans.parts(whole) == [whole]


def test_the_plan_of_the_model():
    show = Show("bees", 3)
    assert slides.planned("Title: Bees\nSubtitle: Small and busy\nSlide: The Hive\nSlide 2: Honey\nSlide: Too many", show) == ["Bees", "Small and busy", "The Hive", "Honey"]
    assert slides.planned("", show) == ["Bees", ""]
    assert slides.body("- one\n2. two\n* three") == "one\ntwo\nthree"


def test_the_keys():
    assert slides.write("powerpoint", "Bees", "Busy", True) == ["press ctrl+return", 'type "Bees"', "press ctrl+return", 'type "Busy"']
    assert slides.write("powerpoint", "Honey", "a\nb", False)[0] == "press ctrl+m"
    assert slides.lines("start the slide show", "powerpoint", "", []).startswith("press f5")
    assert slides.lines("type my summer as the title", "powerpoint", "", []).splitlines()[-2] == 'type "My summer"'
    assert slides.lines("put a picture on it", "powerpoint", "", []) == slides.lines("open youtube", "powerpoint", "", []) == ""


def test_the_licence_is_theirs():
    assert slides.wants_the_user([("button", "Accept", 1, 1)])
    assert not slides.wants_the_user([("button", "Blank Presentation", 1, 1), ("button", "Accept", 1, 1)])
