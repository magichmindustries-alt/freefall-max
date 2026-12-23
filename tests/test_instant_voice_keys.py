"""Everyday keyboard chords by voice (copy, paste, save, top of the page,
switch windows...): one chord each, matched without a model, so saying them
is as fast as pressing them. The safety gate still decides each line."""

import pytest

from freefall import instant

WIN = "windows"
MAC = "macos"

CASES = [
    # phrase, Windows keys, macOS keys
    ("copy", ("control", "c"), ("cmd", "c")),
    ("Copy that.", ("control", "c"), ("cmd", "c")),
    ("paste", ("control", "v"), ("cmd", "v")),
    ("paste it please", ("control", "v"), ("cmd", "v")),
    ("cut the selection", ("control", "x"), ("cmd", "x")),
    ("select all", ("control", "a"), ("cmd", "a")),
    ("Select everything", ("control", "a"), ("cmd", "a")),
    ("save", ("control", "s"), ("cmd", "s")),
    ("save the file", ("control", "s"), ("cmd", "s")),
    ("redo", ("control", "y"), ("cmd", "shift", "z")),
    ("Rido.", ("control", "y"), ("cmd", "shift", "z")),  # lfm3-omni's transcript of a lone "Redo."
    ("Go to the bottom,", ("control", "end"), ("cmd", "down")),  # a transcript's trailing comma
    ("scroll to the top", ("control", "home"), ("cmd", "up")),
    ("go to the top of the page", ("control", "home"), ("cmd", "up")),
    ("jump to the bottom", ("control", "end"), ("cmd", "down")),
    ("go to the end of the document", ("control", "end"), ("cmd", "down")),
    ("switch windows", ("alt", "tab"), ("cmd", "tab")),
    ("go back to the last window", ("alt", "tab"), ("cmd", "tab")),
    ("alt tab", ("alt", "tab"), ("cmd", "tab")),
    ("Copiar", ("control", "c"), ("cmd", "c")),
    ("guardar", ("control", "s"), ("cmd", "s")),
]


@pytest.mark.parametrize("text, win, mac", CASES)
def test_everyday_chords_by_voice(text, win, mac):
    got = instant.match(text, platform=WIN, app="notepad")
    assert got is not None and got.kind == "press" and got.keys == win, text
    got = instant.match(text, platform=MAC, app="TextEdit")
    assert got is not None and got.keys == mac, text
    # Each plans as one press line.
    assert instant.plan(instant.match(text, platform=WIN), 1280, 720) == ["press " + "+".join(win)]


def test_windows_only_chords_go_to_the_model_elsewhere():
    assert instant.match("show the desktop", platform=WIN).keys == ("cmd", "d")
    assert instant.match("maximize this window", platform=WIN).keys == ("cmd", "up")
    assert instant.match("show the desktop", platform=MAC) is None
    assert instant.match("maximize", platform="linux") is None


def test_tab_closing_runs_only_in_a_browser():
    assert instant.match("close this tab", platform=WIN, app="chrome").keys == ("control", "w")
    assert instant.match("reopen the closed tab", platform=WIN, app="msedge").keys == ("control", "shift", "t")
    # ctrl+w closes a document or window in other apps: the model decides there.
    assert instant.match("close the tab", platform=WIN, app="notepad") is None
    assert instant.match("close the tab", platform=WIN, app=None) is None


def test_hit_is_press():
    assert instant.match("hit enter", platform=WIN).keys == ("return",)
    assert instant.match("hit the escape key", platform=WIN).keys == ("escape",)


@pytest.mark.parametrize(
    "text",
    [
        "copy this paragraph into an email",  # a task: the model
        "save it as report.docx",
        "paste the link in the chat",
        "select all the photos from yesterday",
        "go to the top of the inbox and open the first email",
        "switch to Chrome",  # a named app: the model (or open)
        "save me a seat",
    ],
)
def test_longer_requests_still_go_to_the_model(text):
    assert instant.match(text, platform=WIN, app="chrome") is None


@pytest.mark.parametrize(
    "text",
    ["Clear the drawings.", "erase all the drawings", "remove the marks from the screen", "get rid of the doodles",
     "wipe my annotations", "clear the ink"],
)
def test_clearing_the_drawings_needs_no_model(text):
    intent = instant.match(text, platform="windows")
    assert intent is not None and intent.kind == "draw"
    assert instant.plan(intent, 1280, 720) == ["clear"]


@pytest.mark.parametrize("text", ["clear my screen", "clear the cache", "delete that file", "erase that"])
def test_other_clearing_goes_to_the_model(text):
    assert instant.match(text, platform="windows") is None
