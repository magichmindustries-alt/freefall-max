"""The mouse and the keyboard themselves, said aloud: "double click the
budget", "hold shift and press end", "put the cursor after cat"."""

import dataclasses

import pytest

from freefall import instant
from freefall.brain import chords, plans, restraint, rewrite
from freefall.brain.plans import Screen, lines
from freefall.safety import email_only

FILES = Screen(app="explorer", title="Documents - File Explorer", rows=[("row", "Budget.xlsx", 400, 200), ("row", "Letter.docx", 400, 230), ("row", "Song.mp3", 400, 260)])
PAGE = [
    ("field", "Address and search bar", 700, 60),
    ("button", "Guide", 60, 110),
    ("combobox", "Search", 900, 110),
    ("button", "Notifications", 1800, 110),
    ("button", "Settings", 1850, 110),
    ("link", "A tour of Mars 12 minutes", 500, 400),
    ("link", "Piano for beginners 9 minutes", 500, 700),
]
YT = Screen(app="chrome", title="YouTube - Google Chrome", rows=PAGE)


@pytest.mark.parametrize(
    "said, keys",
    [
        ("press the windows key", ("cmd",)),
        ("press windows d", ("cmd", "d")),
        ("press control and a", ("control", "a")),
        ("press control plus a", ("control", "a")),
        ("hold shift and press end", ("shift", "end")),
        ("hold down control and hit c", ("control", "c")),
        ("press page down", ("pagedown",)),
        ("press the space bar", ("space",)),
        ("press the up arrow", ("up",)),
        ("press the volume up key", ("volumeup",)),
        ("press windows shift s", ("cmd", "shift", "s")),
    ],
)
def test_keys_by_their_names(said, keys):
    intent = instant.match(said, platform="windows", app="notepad")
    assert (intent.kind, intent.keys) == ("press", keys)


@pytest.mark.parametrize("said", ["press enter and tab", "press y and then enter", "press start", "hold on and press on with it"])
def test_what_is_no_chord(said):
    intent = instant.match(said, platform="windows", app="notepad")
    assert intent is None or intent.kind != "press"


def test_the_other_mouse_buttons_and_the_wheel_sideways():
    assert instant.plan(instant.match("middle click"), 1920, 1080, (50, 60)) == ["click 50 60 middle"]
    assert instant.plan(instant.match("left click"), 1920, 1080, (50, 60)) == ["click 50 60"]
    assert instant.plan(instant.match("scroll right"), 1920, 1080) == ["scroll 960 540 360 0"]
    assert instant.plan(instant.match("scroll left a bit"), 1920, 1080) == ["scroll 960 540 -120 0"]


@pytest.mark.parametrize(
    "said, screen, first",
    [
        ("double click the budget", FILES, 'double 400 200 "Budget.xlsx"'),
        ("double click on the second file", FILES, "double 400 230"),
        ("right click the song", FILES, "click 400 260 right"),
        ("move the mouse over the letter", FILES, "move 400 230"),
        ("hover over the first video", YT, "move 500 400"),
        ("right click on the second video", YT, "click 500 700 right"),
        ("open the first video in a new tab", YT, "click 500 400 middle"),
        ("middle click the first video", YT, "click 500 400 middle"),
        ("press escape twice", FILES, "press escape\npress escape"),
    ],
)
def test_the_mouse_goes_where_they_say(said, screen, first):
    assert lines(said, screen).startswith(first)


@pytest.mark.parametrize("said", ["double click it", "hover over the picture of the dog", "double click the invoice"])
def test_what_is_not_there_is_not_clicked(said):
    assert lines(said, FILES) == ""


@pytest.mark.parametrize(
    "said, name",
    [("click on the three lines", "Guide"), ("click the bell", "Notifications"), ("click the little gear at the top right", "Settings"), ("click the magnifying glass", "Search")],
)
def test_an_icon_by_what_it_looks_like(said, name):
    rows = [*PAGE, ("button", "Search", 1100, 110)]
    assert restraint.direct(said, rows)[1] == name


def test_the_cursor_is_not_written_into_the_text():
    found = [{"x1": 100, "y1": 50, "x2": 130, "y2": 50, "before": True, "after": True, "there": "cat"}]
    after, before = plans.word_edit("put the cursor after cat"), plans.word_edit("click before the word cat")
    assert plans.edit_lines(after, found).startswith("click 128 50\ndone")
    assert plans.edit_lines(before, found).startswith("click 100 50\ndone")
    assert plans.word_edit("put cheese after milk").new == "cheese"
    assert plans.word_edit("double click the word cat").do == "select"


def test_dragging_a_file_to_a_folder():
    assert plans.parts("drag the song to documents") == ["cut the file song", "open the documents folder", "paste"]


def test_from_one_word_to_another():
    dear, regards = [{"x1": 100, "y1": 50, "x2": 140, "y2": 50}], [{"x1": 60, "y1": 20, "x2": 90, "y2": 20}, {"x1": 100, "y1": 90, "x2": 160, "y2": 90}]
    m = plans.select_from("select everything from dear to regards")
    assert plans.select_lines(m, dear, regards).startswith("click 100 50\nhold shift\nclick 160 90\nrelease shift\ndone")
    assert plans.select_lines(m, dear, []) == ""
    assert plans.select_lines(plans.select_from("copy from dear to the end"), dear, []).startswith("click 100 50\npress ctrl+shift+end\npress ctrl+c\ndone")
    assert plans.select_from("select everything from here to the end") is None


def test_from_the_cursor_to_the_end():
    note = Screen(app="notepad", title="*Untitled - Notepad", typing="document")
    assert lines("select everything down to the end", note).startswith("press ctrl+shift+end\ndone")
    assert lines("delete everything to the end of the line", note).startswith("press shift+end\npress backspace\ndone")
    assert lines("select everything from here to the end", note).startswith("press ctrl+shift+end\ndone")


NOTE = Screen(app="notepad", title="*Untitled - Notepad", typing="document")


@pytest.mark.parametrize("said, line", [("press backspace", "press backspace"), ("press control backspace", "press control+backspace"), ("press delete", "press forwarddelete")])
def test_backspace_stays_backspace(said, line):
    # Inside, Backspace is called "delete"; a line that says so is the other key on Windows.
    assert instant.plan(instant.match(said, platform="windows", app="notepad"), 1920, 1080)[0] in (line, "press delete" if said == "press delete" else line)
    assert lines("hit backspace three times", NOTE).startswith("press backspace\npress backspace\npress backspace\n")


@pytest.mark.parametrize(
    "said, starts",
    [
        ("type an at sign", 'type "@"'),
        ("go to the next word", "press ctrl+right"),
        ("delete the next two words", "press ctrl+shift+right\npress ctrl+shift+right\npress backspace"),
        ("select the previous word", "press ctrl+shift+left\ndone"),
        ("go to the second line", "press ctrl+home\npress down\npress home"),
        ("click at the end of the first line", "press ctrl+home\npress end"),
        ("insert a blank line", "press return\npress return"),
        ("save as homework in documents", "press ctrl+shift+s\nlook"),
    ],
)
def test_small_steps_in_a_text(said, starts):
    assert lines(said, NOTE).startswith(starts)


def test_back_more_than_one_page():
    assert lines("go back two pages", YT).startswith("press alt+left\npress alt+left\ndone")


@pytest.mark.parametrize("said, new", [("put quotes around cat", '"cat"'), ("put the word cat in brackets", "(cat)"), ("wrap cat in square brackets", "[cat]")])
def test_marks_around_a_word(said, new):
    edit = plans.word_edit(said)
    assert (edit.old, edit.new, edit.do, edit.sure) == ("cat", new, "change", True)
    assert plans.word_edit("put cat in the box") is None


def test_the_plus_and_the_minus_on_the_page():
    rows = [("button", "Decrease quantity by one", 715, 273), ("text", "2", 760, 273), ("button", "Increase quantity by one", 797, 273)]
    plus, minus = 'click 797 273 "Increase quantity by one"', 'click 715 273 "Decrease quantity by one"'
    assert restraint.set_to("press the plus twice", rows) == f'{plus}\n{plus}\ndone "It is 4."'
    assert restraint.set_to("click the minus button", rows) == f'{minus}\ndone "It is 1."'
    assert restraint.set_to("increase the quantity", rows) == f'{plus}\ndone "It is 3."'
    shop = Screen(app="chrome", title="Mug - Shop - Google Chrome", rows=rows)
    assert lines("press the plus twice", shop) == ""  # not the key


def test_where_it_goes_is_not_part_of_the_words():
    rows = [("field", "To recipients", 1500, 500), ("field", "Subject", 1500, 540), ("field", "Message Body", 1500, 800), ("button", "Send", 1400, 1000)]
    body = Screen(app="chrome", title="Compose Mail - Gmail - Google Chrome", rows=rows, mail=True, typing="field", typing_in="Message Body")
    to = Screen(app="chrome", title="Compose Mail - Gmail - Google Chrome", rows=rows, mail=True, typing="field", typing_in="To recipients")
    assert lines("type hi tom in the body", body).startswith('type "hi tom"')
    assert lines("type hi tom in the body", to).startswith('click 1500 800 "Message Body"\npress ctrl+end\ntype "hi tom"')
    assert lines("type hello in the note", NOTE).startswith('type "hello"')


def test_instead_is_not_searched_for():
    assert 'type "bees"\n' in lines("search for bees instead", YT)


@pytest.mark.parametrize(
    "said, starts",
    [
        ("make a copy of the budget", 'click 400 200 "Budget.xlsx"\npress ctrl+c\npress ctrl+v'),
        ("duplicate the song", 'click 400 260 "Song.mp3"\npress ctrl+c\npress ctrl+v'),
        ("show me big icons", "press ctrl+shift+2"),
        ("show them as a list", "press ctrl+shift+5"),
        ("details view", "press ctrl+shift+6"),
    ],
)
def test_more_with_files(said, starts):
    assert lines(said, FILES).startswith(starts)


def test_a_list_may_be_a_file():
    assert "ctrl+shift+5" not in lines("show me the list", FILES)


def test_a_folder_somewhere_else():
    assert plans.parts("make a new folder on the desktop called trips") == ["open the desktop folder", "make a new folder called trips"]
    assert plans.parts("make a folder called trips in my documents") == ["open the documents folder", "make a new folder called trips"]


@pytest.mark.parametrize(
    "said, keys",
    [
        ("press control a and then backspace", ["control+a", "backspace"]),
        ("press tab then enter", ["tab", "return"]),
        ("press down and then end", ["down", "end"]),
        ("press home and shift end", ["home", "shift+end"]),
        ("press control and a", ["control+a"]),
    ],
)
def test_keys_one_after_the_other(said, keys):
    assert lines(said, NOTE) == "\n".join([*(f"press {k}" for k in keys), 'done "Pressed it."'])


def test_enter_in_the_middle_waits_for_what_it_opens():
    assert lines("press enter then tab", YT) == ""


@pytest.mark.parametrize("said, keys", [("hit f five", ("f5",)), ("press f 11", ("f11",)), ("press alt f four", ("option", "f4"))])
def test_function_keys(said, keys):
    assert instant.match(said, platform="windows").keys == keys


def test_the_keys_that_close_are_asked_for_by_name():
    for said in ("press control w", "press ctrl+w", "press alt f four", "hit control q"):
        assert email_only.asks_to_close(said)
    for said in ("press control a", "press f five", "watch the first one", "press w"):
        assert not email_only.asks_to_close(said)
    assert restraint.all_of_the_text("press control a and then backspace") and not restraint.all_of_the_text("write milk")


def test_clicking_at_the_end_of_the_text():
    assert plans.parts("click at the end of the text and type thanks") == ["click at the end of the text", "type thanks"]
    assert lines("click at the end of the text", NOTE).startswith("press ctrl+end")


@pytest.mark.parametrize(
    "said, keys",
    [
        ("click seven times eight equals", "7*8"),
        ("press five times six and hit equals on the calculator", "5*6"),
        ("punch in 45 minus 9", "45-9"),
        ("type 12 plus 5 and press enter on the calculator", "12+5"),
        ("click seven times", ""),
        ("type 12 plus 5 and press enter", ""),  # in a note
    ],
)
def test_sums_on_the_buttons(said, keys):
    assert restraint.sum_keys(said) == keys


def test_several_files_are_deleted_one_after_the_other():
    """The line is remembered with how it went after it: "press delete (ok)"."""
    first = lines("delete the budget and the song", FILES)
    assert first == 'click 400 200 "Budget.xlsx"\npress delete\nlook'
    left = dataclasses.replace(FILES, rows=[r for r in FILES.rows if r[1] != "Budget.xlsx"], ran=['click 400 200 "Budget.xlsx" (ok, on row "Budget.xlsx")', "press delete (ok)"])
    assert lines("delete the budget and the song", left) == 'click 400 260 "Song.mp3"\npress delete\nlook'
    gone = dataclasses.replace(left, rows=[r for r in left.rows if r[1] != "Song.mp3"], ran=[*left.ran, 'click 400 260 "Song.mp3" (ok)', "press delete (ok)"])
    assert lines("delete the budget and the song", gone).startswith("done")


def test_what_a_search_found():
    rows = [
        ("field", "Search", 400, 100), ("link", "Images", 200, 140), ("link", "Cheap flights from Phoenix https://site1.com", 380, 200),
        ("link", "Cheap flights from Phoenix https://site1.com", 380, 230), ("link", "About this result", 700, 205), ("link", "How to find them https://www.site2.org", 300, 300),
    ]  # fmt: skip
    found = Screen(app="chrome", title="cheap flights - Google Search - Google Chrome", rows=rows)
    assert lines("click the first result", found).startswith("click 380 200 ")
    assert lines("open the second result", found).startswith("click 300 300 ")
    assert lines("open the third result", found) == ""
    assert lines("click the first result", dataclasses.replace(found, title="Loading… - Google Chrome", rows=[])) == plans.WAIT


def test_the_address_bar():
    assert plans.parts("type youtube dot com in the address bar and press enter") == ["go to youtube.com"]
    assert plans.parts("go to the address bar, type cute dogs and hit enter") == ["google cute dogs"]
    assert lines("type cute dogs in the address bar", YT) == 'press ctrl+l\ntype "cute dogs"\ndone "It is in the address bar."'


def test_an_address_in_its_own_box():
    rows = [("field", "To recipients", 1500, 500), ("field", "Cc recipients", 1500, 520), ("field", "Subject", 1500, 540), ("field", "Message Body", 1500, 800)]
    mail = Screen(app="chrome", title="Compose Mail - Gmail - Google Chrome", rows=rows, mail=True, typing="field", typing_in="Message Body")
    assert lines("type jo at example dot com in the to box", mail).startswith('click 1500 500 "To recipients"\npress end\ntype "jo@example.com"')
    assert lines("put jo at example dot com in the cc", mail).startswith('click 1500 520 "Cc recipients"\npress end\ntype "jo@example.com"')


def test_what_is_asked_is_no_subject():
    said = "new email to lena at example dot com, subject notes, ask her to send me the notes"
    asks = rewrite.asks_them(said)
    assert rewrite.with_question(asks, "Could you send me the notes?") == "new email to lena at example dot com, subject notes, and say Could you send me the notes?"


@pytest.mark.parametrize(
    "said, steps",
    [
        ("click search wikipedia, type tiger sharks and press enter", ["search for tiger sharks"]),
        ("headphones time, bluetooth please", ["turn on bluetooth"]),
        ("that's enough of the notepad, get rid of it but keep the calculator open", ["close notepad"]),
        ("mum says clear out the downloads, so just the song, keep the photo", ["delete the song"]),
        ("open the budget, i'm in a hurry", ["open the budget"]),
    ],
)
def test_said_with_something_around_it(said, steps):
    assert [s.lower() for s in plans.parts(said)] == steps


def test_a_file_that_may_be_somewhere_else():
    assert chords.name_the_file("can you find the reading list and open it, i'm in the wrong folder") == "open the reading list file"
    assert chords.name_the_file("find the homework folder and open it") == "find the homework folder and open it"
    assert lines("open the reading list file", FILES).startswith('press win\ntype "reading list"')


def test_the_fourth_thumbnail():
    assert restraint.which_video("open the fourth thumbnail") == 3
