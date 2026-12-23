"""Defects a review of the voice rules found: each did the opposite of what
was said, did more than was asked, or lost something."""

import pytest

from freefall.audio import attention
from freefall.audio.utterance import spoken_answer
from freefall.brain import chords, plainly, plans, restraint
from freefall.brain.plans import Screen, lines, parts
from freefall.safety import email_only


def note(**more):
    return Screen(app="notepad", title="Untitled - Notepad", typing="document", rows=[("document", "Text editor", 400, 400), ("button", "Minimize", 900, 10)], **more)


def web(title="News - Google Chrome", app="chrome", rows=(), **more):
    return Screen(app=app, title=title, rows=[("field", "Address and search bar", 500, 50), *rows], **more)


def folder(*names, title="Documents - File Explorer"):
    rows = [("row", n, 300, 100 + 30 * i) for i, n in enumerate(names)]
    return Screen(app="explorer", title=title, rows=[*rows, ("combobox", "Search Documents", 900, 60)])


# ------------------------------------------------- the opposite of what was said


def test_what_is_to_stay_open_stays_open():
    task = "close all windows but keep the notepad window open"
    assert parts(task) == [task]
    assert lines(task, note(windows=[("chrome", "News")])).startswith("press win") or "click" in lines(
        task, Screen(app="notepad", rows=[("taskbar", "Google Chrome - 1 running window", 500, 1000)], windows=[("chrome", "News")])
    )
    assert "alt+f4" not in lines(task, note(windows=[("chrome", "News")]))
    assert lines(task, web(windows=[("notepad", "a")])) == "press alt+f4\nlook"
    assert "The others are closed" in lines(task, note(windows=[]))
    assert parts("quit everything but don't close the browser") == ["quit everything but don't close the browser"]
    assert not plainly.plain("clear everything but don't delete the title", "delete everything", "Notepad")


def test_what_follows_a_dont_is_still_done():
    assert parts("go to the cart but don't buy it and remove the lamp") == ["go to the cart", "remove the lamp"]


@pytest.mark.parametrize("said", ["change everything to capital letters", "change it all to bold", "change everything to a more polite tone", "replace everything with a poem about cats"])
def test_a_change_of_style_is_not_the_new_text(said):
    assert "type" not in lines(said, note())


def test_replace_everything_with_words_still_works():
    assert 'type "good night"' in lines("replace everything with good night", note())


def test_the_other_tabs_are_those_that_were_not_in_front_at_the_start():
    tabs = [("tab", n, 100 * (i + 1), 20) for i, n in enumerate(("News", "Mail", "Essay", "Shop"))]
    first = lines("close the other tabs", web("Essay - Google Chrome", rows=tabs))
    assert first.startswith('click 300 20 "Essay"\nclick 100 20 "News"\npress ctrl+w')
    ran = [f"{line} (ok)" for line in first.split("\n")[:-1]]
    after = [t for t in tabs if t[1] != "News"]
    second = lines("close the other tabs", web("Mail - Google Chrome", rows=after, ran=ran))
    assert '"Mail"' in second and '"Essay"' not in second


@pytest.mark.parametrize(
    "said, want",
    [
        ("write feed the cat and close the window", ["write feed the cat and close the window"]),
        ("write water the plants and delete the old photos", ["write water the plants and delete the old photos"]),
        ("write hello and save it", ["write hello", "save it"]),
        ("write hello and save the file", ["write hello", "save the file"]),
    ],
)
def test_words_to_write_are_not_cut(said, want):
    assert parts(said) == want


def test_a_half_written_mail_is_not_the_one_from_the_bank():
    rows = [("button", "Discard draft", 800, 900), ("button", "Reply", 300, 700), ("button", "Delete", 300, 100)]
    s = web("Your statement - Gmail - Google Chrome", rows=rows, mail=True)
    assert "Discard" not in lines("delete this email", s)
    assert "Discard" in lines("discard this draft", s)
    alone = web("Inbox - Gmail - Google Chrome", rows=rows[:1], mail=True)
    assert "Discard" in lines("delete this email", alone)


def test_the_browser_is_the_one_in_front():
    edge = web(app="msedge", windows=[("chrome", "News")])
    assert lines("close the browser", edge).startswith("press alt+f4")
    only_edge = note(windows=[("msedge", "News")])
    only_edge.rows.append(("taskbar", "Microsoft Edge - 1 running window", 600, 1000))
    assert '"Microsoft Edge' in lines("close the browser", only_edge)


def test_a_file_is_deleted_only_when_it_is_the_one_they_named():
    s = folder("Meeting notes 2024 final.docx", "Shop list.txt")
    said = chords.lines("delete the notes", s)
    assert "press delete" not in said and "Do you mean" in said
    assert "press delete" in chords.lines("delete the shop list", s)
    s = folder("Budget.xlsx", "First draft.docx")
    assert '"Budget.xlsx"' in chords.lines("delete the first file", s)
    assert "press delete" not in chords.lines("delete the budget folder", s)
    assert "press delete" not in chords.lines("delete the budget", folder("Budget.xlsx", title="Recycle Bin"))


def test_emptying_the_cart_leaves_what_is_saved_for_later():
    rows = [("heading", "Shopping Cart", 200, 100), ("heading", "Saved for later (2)", 200, 400), ("button", "Delete Lamp", 200, 500)]
    assert "The cart is empty" in lines("empty the cart", web("Shopping cart - Shop", rows=rows))
    rows.insert(1, ("button", "Delete Mug", 200, 200))
    assert '"Delete Mug"' in lines("empty the cart", web("Shopping cart - Shop", rows=rows))


# ------------------------------------------------------------------- questions


@pytest.mark.parametrize("name", ["Buy now with 1-Click", "Place order - $45.00", "Place your order and pay", "Order now", "Pay now $5", "Rent $3.99", "Donate $20", "Buy now", "Pay"])
def test_a_payment_is_asked_about(name):
    assert email_only.asks_for({"role": "button", "name": name}, "chrome", "Shop") == email_only.PAY


@pytest.mark.parametrize("name", ["Delete all spam messages now", "Delete all messages now", "Delete account", "Delete this repository", "Clear browsing data", "Delete forever"])
def test_what_is_gone_for_good_is_asked_about(name):
    assert email_only.asks_for({"role": "button", "name": name}, "chrome", "Settings") == email_only.DELETE


@pytest.mark.parametrize("name", ["Buy it again", "Payments", "PayPal", "Order history", "Delete", "Add to cart", "Rent or buy", "Donate", "Your orders", "Delete Mug"])
def test_other_buttons_are_not(name):
    assert email_only.asks_for({"role": "button", "name": name}, "chrome", "Shop") == ""


def test_delete_in_the_recycle_bin_is_asked_about():
    assert email_only.chord_asks_for({"forwarddelete"}, "explorer.exe", "Recycle Bin - File Explorer") == email_only.DELETE
    assert email_only.chord_asks_for({"forwarddelete"}, "explorer.exe", "Documents - File Explorer") == ""


def test_a_room_says_go_and_continue_without_meaning_yes():
    assert [spoken_answer(w) for w in ("go", "continue", "correct", "yes", "go ahead", "no")] == [None, None, None, True, True, False]


def test_tell_dana_is_no_answer_to_bob():
    bob = web("Lunch - Gmail - Google Chrome", rows=[("button", "Reply", 300, 700), ("text", "Bob Stone <bob@example.com>", 200, 200)], mail=True)
    assert lines("tell Dana I can't make it", bob) == ""
    assert '"Reply"' in lines("tell Bob I can't make it", bob)
    both = web("Lunch - Gmail - Google Chrome", rows=[("button", "Reply", 300, 700), ("button", "Reply all", 400, 700)], mail=True)
    assert '"Reply all"' in lines("reply all", both) and "type" not in lines("reply all", both)
    assert '"Reply all"' in lines("reply to everyone saying I will be late", both)
    assert "type" not in lines("reply later", both)


# --------------------------------------------------------- more than was asked


@pytest.mark.parametrize(
    "name, task",
    [
        ("Like", "I would like to see the next video"),
        ("Like", "find something that looks like this"),
        ("Subscribe", "follow the link in the description"),
        ("Subscribe", "open the channel, no need to subscribe"),
        ("Buy Now", "open the first book"),
        ("Delete", "open the email about the cancelled flight"),
        ("Install", "get me to the home page"),
        ("Allow", "get me to the home page"),
        ("Subscribe", "I'm already subscribed, open the channel"),
    ],
)
def test_a_button_nobody_asked_for_is_not_pressed(name, task):
    assert restraint.not_asked(name, task)


@pytest.mark.parametrize(
    "name, task",
    [
        ("Like", "like this video"), ("Like", "I like this one, give it a like"), ("Subscribe", "follow this channel"), ("Subscribe", "subscribe"),
        ("Buy Now", "book me a table"), ("Buy Now", "get me two of those"), ("Buy Now", "order it"), ("Delete", "cancel this one"),
        ("Install", "get the app"), ("Accept all", "accept the cookies"), ("Follow", "follow him"), ("Checkout", "check out"),
    ],
)  # fmt: skip
def test_a_button_they_asked_for_is(name, task):
    assert restraint.not_asked(name, task) == ""


@pytest.mark.parametrize(
    "task, reply",
    [
        ("I don't want to close this window yet, I'm still reading", "close this window"),
        ("I didn't say to delete everything", "delete everything"),
        ("I don't want you to send it", "send it"),
        ("I'm not ready to send this", "send it"),
    ],
)
def test_a_dont_is_a_dont(task, reply):
    assert plainly.plain(task, reply, "Notepad") == []


# --------------------------------------------------------------- hearing


def test_right_is_not_always_write():
    assert attention.as_said("Right, close this tab") == "Right, close this tab"
    assert attention.as_said("Right, open notepad") == "Right, open notepad"
    assert attention.as_said("Right, call Dana at five") == "Write call Dana at five"


def test_what_may_go_on_is_not_quick():
    for said in ("close the tab", "play the video", "show me the photos", "open the email", "close the window"):
        assert not attention.quick(said)
    for said in ("close this tab", "mute the video", "go to youtube", "scroll down", "pause"):
        assert attention.quick(said)


def test_its_own_voice_does_not_swallow_a_request():
    assert attention.without_echo("Delete the last word", ["Deleted the last word."]) == "Delete the last word"
    assert attention.without_echo("Deleted the last word", ["Deleted the last word."]) == ""


# ---------------------------------------------------------------- wrong result


QUANTITY = [("button", "Decrease quantity by one", 100, 300), ("text", "1", 140, 300), ("button", "Increase quantity by one", 180, 300)]


def test_take_two_is_two():
    assert "It is 2" in restraint.set_to("take two", QUANTITY)
    assert restraint.set_to("take one off", QUANTITY) == ""  # below one it would be thrown out
    five = [("text", "5", 140, 300) if r[1] == "1" else r for r in QUANTITY]
    assert "It is 3" in restraint.set_to("take two off", five)


def test_songs_on_spotify_are_not_searched_on_youtube():
    for said in ("play some songs on Spotify", "watch a movie on Netflix", "YouTube is too loud"):
        assert not any("search youtube" in p for p in parts(said))
    assert parts("play a video about bridges")[0] == "search youtube for bridges"


def test_it_is_what_was_named_before():
    assert parts("close notepad, sorry, minimize it") == ["minimize notepad"]
    assert parts("Perfect, close it") != ["close the Perfect"]
    assert parts("Yeah, delete it") != ["delete the Yeah"]


def test_look_up_is_no_search_for_a_file():
    s = folder("Essay.docx")
    for said in ("look up the weather in Paris", "look at this", "find out who won the game"):
        assert "type" not in chords.lines(said, s)
    assert 'type "essay"' in chords.lines("search for essay", s)


@pytest.mark.parametrize("said", ["put notepad away", "put chrome away", "put volume up", "add bold"])
def test_these_are_not_added_to_the_list(said):
    assert "type" not in lines(said, note())


def test_eggs_are():
    assert 'type "eggs"' in lines("add eggs", note())


# ---------------------------------------------------- the thirteenth practice set

FOLDER = dict(app="explorer", title="Pictures - File Explorer")
FILES = [("row", "Beach.jpg", 335, 313), ("row", "Blurry 1.jpg", 403, 313), ("row", "Blurry 2.jpg", 471, 313), ("row", "Invoice July.pdf", 540, 313), ("row", "Invoice June.pdf", 600, 313)]


def _lines(said, **screen):
    return plans.lines(said, plans.Screen(**screen))


@pytest.mark.parametrize(
    "said, steps",
    [
        ("Make a folder in here called Old stuff and then, um, put the letter inside it.", ["Make a folder in here called Old stuff", "cut the file letter", "open the Old stuff folder", "paste"]),
        ("Shut Settings and File Explorer, the other two can stay.", ["close Settings", "close File Explorer"]),
        ("Two of those in the cart. Actually, no, make that three.", ["put 3 in the cart"]),
        ("Close the first tab and the last tab, and leave the two in the middle.", ["close the last tab", "close the first tab"]),
        ("Change Leeds to York, and then on a new line underneath put my number, it's 555 0123.", ["Change Leeds to York", "on a new line underneath put 555 0123."]),
        ("Copy everything in this note and paste it into the email I've started. Don't send it, I still have to say hello.", ["Copy everything in this note", "paste it into my email"]),
        ("Do they sell desk lamps? Do a search for one in this shop.", ["search for desk lamps"]),
        ("Print this page for me, please, and press the print button as well, I'm not near the computer.", ["Print this page for me, please", "press the print button"]),
        ("I need the July invoice up. Not June, that one's been paid.", ["open July invoice"]),
        ("Keep this page. Open two more tabs, one with YouTube and one with Gmail.", ["open YouTube in a new tab", "open Gmail in a new tab"]),
        ("Search for how to say no so I can relax", ["Search for how to say no"]),
        ("write so I can go home", ["write so I can go home"]),
        ("write buy two tins of paint. No, make that three", ["write buy two tins of paint. No, make that three"]),
        ("search for shoes, I don't like laces", ["search for shoes, I don't like laces"]),
        ("make a letter to Bob and then print it", ["make a letter to Bob and then print it"]),
    ],
)
def test_told_with_a_reason(said, steps):
    assert plans.parts(said) == steps


@pytest.mark.parametrize(
    "said, last",
    [
        ("No, I'm far too cross to write this now. Throw the draft away, don't keep it and don't send it.", "Throw the draft away, don't keep it and don't send it"),
        ("Oh, I didn't mean to press that. Get rid of that print box, I don't want it on paper.", "Get rid of that print box, I don't want it on paper"),
        ("The car won't start, so I'm going to be late. Open my email and write to boss@example.com that I'll be late, and send it.", "Open my email and write to boss@example.com that I'll be late, and send it"),
        ("It's midnight and my wife's asleep. Can you put dark mode on?", "put dark mode on"),
        ("It's midnight. Don't turn on dark mode", ""),
        ("I told him. Write to him that I'm late", ""),
    ],
)
def test_the_request_after_a_remark(said, last):
    assert plainly.after_a_remark(said) == last


def test_several_files_go_only_when_the_number_is_right():
    first = 'click 403 313 "Blurry 1.jpg"\npress delete\nlook'
    assert _lines("delete the two blurry pictures", rows=FILES, **FOLDER) == first
    assert _lines("delete the three blurry pictures", rows=FILES, **FOLDER) == ""
    assert _lines("delete the other files", rows=FILES, **FOLDER) == ""
    left = [r for r in FILES if "Blurry" not in r[1]]
    assert _lines("delete the two blurry pictures", rows=left, ran=["press delete (ok)", "press delete"], **FOLDER).startswith("done")


def test_files_are_found_whatever_way_round_they_are_named():
    assert '"Invoice July.pdf"' in _lines("open the July invoice file", rows=FILES, **FOLDER)
    assert _lines("bring up the properties of the picture of the beach", rows=FILES, **FOLDER).startswith('click 335 313 "Beach.jpg"\npress alt+return')
    assert restraint.opens_file("bring up the properties of the beach picture", "explorer", "row") is False


def test_the_one_underneath():
    mails = [("row", f"Mail number {i} from somebody", 500, 200 + 40 * i, ) for i in range(4)]
    page = dict(app="chrome", title="Inbox - Gmail - Google Chrome", mail=True)
    assert _lines("open the one underneath it", rows=mails, last_row=("Mail number 1 from somebody", 500, 240, "row"), **page).startswith("click 500 280")
    gone = [r for r in mails if "number 1" not in r[1]]
    assert _lines("open the one underneath it", rows=[(r[0], r[1], r[2], r[3] - 40 if r[3] > 240 else r[3]) for r in gone], last_row=("Mail number 1 from somebody", 500, 240, "row"), **page).startswith('click 500 240 "Mail number 2')


def test_small_again_only_in_full_screen():
    page = dict(app="chrome", title="A tour of Mars - YouTube - Google Chrome")
    assert _lines("shrink it back down", rows=[("button", "Exit full screen (f)", 1800, 1000)], **page).startswith("click 1800 1000")
    assert _lines("shrink it back down", rows=[("button", "Full screen (f)", 1800, 1000)], **page) == ""


def test_each_on_its_own_line():
    pad = dict(app="notepad", title="Untitled - Notepad", typing="document")
    assert _lines("write one two three each on its own line", **pad) == 'type "one\\ntwo\\nthree"\ndone "Written."'
    assert _lines("write see you soon on a new line", **pad).startswith('press ctrl+end\npress return\ntype "see you soon"')


@pytest.mark.parametrize("said, app", [("Where's my letter gone? I was halfway through writing to Mr Khan. Bring it back up for me.", "notepad"), ("Bring back the tab about Mr Khan", ""), ("Write to Mr Khan", "")])
def test_a_window_that_went_behind(said, app):
    assert plainly.gone_behind(said, [("notepad.exe", "Mr Khan.txt - Notepad"), ("calculatorapp", "Calculator")]) == app


# ------------------------------------------------ everyday words no rule knew yet

WATCH = dict(app="chrome", title="A tour of Mars - YouTube - Google Chrome", rows=[("button", "Full screen (f)", 1320, 900), ("button", "Next (SHIFT+n)", 80, 900)])


@pytest.mark.parametrize(
    "said, keys",
    [
        ("jump ahead a minute", ["press l"] * 6),
        ("go back thirty seconds", ["press j"] * 3),
        ("rewind it fifteen seconds", ["press j", "press left"]),
        ("play it from the start", ["press 0"]),
        ("speed it up", ["press shift+."]),
        ("copy the link", ["press ctrl+l", "press ctrl+c", "press escape"]),
        ("skip this one", ['click 80 900 "Next (SHIFT+n)"']),
        ("go to the end of the line", [""]),
        ("normal", [""]),
    ],
)
def test_the_player(said, keys):
    assert [line for line in _lines(said, **WATCH).split("\n") if not line.startswith("done")] == keys
    if keys[0].startswith("press ") and "ctrl" not in keys[0]:
        assert _lines(said, **WATCH, typing="combobox") == ""  # these keys would be typed in the box


HERE = dict(app="explorer", title="Documents - File Explorer", rows=[("row", n, 400, 200 + 30 * i) for i, n in enumerate(["Budget.xlsx", "Essay.docx", "Letter.docx", "Notes", "Song.mp3"])])


def test_two_files_are_deleted_or_none():
    said = "delete the song and the letter"
    assert _lines(said, **HERE) == 'click 400 320 "Song.mp3"\npress delete\nlook'
    left = dict(HERE, rows=HERE["rows"][:-1])
    assert _lines(said, ran=["press delete"], **left) == 'click 400 260 "Letter.docx"\npress delete\nlook'
    left["rows"] = left["rows"][:2]
    assert _lines(said, ran=["press delete", "press delete"], **left).startswith("done")
    assert "press delete" not in _lines("delete the song and the cake", **HERE)
    both = dict(HERE, rows=[("row", "Salt and pepper.txt", 400, 200), ("row", "Salt.txt", 400, 230)])
    assert _lines("delete salt and pepper", **both).startswith('click 400 200 "Salt and pepper.txt"\npress delete\ndone')


def test_files_by_place_and_kind():
    assert _lines("play the song", **HERE).startswith('double 400 320 "Song.mp3"')
    assert _lines("open the notes folder", **HERE).startswith('double 400 290 "Notes"')
    assert _lines("open the last file", **HERE).startswith('double 400 320 "Song.mp3"')
    assert _lines("copy the letter and the song", **HERE).split("\n")[1:4] == ["hold ctrl", 'click 400 320 "Song.mp3"', "release ctrl"]


def test_close_everything_also_closes_what_is_behind():
    bar = [("taskbar", "Notepad - 1 running window pinned", 950, 1050)]
    assert _lines("close everything", app="", rows=bar, windows=[("notepad", "Notes - Notepad")]).startswith("click 950 1050")
    assert _lines("close everything", app="", rows=bar).startswith("done")


@pytest.mark.parametrize("said, text", [("write today's date", "December 22, 2026"), ("put the time in", "4:05 AM"), ("write the time machine", ""), ("what's the date", "")])
def test_the_date_is_written_not_the_word(said, text):
    import datetime

    assert restraint.written_now(said, datetime.datetime(2026, 12, 22, 4, 5)) == text


@pytest.mark.parametrize("said", ["show me the words they say under the picture", "open the big picture", "show me the second picture", "open the beach picture"])
def test_what_the_page_shows_is_no_file(said):
    assert _lines(said, **WATCH) == ""


def test_under_and_above_make_a_line_of_their_own():
    spot = [dict(x1=100, y1=300, x2=140, y2=300, before=False, after=False)]
    edit = plans.word_edit("write milk under eggs")
    assert edit.maybe and plans.edit_lines(edit, spot).split("\n")[1:4] == ["press end", "press return", 'type "milk"']
    assert plans.edit_lines(plans.word_edit("put milk above eggs"), spot).split("\n")[1:4] == ["press home", 'type "milk\\n"', "press ctrl+end"]


@pytest.mark.parametrize("said, step", [("open Dana's email", "open the email from Dana"), ("open the sent folder", "go to sent"), ("open the newest email", "open the first email")])
def test_mail_in_everyday_words(said, step):
    assert plans.parts(said) == [step]


# ------------------------------------------------ moving around, and a button that only sounds the same


@pytest.mark.parametrize("said", ["next window", "go to the next page", "go to the next tab", "next email", "go to the next app"])
def test_the_next_window_is_not_the_next_video(said):
    rows = [("field", "Address and search bar", 600, 50), ("button", "Next (SHIFT+n)", 80, 900), ("button", "Play (k)", 40, 900)]
    assert restraint.direct(said, rows) is None
    assert restraint.direct("next video", rows)[1] == restraint.direct("next", rows)[1] == "Next (SHIFT+n)"


def test_the_top_of_the_page_is_not_the_top_video():
    rows = [("link", f"A video with a name {i}", 200, 200 + 100 * i) for i in range(5)]
    assert restraint.direct("go to the top", rows) is None
    assert restraint.direct("open the top one", rows)[1] == "A video with a name 0"


def test_the_window_is_minimized_also_in_a_browser():
    rows = [("button", "Minimize", 1700, 12), ("field", "Address and search bar", 600, 50), ("button", "Miniplayer (i)", 900, 900)]
    assert restraint.direct("minimize this window", rows)[1] == "Minimize"


@pytest.mark.parametrize(
    "said, app, kind",
    [
        ("take me to the top", "chrome", "press"),
        ("scroll all the way down", "chrome", "press"),
        ("scroll back up", "chrome", "scroll"),
        ("go down a bit", "chrome", "scroll"),
        ("go up", "chrome", "scroll"),
        ("go up", "explorer", None),
        ("all the way up", "chrome", None),
        ("down", "chrome", None),
        ("a bit further down", "chrome", None),
    ],
)
def test_moving_around(said, app, kind):
    from freefall import instant

    got = instant.match(said, platform="windows", app=app)
    assert (got and got.kind) == kind
    if said == "a bit further down":
        assert instant.match(said, platform="windows", app=app, last_scroll=(10.0, 0, 360), now=12.0).dy == 120


def test_the_top_of_a_page_with_a_search_box_in_use():
    from freefall import instant

    top = instant.match("go to the top", platform="windows", app="chrome")
    assert instant.whole_page(top, "chrome", "A tour - YouTube - Google Chrome", 1920, 1080) == ["scroll 960 540 0 -30000"]
    assert instant.whole_page(top, "chrome", "Plan - Google Docs - Google Chrome", 1920, 1080) == []
    assert instant.whole_page(top, "excel", "Book1 - Excel", 1920, 1080) == []
    assert instant.whole_page(instant.match("undo", platform="windows", app="chrome"), "chrome", "x", 1920, 1080) == []


def test_closing_what_is_in_front():
    one = [("button", "Close", 1800, 12)]
    assert _lines("close this window", app="chrome", rows=one).startswith("press alt+f4")
    assert _lines("close it", app="notepad", rows=one).startswith("press alt+f4")
    assert _lines("close it", app="chrome", title="x - Google Chrome", rows=one).startswith("press ctrl+w")  # the page, not all the tabs
    assert _lines("close it", app="chrome", title="x - Google Chrome", rows=[*one, ("button", "Close", 900, 500)]) == ""  # a box on the page
    assert _lines("close the window", app="notepad", rows=one + [("button", "Close", 900, 500)]) == ""
    for desktop in (dict(app="", title=""), dict(app="explorer", title="Program Manager")):
        assert "alt+f4" not in _lines("close this window", rows=one, **desktop)  # it would shut the computer down


def test_words_on_my_screen_are_drawn_not_typed():
    assert _lines("write hello on my screen", app="notepad", typing="document") == ""
    assert _lines("search for it", **dict(HERE, rows=HERE["rows"] + [("field", "Search Documents", 1500, 50)])) == ""


@pytest.mark.parametrize(
    "said, text, kind",
    [
        ("write me a thank you note to my teacher", "Thank you note to my teacher", "note"),
        ("write a poem about the sea", "The waves come in, the waves go out", ""),
        ("write a note saying buy milk", "buy milk", ""),
        ("write a note to buy milk", "Buy milk", ""),
        ("write a poem about the sea", "The sea", "poem"),
        ("write buy milk", "buy milk", ""),
    ],
)
def test_a_text_to_make_up_is_more_than_its_name(said, text, kind):
    assert restraint.only_its_name(said, text) == kind


@pytest.mark.parametrize(
    "said, keys",
    [
        ("go to two minutes", ["0"] + ["l"] * 12),
        ("go to minute five", ["0"] + ["l"] * 30),
        ("go to five", []),
        ("rewind", ["j"]),
        ("go back ten", ["j"]),
        ("fast forward a bit", ["l"]),
        ("play it at normal speed", ["shift+."] * 8 + ["shift+,"] * 4),
        ("one and a half speed", ["shift+."] * 8 + ["shift+,"] * 2),
        ("play 2", []),
        ("watch it again", ["0"]),
    ],
)
def test_the_player_by_minutes_and_speed(said, keys):
    watch = dict(WATCH, rows=WATCH["rows"] + [("button", "Pause (k)", 40, 900)])
    assert [line[6:] for line in _lines(said, **watch).split("\n") if line.startswith("press")] == keys


def test_playing_it_again_also_starts_a_paused_video():
    watch = dict(WATCH, rows=WATCH["rows"] + [("button", "Play (k)", 40, 900)])
    assert _lines("play it again", **watch).startswith("press 0\npress k\n")


def test_two_files_are_moved_not_one():
    got = _lines("cut the file song and letter", **HERE).split("\n")
    assert got[:5] == ['click 400 320 "Song.mp3"', "hold ctrl", 'click 400 260 "Letter.docx"', "release ctrl", "press ctrl+x"]
    assert _lines("cut the file song and cake", **HERE) == ""


def test_the_date_where_they_want_it():
    import datetime

    now = datetime.datetime(2026, 12, 22, 4, 5)
    assert restraint.with_the_time("put the date at the top", now) == "write December 22, 2026 at the top"
    assert restraint.with_the_time("write the time on the next line", now) == "write 4:05 AM on the next line"
    assert restraint.with_the_time("put the date in the calendar", now) == "put the date in the calendar"


@pytest.mark.parametrize("said, step", [("select all and delete it", "delete everything"), ("write milk under it", "on the next line write milk"), ("write my name under it", "write my name under it")])
def test_said_in_two_steps_done_in_one(said, step):
    assert plans.parts(said) == [step]


@pytest.mark.parametrize(
    "said, reply, typed",
    [
        ("write a short story about a dragon", "A dragon lived in a cave. He was very big and green. One day a farmer came to the cave.", True),
        ("write a short story about a dragon", "Sure, here is a story:\n\nA dragon lived in a cave. He was very big and green. One day a farmer came.", True),
        ("write a short story about a dragon", "I will write a short story about a dragon in the text editor that is open now.", False),
        ("write a short story about a dragon", "A short story about a dragon", False),
        ("open notepad", "A dragon lived in a cave. He was very big and green. One day a farmer came to the cave.", False),
        ("write a note saying buy milk", "The note says buy milk and it is there on the screen in front of you now, done.", False),
    ],
)
def test_a_story_told_instead_of_typed_is_typed(said, reply, typed):
    text = restraint.made_up(said, reply)
    assert bool(text) == typed and (not typed or text.startswith("A dragon"))


# ------------------------------------------- the fourteenth practice set


@pytest.mark.parametrize(
    "said, steps",
    [
        ("Bring up the print box, but don't actually print it yet, I want to see how many pages it is.", ["Bring up the print box"]),
        ("Hide the browser, but leave Notepad where it is.", ["Hide the browser"]),
        ("turn the wifi off, but leave Bluetooth on for my headphones", ["turn the wifi off"]),
        ("quit everything but don't close the browser", ["quit everything but don't close the browser"]),
        ("delete the bank one and the library one", ["delete the bank one", "delete the library one"]),
        ("Can you look through my email for anything about car insurance?", ["search my email for car insurance"]),
        ("We're doing the Battle of Bosworth. Can you look that up on here?", ["search for Battle of Bosworth"]),
        ("Let Priya know I'm running late, that's priya@example.com, and say sorry from me.", ["send an email to priya@example.com saying I'm running late. Sorry from me"]),
        ("Start a new email to the school, that's office@example.com, and put trip money for the subject. I'll type the rest myself.",
         ["Start a new email to office@example.com with the subject trip money"]),
        ("close notepad and don't save it", ["close notepad without saving"]),
        ("email dana@example.com and put lunch in the subject and say are you free tomorrow", ["email dana@example.com with the subject lunch saying are you free tomorrow"]),
        ("find songs about rain on here", ["search for songs about rain"]),
        ("find the comments on here", ["find the comments on here"]),
        ("search for but don't call me maybe", ["search for but don't call me maybe"]),
        ("bring the letter back up", ["bring the letter back up"]),
        ("What do I get if I multiply 48 by 17? Work it out on here for me.", ["48 times 17 on the calculator"]),
        ("I had two hundred and fifty dollars and I've spent 86. Can you open the calculator and work out what's left?",
         ["open the calculator", "250 minus 86 on the calculator"]),
    ],
)
def test_only_what_was_asked_is_left(said, steps):
    assert parts(said) == steps


def test_a_remark_with_a_reason_asks_for_nothing():
    assert plainly.after_a_remark("I'm about to get on a plane, so turn the wifi off, but leave Bluetooth on for my headphones.") == "turn the wifi off"
    assert plainly.after_a_remark("I can't hear anything, can you turn the sound back on?") == "turn the sound back on"
    assert plainly.before_a_remark("Put the bank one and the library one in the trash, I've dealt with both of those.") == "Put the bank one and the library one in the trash"
    assert plainly.before_a_remark("Put it in the trash, I'm done.") == ""


FOLDERS = ["Budget.xlsx", "Letter.docx"]


def test_a_folder_is_open_before_something_is_put_in_it():
    here = folder(*FOLDERS)
    here.more = True
    assert lines("open the Homework folder", here).split("\n") == ["press win", 'type "Homework"', "look"]
    start = Screen(rows=[("row", "Homework File folder", 700, 300)], more=True, ran=["press win (ok)", 'type "Homework" (ok)'])
    assert lines("open the Homework folder", start) == 'click 700 300 "Homework File folder"\nlook'
    start.rows = [("row", "homework help - See web results", 700, 300)]
    assert "click" not in lines("open the Homework folder", start) and "return" not in lines("open the Homework folder", start)
    there = folder("Essay.docx", title="Homework - File Explorer")
    there.more, there.ran = True, ["click 700 300 (ok)"]
    assert lines("open the Homework folder", there).startswith("done")
    here.ran = ["click 700 300 (ok)"]
    assert lines("open the Homework folder", here) == plans.WAIT
    here.rows, here.ran = [*here.rows, ("row", "Homework", 300, 400)], []
    assert lines("open the Homework folder", here) == 'double 300 400 "Homework"\nlook'
    here.more = False
    assert lines("open the Homework folder", here).endswith('done "Opened Homework."')


def test_a_search_waits_for_the_site_that_is_opening():
    page = web("Loading... - Google Chrome", went="shop.com")
    assert lines("search for a teapot", page) == plans.WAIT
    page = web("Shop - Google Chrome", rows=[("field", "Search products", 700, 110)], went="shop.com")
    assert lines("search for a teapot", page).startswith('click 700 110 "Search products"\ntype "a teapot"')


@pytest.mark.parametrize(
    "old, new, want",
    [("4pm", "half past four", "4:30pm"), ("4 p.m.", "five", "5 p.m."), ("3:15 pm", "3:45", "3:45 pm"), ("4pm", "quarter to four", "3:45pm"), ("9am", "10 pm", "10pm"), ("4", "5", "5")],
)
def test_a_new_time_is_written_like_the_old_one(old, new, want):
    assert plans.like_that(new, old) == want


def test_a_time_said_is_found_however_it_is_written():
    assert {"4pm", "4 pm", "4:00 pm"} <= set(plans.other_ways("four p.m."))


def test_a_comma_leaves_the_word_as_it_is():
    e = plans.word_edit("put a comma after however")
    spot = [dict(x1=10, y1=20, x2=60, y2=20, before=False, after=False)]
    assert plans.edit_lines(e, spot).split("\n")[-2:-1] == ['type ","'] or 'type ","' in plans.edit_lines(e, spot)
    assert "backspace" not in plans.edit_lines(e, spot)


def test_a_bookmark_is_made_once():
    assert plans.leaves_no_trace("Bookmark this page") and plans.leaves_no_trace("copy the link")
    assert not plans.leaves_no_trace("subscribe to this channel")


def test_a_program_behind_the_others_comes_back():
    rows = [("taskbar", "Google Chrome - 1 running window pinned", 900, 1050)]
    s = note(windows=[("chrome", "News")])
    s.rows += rows
    assert lines("bring the browser back up?", s).startswith('click 900 1050 "Google Chrome')
    assert "win+d" not in lines("bring the browser back up?", note())


@pytest.mark.parametrize(
    "said, app, writes, mail, names, hears",
    [
        ("Can you add butter and washing-up liquid to the bottom of the list?", "notepad", True, False, [], True),
        ("Add a line on the end saying we're bringing the pudding, but don't send it, my wife wants to read it first.", "chrome", False, True, [], True),
        ("Put the bank one and the library one in the trash, I've dealt with both of those.", "chrome", False, True, ["Bank, Your statement is ready", "Library, Book due soon"], True),
        ("Put the red one and the blue one in the wash, I've worn both of those.", "chrome", False, True, ["Bank, Your statement is ready"], False),
        ("Can you add butter to the shopping?", "chrome", False, False, [], False),
    ],
)
def test_what_only_fits_the_window_is_for_it(said, app, writes, mail, names, hears):
    assert attention.fits_the_front(said, app, writes, mail, names) is hears


def test_the_sound_of_the_video_in_front():
    assert attention.OF_THE_SOUND.search("can you turn the sound back on")
    assert attention.OF_THE_SOUND.search("turn the kettle on") is None
    assert attention.MEDIA.match("carry on playing") and attention.MEDIA.match("carry on")
    assert attention.MEDIA.match("carry on without me") is None


def test_putting_a_quantity_down_to_one():
    rows = [("button", "Decrease quantity by one", 700, 273), ("text", "3", 760, 273), ("button", "Increase quantity by one", 797, 273), ("button", "Add to Cart", 777, 316)]
    assert restraint.set_to("put it down to just one", rows).count("Decrease") == 2
    assert plainly.plain("That's set to three, can you put it down to just one?", "set the quantity to 1", "Shop") == ["set the quantity to 1"]
    assert restraint.set_to("Put four of these in my cart, one for each of us", rows).count("Increase") == 1


def test_closing_without_saving_answers_the_question():
    s = note()
    assert lines("close notepad without saving", s) == "press alt+f4\nlook"
    s.rows, s.ran = [("button", "Save", 800, 500), ("button", "Don't save", 900, 500)], ["press alt+f4 (ok)"]
    assert lines("close notepad without saving", s).startswith('click 900 500 "Don\'t save"')
    assert lines("close notepad without saving", Screen(ran=["press alt+f4 (ok)"])).startswith("done")
    assert "Don't" not in lines("close notepad", s)


def test_on_a_list_the_end_is_a_new_line():
    assert lines("add milk to the end of the list", note()) == 'press ctrl+end\npress return\ntype "milk"\ndone "Written."'
    assert lines("add the word bye to the end", note()) == 'press ctrl+end\ntype " bye"\ndone "Written."'


# ------------------------------------------- found again with every set


def test_an_email_they_want_to_read_first_is_not_sent():
    said = "I've been meaning to write to my sister, that's ruth@example.com, to tell her the roses are out at last. Get it ready, but don't send it, leave it there so I can read it over."
    assert parts(said) == [said]
    got = plainly.plain(said, "write an email to ruth@example.com saying the roses are out at last", "Gmail, the inbox")
    assert got == ["write an email to ruth@example.com saying the roses are out at last, don't send it"]
    assert parts("Add a line on the end saying we're bringing the pudding, but don't send it, my wife wants to read it first.") == ["on the next line write We're bringing the pudding."]


def test_the_subject_ends_where_the_words_begin():
    rows = [("button", "Compose", 80, 150), ("field", "To", 900, 300), ("field", "Subject", 900, 340), ("document", "Message Body", 900, 500), ("button", "Send", 700, 900)]
    s = web("Inbox - Gmail - Google Chrome", rows=rows, mail=True)
    got = lines("New email to coach@example.com, subject practice, and just say I'll be ten minutes late.", s)
    assert 'type "Practice"' in got and 'type "I\'ll be ten minutes late."' in got


def test_how_about_friday_is_what_they_want_to_say():
    s = web("Inbox - Gmail - Google Chrome", rows=[("row", "unread, Dana Levi , Dinner on Thursday?", 900, 250)], mail=True)
    assert lines("Write back to Dana and say sorry, I can't make Thursday, how about Friday?", s).startswith("click 900 250")


@pytest.mark.parametrize(
    "said, steps",
    [
        ("sound off and captions on", ["turn the sound off", "turn the captions on"]),
        ("go on wikipedia and find octopuses I'm doing a project", ["go on wikipedia", "find octopuses"]),
        ("Close this tab, the rest can stay.", ["Close this tab"]),
    ],
)
def test_short_ways_of_saying_it(said, steps):
    assert parts(said) == steps


def test_find_on_a_site_just_opened_is_its_search():
    s = web("Wikipedia, the free encyclopedia - Google Chrome", rows=[("combobox", "Search Wikipedia", 760, 110)], went="wikipedia.org")
    assert lines("find octopuses", s).startswith('click 760 110 "Search Wikipedia"\ntype "octopuses"')
    assert "type" not in lines("find the comments", s)


@pytest.mark.parametrize(
    "said, meant",
    [
        ("That song's been sat in here for a year and I've never once played it. Get rid of it, but leave the picture alone.", "Get rid of the song, but leave the picture alone."),
        ("This mug picture shouldn't be in here. Move it to the Pictures folder, please.", "Move the mug picture to the Pictures folder, please."),
        ("That's wrong. Delete it", "That's wrong. Delete it"),
    ],
)
def test_it_is_the_file_they_spoke_of(said, meant):
    assert chords.name_the_file(said) == meant


def test_thumbs_up_is_for_the_video():
    assert attention.THUMBS.match("Thumbs up for this one! Don't subscribe me though.")
    assert attention.THUMBS.match("give it a thumbs down")
    assert attention.THUMBS.match("he gave me a thumbs up") is None
