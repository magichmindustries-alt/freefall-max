# Freefall protocol

`freefall-protocol.v1.json` is the client-brain wire contract as JSON Schema
(draft 2020-12). One WebSocket per session at `ws://127.0.0.1:8765/v1/session`.
Each text frame is one JSON envelope `{type, id, session, ts, data}` and
validates against the schema; binary frames carry media with a 13-byte header
(`x-media`).

## What the file holds

- `$defs/Envelope`: the envelope, the list of event types, and which `data`
  schema each type uses. Brain frames always carry `id`, `session` and `ts`.
- One `$defs` entry per payload, with `x-events` (the event names that use it),
  `x-direction` (`client-to-brain` or `brain-to-client`), `x-swift` (the
  Swift type) and `examples`.
- `x-media`, `x-modes` (`dry-run` is the default), `x-capabilities`,
  `x-client-errors` and `x-observed-via`: the enumerations clients share.
- `x-draw`: drawing on screen (shapes, ink, the answer card): the lines, options,
  limits and user controls. The macOS client implements it; Windows and Linux
  are marked TODO there and do not send the `draw` capability yet.

Unknown fields are rejected (`additionalProperties: false`), so a field added
on one side and not here fails the tests.

## Who checks it

| Implementation | Test |
|---|---|
| Python brain | `tests/test_protocol_spec.py`: the events the brain receives and emits match the spec, emitted keyword fields are known, every frame of a fake dry-run session validates, the media header and modes match |
| Swift client | `tests/test_protocol_spec.py` reads `Protocol.swift` (events, fields, JSON types, what may be null); `ProtocolSpecTests.swift` decodes every example into the Swift types |
| Rust clients | `clients/core/tests/spec.rs`: events, media header, modes, client payload keys, brain examples parse |
| Rust brain | `clients/protocol/tests/spec.rs`: every client example decodes for each of its events, every payload accepts all of its schema's properties and rejects unknown ones |

`make test-protocol` runs all four.

## Changing the protocol

1. Edit the schema first, with an example for any new payload.
2. Update the brain, the Swift client and `clients/protocol/src/` (`lib.rs`
   for the clients, `brain.rs` for what the brain receives).
3. `make test-protocol`. A new optional field keeps v1; removing or renaming a
   field, or changing what a field means, needs v2 at a new path.

## Rules every client keeps

- Dry-run is the default mode: plan every event, post nothing.
- Guide mode never acts: the client itself refuses every input-posting line
  (click, press, type, element lines) in a guide session, whatever the brain sends.
- `session.create.platform` (`macos`, `windows`, `linux`; absent: the brain
  assumes its own OS) tells the brain which keyboard to plan for: ctrl
  shortcuts on Windows and Linux, where `cmd` is the Windows or Super key.
- Full-screen capture is the default; Private mode binds to one app instance
  (pid plus start time) and fails closed (no window, no frame; a foreign frame
  or a reused pid stops capture for good).
- Accessibility reads only the bound target. Secure text fields and everything
  under them are never read or listed. Another app's name never goes to the
  brain (`client.state.frontmost_app` is the target's name or null).
- Esc twice stops everything (`computer.input.nack` with scope `escape`). A client
  that draws clears its drawings on one Esc and says so (`draw.event` cleared).
- Drawings never post input and are never drawn over a password field.
- A client without UI denies every `confirm.request`.
- The brain listens on loopback only unless the user opts into a remote brain.

## Always listening

A client that keeps the microphone open advertises `hands_free` in
`session.create`. It sends only speech (its own voice detection decides),
one utterance at a time as audio media frames followed by
`input.audio.end`. For such a session the brain starts a task only when the
transcript was said to the computer (the decider's `addressed_to_agent`);
other talk ends with an `error` of code `not_addressed` and starts nothing,
and so does a decider that cannot tell. A stop word still stops.

In a pause of an utterance the brain may ask a client with the `speech.pause`
capability to wait longer for the rest (`wait_ms`: "search for ..."). A client
with `screen.early` answers `screen.want` with one frame and its
`client.state`, so the brain can tell whether the words are about the screen
and think ahead; it advertises that only when nothing it sends leaves the
computer. `input.audio.end.over_voice` says the app was reading a reply aloud
meanwhile. A client with `speech.done` gets one for each `input.audio.end`,
once that utterance is dealt with and any task it starts is named, so it
stays connected until nothing it sent is still being heard. A client with
`say.later` keeps timers and reminders: it shows and reads out the `text`
after `after_ms`, connected or not; the same `id` replaces it, and without a
`text` it is forgotten. The planner's name alone ends with the code `called`: the client
shows it is listening, and what follows is for the brain.

Otherwise such a client may send no screen frames until the brain names the task it
heard (`task.updated` with a title, state `active`): the brain sends that
first, then acts only on a frame received after the request, never on one
left from an earlier task. Spoken words that run nothing ("start dictation",
"stop dictation", a stop word with no task) still end as a task that is
`done` at once, so the client knows the request is over. While a task runs,
a stop word stops it; "yes" or "no" alone answers an open `confirm.request`;
anything else said to the computer is added to the task (the planner reads
it on its next turn) and answered with a short `say`. While dictation is on,
each utterance is typed where the cursor is, and the idle
`computer.label.updated` label is `Dictating` instead of `Listening`.
Dictation and the last scroll ("again") belong to the app that started the
brain (it proved the owner token), not to one connection: a client may
connect anew for each request. After each frame such a client sends its
`client.state` at once; an instant command waits up to 0.3 s for it.

While the whole screen is shared, `client.state` also holds `window_title`
(the window in front) and `windows` (the other open ones, topmost first): the
planner reads them on every turn. A client with the `ax.at` capability
answers an `ax.query` that has `at` (a point of the newest frame) or `focus`
with `ax.result.under`: the role and name of what is there, its window and
app, never a value. With `name` it answers for the nearest element in that
window that carries those words, and `under.at` is where that is. With
`ax.seen` it lists what can be pressed or typed in, in the window in front
(`ax.result.seen`: role, name, middle, and `on` for a switch), and with
`ax.find` where some words stand in the focused text (`ax.result.found`). With `ax.text` it
also sends that text itself (`ax.result.text`), which the brain asks for only
when its planner runs on this computer, to write out a change to it ("number
the lines", "put a title above it"). Config
`confirm_for = "email"` counts only for the app that started the brain, and
only with `ax.at`: without it the usual confirmations stay.

## Saved routines

A client that owns local routines advertises `routines` in `session.create`.
Wait for `session.created.routines == true` before sending `routines.set`.
That message replaces the named plans in this session only. An empty list
clears them. Registration never starts a task or reads another client's files.

In Private mode, the last `task.updated` for a successful, user-started
planner task can include a `routine` candidate. Offer it for review before
saving. A done status alone is insufficient. Each step names a role and
label, or explicitly returns control to the planner. A search step references
a one-based word in the original request. No element numbers, coordinates,
field values or raw typing commands belong in a routine. A single left click
can become a press on the named element under it. For other gestures the
element, when known, is only a hint for the planner.

The user can type or say `run <name>` in the same target app. An explicit Run
button sets `input.text.append.routine_only` to reject a missing routine
instead of treating the stale name as a new request. A unique,
enabled target in the current table goes through normal safety checks,
confirmation and client acknowledgment. An unresolved step passes the
original request and progress to the configured planner. A denial, a stop
or an uncertain acknowledgment ends the run. Guide never acts. Clients
without this capability keep the ordinary task flow.
