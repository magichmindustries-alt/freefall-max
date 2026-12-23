"""The voice app on Windows does what was asked, once, and stops
(brain/restraint.py); and it hears people out (audio/attention.py)."""

import pytest

from freefall.audio import attention
from freefall.brain import restraint
from freefall.commands import split_name

VIDEO = [
    ("combobox", "Search", 640, 104),
    ("picture link", "Studio Kwix", 42, 770),
    ("link", "Studio Kwix", 120, 760),
    ("button", "Subscribe to Studio Kwix.", 330, 770),
    ("button", "like this video along with 2,318 other people", 700, 770),
    ("button", "Pause (k)", 40, 690),
]


@pytest.mark.parametrize(
    "name, task",
    [
        ("Subscribe to Studio Kwix.", "click the channel logo"),
        ("Subscribe", "go to the channel"),
        ("like this video along with 2,318 other people", "pause the video"),
        ("Buy Now", "open the blue mug"),
        ("Delete", "open the first email"),
        ("Send (Ctrl-Enter)", "open the first email"),
    ],
)
def test_a_button_that_commits_the_user_is_pressed_only_when_asked(name, task):
    assert restraint.not_asked(name, task)


@pytest.mark.parametrize(
    "name, task",
    [
        ("Subscribe to Studio Kwix.", "subscribe to this channel"),
        ("like this video along with 2,318 other people", "like the video"),
        ("Studio Kwix", "click the channel logo"),
        ("Send (Ctrl-Enter)", "tell Dana I will be there at seven"),
        ("Search", "search for cute cats"),
    ],
)
def test_what_was_asked_for_is_pressed(name, task):
    assert not restraint.not_asked(name, task)


@pytest.mark.parametrize("task", ["click the channel logo", "search for bread and butter", "open notepad", "mute it"])
def test_one_request_is_one_step(task):
    assert restraint.one_step(task)


@pytest.mark.parametrize(
    "task", ["open the channel and subscribe", "open notepad and write call Dana", "reply to Dana that I'm coming"]
)
def test_a_request_with_more_parts_is_not(task):
    assert not restraint.one_step(task)


def test_the_name_goes_where_the_button_is():
    assert restraint.place(VIDEO, "Studio Kwix", (42, 683))[2:] == (42, 770)
    assert restraint.place(VIDEO, "Nothing here", (42, 683)) is None
    # The words are the quoted ones; what kind of thing it is comes after.
    assert split_name('click 42 683 "Studio Kwix" picture link') == ("click 42 683", "Studio Kwix")
    assert split_name('click 510 57 "Search" field')[1] == "Search"


def test_the_one_thing_named_word_for_word_needs_no_model():
    assert restraint.direct("mute the video", [("button", "Mute (m)", 90, 690), *VIDEO])[1] == "Mute (m)"
    assert restraint.direct("click the thing on the left", VIDEO) is None


def test_a_search_goes_in_the_sites_own_box():
    rows = [("field", "Address and search bar", 510, 57), *VIDEO]
    assert restraint.search_box(rows, "search for llt videos")[:2] == ("combobox", "Search")


@pytest.mark.parametrize(
    "task, said",
    [
        ("what is 12 times 7", "12 times 7 is 84."),
        ("What's 1,200 divided by 8?", "1,200 divided by 8 is 150."),
        ("how much is 20 percent of 50", "20 percent of 50 is 10."),
        ("what is 5 divided by 0", "You cannot divide by zero."),
        ("what is the time", ""),
        ("open the calculator", ""),
    ],
)
def test_a_plain_sum_is_worked_out_not_guessed(task, said):
    assert restraint.sum_of(task) == said


def test_a_number_is_set_by_counting():
    rows = [
        ("button", "Decrease quantity by one", 758, 273),
        ("text", "1", 778, 273),
        ("button", "Increase quantity by one", 797, 273),
        ("text", "$12.50", 780, 200),
    ]
    up = 'click 797 273 "Increase quantity by one"'
    assert restraint.set_to("set the quantity to three", rows).splitlines()[:-1] == [up, up]
    assert restraint.set_to("set the quantity to one", rows).startswith("done")
    assert restraint.set_to("set the quantity to three", rows[:1]) == ""
    assert restraint.set_to("set a timer to three", []) == ""


def test_an_app_that_is_in_front_is_open_already():
    title = "How bridges are built - YouTube - Google Chrome"
    assert restraint.open_already("open chrome", "chrome", title) == "Chrome"
    assert restraint.open_already("open notepad", "chrome", title) == ""
    assert restraint.open_already("open the calculator", "", "") == ""


def test_an_icon_of_the_desktop_takes_a_double_click():
    assert restraint.opens_file("open chrome", "", "row")
    assert restraint.opens_file("please open the homework folder", "explorer", "row")
    assert not restraint.opens_file("open chrome", "chrome", "row")
    assert not restraint.opens_file("click the homework folder", "explorer", "row")
    assert not restraint.opens_file("open chrome", "explorer", "button")


def test_the_words_asked_for_are_written_once():
    assert restraint.wrote_it("open notepad and write call Dana at five", "call Dana at five")
    assert not restraint.wrote_it("open notepad and write call Dana at five", "notepad")
    assert not restraint.wrote_it("send an email to Noa and write happy birthday", "happy birthday")


# ------------------------------------------------------------------ listening


@pytest.mark.parametrize("text", ["Freefall?", "Hey, Freefall.", "Free fall!", "Are you there?", "Three fall."])
def test_its_name_alone_is_a_call(text):
    assert attention.is_call(text)


@pytest.mark.parametrize("text", ["Hey Freefall, open notepad", "I love falling asleep", "free food for all"])
def test_a_request_or_talk_is_no_call(text):
    assert not attention.is_call(text)


def test_the_name_is_not_part_of_the_request():
    assert attention.without_name("Hey Freefall, open notepad") == "Open notepad"
    assert attention.without_name("open notepad, Freefall") == "Open notepad"
    assert attention.without_name("open notepad") == "open notepad"


@pytest.mark.parametrize("text", ["Search for", "Write", "Right.", "Send an email to Noa and", "I want you to", "Go to,"])
def test_a_sentence_that_hangs_gets_more_time(text):
    assert attention.hangs(text)


@pytest.mark.parametrize("text", ["Search for cats.", "Open notepad", "Click that", "Zoom in", "How are you?"])
def test_a_whole_sentence_does_not(text):
    assert not attention.hangs(text)


@pytest.mark.parametrize("text", ["Mute it.", "Open the calculator", "Scroll down", "Close this tab", "go back"])
def test_a_short_whole_command_starts_in_its_pause(text):
    assert attention.quick(text)


@pytest.mark.parametrize("text", ["Click the channel", "Close this", "Click subscribe", "Save it", "Open", "Go to Google"])
def test_a_command_that_may_go_on_waits(text):
    assert not attention.quick(text)


def test_its_own_voice_is_left_out_and_the_users_words_are_kept():
    spoken = ["I opened Notepad and wrote that down.", "Done."]
    assert attention.without_echo("I opened notepad and wrote that down", spoken) == ""
    assert attention.without_echo("Done.", spoken) == ""
    assert attention.without_echo("I opened Notepad and wrote that down. Now save it.", spoken) == "Now save it."
    assert attention.without_echo("Open the calculator", spoken) == "Open the calculator"


def test_write_is_not_heard_as_right():
    assert attention.as_said("Right, call Dana at five.") == "Write call Dana at five."
    assert attention.as_said("Right click the file") == "Right click the file"
