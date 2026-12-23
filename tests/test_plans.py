"""Requests whose lines are written in code, step by step (brain/plans.py)."""

import datetime

import pytest

from freefall.audio import attention
from freefall.brain import plans, restraint
from freefall.brain.plans import Screen
from freefall.decide.local import starts_a_command

BAR = [
    ("taskbar", "Google Chrome - 1 running window pinned", 500, 1060),
    ("taskbar", "Notepad pinned", 540, 1060),
    ("taskbar", "File Explorer - 3 running windows", 580, 1060),
]
ADDRESS = ("field", "Address and search bar", 700, 60)
YOUTUBE = Screen(
    app="chrome",
    title="YouTube - Google Chrome",
    rows=[
        *BAR,
        ADDRESS,
        ("combobox", "Search", 640, 104),
        ("button", "Subtitles/closed captions (c)", 900, 750),
        ("button", "Full screen (f)", 1000, 750),
        ("button", "Theater mode (t)", 960, 750),
        ("button", "Settings", 930, 750),
    ],
    windows=[("explorer", "Homework")],
    on={(900, 750): False},
)
MAIL = [
    ("field", "To recipients", 900, 400),
    ("field", "Subject", 900, 440),
    ("field", "Message Body", 900, 600),
    ("button", "Send (Ctrl-Enter)", 700, 900),
]


@pytest.mark.parametrize(
    "said, steps",
    [
        ("open chrome, go to youtube and search for jazz", ["open chrome", "go to youtube", "search for jazz"]),
        ("Hey, can you open notepad and write milk, eggs and bread?", ["open notepad", "write milk, eggs and bread?"]),
        ("search for jazz and play the first video", ["search for jazz", "play the first video"]),
        ("like and subscribe", ["like", "subscribe"]),
        ("open the pasta video and then go back", ["open the pasta video", "go back"]),
        ("Open notepad. Write hello.", ["Open notepad", "Write hello."]),
        ("turn the bluetooth on and the wifi off", ["turn on the bluetooth", "turn off the wifi"]),
        ("turn on dark mode in settings", ["open settings", "turn on dark mode"]),
        ("delete the email from the bank", ["open the email from the bank", "delete this email"]),
    ],
)
def test_a_request_with_steps_is_done_one_step_at_a_time(said, steps):
    assert plans.parts(said) == steps


@pytest.mark.parametrize(
    "said",
    [
        "write milk, eggs and bread",
        "search for how to start and stop a car",
        "search for cute cats and dogs",
        "reply that I will be there and bring a cake",
        "send an email to Dana saying I am late and ask her to wait",
        "play the video called stop and go",
        "hold shift and press a",
        "scroll down until you see the comments and click the first one",
        "if it rains open spotify and play jazz",
        "go to the channel but don't subscribe",
        "abre el bloc de notas y escribe \u00e9xito",
    ],
)
def test_what_cannot_be_cut_for_sure_stays_whole(said):
    assert plans.parts(said) == [said]


@pytest.mark.parametrize(
    "said, first",
    [
        ("go to youtube", "press ctrl+l"),
        ("search for llt videos", 'click 640 104 "Search"'),
        ("google the weather in Phoenix", "press ctrl+l"),
        ("open wikipedia in a new tab", "press ctrl+t"),
        ("open notepad", 'click 540 1060 "Notepad pinned"'),
        ("switch to file explorer", "hold ctrl"),
        ("open spotify", "press win"),
        ("turn on the captions", 'click 900 750 "Subtitles/closed captions (c)"'),
        ("turn the captions off", 'done "Captions is off."'),
        ("make it full screen", 'click 1000 750 "Full screen (f)"'),
        ("open settings", "press win"),
        ("turn it up a little", "press volumeup"),
    ],
)
def test_certain_requests_need_no_model(said, first):
    assert plans.lines(said, YOUTUBE).splitlines()[0] == first


def test_the_words_are_typed_as_they_were_said():
    assert 'type "llt videos"' in plans.lines("Search for llt videos.", YOUTUBE)
    pad = Screen(app="notepad", title="Untitled - Notepad", typing="document")
    assert plans.lines("write call Shayna Kwolek at five.", pad).startswith('type "call Shayna Kwolek at five"\n')
    assert plans.lines("add milk and eggs to the list", pad).splitlines()[2] == 'type "milk\\neggs"'


@pytest.mark.parametrize(
    "said",
    [
        "write a poem about the sea",
        "write my name",
        "search for it",
        "open the second video",
        "open the email",
        "play some music",
        "click the channel logo",
        "write three reasons to read",
    ],
)
def test_what_is_not_certain_is_left_to_the_model(said):
    assert plans.lines(said, YOUTUBE) == ""


def test_a_search_right_after_going_somewhere_waits_for_its_box():
    blank = Screen(app="chrome", title="YouTube - Google Chrome", rows=[ADDRESS], went="youtube.com")
    assert plans.lines("search for jazz", blank) == plans.WAIT


def test_without_a_browser_in_front_it_comes_first():
    desktop = Screen(rows=BAR)
    lines = plans.lines("go to youtube", desktop).splitlines()
    assert lines[0].startswith('click 500 1060 "Google Chrome') and lines[-1] == "look"
    desktop.ran = ['click 500 1060 "Google Chrome" (ok)']
    assert plans.lines("go to youtube", desktop) == ""  # it did not come: the model takes a look


def test_a_mail_whose_words_were_said():
    said = "send an email to noa@example.com with the subject lunch and say let's meet at noon"
    inbox = Screen(app="chrome", title="Inbox - Gmail", mail=True, rows=[("button", "Compose", 60, 170)])
    assert plans.lines(said, inbox) == 'click 60 170 "Compose"\nlook'
    form = Screen(app="chrome", title="Inbox - Gmail", mail=True, rows=MAIL)
    lines = plans.lines(said, form)
    assert 'type "noa@example.com"' in lines and 'type "Lunch"' in lines and 'type "Let\'s meet at noon."' in lines
    assert "Send" not in lines
    form.ran = ['type "Let\'s meet at noon." (ok)']
    assert plans.lines(said, form).startswith('click 700 900 "Send (Ctrl-Enter)"')
    # Words about the mail are not the words of the mail.
    assert plans.lines("send an email to noa@example.com saying that she is late", form) == ""


@pytest.mark.parametrize(
    "asked, said",
    [
        ("what is 12 times 7", "12 times 7 is 84."),
        ("What's a hundred and twenty plus forty five?", "120 plus 45 is 165."),
        ("how much is fifteen percent of 80", "15 percent of 80 is 12."),
        ("what is two hundred and five plus one", "205 plus 1 is 206."),
        ("what is 3 + 4 * 2", "3 + 4 * 2 is 11."),
        ("what's the square root of 81", "The square root of 81 is 9."),
        ("calculate 9 times 9 on the calculator", "9 times 9 is 81."),
        ("what is the capital of France", ""),
    ],
)
def test_sums_are_worked_out_in_code(asked, said):
    assert restraint.sum_of(asked) == said


def test_what_the_user_said_not_to_do_is_not_done():
    assert restraint.not_asked("Send (Ctrl-Enter)", "write an email to Noa about Friday but don't send it")
    assert restraint.not_asked("Subscribe", "go to the channel but don't subscribe")
    assert not restraint.not_asked("Dislike this video", "I don't like this video")


def test_a_window_is_closed_only_when_asked():
    rows = [("button", "Minimize", 1780, 16), ("button", "Close", 1890, 16), ADDRESS, ("button", "Close", 900, 500)]
    assert restraint.closes_window("Close", (1890, 16), rows, "chrome")
    assert not restraint.closes_window("Close", (900, 500), rows, "chrome")  # a message in the page


@pytest.mark.parametrize(
    "said", ["take the mug out of my cart", "turn the captions off", "move the mouse to the corner", "archive this email"]
)
def test_a_verb_and_a_thing_only_a_computer_has_is_for_it(said):
    assert starts_a_command(said)


@pytest.mark.parametrize(
    "said", ["open the window, it's hot in here", "write your name on the page", "play outside with your sister", "turn the oven off"]
)
def test_the_same_start_said_to_a_person_is_thought_about(said):
    assert not starts_a_command(said)


# ------------------------------------------------------------ said another way


@pytest.mark.parametrize(
    "said, steps",
    [
        # The user puts it right in the same breath.
        ("search for dogs, I mean cats", ["search for cats"]),
        ("open notepad, no, open the calculator", ["open the calculator"]),
        ("search for red shoes, no wait, blue shoes", ["search for blue shoes"]),
        ("write I mean it", ["write I mean it"]),
        # One sentence, two things to do.
        ("play a video about volcanoes", ["search youtube for volcanoes", "play the first video"]),
        ("make a note that says buy milk", ["open notepad", "write buy milk"]),
        ("find my homework folder and open it", ["open my homework folder"]),
        ("open the essay from the homework folder", ["open the homework folder", "open the essay"]),
        ("put this in the trash", ["delete this email"]),
        ("make everything dark", ["turn on dark mode"]),
        ("keep playing", ["play the video"]),
        # Commas alone, after a search too; not inside what is searched for.
        (
            "go to youtube, search for piano music, play the first one, and make it full screen",
            ["go to youtube", "search for piano music", "play the first one", "make it full screen"],
        ),
        ("search for red, white and blue flags", ["search for red, white and blue flags"]),
        ("type in funny cats and press enter", ["type in funny cats and press enter"]),
    ],
)
def test_the_same_thing_said_another_way(said, steps):
    assert plans.parts(said) == steps


def test_filler_words_are_not_part_of_the_request():
    assert restraint.bare("um, can you, like, search for baby ducks") == "search for baby ducks"
    assert restraint.bare("like this video") == "like this video"


COUNTER = [
    ("button", "Decrease quantity by one", 50, 10),
    ("text", "4", 30, 10),
    ("button", "Increase quantity by one", 10, 10),
    ("button", "Add to cart", 90, 90),
]


@pytest.mark.parametrize(
    "said, presses, says",
    [
        ("one more", ["click 10 10"], "It is 5."),
        ("take one off", ["click 50 10"], "It is 3."),
        ("two more", ["click 10 10"] * 2, "It is 6."),
        ("make it six", ["click 10 10"] * 2, "It is 6."),
        ("I want two of them", ["click 50 10"] * 2, "It is 2."),
        ("put five of these in the cart", ["click 10 10", "click 90 90"], "Put 5 in the cart."),
    ],
)
def test_a_number_is_counted_in_code(said, presses, says):
    *clicks, done = restraint.set_to(said, COUNTER).split("\n")
    assert [c.split(' "')[0] for c in clicks] == presses and done == f'done "{says}"'


def test_what_is_not_a_number_to_set_is_not_counted():
    assert not any(restraint.set_to(t, COUNTER) for t in ("play one more", "one more thing", "add this to the cart"))


def test_a_sum_needs_no_looking_at_numbers_again():
    """It pressed calculator buttons for six turns, looking for a 56."""
    assert restraint.sum_of("seven times eight") == "7 times 8 is 56." and restraint.sum_keys("seven times eight") == "7*8"
    assert restraint.sum_of("play it 3 times") == ""
    assert not restraint.counts("seven times eight") and restraint.counts("set the quantity to three")


def test_folders_open_by_their_name():
    assert plans.lines("open my pictures", Screen()) == "press win+e\nlook"
    here = Screen(app="explorer", title="This PC - File Explorer", ran=["press cmd+e"])
    assert plans.lines("open my pictures", here).split("\n") == ["press ctrl+l", 'type "Pictures"', "press return", "look"]
    there = Screen(app="explorer", title="Pictures - File Explorer", ran=["press cmd+e", 'type "Pictures"'])
    assert plans.lines("open my pictures", there) == 'done "Opened Pictures."'


# ------------------------------------------------- words that are written already


@pytest.mark.parametrize(
    "said, old, new, do, which",
    [
        ("change cat to dog", "cat", "dog", "change", "last"),
        ("replace Sunday with Monday.", "Sunday", "Monday", "change", "last"),
        ("it should say dog, not cat", "cat", "dog", "change", "last"),
        ("write dog instead of cat", "cat", "dog", "change", "last"),
        ("change every cat to dog", "cat", "dog", "change", "all"),
        ("change the first the to a", "the", "a", "change", "first"),
        ("capitalize the word dana", "dana", "Dana", "change", "last"),
        ("take out the word pears", "pears", "", "delete", "last"),
        ("delete the sentence I like dogs", "I like dogs", "", "delete", "last"),
        ("put very before happy", "happy", "very", "before", "last"),
        ("add and jam after the word bread", "bread", "and jam", "after", "last"),
        ("select the word mat", "mat", "", "select", "last"),
    ],
)
def test_a_change_to_words_is_understood(said, old, new, do, which):
    e = plans.word_edit(said)
    assert (e.old, e.new, e.do, e.which) == (old, new, do, which)


@pytest.mark.parametrize(
    "said",
    ["delete it", "delete the last word", "change the font to Arial", "fix the spelling", "delete the picture", "change the volume to 30", "delete everything"],
)
def test_what_is_not_a_word_in_the_text_is_no_change_to_words(said):
    assert plans.word_edit(said) is None


def spot(x1, x2, before=True, after=True):
    return dict(x1=x1, y1=50, x2=x2, y2=50, before=before, after=after)


def test_words_are_changed_where_they_stand():
    lines = plans.edit_lines(plans.word_edit("change cat to dog"), [spot(10, 40), spot(100, 130)]).split("\n")
    assert lines == ["click 128 50", *["press backspace"] * 3, 'type "dog"', "press ctrl+end", 'done "Changed cat to dog."']
    # Every one: from the last to the first, so no place moves before its turn.
    lines = plans.edit_lines(plans.word_edit("change every cat to dog"), [spot(10, 40), spot(100, 130)]).split("\n")
    assert [line for line in lines if line.startswith("click")] == ["click 128 50", "click 38 50"]


def test_a_deleted_word_takes_one_space_with_it():
    e = plans.word_edit("delete three")
    assert plans.edit_lines(e, [spot(10, 40, after=False)]).count("press backspace") == 6
    first = plans.edit_lines(e, [spot(10, 40, before=False)])
    assert first.count("press backspace") == 5 and first.count("press delete") == 1
    alone = plans.edit_lines(e, [spot(10, 40, before=False, after=False)])
    assert alone.count("press backspace") == 5 and "press delete" not in alone


def test_text_is_added_at_the_end_or_on_a_new_line():
    note = Screen(app="notepad", title="x - Notepad", typing="document")
    assert plans.lines("add I love you at the end", note).split("\n")[:2] == ["press ctrl+end", 'type " I love you"']
    assert plans.lines("on the next line write bye", note).split("\n")[:3] == ["press ctrl+end", "press return", 'type "bye"']


# ------------------------------------------------------------------ mail, shops


def test_an_open_mail_is_answered_in_the_users_words():
    mail = Screen(app="chrome", title="Hi - Gmail", mail=True, rows=[("button", "Reply", 5, 5)])
    assert plans.lines("tell Dana I can't make it on Thursday", mail) == 'click 5 5 "Reply"\nlook'
    writing = Screen(app="chrome", title="Hi - Gmail", mail=True, rows=MAIL[2:], ran=["click 5 5"])
    assert 'type "I can\'t make it on Thursday."' in plans.lines("tell Dana I can't make it on Thursday", writing)
    for said in ("tell me what this says", "tell him about the party", "reply to her that he is late"):
        assert plans.lines(said, mail) == "", said


def test_back_to_the_inbox_is_a_button_of_the_page():
    mail = Screen(app="chrome", title="Hi - Gmail", mail=True, rows=[("button", "Back", 5, 5), ("button", "Back to Inbox", 90, 90), ("link", "Inbox 3", 20, 200)])
    assert plans.lines("go back to my inbox", mail).startswith('click 90 90 "Back to Inbox"')


def test_a_wish_is_a_search_only_in_a_shop():
    box = ("field", "Search Amazon", 5, 5)
    shop = Screen(app="chrome", title="Amazon.com", rows=[box])
    assert 'type "new backpack"' in plans.lines("I need a new backpack", shop)
    assert plans.lines("I need some help", shop) == ""
    assert plans.lines("I need a new backpack", Screen(app="chrome", title="YouTube", rows=[("combobox", "Search", 5, 5)])) == ""


def test_the_second_mail_is_the_second_row_of_the_list():
    rows = [("link", "Dana Levi, Thursday meeting", 600, 200 + 40 * i) for i in range(4)] + [("button", "Archive", 100, 20)]
    assert restraint.nth("open the second email", rows) == rows[1]
    assert restraint.nth("open the last one", rows) == rows[3]
    assert restraint.nth("open the second email", rows[:2]) is None, "two rows are not a list for sure"


def test_nothing_is_typed_after_the_button_beside_the_box():
    button = ("button", "Search", 700, 104)
    assert restraint.starts_a_search(button, "change what I look for to planets")
    assert not restraint.starts_a_search(button, "click the search button")


# ------------------------------------------------------- when a request is whole


@pytest.mark.parametrize("said", ["go to youtube", "open the calculator", "open chrome and go to wikipedia", "turn on the captions", "set the volume to 30 percent", "make it full screen"])
def test_a_whole_request_starts_in_the_first_quiet(said):
    assert plans.closed(said)


@pytest.mark.parametrize("said", ["go to google", "search for cats", "open notepad and write", "open the essay", "turn on the lights"])
def test_what_may_go_on_waits_for_the_end(said):
    assert not plans.closed(said)


@pytest.mark.parametrize(
    "said, for_it",
    [
        ("write dear grandma, thank you for the present", True),
        ("reply thank you so much", True),
        ("make this window bigger", True),
        ("write your name at the top", False),
        ("put this in the trash", False),
    ],
)
def test_words_to_write_do_not_decide_who_it_was_said_to(said, for_it):
    assert starts_a_command(said) is for_it


def test_the_screen_decides_when_the_words_do_not():
    assert attention.names_on_screen("can you put on the pasta one", "10 minute pasta - Kitchen")
    assert not attention.names_on_screen("can you put on your shoes", "10 minute pasta - Kitchen")
    assert attention.names_in_question("What does Dana want?") == {"dana"}
    assert attention.TOO_LOUD.match("it's way too loud") and attention.MEDIA.match("keep playing")
    assert attention.TELL.match("tell Dana I can't make it") and not attention.TELL.match("tell you what")


@pytest.mark.parametrize("said", ["take me back to the main YouTube page", "go to the main page of youtube", "back to YouTube's home page"])
def test_the_main_page_of_a_site_is_its_home_page(said):
    assert plans.parts(said) == ["go to the youtube home page"]
    assert plans.parts("go to the next page") == ["go to the next page"]


@pytest.mark.parametrize(
    "said, steps",
    [
        ("shut it up", ["mute the video"]),
        ("no sound please", ["mute the video"]),
        ("youtube minecraft houses", ["search youtube for minecraft houses"]),
        ("youtube music", ["youtube music"]),
        ("go to the next line and write how are you", ["on the next line write how are you"]),
        ("calculator, 15 times 6", ["open the calculator", "15 times 6"]),
        ("hide this window", ["minimize this window"]),
        ("get rid of this window", ["get rid of this window"]),
        ("open the settings on my computer", ["open windows settings"]),
    ],
)
def test_everyday_ways_to_say_a_plain_thing(said, steps):
    assert plans.parts(said) == steps


# ------------------------------------------------------------------ on the page


def link(name, x, y):
    return ("link", name, x, y)


def test_ads_and_playlists_are_not_the_second_video():
    """The ad's picture stood second on the page, was pressed, and opened a shop."""
    rows = [
        link("Jazz for a rainy night 2 hours, 3 minutes", 400, 300),
        link("Get 20% Off Today", 800, 300),
        link("Mix - Jazz for a rainy night", 1200, 300),
        link("Jazz for a rainy night 2 hours, 3 minutes", 400, 420),  # its title, under its picture
        link("Coffee shop music 1 hour, 1 minute", 400, 700),
        link("One song 3 minutes, 9 seconds", 800, 702),
    ]
    named = [restraint.nth_video(f"play the {n} video", rows) for n in ("first", "second", "third", "fourth", "last")]
    assert [r and r[1][:6] for r in named] == ["Jazz f", "Coffee", "One so", None, "One so"]
    assert restraint.nth_video("play the video about jazz", rows) is None


def test_what_is_on_already_is_said_not_pressed():
    unmute, mute = ("button", "Unmute (m)", 5, 5), ("button", "Mute (m)", 5, 5)
    assert restraint.already("mute the video", [unmute]) == "It is muted already."
    assert restraint.already("mute the video", [mute]) == ""
    assert restraint.already("mute the video", [mute, unmute]) == ""
    assert restraint.already("open the video", [unmute]) == ""
    assert restraint.turns_around("Mute (m)") and not restraint.turns_around("Subscribe")


def test_a_page_that_checks_for_a_person_is_seen_for_what_it_is():
    assert restraint.checks_for_a_person([("checkbox", "I'm not a robot", 5, 5)], "Search")
    assert restraint.checks_for_a_person([], "Verify you are human")
    assert not restraint.checks_for_a_person([link("Are you human? A quiz", 5, 5)], "Quizzes")
    assert not restraint.checks_for_a_person([("button", "Submit", 5, 5)], "A form")


def test_words_of_its_own_never_go_in_the_address_bar():
    assert restraint.leaves_the_page("play the video with the red cover", "jazz for late nights")
    assert not restraint.leaves_the_page("search for jazz", "jazz for late nights")
    assert not restraint.leaves_the_page("play jazz for late nights", "jazz late nights")


def test_a_long_name_is_found_by_the_part_the_model_saw():
    name = "The very long story of a small bridge that was built over the river by the people of a town 12 minutes"
    seen = restraint.short(name)
    assert len(seen) <= 80 and name.startswith(seen + " ")
    assert restraint.place([link(name, 9, 9)], seen, (0, 0)) == link(name, 9, 9)


def test_the_clock_and_the_calculator_are_not_asked_of_the_model():
    now = datetime.datetime(2026, 1, 5, 0, 7)
    assert restraint.clock_says("What time is it?", now) == "It is 12:07 AM."
    assert restraint.clock_says("what day is it today", now) == "Today is Monday, January 5, 2026."
    assert restraint.clock_says("what time is the meeting", now) == restraint.clock_says("what day is my book due", now) == ""
    assert [restraint.sum_keys(s) for s in ("add 27 and 58", "subtract five from twenty", "multiply 12 by 12", "divide 100 by 4")] == ["27+58", "20-5", "12*12", "100/4"]
    assert restraint.sum_of("add milk and eggs") == restraint.sum_of("add it to the cart") == ""


@pytest.mark.parametrize(
    "said, name, fine",
    [
        ("go to the cart", "Add to Cart", False),
        ("go to the cart", "Cart (1)", True),
        ("add it to the cart", "Add to Cart", True),
        ("go to my subscriptions", "Subscribe", False),
        ("subscribe", "Subscribe", True),
        ("show my orders", "Buy now", False),
        ("open the trash", "Empty trash now", False),
        ("open the trash", "Trash", True),
        ("open my liked videos", "Like (l)", False),
        ("open the channel and subscribe", "Subscribe", True),
        ("open the share menu", "Share", True),
        ("find a mug and put it in the cart", "Add to Cart", True),
    ],
)
def test_going_somewhere_to_look_does_nothing_there(said, name, fine):
    assert (restraint.not_asked(name, said) == "") is fine


def test_the_cart_is_the_one_at_the_top():
    rows = [("button", "Add to Cart", 700, 300), ("button", "2 items in cart", 1800, 100), ("link", "Bag", 90, 900)]
    assert restraint.direct("go to my cart", rows[:2]) == rows[1]
    assert restraint.direct("open the cart", rows[:1]) is None


# --------------------------------------------------- second thoughts, mail, text


@pytest.mark.parametrize(
    "said, steps",
    [
        ("Search for, um, never mind, just go to Gmail", ["go to Gmail"]),
        ("Pause. Actually, keep playing.", ["play the video"]),
        ("search for never mind the gap", ["search for never mind the gap"]),
        ("Archive the first email.", ["open the first email", "archive this email"]),
        ("delete the latest email", ["open the first email", "delete this email"]),
        ("reply to the last email saying thank you", ["open the first email", "reply saying thank you"]),
        ("Make it dark.", ["turn on dark mode"]),
        ("disconnect the wifi", ["turn off the wifi"]),
    ],
)
def test_what_is_meant_in_the_end(said, steps):
    assert plans.parts(said) == steps


@pytest.mark.parametrize("said, off", [("Search for dogs. Actually, never mind.", True), ("oh never mind", True), ("I told him to forget it", False), ("search for nirvana never mind", False)])
def test_a_request_that_is_called_off(said, off):
    assert attention.called_off(said) is off


def test_thank_you_can_be_the_message():
    assert restraint.bare("reply saying thank you") == "reply saying thank you"
    assert restraint.bare("open notepad, thank you") == "open notepad"


def test_a_list_is_written_one_to_a_line():
    fruits = "apple, banana, cherry, date, and fig"
    assert restraint.one_per_line("write a list of five fruits", fruits) == "apple\nbanana\ncherry\ndate\nfig"
    assert restraint.one_per_line("write what I like", fruits) == fruits
    assert restraint.one_per_line("write a list of rules", "Do not run, shout or throw things in the hall, ever, please") != ""


def test_a_blank_mail_and_a_mark_at_the_end():
    inbox = Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", mail=True, rows=[("button", "Compose", 60, 170)])
    assert plans.lines("Write an email.", inbox).startswith('click 60 170 "Compose"\ndone')
    pad = Screen(app="notepad", title="Untitled - Notepad", typing="document")
    assert plans.lines("Add an exclamation mark.", pad).startswith('press ctrl+end\ntype "!"')


def test_misspelled_words_are_named_by_the_model_and_found_in_the_text():
    assert plans.FIX_SPELLING.fullmatch("fix the spelling") and plans.FIX_SPELLING.fullmatch("correct the typos in this document")
    assert not plans.FIX_SPELLING.fullmatch("fix the sink")
    assert plans.misspelled("wrl d -> world\n- Helo -> Hello\nnone\nfine -> fine") == [("wrl d", "world"), ("Helo", "Hello")]
    assert "wrld" in plans.misread("wrd", "world") and "wrld" in plans.misread("wrl d", "world")


def test_the_button_that_does_the_opposite_is_not_pressed():
    assert restraint.wrong_way("Pause (k)", "play the video") and not restraint.wrong_way("Pause (k)", "pause the video")
    assert restraint.wrong_way("Unmute (m)", "mute it") and not restraint.wrong_way("Unmute (m)", "turn the sound back on")
    pressed = [("switch", "Dark mode", (590, 309))]
    assert restraint.another_switch("Bluetooth", "switch", "make it dark", pressed)
    assert not restraint.another_switch("Bluetooth", "switch", "turn on dark mode and bluetooth", pressed)
    assert not restraint.another_switch("Bluetooth", "switch", "turn on bluetooth", [])


# ------------------------------------------------------------ what came before


def test_a_sum_goes_on_from_the_last_one():
    assert restraint.value_of(restraint.sum_of("what is 45 plus 32")) == 77
    assert restraint.sum_of(restraint.goes_on("Times two.", 77)) == "77 times 2 is 154."
    assert restraint.sum_of(restraint.goes_on("subtract 7 from it", 1200.5)) == "1200.5 minus 7 is 1,193.5."
    assert restraint.goes_on("add milk", 77) == restraint.goes_on("over the moon", 77) == ""


@pytest.mark.parametrize("said, on", [("What does she want?", True), ("is it on?", True), ("what do you want", False), ("where are my keys", False), ("play it", False)])
def test_a_question_about_it_goes_on_from_the_last_request(said, on):
    assert attention.asks_on(said) is on


def test_one_more_line_of_the_text():
    pad = Screen(app="notepad", title="Untitled - Notepad", typing="document")
    assert plans.lines("Add eggs.", pad) == 'press ctrl+end\npress return\ntype "eggs"\ndone "Added eggs."'
    assert 'type "milk\\neggs"' in plans.lines("add milk and eggs", pad)
    assert plans.lines("add a title", pad) == plans.lines("add it", pad) == ""
    assert plans.lines("add eggs", YOUTUBE) == ""


def test_the_window_that_was_minimized_comes_back():
    desk = Screen(rows=BAR, windows=[("notepad", "Untitled - Notepad"), ("chrome", "YouTube - Google Chrome")], minimized="chrome")
    assert plans.lines("bring it back", desk).startswith("click 500 1060")
    desk.minimized = ""
    assert plans.lines("bring it back", desk) == ""
