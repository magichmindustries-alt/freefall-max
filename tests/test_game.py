"""Spoken commands in Minecraft."""

import pytest

from freefall import instant
from freefall.brain import game
from freefall.commands import parse_line


def steps(said):
    return game.lines(said).split("\n")


@pytest.mark.parametrize(
    "said", ["walk forward", "walk forward for ten seconds", "keep walking", "run forward and jump", "walk back three steps",
             "strafe left", "sneak", "jump", "jump three times", "look left", "turn around", "look up a bit", "mine",
             "break that block", "chop the tree until I say stop", "attack", "hit it five times", "place a block",
             "open the door", "eat", "open inventory", "close the inventory", "pause the game", "drop it",
             "slot three", "third person", "say hello everyone in chat"],
)
def test_every_line_of_a_game_command_is_a_command(said):
    lines = steps(said)
    assert lines[-1].startswith('done "')
    for line in lines:
        assert type(parse_line(line)).__name__ == "Command", line


def test_what_is_held_is_let_go():
    for said in ("walk forward", "run forward and jump", "mine", "keep mining", "eat", "place"):
        lines = steps(said)
        assert sorted(x[5:] for x in lines if x.startswith("hold ")) == sorted(x[8:] for x in lines if x.startswith("release "))


def test_walking_and_turning():
    assert steps("walk forward")[:3] == ["hold w", "wait 2000", "release w"]
    assert steps("run forward for three seconds")[:2] == ["hold control", "hold w"]
    assert steps("turn around")[:-1] == ["press lookright"] * 12
    assert steps("say Hello There in chat")[4] == 'type "Hello There"'


@pytest.mark.parametrize("said", ["go back", "open youtube", "search for minecraft", "delete the email", "move the file", "what time is it", "open notepad and jump to the end"])
def test_other_requests_are_left_alone(said):
    assert game.lines(said) == ""


def test_only_with_a_game_in_front():
    assert game.is_game("javaw", "Minecraft* 1.21.4") and game.is_game("Minecraft.Windows.exe")
    assert not game.is_game("javaw", "Gradle") and not game.is_game("chrome", "Minecraft - YouTube")
    assert instant.match("press space", platform="windows", app="chrome") is not None
    assert instant.match("jump", platform="windows", app="javaw") is None


def test_a_whole_request_reaches_the_game(monkeypatch):
    """Heard, taken as meant for Freefall, and every line sent: repeated ones
    too."""
    import asyncio

    import test_dictation as d

    def state(after_cmd="c_000000000000"):
        focus = dict(role="window", title="Minecraft", after_cmd=after_cmd)
        return dict(held=[], frontmost_app="javaw", window_title="Minecraft* 1.21.4", pointer=dict(x=60, y=30), ax_focus=focus)

    monkeypatch.setattr(d, "state", state)
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-key")  # no model is asked
    monkeypatch.setattr(d.Session, "names_clicks", property(lambda s: True))  # as with the Windows app
    real = d.Config
    monkeypatch.setattr(d, "Config", lambda **k: real(confirm_for="email", **k))  # as the app is started
    for said, want in (("jump", ["hold space", "wait 120", "release space"]), ("turn around", ["press lookright"] * 12), ("jump three times", None)):
        ran = [x[1] for x in d.run(monkeypatch, [said]) if x[0] == "ran" and not x[1].startswith("done")]
        assert ran == (want or game.lines(said).split("\n")[:-1]), said
