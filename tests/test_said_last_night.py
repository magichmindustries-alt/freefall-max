"""Everyday sentences that went wrong once: another file was renamed, "louder"
pressed Mute, a request was typed in as a comment."""

import dataclasses
import re
from datetime import date, datetime

import pytest

from freefall.brain import clocks, plainly, plans, restraint, rewrite, units, wordings
from freefall.brain.plans import WAIT, Screen, lines

VIDEO = Screen(
    app="chrome", title="Piano for beginners - YouTube - Google Chrome",
    rows=[("combobox", "Search", 900, 110), ("button", "Pause (k)", 100, 900), ("button", "Mute (m)", 150, 900), ("link", "Next (SHIFT+n)", 130, 900), ("button", "Settings", 1100, 900), ("link", "Chess openings 9 minutes", 1500, 450)],
)  # fmt: skip
MAILS = [("button", "Dana, Dinner on Thursday night", 900, 250), ("button", "Bank, Your statement is ready", 900, 280), ("button", "Library, Your book is due", 900, 310)]
INBOX = Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", rows=MAILS, mail=True)
FOLDER = Screen(app="explorer", title="Documents - File Explorer", rows=[("row", "Budget.xlsx", 700, 330), ("row", "Letter.docx", 850, 330)])


@pytest.mark.parametrize(
    "asked, answer",
    [
        ("how many cups in a gallon", "A gallon is 16 cups."),
        ("how many feet are in three miles", "3 miles is 15,840 feet."),
        ("what's ten miles in kilometers", "10 miles is about 16.09 kilometers."),
        ("convert 100 degrees fahrenheit to celsius", "100 degrees Fahrenheit is 37.78 degrees Celsius."),
        ("how many seconds are in half an hour", "Half an hour is 1,800 seconds."),
        ("how many ounces in a pound", "A pound is 16 ounces."),
        ("how many ounces in a cup", "A cup is 8 ounces."),
        ("how many cups are on the table", ""),
        ("how many days in this month", ""),
        ("what is 5 pounds in dollars", ""),
        ("what's twelve times seven", "12 times 7 is 84."),
    ],
)
def test_measures_are_worked_out(asked, answer):
    assert restraint.sum_of(asked) == answer


def test_a_mile_is_no_pound():
    assert units.measure("how many pounds in a mile") == "" and units.measure("how many miles in a mile") == ""


def test_only_the_file_they_named_is_renamed():
    assert "press f2" in lines("rename my budget to spring budget", FOLDER)
    said = lines("rename my essay to final essay", FOLDER)
    assert "press f2" not in said and "I see no essay" in said
    assert plainly.plain("rename my essay to final essay", "rename the file to final essay", "File Explorer") == []


@pytest.mark.parametrize(
    "said, steps",
    [
        ("make it louder please it's too quiet", ["make it louder"]),
        ("i missed that go back ten seconds", ["go back ten seconds"]),
        ("make the text bigger it's hard to read", ["make the text bigger"]),
        ("write it's too quiet in here", ["write it's too quiet in here"]),
        ("copy this and open a new note and paste it", ["copy everything", "open a new note", "paste it"]),
        ("open the comments and like the first one", ["go to the comments", "like the first comment"]),
    ],
)
def test_the_reason_is_no_part_of_it(said, steps):
    assert plans.parts(said) == steps


def test_louder_never_presses_mute():
    assert restraint.not_asked("Mute (m)", "make it louder, it's too quiet", "button")
    assert restraint.not_asked("Mute (m)", "quiet please", "button") == ""


def test_the_next_one_is_the_next_video():
    assert lines("play the next one", VIDEO).startswith("click 130 900 ")
    assert lines("play the next one", dataclasses.replace(VIDEO, rows=[("combobox", "Search", 900, 110)])) == ""


def test_the_thumb_under_the_comment():
    thumbs = [("button", "like this video along with 24 other people", 800, 700), ("button", "Like this comment along with 3 other people", 300, 950)]
    s = dataclasses.replace(VIDEO, rows=[*VIDEO.rows, *thumbs])
    assert lines("like the first comment", s).startswith("click 300 950 ")
    assert "click" not in lines("like the first comment", VIDEO)


def test_the_next_email_stands_where_the_deleted_one_was():
    gone = dataclasses.replace(INBOX, rows=[(r, n, x, y - 30) for r, n, x, y in MAILS[1:]], last_row=("Dana, Dinner on Thursday night", 900, 250, "button"))
    assert lines("open the next", gone).startswith('click 900 250 "Bank')
    assert "click" not in lines("open the next", INBOX)
    opened = dataclasses.replace(INBOX, rows=[("button", "Back to Inbox", 300, 180), ("button", "Older", 1700, 180), ("button", "Reply", 400, 800)])
    assert lines("open the next email", opened).startswith("click 1700 180 ")


def test_the_starred_folder_is_no_star():
    side = [("link", "Starred", 80, 300), ("link", "Snoozed", 80, 330), ("link", "Sent", 80, 360)]
    opened = dataclasses.replace(INBOX, rows=[*side, ("button", "Reply", 400, 800), ("checkbox", "Not starred", 1500, 250)])
    assert lines("star this email", opened).startswith("click 1500 250 ")


def test_the_way_to_a_place():
    s = Screen(app="chrome", title="Google - Google Chrome", rows=[("combobox", "Search", 900, 400)])
    assert "google.com/maps/dir//the+nearest+library" in lines("i need directions to the nearest library", s)
    assert "google.com/maps/dir/tucson/phoenix" in lines("get directions from tucson to phoenix", s)


def test_a_screen_without_a_brightness_slider():
    s = Screen(app="chrome", title="Google - Google Chrome", rows=[])
    assert lines("make my screen a little dimmer", s).startswith("press win+a")
    opened = dataclasses.replace(s, ran=["press win+a (ok)"])
    assert "say " in lines("make my screen a little dimmer", opened)
    found = lines("dim the screen", dataclasses.replace(opened, rows=[("slider", "Brightness", 1700, 800)]))
    assert found.startswith("click 1700 800 ") and "press left" in found and "press right" not in found


def test_no_shop_nobody_named():
    assert plainly.plain("find a blue water bottle", "search amazon for blue water bottle", "Shop") == ["search for blue water bottle"]
    assert plainly.plain("make it louder it's too quiet", "unmute", "YouTube, a video") == []


def test_a_channel_that_is_not_there():
    s = Screen(app="chrome", title="Loading\u2026 - Google Chrome", rows=[], ran=["click 900 110 (ok)", 'type "ltt" (ok)', "press return (ok)"])
    assert lines("go to the ltt channel", s) == WAIT


def test_reasons_leave_letters_alone():
    assert wordings.plainer("email sam saying it's too loud") is None


def test_that_is_too_long_can_say_which_one():
    assert plans.parts("open the one that's too long") == ["open the one that's too long"]
    assert plans.parts("call this file it's too late") == ["call this file it's too late"]


def test_the_next_email_read_out():
    after = dataclasses.replace(INBOX, last_row=("Dana, Dinner on Thursday night", 900, 250, "button"))
    assert lines("read me the next one", after) == 'click 900 280 "Bank, Your statement is ready"\nlook'


SHOP = Screen(
    app="chrome", title="Shop - Google Chrome",
    rows=[("combobox", "Search Shop", 500, 100), ("link", "Blue ceramic mug $12.50", 400, 400), ("link", "Desk lamp $30", 700, 400), ("button", "Cart", 1700, 100)],
)  # fmt: skip


def test_the_mug_on_the_page_is_no_file():
    assert lines("open the mug", SHOP).startswith("click 400 400 ")
    assert plainly.plain("open the mug", "open the file mug", "Shop") == []
    two = dataclasses.replace(SHOP, rows=[*SHOP.rows, ("link", "Red mug $9", 900, 400)])
    assert lines("open the mug", two) == ""


def test_a_shop_sorts_its_own_list():
    assert "click" not in lines("sort by price", SHOP) and "say " in lines("sort by price", SHOP)
    menu = dataclasses.replace(SHOP, rows=[*SHOP.rows, ("combobox", "Sort by: Featured", 1600, 200)])
    assert lines("sort by price", menu) == 'click 1600 200 "Sort by: Featured"\nlook'
    ways = [("option", "Price: High to Low", 1600, 260), ("option", "Price: Low to High", 1600, 230)]
    opened = dataclasses.replace(menu, rows=[*menu.rows, *ways], ran=["click 1600 200 (ok)"])
    assert lines("sort by price", opened).startswith("click 1600 230 ")
    assert lines("sort by price high to low", opened).startswith("click 1600 260 ")


def test_it_keeps_scrolling_until_they_say_stop():
    steps = lines("keep scrolling until i say stop", SHOP).split("\n")
    assert steps[:2] == ["scroll 500 500 0 380", "wait 1600"] and len(steps) == 81
    assert lines("scroll down", SHOP) == ""


def test_the_most_views():
    rows = [("link", "One by A 1,200 views 2 days ago 9 minutes, 12 seconds", 300, 300), ("link", "Two by B 3.4M views 1 year ago 9 minutes, 2 seconds", 300, 500)]
    s = dataclasses.replace(VIDEO, rows=rows)
    assert lines("play the video with the most views", s).startswith("click 300 500 ")
    assert "click" not in lines("play the video with the most views", dataclasses.replace(s, rows=[("link", "One 9 minutes, 12 seconds", 300, 300)]))


def test_a_mail_without_a_box_is_marked_by_a_right_click():
    assert lines("mark the bank email as unread", INBOX) == "click 900 280 right\nlook"
    menu = dataclasses.replace(INBOX, rows=[*MAILS, ("menuitem", "Mark as unread", 950, 400)], ran=["click 900 280 right (ok)"])
    assert lines("mark the bank email as unread", menu).startswith("click 950 400 ")


def test_one_of_them_is_not_all_of_them():
    rows = [("button", "Decrease quantity", 400, 300), ("text", "3", 440, 300), ("button", "Increase quantity", 480, 300), ("button", "Delete", 600, 300)]
    assert restraint.set_to("take one of them out", rows) == 'click 400 300 "Decrease quantity"\ndone "It is 2."'
    assert restraint.throws_all_out("Delete", "take one of them out")
    assert not restraint.throws_all_out("Delete", "take the mug out")


@pytest.mark.parametrize(
    "said, text, after",
    [
        ("write it again on the next line", "the cat sat", "the cat sat\nthe cat sat"),
        ("make the first letter a capital", "the cat sat", "The cat sat"),
    ],
)
def test_changes_that_need_no_model(said, text, after):
    assert rewrite.by_code(said, text) == after


def test_again_is_no_word_to_write():
    note = Screen(app="notepad", title="Untitled - Notepad", typing="document", rows=[("document", "Text editor", 500, 500)])
    assert lines("write it again on the next line", note) == ""


def test_a_file_nobody_called_a_file():
    """From the desktop: no program is called "reading list"."""
    desk = Screen(app="", title="", rows=[("icon", "Chrome", 40, 40)])
    assert lines("open the reading list", desk) == 'press win\ntype "reading list"\nlook'
    ran = ["press win (ok)", 'type "reading list" (ok)']
    start = Screen(app="searchhost", title="Search", typing="field", ran=ran, rows=[("row", "Reading list, Text Document", 300, 300)])
    assert lines("open the reading list", start).startswith("click 300 300 ")
    none = dataclasses.replace(start, rows=[("row", "See web results", 300, 300)])
    assert lines("open the reading list", none) == 'press escape\ndone "I found nothing called reading list."'
    assert lines("open the start menu", desk) == "" and lines("open the reading list", VIDEO) == ""


def test_sorting_the_comments():
    s = dataclasses.replace(VIDEO, rows=[("button", "Sort comments", 500, 700)])
    assert lines("sort the comments by newest", s) == 'click 500 700 "Sort comments"\nlook'


@pytest.mark.parametrize(
    "said, steps",
    [
        ("open the browser and go to netflix dot com", ["open the browser", "go to netflix dot com"]),
        ("go to cool math games dot com", ["go to coolmathgames.com"]),
        ("delete the email from the bank and the library one", ["open the email from the bank", "delete this email", "open the email from the library", "delete this email"]),
        ("get rid of the bank one and the library one, but keep the rest", ["delete the bank one", "delete the library one"]),
        ("delete the bank one and keep the others", ["delete the bank one"]),
    ],
)
def test_two_things_in_one_breath(said, steps):
    assert plans.parts(said) == steps


def test_getting_rid_of_a_file_does_not_open_it():
    assert not restraint.opens_file("That song's been in here for a year. Get rid of it.", "explorer", "row")
    assert restraint.opens_file("Get the song.", "explorer", "row")


def test_the_forecast_before_a_mail_is_not_looked_up():
    said = "The forecast is dreadful. Let anna@example.com and tom@example.com know that the picnic is off."
    assert "type" not in lines(said, INBOX)


@pytest.mark.parametrize("said, wanted", [("open the mug", False), ("open a tab", True), ("open the site of the bbc", True), ("open youtube in a new tab", True)])
def test_a_new_tab_only_when_they_ask_for_one(said, wanted):
    ways = next(p for name, p in restraint._COMMITS if name == "new tab$")
    assert (re.search(ways, said, re.I) is not None) is wanted


def test_what_a_shop_does_not_show_is_sought_there():
    home = dataclasses.replace(SHOP, rows=[("combobox", "Search Shop", 500, 100)])
    assert lines("open the mug", home).startswith('click 500 100 "Search Shop"\ntype "mug"\npress return\n')


PLAYER = Screen(
    app="chrome", title="Piano for beginners - YouTube - Google Chrome",
    rows=[
        ("button", "Pause (k)", 60, 683), ("button", "Mute (m)", 98, 683), ("button", "Save to playlist", 624, 770),
        ("link", "Ten minute pasta by Pasta Lab 9 minutes, 12 seconds", 1500, 200), ("link", "Sky facts by Sky School 9 minutes, 2 seconds", 1500, 320),
    ],
)  # fmt: skip


def test_watch_later_is_picked_after_save():
    assert lines("save this to watch later", PLAYER) == 'click 624 770 "Save to playlist"\nlook'
    ran = ["click 624 770 (ok)"]
    listed = dataclasses.replace(PLAYER, rows=[*PLAYER.rows, ("link", "Watch later", 60, 400), ("checkbox", "Watch later", 900, 500)], ran=ran)
    assert lines("save this to watch later", listed).startswith("click 900 500 ")


def test_the_next_one_on_the_right():
    assert lines("play the next one on the right", PLAYER).startswith("click 1500 200 ")
    assert lines("next video", PLAYER).startswith("click 1500 200 ")
    button = dataclasses.replace(PLAYER, rows=[*PLAYER.rows, ("button", "Next (SHIFT+n)", 140, 683)])
    assert lines("next video", button).startswith("click 140 683 ")


def test_a_comment_is_read_where_the_comments_are():
    assert lines("what does the first comment say", PLAYER).endswith("look")
    there = dataclasses.replace(PLAYER, rows=[*PLAYER.rows, ("field", "Add a comment...", 400, 300)], ran=["scroll 500 500 0 500 (ok)"])
    assert lines("what does the first comment say", there) == ""


def test_the_channel_of_a_result():
    rows = [
        ("link", "One by Linus Tech Tips 9 minutes, 12 seconds", 700, 300), ("link", "Linus Tech Tips", 600, 380),
        ("link", "Two by Short Circuit 9 minutes, 2 seconds", 700, 600), ("link", "Short Circuit", 600, 680),
    ]  # fmt: skip
    s = Screen(app="chrome", title="ltt videos - YouTube - Google Chrome", rows=rows)
    assert lines("go to the channel that made the first one", s).startswith('click 600 380 "Linus Tech Tips"')
    assert lines("open the channel of the second video", s).startswith('click 600 680 "Short Circuit"')


def test_star_the_one_from():
    rows = [*MAILS, ("button", "Not starred", 500, 280)]
    assert lines("star the one from the bank", dataclasses.replace(INBOX, rows=rows)).startswith("click 500 280 ")


@pytest.mark.parametrize(
    "said, steps",
    [
        ("look for a video on how to tie a tie and play the first one", ["search youtube for how to tie a tie", "play the first video"]),
        ("make the volume half", ["set the volume to 50"]),
        ("turn the volume down to a quarter", ["set the volume to 25"]),
    ],
)
def test_said_in_steps(said, steps):
    assert plans.parts(said) == steps


def test_the_thing_whose_page_is_open():
    rows = [("combobox", "Search Shop", 500, 100), ("heading", "Blue ceramic mug, 350 ml", 900, 200), ("button", "Add to Cart", 900, 500)]
    assert lines("open the mug", dataclasses.replace(SHOP, rows=rows)) == 'done "The mug is open already."'


def test_a_word_in_another_language_is_answered():
    assert plans.parts("translate good morning into spanish") == ["how do you say good morning in Spanish"]
    assert plans.parts("translate this page to english") == ["translate this page to english"]


def test_an_answer_is_given_once():
    """"Tell me what it says" was taken for words to write, and it read the
    email out a second time."""
    assert restraint.missing("tell me what it says", False, False) == ""
    assert restraint.missing("tell Dana saying hi", False, False) != ""


@pytest.mark.parametrize(
    "said, steps",
    [
        ("Wifi on, Bluetooth off.", ["turn the wifi on", "turn the bluetooth off"]),
        ("make the text bigger it's too small to read", ["make the text bigger"]),
        ("press the like thingy", ["press the like button"]),
        ("ha ha this is so funny press the like thingy", ["ha ha this is so funny press the like thingy"]),
        ("Put P.S. I love you at the end of my letter.", ["on the next line write P.S. I love you"]),
    ],
)
def test_nothing_they_asked_for_is_lost(said, steps):
    assert plans.parts(said) == steps


def test_answering_somebody_with_a_question():
    m = rewrite.asks_them("Answer Yosef and ask if he can send the one of the boat again.")
    assert rewrite.with_question(m, "Can you send the one of the boat again?") == "reply to Yosef saying Can you send the one of the boat again?"


def test_a_touch_of_zoom_and_no_way_back():
    assert lines("zoom out a touch", VIDEO).startswith("press ctrl+-")
    ways = next(p for name, p in restraint._COMMITS if name == "back$")
    assert re.search(ways, "zoom out a touch", re.I) is None and re.search(ways, "go back", re.I)


@pytest.mark.parametrize(
    "said, steps",
    [
        ("send dana an email saying happy birthday", ["send an email to Dana saying happy birthday"]),
        ("send my teacher an email that says i am sick", ["email my teacher saying i am sick"]),
        ("reply to the bank saying thank you", ["reply to Bank saying thank you"]),
        ("delete the last email in the list", ["open the bottom email", "delete this email"]),
        ("play me the newest video from key notes", ["go to the key notes channel", "play the newest video"]),
        ("play the latest key notes video", ["go to the key notes channel", "play the newest video"]),
        ("play the latest video", ["play the latest video"]),
        ("make it louder and full screen", ["make it louder", "full screen"]),
        ("search for something else, guitar lessons", ["search for guitar lessons"]),
        ("copy it all and email it to dana", ["copy everything", "email dana the link i copied"]),
        ("it's far too dark, put it back to normal", ["turn off dark mode"]),
        ("send me an email saying hi", ["send me an email saying hi"]),
    ],
)
def test_sixty_more_ways_to_say_it(said, steps):
    assert plans.parts(said) == steps


@pytest.mark.parametrize(
    "said, answer",
    [
        ("what's the time in london", "It is 12:30 AM on Wednesday in London."),
        ("what time is it in new york", "It is 7:30 PM on Tuesday in New York."),
        ("what's the time in sydney", "It is 11:30 AM on Wednesday in Sydney."),
        ("what time is it in phoenix", "It is 5:30 PM on Tuesday in Phoenix."),
        ("what time is it in narnia", ""),
    ],
)
def test_the_time_somewhere_else_is_worked_out(said, answer):
    assert clocks.elsewhere(said, datetime(2026, 12, 23, 0, 30)) == answer


@pytest.mark.parametrize(
    "utc, clock",
    [((2026, 3, 8, 9, 59), "1:59 AM"), ((2026, 3, 8, 10, 1), "3:01 AM"), ((2026, 11, 1, 8, 59), "1:59 AM"), ((2026, 11, 1, 9, 1), "1:01 AM"), ((2026, 7, 1, 12, 0), "5:00 AM")],
)
def test_summer_time_somewhere_else(utc, clock):
    assert clocks.elsewhere("what's the time in la", datetime(*utc)) == f"It is {clock} on {'Wednesday' if utc[1] == 7 else 'Sunday'} in LA."


@pytest.mark.parametrize(
    "said, start",
    [
        ("how many days until new year", "10 days until new year. That is on Friday, January 1."),
        ("how long until christmas", "3 days until christmas."),
        ("how many days until thanksgiving", "338 days, that is 48 weeks and 2 days, until thanksgiving. That is on Thursday, November 25."),
        ("how many weeks until the fourth of july", "194 days, that is 27 weeks and 5 days, until the fourth of july. That is on Sunday, July 4."),
        ("how many days until march third", "71 days, that is 10 weeks and 1 day, until march third."),
        ("how many days until passover", ""),
        ("how long until five", ""),
    ],
)
def test_how_many_days_until(said, start):
    told = clocks.days_until(said, date(2026, 12, 22))
    assert told.startswith(start) and bool(told) == bool(start)


def test_a_new_email_half_written_is_thrown_away_with_it():
    rows = [("field", "To recipients", 1400, 500), ("field", "Message Body", 1400, 700), ("button", "Send", 1300, 900), ("button", "Discard draft", 1500, 900)]
    new = plans.Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", mail=True, typing="document", typing_in="Message Body", rows=rows)
    assert lines("delete it", new).startswith("click 1500 900")
    # With an email open beside it, "it" may be that one.
    assert "Discard" not in (lines("delete it", dataclasses.replace(new, rows=[("button", "Reply", 100, 300), *rows])) or "")


def test_a_file_that_is_not_there_is_never_swapped_for_another():
    pics = plans.Screen(app="explorer", title="Pictures - File Explorer", rows=[("row", "Dog.jpg", 403, 313), ("row", "Beach.jpg", 403, 280)])
    assert lines("copy the file cat picture", pics) == 'say "I see no cat picture in this folder."\ndone "Nothing was copied."'
    assert lines("delete the cat picture", pics) == 'say "I see no cat picture in this folder."\ndone "Nothing was deleted."'
    assert lines("delete the dog", pics).startswith("click 403 313")


@pytest.mark.parametrize(
    "said, answer",
    [
        ("today's date please", "Today is Tuesday, December 22, 2026."),
        ("what year is it", "It is 2026."),
        ("what's the date tomorrow", "Tomorrow is Wednesday, December 23."),
        ("what day was yesterday", "Yesterday was Monday, December 21."),
        ("what day is christmas", "Christmas is on Friday, December 25."),
        ("when is thanksgiving", "Thanksgiving is on Thursday, November 25, 2027."),
        ("what day is the 14th", "The 14th is on Thursday, January 14, 2027."),
        ("when is it", ""),
        ("when's my birthday", ""),
    ],
)
def test_the_day_is_never_made_up(said, answer):
    """"Today's date please" was answered with a day a year ago."""
    assert restraint.clock_says(said, datetime(2026, 12, 22, 16, 30)) == answer


@pytest.mark.parametrize(
    "said, looked", [("how old is tom hanks", "how old is tom hanks"), ("who's the king of denmark now", "who's the king of denmark"), ("how old is this video", ""), ("how old is he", "")]
)
def test_what_changes_is_looked_up(said, looked):
    assert clocks.looked_up(said) == looked


def test_archive_and_the_next_one():
    assert plans.parts("archive this and go to the next email") == ["archive this email", "open the email after the one that went"]
    inbox = plans.Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", mail=True, rows=[("button", "Dana Levi, Dinner on Thursday?", 560, 198), ("button", "Bank, Your statement is ready", 560, 237)])
    assert lines("open the email after the one that went", inbox).startswith("click 560 198")
    assert lines("go to the next one", dataclasses.replace(inbox, did="archive")).startswith("click 560 198")
    assert "Which one" in lines("go to the next one", inbox)


def test_an_item_above_another_has_a_line_of_its_own():
    """"Put cheese before eggs" once wrote "cheeseeggs": a Return by itself
    after words is held back."""
    spot = [{"x1": 10, "y1": 20, "x2": 50, "y2": 30, "before": False, "after": False}]
    assert "cheese\\n" in plans.edit_lines(plans.word_edit("put cheese above eggs"), spot)


@pytest.mark.parametrize(
    "said, steps",
    [
        ("i'm bored put something funny on", ["search youtube for funny videos", "play the first video"]),
        ("what's new in my subscriptions", ["go to my subscriptions"]),
        ("look for anything about the boiler", ["look for boiler"]),
    ],
)
def test_more_loose_wishes(said, steps):
    assert plans.parts(said) == steps


def test_only_looking_for_something_funny_starts_nothing():
    assert wordings.plainer("i want to watch something funny") == ["search youtube for funny videos"]


@pytest.mark.parametrize(
    "said, steps",
    [
        ("email sam at example dot com and tell him i got the parcel thank you", ["send an email to sam at example dot com saying i got the parcel thank you"]),
        ("send this video to my brother", ["copy the link", "email my brother the link i copied"]),
        ("actually don't send it close it", ["close this email but keep it"]),
        ("don't send it, just close it", ["close this email but keep it"]),
        ("send her a thumbs up", ["reply saying \U0001f44d"]),
    ],
)
def test_more_about_emails(said, steps):
    assert plans.parts(said) == steps


def test_closing_a_draft_keeps_it_and_the_browser():
    rows = [("field", "Message Body", 1400, 700), ("button", "Send", 1300, 900), ("button", "Discard draft", 1500, 900), ("button", "Save & close", 1600, 300)]
    new = plans.Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", mail=True, typing="document", typing_in="Message Body", rows=rows)
    assert lines("close this email but keep it", new).startswith("click 1600 300")


@pytest.mark.parametrize(
    "said, keys", [("back up a minute", ["press j"] * 6), ("back up thirty seconds", ["press j"] * 3), ("go forward thirty seconds", ["press l"] * 3), ("turn it off", ["press k"])]
)
def test_back_up_is_back(said, keys):
    video = dataclasses.replace(VIDEO, rows=[("button", "Pause (k)", 100, 700), *VIDEO.rows])
    assert [k for k in lines(said, video).split("\n") if k.startswith("press")] == keys


def test_what_comes_next_is_read_from_the_page():
    video = dataclasses.replace(VIDEO, rows=[("link", "Rook endings by Rook Club 12 minutes, 3 seconds", 1500, 200), *VIDEO.rows])
    assert lines("what comes on after this", video).startswith('answer "The next one is Rook endings by Rook Club."')


@pytest.mark.parametrize(
    "said, total", [("add up twelve fifteen and nine", "is 36."), ("add up two hundred and five, ten and twenty five", "is 240."), ("add 27 and 58", "is 85."), ("add together 3, 4 and 5", "is 12.")]
)
def test_adding_up_more_than_two(said, total):
    assert restraint.sum_of(said).endswith(total)


@pytest.mark.parametrize(
    "said, name, asked",
    [
        ("make everything on the screen bigger", "Wi-Fi", False),
        ("turn it off", "Wi-Fi", True),
        ("i want the internet back", "Wi-Fi", True),
        ("make it easier on my eyes at night", "Dark mode", True),
        ("wifi off", "Bluetooth", True),  # a switching word: which one is judged elsewhere
    ],
)
def test_no_switch_nobody_spoke_of(said, name, asked):
    """"Make everything on the screen bigger" turned the wifi off."""
    assert bool(restraint.not_asked(name, said, "switch")) is not asked


def test_words_that_go_on_stay_on_the_line():
    note = plans.Screen(app="notepad", title="*Untitled - Notepad", typing="document")
    assert '" because of the traffic"' in lines("add because of the traffic", note) and "press return" not in lines("add because of the traffic", note)
    assert "press return" in lines("add eggs", note)


def test_a_file_called_something():
    here = plans.Screen(app="explorer", title="Documents - File Explorer", rows=[("field", "Search Documents", 500, 200), ("row", "Budget.xlsx", 403, 313)])
    assert '\ntype "letter"\n' in lines("find a file called letter", here)


def test_everything_bigger_in_a_program_without_zoom():
    assert 'type "text size"' in lines("make everything on the screen bigger", plans.Screen(app="systemsettings", title="Settings"))
    assert lines("make everything on the screen bigger", VIDEO).startswith("press ctrl+=")


@pytest.mark.parametrize(
    "said, words",
    [
        ("in the comment box write please turn the sound down at the start, but don't post it", "Please turn the sound down at the start"),
        ("write nice playing in the comment box, don't post it", "Nice playing"),
        ("comment nice playing", "Nice playing"),
    ],
)
def test_a_comment_said_in_other_ways(said, words):
    video = dataclasses.replace(VIDEO, rows=[*VIDEO.rows, ("field", "Add a comment...", 293, 928)])
    assert lines(said, video) == f'click 293 928 "Add a comment..."\ntype "{words}"\nlook'
    if "post" in said:
        done = dataclasses.replace(video, ran=[f'type "{words}" (ok)'], rows=[*video.rows, ("button", "Comment", 900, 990)])
        assert lines(said, done).startswith("done")


@pytest.mark.parametrize(
    "said, y", [("open the last but one email", 276), ("open the second to last email", 276), ("open the last one", 315), ("open my last email", 198), ("open the last email in the list", 315), ("open the second email", 237)]
)
def test_which_email_is_the_last(said, y):
    names = ["Dana Levi, Dinner on Thursday?", "Bank, Your statement is ready", "Yosef K, Photos from the trip", "Library, Book due soon"]
    inbox = plans.Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", mail=True, rows=[("button", n, 560, 198 + 39 * i) for i, n in enumerate(names)])
    assert lines(said, inbox).startswith(f"click 560 {y}")


def test_a_file_the_search_does_not_find_is_not_looked_for_on_the_web():
    ran = ["press win (ok)", 'type "shopping list" (ok)']
    none = plans.Screen(app="searchhost", title="Search", typing="field", ran=ran, rows=[("button", "Search the web for shopping list", 300, 300)])
    assert lines("open the shopping list file", none) == WAIT
    assert lines("open the shopping list file", dataclasses.replace(none, waited=True)) == 'press escape\ndone "I found nothing called shopping list."'
    assert "press return" in lines("open the shopping list file", dataclasses.replace(none, rows=[("listitem", "My shopping list", 300, 300)]))


@pytest.mark.parametrize(
    "said, seconds", [("go to one minute thirty", 90), ("go to 1:30", 90), ("skip to two and a half minutes", 150), ("go to two minutes and ten seconds", 130), ("jump to thirty seconds", 30), ("go to wikipedia", 0), ("go to the comments", 0)]
)
def test_a_time_in_the_video(said, seconds):
    """"Go to one minute thirty" was searched for."""
    assert plans._a_time_in_it(said) == seconds
    keys = [line for line in lines(said, VIDEO).split("\n") if line == "press l"]
    assert len(keys) == seconds // 10


def test_everything_from_one_person():
    names = ["Dana Levi, Dinner on Thursday?", "Bank, Your statement is ready", "Bank, Your new card", "Library, Book due soon"]
    rows = [("button", n, 560, 198 + 39 * i) for i, n in enumerate(names)]
    inbox = plans.Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", mail=True, rows=rows)
    said = "archive everything from the bank"
    assert lines(said, inbox) == 'click 560 237 "Bank, Your statement is ready"\nlook'
    is_open = dataclasses.replace(inbox, ran=["click 560 237 (ok)"], rows=[("button", "Back to Inbox", 60, 200), ("button", "Archive", 160, 200), ("button", "Delete", 260, 200), ("button", "Reply", 100, 800)])
    assert lines(said, is_open) == 'click 160 200 "Archive"\nlook'
    left = dataclasses.replace(inbox, ran=["click 560 237 (ok)", "click 160 200 (ok)"], rows=[rows[0], rows[3]])
    assert lines(said, left) == 'done "They are gone."'
    assert "nothing was done" in lines("delete all the emails from yosef", inbox)


@pytest.mark.parametrize("said", ["answer that seven works for me", "tell her that's fine for me", "reply saying friday is better for me"])
def test_for_me_is_part_of_the_words(said):
    assert restraint.bare(said) == said
    assert restraint.bare("open youtube for me") == "open youtube"


def test_one_line_and_the_next():
    assert plans.parts("write buy milk on one line and call mum on the next") == ["write buy milk", "on the next line write call mum"]


@pytest.mark.parametrize(
    "said, told",
    [("when is easter next year", "Easter next year is on Sunday, March 28, 2027."), ("when is good friday", "Good friday is on Friday, March 26, 2027."), ("when is passover", "")],
)
def test_easter_is_worked_out(said, told):
    """It had said March 29, 2026."""
    assert clocks.which_day(said, date(2026, 12, 22)) == told
    assert [clocks._easter(y).isoformat() for y in (2025, 2026, 2028)] == ["2025-04-20", "2026-04-05", "2028-04-16"]
    assert clocks.looked_up("when is passover") == "when is passover"


@pytest.mark.parametrize(
    "said, taken",
    [
        ("make a note of this in notepad", True),
        ("make a note of this", True),
        ("put this email in a note", True),
        ("write down what this says in notepad", True),
        ("copy the email into my notes", True),
        ("make a note that says call dana", False),
        ("copy this", False),
        ("write a note to my teacher", False),
        ("put it in the trash", False),
    ],
)
def test_an_open_email_goes_into_a_note(said, taken):
    """The model had shortened it, and once put it in a new email."""
    assert (plans.MAIL_TO_NOTE.fullmatch(restraint.bare(said)) is not None) == taken
    inbox = plans.Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", mail=True, rows=[("button", "Dana Levi, Dinner on Thursday?", 560, 198), ("button", "Bank, Your statement is ready", 560, 237)])
    assert ("which email to open first" in lines(said, inbox)) == taken


@pytest.mark.parametrize("said", ["delete the messages from the trash", "clear everything from my inbox", "delete all my emails from today", "delete everything from last week"])
def test_a_place_or_a_day_is_nobody(said):
    inbox = plans.Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", mail=True, rows=[("button", "Dana Levi, Dinner on Thursday?", 560, 198), ("button", "Bank, Your statement is ready", 560, 237)])
    assert plans._ALL_THEIRS.fullmatch(said) is None and lines(said, inbox) == ""


def test_the_open_email_is_left_first():
    """Never the open one: it may be somebody else's."""
    is_open = plans.Screen(app="chrome", title="Statement - Gmail - Google Chrome", mail=True, rows=[("button", "Back to Inbox", 60, 200), ("button", "Delete", 260, 200), ("button", "Reply", 100, 800)])
    assert lines("delete everything from dana", is_open) == 'click 60 200 "Back to Inbox"\nlook'
    assert lines("delete everything from dana", dataclasses.replace(is_open, ran=['click 60 200 "Back to Inbox" (ok)'])) == WAIT


def test_no_rule_is_named_twice():
    """Two rules had one name: "write an email to Dana about lunch" had
    stopped working, and nothing said so."""
    import ast
    from pathlib import Path

    import freefall

    twice = []
    for path in Path(freefall.__file__).parent.rglob("*.py"):
        body = ast.parse(path.read_text(encoding="utf-8")).body
        seen: dict[str, int] = {}
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names = [node.name]
            elif isinstance(node, ast.Assign):
                uses = {n.id for n in ast.walk(node.value) if isinstance(n, ast.Name)}
                names = [t.id for t in node.targets if isinstance(t, ast.Name) and t.id not in uses]  # built up in steps
            else:
                continue
            twice += [f"{path.name}: {n}" for n in names if n in seen]
            seen.update({n: node.lineno for n in names})
    assert twice == []


COMPOSING = plans.Screen(
    app="chrome", title="Inbox (3) - Gmail - Google Chrome", mail=True, typing="combobox",
    rows=[("combobox", "To recipients", 800, 400), ("field", "Subject", 800, 440), ("field", "Message Body", 800, 600), ("button", "Send (Ctrl-Enter)", 700, 930)],
)  # fmt: skip


@pytest.mark.parametrize(
    "said, to, subject",
    [
        ("new email to sam at example dot com about the football game", "sam@example.com", "The football game"),
        ("write an email to Dana about lunch", "Dana", "Lunch"),
        ("email sam at example dot com about the game", "sam@example.com", "The game"),
    ],
)
def test_an_email_about_something(said, to, subject):
    assert lines(said, COMPOSING) == (
        f'click 800 400 "To recipients"\ntype "{to}"\npress return\nclick 800 440 "Subject"\ntype "{subject}"\nclick 800 600 "Message Body"\ntype "I\'m writing about {subject[:1].lower()}{subject[1:]}."\nlook'
    )


def test_the_subject_may_come_last():
    said = "write to ruth at example dot com that the meeting moved to monday, subject meeting"
    assert plans.parts(said) == ["write to ruth at example dot com with the subject meeting saying the meeting moved to monday"]
    assert plans.parts("email dana@example.com saying hi, subject hello") == ["email dana@example.com with the subject hello saying hi"]


def test_politely():
    assert plans.parts("say no politely") == ["reply saying Thank you so much for asking, but I'm afraid I can't this time."]


def test_the_channel_beside_a_video_in_a_list():
    rows = [("link", "Ten minute pasta by Pasta Lab 240K views 2 days ago 12 minutes, 3 seconds", 470, 240), ("link", "A tour of Mars by Star Desk 340K views 1 year ago 9 minutes, 3 seconds", 970, 280)]
    home = plans.Screen(app="chrome", title="YouTube - Google Chrome", typing="document", rows=rows)
    said = "click the channel logo of the pasta video"
    assert lines(said, dataclasses.replace(home, rows=[*rows, ("picture link", "Pasta Lab", 380, 300)])).startswith('click 380 300 "Pasta Lab"\ndone')
    assert lines(said, home).endswith("\nlook") and lines(said, home).startswith("click 470 240")  # no logo there: from its page


@pytest.mark.parametrize("said, x", [("open the mars video in a new tab", 970), ("open the pasta video in a new tab", 470)])
def test_a_video_in_a_new_tab(said, x):
    rows = [("link", "Ten minute pasta by Pasta Lab 240K views 2 days ago 12 minutes, 3 seconds", 470, 240), ("link", "A tour of Mars by Star Desk 340K views 1 year ago 9 minutes, 3 seconds", 970, 280)]
    home = plans.Screen(app="chrome", title="YouTube - Google Chrome", typing="document", rows=rows)
    assert lines(said, home).startswith(f"click {x} ") and " middle\n" in lines(said, home)


def test_a_link_by_what_it_is_about_in_a_new_tab():
    page = plans.Screen(app="chrome", title="Bridge - Wikipedia - Google Chrome", typing="document", rows=[("link", "Tunnel", 670, 280), ("link", "Tunnels of Europe", 670, 380)])
    assert lines("open the link about tunnels in a new tab", page) == 'click 670 280 middle\ndone "Opened it in a new tab."'


def test_a_sign_at_the_end_of_a_message():
    """It had written "a question mark" in the email."""
    assert lines("put a question mark at the end", COMPOSING) == 'click 800 600 "Message Body"\npress ctrl+end\ntype "?"\ndone "Done."'


def test_what_they_do_not_want_goes_out_of_the_cart():
    cart = plans.Screen(app="chrome", title="Cart - Shop - Google Chrome", typing="document", rows=[("link", "Blue ceramic mug", 300, 200), ("button", "Delete", 166, 236), ("button", "Proceed to checkout", 800, 200)])
    assert plans.parts("i don't want it any more take it out") == ["take it out"]
    assert lines("take it out", cart) == 'click 166 236 "Delete"\ndone "It is out of the cart."'
    assert lines("take it out", dataclasses.replace(cart, title="Mug - Shop - Google Chrome")) == ""


@pytest.mark.parametrize(
    "said, text, sends",
    [
        ("write an email to Dana about lunch on friday", "I'm writing about lunch on Friday.", False),
        ("send dana an email about the school trip", "I'm writing about the school trip.", True),
        ("email ruth at example dot com about the broken fence and don't send it", "I'm writing about the broken fence.", False),
        ("start an email to mum at example dot com about sunday lunch, but I'll finish it later so don't send", "I'm writing about Sunday lunch.", False),
    ],
)
def test_nothing_is_made_up_in_an_email_about_something(said, text, sends):
    """The model had written "at 12 PM", and how great the trip was."""
    (step,) = plans.parts(said)
    first = lines(step, COMPOSING)
    assert first.endswith(f'type "{text}"\nlook')
    done = dataclasses.replace(COMPOSING, ran=[f"{line} (ok)" for line in first.split("\n")[:-1]])
    assert lines(step, done) == ('click 700 930 "Send (Ctrl-Enter)"\ndone "Sent."' if sends else 'done "It is ready, not sent yet."')


@pytest.mark.parametrize(
    "said, steps",
    [
        ("open the calculator and notepad", ["open the calculator", "open notepad"]),
        ("open the calculator, notepad and settings", ["open the calculator", "open notepad", "open settings"]),
        ("open notepad and write hello", ["open notepad", "write hello"]),
        ("Right, I've got my tea. Carry on with the video.", ["play the video"]),
        ("continue the video", ["play the video"]),
    ],
)
def test_two_programs_and_going_on_with_a_video(said, steps):
    """The Start menu had been asked for "calculator and notepad"."""
    assert plans.parts(said) == steps


def test_the_basket_is_opened_and_not_searched_for():
    rows = [("field", "Search", 474, 104), ("link", "Cart 0 items", 1500, 104), ("button", "Add to Cart", 735, 305), ("button", "Add to List", 735, 405)]
    shop = plans.Screen(app="chrome", title="Blue ceramic mug - Shop - Google Chrome", typing="document", rows=rows)
    for said in ("show me the basket", "show me the cart", "go to my basket"):
        found = lines(said, shop)
        assert found.startswith("click 1500 104") or not found and restraint.direct(said, rows) == rows[1]
    assert lines("add it to my list", shop) == 'click 735 405 "Add to List"\ndone "It is on your list."'


def test_listening_is_no_list():
    """It had searched and stopped there, or gone on after the page was open."""
    said = (
        "There's something on at the town hall, my neighbour was telling me, only I wasn't really listening. "
        "Look up what's on at Leeds town hall this weekend, and then open whatever comes up at the top."
    )
    steps = ["search google for what's on at Leeds town hall this weekend", "click the top result"]
    assert plainly.plain(said, "\n".join(steps), "Google, a page to search the web") == steps


def test_all_of_it_is_no_word_in_the_text():
    """"Delete all of it" had answered "I cannot find those words"."""
    note = plans.Screen(app="notepad", title="*Untitled - Notepad", typing="document")
    for said in ("delete all of it", "delete all of this", "erase it all"):
        assert plans.word_edit(said) is None and lines(said, note).startswith("press ctrl+a\npress delete")
    assert plans.word_edit("take eggs off the list") is not None


def test_one_line_cannot_be_bigger_in_notepad():
    note = plans.Screen(app="notepad", title="*Untitled - Notepad", typing="document")
    assert "in one size" in lines("make the first line bigger", note)
    assert lines("make the text bigger", note).startswith("press ctrl+=")


@pytest.mark.parametrize("said, key", [("make the pictures bigger", 2), ("make the icons smaller", 4), ("make them larger", 2)])
def test_bigger_pictures_in_a_folder(said, key):
    """It had sorted them by size."""
    folder = plans.Screen(app="explorer", title="Pictures - File Explorer", rows=[("row", "Mug.jpg", 500, 200)])
    assert lines(said, folder).startswith(f"press ctrl+shift+{key}\n")


def test_the_last_word_of_an_email():
    assert lines("delete the last word", COMPOSING) == 'click 800 600 "Message Body"\npress ctrl+end\npress ctrl+backspace\ndone "Deleted."'
    assert lines("delete the last two words", COMPOSING).count("press ctrl+backspace") == 2


def test_the_picture_of_a_channel_on_the_real_page():
    rows = [("link", "Ten minute pasta 12 minutes, 3 seconds", 470, 240), ("link", "Go to channel Pasta Lab", 380, 300), ("link", "A tour of Mars 9 minutes, 3 seconds", 970, 240), ("link", "Go to channel Star Desk", 880, 300)]
    home = plans.Screen(app="chrome", title="YouTube - Google Chrome", typing="document", rows=rows)
    assert lines("click the channel logo of the pasta video", home).startswith('click 380 300 "Go to channel Pasta Lab"\ndone')
    assert lines("click the channel logo of the mars video", home).startswith('click 880 300 "Go to channel Star Desk"\ndone')


GOOGLE = [("combobox", "Search", 960, 720), ("button", "Google Search", 860, 800), ("button", "I'm Feeling Lucky", 1060, 800), ("link", "Images", 1700, 110), ("tab", "Google", 150, 20)]


@pytest.mark.parametrize("said", [
    "Like it.", "Now subscribe.", "Click the subscribe button", "Click the channel logo.", "Turn the captions on", "Skip the ad", "Send it", "Add it to my cart", "Next video",
    "Open the second video", "Click the play button", "Delete it", "Show me the reviews",
])
def test_what_is_not_there_is_said(said):
    """The model pressed Bookmark, the menu or New Tab instead."""
    assert restraint.not_here(said, GOOGLE, "Google - Google Chrome")


@pytest.mark.parametrize("said", ["Search for cats", "Go to YouTube", "Click Images", "Write hello", "Click the blue button", "Scroll down", "What does this say"])
def test_the_rest_is_left_to_the_others(said):
    assert not restraint.not_here(said, GOOGLE, "Google - Google Chrome")


def test_the_channel_logo_where_there_are_many_or_one():
    home = [("link", "Ten minute pasta 12 minutes, 3 seconds", 470, 240), ("link", "A tour of Mars 9 minutes, 3 seconds", 970, 240), ("link", "Pasta Lab", 420, 300)]
    assert restraint.not_here("click the channel logo", home, "YouTube - Google Chrome").startswith("Whose channel?")
    theirs = [("button", "Subscribe to Pasta Lab", 700, 400), ("tab", "Home", 300, 500), ("link", "Videos", 400, 500), ("link", "Playlists", 500, 500)]
    assert restraint.not_here("click the channel logo", theirs, "Pasta Lab - YouTube - Google Chrome") == "This is their channel already."


def test_down_at_the_comments_it_goes_up_for_the_buttons_of_the_video():
    below = [("button", "Reply", 400, 500), ("button", "Like this comment along with 3 other people", 300, 500)]
    title = "Piano for beginners - YouTube - Google Chrome"
    assert restraint.further_up("click the channel logo", below, title) and restraint.further_up("subscribe", below, title)
    assert not restraint.further_up("scroll down", below, title)
    assert not restraint.further_up("subscribe", [*below, ("button", "Subscribe to Key Notes", 700, 400)], title)
    assert not restraint.further_up("subscribe", below, "YouTube - Google Chrome")


def test_one_email_never_takes_all_of_them():
    """"Delete it" in the list had ticked every email and deleted them."""
    assert restraint.not_asked("Select", "delete it", "checkbox") and restraint.not_asked("Select all", "archive this email", "checkbox")
    for said in ("delete all of them", "archive everything", "select them", "mark all my emails as read", "delete these emails"):
        assert not restraint.not_asked("Select", said, "checkbox")
    assert restraint.this_mail("Delete it.") == "delete this email" and restraint.this_mail("get rid of that one") == "delete this email"
    assert restraint.this_mail("archive this") == "archive this email" and not restraint.this_mail("delete the second one")


def test_the_menu_of_the_browser_only_for_what_is_in_it():
    assert restraint.not_asked("Chrome menu", "like it") and not restraint.not_asked("Chrome menu", "open my history")


@pytest.mark.parametrize("said, steps", [
    ("Delete Dana's email", ["open the email from Dana", "delete this email"]),
    ("What does the email from Dana say?", ["open the email from Dana", "read me what this email says"]),
    ("Reply to Dana's email", ["open the email from Dana", "reply to this email"]),
    ("Forward the email from the bank to jo@example.com", ["open the email from the bank", "forward this email to jo@example.com"]),
    ("Forward Dana's email to my mom", ["open the email from Dana", "forward this email to my mom"]),
    ("what is Dana's email", ["what is Dana's email"]),
])
def test_somebodys_email(said, steps):
    assert plans.parts(said) == steps


@pytest.mark.parametrize("said, mail", [
    ("Delete the email from Dana", True), ("Do I have any new emails?", True), ("Open the last email", True), ("What does Dana's email say?", True), ("read my emails", False),
    ("Open my email", False), ("Write an email to Dana", False), ("Delete the email address", False), ("Open the email tab", False), ("Play the video about email", False),
])
def test_an_email_is_meant_wherever_they_are(said, mail):
    """"Delete the email from Dana" on YouTube had taken 29 seconds."""
    assert plans.about_an_email(said) is mail


def test_a_click_is_never_a_search_in_a_shop():
    page = plans.Screen(app="chrome", title="Striped mug - Shop - Google Chrome", typing="document", rows=[("field", "Search Shop", 500, 107), ("button", "Add to Cart", 700, 400)])
    assert lines("click the picture", page) == "" and lines("show me the reviews", page) == ""
    assert "type \"lamp\"" in lines("open the lamp", page)


def test_a_picture_is_not_the_tab_with_its_name():
    tab = ("tab", "Blue mug", 150, 20)
    assert restraint.place([tab], "Blue mug", (300, 500)) is None and restraint.place([tab], "Blue mug", (150, 25)) == tab


DESK = Screen(app="", title="", rows=[("taskbar", "Google Chrome pinned", 600, 1060)])
VIDEO_ON = Screen(app="chrome", title="Piano for beginners - YouTube - Google Chrome", typing="document", rows=[("button", "Pause (k)", 100, 700), ("button", "Subscribe to Key Notes", 700, 800)])


def test_nothing_to_write_means_nothing_is_written():
    """"Reply to her" on YouTube had put "I love this video!" under the video,
    and "play it" in the emails had written "hello" in a new one."""
    for said in ("Reply to her.", "play it", "like it", "open the email", "Send it."):
        assert restraint.nothing_to_write(said, "I love this video!")
    assert not restraint.nothing_to_write("reply that I'm coming", "I'm coming")
    assert not restraint.nothing_to_write("write a poem about the sea", "The waves come in")
    assert not restraint.nothing_to_write("open my email", "mail.google.com")
    assert restraint.not_asked("✎ Compose", "play it") and not restraint.not_asked("✎ Compose", "start a new email")


def test_close_it_closes_the_page():
    assert lines("close it", VIDEO_ON).startswith("press ctrl+w")
    assert "Nothing is open" in lines("close it", DESK) and "alt+f4" not in lines("close this window", DESK)
    mail = Screen(app="chrome", title="Dinner - Gmail - Google Chrome", mail=True, typing="document", rows=[("button", "Back to Inbox", 280, 178), ("button", "Reply", 300, 400)])
    assert lines("close it", mail).startswith('click 280 178 "Back to Inbox"')


def test_a_list_or_a_video_that_is_somewhere_else():
    note = dataclasses.replace(VIDEO_ON, windows=[("notepad", "shopping - Notepad")])
    assert plans.list_elsewhere("Add eggs to my shopping list.", note) == "open notepad, then add eggs to the list"
    assert plans.list_elsewhere("Add eggs to my shopping list.", VIDEO_ON) == "open the shopping list file, then add eggs to the list"
    assert plans.list_elsewhere("add it to my list", VIDEO_ON) == "" and plans.list_elsewhere("add this song to my playlist", VIDEO_ON) == ""
    assert plans.list_elsewhere("add eggs to the list", Screen(app="notepad", title="a - Notepad", typing="document")) == ""
    assert "I see no list here" in lines("add eggs to the list", VIDEO_ON)
    mail = Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", mail=True, typing="document", rows=[("button", "Dana Levi, Dinner on Thursday?", 560, 198)])
    assert plans.video_elsewhere("Play the pasta video.", mail) == "search youtube for pasta, then play the first video"
    assert plans.video_elsewhere("Play the next video", mail) == "" and plans.video_elsewhere("Play the pasta video", VIDEO_ON) == ""


def test_who_a_reply_goes_to():
    assert plans.replies_to("Reply to Dana saying I'm coming.") == "Dana" and plans.replies_to("reply to Dana") == "Dana"
    for said in ("Reply to her", "reply to this email", "Reply to the bank", "reply saying yes"):
        assert plans.replies_to(said) == ""


def test_it_in_a_folder_with_nothing_picked_is_asked_about():
    """"Delete it" in Downloads had thrown the mug picture out, "rename it to
    holiday" had taken the dog."""
    folder = Screen(app="explorer", title="Downloads - File Explorer", rows=[("row", "Song.mp3", 400, 300), ("row", "Mug.jpg", 400, 340)])
    for said in ("delete it", "open it", "print it", "send it to Dana", "throw it away", "copy it"):
        assert "Which one?" in lines(said, dataclasses.replace(folder)), said
    assert lines("open it", dataclasses.replace(folder, before="Find the mug picture")).startswith('double 400 340 "Mug.jpg"')
    assert "press delete" in lines("delete it", dataclasses.replace(folder, before="Find the mug picture"))
    assert "press delete" in lines("delete it", dataclasses.replace(folder, picked=("Mug.jpg", 400, 340)))
    assert lines("rename it to holiday", dataclasses.replace(folder)) == "press f2\nlook"
    assert "Which one?" in lines("rename it to holiday", dataclasses.replace(folder, ran=["press f2 (ok)"]))
    marked = dataclasses.replace(folder, typing="row", typing_in="Mug.jpg")
    assert "Do you mean Mug.jpg?" in lines("delete it", marked) and lines("open it", dataclasses.replace(marked)).startswith('double 400 340 "Mug.jpg"')
    assert "press delete" in lines("delete the mug", dataclasses.replace(folder))


def test_it_among_several_switches_is_the_one_just_spoken_of():
    """"Turn it off" in the settings had switched the wifi off."""
    page = Screen(app="systemsettings", title="Settings", rows=[("switch", "Wi-Fi", 900, 300), ("switch", "Bluetooth", 900, 400)], on={(900, 300): True, (900, 400): True})
    assert "Turn what off?" in lines("turn it off", page)
    assert lines("turn it off", dataclasses.replace(page, before="Turn on the bluetooth")).startswith('click 900 400 "Bluetooth"')
    assert lines("turn it back on", dataclasses.replace(page, before="is the wifi on")) == 'done "Wi-Fi is on already."'


def test_only_what_is_open_can_be_closed():
    """"Close the email" with a video in front had closed the browser."""
    page = Screen(app="chrome", title="Bridge - Wikipedia - Google Chrome", typing="document", rows=[("link", "River", 400, 400)])
    assert "I see no email open here" in lines("close the email", VIDEO_ON) and "I see no video open here" in lines("close the video", page)
    assert "I see no" not in lines("close the video", VIDEO_ON) and "I see no" not in lines("close the note", Screen(app="notepad", title="a - Notepad", typing="document"))
    assert "Notepad" in lines("close the note", dataclasses.replace(page, windows=[("notepad", "a - Notepad")], rows=[*page.rows, ("taskbar", "Notepad - 1 running window", 700, 1060)]))
    for said in ("Buy it", "Open the attachment", "Go to the second page"):
        assert restraint.not_here(said, page.rows, page.title), said
    assert plans.about_an_email("delete the email") is False and plans.about_an_email("delete the last email") is True
