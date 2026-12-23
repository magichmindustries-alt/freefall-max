"""The same request in other words, and a place in a list instead of a name."""

from types import SimpleNamespace

import pytest

from freefall.audio import attention
from freefall.brain import chords, plainly, plans, rewrite, wordings
from freefall.brain.plans import Screen, lines, parts, put_right
from freefall.server.dispatch import WireGate


def web(title, rows=(), **more):
    return Screen(app="chrome", title=title, rows=[("field", "Address and search bar", 500, 50), *rows], **more)


VIDEOS = [
    ("link", "Rainy day ideas: Chess openings by Robin 7 minutes, 2 seconds", 453, 200),
    ("link", "Ten minute pasta by Pasta Lab 8 minutes, 11 seconds", 453, 400),
    ("link", "How bridges are built by B 12 minutes, 1 second", 453, 600),
    ("link", "Paper planes by P 3 minutes, 9 seconds", 453, 800),
]


@pytest.mark.parametrize(
    "said, steps",
    [
        ("show me the videos I've liked", ["open liked videos"]),
        ("find me that list of all the videos I've saved", ["open watch later"]),
        ("Is there any chance of just seeing the ones I haven't watched?", ["click unwatched"]),
        ("have a look for candles in here", ["search for candles"]),
        ("Could you show me the tunnel page for a second and then come back to this one?", ["show me the tunnel page", "go back"]),
        ("Can you send Eva a quick message, eva@example.com, to say the key is under the pot?", ["send an email to eva@example.com saying the key is under the pot"]),
        ("put the date at the top, it's the third of March", ["add 3 March at the top"]),
        ("close the shopping and the email, and leave me the other two", ["close the shopping tab", "close the email tab"]),
        ("Look up fridge for me instead.", ["Look up fridge"]),
    ],
)
def test_other_words_for_a_known_request(said, steps):
    assert [s.rstrip("?") for s in parts(said)] == steps


@pytest.mark.parametrize("said", ["show me the videos about birds", "have a look", "open the page with the mug on it", "put the kettle on", "go back to the shop", "close the door and the window"])
def test_what_is_none_of_these(said):
    assert wordings.plainer(said) is None


def test_somebody_else_on_the_email():
    assert parts("Put Sam on this as well, sam@example.com, next to Kim, and then send it off.")[0] == "add sam@example.com to this email"
    rows = [("combobox", "To recipients", 900, 300), ("field", "Message Body", 900, 500), ("button", "Send", 700, 900)]
    assert wordings.plainer("add sam@example.com") is None  # in a note: to be written there
    got = lines("add sam@example.com to this email", web("Inbox - Gmail - Google Chrome", rows, mail=True))
    assert got.startswith('click 900 300 "To recipients"\npress end\ntype ", sam@example.com"') and "Send" not in got
    assert lines("cc sam at example dot com", web("Inbox - Gmail - Google Chrome", rows, mail=True)).startswith('click 900 300 "To recipients"\npress end\ntype ", sam@example.com"')


@pytest.mark.parametrize(
    "said, name",
    [
        ("Right, the pasta one. No, wait, I've watched that, um, the one just under it.", "How bridges"),
        ("play the one above the pasta one", "Rainy day"),
        ("the one below the bridges one", "Paper planes"),
    ],
)
def test_the_one_under_another(said, name):
    got = lines(said, web("rainy day ideas - YouTube - Google Chrome", VIDEOS))
    assert name in got.split("\n")[0] and got.count("click") == 1


def test_nothing_is_under_the_last_one():
    assert "click" not in lines("the one below the paper planes one", web("rainy day ideas - YouTube - Google Chrome", VIDEOS))


def test_the_one_after_an_open_email():
    rows = [("button", "Back to Inbox", 60, 100), ("button", "Reply", 200, 400), ("button", "Older", 1200, 100), ("button", "Newer", 1100, 100)]
    s = web("Photos from the trip - Gmail - Google Chrome", rows, mail=True)
    assert lines("open the one below this", s).startswith('click 1200 100 "Older"')
    s = web("Photos from the trip - Gmail - Google Chrome", rows[:2], mail=True)
    assert lines("open the one below this", s) == 'click 60 100 "Back to Inbox"\nlook'
    listed = [("row", "Dana Levi , Dinner on Thursday?", 900, 200), ("row", "Yosef K , Photos from the trip", 900, 240), ("row", "Library , Book due soon", 900, 280)]
    s = web("Inbox (3) - Gmail - Google Chrome", listed, mail=True, ran=['click 60 100 "Back to Inbox" (ok)'], began="Photos from the trip - Gmail - Google Chrome")
    assert lines("open the one below this", s).startswith("click 900 280")


def test_back_to_the_one_with_the_mug():
    tabs = [("tab", n, 100 * (i + 1), 20) for i, n in enumerate(("YouTube", "Inbox (3) - Gmail", "Wikipedia", "Blue mug - Shop"))]
    s = web("Wikipedia - Google Chrome", tabs)
    assert lines("Go back to the one with the mug on it", s).startswith('click 400 20 "Blue mug - Shop"')
    assert lines("go back to the page with the mug on it", web("Shopping Cart - Shop - Google Chrome")).startswith("press alt+left")
    assert plainly.before_a_remark("Go back to the one with the mug on it, I had it open a minute ago.") == "Go back to the one with the mug on it"


def test_send_it_after_a_remark():
    assert plainly.after_a_remark("There, that reads very nicely now. You can send it off, please.").lower().startswith("send it off")
    assert plainly.after_a_remark("I'm not sure about this, don't. Send it") == ""


def test_a_place_counted_from_the_end():
    from freefall.brain import restraint

    assert restraint.from_the_end("Second from the bottom, please") == -2
    assert restraint.from_the_end("open the last but one email") == -2
    assert restraint.from_the_end("the third one from the end") == -3
    assert restraint.from_the_end("the last one") is None


def folder(*names, title="Documents - File Explorer", **more):
    rows = [("row", n, 300, 100 + 30 * i) for i, n in enumerate(names)]
    return Screen(app="explorer", title=title, rows=[*rows, ("combobox", "Search Documents", 900, 60)], **more)


def test_call_it_a_day_is_no_name():
    for said in ("call it a day", "name that one", "call it off"):
        assert "f2" not in lines(said, folder("Letter.docx", "Budget.xlsx"))
    assert lines("call that one Rent", folder("Letter.docx", "Budget.xlsx")) == "press f2\nlook"


def test_a_file_by_what_it_is():
    here = folder("Letter.docx", "Budget.xlsx", "Mug.jpg", "Cat.jpg")
    assert lines("open that spreadsheet", here).startswith('double 300 130 "Budget.xlsx"')
    assert "Mug" not in lines("open the picture", here)  # which of the two?


def test_both_of_them_only_when_there_are_two():
    assert lines("cut the file both of these", folder("Cat.jpg", "Garden.jpg")).startswith("press ctrl+a\npress ctrl+x")
    assert "ctrl+a" not in lines("cut the file both of these", folder("Cat.jpg", "Garden.jpg", "Letter.docx"))


def test_two_are_thrown_out_and_the_third_stays():
    said = "What a mess I've made in here. The one that's just called Untitled, you can throw that out, and Untitled two as well, but not number three, that's got my CV in it."
    got = plainly.plain(said, "delete the file untitled\ndelete the file untitled two\nkeep the file number three", "Documents")
    assert got == ["delete the file untitled", "delete the file untitled two"]
    here = folder("Untitled.docx", "Untitled 2.docx", "Untitled 3.docx")
    assert '"Untitled.docx"' in chords.lines("delete the file untitled", here)


def test_the_middle_tab():
    tabs = [("tab", n, 100 * (i + 1), 20) for i, n in enumerate(("News", "Mail", "Essay"))]
    assert lines("go to the middle tab", web("News - Google Chrome", tabs)).startswith("press ctrl+2")
    assert "ctrl" not in lines("go to the middle tab", web("News - Google Chrome", tabs[:2]))


def test_the_others_out_of_the_way():
    s = web("Bridge - Wikipedia - Google Chrome", windows=[("notepad", "a"), ("explorer", "b")])
    assert parts("Don't close anything, just put the other two away so I can see my page again.") == ["minimize everything but the browser"]
    assert lines("minimize everything but the browser", s).startswith("press win+home")


@pytest.mark.parametrize(
    "said, text, change",
    [
        ("I've put the wrong there in this, it should be T H E R E, I never get that right", "We will be over their by noon.", ("their", "there")),
        ("it's spelled K-A-T-H-R-Y-N", "Dear Kathrin,", ("Kathrin", "Kathryn")),
        ("it's the U S A", "We are in France.", None),
    ],
)
def test_a_word_they_spell_out(said, text, change):
    assert rewrite.spelled_out(said, text) == change


def test_one_part_of_the_text_to_copy():
    assert rewrite.COPY_PART.fullmatch("copy just the phone number out of this, not the name")["what"] == "phone number"
    assert rewrite.COPY_PART.fullmatch("copy the budget sheet") is None


def test_no_words_for_an_empty_note_unless_asked():
    assert not rewrite.wants_words("don't close anything, just put the other two away so I can see my page again")
    assert rewrite.wants_words("take this down for me, the boiler man came at ten")


@pytest.mark.parametrize(
    "text, right",
    [
        ("Tuesday no hang on that's the bins Wednesday any time is fine", "Wednesday any time is fine"),
        ("at eight, no wait, at nine", "at nine"),
        ("I'll wait here for you", "I'll wait here for you"),
        ("I'll come on Monday. Wait, Tuesday is a holiday", "I'll come on Monday. Wait, Tuesday is a holiday"),
        ("Don't wait, five people are coming", "Don't wait, five people are coming"),
    ],
)
def test_a_day_taken_back(text, right):
    assert put_right(text) == right


# ------------------------------------------------------------------ emails


@pytest.mark.parametrize(
    "said, question, whole",
    [
        ("So, um, tell Dana I can't do it after all, and ask her if the week after's any good.", "Is the week after any good?", "tell Dana I can't do it after all. Is the week after any good?"),
        ("ask Dana what time she wants me there", "What time do you want me there?", "reply to Dana saying What time do you want me there?"),
        ("ask Dana what time she wants me there", "What time does she want me there?", ""),
        ("tell her thanks and ask her how her mum is", "How is your mum?", "tell her thanks. How is your mum?"),
        ("ask Dana if she is in", "Shall I bring a cake, by the way?", ""),
    ],
)
def test_what_is_asked_is_put_to_them(said, question, whole):
    assert rewrite.with_question(rewrite.asks_them(said), question) == whole


def test_not_every_ask_is_for_an_email():
    assert rewrite.asks_them("ask me again tomorrow") is None
    assert rewrite.asks_them("ask for the bill") is None


def test_a_reply_that_is_left_blank():
    rows = [("button", "Reply", 200, 400), ("button", "Forward", 300, 400)]
    s = web("Dinner on Thursday? - Gmail - Google Chrome", rows, mail=True)
    assert lines("get a reply started, but leave it blank", s).startswith('click 200 400 "Reply"\ndone')
    said = "Go into Dana's email and get a reply started, but leave it blank, I'll do the writing."
    assert plainly.plain(said, "open the email from Dana\nreply to this email saying nothing", "Gmail, the inbox") == ["open the email from Dana", "reply to this email"]


@pytest.mark.parametrize(
    "task, said, ran, sent",
    [
        ("reply to this email", "get a reply started, but leave it blank", [], False),
        ("reply to this email", "", [], False),
        ("reply to this email saying I'm in", "", ['type "I\'m in." (ok)'], True),
        ("send it", "", [], True),
        ("reply that the parcel came, I'll send it myself", "", ['type "The parcel came." (ok)'], False),
        ("email a@example.com that I'll send it tomorrow", "", ['type "I\'ll send it tomorrow." (ok)'], True),
        ("tell Bob to leave it there", "", ['type "Leave it there." (ok)'], True),
    ],
)
def test_send_is_only_pressed_when_it_may_go(task, said, ran, sent):
    gate = SimpleNamespace(s=SimpleNamespace(planning=SimpleNamespace(_their_words=said, confirmed=ran), asked_now=""))
    assert (WireGate._unsent(gate, task) == "") is sent


# ------------------------------------------------------------- was that for me?


def test_right_is_not_write_before_a_choice_or_a_remark():
    for said in (
        "Right, the pasta one. No, wait, the one under it.",
        "Right, that's the letter to the council done, I think. Save it, shut Notepad.",
        "Right, it's for the book club. Put five of these in the cart for me and stop there.",
    ):
        assert attention.as_said(said) == said
    for said in ("Right, let's have a look at my email", "Right, where's my letter?", "Right, back to YouTube", "Right, tell Dana I'm in", "Right, that's enough", "Right, I need to write to Dana"):
        assert attention.as_said(said) == said
    for said in ("Right, see you at nine then.", "Right, call Dana at five", "Right dear Sam comma", "Right, a note for the milkman"):
        assert attention.as_said(said).startswith("Write ")
    assert attention.as_said("make it to instead of three") == "make it two instead of three"


def test_who_is_to_be_told_after_a_long_story():
    assert attention.tells("I'd said yes to Dana, and then my sister rang, so, um, tell Dana I can't do it") == {"dana"}
    assert attention.which_ones("Right, the pasta one. No") == {"pasta"}


# ----------------------------------------------- found again with every set


@pytest.mark.parametrize(
    "said, reply, window, steps",
    [
        ("Is there a part about the build? Show me the chapter list.", "show the full description", "YouTube, a video", ["show the full description"]),
        ("My grandpa's clock is broken, show me the video that fixes it.", "search youtube for fix broken clock", "YouTube", ["play the video about fix broken clock"]),
        ("I need to read about sharks on Wikipedia.", "search wikipedia for sharks", "Google", ["search wikipedia for sharks"]),
        ("Never mind, throw that message away.", "discard this draft", "Gmail, writing an email", ["discard this draft"]),
        ("I'm done with this letter, take it off my screen.", "delete everything", "Notepad", []),
    ],
)
def test_the_plain_words_stay_right(said, reply, window, steps):
    assert plainly.plain(said, reply, window) == steps


def test_finished_with_the_note_closes_it():
    assert parts("I'm finished with my note, get rid of it.") == ["close this window"]


def test_the_words_along_the_bottom_are_captions():
    assert attention.OF_THE_SOUND.search("could you put the words along the bottom?")
    assert attention.OF_THE_SOUND.search("switch the subtitles on")
    assert attention.OF_THE_SOUND.search("put the words in your essay") is None


@pytest.mark.parametrize(
    "said, old, reply, new",
    [
        ("It's not Tuesday, it's Friday.", "the meeting is on tuesday", "The meeting is on Friday.", "the meeting is on Friday"),
        ("put bring salt after it", "buy milk", "Buy milk\nBring salt.", "buy milk\nBring salt."),
        ("lose the first word", "My big car.", "Big car.", "Big car."),
        ("add a full stop", "buy milk", "Buy milk.", "Buy milk."),
    ],
)
def test_the_rest_of_the_text_is_left_as_it_is(said, old, reply, new):
    assert rewrite.fair(said, old, reply) == new


@pytest.mark.parametrize("said, button", [("bin that", "Delete"), ("get rid of this one", "Delete"), ("put it in the bin", "Delete"), ("put that away", "Archive"), ("put that", "")])
def test_the_open_email_goes(said, button):
    rows = [("button", "Back to Inbox", 60, 100), ("button", "Archive", 200, 100), ("button", "Delete", 300, 100), ("button", "Reply", 200, 400)]
    got = lines(said, web("Your statement is ready - Gmail - Google Chrome", rows, mail=True))
    assert (f'"{button}"' in got) if button else "click" not in got


def test_the_calculator_when_they_say_so():
    assert parts("Could you do nineteen times twenty three on the calculator and leave the answer up?") == ["open the calculator", "do 19 times 23"]
    assert parts("what's 5 plus 5 on this") == ["what's 5 plus 5"]


def test_a_dont_is_never_what_was_taken_back():
    said = "Get rid of, no, don't close anything, just put the other two away so I can see my page again."
    assert rewrite.meant(said, "Get rid of the other two so I can see my page again.") == said


def test_no_window_is_put_away_unasked():
    from freefall.brain import restraint

    assert restraint.not_asked("Minimize", "swap these two round")
    assert not restraint.not_asked("Minimize", "put this window away")


@pytest.mark.parametrize("said, hears", [("put see you at six", True), ("put happy birthday Grandma", True), ("put the kettle on", False), ("put milk in the fridge", False), ("put your shoes on", False), ("put Dana to bed", False)])
def test_words_to_put_in_the_note(said, hears):
    assert bool(attention.PUT_WORDS.match(said)) is hears


def _typed(reply, step=7):
    from freefall.commands import LineParser

    parser, out = LineParser(width=1920, height=1080, named=True), []
    for i in range(0, len(reply), step):
        out += parser.feed(reply[i : i + step])
    return [(getattr(p, "verb", "rejected"), getattr(p, "args", {}).get("text")) for p in out + parser.flush()]


@pytest.mark.parametrize("reply, want", [
    ('type "One. Two.\ndone "Written."', [("type", "One. Two."), ("done", "Written.")]),  # the quote was forgotten
    ('type "One.\n\nTwo. "Hi" he said.\nThree."\ndone "Written."\n', [("type", 'One.\n\nTwo. "Hi" he said.\nThree.'), ("done", "Written.")]),
    ('type "One. Two', [("rejected", None)]),  # cut off half way
    ('type "a"\ndone "x"', [("type", "a"), ("done", "x")]),
])  # fmt: skip
def test_a_story_over_several_lines_is_one_text(reply, want):
    assert _typed(reply) == want


def test_a_remark_before_or_after_changes_nothing():
    assert parts("My son's choosing this himself when he comes down, so just put camping stoves in the Google box and leave it at that. Don't press enter or anything, he likes to do it.") == ["type camping stoves in the search box"]
    assert parts("Would you shut the tab with all the videos on it, please? The others are fine as they are.") == ["close the videos tab"]
    assert parts("There's a photo of a tent in my Downloads. Can you move it to Pictures, please, and leave the rest where they are?") == ["open the downloads folder", "cut the file photo of a tent", "open the Pictures folder", "paste"]
    assert parts("Do they sell desk lamps? Do a search for one in this shop.") == ["search for desk lamps"]


def test_quantity_up_one_is_one_more():
    from freefall.brain import restraint

    rows = [("button", "Decrease quantity", 700, 400), ("text", "2", 750, 400), ("button", "Increase quantity", 800, 400)]
    assert restraint.set_to("quantity up one", rows).startswith("click 800 400")
    assert restraint.set_to("quantity down one", rows).startswith("click 700 400")
    assert not plainly.plain("quantity up one", "set the quantity to 1", "Shop, a product")


def test_like_in_passing_presses_nothing():
    from freefall.brain import restraint

    said = "open the paper planes one and then stop it straight away, like, so it's there ready"
    assert restraint.not_asked("like this video along with 24 other people", said)
    assert "like" not in plainly.plain(said, "play the video about paper planes\npause\nlike", "YouTube, a video")
    assert not restraint.not_asked("like this video along with 24 other people", "stop it and like it")


def test_the_files_with_numbers_go_and_the_plain_one_stays():
    def screen(names):
        return plans.Screen(app="explorer", title="Downloads - File Explorer", rows=[("row", n, 400, 200 + 30 * i) for i, n in enumerate(names)])

    said = "delete the two ones with numbers"
    all_ = ["Catalogue (1).pdf", "Catalogue (2).pdf", "Catalogue.pdf", "Ticket.pdf"]
    assert plans.lines(said, screen(all_)).startswith('click 400 200 "Catalogue (1).pdf"\npress delete')
    assert "press delete" not in plans.lines(said, screen(["Ticket (1).pdf", "Ticket (2).pdf"]))  # no plain one


def test_close_the_left_one_closes_the_left_one():
    def screen(x, ran=()):
        return plans.Screen(app="notepad", title="a - Notepad", rows=[("button", "Minimize", x - 100, 12), ("button", "Close", x, 12), ("document", "Text editor", x - 400, 500)], width=1920, ran=list(ran))

    assert plans.lines("close the left one", screen(900)).startswith("press alt+f4")
    assert plans.lines("close the left one", screen(1880)) == "press alt+tab\nlook"
    assert plans.lines("close the left one", screen(1880, ["press alt+tab (ok)"])) == ""


def test_who_is_taken_off_an_email():
    assert rewrite.off_the_mail("Could you take Rob off this email, please?") == "Rob"
    assert rewrite.without_them("Rob", "meg@example.com, rob@example.com") == "meg@example.com"
    assert rewrite.without_them("Rob", "rob@example.com") == ""
    from freefall.brain import restraint

    assert restraint.not_asked("Discard draft", "take Rob off this email")
    assert not restraint.not_asked("Discard draft", "delete this email")


def test_words_that_sound_the_same():
    assert attention.as_said("by it now please") == "buy it now please"
    assert attention.as_said("varnish it too times") == "varnish it two times"
    assert rewrite.as_it_sounds("nights", "Knights.") == "knights"
    assert rewrite.as_it_sounds("nights", "horses") == "nights"
    assert restraint_bare("reply got them thanks") == "reply got them thanks"


def restraint_bare(said):
    from freefall.brain import restraint

    return restraint.bare(said)


def test_go_and_see_if_it_is_off_and_put_it_on():
    said = "Nothing will load and my grandson says it's bound to be the wifi. Go and see if it's off, and if it is put it on, but don't fiddle with anything else in there."
    assert parts(said) == ["turn the wifi on"]
    assert attention.asks_about(said, "", [])
    assert parts("can you check if the bluetooth is on and if it is turn it off") == ["turn the bluetooth off"]
    assert parts("check if the wifi is on and turn it on") == ["check if the wifi is on and turn it on"]  # makes no sense: left as it is
    assert not attention.asks_about("Check if the kettle is off and if it is put it on", "", [])
    assert not attention.asks_about("Go and see if he's got the wifi on", "", [])


@pytest.mark.parametrize("said, left", [
    ("subscribe and like, please", "subscribe and like, please"),
    ("pause, like, subscribe", "pause, like, subscribe"),
    ("it's, like, too loud", "it's, too loud"),
])  # fmt: skip
def test_a_real_like_is_never_taken_for_a_filler(said, left):
    from freefall.brain import restraint

    assert restraint.LIKE_AS_FILLER.sub("", said) in (left, ", too loud")


def test_a_reply_with_no_email_open_asks_which_one():
    rows = [("row", f"{who}, {what}", 600, 300 + 50 * i) for i, (who, what) in enumerate([("Dana", "Lunch"), ("Library", "Book due soon"), ("Sam", "Photos")])]
    out = plans.lines("reply saying yes please", web("Inbox (3) - Gmail - Google Chrome", rows, mail=True))
    assert "Which email?" in out and "click" not in out


@pytest.mark.parametrize("said, meant", [
    ("Get rid of the library one. No wait, keep that, I still owe them a fine. It's the photos one I want gone, I've saved them all already.", "Get rid of the photos one"),
    ("Close the maps tab, no, leave that, the shopping one can go", "Close the shopping tab"),
    ("Delete the dog photo. Oh no, wait, keep that. Um, the beach photo is the one that should go.", "Delete the beach photo"),
    ("delete the budget file, no, keep it", "never mind"),
    ("turn the wifi off, no, leave it on", "never mind"),
    ("Mute it. No wait, leave it on, and make it full screen", "make it full screen"),
    ("Open notepad and mute the video, no, leave it on, and go to gmail", "Open notepad and go to gmail"),
    ("Write, sorry, I can't make Saturday. No, scratch that. Write, I'll be there on Saturday.", "Write, I'll be there on Saturday."),
    ("Open notepad. Write hello. No, scratch that. Write bye.", "Open notepad. Write bye."),
    ("write I left it, no, keep it, and go", ""),  # may be the words to write
    ("My headphones won't connect, so Bluetooth on, and the wifi, um, no, leave the wifi, that's on already, isn't it. Just the Bluetooth.", ""),
])  # fmt: skip
def test_what_they_take_back_is_not_done(said, meant):
    assert rewrite.instead(said) == meant


def test_what_is_kept_is_never_pressed():
    from freefall.brain import restraint

    said = "Get rid of the library one. No wait, keep that, I still owe them a fine. It's the photos one I want gone."
    assert restraint.taken_back(said) == {"library"}
    assert restraint.not_asked("Library, Book due soon", said, "row")
    assert not plainly.plain(said, "open the email about the library\ndelete this email", "Gmail, the inbox")
    assert rewrite.meant(said, "Get rid of the library one.") == said
    assert "Nothing was changed" in plans.lines("never mind", web("Gmail"))


def test_two_windows_swap_sides():
    def at(xs, ran=()):
        return Screen(app="notepad", title="a", rows=[("button", "Minimize", xs[1] - 90, 12), ("document", "t", xs[0], 500)], width=1920, ran=list(ran), windows=[("notepad", "a"), ("explorer", "b")])

    left, right, loose = (100, 900), (1000, 1880), (300, 1500)
    said = "swap these two round"
    over = ["press win+right"] * 2
    assert lines(said, at(left)) == "press win+right\nlook"
    assert lines(said, at(loose, over[:1])) == "press win+right\nlook"  # Windows only lets go of it at first
    assert lines(said, at(right, over)) == "press alt+tab\nlook"
    assert lines(said, at(right, [*over, "press alt+tab"])) == "press win+left\nlook"
    assert "Swapped" in lines(said, at(left, [*over, "press alt+tab", "press win+left"]))
    assert lines("put it on the right side", at(left)) == "press win+right\nlook"
    assert lines("put it on the right side", at(loose)).startswith("press win+right\ndone")


def test_small_things_with_what_is_open():
    from freefall.brain import restraint

    note = Screen(app="notepad", title="a - Notepad", typing="document", rows=[("document", "Text editor", 500, 500)])
    assert lines("paste it in here", note).startswith("press ctrl+v")
    assert parts("new line, thank you for the jumper") == ["on the next line put thank you for the jumper"]
    assert parts("new line, and then save it") == ["new line", "save it"]
    edit = plans.word_edit("It's not Tuesday, it's Friday.")
    assert (edit.old, edit.new, edit.maybe) == ("Tuesday", "Friday", True)
    assert plans.word_edit("That's not right, it's Friday") is None
    assert restraint.goes_on("Right, that's the bill. Now split it between the four of us.", 130) == "130 divided by 4"
    assert restraint.goes_on("halve it", 130) == "130 divided by 2"
    assert not restraint.goes_on("take that off the list", 130)


def test_one_less_is_pressed_once():
    from freefall.brain import restraint

    rows = [("button", "Decrease quantity", 700, 400), ("text", "3", 750, 400), ("button", "Increase quantity", 800, 400), ("link", "1 item in cart", 1700, 110)]
    assert restraint.set_to("quantity, one less", rows) == 'click 700 400 "Decrease quantity"\ndone "It is 2."'
    assert restraint.steps_asked("quantity, one less") == 1 and not restraint.counts("quantity, one less")
    assert restraint.steps_asked("two more please") == 2 and not restraint.steps_asked("set it to three")
    assert restraint.direct("what's in my basket", rows) == rows[3]
    assert rewrite.meant("Put three of them in my cart, no, sorry, only two.", "Put two of them in my cart.") == "Put two of them in my cart."


@pytest.mark.parametrize("said, steps", [
    ("Could I have a look at what I've sent, please?", ["go to sent"]),
    ("Could you clear everything off the screen so I can see my desktop?", ["show the desktop"]),
    ("I'm done with the Notepad, get rid of it", ["close Notepad"]),
    ("That song was only for the party and it's over, so get rid of it, but not the mug photo.", ["delete the song"]),
    ("It's Sam's birthday and I've forgotten again. Quick, email sam@example.com and wish him a happy birthday, and don't let on that I forgot.", ["send an email to sam@example.com saying happy birthday"]),
    ("Start a message to gill@example.com with the subject Tuesday, and leave the rest, I'll write that myself.", ["Start a message to gill@example.com with the subject Tuesday"]),
    ("Take me back to the Shop's main page.", ["go to the shop home page"]),
    ("delete the photo but not the mug photo", ["delete the photo but not the mug photo"]),  # which one?
])  # fmt: skip
def test_more_ways_to_say_it(said, steps):
    assert parts(said) == steps


def test_names_in_two_words_and_numbers_with_a_point():
    from freefall.brain import restraint

    assert attention.as_said("add butter too the list") == "add butter to the list"
    assert attention.as_said("blue tooth on please") == "Bluetooth on please"
    assert attention.as_said("I'm done with the note pad, get rid of it") == "I'm done with the Notepad, get rid of it"
    assert attention.as_said("buy a new note pad") == "buy a new note pad"
    assert restraint.sum_of("two point five times four") == "2.5 times 4 is 10."
    assert not plainly.plain("I'm done with the notepad, get rid of it", "close this window", "Calculator")


def test_switches_are_for_the_computer():
    from freefall.decide.local import starts_a_command

    assert attention.flips_a_switch("Switch the wifi off, I want the kids off the internet for a bit.")
    assert attention.flips_a_switch("Bluetooth on please")
    assert not attention.flips_a_switch("is the wifi on") and not attention.flips_a_switch("turn the lights off")
    assert starts_a_command("Could you clear everything off the screen so I can see my desktop?")
    assert not starts_a_command("could you open the window") and not starts_a_command("can you take the dog out")
    settings = Screen(app="systemsettings", title="Settings", rows=[("switch", "Dark mode", 900, 420), ("switch", "Bluetooth", 900, 360)], on={(900, 420): True, (900, 360): False})
    assert lines("Bluetooth on please", settings).startswith('click 900 360 "Bluetooth"')
    assert lines("it's far too dark, put it back to normal", settings).startswith('click 900 420 "Dark mode"')


@pytest.mark.parametrize("said", [
    "Don't forget to like and subscribe", "Please like this video and subscribe if you're new here", "hit the bell so you never miss a video", "leave a comment down below",
    "if you enjoyed this video give it a thumbs up", "subscribe for more videos like this", "turn on notifications so you don't miss out", "use code SAVE10 for ten percent off your first order",
    "check out the link in the description", "order yours today", "press one for English", "make sure to like and subscribe and hit the bell",
])  # fmt: skip
def test_what_a_video_says_starts_nothing(said):
    assert attention.from_a_video(said)


@pytest.mark.parametrize("said", [
    "like and subscribe", "like this video", "subscribe to this channel", "Smash that like button.", "click the like button and subscribe", "leave a comment saying great video", "click the link in the description",
    "Email Dana saying see you next time", "tell her thanks for watching the kids", "Write the letter and don't forget to save it", "make sure you share it with Dana", "join now", "click join now", "next question please", "hit the bell",
    "Open Notepad. Once you've done that, write hello.", "turn it up before we start", "show me the breaking news", "what's coming up next", "In this video I can't hear anything, turn it up", "scroll to the comments below", "click the link below the video",
    "use code SAVE10 for this order", "you're going to have to scroll down", "the first thing you need to do is open Word", "you need to open your settings", "for bullet points, use dots", "find me in the photo", "look up buy one get one free deals",
    "reply that I'll get back to you", "make sure you close it after that", "remember to save it as holiday plans",
    "turn on notifications for this channel", "open the shop's website", "next question mark", "press one", "find us a hotel in Rome", "save this video and share it with Dana",
])  # fmt: skip
def test_what_they_say_about_a_video_does(said):
    assert not attention.from_a_video(said)


@pytest.mark.parametrize("said, steps", [
    ("Too much going on here. Shut Settings and File Explorer, the other two can stay.", ["close Settings", "close File Explorer"]),
    ("This is so good, save it and give it a like too.", ["save this video", "like this video"]),
    ("Take them out of the cart and then, um, go back to the page with the mug on it.", ["empty the cart", "go back to the page with the mug on it"]),
    ("Would you be able to write to the dentist, that's smile@example.com, and ask if they can move my appointment from Monday to Thursday? My son's got a match on the Monday and I said I'd drive.",
     ["send an email to smile@example.com asking if they can move my appointment from Monday to Thursday"]),
])  # fmt: skip
def test_certain_without_the_model(said, steps):
    assert parts(said) == steps


def test_taking_away_goes_on_from_the_sum():
    from freefall.brain import restraint

    assert restraint.goes_on("now take away thirty eight from that", 108.0) == "108 minus 38"
    assert restraint.goes_on("take ten off that", 108.0) == "108 minus 10"
    assert rewrite.fair("make that all small letters", "PLEASE SHUT THE GATE", "please shut the gate") == "please shut the gate"


def test_a_new_subject_goes_in_the_subject():
    rows = [("field", "To recipients", 1560, 570), ("field", "Subject", 1560, 606), ("field", "Message Body", 1560, 800), ("button", "Send (Ctrl-Enter)", 1332, 1004)]
    mail = Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", rows=rows, mail=True, typing="field", typing_in="Message Body")
    for said in ("change the subject to site visit", "make the subject site visit", "put site visit as the subject", "the subject should say site visit"):
        assert lines(said, mail) == 'click 1560 606 "Subject"\ntype "Site visit"\ndone "Changed the subject."', said
    assert lines("make the subject something shorter", mail) == ""


def test_the_tab_with_the_mug_and_swapping_two_windows():
    shop = Screen(app="chrome", title="Wikipedia - Google Chrome", rows=[("tab", "Wikipedia", 593, 24), ("tab", "Blue ceramic mug - Shop", 829, 24)])
    assert lines("Go back to the one with the mug on it, I had it open a minute ago.", shop).startswith("click 829 24")
    pad = Screen(app="notepad", title="Untitled - Notepad", rows=[("button", "File", 988, 57), ("field", "Text editor", 1440, 553)], width=1920, windows=[("explorer", "This PC - File Explorer")])
    assert lines("swap these two round", pad) == "press win+left\nlook"
    found = Screen(app="chrome", title="tulips - Google Search - Google Chrome", rows=[("button", "Everything about tulips", 282, 218), ("button", "tulips - Wikipedia", 257, 314)])
    assert lines("the wikipedia one, please", found).startswith("click 257 314")


@pytest.mark.parametrize("line", ["click", "double"])
def test_a_field_with_nothing_typed_in_it_is_half_the_job(line):
    """The mail went out with its old subject: only the double-click had run."""
    from types import SimpleNamespace

    from freefall.server.dispatch import SessionBrain

    brain = SimpleNamespace(_last_line=line, _last_role="field", _launched=None, _turn_typed=[], task="Change the subject to site visit")
    assert SessionBrain.halfway(brain)
    brain._last_role = "button"
    assert not SessionBrain.halfway(brain)


def _in_parts(said: str) -> list[str]:
    return plans.parts(attention.as_said(said, True))


@pytest.mark.parametrize("said, steps", [
    ("Yep, that's good, send it off", ["send it"]),
    ("yep thats good send it off", ["send it"]),
    ("Perfect, save it", ["save it"]),
    ("Say thank you to Yosef for the photos, and tell him the beach one is my favourite.", ["reply to Yosef saying Thank you for the photos. The beach one is my favourite"]),
    ("how tall does a son flower get, google it for me", ["search google for how tall does a sunflower get"]),
    ("Where's my email gone? I had it open a minute ago. Go back to it, please.", ["go back to my email"]),
    ("Open one of those private windows.", ["open a private window"]),
    ("Open the tunnel link in another tab, I don't want to lose this page.", ["open the tunnel link in a new tab"]),
    ("That letter's really a complaint, so change its name to complaint.", ["rename the letter to complaint"]),
    ("Which one did I get last? Put them in order of date for me.", ["sort by date"]),
    ("Hide everything except what I'm writing, but don't close anything.", ["minimize everything but this window"]),
    ("Take me through to the checkout, I'll do the paying myself.", ["go to the checkout"]),
    ("See if they've got a tee pot, just a little one, there's only me drinks it.", ["search for teapot"]),
    ("make a folder called Holiday and move the beach photo into it", ["make a folder called Holiday", "cut the file beach photo", "open the Holiday folder", "paste"]),
    ("whats a quarter of a hundred and sixty", ["160 divided by 4"]),
    ("half of ninety", ["90 divided by 2"]),
    ("I'm getting two of them at eighteen pounds ninety nine each. What does that come to? Do it on here so I can see it.", ["18.99 times 2 on the calculator"]),
])
def test_loosely_worded_requests_of_the_seventeenth_set(said, steps):
    assert _in_parts(said) == steps


def test_what_they_keep_forgetting_is_no_order():
    assert _in_parts("Could you move the budget out of here and into the Desktop folder? I keep forgetting where it is.") == ["cut the file budget", "open the Desktop folder", "paste"]


def test_which_word_is_meant_is_not_written():
    assert attention.as_said("Type see you at ate o'clock. The number, I mean, not the food.") == "Type see you at eight o'clock"
    assert attention.as_said("Make it the green one. The blue, I mean, not the red") .endswith("not the red")


def test_the_other_switch_is_meant():
    assert rewrite.instead("Dark mode off. No, wait, leave that how it is, it's the bluetooth I meant.") == "turn off the bluetooth"


def test_an_address_said_aloud_is_never_changed():
    said = "email the plumber it's pipes at example dot com and say Tuesday no hang on that's the bins Wednesday"
    assert rewrite.meant(said, "Email the plumber at example dot com and say Wednesday.") == said


from freefall.brain import restraint


def test_the_checkout_is_not_the_buy_button():
    assert restraint.not_asked("Buy now", "right, take me through to the checkout, I'll do the paying myself")
    assert restraint.not_asked("Buy Now", "go to the checkout")
    assert not restraint.not_asked("Proceed to checkout", "go to the checkout")
    assert not restraint.not_asked("Buy now", "buy it")


def test_a_switch_that_is_right_already_is_left_alone():
    said = "Check the bluetooth for me. If it's on, turn it off, and if it's off already just leave it be."
    assert restraint.way_wanted(said, "Bluetooth") == "off"
    assert restraint.way_wanted("turn on the wifi", "Wi-Fi") in ("on", "")
    assert restraint.way_wanted("turn on the bluetooth", "Bluetooth") == "on"
    assert restraint.way_wanted("press the bluetooth switch", "Bluetooth") == ""
    assert plainly.plain(said, "open settings\nturn off bluetooth") == ["turn off bluetooth"]


def test_the_time_of_night_does_not_belong_in_a_switch():
    said = "It's gone eleven at night and this white screen is blinding me. Can you put that dark thing on, the dark mode?"
    assert plainly.plain(said, "turn on dark mode") == ["turn on dark mode"]


def test_their_channel_is_not_their_videos():
    said = "Whoever makes these is marvellous. Take me to their channel, I want to see what else they've done."
    assert plainly.plain(said, "open the channel\nshow me the videos of this channel", "YouTube, a video") == ["open the channel"]


def test_a_sum_buys_nothing():
    said = "I'm getting two of them at eighteen pounds ninety nine each. What does that come to?"
    assert plainly.plain(said, "set the quantity to 2\nmultiply 18.99 by 2", "Calculator") == ["multiply 18.99 by 2"]


_TABS = [("tab", "A tour of Mars - YouTube", 120, 12), ("tab", "Inbox (3) - Gmail", 300, 12)]


@pytest.mark.parametrize("said", ["go back to my email", "open my email", "switch to gmail", "take me back to my email"])
def test_an_email_that_is_open_in_a_tab_is_gone_back_to(said):
    s = plans.Screen(app="chrome", title="A tour of Mars - YouTube - Google Chrome", rows=_TABS)
    assert plans.lines(plans.parts(said)[0], s).startswith("click 300 12")
    assert "mail.google.com" in plans.lines("open my email", plans.Screen(app="chrome", title="YouTube - Google Chrome", rows=_TABS[:1]))


def test_who_is_to_be_thanked_is_heard():
    assert attention.tells("Say thank you to Yosef for the photos") == {"yosef"}
    assert attention.tells("Tell Dana I can't") == {"dana"}


def test_a_share_is_typed_on_the_calculator():
    assert restraint.sum_keys("fifteen per cent of 200") == "200*0.15"


def test_a_front_page_needs_no_verb():
    assert plans.parts("wikipedia front page") == ["go to the wikipedia home page"]


@pytest.mark.parametrize(
    "said, steps",
    [
        ("my husband's on the phone, kill the sound for a minute", ["mute"]),
        ("them words along the bottom are in the way", ["turn off the captions"]),
        ("yes please, sign me up to this channel so i get all the new ones", ["subscribe"]),
        ("file Dana's invite away out of the inbox, but I want to keep it", ["open the email from Dana", "archive this email"]),
        ("yes i want it, order it for me now please", ["buy it"]),
        ("let me have a look at my shopping basket", ["go to the cart"]),
        ("that's everything, take me to the till", ["go to the checkout"]),
        ("it mentions a river further down, take me to that", ["click river"]),
        ("line them all up by what type they are", ["sort by type"]),
        ("that letter belongs with my homework stuff, shift it over there", ["cut the file letter", "open the homework folder", "paste"]),
        ("underneath that put pick up the dry cleaning", ["on the next line write pick up the dry cleaning"]),
        ("the dark screen is giving me a headache, normal please", ["turn off dark mode"]),
        ("pop open the settings thing for me", ["open settings"]),
        ("can i have a calculator", ["open calculator"]),
        ("make me a copy of the dog picture in my downloads", ["copy the file dog picture", "open the downloads folder", "paste"]),
    ],
)
def test_more_other_words(said, steps):
    assert parts(said) == steps


@pytest.mark.parametrize(
    "said",
    ["file the report", "the dark theme is lovely, keep it", "order it by date", "write down kill the sound of the bells", "put it under that", "cut the sound cable", "i have a calculator"],
)
def test_and_not_these(said):
    assert parts(said) == [said] or parts(said)[0] not in ("mute", "buy it", "turn off dark mode", "archive this email")


def test_a_dozen_is_twelve():
    assert restraint._digits("a dozen of those") == "12 of those"
    assert restraint._digits("half a dozen eggs") == "6 eggs"
    assert restraint._digits("two dozen") == "24"


def test_twelve_twelves():
    assert restraint.sum_of("twelve twelves are what again") == "12 times 12 is 144."
    assert restraint.sum_of("what are seven eights") == "7 times 8 is 56."
    assert restraint.sum_of("two sixes") == "2 times 6 is 12."


@pytest.mark.parametrize("said, whole", [("plus a hundred and twenty five on that", "250 plus 125"), ("stick another ten on that", "250 plus 10"), ("now take nine off that", "250 minus 9")])
def test_a_sum_goes_on_with_what_is_there(said, whole):
    assert restraint.goes_on(said, 250) == whole


def test_a_phone_number_is_written_in_digits():
    assert plans.in_digits("oh seven seven double oh nine double oh one two three") == "07700900123"
    assert plans.in_digits("call oh one six one, four nine six, oh double one two") == "call 0161 496 0112"
    assert plans.in_digits("one two three go") == "one two three go"
    assert plans.in_digits("oh one more thing") == "oh one more thing"


ITEM = [("button", "1 items in cart", 1700, 110), ("button", "Decrease quantity by one", 700, 273), ("text", "1", 750, 273), ("button", "Increase quantity by one", 797, 273), ("button", "Add to Cart", 777, 316)]
CART = [("button", "3 items in cart", 1700, 110), ("button", "Delete", 166, 236), ("button", "Proceed to checkout", 89, 322)]


def test_so_many_of_the_mugs_in_the_cart():
    assert restraint.set_to("grab me two of the mugs for the twins", ITEM).split("\n")[:-1] == ['click 797 273 "Increase quantity by one"', 'click 777 316 "Add to Cart"']
    assert restraint.set_to("get me a dozen of those mugs, it's the church sale", ITEM).count("Increase") == 11
    assert restraint.set_to("actually make it three altogether in the basket", ITEM).count("Increase") == 1  # one is in it already
    assert restraint.set_to("make it one altogether", ITEM) == ""
    assert not restraint.not_asked("Add to Cart", "grab me two of the mugs for the twins")


def test_some_of_them_stay_in_the_cart():
    assert "Nothing was changed" in restraint.set_to("set the quantity to 1", CART)
    assert restraint.throws_all_out("Delete", "set the quantity to 1")
    assert not restraint.throws_all_out("Delete", "set the quantity to 0")
    assert not restraint.throws_all_out("Delete", "take the mug out of the cart")


def test_only_their_numbers_go_into_the_calculator():
    said = "plus a hundred and twenty five on that"
    assert restraint.strange_number(said, [], "100", True) and restraint.strange_number(said, [], "23", False)
    assert not restraint.strange_number(said, [], "+125", True) and not restraint.strange_number(said, [], "12", False)
    assert not restraint.strange_number("twenty percent off 450", [], "450*0.8", True)
    assert not restraint.strange_number("how many minutes are in 3 days", [], "3*24*60", True)
    assert not restraint.strange_number("add 5", [("text", "Display is 250", 1, 1)], "250+5", True)


def test_the_front_page_of_the_site():
    s = web("Blue ceramic mug - Shop - Google Chrome", [("button", "Shop", 60, 110), ("button", "Add to Cart", 777, 316)])
    for said in ("go back to the front page of the shop", "go to the home page"):
        assert lines(said, s).startswith("click 60 110")
    assert "60 110" not in lines("go to the bbc home page", s)


def test_a_remark_is_no_second_file():
    s = folder("Budget.xlsx", "Letter.docx")
    assert "all of them" not in lines("bin the budget, we've redone it all anyway", s)
    assert lines("delete the budget and the letter", s).startswith("click")


def test_an_address_stays_whole():
    said = "start an email to mum at example dot com about sunday lunch, but I'll finish it later so don't send"
    assert plainly.plain(said, "write an email to example dot com about sunday lunch, don't send it", "Gmail, the inbox") == ["write an email to mum at example dot com about sunday lunch, don't send it"]


def test_is_there_a_video_on_it_wants_the_video():
    said = "Grandad's clock has stopped dead again. Is there a video on mending them?"
    assert plainly.worth_asking(said) and plainly.plain(said, "search youtube for mending clocks", "YouTube")
    assert not plainly.worth_asking("is there a bank holiday on Monday?")


def test_the_nearest_practice_sentences_come_last():
    near = plainly.like_this("can you mute this for a sec", "YouTube, a video")
    assert 0 < len(near) <= 6 and any("mute" in commands for *_, commands in near)
    asked = plainly.question("can you mute this for a sec", "YouTube, a video")
    fixed = plainly.question("xyzzy plugh", "YouTube, a video")
    assert asked[: len(fixed) - 1] == fixed[:-1]  # what it has read already stays in front


@pytest.mark.parametrize(
    "said, reply, window",
    [
        ("give this video a thumbs up", "like", "YouTube, a video"),
        ("click on the guy who made this video", "click the channel logo", "YouTube, a video"),
        ("subscribe to these guys", "subscribe", "YouTube"),
        ("Play the third, no, the second one.", "play the second video", "YouTube"),
        ("Put three of them in my cart, no, sorry, only two.", "set the quantity to 2\nadd it to the cart", "Shop"),
        ("seven hundred and twenty divided by eight, sorry, by nine", "what is 720 divided by 9", "Calculator"),
        ("Close every window, I'm off home.", "close all windows", "Calculator"),
        ("get rid of this email", "delete this email", "Gmail, an open email"),
        ("Take the last sentence out, on second thoughts I'd rather not bring up the vase.", "delete the last sentence", "Notepad"),
        ("make this video bigger", "full screen", "YouTube, a video"),
    ],
)
def test_right_commands_are_taken(said, reply, window):
    assert plainly.plain(said, reply, window) == reply.split("\n")


def test_the_file_they_named_keeps_its_name():
    assert plainly.plain("play my song file, the mp3 one", "play the file", "Downloads") == ["open the file song"]


@pytest.mark.parametrize(
    "said, reply, window",
    [
        ("minimize everything", "minimize this window", "Notepad"),
        ("close the left one", "close this window", "Notepad"),
        ("open chess openings", "search youtube for chess openings", "YouTube"),
        ("put the bank one and the library one away", "archive this email", "Gmail, an open email"),
        ("delete the third one and the second one", "delete the second one", "Documents"),
        ("keep shopping", "go to the cart", "Shop"),
        ("scroll to the comments", "scroll to the bottom", "YouTube, a video"),
        ("move eight to nine", "what is 8 times 9", "Notepad"),
    ],
)
def test_and_wrong_ones_are_not(said, reply, window):
    assert plainly.plain(said, reply, window) == []


@pytest.mark.parametrize("said", ["new line, thank you for the jumper", "thank you for the jumper", "I said to him, kill the sound"])
def test_words_to_write_are_no_request(said):
    assert wordings.plainer(said) is None


def test_a_request_after_a_remark():
    assert wordings.plainer("my mum's cooking, get me a calculator") == ["open calculator"]


@pytest.mark.parametrize(
    "said, reply, window, commands",
    [
        ("Open the old clock one for me, but don't press like or anything, I only want to watch it.", "play the video about the old clock\nunlike", "YouTube", ["play the video about the old clock"]),
        ("I think I hit like by accident, can you take it off again?", "unlike", "YouTube, a video", ["unlike"]),
        ("make it bigger first, two or three goes, and then get the print box up", "make the text bigger\nmake the text bigger\nprint this page", "web", ["make the text bigger", "print this page"]),
        ("make it two and put them in the cart. No paying today though.", "set the quantity to 2\nadd it to the cart\ngo to the cart", "Shop", ["set the quantity to 2", "add it to the cart"]),
        ("add it to the cart and show me the cart", "add it to the cart\ngo to the cart", "Shop", ["add it to the cart", "go to the cart"]),
        ("The one that's just called Untitled, throw that out, and Untitled two as well, but not number three", "delete Untitled\ndelete Untitled two\nkeep number three", "Documents", ["delete Untitled", "delete Untitled two"]),
        ("Save it for me, and then take me to the main YouTube page", "save this video\ngo to the youtube home page", "YouTube, a video", ["save this video", "go to the youtube home page"]),
    ],
)
def test_no_more_than_they_asked(said, reply, window, commands):
    assert plainly.plain(said, reply, window) == commands


def test_that_one_in_the_list_is_the_one_they_named():
    rows = [("row", "unread, Dana Levi, Dinner on Thursday?", 1, 1), ("row", "Bank, Your statement is ready", 1, 2), ("button", "Archive", 1, 3)]
    said = "The bank's sent me the usual thing. Archive that one."
    assert plainly.whose_email(["archive this email"], said, "Gmail, the inbox", rows) == ["open the email from Bank", "archive this email"]
    assert plainly.whose_email(["archive this email"], "archive that one", "Gmail, the inbox", rows) == []  # which one?
    assert plainly.whose_email(["archive this email"], "archive this", "Gmail, an open email", rows) == ["archive this email"]


def test_the_photo_in_the_middle():
    s = folder("Beach.jpg", "Kitchen.jpg", "Wedding.jpg", title="Pictures - File Explorer")
    for said in ("open the middle photo", "open the photo in the middle"):
        assert "Kitchen.jpg" in lines(said, s)
    assert "middle" not in lines("open the middle photo", folder("Beach.jpg", "Wedding.jpg", title="Pictures - File Explorer"))


def test_a_tab_of_the_page_is_not_one_of_the_browser():
    s = web("Sky School - YouTube - Google Chrome", [("tab", "Sky School - YouTube", 120, 12), ("tab", "Videos", 400, 400)])
    assert lines("go to the Videos tab", s).startswith("click 400 400")
    assert lines("go to the youtube tab", s).startswith("click 120 12")


def test_paste_it_into_a_folder():
    assert parts("paste it into the desktop folder") == ["open the desktop folder", "paste"]


def test_back_to_the_internet():
    assert wordings.plainer("right, back to the internet please") == ["go to the browser"]
    assert wordings.plainer("I'm back to the internet") is None


@pytest.mark.parametrize(
    "said, reply, window, commands",
    [
        ("dog pic", "open the folder dog pic", "Pictures", ["open the dog pic"]),
        ("the one with the videos", "search google for the one with the videos", "Google", []),
        ("Check the bluetooth for me. If it's on, turn it off, and if it's off already just leave it be.", "check the bluetooth\nturn off bluetooth", "the desktop", ["turn off bluetooth"]),
    ],
)
def test_the_reply_is_put_right(said, reply, window, commands):
    assert plainly.plain(said, reply, window) == commands


@pytest.mark.parametrize(
    "said, commands",
    [
        ("stop me getting this channel's videos, i've gone off it", ["unsubscribe"]),
        ("go back to where all the videos are, the youtube main page", ["go to the youtube home page"]),
        ("close this email and show the others", ["go back to the inbox"]),
        ("what's that tunnel bit on this page, click it", ["click tunnel"]),
        ("how do i make a lasagne, look it up", ["search google for how do i make a lasagne"]),
        ("what's in the news today", ["search google for news today"]),
        ("first tab again please", ["go to the first tab"]),
        ("move one tab along to the right", ["next tab"]),
        ("go one tab back", ["previous tab"]),
        ("star this page for me", ["bookmark this page"]),
        ("can i have a new folder named holiday", ["make a new folder called holiday"]),
        ("park this on the left half", ["put this window on the left"]),
        ("make this window smaller, put it down on the taskbar", ["minimize this window"]),
        ("no internet, sort it out", ["turn on the wifi"]),
        ("i want youtube as well, but leave this page where it is", ["open youtube in a new tab"]),
        ("copy dog onto the desktop", ["copy the file dog", "open the desktop folder", "paste"]),
        ("get rid of that bank email", ["open the email from bank", "delete this email"]),
        ("use the calculator, three hundred and forty five plus six hundred and seventy eight", ["open the calculator", "three hundred and forty five plus six hundred and seventy eight"]),
        ("calculator please, a hundred and forty four divided by twelve", ["open the calculator", "a hundred and forty four divided by twelve"]),
    ],
)
def test_more_ways_of_saying_it(said, commands):
    assert parts(said) == commands


def test_closing_an_email_is_not_closing_the_tab():
    assert plainly.plain("close this email", "close this tab", "Gmail, an open email") == []
    assert plainly.plain("you can shut this, I've decided against it", "close this tab", "Shop") == ["close this tab"]
    s = web("Dinner on Thursday? - Gmail - Google Chrome", [("button", "Back to Inbox", 300, 160), ("button", "Reply", 400, 600)], mail=True)
    assert lines("close this email", s).startswith('click 300 160 "Back to Inbox"')


def test_right_is_not_write_before_a_question():
    for said in ("right, who wants a cup of tea", "right go on then carry on playing", "Right, what a day"):
        assert attention.as_said(said) == said
    assert attention.as_said("Right, call Dana at five") == "Write call Dana at five"


@pytest.mark.parametrize("said", ["dad what time is the football on tonight, do you know", "Mum, can you turn it down?", "right, who wants a cup of tea", "Does anyone want a biscuit?"])
def test_said_to_one_of_us(said):
    assert attention.to_one_of_us(said)


@pytest.mark.parametrize("said", ["open mum's email", "Mom wants to know how many legs a spider has", "dad is asking what twelve times seven is", "who won the football last night", "tell mum I'm on my way"])
def test_not_said_to_one_of_us(said):
    assert not attention.to_one_of_us(said)


def test_what_changes_every_day_is_looked_up():
    s = web("A tour of Mars - YouTube - Google Chrome", [("tab", "A tour of Mars - YouTube", 120, 12)])
    for said in ("what's the weather today", "will it rain tomorrow", "who won the football last night", "what time does Tesco close tonight"):
        assert lines(said, s).startswith(f'press ctrl+t\ntype "{said}"\npress return'), said
    assert 'type "is it going to rain"' in lines("check if it's going to rain", s)
    for said in ("is it cold in this video", "who won the world cup in 1966", "what's the score", "what time does the party start", "what does it say about the weather on this page"):
        assert "type" not in lines(said, s), said
    assert lines("what's the weather today", web("weather today - Google Search - Google Chrome", [])) == ""


def test_carry_on_shopping():
    assert lines("carry on shopping, back to the mug", web("Shopping Cart - Shop - Google Chrome", [])).startswith("press alt+left")
    assert lines("continue shopping", web("Shopping Cart - Shop - Google Chrome", [("link", "Continue shopping", 5, 6)])).startswith("click 5 6")


def test_out_of_full_screen_as_it_was():
    full = web("Fixing an old clock - YouTube - Google Chrome", [("button", "Exit full screen keyboard shortcut f", 1800, 1050)])
    for said in ("ok that's big enough, back to how it was", "normal size"):
        assert lines(said, full).startswith("click 1800 1050"), said
    assert lines("normal size", web("A tour of Mars - YouTube - Google Chrome", [])).startswith("press ctrl+0")


def test_and_then_is_no_line():
    assert 'type "kind regards\\nBob"' in lines("put kind regards and then Bob", Screen(app="notepad", title="*Untitled - Notepad", typing="document"))


def test_like_it_and_follow_them():
    assert attention.LIKES_IT.fullmatch("like it and follow them as well")
    assert not attention.LIKES_IT.fullmatch("like it and subscribe for more videos like this")


@pytest.mark.parametrize(
    "said, command",
    [
        ("it's too big now, bring it down a bit", "make the text a bit smaller"),
        ("make it a bit bigger", "make the text a bit bigger"),
        ("it's a bit small, make it bigger", "make the text bigger"),
    ],
)
def test_a_bit_is_one_step(said, command):
    assert plainly.plain(said, command.replace("a bit ", ""), "web") == [command]


def test_a_named_email_is_not_words_of_a_text():
    assert restraint.THINGS.search("that bank email") and not restraint.THINGS.search("the bit about dogs")


@pytest.mark.parametrize(
    "said, commands",
    [
        ("thank yosef for the pictures and then go back to the list", ["reply to yosef saying Thank you for the pictures", "go back to the inbox"]),
        ("have a look in the trash, i think i binned something by mistake", ["go to trash"]),
        ("where do i find the messages i never finished", ["go to drafts"]),
        ("where's the calculator, bring it up", ["open the calculator"]),
        ("where did my downloads go, open that", ["open the downloads folder"]),
        ("what have i got lying around on my desktop", ["open the desktop folder"]),
        ("what have i been watching lately", ["open history"]),
        ("can i have a blank tab", ["open a new tab"]),
        ("the bottom one", ["open the last one"]),
        ("the top one please", ["open the first one"]),
        ("take me to the end of this article", ["scroll to the bottom"]),
        ("half and half, this one on the right", ["put this window on the right"]),
        ("let's peek inside my basket", ["go to the cart"]),
        ("right that's me done, off to the till then", ["go to the checkout"]),
        ("get me out of the basket and onto the shop's home screen", ["go to the home page"]),
        ("one fewer than that, and add them", ["take one off", "add it to the cart"]),
        ("do they have any cups", ["search for cups"]),
        ("i love this lot, let me know when they post anything new", ["subscribe"]),
        ("flight mode basically, so no wifi and no bluetooth", ["turn off the wifi", "turn off bluetooth"]),
        ("calculator, add two hundred and fifty, a hundred and seventy five and seventy five", ["open the calculator", "250 plus 175 plus 75"]),
        ("scrap that and write dear sir", ["scrap that text", "write dear sir"]),
    ],
)
def test_still_more_ways_of_saying_it(said, commands):
    assert parts(said) == commands


@pytest.mark.parametrize("said", ["do they have to go", "let me know when he makes dinner", "i didn't tell you about the top one", "add milk, eggs and bread", "where did my keys go", "off to the shops then"])
def test_passing_words_are_no_command(said):
    assert wordings.plainer(said) is None


def test_two_numbers_with_a_comma_between_them():
    assert restraint._digits("two hundred and fifty, a hundred and five") == "250, 105"
    assert restraint._digits("two thousand, five hundred and six") == "2506"
    assert restraint.sum_keys("250 plus 175 plus 75") == "250+175+75"
    assert restraint.sum_keys("2 plus 3 times 4") == ""  # it would work that out in another order


@pytest.mark.parametrize(
    "said, reply, window, commands",
    [
        ("whose channel is this, i'd like to see all their stuff", "open the channel", "YouTube, a video", ["open the channel"]),
        ("i really didn't like that, give it the downward thumb", "dislike", "YouTube, a video", ["dislike"]),
        ("mm this is boring, put something else on", "next video", "YouTube, a video", ["next video"]),
        ("say i'll be there at nine", "reply i'll be there at nine", "Gmail, writing an email", ["write i'll be there at nine"]),
        ("yeah three's right, pop them in", "set the quantity to 3\nadd it to the cart", "Shop", ["set the quantity to 3", "add it to the cart"]),
        ("just get me one right now, don't mess about", "buy it", "Shop", ["buy it"]),
        ("get me one of those", "buy it", "Shop", []),
        ("is the wifi even switched on", "turn on the wifi", "Settings", []),
        ("what's in my cart", "what is the cart", "Shop", []),
    ],
)
def test_the_plain_words_of_the_twentieth_set(said, reply, window, commands):
    assert plainly.plain(said, reply, window) == commands


@pytest.mark.parametrize("said, asked", [("whose channel is this, i'd like to see all their stuff", True), ("how tall is mount everest", False), ("what's in my cart", False), ("Is bluetooth on right now?", False)])
def test_a_question_that_wants_something_opened(said, asked):
    assert plainly.worth_asking(said) is asked


def test_the_email_under_the_first_one():
    rows = [("row", "Dana Levi, Dinner on Thursday?", 900, 250), ("row", "Bank, Your statement is ready", 900, 290), ("row", "Library, Book due soon", 900, 330)]
    s = web("Inbox (3) - Gmail - Google Chrome", rows, mail=True)
    assert lines("the email under the first one", s).startswith("click 900 290")
    assert lines("open the email above the last one", s).startswith("click 900 290")


def test_a_comma_straight_after_a_word():
    edit = plans.word_edit("add a comma straight after the hi")
    assert (edit.old, edit.new, edit.do) == ("hi", ",", "mark")


def test_a_file_that_is_pulled_up_is_opened():
    assert restraint.opens_file("pull up the budget spreadsheet", "explorer", "row")
    assert restraint.opens_file("i've got to do my set books, show me the list", "explorer", "row")
    assert not restraint.opens_file("rename the budget spreadsheet", "explorer", "row")


def test_it_was_a_dog():
    edit = plans.word_edit("it was a dog not a cat")
    assert (edit.old, edit.new, edit.maybe) == ("cat", "dog", True)
