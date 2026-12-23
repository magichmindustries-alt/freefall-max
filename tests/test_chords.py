"""Everyday commands of a computer that need no model: tabs by number, the
size of the text, windows side by side, files, the caret in a text."""

import pytest

from freefall.audio import attention
from freefall.brain import chords, plainly, plans, restraint

BAR = [
    ("field", "Address and search bar", 500, 60),
    ("tab", "Bridge", 100, 20),
    ("tab", "Mail", 300, 20),
    ("tab", "Shop", 500, 20),
    ("button", "Restore", 1800, 20),
]
WEB = plans.Screen(app="chrome", title="Bridge - Wikipedia - Google Chrome", rows=[*BAR, ("link", "River", 400, 300)])
DOC = plans.Screen(app="notepad", title="Untitled - Notepad", typing="document")
FILES = plans.Screen(
    app="explorer",
    title="Documents - File Explorer",
    rows=[
        ("field", "Search Documents", 1500, 60),
        ("treeitem", "Pictures", 100, 300),
        ("row", "Budget.xlsx", 400, 300),
        ("row", "Notes.txt", 400, 330),
        ("button", "Date modified", 700, 200),
    ],
)


def acts(said, screen):
    lines = plans.lines(said, screen)
    return "; ".join(line for line in lines.splitlines() if not line.startswith("done"))


@pytest.mark.parametrize(
    "said, lines",
    [
        ("go to the first tab", "press ctrl+1"),
        ("go to the last tab", "press ctrl+9"),
        ("go to tab five", ""),  # there are three
        ("make the text bigger", "press ctrl+=; press ctrl+="),
        ("normal size", "press ctrl+0"),
        ("put the size back to normal", "press ctrl+0"),
        ("reopen the closed tab", "press ctrl+shift+t"),
        ("oops, i closed the wrong tab, bring it back", "press ctrl+shift+t"),
        ("i closed the tab, bring me some tea", ""),
        ("open a private window", "press ctrl+shift+n"),
        ("search this page for bridges", 'press ctrl+f; type "bridges"; press return'),
        ("right click on river", "click 400 300 right"),
        ("open river in a new tab", "click 400 300 middle"),
        ("open youtube in a new tab", 'press ctrl+t; type "youtube.com"; press return'),
        ("put this window on the left", "press win+left"),
        ("move this window to the right side of the screen", "press win+right"),
        ("print this page", "press ctrl+p"),
        ("press the down arrow three times", "press down; press down; press down"),
        ("move the third one to the left", ""),
        ("find a nice video on this page", ""),
    ],
)
def test_in_a_browser(said, lines):
    assert acts(said, WEB) == lines


@pytest.mark.parametrize(
    "said, lines",
    [
        ("go up two lines", "press up; press up"),
        ("delete the last three words", "press ctrl+end; press ctrl+backspace; press ctrl+backspace; press ctrl+backspace"),
        ("copy this line", "press home; press shift+end; press ctrl+c"),
        ("delete the first line", "press ctrl+home; press shift+end; press backspace; press delete"),
        ("take out the first two words", "press ctrl+home; press ctrl+shift+right; press ctrl+shift+right; press backspace"),
        ("make it bold", "press ctrl+b"),
        ("move it to the left", ""),
        ("write love from Joan on a new line at the bottom", 'press ctrl+end; press return; type "love from Joan"'),
    ],
)
def test_in_a_text(said, lines):
    assert acts(said, DOC) == lines


@pytest.mark.parametrize(
    "said, lines",
    [
        ("rename notes to ideas", 'click 400 330 "Notes.txt"; press f2; type "ideas"; press return'),
        ("delete the budget file", 'click 400 300 "Budget.xlsx"; press delete'),
        ("make a new folder called school", 'press ctrl+shift+n; type "school"; press return'),
        ("go up a folder", "press alt+up"),
        ("sort by date", 'click 700 200 "Date modified"'),
        ("delete pictures", ""),  # a folder at the side, not a file in here
        ("delete everything", 'say "Which files? Tell me their names, one after the other."'),
        ("delete all the files in this folder", 'say "Which files? Tell me their names, one after the other."'),
        ("i want a new folder in here, name it holiday photos", 'press ctrl+shift+n; type "holiday photos"; press return'),
        ("delete the notes document", 'click 400 330 "Notes.txt"; press delete'),
        ("delete this file", 'say "Which one? Say its name."'),  # none was picked
        ("open the budget spreadsheet", 'click 400 300 "Budget.xlsx"'),
    ],
)
def test_with_files(said, lines):
    assert acts(said, FILES) == lines


def test_the_file_that_was_clicked_last_is_this_one():
    s = plans.Screen(app=FILES.app, title=FILES.title, rows=FILES.rows, picked=("Notes.txt", 402, 331))
    assert acts("rename this to ideas", s) == 'click 400 330 "Notes.txt"; press f2; type "ideas"; press return'
    s.picked = ("Letter.docx", 402, 331)
    assert "Which one?" in acts("delete this file", s)


def test_every_window_is_seen_before_it_is_closed():
    s = plans.Screen(app="notepad", title="a - Notepad", rows=[("button", "Close", 1900, 10)])
    assert acts("close all windows", s) == "press alt+f4; look"
    assert acts("close every window", plans.Screen()) == ""  # on the empty desktop that would shut the computer down
    s.rows.append(("button", "Don't save", 900, 600))
    assert acts("close all windows", s) == ""


def test_a_file_that_is_not_in_front_is_searched_for():
    s = plans.Screen(app="notepad", title="a - Notepad", typing="document")
    assert acts("open the budget spreadsheet", s) == 'press win; type "budget"; look'


@pytest.mark.parametrize(
    "said, steps",
    [
        ("Budget spreadsheet. Open it.", ["Open the Budget spreadsheet"]),
        ("Gmail, new tab. Leave this page open.", ["open Gmail in a new tab"]),
        ("Can you make it really big, like the whole screen?", ["Can you make it really big, like the whole screen?"]),
        ("Play the first video and like it", ["Play the first video", "like it"]),
        ("Take this down. Order more boxes by Monday.", ["write Order more boxes by Monday"]),
        ("Put Notepad out of the way for a minute, but whatever you do don't close it, I need it.", ["minimize Notepad"]),
        ("Write happy birthday dad, but don't save it, it's a secret.", ["Write happy birthday dad"]),
        ("write don't close the door", ["write don't close the door"]),
        ("copy budget to the desktop", ["copy the file budget", "open the desktop folder", "paste"]),
        ("can you open my song it's in the downloads folder", ["open the downloads folder", "open my song"]),
    ],
)
def test_the_steps_of_a_request(said, steps):
    assert plans.parts(said) == steps


@pytest.mark.parametrize(
    "said, old, new, do",
    [
        ("Make that ten AM, not nine.", "nine", "ten AM", "change"),
        ("put the word big before dog", "dog", "big", "before"),
        ("Take Anna off the list.", "Anna", "", "off list"),
        ("Rub out the bit that says and ate a hat.", "and ate a hat", "", "delete"),
        ("The vicar moved it. It's a Thursday now, not Wednesday, so put that right.", "Wednesday", "Thursday", "change"),
    ],
)
def test_changes_to_what_is_written(said, old, new, do):
    e = plans.word_edit(said)
    assert (e.old, e.new, e.do) == (old, new, do)


def test_numbers_are_found_either_way():
    assert plans.other_ways("nine") == ["9"] and plans.other_ways("9") == ["nine"]
    assert plans.like_that("ten AM", "9") == "10 AM" and plans.other_ways("milk") == []


def test_a_switch_is_told_not_pressed():
    s = plans.Screen(app="systemsettings", title="Settings", rows=[("button", "Wi-Fi", 590, 157)], on={(590, 157): False})
    said = "My tablet keeps telling me there's no connection. Is the wifi even switched on?"
    assert plans.lines(said, s).startswith('answer "No, the wifi is off."')
    assert restraint.asks(said) and not plainly.worth_asking(said)
    assert not restraint.only_asks("What did he say? I didn't get that, go back a bit")


@pytest.mark.parametrize(
    "said, request_",
    [
        ("Well, I haven't signed it. Put love from Joan on a new line at the bottom.", "Put love from Joan on a new line at the bottom"),
        ("Open notepad. Write hello.", ""),
        ("I have a mug like that. Take it out of there", ""),
    ],
)
def test_a_remark_before_a_request(said, request_):
    assert plainly.after_a_remark(said) == request_


@pytest.mark.parametrize(
    "said, request_",
    [
        ("Close every window, I'm off home.", "Close every window"),
        ("Close this tab, I've read it, and open notepad", ""),
        ("Search for Queen, I want to break free", ""),
        ("Write dear Susan, I'm sorry", ""),
        ("Go back, I want to see the other one", ""),
    ],
)
def test_a_remark_after_a_request(said, request_):
    assert plainly.before_a_remark(said) == request_


def test_keep_it_is_never_thrown_away():
    said = "Close this message but keep it, I'm gonna finish it after school."
    assert plainly.plain(said, "discard this draft", "Gmail, writing an email") == []
    s = plans.Screen(
        app="chrome", title="Inbox - Gmail - Google Chrome", mail=True, rows=[("button", "Discard draft", 1100, 800), ("button", "Save & close", 1200, 460)]
    )
    assert acts("close this draft", s) == 'click 1200 460 "Save & close"'


def test_a_letter_that_is_not_to_be_sent():
    rows = [("field", "To recipients", 900, 500), ("field", "Subject", 900, 530), ("field", "Message Body", 900, 640), ("button", "Send", 800, 800)]
    s = plans.Screen(app="chrome", title="Inbox - Gmail - Google Chrome", rows=rows, mail=True)
    said = "write an email to sam@example.com saying the parcel came, but don't send it yet, I want to read it"
    assert 'type "The parcel came."' in plans.lines(said, s)
    s.ran = ['type "The parcel came."']
    assert acts(said, s) == ""
    s.ran = []
    spoken = plans.lines("Email accounts at example dot com, subject invoice 42, say the payment went out.", s)
    assert 'type "accounts@example.com"' in spoken and 'type "Invoice 42"' in spoken and 'type "The payment went out."' in spoken


@pytest.mark.parametrize("said", ["go to the third tab", "make the text bigger", "close all windows", "put Notepad out of the way for a minute", "snap this window left"])
def test_nobody_says_these_to_a_person(said):
    assert chords.said_to_a_computer(said)


@pytest.mark.parametrize("said", ["close everything", "put your shoes out of the way", "move to the left", "find your brother"])
def test_these_may_be_said_to_a_person(said):
    assert not chords.said_to_a_computer(said)


def test_questions_about_what_is_in_front():
    assert attention.asks_about("There is no connection. Is the wifi even switched on?", "Settings", ["Wi-Fi", "Bluetooth"])
    assert attention.asks_about("How long does this one go on for? I have a pie in the oven.", "Bridges - YouTube - Google Chrome", [])
    assert not attention.asks_about("Is the wifi on?", "Untitled - Notepad", ["File", "Edit"])
    assert not attention.asks_about("How long did it take you?", "Bridges - YouTube - Google Chrome", [])


@pytest.mark.parametrize(
    "said, keys",
    [("do a hundred take away thirty seven on there", "100-37"), ("put seven pounds fifty times six in the calculator", "7.50*6"), ("type 5 times 5", "")],
)
def test_sums_as_people_say_them(said, keys):
    assert restraint.sum_keys(said) == keys


def test_a_sum_inside_a_story():
    said = "There's six of us and it's seven pounds fifty each, so put seven pounds fifty times six in the calculator for me."
    assert restraint.sum_of(restraint.sum_inside(said)) == "7.50 times 6 is 45."


def test_two_windows_side_by_side_are_two_steps():
    assert plans.parts("put notepad on the left and chrome on the right") == ["put notepad on the left", "put chrome on the right"]
    assert plans.parts("put notepad and chrome side by side") == ["put notepad on the left", "put chrome on the right"]
    assert plans.parts("put the milk on the left and the eggs on the right") == ["put the milk on the left and the eggs on the right"]


def test_a_file_is_found_and_opened():
    assert plans.parts("find my essay and open it") == ["open the essay file"]
    assert plans.parts("find my favourite video and open it") != ["open the favourite video file"]


WORD = plans.Screen(app="winword", title="Letter.docx - Word", typing="document")
DOCS = plans.Screen(app="chrome", title="Essay - Google Docs - Google Chrome")
SHEET = plans.Screen(app="chrome", title="Budget - Google Sheets - Google Chrome", rows=[("field", "Name box (Ctrl + J)", 100, 200)])
EXCEL = plans.Screen(app="excel", title="Budget.xlsx - Excel")


@pytest.mark.parametrize(
    "said, screen, lines",
    [
        ("center this", WORD, "press ctrl+e"),
        ("center this", DOCS, "press ctrl+shift+e"),
        ("make it a bulleted list", WORD, "press ctrl+shift+l"),
        ("make it bold", DOCS, "press ctrl+b"),
        ("start a new page", DOCS, "press ctrl+return"),
        ("center this", WEB, ""),
        ("start a new page", WEB, ""),
        ("undo the last three things", DOC, "press ctrl+z; press ctrl+z; press ctrl+z"),
        ("write twenty in b2", EXCEL, 'press ctrl+g; type "B2"; press return; type "20"; press return'),
        ("write milk in b2", SHEET, 'click 100 200 "Name box (Ctrl + J)"; press ctrl+a; type "B2"; press return; type "milk"; press return'),
        ("make the first row bold", EXCEL, 'press ctrl+g; type "1:1"; press return; press ctrl+b'),
        ("write twenty in b2", DOC, ""),
        ("save it as homework", DOC, "press ctrl+shift+s; look"),
        ("save it as c:/windows/x", DOC, ""),
        ("take a screenshot", WEB, "press win+printscreen"),
    ],
)
def test_word_excel_and_docs(said, screen, lines):
    assert acts(said, screen) == lines or not lines and "press" not in acts(said, screen)


def test_a_file_of_that_name_is_not_written_over():
    s = plans.Screen(app="notepad", title="Save as", ran=["press ctrl+shift+s (ok)"], rows=[("text", "This file already exists. Do you want to replace it?", 900, 500)])
    assert acts("save it as homework", s).startswith('say "There is a file called homework already')


def test_the_name_waits_for_the_window_it_goes_in():
    s = plans.Screen(app="notepad", title="Untitled - Notepad", ran=["press ctrl+shift+s (ok)"], typing="document")
    assert plans.lines("save it as homework", s) == plans.WAIT  # not into the text
    box = plans.Screen(app="notepad", title="Save as", ran=["press ctrl+shift+s (ok)"], rows=[("field", "File name:", 500, 700)])
    assert plans.lines("save it as homework", box) == 'type "homework"\npress return\nlook'
    assert plans.lines("save it as homework on my desktop", box) == 'press alt+d\ntype "Desktop"\npress return\nlook'
    box.ran += ["press alt+d (ok)", 'type "Desktop" (ok)', "press return (ok)"]
    assert plans.lines("save it as homework on my desktop", box) == 'press alt+n\npress ctrl+a\ntype "homework"\npress return\nlook'


@pytest.mark.parametrize(
    "said, app, title, lines",
    [
        ("pause the music", "notepad", "Untitled - Notepad", "press playpause"),
        ("next song", "chrome", "Bridge - Wikipedia - Google Chrome", "press nexttrack"),
        ("skip this", "spotify", "Spotify", "press nexttrack"),
        ("skip this", "notepad", "Untitled - Notepad", ""),
        ("next song", "chrome", "Song - YouTube - Google Chrome", ""),  # the page has its own
        ("play my music", "notepad", "Untitled - Notepad", ""),  # which, and where
    ],
)
def test_music(said, app, title, lines):
    assert acts(said, plans.Screen(app=app, title=title)) == lines


def test_each_cell_is_a_step():
    assert plans.parts("put 5 in a1 and 6 in a2") == ["put 5 in a1", "put 6 in a2"]
    assert plans.parts("put milk in the cart and eggs in the basket") == ["put milk in the cart and eggs in the basket"]
