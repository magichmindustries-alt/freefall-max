# Freefall for Windows

The Windows client: the shared Rust core (`../core`) plus real Windows
backends. One binary, `freefall-windows`, talks to the brain over the loopback
WebSocket like the macOS app does.

```
freefall-windows [--brain ws://127.0.0.1:8765/v1/session] [--text "..."]
                 [--mode dry-run|guide|background|drive] [--private APP] [--seconds N]
                 [--mouse-speed slow|normal|fast|instant] [--yes]
freefall-windows --fake ...      # fake backends, any OS: nothing captured or touched
```

Dry-run is the default. Full screen is the default capture scope; `--private
APP` (the executable name, e.g. `notepad`) binds the session to the topmost
running instance of that app (pid plus process creation time). Background
mode needs `--private APP`: it only acts on the bound app, and a full-screen
session binds none. The client prints what it shares before the first
frame, and Windows draws its yellow capture border around it while the run
lasts. `--private WindowsTerminal` is refused: its tabs can hold other
programs, so the agent could see or type into the wrong one. Start a shell in
a console window of its own (`conhost.exe powershell`) and name the shell.
A Store app is found by its own executable (`Notepad`, `CalculatorApp`), not by
ApplicationFrameHost, which draws every Store app's frame:
`--private ApplicationFrameHost` is refused for that reason. When no window
matches, the error lists the visible windows it considered (title, executable
file name, and why each did not count); titles can name your files, so edit
them before sharing that list.
Esc twice stops everything.

Command results and replies go to stdout. The exit status is 0 when the task
is done, when you stopped it with Esc twice, or when there was no `--text`
(a connection check); 1 when the brain stopped the task, `--seconds` ran out
first or the run failed (no brain, for one), with the reason on stderr; 2 for bad arguments, including a blank
`--text`. The Linux client (`freefall-linux`) shares this runner.

If every build script fails on Windows with `LNK1104: cannot open file
...build_script_build-*.exe`, the checkout path is too long: files under
`clients\target` add about 130 characters, and the linker cannot open paths
over 260. Clone to a shorter path, or point Cargo at a short folder for the
session:

```powershell
$env:CARGO_TARGET_DIR = "C:\ft"
```

## The app (`freefall-gui`)

`clients/windows-gui` is Freefall as an app you talk to:

```
freefall-gui [--brain ws://127.0.0.1:8765/v1/session] [--task TEXT]
```

Nothing to set up: it starts in Drive mode (it clicks and types for you),
listening on the default microphone, with spoken replies on.

- **The voice orb**, at the top center of the screen: its rays grow with
  your voice while it hears you; grey with a slash when muted. Tap it to stop
  a running task, or (when idle) to mute and unmute; right-click for Mute and
  Quit. The agent's own clicks pass through it. Below it: the words it heard, the step it is on, a confirmation pill
  and the answer card.
- **The model's cursor**: an arrow that rests in its cloud on the orb. When
  the agent acts, the arrow alone hops out (the cloud stays and becomes the
  Stop button), flies in an arc to where the click goes, stretching and
  leaning on the way, and lands with a bounce; then it goes home. It is the
  agent's pointer, never yours, and no click waits for it (`companion.rs`;
  `cargo run --example filmstrip` draws a flight without a window).
- **Its own mouse and keyboard.** You keep yours: your pointer does not move
  and you can go on typing in your window (`own.rs`, `win/own.rs`). Windows
  has one pointer and one keyboard focus, so the agent's input goes another
  way: messages to the window for browsers and classic apps, UI Automation
  for the taskbar, Start and modern apps, and only where neither reaches, a
  real click that jumps there and back in one call. An app it opens still
  comes to the front, as any new window does. Moving your mouse no longer
  stops a task; Esc twice does, and so does saying "stop".
- **A mouse and a keyboard, nothing else.** In Drive mode every action is
  mouse or keyboard input: there is no `open` command, no terminal, and an
  element line (`press #3`) clicks the element's center. To start an app the
  model clicks its taskbar icon, or presses win, types its name and clicks it.
- **Drawings**: the brain's `draw` lines (boxes, circles, arrows, lines,
  freehand ink, highlighter, labels, text, cards, numbered steps) and the
  answer card. Ask for one ("underline the title", "write 'call Dana' in
  red at the top") and it stays until you say "clear the drawings", which
  runs at once with no model.
- **Confirmations**: with `FREEFALL_CONFIRM_FOR=email` (the launcher sets it)
  it asks before an email goes out, a payment, and deleting for good, and
  otherwise just acts. Say "yes" or "no", or tap Yes or No on the pill below
  the orb; no answer within a minute is a no. The brain asks the app what is
  really under the click (`ax.at`), so the model's word for it does not
  count (`safety/email_only.py`). The hard refusals stay, the Run box and
  the lock shortcut are refused, and a window is closed only when you asked
  for that.

The orb, cursor and drawings are layered, click-through (except the orb),
never focused and excluded from screen capture (`WDA_EXCLUDEFROMCAPTURE`):
the model never sees them in its frames. `FREEFALL_OVERLAY_IN_CAPTURE=1`
keeps them visible to screenshots, to check how they look; never for a real
run.

**Always listening.** While Freefall runs the microphone is open (Windows
shows its microphone icon) and an energy detector on this PC finds speech
(0.9 s of quiet ends an utterance, and up to 2.5 s when the sentence hangs in
the air: "search for ..."). Silence never leaves the PC; speech
streams to the brain while you talk, so it is transcribed as soon as you
stop. The brain transcribes it on this PC: with
`--stt ollama:lfm3-omni:2b` an Ollama model that hears audio does it
(`ollama pull lfm3-omni:2b`; Ollama's `/v1/audio/transcriptions`, 127.0.0.1
only), or with `--stt parakeet:v3` a speech model the brain runs itself
(`freefall speech-model install parakeet:v3`). Because the app sends the
`hands_free` capability, the brain starts a task only when the words were
said to the computer: room talk is ignored. When the brain and every model run
on this PC, it may ask for one picture of the screen while you talk
(`screen.want`), to tell whether the words are about what is on it and to work
out the first step before you finish; with anything hosted the screen is
captured only once a request is heard. Its name alone ("Freefall?") is
answered with a chime, and for 20 seconds everything you say is for it. What you say while a task runs changes it
("actually, make it blue"), and for half an hour the next request knows the
ones before ("search for cats" right after "go to YouTube" searches there;
"the second one" within half a minute goes on with it). Saying "stop",
tapping the orb or Esc twice stops a task. A microphone that is unplugged or
drops out is opened again by itself, and so is a headset you plug in. While the PC is locked nothing is
heard, no input is sent, and a running task stops (`probe::locked`).

**Timers and reminders.** "Set a timer for ten minutes", "remind me to call
Dana at six", "how long is left", "turn off the alarm": the brain keeps the
list (`reminders.json` beside its other data, so a restart loses none) and
the app chimes, shows the words and reads them out when the time has come
(`say.later`). They ring only while Freefall runs and the PC is awake; one
that came due while it was off is told at the next start. "Put soccer
practice on my calendar for tomorrow at five" opens Google Calendar's own
page with everything filled in and presses Save.

**A video is not you.** The app also reads how loud the sound is that Windows
plays (WASAPI loopback of the default output: one number for every 20 ms,
kept in memory for two minutes and never sent) and compares it with the
microphone (`windows-gui/src/echo.rs`). Once the two have risen and fallen
together for about three seconds of sound, only what is clearly louder than
the loudspeakers counts as you, and an utterance that held nothing else is
thrown away. With headphones the two are not alike and nothing is held back.
You have to talk louder than a video that comes from loudspeakers: at the
same loudness most words are missed. What a video or an advert says ("don't
forget to like and subscribe") starts nothing either
(`audio/attention.py`, `from_a_video`). Measured on recorded clips mixed on
the PC, not yet in a room.

**Without the keyboard.** Everyday chords run at once with no model: copy,
paste, cut, select all, save, undo, redo, scroll to the top or bottom,
switch windows, show the desktop, maximize, close or reopen a browser tab,
"press" or "hit" any key. "Start dictation" types everything you say where
the cursor is until "stop dictation" (the orb says "Dictating" meanwhile);
"new line", "new paragraph" and "scratch that" are keys. Signs can be said,
there and after "write": "dear Sam comma new line how are you question mark".
"Delete that" takes back what was written last. With each frame the app tells the brain the app in
front (its executable's name), the element with keyboard focus and the
pointer, so typing into a text field runs without asking, and Return in
Notepad, WordPad or Word's document starts a new line without asking (in a
browser, a chat box or an unknown field it still asks, unless
`FREEFALL_CONFIRM_FOR=email`).

Tabs, windows, files and the caret have words of their own too
(`brain/chords.py`), each run as the keys a person would press: "go to the
third tab", "open a private window", "open river in a new tab", "make the text
bigger", "find the word garden on this page", "print it"; "put this window on
the left", "Notepad and Chrome side by side", "close all windows" (one at a
time, and it stops when one asks about saving); "rename budget to money",
"delete the letter" (to the Recycle Bin, never past it), "delete the song and
the letter" (both or neither), "make a new folder called School", "copy the budget to Pictures", "sort them by date"; "go up two
lines", "delete the last three words", "make it bold"; "save it as holiday
plans", "take a screenshot"; "next song", "pause the music" (the media keys, so
any player). On a YouTube video: "go back thirty seconds", "go to two minutes",
"one and a half speed", "play it from the start"; on any page "copy the link"
and "bookmark this page". "Write today's date" writes the date itself. "Close
this window", "close Notepad and don't save", "bring the browser back up".
"Delete everything" in a folder deletes nothing and asks which
files. In Word, Google Docs, Excel and Google Sheets there are a few more ("a
bullet list", "make this a heading", "go to B4", "make row one bold"); these
follow the programs' published shortcuts and were tested on made-up windows,
not in the programs themselves.

**Changing a text in your own words.** "Put a title above it, Saturday
shopping", "number those", "it's Kevin, not Colin, all the way through": with
the brain and its models on this PC, the app tells the brain the text that has
the keyboard (`ax.text`, at most 6,000 letters, never a password), the model
writes it out as it should be, and only what differs is typed where it stands
(`brain/rewrite.py`). The new text is dropped, and nothing typed, when it lost
a line you did not name or holds words neither you nor the text had. What you
take back while you talk is left out ("at three, no, half past three"). "Not
Tuesday, it's Friday" changes the word that is written there.

**Spoken replies**: the model's replies and answer cards are read aloud by
`lfm3-omni:2b` through Ollama's `/v1/audio/speech` on 127.0.0.1, and the
mic stays open while Freefall talks: once it has heard you it stops
talking (words that are only its own reply coming back are dropped).

**Only what you asked.** Pressing a button that does something for good or in
your name (subscribe, like, follow, buy, delete, send) needs that in your own
words: "click the channel logo" never presses Subscribe (`brain/restraint.py`).
A request of several steps is split up and each step is done once
(`brain/plans.py`); steps that are certain from the words and the list of what
is on the screen (`ax.seen`) run without the model, and nothing runs after the
last one. A named thing further down the page is scrolled to, a word in your
text is changed where it stands (`ax.find`), and a page that checks for a
person is left to you.

**What you take back.** "Get rid of the library one. No wait, keep that, it's
the photos one I want gone" deletes the photos one, and nothing named after a
"keep that" can be pressed for it. "Delete the budget, no, keep it" does
nothing at all, and "no, scratch that" drops only the sentence before it.

**By its place.** "The second one from the bottom", "the one just under the
pasta one", "the one after this" (in an open mail), "the middle tab", "open
that spreadsheet" and "move both of these" (only when there are just two) find
a thing by where or what it is; when two fit, it does not guess. The same goes
for windows: "close the left one", "swap these two round".

**Emails.** What you ask somebody goes into the message as the question itself
("tell Dana I can't, and ask her if Friday suits": "... Does Friday suit?").
"Get a reply started, but leave it blank" opens the reply and never sends it.

**Say it any way you like.** Words that none of those rules know ("shh, the
baby is sleeping, turn the sound off") are first put in plain commands by the
model on this PC (`brain/plainly.py`, about 0.2 s, most of it while you finish
talking). It is shown the few practice sentences most like yours and what they
came to (`brain/said.py`). A story before the request or a remark after it
changes nothing, and the most common ways to say a thing are known without the
model (`brain/wordings.py`). The model's commands are used only when your own
words speak for them: a command, a name or a number you did not say, or a
"don't" that got lost, and your sentence is used as you said it. With a model
elsewhere this step is left out.

**Things that change every day** (the weather, the news, who won, when a shop
closes, what twenty pounds is in dollars) are looked up on Google in a new tab.
The model on this PC cannot know them and would make something up.

**The mouse and the keyboard themselves**, by name: "double click the budget",
"right click the second video", "hover over the title", "scroll right", "click
the three lines" (or the bell, the gear, the magnifying glass), "press the
Windows key and D", "hold Shift and press End", "press Escape twice", "put the
cursor after cat", "select from dear to regards", "delete everything to the end
of the line". No model is asked for these.

**On the calculator** the model can only enter numbers you said, and in a shop
it never presses Delete when some of the things are to stay in the cart.

**A live view.** While a task runs the app sends 10 pictures a second, and
each step the model gets the newest one with two small ones of the seconds
before (`FREEFALL_EARLIER_FRAMES`), the title of the window in front and the
other open windows, so it sees that an app has opened. After an action that
changes the screen a lot, the brain waits until two pictures look alike.

**Clicks by name.** The model writes `click X Y "words on it"`. When the
element at that point does not carry those words, the app looks for the
nearest one in the window that does (UI Automation) and clicks its middle.

**Speed with local models.** `qwen3.5:4b` plans with a 65,536-token context
(the launcher makes the copy `freefall-qwen3.5-4b-64k`; it can go to 262,144)
and `lfm3-omni:2b` hears and speaks at 8k (`freefall-lfm3-omni-8k`, named to
the app by `FREEFALL_SPEAK_MODEL`); both stay loaded on a 16 GB GPU. Measured
on an RTX 5080: a request is transcribed about 0.4 s after the detector hears
you stop, an instant command runs in milliseconds, and the first command of a
step comes 0.3 to 0.7 s after its picture, 1920 pixels wide
(`FREEFALL_MAX_EDGE`; the client's default is 1280). `qwen4:latest` took 3.5
to 4.5 s. On 36 everyday requests over real pages the 4B model's first step
was right 98 times in 108, 6 of the rest a click a button or two off, which
the words above put right (`.scratch/tune.py`).

Drive mode asks once whether Freefall may move the real mouse and keyboard
and keeps the answer in `client-consent.json`. Before the first frame a dialog
names who receives the screen (the terminal client's consent gate); No sends
nothing.

The brain is found or started once by the terminal client's rules
(`brain::ensure`). From this checkout, `.scratch/freefall-app.ps1` makes the
planner copy, loads both models, starts a brain on Ollama with an owner token
(its log in `%USERPROFILE%\.freefall\brain.log`) and then the app (the
release build when there is one).

Plain Win32 and GDI+ from the `windows` crate the client already pins (no
new crate). The timing, layout, speech detection, settings and runs
(`overlay_model`, `vad`, `settings`, `run`, `model`) are OS-neutral and
tested on any OS. Not in the MSI yet.

## What each part does

| Part | Windows API | Decisions (tested on any OS) |
|---|---|---|
| Process identity, window list | `OpenProcess` + `GetProcessTimes` (exited processes refused), `EnumWindows`, `IsWindowVisible`, `IsIconic`, `DWMWA_CLOAKED`, `DWMWA_EXTENDED_FRAME_BOUNDS` | `winlist.rs` |
| Capture, full screen | Windows.Graphics.Capture monitor item, D3D11 staging readback, WIC JPEG | `frame.rs` (crop, fit the longer edge to 1920) |
| Capture, Private mode | one capture item per top-level window of the target, composited on black; no window or a failed window capture means no frame; `Frame.owner` is the target | `frame.rs` (composite), `winlist.rs` (paint order) |
| Accessibility | `IUIAutomation`, `ElementFromHandleBuildCache` on the target's windows, one cache request (control view, subtree) | `uia.rs` (`to_ax`, rect mapping, re-locating an element) |
| Secure fields | `IsPassword` cached; the value is never in the cache request and is read afterwards for plain fields only, never for a password field or under one; a password field is never acted on by element | `uia.rs` (`reads_value`, `plan_act`) |
| Act, background | `InvokePattern`, `TogglePattern`, `SelectionItemPattern`, `ExpandCollapsePattern`, `ValuePattern.SetValue`, `SetFocus`; raw lines as messages posted to the target's own windows (`WindowFromPoint` checked against the target; keys go to the target thread's focus window, or, when Windows reports none because the app is in the background, its caret window, active window, then topmost window). The pointer never moves. Shortcuts with modifiers need drive mode. | `uia.rs` (`plan_act`), `background.rs`, `winlist.rs` (`first_window`) |
| Act, drive | `SendInput`, every record tagged `EVENT_TAG` in `dwExtraInfo`; typed text goes one character per call with a 15 ms pause at every length (one burst lost and repeated characters in Windows 11 Notepad, and squeezing long lines down to 6 ms still corrupted 2,000-character runs, public #939); the brain refuses a Drive `type` line over 1,000 characters (about 15 s) and tells the model to split it; before each character after the first, a user key or button press, a scroll, lost hooks, a held modifier or another window in front stops the line and lets go of held keys; refused while the user holds left or right Shift, Ctrl, Alt or Win (keys the agent holds itself are left out); in Private mode every point and press must be on the target's window and keys go out only while it is in front; punctuation through `VkKeyScanExW` on the foreground layout | `keys.rs` (`drive`, `pace_typing`, `modifier_guard`, `require_on_target`) |
| Held keys and buttons | what the agent holds (`hold control`, `hold mouse`) is tracked and let go of on Esc twice, takeover, `release all`, a `SendInput` that Windows cuts short (including a character left half typed) and exit; `computer.input.nack` lists what was released | core `plan::Held`, `Input::release_all`; `keys.rs` |
| Esc twice, takeover | `WH_KEYBOARD_LL` and `WH_MOUSE_LL` on their own thread, never swallowing input; the session polls them between brain messages and before every command; if the hook loop fails (`GetMessageW` returns -1) the session stops as if Esc was pressed twice | `hooks.rs`, core `safety.rs`, `session.rs` (`poll_user`) |

Esc twice stops the session in every mode. Takeover (user input interrupting
the agent) applies while commands run or the agent holds a key or button,
and not in background or guide mode, as in the macOS app: the rest of the
batch never runs and held keys are let go.

Esc twice may not reach Freefall while a window running as administrator
has focus: Windows does not pass input meant for an elevated window to a
non-elevated process's hooks. Click a normal window first, or close the
terminal running `freefall-windows`. The client says so before the first frame.

Drive mode asks once whether Freefall may move the real mouse and keyboard
(`consent::Gate::check_drive`, kept in `client-consent.json`; `--yes` answers
it) and refuses without a terminal to ask in. The pointer glides to each
point at `--mouse-speed slow|normal|fast|instant` (fast, the default: 60 ms
across the screen), and any move of yours during a glide stops it and lets go
of held keys. A click within 150 ms of the one before jumps instead. The
model asks for many clicks with one line (`clicks X Y N`, or a grid with
`clicks X1 Y1 X2 Y2 COLS ROWS`); the brain checks and sends each on its own,
at most 400 a task. While Windows.Graphics.Capture runs, a press after a
pointer jump waits for a screen refresh, so from the third click of a burst
the client drops the capture between frames: `freefall-windows` then clicked
611 times a second here (58 before). `freefall-gui` measured 40 to 60 a
second: it also sent a frame every 250 ms (about 150 ms each) and painted its
overlay at every screen refresh. During a burst it now sends one frame a
second and paints 20 times a second; its speed with that has not been
measured yet. The drive fixes above are
tested with fakes on any OS and, on the Windows runner, by
`tests/e2e_windows.rs`; they have not run on this real desktop yet.

The session sends `platform: "windows"` in `session.create`, so the brain plans
ctrl shortcuts (`cmd` is the Windows key there), the safety gate confirms
Shift+Delete and checks other combos for risk, and typed text goes through
the Windows shell deny rules.

Coordinates: the client is per-monitor DPI aware (v2), so global points are
physical pixels and every display reports scale 1. Full-screen capture uses
the primary monitor (display 1). At startup, `--private APP` picks the monitor
showing the largest part of the app's topmost visible window. It stays on
that monitor for the session. If you move the app to another monitor, start
a new session there.

## Tests

```
make test-windows      # every decision above, on any OS
make check-windows     # the real backends type-check for x86_64-pc-windows-msvc, warnings denied
make test-clients      # plus the real brain: tests/brain_platform.rs checks ctrl is planned for this client
```

`tests/e2e_windows.rs` runs on a real Windows desktop only (the
`windows-latest` CI job sets `FREEFALL_WINDOWS_E2E=1`): it starts the brain
with a scripted fake model and the fixture app (`src/bin/fixture.rs`: a Name
field, a Password field holding a known secret, a button), binds to the
fixture in Private mode, types into the field and presses the button through
UI Automation, and checks that the fixture saw the press, the secret never
appeared in any tree, every read and frame was the fixture's, a full-screen
frame is a JPEG of the primary display, and the hooks turn the user's Esc
twice into a stop while ignoring the agent's own tagged Esc.

## Windows CI coverage

The [CI workflow](../../.github/workflows/ci.yml) runs Clippy and the Rust
client tests on a Windows runner, then the desktop end-to-end tests against
the fixture app: capture, UI Automation and the hooks. The separate `msi` job
builds the installer, then installs, checks and removes it.

Try the release on your own setup and report differences, especially for
particular apps, Windows versions and display configurations.

## Packaging

`packaging/build-msi.ps1` builds `Freefall-<version>-x64.msi` (WiX 5, pinned):
the release client in `bin\` (added to PATH), the python.org Windows
embeddable Python in `brain\python\` (version and SHA-256 pinned in the
script), the brain and its dependencies next to it, `freefall-brain.cmd`
to start it on loopback, and `freefall.cmd`, the Start menu entry. Only
`bin\` goes on PATH, so `bin\freefall-brain.cmd` runs the brain launcher one
folder up: `freefall-brain.cmd` (arguments pass through, e.g. `--port 8799`)
and `freefall-windows` both work by name in a new terminal (public #1105).

- **Started by hand.** `freefall-windows` run from a terminal, without
  `--fake`, starts the bundled brain itself when nothing listens at `--brain`
  (public #1213: it used to stop at "connection refused"). It finds the brain
  one folder above its own `bin\` (`brain\python\python.exe`), runs it the
  way `freefall-brain.cmd` does on the `--brain` port, waits up to a minute
  for it to listen, prints its notes (a missing model key, for one), and
  stops it when the run ends; the brain also exits when the client's pipe to
  it closes. If the brain exits before it listens, never listens, or dies
  during the run, the error ends with the brain's own output, one `brain:`
  line each. `--fake` never starts one (it is the Start menu entry's check),
  and a client outside an install adds how to start a brain to "cannot reach
  the brain".

- **The brain proves it is ours.** A brain the client or the Start menu entry
  starts gets a fresh 32-byte owner token in `FREEFALL_OWNER_TOKEN` (the
  entry makes it with the bundled Python). Every client run sends a fresh
  nonce and HMAC-SHA256(token, "freefall owner app\n" + nonce) in
  `session.create` and needs HMAC-SHA256(token, "freefall owner brain\n" +
  nonce) back in `session.created`: the Mac app's handshake. Until then the
  client acts on nothing the brain sends (no command, element table or
  confirmation reply), and without it the run stops with "brain not
  verified" before any frame. The token never crosses the socket. If another
  program (not a Freefall brain) holds the asked port, the client starts its
  brain on the next free one, up to 10 ports on. A brain started by hand
  (`freefall-brain.cmd`, no token) is used as it is, and the run prints
  "brain not verified: this launch did not start the brain".

- **A second launch.** A brain started with a token serves only the
  Freefall that started it. A second Start menu launch, or
  `freefall-windows` in a terminal, while that brain runs is refused by
  it: the client says "another Freefall is running ... Close that Freefall
  first (on Windows, the "Freefall brain" window on the taskbar)" and exits
  3, and the Start menu entry prints "Freefall is already running" at once
  instead of waiting a minute for a second brain that cannot get the port.
  If the first launch's brain window was closed, `freefall-windows` starts
  its own brain with a fresh token.

- **Keys and hosted services.** The brain the client or the Start menu entry
  starts keeps the keys set in the shell (that is where the planner's key
  lives on Windows), but runs with `serve --only-named-hosted`: the safety
  check and speech-to-text use a hosted model only when you named one
  (`decider` / `stt` in the brain's config file, `FREEFALL_DECIDER` /
  `FREEFALL_STT`, or `--decider` / `--stt` to `freefall-brain.cmd`).
  Otherwise the safety check is the offline `local` checker and push to talk
  is off, even with `OPENAI_API_KEY` set, and the brain prints a `note:`
  saying so (public #1250). Every run then prints which hosted services the
  brain sends the screen, text or audio to, from its `session.created`, for
  example `hosted services the brain sends screen, text or audio to:
  Anthropic (planner)`. A self-hosted server is named when its
  `FREEFALL_<VENDOR>_BASE_URL` in this shell is not loopback; an
  OpenAI-compatible server without one is named as "set in the brain's
  config". `freefall-brain.cmd` run by hand does not add the flag.

- **What a user sees.** The installer shows the license, its progress and a
  last page that says where Freefall was installed and that it is in the
  Start menu (WiX's UI extension, pinned to the WiX version). The Start menu
  entry "Freefall" (all users) runs `freefall.cmd`. It first says that the
  Windows preview plans each task and shows what it would do, and does not
  click or type yet. It starts the brain in its own minimized window through
  `freefall-brain.cmd`, unless a brain already answers. It waits up to a
  minute for the connection check to pass (`freefall-windows --fake` with no
  task: fake backends, so the check installs no input hooks and captures no
  screen), then asks for tasks and runs each one with `freefall-windows` in
  dry-run. `cmd.exe` runs both launchers, so no new program ships for them;
  the build writes them with CRLF line ends. Apps and features lists Freefall
  with links to the project and its issues, and removes it.
- **Package check.** Before installing anything, the `msi` CI job and the
  release job run `scripts/ci/check_msi.py tables` on the built MSI. It reads
  the MSI's own database and fails unless it ships `freefall.cmd`, both
  `freefall-brain.cmd` copies, the client, the brain's `python.exe` and
  `LICENSE.txt`, the Start menu entry running `freefall.cmd`, the PATH entry,
  the setup pages and the upgrade code. The v0.2.0 MSI had no launchers, no
  Start menu entry and no setup pages (public #1440, #1462). The same script
  runs locally with msitools: `python3 scripts/ci/check_msi.py tables <msi>`.
- **No Visual C++ runtime needed.** The client links the C runtime in
  (`+crt-static`): a clean Windows has no Visual C++ runtime, and the
  v0.2.0 client needed `VCRUNTIME140.dll`. The CI runners have that runtime,
  so the build checks the client's imports (`check_msi.py imports`) instead.
- **Install check.** The `msi` CI job and the release job run
  `packaging/check-msi.ps1` on the runner after the build. It installs the
  MSI silently and checks the Apps and features entry (name, version,
  publisher, uninstall command), the Start menu entry and its target, the
  installed files, that the installed brain imports, and, with the PATH a
  new terminal gets, that `freefall-brain.cmd` and `freefall-windows` are
  found by name and the brain starts by name. Then it uninstalls
  and checks that the entry, the Start menu entry and the folder are gone.

- **Signed Python.** Windows Smart App Control, which runs only signed or
  reputable code, blocked the unsigned `_asyncio.pyd` and `_overlapped.pyd` of
  the earlier standalone CPython, so the brain could not start (public #810).
  python.org's embeddable Python is signed, and the build fails unless every
  `.exe`, `.dll` and `.pyd` in it has a valid signature from an exact,
  expected signer, matched by certificate thumbprint and common name: the
  Python Software Foundation for everything except `vcruntime140.dll` and
  `vcruntime140_1.dll`, which are Microsoft's: their own signature ("Microsoft
  Windows Software Compatibility Publisher"), or the Windows system catalog's
  ("Microsoft Windows"), which Windows can report instead because it ships the
  same DLLs. The SHA-256 pin on the archive fixes the files themselves. A
  failed check lists every file that did not match.
- **Hash-locked dependencies,** as the macOS DMG does: every dependency is an
  exact pin in `pyproject.toml` (with `pywin32`, mcp's Windows-only
  dependency, under a `sys_platform == 'win32'` marker), installed from
  `scripts/brain-lock-windows.txt` (`python3 scripts/dmg_brain.py lock`
  regenerates it with `uv pip compile --python-platform x86_64-pc-windows-msvc
  --generate-hashes`) with `--require-hashes --no-deps`, wheels only, from
  PyPI only, with `PIP_CONFIG_FILE` set to the null device and no `PIP_*`
  variable from the build machine. The build fails if the lock and the pins
  differ or if pip installed anything that is not an exact pin. The embeddable
  Python has no pip, so a host Python of the same minor version installs into
  its `Lib\site-packages` through a throwaway build venv, and the brain itself
  is built offline (`--no-build-isolation --no-index`) with the locked
  setuptools.
- **Only what the brain runs,** as the macOS DMG does (`PRUNE_SITE` in
  `scripts/dmg_brain.py`). setuptools is left out after the build: its
  unsigned launchers would ship, and its `distutils-precedence.pth` would run
  at every brain start. Of pywin32 only what mcp imports stays: `pywintypes`,
  `win32api`, `win32con` and `win32job` (with `_win32sysloader` and the
  pywintypes DLL). Pythonwin, COM, ISAPI, the service host, the demos, tests,
  headers and the other extension modules are left out. The build, and the
  install check on the installed copy, import these modules and fail if they
  do not load.
- **Still unsigned:** the client and the compiled parts of some dependency
  wheels (cffi, cryptography, msgpack, pillow, pydantic-core, pywin32,
  rpds-py, websockets). The build prints them; Smart App Control judges those
  by reputation.
- **Isolated brain:** `freefall-brain.cmd` runs `python.exe -I -B`, so user
  site-packages, `PYTHONPATH` and `PYTHONUSERBASE` cannot load code into it.
- **No build-machine paths:** the client is built with `--remap-path-prefix`
  for the checkout and the cargo home, pip installs with `--no-compile`,
  `direct_url.json` and the console-script launchers are removed, byte-code is
  compiled once with
  `python -B -m compileall -f -s <stage> -p brain\python --invalidation-mode unchecked-hash`,
  and the build fails if any staged file still names the checkout, the stage
  folder or the cargo home.

It builds a file; it does not sign, upload or publish. The `msi` CI job runs it
on every pull request, with Python 3.13 as the host.

```
pwsh clients/windows/packaging/build-msi.ps1 -HostPython python
```
