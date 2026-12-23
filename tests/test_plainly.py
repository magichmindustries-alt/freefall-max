"""Loose talk in plain commands: what the model makes of a request is used
only when the user's own words speak for it (brain/plainly.py)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from freefall import instant
from freefall.audio import attention
from freefall.brain import plainly, plans, restraint
from test_live_screen_and_email_only import Planner as _Planner
from test_steps_end_to_end import Desk, ask


@pytest.mark.parametrize(
    "said, reply, commands",
    [
        ("Shh, the baby is sleeping, turn the sound off.", "mute", ["mute"]),
        ("I can't hear very well, could you put the words along the bottom?", "turn on the captions", ["turn on the captions"]),
        ("Oh I love this one, give it a thumbs up.", "like", ["like"]),
        ("I like this channel, follow it.", "subscribe", ["subscribe"]),
        ("Three of these mugs in the cart, please.", "set the quantity to 3\nadd it to the cart", ["set the quantity to 3", "add it to the cart"]),
        ("It's not Tuesday, it's Friday.", "change Tuesday to Friday", ["change Tuesday to Friday"]),
        ("I want to see baby elephants.", "search youtube for baby elephants", ["search youtube for baby elephants"]),
        ("Hide everything, I want to see my wallpaper.", "show the desktop", ["show the desktop"]),
    ],
)
def test_what_the_words_speak_for_is_used(said, reply, commands):
    assert plainly.plain(said, reply) == commands


@pytest.mark.parametrize(
    "said, reply",
    [
        # a command nobody asked for
        ("Open the channel of this guy", "open the channel\nsubscribe"),
        ("I like this channel, open it", "like"),
        ("Put on the video with the rocket on it", "play the first video"),
        ("Show me the list again", "show the full description"),
        ("I'm finished with my note, get rid of it", "delete this file"),
        # the model's own words and numbers
        ("Take me to the page about rivers", "search wikipedia for nile delta"),
        ("I want a few of these", "set the quantity to 3\nadd it to the cart"),
        # something the user named that got lost
        ("open the second email", "go to the inbox"),
        ("show me this creator's videos", "open the channel"),
        ("play the third one on the list, I like it", "play the first video"),
        # a "don't" that got lost
        ("Start a message to noa@example.com but don't send it", "send an email to noa@example.com saying hello"),
        ("Open his page without subscribing", "open the channel\nsubscribe"),
        # not an answer at all
        ("Change all the reds to blue", "change ... to ..."),
        ("Mute", "mute"),
        ("Whatever", ""),
        ("Go down, down, down", "scroll down\nscroll down\nscroll down"),
    ],
)
def test_what_they_do_not_speak_for_is_not(said, reply):
    assert plainly.plain(said, reply) == []


def test_which_requests_the_model_is_asked_about():
    assert plainly.worth_asking("ugh, my eyes, can you make it darker in here")
    assert plainly.worth_asking("I need to read about sharks on Wikipedia")
    for said in ("write a letter to my teacher", "reply that I will be late", "how long is this video?", "fix the spelling", "mute"):
        assert not plainly.worth_asking(said), said


def test_the_window_in_front_in_words():
    assert plainly.where("", "", False, []) == "the desktop"
    assert plainly.where("notepad", "Untitled - Notepad", False, []) == "Notepad"
    assert plainly.where("chrome", "Cats - YouTube - Google Chrome", False, [("button", "Pause (k)", 1, 1)]) == "YouTube, a video"
    assert plainly.where("chrome", "Hi - Gmail - Google Chrome", True, [("button", "Reply", 1, 1)]) == "Gmail, an open email"
    assert plainly.where("chrome", "Hi - Gmail - Google Chrome", True, [("button", "Discard draft", 1, 1)]) == "Gmail, writing an email"


class Planner(_Planner):
    async def stream(self, messages, images=None, max_tokens=0):
        self.asked.append(messages[-1].content)
        yield (self.turns.pop(0) if self.turns else 'done "ok"\n')


def local(monkeypatch):
    monkeypatch.setattr("freefall.server.dispatch.egress", SimpleNamespace(is_local=lambda *a: True))


def test_loose_talk_is_done_as_the_plain_command(monkeypatch):
    local(monkeypatch)
    planner = Planner("pause\n")
    desk = Desk("chrome", "A video - YouTube - Google Chrome", rows=[("button", "Pause (k)", 200, 650)])
    ran, _ = ask(monkeypatch, planner, "stop the music for a bit, my hands are full", desk)
    assert ran == ["click 200 650 left"] and len(planner.asked) == 1


def test_a_command_it_made_up_never_runs(monkeypatch):
    local(monkeypatch)
    planner = Planner("open the channel\nsubscribe\n", 'click 120 600 "Studio Kwix"\ndone "Opened the channel."\n')
    desk = Desk("chrome", "A video - YouTube - Google Chrome")
    ran, _ = ask(monkeypatch, planner, "oh nice, let me see who makes these, open their page", desk)
    assert ran == ["click 120 600 left"], ran


def test_a_model_somewhere_else_is_not_asked_first(monkeypatch):
    """One more round trip over the network costs more than it brings."""
    planner = Planner('click 330 600 "Subscribe to Studio Kwix."\ndone "ok"\n')
    ask(monkeypatch, planner, "uh this one is so good, subscribe me to them please", Desk("chrome", "A video - YouTube - Google Chrome"))
    assert len(planner.asked) <= 1


def test_the_cart_is_emptied_one_thing_after_the_other():
    page = [("heading", "Shopping Cart", 200, 100), ("button", "Delete", 300, 200), ("button", "Delete", 300, 300), ("button", "Delete this card", 9, 9)]
    s = plans.Screen(app="chrome", title="Shopping Cart - Shop - Google Chrome", rows=page)
    assert plans.lines("empty my basket", s) == 'click 300 200 "Delete"\nlook'
    s.ran, s.rows = ["click 300 200 left (ok)"] * 2, page[:1]
    assert plans.lines("empty my basket", s).startswith("done")
    s = plans.Screen(app="chrome", title="Shop - Google Chrome", rows=[("button", "2 items in cart", 900, 60), ("button", "Delete", 300, 200)])
    assert plans.lines("empty my basket", s) == 'click 900 60 "2 items in cart"\nlook'


def test_deleting_everything_is_for_a_text():
    assert plans.lines("delete everything", plans.Screen(app="notepad", title="Untitled - Notepad", typing="document")).startswith("press ctrl+a")
    for app, title in (("chrome", "My Drive - Google Drive - Google Chrome"), ("explorer", "Pictures")):
        got = plans.lines("delete everything", plans.Screen(app=app, title=title, typing="document"))
        assert "press" not in got and "click" not in got


def test_marks_and_mails_by_name():
    e = plans.word_edit("put a comma after Sam")
    assert (e.old, e.new, e.do) == ("Sam", ",", "mark")
    assert plans.parts("archive the bank email") == ["open the email from bank", "archive this email"]
    assert plans.parts("delete the unread email") == ["delete the unread email"]
    tabs = [("tab", n, 300 + 90 * i, 520) for i, n in enumerate(("Home", "Videos", "Shorts", "Playlists"))]
    s = plans.Screen(app="chrome", title="Studio Kwix - YouTube - Google Chrome", rows=tabs)
    assert plans.lines("show me their videos", s).startswith('click 390 520 "Videos"\ndone')
    s.rows, s.title = [("link", "Studio Kwix", 120, 600), ("button", "Subscribe to Studio Kwix.", 330, 600)], "A video - YouTube - Google Chrome"
    assert plans.lines("show me the videos of this channel", s) == 'click 120 600 "Studio Kwix"\nlook'
    assert plans.parts("open the file reading list") == ["open the reading list file"]
    assert plans.parts("open the file explorer") == ["open the file explorer"]


def test_a_draft_is_discarded_not_an_email():
    rows = [("button", "Discard draft", 700, 600), ("button", "Send", 500, 600)]
    s = plans.Screen(app="chrome", title="Inbox - Gmail - Google Chrome", rows=rows, mail=True)
    assert plans.lines("discard this draft", s).startswith('click 700 600 "Discard draft"')
    assert plans.lines("delete this email", s).startswith('click 700 600 "Discard draft"')


def test_a_request_behind_a_reason_is_heard():
    from freefall.audio import attention
    from freefall.decide.local import starts_a_command

    def heard(text):
        return any(starts_a_command(c) for c in attention.clauses(text)[1:])

    assert heard("Shh, the baby is sleeping, turn the sound off.")
    for talk in ("So she was like, delete my number", "Come here, close the window please", "Dinner's ready, turn the TV off", "I told her, go home"):
        assert not heard(talk), talk


INBOX = "Gmail, the inbox"


@pytest.mark.parametrize(
    "said, reply, window, commands",
    [
        ("Keep this open, but get Wikipedia up in another tab.", "open a new tab\nsearch wikipedia for ...", "YouTube", ["open a new tab", "go to wikipedia"]),
        ("Delete the library one, I already took that book back.", "delete this email", INBOX, ["open the email from library", "delete this email"]),
        # Nothing is open yet, so there is no "this email" to delete first.
        (
            "Get rid of the bank one and the library one, but keep the rest.",
            "delete this email\nopen the email from the bank\ndelete this email\nopen the email from the library\ndelete this email",
            INBOX,
            ["open the email from the bank", "delete this email", "open the email from the library", "delete this email"],
        ),
        # "Don't" that one of the commands would do all the same.
        ("Two mugs in the cart, but don't buy them.", "set the quantity to 2\nadd it to the cart\nbuy it", "Shop", []),
        ("Two mugs in the cart, but don't buy them.", "set the quantity to 2\nadd it to the cart", "Shop", ["set the quantity to 2", "add it to the cart"]),
    ],
)
def test_plain_commands_for_the_window_in_front(said, reply, window, commands):
    assert plainly.plain(said, reply, window) == commands


def test_the_forward_button_of_the_browser_is_not_an_open_email():
    rows = [("button", "Forward", 60, 50), ("button", "Dana, Thursday", 500, 300)]
    assert plainly.where("chrome", "Inbox (3) - Gmail - Google Chrome", True, rows) == INBOX


def test_no_third_email_is_deleted():
    said = "Get rid of the bank one and the library one, but keep the rest."
    gone = ["Bank, Your statement is ready", "Delete", "Library, Book due soon", "Delete"]
    assert not restraint.another_one("Delete", said, gone[:3])
    assert restraint.another_one("Delete", said, [*gone, "Dana Levi, Dinner on Thursday?"])
    assert not restraint.another_one("Delete", "delete every email in the list", [*gone, "Dana Levi, Dinner on Thursday?"])


def test_an_email_that_was_named_needs_no_model():
    rows = [("button", "Library, Book due soon", 560, 281), ("button", "Bank, Your statement is ready", 560, 204)]
    s = plans.Screen(app="chrome", title="Inbox (3) - Gmail - Google Chrome", rows=rows, typing="", mail=True)
    assert plans.lines("open the email about the library", s).startswith("click 560 281 ")
    assert plans.lines("open the email from the bank", s).startswith("click 560 204 ")
    assert plans.lines("open the email from Paul", s) == ""
    rows = [("button", "Archive", 184, 177), ("button", "Delete", 212, 177), ("button", "Reply", 165, 356)]
    assert restraint.direct("delete this email", rows) == ("button", "Delete", 212, 177)


def writing(**how):
    return plans.Screen(app="notepad", title="Untitled - Notepad", rows=[], typing="document", mail=False, **how)


@pytest.mark.parametrize("said, times", [("New line.", 1), ("go to the next line", 1), ("new paragraph", 2), ("skip a line", 2)])
def test_a_new_line_is_one_return_and_done(said, times):
    lines = plans.lines(said, writing()).splitlines()
    assert lines[:-1] == ["press return"] * times and lines[-1].startswith("done ")


@pytest.mark.parametrize("said, items", [("add bread and butter too", r"bread\nbutter"), ("add eggs", "eggs"), ("Add eggs, too.", "eggs")])
def test_too_is_no_part_of_the_list(said, items):
    assert f'type "{items}"' in plans.lines(said, writing())


def test_scratch_that_by_itself_is_about_what_was_written():
    assert attention.called_off("Search for dogs. Scratch that.") and attention.called_off("never mind")
    assert not attention.called_off("scratch that") and not attention.called_off("No, scratch that.")
    assert plans.parts("delete that and write hello Paul") == ["delete that", "write hello Paul"]
    assert plans.parts("delete all of that and write hello Paul instead") == ["delete everything", "write hello Paul"]


@pytest.mark.parametrize("said", ["delete that", "no, take that back", "delete what I just wrote", "scratch that", "erase the last bit"])
def test_delete_that_is_about_what_was_written(said):
    assert plans.TAKE_BACK.fullmatch(restraint.bare(said))


@pytest.mark.parametrize("said", ["delete that email", "delete the last word", "take that road", "delete the word cat"])
def test_not_everything_with_delete_in_it_is_about_that(said):
    assert not plans.TAKE_BACK.fullmatch(restraint.bare(said))


def test_what_is_written_next_goes_on_with_a_space():
    assert plans.lines("write how are you", writing(after="hello.")).startswith('type " how are you"')
    assert plans.lines("write how are you", writing(after="hello. ")).startswith('type "how are you"')
    assert plans.lines("write how are you", writing()).startswith('type "how are you"')


@pytest.mark.parametrize(
    "field, said, lines",
    [
        ("Message Body", "new line", "press return"),
        ("Message Body", "write I will be late", 'type "I will be late"'),
        ("Message Body", "on the next line write thanks", 'press return\ntype "thanks"'),
        ("To recipients", "new line", 'click 800 500 "Message Body"\npress ctrl+end\npress return'),  # Return in there takes the first name of the list
        ("To recipients", "write I will be late", ""),
    ],
)
def test_writing_on_in_an_email(field, said, lines):
    rows = [("field", "To recipients", 800, 300), ("field", "Message Body", 800, 500), ("button", "Send", 700, 700)]
    s = plans.Screen(app="chrome", title="Inbox - Gmail - Google Chrome", rows=rows, typing="field", typing_in=field, mail=True)
    got = plans.lines(said, s)
    assert got.rsplit("\ndone", 1)[0] == lines and "Send" not in got


@pytest.mark.parametrize(
    "said, written",
    [
        ("hello comma how are you question mark", "hello, how are you?"),
        ("Hello, comma, how are you, question mark.", "Hello, how are you?"),  # as speech recognition writes it
        ("dear Sam comma new line I will be late period see you soon exclamation mark", "dear Sam,\nI will be late. See you soon!"),
        ("that is all period", "that is all."),
        # Words of the text, not signs.
        ("the period of the kings", "the period of the kings"),
        ("add a dash of salt", "add a dash of salt"),
        ("a new line of shoes", "a new line of shoes"),
        ("he put no question mark there", "he put no question mark there"),
    ],
)
def test_signs_that_are_said(said, written):
    assert instant.spoken_marks(said) == written


def test_signs_and_new_lines_while_dictating():
    assert instant.dictated("dear Sam comma new line how are you question mark").lines == ('type "dear Sam,"', "press return", 'type "How are you? "')
    assert instant.dictated("hello there").lines == ('type "hello there "',)
    assert plans.lines("write dear Sam comma new line hello", writing()).startswith(r'type "dear Sam,\nHello"')
    # In a chat or a search box Return sends it.
    chat = plans.Screen(app="chrome", title="Chat - Google Chrome", rows=[], typing="field")
    assert plans.lines("write dear Sam comma new line hello", chat) == ""
