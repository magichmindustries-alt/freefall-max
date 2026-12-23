"""What the sites people use every day have their own way for."""

import asyncio
import dataclasses
import types

import pytest

from freefall.audio import attention
from freefall.brain import plans, restraint, rewrite
from freefall.brain.plans import WAIT, Screen, lines
from freefall.server.dispatch import SessionBrain

VIDEO = Screen(
    app="chrome", title="Sharks at night - YouTube - Google Chrome",
    rows=[("combobox", "Search", 900, 110), ("button", "Pause (k)", 100, 900), ("button", "Settings", 1100, 900), ("button", "Theater mode (t)", 1150, 900), ("link", "Subscriptions", 60, 300)],
)  # fmt: skip
MENU = [*VIDEO.rows, ("menuitem", "Playback speed Normal", 1000, 700), ("menuitem", "Quality Auto (720p)", 1000, 740)]
SIZES = [*VIDEO.rows, ("menuitem", "1080p HD", 1000, 600), ("menuitem", "720p", 1000, 640), ("menuitem", "360p", 1000, 680), ("menuitem", "Auto", 1000, 720)]
GEAR, QUALITY = 'click 1100 900 "Settings"', 'click 1000 740 "Quality Auto (720p)"'
INBOX = Screen(
    app="chrome", title="Inbox (2) - Gmail - Google Chrome", mail=True,
    rows=[
        ("button", "Refresh", 300, 150), ("checkbox", "Select", 250, 150),
        ("checkbox", "unread, Dana Levi, Dinner on Thursday?", 250, 250), ("button", "Not starred", 280, 251), ("row", "unread, Dana Levi, Dinner on Thursday?", 900, 250),
        ("checkbox", "City Bank, Your statement is ready", 250, 290), ("button", "Starred", 280, 291), ("row", "City Bank, Your statement is ready", 900, 290),
        ("checkbox", "Library, Your book is due", 250, 330), ("button", "Not starred", 280, 331), ("row", "Library, Your book is due", 900, 330),
    ],
)  # fmt: skip


def after(s, rows, *ran):
    return dataclasses.replace(s, rows=rows, ran=[f"{line} (ok)" for line in ran])


def test_the_quality_of_a_video():
    assert lines("set the quality to 1080", VIDEO) == GEAR + "\nlook"
    assert lines("set the quality to 1080", after(VIDEO, VIDEO.rows, GEAR)) == WAIT
    assert lines("set the quality to 1080", after(VIDEO, MENU, GEAR)) == QUALITY + "\nlook"
    assert lines("set the quality to 1080", after(VIDEO, SIZES, GEAR, QUALITY)) == 'click 1000 600 "1080p HD"\ndone "It plays at 1080p."'
    assert lines("put it in the lowest quality", after(VIDEO, SIZES, GEAR, QUALITY)).startswith('click 1000 680 "360p"')
    assert lines("play it in 4k", after(VIDEO, SIZES, GEAR, QUALITY)).startswith('say "This video has no 2160p. I took 1080p."\nclick 1000 600')
    assert lines("set the quality to 1080", dataclasses.replace(VIDEO, rows=[("combobox", "Search", 900, 110)])) == ""  # no video there


@pytest.mark.parametrize("said, first", [("start over", "press 0"), ("mini player", "press i"), ("pause at two minutes", "press 0"), ("go to subscriptions", 'click 60 300 "Subscriptions"'), ("open shorts", "press ctrl+l")])
def test_more_of_youtube(said, first):
    assert lines(said, VIDEO).startswith(first)


def test_pausing_at_a_minute_pauses_there():
    said = lines("pause at two minutes", VIDEO).splitlines()
    assert said[-2:] == ["press k", 'done "At 2 minutes."'] and "press l" in said


def test_a_star_on_an_email():
    assert lines("star the first email", INBOX) == 'click 280 251 "Not starred"\ndone "It has a star."'
    assert lines("star the library email", INBOX).startswith("click 280 331 ")
    assert lines("star the bank one", INBOX) == 'done "It has a star already."'
    assert lines("unstar the bank one", INBOX).startswith("click 280 291 ")
    assert lines("star the dentist email", INBOX) == ""


def test_ticking_and_marking():
    assert lines("tick the first email", INBOX) == 'click 250 250 "unread, Dana Levi, Dinner on Thursday?"\ndone "It is ticked."'
    tick = 'click 250 290 "City Bank, Your statement is ready"'
    assert lines("mark the bank email as unread", INBOX) == tick + "\nlook"
    bar = [*INBOX.rows, ("button", "Mark as unread", 500, 150)]
    assert lines("mark the bank email as unread", after(INBOX, bar, tick)) == 'click 500 150 "Mark as unread"\ndone "It is marked as unread."'
    assert lines("mark it as unread", after(INBOX, bar)).startswith("click 500 150 ")
    assert lines("mark it as unread", INBOX) == ""
    assert lines("mark everything as read", INBOX) == 'click 250 150 "Select"\nlook'


def test_new_email():
    assert lines("refresh my inbox", INBOX).startswith('click 300 150 "Refresh"')
    assert lines("check for new emails", dataclasses.replace(INBOX, rows=[])).startswith("press f5")


def test_the_draft_and_not_the_window():
    rows = [("button", "Minimize", 1800, 15), ("button", "Minimize", 1700, 460), ("field", "Message Body", 1500, 800)]
    mail = dataclasses.replace(INBOX, rows=rows)
    assert lines("minimize the draft", mail).startswith("click 1700 460 ")
    assert lines("minimize the draft", dataclasses.replace(mail, rows=rows[:1])) == ""


def test_the_next_page_of_results():
    found = Screen(app="chrome", title="mugs - Google Search - Google Chrome", rows=[("link", "Page 2", 500, 900), ("link", "Next", 600, 900)])
    assert lines("go to page two", found).startswith("click 500 900 ")
    assert lines("next page of results", found).startswith("click 600 900 ")
    assert lines("go to page two", dataclasses.replace(found, rows=[("link", "Mugs https://a.com", 400, 200)])) == "press end\nlook"
    assert lines("go to page two", dataclasses.replace(found, rows=[], ran=["press end (ok)"])) == ""


def test_parts_of_a_page():
    page = Screen(app="chrome", title="Tunnel - Wikipedia - Google Chrome", rows=[("field", "Search Wikipedia", 700, 110), ("link", "3 History", 200, 400), ("link", "View history", 1500, 200)])
    assert lines("go to the history section", page).startswith("click 200 400 ")
    assert lines("go to the safety section", page).startswith('press ctrl+f\ntype "safety"')
    assert lines("clear the search box", page) == 'click 700 110 "Search Wikipedia"\npress ctrl+a\npress backspace\ndone "The box is empty."'
    shop = Screen(app="chrome", title="Mug - Shop - Google Chrome", rows=[("link", "4.5 out of 5 stars 210 ratings", 800, 200), ("link", "Write a review", 800, 900)])
    assert lines("read the reviews", shop).startswith("click 800 200 ")


@pytest.mark.parametrize(
    "said, reply, whole",
    [
        ("write a shopping list with milk eggs and bread", "milk, eggs, bread", "write a shopping list with milk, eggs and bread"),
        ("add cat food apples and tea to the shopping list", "cat food, apples, tea", "add cat food, apples and tea to the shopping list"),
        ("write a list with orange juice and brown bread", "orange juice, brown bread", "write a list with orange juice and brown bread"),
        ("write a shopping list with milk eggs and bread", "milk, eggs, brown bread", ""),  # a word too many
    ],
)
def test_a_list_said_in_one_breath(said, reply, whole):
    assert rewrite.with_commas(rewrite.runs_on(said), reply) == whole


@pytest.mark.parametrize("said", ["write a list with milk and bread", "add milk to my list", "put milk, eggs and tea on the list"])
def test_a_list_that_is_plain_already(said):
    assert rewrite.runs_on(said) is None


def test_a_list_with_nothing_open_gets_a_new_note():
    said = "write a shopping list with milk, eggs and bread"
    desk = Screen(app="", title="", rows=[])
    assert lines(said, desk) == 'press win\ntype "notepad"\npress return\nlook'
    opened = ["press win (ok)", 'type "notepad" (ok)', "press return (ok)"]
    assert lines(said, dataclasses.replace(desk, ran=opened)) == WAIT
    assert lines(said, Screen(app="notepad", title="Untitled - Notepad", rows=[], ran=opened)) == WAIT
    assert lines(said, Screen(app="notepad", title="Untitled - Notepad", rows=[], typing="document", ran=opened)).startswith('type "milk\\neggs\\nbread"')


def test_an_email_said_step_by_step_is_not_sent():
    assert plans.parts("write an email to tom@example.com, then type hi tom in the body") == ["start an email to tom@example.com", "type hi tom in the body"]


HOME = Screen(
    app="chrome", title="YouTube - Google Chrome",
    rows=[
        ("combobox", "Search", 900, 110), ("link", "A tour of Mars by Space Place 12 minutes", 500, 400), ("link", "A tour of Mars by Space Place 12 minutes", 500, 560),
        ("link", "Piano for beginners by Robin 9 minutes", 900, 400), ("link", "Rain sounds for sleeping 10 hours", 1300, 400), ("link", "How sharks hunt at night 14 minutes", 500, 800),
    ],
)  # fmt: skip


@pytest.mark.parametrize(
    "said, x, y",
    [
        ("click on the video about mars", 500, 400),
        ("play the mars video", 500, 400),
        ("play the one by robin", 900, 400),
        ("watch the shark video", 500, 800),
        ("put on the rain sounds", 1300, 400),
        ("play the nine minute one", 900, 400),
        ("play the one that's ten hours long", 1300, 400),
        ("play the longest one", 1300, 400),
        ("play the shortest video", 900, 400),
    ],
)
def test_a_video_by_what_it_is_about(said, x, y):
    assert lines(said, HOME).startswith(f"click {x} {y} ")


@pytest.mark.parametrize("said", ["play the dog video", "open the other one", "play the video on the left", "play rain sounds", "play the next one"])
def test_a_video_that_is_not_plain_to_see(said):
    assert lines(said, HOME) == ""


def test_not_this_just_that():
    assert plans.parts("don't subscribe just like it") == ["like it"]
    assert plans.parts("don't open it, just archive it") == ["archive it"]
    assert plans.parts("i don't know, just play the first one") == ["i don't know, just play the first one"]


@pytest.mark.parametrize(
    "said, steps",
    [
        ("take one off the quantity and that's it", ["take one off the quantity"]),
        ("put one in the cart and stop there, i'm not paying today", ["put one in the cart"]),
        ("mute it, that's all", ["mute it"]),
        ("open the first video and nothing else please", ["open the first video"]),
        ("tell yosef the photos are lovely and then go to youtube", ["tell yosef the photos are lovely", "go to youtube"]),
        ("tell yosef to rest and then go to bed", ["tell yosef to rest and then go to bed"]),
        ("go to the first tab and close all the other ones", ["go to the first tab", "close all the other ones"]),
        ("copy the budget to the desktop and then delete it from here", ["cut the file budget", "open the desktop folder", "paste"]),
        ("put the letter in the recycle bin", ["delete the letter"]),
        ("type dear grandma, press enter twice and type thank you for the socks", ["type dear grandma", "press enter twice", "type thank you for the socks"]),
        ("go on to the next clip", ["next video"]),
        ("is it too late to plant tomatoes, i've no idea, look it up would you", ["search google for is it too late to plant tomatoes"]),
        ("i had a shop open somewhere, where's it gone, can you go back to it", ["go to the shop tab"]),
        ("i can't see my video, the notepad's sitting on top of it", ["minimize notepad"]),
        ("the cat is sitting on top of the fridge", ["the cat is sitting on top of the fridge"]),
        ("open notepad and the calculator and put them side by side, notepad on the left", ["open notepad", "open calculator", "put notepad on the left", "put calculator on the right"]),
        ("open notepad and calculator, put them next to each other with the calculator on the left", ["open notepad", "open calculator", "put calculator on the left", "put notepad on the right"]),
    ],
)  # fmt: skip
def test_said_in_passing(said, steps):
    assert plans.parts(said) == steps


@pytest.mark.parametrize(
    "said, steps",
    [
        ("put some music on", ["search youtube for music", "play the first video"]),
        ("play me a bit of quiet piano music", ["search youtube for quiet piano music", "play the first video"]),
        ("what did they say just then, go back a bit", ["go back a bit"]),
        ("hold it there a moment, i've got to let the dog out", ["pause the video"]),
        ("skip this one and the one after it as well", ["next video", "next video"]),
        ("not this one, go back to the list i had and put the chess on", ["go back", "play the chess video"]),
        ("oh dear, i've given him the thumbs down by mistake, take it off again would you", ["take the thumbs down off"]),
        ("take me to the checkout please", ["go to the checkout"]),
        ("knock two off that and put what's left in the basket", ["knock two off the quantity", "add it to the cart"]),
        ("one for me and one for my sister, then straight to the till", ["put 2 in the cart", "go to the checkout"]),
        ("save this for later, don't buy it", ["save this for later"]),
        ("put it back to unread", ["mark it as unread"]),
        ("the bank one wants archiving, leave the others alone", ["open the email from the bank", "archive this email"]),
        ("you can archive the top two, i've sorted those out", ["open the first email", "archive this email"] * 2),
        ("no, send it to ben at example dot com instead", ["change the recipient to ben at example dot com"]),
        ("open the bottom one in another tab so i don't lose this list", ["open the last result in a new tab"]),
        ("make hello there bold", ["bold the words hello there"]),
        ("make it bold", ["make it bold"]),
        ("make the first row bold", ["make the first row bold"]),
        ("make this video full screen", ["make this video full screen"]),
        ("close the video tab", ["close the video tab"]),
    ],
)  # fmt: skip
def test_the_same_thing_in_other_words(said, steps):
    assert plans.parts(said) == steps


READING = Screen(app="chrome", title="Dinner on Thursday? - Gmail - Google Chrome", mail=True, rows=[("button", "Forward", 60, 60), ("button", "Reply", 300, 900), ("button", "Forward", 420, 900), ("button", "Archive", 400, 150)])  # fmt: skip
WRITING = Screen(app="chrome", title="Dinner on Thursday? - Gmail - Google Chrome", mail=True, rows=[("combobox", "To recipients", 1500, 500), ("field", "Subject", 1500, 540), ("field", "Message Body", 1500, 700), ("button", "Send (Ctrl-Enter)", 1300, 1000)])  # fmt: skip


@pytest.mark.parametrize(
    "said, who, last",
    [
        ("forward this to yosef", "Yosef", 'click 1300 1000 "Send (Ctrl-Enter)"\ndone "Sent."'),
        ("forward this to sam at example dot com", "sam@example.com", 'click 1300 1000 "Send (Ctrl-Enter)"\ndone "Sent."'),
        ("forward this to sam but don't send it yet", "Sam", 'done "It is ready, not sent yet."'),
    ],
)
def test_passing_an_email_on(said, who, last):
    assert lines(said, READING) == 'click 420 900 "Forward"\nlook'  # not the arrow of the browser
    pressed = 'click 420 900 "Forward"'
    assert lines(said, after(WRITING, WRITING.rows, pressed)) == f'click 1500 500 "To recipients"\ntype "{who}"\npress return\nlook'
    assert lines(said, after(WRITING, WRITING.rows, pressed, 'click 1500 500 "To recipients"', f'type "{who}"', "press return")) == last


def test_an_email_to_somebody_whose_address_nobody_knows():
    said = "write an email to my teacher saying i was sick today"
    text = 'click 1500 700 "Message Body"\ntype "I was sick today."'
    assert lines(said, WRITING) == text + "\nlook"
    asked = lines(said, after(WRITING, WRITING.rows, *text.split("\n")))
    assert "What is the address of your teacher?" in asked and "Send" not in asked
    assert 'type "missklein@school.org"' in lines("it's miss klein at school dot org", WRITING)
    assert lines("it's miss klein at school dot org", READING) == ""


def test_a_comment_goes_under_the_video():
    watching = dataclasses.replace(VIDEO, rows=[*VIDEO.rows, ("field", "Add a comment...", 600, 1000)])
    typed = [*watching.rows, ("button", "Comment", 800, 1050)]
    ran = ('click 600 1000 "Add a comment..."', 'type "Great video"')
    assert lines("write a comment that says great video", watching) == "\n".join((*ran, "look"))
    assert lines("write a comment that says great video", after(watching, typed, *ran)) == 'click 800 1050 "Comment"\ndone "Posted."'
    assert lines("leave a comment saying great video, but don't post it", after(watching, typed, *ran)) == 'done "It is written, not posted."'


def test_how_much_of_a_video_is_left():
    from freefall.brain import sites

    for said in ("how long is left", "how much longer is this", "how much is left of this video", "how many minutes are left", "how much time is left"):
        assert sites.asks_what_is_left(said), said
    for said in ("how long is this video", "how much does it cost", "how much is twelve times four", "how long have you got"):
        assert not sites.asks_what_is_left(said), said
    assert sites.what_is_left("The player shows 1:12 / 10:34") == "9 minutes and 22 seconds are left."
    assert sites.what_is_left("1:59:30 of 3:00:30") == "1 hour and 1 minute are left."
    assert sites.what_is_left("0:59 / 1:00") == "1 second is left."
    assert sites.what_is_left("It is about sharks") == "" and sites.what_is_left("10:34 / 1:12") == ""
    assert lines(sites.READ_THE_TIME, VIDEO) == "move 300 780\nlook"


def test_what_is_in_a_folder():
    folder = Screen(app="explorer", title="Documents - File Explorer", rows=[("row", "Homework", 300, 200), ("row", "letter.docx", 300, 230)])
    for said in ("how many files are in here", "what's in this folder"):
        assert lines(said, folder) == 'answer "There are 2 things in this folder: Homework, letter."\ndone "Answered."'
    assert not lines("what's in this folder", VIDEO).startswith("answer")


@pytest.mark.parametrize(
    "said, writes",
    [
        ("dear mum comma new line i hope you are well", True), ("dear mr cohen, thank you for the lovely book you sent me", True),
        ("dear me what a day that was today really", False), ("dear oh dear", False), ("hello there", False), ("full stop", False),
        ("put a comma after hello there", False), ("the shop was shut and we came home", False),
    ],
)  # fmt: skip
def test_a_letter_said_aloud(said, writes):
    assert attention.dictated(said) is writes


def test_one_off_the_quantity_is_one_press():
    rows = [("button", "Decrease quantity by one", 700, 300), ("text", "4", 740, 300), ("button", "Increase quantity by one", 780, 300), ("button", "Add to Cart", 740, 360)]
    for said in ("take one off the quantity", "knock one off", "take one off"):
        assert restraint.set_to(said, rows).split("\n") == ['click 700 300 "Decrease quantity by one"', 'done "It is 3."']
        assert restraint.steps_asked(said) == 1


def test_there_is_no_part_of_what_is_searched():
    youtube = dataclasses.replace(HOME, went="youtube.com")
    assert 'type "volcanoes"' in lines("search for volcanoes there as well", youtube)
    assert 'type "is anybody out there"' in lines("search for is anybody out there", HOME)


def brain(title, rows, task="come back to this tab", **more):
    b = types.SimpleNamespace(on_screen=rows, task=task, confirmed=[], _part_from=0, did_before=False, _home_tab=0, _front_window=lambda: ("chrome", title), **more)
    b._tab_in_front = lambda: SessionBrain._tab_in_front(b)
    return b


def test_back_to_the_tab_they_were_on():
    tabs = [("tab", "YouTube", 100, 12), ("tab", "Inbox (3) - Gmail", 300, 12), ("tab", "Shop", 500, 12)]
    b = brain("YouTube - Google Chrome", tabs, "go to the shop tab")
    assert SessionBrain._home_again(b) == "" and b._home_tab == 1
    b.did_before, b.task, b._front_window = True, "come back to this tab", lambda: ("chrome", "Shop - Google Chrome")
    assert SessionBrain._home_again(b).startswith("press ctrl+1\n")
    b._front_window = lambda: ("chrome", "YouTube - Google Chrome")
    assert SessionBrain._home_again(b) == ""  # they are there


def test_a_page_they_asked_for_is_let_in_before_it_is_left():
    b = types.SimpleNamespace(task="go to youtube", _screen=lambda: dataclasses.replace(HOME, title="Loading\u2026 - Google Chrome", rows=[("field", "Address and search bar", 700, 60)]), _moved_on=False, did_before=False)
    assert SessionBrain._leads_away(b)
    b._moved_on = b.did_before = True
    assert not SessionBrain._leads_away(b)


@pytest.mark.parametrize(
    "said, steps",
    [
        ("tell dana i can come, then open notepad and write practice every day", ["tell dana i can come", "open notepad", "write practice every day"]),
        ("google how cheese is made and then search for the same thing on youtube", ["google how cheese is made", "search youtube for how cheese is made"]),
        ("search youtube for cats and then look it up on wikipedia", ["search youtube for cats", "search wikipedia for cats"]),
        ("Open the first two results in new tabs.", ["open the first result in a new tab", "open the second result in a new tab"]),
        ("rename the beach photo to spain and the dog photo to bella", ["rename the beach photo to spain", "rename the dog photo to bella"]),
        ("open the letter that's in my documents", ["open the documents folder", "open the letter"]),
        ("add eighteen and twenty seven and five", ["18 plus 27 plus 5"]),
        ("add milk and eggs and bread", ["add milk and eggs and bread"]),
        ("copy this and look it up on google", ["copy this", "search google for what i copied"]),
        ("Look for how to roast a turkey, no wait, a chicken, there's only two of us.", ["Look for how to roast a chicken"]),
        ("i forgot to put who it's for, it's my cousin, adam at example dot com, so put that in and then it can go", ["change the recipient to adam at example dot com", "send it"]),
        ("only delete the bank one, don't touch the other three", ["delete the bank one"]),
        ("those key notes people are usually good, play theirs", ["play the key notes video"]),
        ("write every day i get up then open the calculator", ["write every day i get up then open the calculator"]),
    ],
)
def test_more_ways_to_say_two_things(said, steps):
    assert plans.parts(said) == steps


def test_a_site_with_the_full_stop_that_speech_adds():
    page = Screen(app="chrome", title="Google - Google Chrome", rows=[("field", "Address and search bar", 700, 60), ("combobox", "Search", 900, 400)])
    assert 'type "wikipedia.org"' in lines("look up albert einstein on wikipedia.", page)


def test_an_email_while_a_video_is_in_front():
    said = "email mum at example dot com that dinner is at six"
    assert lines(said, VIDEO) == 'press ctrl+t\ntype "mail.google.com"\npress return\nlook'  # the video stays where it is
    came = ["press ctrl+t", "press ctrl+a", 'type "mail.google.com"', "press return"]
    inbox = dataclasses.replace(INBOX, rows=[("button", "Compose", 60, 170), *INBOX.rows])
    assert lines(said, after(inbox, inbox.rows, *came)) == 'click 60 170 "Compose"\nlook'
    assert lines("tell me about email", VIDEO) == ""


def test_a_question_in_an_email_ends_with_its_mark():
    assert plans._sentence("can you send me the pages") == "Can you send me the pages?"
    assert plans._sentence("when you come bring milk") == "When you come bring milk."
    assert plans._sentence("how lovely to see you") == "How lovely to see you."


NAV = [("button", "New Tab", 129, 19), ("button", "Reload", 56, 57), ("field", "Address and search bar", 700, 60), ("tab", "Bridge - Wikipedia", 60, 20)]
ARTICLE = Screen(app="chrome", title="Bridge - Wikipedia - Google Chrome", rows=NAV + [("link", f"thing {i}", 100, 300 + i * 20) for i in range(10)])


def test_a_tab_of_the_page_or_a_list_the_browser_keeps():
    there = dataclasses.replace(ARTICLE, rows=[*ARTICLE.rows, ("link", "View history", 800, 150)])
    assert lines("open the history tab", there).startswith('click 800 150 "View history"')
    assert lines("open the history tab", ARTICLE).startswith("press ctrl+h")
    assert lines("show me my history", ARTICLE).startswith("press ctrl+h")
    assert lines("open the shopping tab", ARTICLE) == ""


@pytest.mark.parametrize("name, said, asked", [("New Tab", "open the history tab", False), ("New Tab", "open a new tab", True), ("New Tab", "open the first two results in new tabs", True), ("Reload", "open the history tab", False), ("Reload", "refresh the page", True)])
def test_no_new_tab_nobody_asked_for(name, said, asked):
    assert (restraint.not_asked(name, said) == "") is asked


def test_the_newest_video():
    said = "play the newest one"
    channel = [*NAV, ("tab", "Home", 100, 300), ("tab", "Videos", 200, 300), ("tab", "Playlists", 300, 300), ("link", "Traps by Rook Club 9 minutes", 100, 500), ("link", "Endgames by Rook Club 12 minutes", 400, 500)]
    page = Screen(app="chrome", title="Rook Club - YouTube - Google Chrome", rows=channel)
    assert lines(said, page) == 'click 200 300 "Videos"\nlook'
    assert lines(said, after(page, channel, 'click 200 300 "Videos"')).startswith('click 100 500 "Traps')
    assert lines(said, VIDEO).startswith("answer")  # the page does not say, and it is not searched for
    aged = [("link", "Traps by Rook Club 3 days ago 9 minutes", 100, 500), ("link", "Endgames by Rook Club 5 hours ago 12 minutes", 400, 500)]
    assert lines(said, dataclasses.replace(page, title="YouTube - Google Chrome", rows=[*NAV, *aged])).startswith('click 400 500 "Endgames')


def test_down_to_the_comments():
    said, box = "scroll down to the comments", ("field", "Add a comment...", 500, 900)
    assert lines(said, VIDEO) == "scroll 500 500 0 500\nlook"
    down = after(VIDEO, [*VIDEO.rows, box], "scroll 500 500 0 500")
    assert lines(said, down) == "scroll 500 500 0 601\nlook"
    assert lines(said, dataclasses.replace(down, ran=[*down.ran, "scroll 500 500 0 601 (ok)"])).startswith("done")  # as far as the page goes
    assert lines(said, after(VIDEO, VIDEO.rows, *["scroll 500 500 0 500"] * 5)).startswith("answer")


def test_the_description_is_opened_before_it_is_read_out():
    page = dataclasses.replace(VIDEO, rows=[*VIDEO.rows, ("button", "...more", 300, 950)])
    assert lines("read me the description", page) == 'click 300 950 "...more"\nlook'
    assert lines("read me the description", after(page, page.rows, 'click 300 950 "...more"')) == ""


@pytest.mark.parametrize("said", ["add up the two numbers in my note on the calculator", "add these up", "add up my list", "what does that come to", "what's the total of the prices in my note"])
def test_adding_up_what_is_in_a_note(said):
    assert rewrite.ADD_UP.fullmatch(said)


def test_which_numbers_of_a_note_are_added():
    assert rewrite.ADD_UP.fullmatch("add milk to my list") is None
    assert rewrite.amounts("Shopping\nmilk $1.50\nbread 2.25\neggs 3") == ["1.50", "2.25", "3"]
    assert rewrite.amounts("rent 1,200\nfood 300.") == ["1200", "300"]
    assert rewrite.amounts("2 eggs 3\nmilk 1") == []  # which of the two on that line?
    assert rewrite.amounts("call 12/5\nmilk 4") == []


def test_a_note_is_added_up_here_and_not_by_the_model():
    note = SessionBrain.__new__(SessionBrain)
    page = Screen(app="notepad", title="Untitled - Notepad", rows=[("document", "Text editor", 500, 500)], typing="document")

    async def open_text():
        return "Sofa 200\nTable 90"

    note.executor = types.SimpleNamespace(s=types.SimpleNamespace(open_text=open_text, voice={}))
    note._screen, note.rest, note.task = (lambda: page), [], "add up the numbers in this note"
    assert asyncio.run(note._add_up()) == 'answer "200 plus 90 is 290."'
    note.task = "add up the numbers in this note on the calculator"
    for _ in range(2):  # it is thought through while they still talk, and then again
        assert asyncio.run(note._add_up()) == 'done "It comes to 290."'
    assert note.rest == ["open the calculator", "200 plus 90"]


NOTE_TEXT = "milk\neggs\nBread"


@pytest.mark.parametrize(
    "said, becomes",
    [
        ("swap eggs and bread", "milk\nbread\nEggs"),
        ("make it numbered", "1. milk\n2. eggs\n3. Bread"),
        ("put bullets next to each line", "\u2022 milk\n\u2022 eggs\n\u2022 Bread"),
        ("put it in alphabetical order", "Bread\neggs\nmilk"),
        ("make it all caps", "MILK\nEGGS\nBREAD"),
        ("make it all lowercase", "milk\neggs\nbread"),
        ("capitalize every word", "Milk\nEggs\nBread"),
        ("swap eggs and butter", ""),  # there is no butter
        ("make it shorter", ""),  # for the model
    ],
)
def test_a_text_changed_in_code(said, becomes):
    assert rewrite.by_code(said, NOTE_TEXT) == becomes


def test_a_capital_for_each_sentence():
    assert rewrite.by_code("capitalize it", "the cat sat. it was fat and i laughed.") == "The cat sat. It was fat and I laughed."


def test_words_and_lines_are_counted():
    assert rewrite.counted("how many words is that", "the cat sat on the mat") == "There are 6 words."
    assert rewrite.counted("how many lines are there", NOTE_TEXT) == "There are 3 lines."
    assert rewrite.counted("how many cats are there", NOTE_TEXT) == ""


@pytest.mark.parametrize("said, line", [("put a check next to milk", "put \u2713 before milk"), ("check off eggs", "put \u2713 before eggs"), ("tick the milk off", "put \u2713 before milk"), ("put an x by the bread", "put X before bread"), ("check the milk", "")])
def test_a_sign_beside_a_line(said, line):
    assert plans.marked_line(said) == line


CART = Screen(app="chrome", title="Shopping Cart - Shop - Google Chrome", rows=[("combobox", "Search Shop", 500, 100), ("heading", "Shopping Cart", 200, 160), ("button", "Delete", 166, 236)])


def test_one_thing_out_of_the_cart():
    assert lines("take it out of the cart", CART).startswith('click 166 236 "Delete"\ndone')
    assert lines("take it out of the cart", dataclasses.replace(CART, rows=CART.rows[:2])) == 'done "There is nothing in the cart."'
    assert lines("take it out of the cart", dataclasses.replace(CART, rows=[*CART.rows, ("button", "Delete", 166, 400)])) == ""  # which one?
    assert lines("take it out of the cart", dataclasses.replace(CART, title="Blue mug - Shop - Google Chrome", rows=[("button", "Delete", 1, 300)])) == ""


def test_the_page_that_is_coming_is_waited_for():
    said = "search youtube for bridges"
    loading = Screen(app="chrome", title="Loading\u2026 - Google Chrome", went="youtube.com")
    assert lines(said, loading) == WAIT
    assert lines(said, dataclasses.replace(loading, went="")).startswith("press ctrl+l")


def test_an_empty_folder_is_not_guessed():
    folder = Screen(app="explorer", title="Desktop - File Explorer", rows=[("row", "Homework", 300, 300), ("row", "Old stuff", 300, 330)])
    assert lines("delete the empty folder", folder).startswith('answer "I cannot see from here which folder is empty')


def test_a_sentence_of_a_page_is_not_typed_into_its_search_box():
    page = Screen(app="chrome", title="Bridge - Wikipedia - Google Chrome", rows=[("combobox", "Search Wikipedia", 280, 219)], typing="document")
    assert lines("copy the first sentence", page).startswith('say "I can copy the link')


def front(app, title, rows=(), task=""):
    b = SessionBrain.__new__(SessionBrain)
    b.task, b._shown = task, list(rows)
    b.on_screen = b._shown
    b.frontmost_app = lambda: app
    b._front_window = lambda: (app, title)
    b._in_mail = lambda: "Gmail" in title
    return b


@pytest.mark.parametrize(
    "app, title, said, steps",
    [
        ("chrome", "Bridge - Wikipedia - Google Chrome", "find a video about this", "find a video about Bridge"),
        ("chrome", "Sharks - YouTube - Google Chrome", "find a video about this", "find a video about this"),
        ("chrome", "Inbox (3) - Gmail - Google Chrome", "read me the one from dana", "read me the email from dana"),
        ("chrome", "Shopping Cart - Shop - Google Chrome", "I don't want it anymore", "take it out of the cart"),
        ("chrome", "Google - Google Chrome", "go on cool math games", "google cool math games and then open the cool math games site from the results"),
        ("chrome", "Google - Google Chrome", "go on then", "go on then"),
        ("chrome", "Google - Google Chrome", "go to youtube", "go to youtube"),
        ("explorer", "Downloads - File Explorer", "open the newest file", "open the first file"),
        ("notepad", "Untitled - Notepad", "put a check next to milk", "put \u2713 before milk"),
        ("notepad", "Untitled - Notepad", "send this to dana", "send this note to dana"),
        ("chrome", "Bridge - Shop - Google Chrome", "email this to dana", "email this page to dana"),
        ("chrome", "Dinner - Gmail - Google Chrome", "send this to dana", "send this to dana"),
    ],
)
def test_words_that_mean_what_is_in_front(app, title, said, steps):
    assert front(app, title)._of_what_is_open(said, app) == steps


def test_no_address_is_made_up():
    b = front("chrome", "Inbox (3) - Gmail - Google Chrome", task="email my mom that practice ends at five")
    b._whole, b._their_words, b.executor = b.task, "", types.SimpleNamespace(s=types.SimpleNamespace(voice={}))
    assert b._nobody_said("mom@gmail.com") == "mom"
    b._whole = b.task = "email coach at example dot com about sunday"
    assert b._nobody_said("coach@example.com") == "coach@example.com"
    b = front("chrome", "Google - Google Chrome", task="go to the cool math games website")
    b._whole, b._their_words, b.executor = b.task, "", types.SimpleNamespace(s=types.SimpleNamespace(voice={}))
    assert b._nobody_said("coolmathgames4kids.com") == "cool math games"
    assert b._nobody_said("coolmathgames.com") == "coolmathgames.com"
    assert b._nobody_said("youtube.com") == "youtube.com" and b._nobody_said("Dear Sir.") == "Dear Sir."


def test_the_result_that_has_the_name():
    said = "open the cool math games site from the results"
    found = Screen(app="chrome", title="cool math games - Google Search - Google Chrome", rows=[("link", "Best games https://site1.com", 300, 300), ("link", "Cool Math Games https://www.coolmathgames.com", 300, 420)])
    assert lines(said, found).startswith('click 300 420 "Cool Math Games')
    assert lines(said, dataclasses.replace(found, rows=found.rows[:1])) == 'done "These are the results for cool math games."'


@pytest.mark.parametrize(
    "said, steps",
    [
        ("send this video to dana", ["copy the link", "email dana the link i copied"]),
        ("send this email to dana", ["send this email to dana"]),
        ("share this", ["share this"]),
        ("send this to dana", ["send this to dana"]),
        ("email this note to dana", ["copy everything", "email dana the link i copied"]),
        ("open three tabs with youtube gmail and wikipedia", ["open youtube in a new tab", "open gmail in a new tab", "open wikipedia in a new tab"]),
        ("open my essay and the budget in new tabs", ["open my essay and the budget in new tabs"]),
        (
            "delete the email from the bank and archive the email from the library",
            ["open the email from the bank", "delete this email", "open the email from the library", "archive this email"],
        ),
        ("skip the intro", ["skip ahead 30 seconds"]),
        ("write so I can go home", ["write so I can go home"]),
    ],
)
def test_one_breath_in_steps(said, steps):
    assert plans.parts(said) == steps


def test_the_other_mail_is_opened_from_the_list():
    # The bank's email was archived when they meant the library's.
    bank = [("button", "Back to Inbox", 300, 200), ("button", "Archive", 350, 200), ("button", "Delete", 400, 200), ("text", "First Bank", 300, 300)]
    s = Screen(app="chrome", title="Your statement - Gmail - Google Chrome", rows=bank, mail=True)
    assert lines("open the email from the library", s) == 'click 300 200 "Back to Inbox"\nlook'
    b = front("chrome", "Inbox (3) - Gmail - Google Chrome")
    both = "delete the email from the bank and delete the email from the library"
    assert b._of_what_is_open("Get rid of the bank one and the library one, but keep the rest.", "chrome") == both
    assert b._of_what_is_open("delete the one from the bank and archive the library one", "chrome") == (
        "delete the email from the bank and archive the email from the library"
    )
    assert b._of_what_is_open("open the first one", "chrome") == "open the first one"


def test_the_bell_of_the_channel():
    top = ("button", "Notifications", 1700, 100)
    bell = ("button", "Current setting is personalized notifications. Tap to change your notification setting for Keys", 700, 900)
    s = Screen(app="chrome", title="Piano - YouTube - Google Chrome", rows=[top, bell])
    assert lines("turn on notifications", s).startswith("click 700 900 ")
    opened = dataclasses.replace(s, rows=[top, bell, ("menuitem", "All", 720, 950)], ran=["click 700 900 (ok)"])
    assert lines("turn on notifications", opened).startswith("click 720 950 ")
    assert "click" not in lines("turn on notifications", dataclasses.replace(s, rows=[top]))


def test_the_shortest_by_the_second():
    rows = [("link", "One 9 minutes, 12 seconds", 300, 300), ("link", "Two 9 minutes, 2 seconds", 300, 500), ("link", "Three 1 hour, 1 minute", 300, 700)]
    s = Screen(app="chrome", title="piano - YouTube - Google Chrome", rows=rows)
    assert lines("play the shortest one", s).startswith("click 300 500 ")
    assert lines("play the longest one", s).startswith("click 300 700 ")


def test_signing_out_never_guesses():
    s = Screen(app="chrome", title="Shop - Google Chrome", rows=[("button", "Buy now", 300, 300)])
    assert "click" not in lines("log me out", s) and "say " in lines("log me out", s)
    s = Screen(app="chrome", title="Shop - Google Chrome", rows=[("link", "Account", 1500, 120)])
    assert lines("log me out", s).startswith("click 1500 120 ")
    s = dataclasses.replace(s, rows=[*s.rows, ("link", "Sign out", 1500, 300)], ran=["click 1500 120 (ok)"])
    assert lines("log me out", s).startswith("click 1500 300 ")


def test_a_new_google_document_and_more_words_in_the_search():
    s = Screen(app="chrome", title="Google Docs - Google Chrome", rows=[])
    assert 'type "docs.new"' in lines("start a new document", s)
    assert lines("start a new document", dataclasses.replace(s, title="Shop - Google Chrome")) == ""
    b = front("chrome", "piano lessons - YouTube - Google Chrome")
    assert b._of_what_is_open("add for kids to the search", "chrome") == "search youtube for piano lessons for kids"


def test_the_copied_link_goes_in_the_mail():
    rows = [("combobox", "To recipients", 1500, 500), ("field", "Subject", 1500, 540), ("field", "Message Body", 1500, 700), ("button", "Send (Ctrl-Enter)", 1300, 1000)]
    s = Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", rows=rows, mail=True, ran=['click 100 180 "Compose" (ok)'])
    first = lines("email dana the link i copied", s)
    assert 'type "Dana"' in first and "press ctrl+v" in first and "copied" not in first.replace("i copied", "")
