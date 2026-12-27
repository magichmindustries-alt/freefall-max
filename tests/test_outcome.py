"""Whether it worked, told from the screen (brain/outcome.py)."""

import pytest

from freefall.brain import outcome
from freefall.brain.plans import Screen

VIDEO = [("button", "Pause (k)", 100, 600), ("button", "Mute (m)", 150, 600), ("button", "Settings", 700, 600), ("button", "Full screen (f)", 800, 600)]
YT = Screen(app="msedge", title="Rain - YouTube - Personal - Microsoft\u200b Edge", rows=VIDEO, windows=[("notepad", "a.txt - Notepad")])


def now(task, before, **after):
    w = outcome.want(task, before)
    return w and outcome.came_true(w, Screen(**{"app": before.app, "title": before.title, "rows": before.rows, "windows": before.windows, **after}), before.title)


def test_full_screen():
    big = [("button", "Exit full screen (f)", 800, 600)]
    assert now("make it full screen", YT) is False and now("make it full screen", YT, rows=big) is True and now("exit full screen", YT, rows=big) is False
    assert now("full screen", YT, rows=[("button", "OK", 1, 1)]) is None


def test_quality():
    ran = ['click 792 590 "Quality Auto (720p)" (ok)', 'click 809 430 "720p" (ok)']
    assert now("set the quality to 720p", YT, ran=['click 1 1 "Settings" (ok)']) is False
    assert now("set the quality to 720p", YT, ran=ran[:1]) is False
    assert now("set the quality to 720p", YT, ran=ran) is True
    assert now("set the quality to 720p", YT, ran=ran, rows=[*VIDEO, ("menuitem", "720p", 1, 1)]) is False


def test_the_button_says_it():
    assert now("pause", YT) is False and now("pause it", YT, rows=[("button", "Play (k)", 1, 1)]) is True and now("mute", YT, rows=[("button", "Unmute (m)", 1, 1)]) is True
    assert outcome.want("play some jazz", YT) is None


@pytest.mark.parametrize("said, app, title, ok", [
    ("open notepad", "notepad", "Untitled - Notepad", True), ("open the calculator", "explorer", "", False), ("go to wikipedia", "msedge", "Wikipedia - Personal - Microsoft\u200b Edge", True),
    ("go to wikipedia", "msedge", "Rain - YouTube - Personal - Microsoft\u200b Edge", False), ("go to wikipedia", "msedge", "New tab - Personal - Microsoft\u200b Edge", False), ("go to gmail", "msedge", "Sign in - Personal - Microsoft\u200b Edge", None),
])  # fmt: skip
def test_opened(said, app, title, ok):
    assert now(said, YT, app=app, title=title, windows=[]) is ok


def test_closed():
    assert now("close notepad", YT, windows=[]) is True and now("close notepad", YT) is False
    assert now("close notepad", YT, app="notepad", rows=[("button", "Don't save", 1, 1)]) is None


def test_switches():
    row = [("switch", "Dark mode", 5, 5)]
    assert now("turn on dark mode", YT, rows=row, on={(5, 5): True}) is True and now("turn on dark mode", YT, rows=row, on={(5, 5): False}) is False


@pytest.mark.parametrize("said", ["write a poem", "click copy", "scroll down", "what time is it", "open the second one", "close this tab", "send it"])
def test_what_cannot_be_told(said):
    assert outcome.want(said, YT) is None


def led(ran, before, **after):
    w = outcome.after(ran, before)
    return w and outcome.shows(w, Screen(**{"app": before.app, "title": before.title, "rows": before.rows, **after}), before)


def test_what_the_lines_led_to():
    tabs = Screen(app="chrome", title="News - Google Chrome", rows=[("tab", "Rain - YouTube", 100, 13), ("tab", "News", 300, 13), ("combobox", "Search", 500, 80)])
    go = ["click 100 13 left (ok)"]
    assert led(go, tabs) is False and led(go, tabs, title="Rain - YouTube - Google Chrome") is True
    files = Screen(app="explorer", title="play - File Explorer", rows=[("row", "Homework", 372, 150)])
    assert outcome.after(["double 372 150 (ok)"], files) is None  # a slow program is no reason to open it twice
    new = ["press ctrl+shift+n (ok)", 'type "Science" (ok)', "press return (ok)"]
    assert led(new, files) is False and led(new, files, rows=[("row", "Science", 1, 1)]) is True and not outcome.after(new, files).again
    search = ['click 500 80 "Search" (ok)', 'type "blue whales" (ok)', "press return (ok)"]
    assert led(search, tabs) is False and led(search, tabs, title="blue whales - Shop - Google Chrome") is True
    assert led(search, tabs, rows=[*tabs.rows, ("link", "Whale", 100, 100)]) is True  # the title never changes there
    assert outcome.after(["scroll 5 5 0 300 (ok)"], tabs) is None and outcome.after([], tabs) is None


def test_play_it_after_a_search_is_the_first_video():
    from freefall.brain import plans

    steps = plans.parts("open youtube and find a video about how volcanoes work, play it, and turn on the captions")
    assert steps[-2:] == ["play the first video", "turn on the captions"]
    assert "play the first video" not in plans.parts("open spotify and play it")


def test_a_video_that_was_pressed_has_to_open():
    page = Screen(app="chrome", title="how volcanoes work - YouTube - Google Chrome", rows=[("link", "Volcanic eruption explained - Steven Anderson 5 minutes, 34 seconds", 600, 300)])
    go = ["click 600 300 left (ok)"]
    assert led(go, page) is False
    assert led(go, page, title="Volcanic eruption explained - Steven Anderson - YouTube - Google Chrome") is True


def test_full_screen_in_a_program_without_it():
    from freefall.brain import plans

    calc = Screen(app="applicationframehost", title="Calculator", rows=[("button", n, 9, i) for i, n in enumerate(("One", "Two", "Three", "Clear all history"))])
    assert plans.lines("make it full screen", calc).startswith("press win+up")
    assert outcome.want("make it full screen", calc) is None


def test_a_mail_that_is_kept_back_is_written_all_the_same():
    from freefall.brain import restraint

    task = "Write to hr@example.com that I'm off sick today, don't send it"
    assert restraint.not_asked("✎ Compose", task) == "" and restraint.not_asked("Send", task)


def test_a_chrome_with_profiles_comes_back_and_no_second_one_starts():
    from freefall.brain import plans

    bar = [("taskbar", "Google Chrome pinned", 259, 704), ("taskbar", "Work - Chrome - 1 running window", 670, 704)]
    s = Screen(app="notepad", title="x - Notepad", rows=bar, windows=[("chrome", "News - Google Chrome")])
    assert "click 670 704" in plans.lines("switch to chrome", s)
    assert "click 259 704" in plans.lines("switch to chrome", Screen(app="notepad", title="x - Notepad", rows=bar[:1]))


def test_a_tab_by_most_of_its_words():
    from freefall.brain import plans

    tabs = [("tab", "Live run", 100, 13), ("tab", "EarthCam Live: Western Wall (Jerusalem, Israel) - YouTube - Audio playing", 300, 13), ("tab", "News", 500, 13)]
    s = Screen(app="chrome", title="News - Google Chrome", rows=[*tabs, ("field", "Address and search bar", 500, 40)])
    for q in ("go to the earthcam kosel live youtube tab", "go to the kosel tab"):
        assert plans.lines(q, s).startswith("click 300 13"), q
    assert plans.lines("close the kosel tab", s) == "" and plans.lines("go to the cooking tab", s) == ""


def test_go_into_a_program():
    from freefall.brain import plans

    calc = Screen(app="applicationframehost", title="Calculator", rows=[("taskbar", "Work - Chrome - 1 running window", 670, 704)], windows=[("chrome", "News - Google Chrome")])
    assert "click 670 704" in plans.lines("go into chrome", calc)
