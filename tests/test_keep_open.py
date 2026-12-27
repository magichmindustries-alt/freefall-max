"""What must stay open: Claude, and one tab (brain/keep.py)."""

import json

import pytest

from freefall.brain import keep

THEM = [{"app": "claude"}, {"app": "chrome", "title": "kosel|kotel", "called": "the Kosel tab"}]
KOSEL, OTHER = "Kotel Live - YouTube - Google Chrome", "News - Google Chrome"
BAR = ("combobox", "Address and search bar", 500, 60)
TABS = [("tab", "Kotel Live - YouTube", 150, 18), ("tab", "News", 350, 18), ("button", "Minimize", 1750, 15), ("button", "Restore", 1800, 15), ("button", "Close", 1850, 15), BAR]


def no(verb="press", keys="", app="chrome", window=OTHER, role="", name="", **args):
    return keep.refuses(verb, args, set(keys.split("+")) - {""}, app, window, role, name, TABS, THEM)


@pytest.mark.parametrize("keys", ["option+f4", "control+w", "control+f4", "control+q", "control+shift+w"])
def test_keys_that_close(keys):
    assert no(keys=keys, app="claude", window="Claude") and no(keys=keys, window=KOSEL)
    assert not no(keys=keys, app="notepad", window="a.txt")


def test_another_tab_may_go_but_never_the_window():
    assert not no(keys="control+w") and no(keys="control+w", window="")
    assert no(keys="option+f4") and no(keys="control+shift+w")
    assert no("click", role="button", name="Close", x=1850, y=15)
    assert not no("click", role="button", name="Close", x=430, y=18)
    assert no("click", role="button", name="Close", x=230, y=18)
    assert no("click", role="menuitem", name="Close other tabs", x=300, y=200)
    assert no("click", role="tab", name="Kotel Live - YouTube", x=150, y=18, button="middle")
    assert not no("click", role="tab", name="Kotel Live - YouTube", x=150, y=18)


def test_the_tab_keeps_its_page():
    assert no(keys="control+l", window=KOSEL) and no(keys="option+left", window=KOSEL) and no("type", window=KOSEL, role="combobox", name="Address and search bar", text="cnn.com")
    assert no("click", window=KOSEL, role="link", name="Another video", x=1500, y=500)
    assert not no("click", window=KOSEL, role="button", name="Settings", x=1500, y=800) and not no("click", window=KOSEL, role="button", name="Full screen (f)", x=1500, y=800)
    assert not no(keys="control+l") and not no(keys="control+t", window=KOSEL) and not no(keys="f", window=KOSEL)


def test_the_computer_stays_on():
    assert no("click", app="explorer", window="", role="menuitem", name="Close all windows", x=1, y=1) and no("click", app="StartMenuExperienceHost", name="Shut down", x=1, y=1)
    assert no("type", app="WindowsTerminal", text="taskkill /im claude.exe") and not no("type", app="WindowsTerminal", text="ls")


def test_hands_off():
    them = [{"app": "claude", "touch": False}]
    assert keep.refuses("click", {"x": 1, "y": 1}, set(), "claude.exe", "Claude", "button", "New chat", [], them)
    assert not keep.refuses("click", {"x": 1, "y": 1}, set(), "msedge", "x", "button", "New chat", [], them)


def test_the_file(tmp_path, monkeypatch):
    file = tmp_path / "keep.json"
    monkeypatch.setenv("FREEFALL_KEEP_OPEN", str(file))
    assert keep.entries() == []
    file.write_text(json.dumps(THEM), encoding="utf-8")
    assert keep.entries() == THEM
    file.write_text("{not json", encoding="utf-8")
    assert keep.entries() == THEM  # half written: what was read before still holds
