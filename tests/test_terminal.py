"""Commands said in plain words, for a terminal the user asked for."""

import pytest

from freefall.brain import plans, terminal
from freefall.safety.gate import windows_deny


@pytest.mark.parametrize(
    "said, what, app",
    [
        ("run git status in the terminal", "git status", "terminal"), ("in the command prompt, list the files", "list the files", "command prompt"),
        ("use powershell to show how much space is left", "show how much space is left", "powershell"), ("run ipconfig", "ipconfig", ""),
        ("run python dash dash version", "python dash dash version", ""), ("run the command npm install express", "npm install express", ""),
    ],
)  # fmt: skip
def test_asked_for(said, what, app):
    assert terminal.asks(said) == terminal.Ask(what, app)


@pytest.mark.parametrize("said", ["open the terminal", "run the shop", "start the timer", "type hello", "run a bath", "what is a terminal", "run it back"])
def test_not_asked_for(said):
    assert terminal.asks(said) is None


@pytest.mark.parametrize(
    "said, command",
    [
        ("list the files", "ls"), ("go to my documents folder", "cd ~\\Documents"), ("go to my downloads", "cd ~\\Downloads"), ("what's my IP address", "ipconfig"), ("I P config", "ipconfig"),
        ("make a folder called my test", 'mkdir "my test"'), ("go to the freefall folder", "cd freefall"), ("clear the screen", "cls"), ("go up a folder", "cd .."),
        ("show me how much space is left on the disk", "Get-Volume"),
    ],
)  # fmt: skip
def test_every_day(said, command):
    assert terminal.common(terminal.for_it(said), "powershell") == command


def test_the_old_prompt_has_its_own():
    assert terminal.common("list the files", "cmd") == "dir"
    assert terminal.shell("windowsterminal", "Command Prompt") == "cmd" and terminal.shell("windowsterminal", "Windows PowerShell") == "powershell" and terminal.shell("mintty", "MINGW64:/c") == "bash"


@pytest.mark.parametrize(
    "said, typed",
    [
        ("ping google dot com", "ping google.com"), ("get status", "git status"), ("python dash dash version", "python --version"), ("run python app dot py", "python app.py"),
        ("npm install express", "npm install express"), ("git commit with the message fixed it", ""), ("show me the biggest files", ""),
    ],
)  # fmt: skip
def test_said_the_way_it_is_typed(said, typed):
    assert terminal.dictated(terminal.for_it(said)) == typed


@pytest.mark.parametrize("said", ["open youtube", "open notepad", "go to youtube", "close this window", "scroll down", "click the second one"])
def test_something_else(said):
    assert terminal.for_it(said) == ""


def test_what_runs_by_itself():
    for command in ("ls", "Get-Process | Sort-Object CPU -Descending | Select-Object -First 5", 'git commit -m "a > b"', "mkdir test", "npm run dev", "git push"):
        assert terminal.runs_at_once(command), command
    for command in ("git push --force", "git reset --hard", "ren a b", "echo hi > a.txt", "winget install vlc", "Set-ExecutionPolicy Bypass", "Move-Item a b", "Clear-RecycleBin", "ls; git clean -fd", "git branch -D x"):
        assert not terminal.runs_at_once(command), command
    assert windows_deny("Remove-Item notes.txt") and windows_deny("rm -r x")


def test_the_answer_of_the_model():
    assert terminal.command_of("```powershell\nGet-Date\n```") == "Get-Date"
    assert terminal.command_of("NONE") == "" and terminal.command_of("PS> ls") == "ls"


def test_it_is_an_app():
    assert plans.parts("open powershell") == ["open powershell"] and "powershell" in plans.APPS
    assert terminal.OPENS_AND.fullmatch("open powershell and run ipconfig")["what"] == "run ipconfig"
