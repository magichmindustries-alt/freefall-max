//! One task, from connecting to the brain to its end, with every command,
//! result, reply and note handed to the window as it happens.
//!
//! This is `runner::run_with_output` (the terminal client) with two changes
//! a window needs: lines come live instead of at the end, and Stop in the
//! window stops the task the same way Esc twice does. The checks before the
//! first frame are the same: the owner proof, Private mode's display, and
//! the consent gate.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::mpsc::{Receiver, TryRecvError};
use std::time::{Duration, Instant};

use freefall_client_core::disclosure;
use freefall_client_core::owner;
use freefall_client_core::privacy::{CaptureScope, private_display};
use freefall_client_core::protocol::BrainEvent;
use freefall_client_core::runner::{NOT_VERIFIED, RunHooks, log_lines};
use freefall_client_core::safety::ConfirmPolicy;
use freefall_client_core::safety::{UserEvent, UserEventKind};
use freefall_client_core::session::{Client, ClientConfig};
use freefall_client_core::show::Observer;
use freefall_client_core::transport::{Transport, WsTransport};
use freefall_client_core::{backend::Backends, runner::Args};

/// What a log line is, so the window can mark it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    /// The session's own notes: connected, verified, consent, shared.
    Info,
    /// A command the brain sent, before it runs.
    Command,
    /// A command's result.
    Result,
    /// The model's words to the user (`say:`).
    Say,
    /// The brain's state (Thinking, Acting, Paused): the window's status line.
    Status,
    /// Something went wrong or was refused.
    Problem,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Entry {
    pub kind: Kind,
    pub text: String,
}

impl Entry {
    pub fn new(kind: Kind, text: impl Into<String>) -> Self {
        Entry {
            kind,
            text: text.into(),
        }
    }

    /// The line in the window's log.
    pub fn line(&self) -> String {
        let mark = match self.kind {
            Kind::Info | Kind::Status => "  ",
            Kind::Command => "> ",
            Kind::Result => "  = ",
            Kind::Say => "Freefall: ",
            Kind::Problem => "! ",
        };
        format!("{mark}{}", self.text)
    }
}

/// Said when the user stopped the task (Stop, or Esc twice).
pub const STOPPED: &str = "Stopped. Freefall let go of everything and sends nothing more for this task.";
/// How a run ends whose task the brain stopped.
pub const TASK_STOPPED: &str = "task stopped";
const TASK_TIMEOUT: &str = "timed out before the task ended";
/// Brain errors that refuse the request itself (as in the runner).
const REFUSED_REQUEST: [&str; 2] = ["missing_key", "dry_run_only"];

/// Esc twice, as the session's user monitor reports it: what Stop in the
/// window feeds the session, so both stop the same way (input let go, a
/// nack with scope escape, the session stopped for good).
pub fn stop_events() -> [UserEvent; 2] {
    let esc = |t| UserEvent {
        kind: UserEventKind::KeyDown { escape: true },
        tag: 0,
        t,
    };
    // Same time: the second is always within the double-press window, and
    // a real Esc just before only makes the first one count already.
    [esc(0.0), esc(0.0)]
}

/// The run's user monitor with Stop added: when `stop` is set, Esc twice
/// comes after whatever the OS monitor reported.
pub fn with_stop(
    mut monitor: freefall_client_core::session::UserMonitor,
    stop: Arc<AtomicBool>,
) -> freefall_client_core::session::UserMonitor {
    Box::new(move || {
        let mut events = monitor();
        if stop.swap(false, Ordering::SeqCst) {
            events.extend(stop_events());
        }
        events
    })
}

/// What the app sends a running task besides Stop.
#[derive(Debug)]
pub enum Inbox {
    /// The user answered a confirmation in the top bar.
    Confirm { id: String, approved: bool },
    /// The user spoke during the task (24 kHz PCM16): the brain hears it
    /// as speech ("stop" stops; anything else may change the task). True: a
    /// reply was read aloud meanwhile.
    Speech(Vec<u8>, bool),
    /// The user is speaking during the task: the words stream to the brain
    /// as they are said, so "stop" is heard in the pause after it and a
    /// sentence that hangs in the air gets its time. With its number.
    Live(u32, Receiver<Live>),
}

/// What the always-listening app adds to a task.
#[derive(Default)]
pub struct Extras<'a> {
    /// The overlay: it sees where the model aims, what it draws, its
    /// states and confirmations (which it then answers through `inbox`).
    pub observer: Option<Observer>,
    /// The request was spoken, not typed: 24 kHz PCM16 sent as audio, and
    /// the brain starts a task only if it was said to the computer.
    pub speech: Option<Speech>,
    /// What comes in while it runs. Speech that comes too late for this task
    /// stays in it.
    pub inbox: Option<&'a Receiver<Inbox>>,
    /// Told when the brain asks for more time to finish a sentence
    /// (`speech.pause`): the quiet, in ms, that ends this utterance.
    pub patience: Option<Arc<AtomicUsize>>,
}

/// A spoken request.
pub enum Speech {
    /// A whole utterance, and whether a reply was read aloud meanwhile.
    Whole(Vec<u8>, bool),
    /// An utterance still being said: the session connects and captures
    /// while you talk, the audio streams as it comes, and the brain starts
    /// transcribing in your first pause, so the words are ready about when
    /// you stop. A short command that is whole runs in that pause.
    Live(Receiver<Live>),
}

#[derive(Debug, Clone, PartialEq)]
pub enum Live {
    /// Its audio, and whether that is speech or a pause in it.
    Audio(Vec<u8>, bool),
    /// The utterance ended: transcribe it. Was a reply read aloud meanwhile?
    End(bool),
    /// It was a blip, not speech: nothing is transcribed.
    Drop,
}

/// How long a live utterance may go quiet on the wire before it is dropped
/// (the speech detector ends one within a second of silence).
const LIVE_GAP: Duration = Duration::from_secs(10);

/// Brain errors that end a spoken request with nothing started.
const SPEECH_ENDED: [&str; 5] = ["not_addressed", "audio", "audio_empty", "audio_busy", CALLED];

/// The brain's answer to its own name with no request in it.
const CALLED: &str = "called";
/// Shown when the task is over and the connection stays only for what the
/// user is saying, or just said.
pub const OVER: &str = "the task is over";
/// Starts the entry that holds the words of that answer.
pub const CALLED_ENTRY: &str = "called: ";

/// Connect to `a.brain` and run the task. `stop` is the window's Stop.
pub fn run_task(
    client_name: &str,
    a: &Args,
    backends: Backends,
    hooks: RunHooks,
    stop: Arc<AtomicBool>,
    out: &mut dyn FnMut(Entry),
) -> Result<(), String> {
    run_task_with(client_name, a, backends, hooks, stop, Extras::default(), out)
}

/// [`run_task`] with the overlay, a spoken request or an inbox.
pub fn run_task_with(
    client_name: &str,
    a: &Args,
    backends: Backends,
    hooks: RunHooks,
    stop: Arc<AtomicBool>,
    extras: Extras<'_>,
    out: &mut dyn FnMut(Entry),
) -> Result<(), String> {
    let t = WsTransport::connect(&a.brain, Duration::from_secs(5))?;
    run_on_with(t, client_name, a, backends, hooks, stop, extras, out)
}

/// [`run_task`] over a transport already connected.
pub fn run_on<T: Transport>(
    t: T,
    client_name: &str,
    a: &Args,
    backends: Backends,
    hooks: RunHooks,
    stop: Arc<AtomicBool>,
    out: &mut dyn FnMut(Entry),
) -> Result<(), String> {
    run_on_with(t, client_name, a, backends, hooks, stop, Extras::default(), out)
}

/// [`run_on`] with [`Extras`].
#[allow(clippy::too_many_arguments)]
pub fn run_on_with<T: Transport>(
    t: T,
    client_name: &str,
    a: &Args,
    backends: Backends,
    mut hooks: RunHooks,
    stop: Arc<AtomicBool>,
    mut extras: Extras<'_>,
    out: &mut dyn FnMut(Entry),
) -> Result<(), String> {
    let speech = extras.speech.take();
    if a.text.is_none() && speech.is_none() {
        return Err("no task".into());
    }
    let mut cfg = ClientConfig::new(client_name);
    cfg.owner_token = hooks.owner_token.clone().or_else(|| owner::from_env(&a.brain));
    let verified = cfg.owner_token.is_some();
    cfg.mode = a.mode;
    let overlay = extras.observer.is_some();
    if overlay {
        cfg.overlay = true;
        cfg.hands_free = true;
        cfg.confirm = ConfirmPolicy::Ask;
    }
    if a.mode == freefall_client_core::protocol::Mode::Drive {
        // Asked once and kept (consent::Gate); a no ends here, before
        // anything is captured. Fake runs (no gate) drive the fakes.
        if let Some(gate) = &mut hooks.consent {
            gate.check_drive(&mut |line| out(Entry::new(Kind::Info, line)))?;
        }
        cfg.drive_consent = true;
    }
    if let Some(name) = &a.private {
        let display = match backends.capture.displays().as_slice() {
            [] => return Err("no display".into()),
            [only] => only.id,
            displays => private_display(hooks.target, displays, &backends.capture.windows())
                .ok_or_else(|| format!("no visible window of {name:?} on any display"))?,
        };
        cfg.scope = CaptureScope::Private {
            display,
            binding: hooks.target,
            name: name.clone(),
        };
    }
    let mut c = Client::new(cfg, t, backends);
    if let Some(observer) = extras.observer.take() {
        c.set_observer(observer);
    }
    let monitor = std::mem::replace(&mut hooks.user_events, Box::new(Vec::new));
    c.set_user_monitor(with_stop(monitor, stop.clone()));
    let created = c.start(Duration::from_secs(5))?;
    out(Entry::new(Kind::Info, format!("connected to {}", created.brain)));
    if verified {
        out(Entry::new(
            Kind::Info,
            "brain verified: it proved it is the brain this launch started",
        ));
    } else {
        out(Entry::new(Kind::Info, format!("{NOT_VERIFIED} at {}", a.brain)));
    }
    out(Entry::new(
        Kind::Info,
        disclosure::line(&created, &disclosure::env_base_url),
    ));
    // Stop pressed while connecting: nothing is captured.
    if stop.load(Ordering::SeqCst) {
        out(Entry::new(Kind::Info, STOPPED));
        return Ok(());
    }
    let mut recipients = disclosure::recipients(&created, &disclosure::env_base_url);
    recipients.extend(disclosure::brain_recipient(&a.brain));
    let all_here = recipients.is_empty();
    if let Some(gate) = &mut hooks.consent {
        gate.check(&recipients, &mut |line| out(Entry::new(Kind::Info, line)))?;
    }
    if stop.load(Ordering::SeqCst) {
        out(Entry::new(Kind::Info, STOPPED));
        return Ok(());
    }
    // Typed: the screen goes with the request. Spoken: once the brain has
    // heard a request in it, so talk not meant for Freefall never shares the
    // screen with anyone. A brain that keeps everything on this computer may
    // look earlier: whether "what does Dana want?" was meant for Freefall
    // hangs on what is on the screen.
    c.allow_early_screen(all_here);
    let mut seen = Seen::default();
    if speech.is_none() {
        let sent = c.capture_once()?;
        seen.emit(&c, out);
        if !sent {
            out(Entry::new(Kind::Problem, "the first capture sent no frame"));
        }
    }
    let spoken = speech.is_some();
    let mut live = None;
    match (speech, &a.text) {
        (Some(Speech::Whole(pcm, over_voice)), _) => {
            for chunk in pcm.chunks(9_600) {
                c.send_audio(chunk)?;
            }
            c.end_audio_over(over_voice)?;
            out(Entry::new(
                Kind::Info,
                format!("speech sent: {:.1} s", pcm.len() as f64 / 48_000.0),
            ));
        }
        (Some(Speech::Live(rx)), _) => {
            c.look_ahead();
            live = Some(rx);
        }
        (None, Some(text)) => {
            c.send_text(text)?;
            out(Entry::new(Kind::Info, format!("task sent: {text}")));
        }
        (None, None) => unreachable!("checked above"),
    }
    let budget = Duration::from_secs(a.seconds);
    let outcome = wait_for_task(&mut c, budget, &mut seen, &extras, spoken, live, out);
    let released = c.release_input();
    seen.emit(&c, out);
    if c.stopped() {
        out(Entry::new(Kind::Info, STOPPED));
    }
    if !released.is_empty() {
        out(Entry::new(Kind::Info, format!("released: {}", released.join(", "))));
    }
    for hint in c.refusal_hints() {
        out(Entry::new(Kind::Problem, hint));
    }
    outcome
}

/// How much of the session's results, replies, notes and states the window
/// has shown.
#[derive(Default)]
struct Seen {
    results: usize,
    said: usize,
    log: usize,
    labels: usize,
}

impl Seen {
    fn emit<T: Transport>(&mut self, c: &Client<T>, out: &mut dyn FnMut(Entry)) {
        for r in &c.results[self.results.min(c.results.len())..] {
            let text = match (&r.error, r.ok) {
                (None, true) => format!("{} ok", r.cmd_id),
                (None, false) => format!("{} failed", r.cmd_id),
                (Some(e), true) => format!("{} ok: {e}", r.cmd_id),
                (Some(e), false) => format!("{} failed: {e}", r.cmd_id),
            };
            out(Entry::new(if r.ok { Kind::Result } else { Kind::Problem }, text));
        }
        self.results = c.results.len();
        for s in &c.said[self.said.min(c.said.len())..] {
            out(Entry::new(Kind::Say, s.clone()));
        }
        self.said = c.said.len();
        let new_log = c.log[self.log.min(c.log.len())..].iter().cloned();
        for line in log_lines("note", new_log) {
            let kind = if line.contains("brain error") || line.contains("no frame") {
                Kind::Problem
            } else {
                Kind::Info
            };
            out(Entry::new(kind, line));
        }
        self.log = c.log.len();
        for l in &c.labels[self.labels.min(c.labels.len())..] {
            out(Entry::new(Kind::Status, l.clone()));
        }
        self.labels = c.labels.len();
    }
}

/// Frames while a task runs: 10 a second, a live view. After each action the
/// brain plans its next step on the frames that show what it did, so frames
/// further apart cost every step the time between them.
pub const FRAME_EVERY: Duration = Duration::from_millis(100);

/// While clicks come in a burst: one a second. No click runs while a frame is
/// taken.
pub const BURST_FRAME_EVERY: Duration = Duration::from_secs(1);

/// How long a task's end waits for what was said during it, with a brain that
/// does not say when it has heard it (`speech.done`).
pub const SPEECH_LINGER: Duration = Duration::from_millis(1500);
/// And with one that does: longer than it may take to transcribe a long
/// sentence and to ask whether it was meant for Freefall.
pub const SPEECH_WAIT: Duration = Duration::from_secs(15);

/// The utterances sent to the brain that it has not dealt with yet: leaving
/// before that would lose what the user said.
#[derive(Default)]
struct Owed {
    utterances: usize,
    /// This brain sends `speech.done`.
    counts: bool,
    last: Duration,
}

impl Owed {
    fn sent(&mut self, now: Duration) {
        self.utterances += 1;
        self.last = now;
    }

    fn dealt_with(&mut self) {
        self.counts = true;
        self.utterances = self.utterances.saturating_sub(1);
    }

    fn any(&self, now: Duration) -> bool {
        let most = if self.counts { SPEECH_WAIT } else { SPEECH_LINGER };
        self.utterances > 0 && now.saturating_sub(self.last) < most
    }
}

/// Answer the brain until the task ends, showing each step as it comes.
/// As the runner's: Ok when done or stopped by the user, an error when the
/// brain stopped it or time ran out.
///
/// `live`: the request is still being said. Its audio goes out as it comes,
/// and the brain is read meanwhile, so a short command runs in the pause
/// after it; the task then ends when the utterance has too.
fn wait_for_task<T: Transport>(
    c: &mut Client<T>,
    budget: Duration,
    seen: &mut Seen,
    extras: &Extras<'_>,
    spoken: bool,
    mut live: Option<Receiver<Live>>,
    out: &mut dyn FnMut(Entry),
) -> Result<(), String> {
    let start = Instant::now();
    let mut last_frame = Duration::ZERO;
    // A spoken request: nothing runs until the brain has heard it.
    let mut started = !spoken;
    // Tasks the brain runs for this connection, and how it ends once they are
    // over, held while something the user said may still start another.
    let mut active: Vec<serde_json::Value> = Vec::new();
    let mut owed = Owed::default();
    let mut ending: Option<Result<(), String>> = None;
    let mut over = false;
    // The live utterance: bytes sent and when its last piece came. Then the
    // ones that began after it.
    let (mut bytes, mut piece) = (0usize, Instant::now());
    let mut next: std::collections::VecDeque<Receiver<Live>> = Default::default();
    let inbox = extras.inbox;
    loop {
        while let Some(m) = inbox.and_then(|i| i.try_recv().ok()) {
            match m {
                Inbox::Confirm { id, approved } => c.answer_confirm(&id, approved)?,
                Inbox::Speech(pcm, over_voice) => {
                    for chunk in pcm.chunks(9_600) {
                        c.send_audio(chunk)?;
                    }
                    c.end_audio_over(over_voice)?;
                    owed.sent(start.elapsed());
                }
                Inbox::Live(_, rx) => next.push_back(rx),
            }
        }
        if live.is_none()
            && let Some(rx) = next.pop_front()
        {
            (live, bytes, piece) = (Some(rx), 0, Instant::now());
        }
        while let Some(rx) = &live {
            let news = match rx.try_recv() {
                Ok(m) => m,
                Err(TryRecvError::Empty) if piece.elapsed() < LIVE_GAP => break,
                Err(_) => Live::Drop,
            };
            piece = Instant::now();
            match news {
                Live::Audio(pcm, _) => {
                    bytes += pcm.len();
                    for chunk in pcm.chunks(9_600) {
                        c.send_audio(chunk)?;
                    }
                }
                Live::End(over_voice) => {
                    live = None;
                    c.end_audio_over(over_voice)?;
                    owed.sent(start.elapsed());
                    if !started {
                        let said = format!("speech sent: {:.1} s", bytes as f64 / 48_000.0);
                        out(Entry::new(Kind::Info, said));
                    }
                }
                Live::Drop => {
                    live = None;
                    if !started && owed.utterances == 0 && next.is_empty() {
                        out(Entry::new(Kind::Info, "not speech: nothing sent for transcription"));
                        return Ok(());
                    }
                }
            }
        }
        let remaining = budget.saturating_sub(start.elapsed());
        if remaining.is_zero() {
            break;
        }
        c.poll_user()?;
        if c.stopped() {
            return Ok(());
        }
        let most = if live.is_some() { 10 } else { 100 };
        let event = c.pump(remaining.min(Duration::from_millis(most)))?;
        if let Some(BrainEvent::Commands(cmds)) = &event {
            for cmd in &cmds.cmds {
                out(Entry::new(Kind::Command, format!("{}  {}", cmd.cmd_id, cmd.line)));
            }
        }
        seen.emit(c, out);
        if c.stopped() {
            return Ok(());
        }
        match event {
            Some(BrainEvent::Error(e)) if !started && SPEECH_ENDED.contains(&e.code.as_str()) => {
                let called = if e.code == CALLED { CALLED_ENTRY } else { "" };
                out(Entry::new(Kind::Info, format!("{called}{}", e.message)));
                ending = Some(Ok(()));
            }
            Some(BrainEvent::SpeechDone(_)) => owed.dealt_with(),
            Some(BrainEvent::SpeechPause(p)) => {
                if let Some(patience) = &extras.patience {
                    patience.store(p.wait_ms.min(10_000) as usize, Ordering::SeqCst);
                }
            }
            Some(BrainEvent::TaskUpdated(t)) => match t.state.as_str() {
                "done" => {
                    active.retain(|id| *id != t.task_id);
                    if active.is_empty() {
                        ending = Some(Ok(()));
                    }
                }
                "stopped" => {
                    active.clear();
                    ending = Some(Err(TASK_STOPPED.into()));
                }
                _ if !t.title.is_empty() => {
                    let new = !active.contains(&t.task_id);
                    if new {
                        active.push(t.task_id.clone());
                    }
                    let again = new && ending.take().is_some();
                    if !started || again {
                        started = true;
                        out(Entry::new(Kind::Info, format!("heard: {}", t.title)));
                        // Heard: now the screen, at once.
                        if !c.capture_once()? {
                            out(Entry::new(Kind::Problem, "the first capture sent no frame"));
                        }
                        last_frame = start.elapsed();
                    }
                }
                _ => {}
            },
            Some(BrainEvent::Error(e)) if REFUSED_REQUEST.contains(&e.code.as_str()) => return Err(e.message),
            _ => {}
        }
        let now = start.elapsed();
        if active.is_empty()
            && let Some(end) = &ending
        {
            if live.is_none() && next.is_empty() && !owed.any(now) {
                return end.clone();
            }
            if started && !over {
                over = true;
                out(Entry::new(Kind::Info, OVER)); // only what they say is waited for
            }
        } else {
            over = false;
        }
        if now >= budget {
            break;
        }
        let every = if c.bursting() { BURST_FRAME_EVERY } else { FRAME_EVERY };
        if started && !over && now.saturating_sub(last_frame) >= every {
            c.capture_once()?;
            last_frame = start.elapsed();
        }
    }
    Err(TASK_TIMEOUT.into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use freefall_client_core::consent::Gate;
    use freefall_client_core::fakes;
    use freefall_client_core::protocol::{Mode, encode, ev};
    use freefall_client_core::runner::FAKE_TARGET;
    use freefall_client_core::transport::{Incoming, MemTransport, mem_pair};
    use serde_json::{Value, json};

    fn args(mode: Mode) -> Args {
        Args {
            brain: "ws://127.0.0.1:1/v1/session".into(),
            text: Some("say hello".into()),
            mode,
            private: None,
            fake: false,
            seconds: 20,
            yes: false,
            mouse_speed: Default::default(),
        }
    }

    /// Kinds of every text message the client sent, until it goes quiet.
    fn drain_kinds(brain: &mut MemTransport, wait: Duration) -> (Vec<String>, usize) {
        let mut kinds = Vec::new();
        let mut frames = 0;
        loop {
            match brain.recv(wait) {
                Ok(Some(Incoming::Text(t))) => {
                    let v: Value = serde_json::from_str(&t).unwrap();
                    kinds.push(v["type"].as_str().unwrap_or_default().to_string());
                }
                Ok(Some(Incoming::Binary(_))) => frames += 1,
                _ => return (kinds, frames),
            }
        }
    }

    /// A brain that answers the task with a state, one command and a reply,
    /// then ends it (`end`) or waits for the client's nack.
    fn scripted_brain(mut brain: MemTransport, end: bool) -> std::thread::JoinHandle<Vec<String>> {
        std::thread::spawn(move || {
            let mut kinds = Vec::new();
            let mut seq = 0;
            let mut send = |brain: &mut MemTransport, kind: &str, data: Value| {
                seq += 1;
                brain.send_text(encode(kind, Some("s_1"), 0.0, seq, &data)).unwrap();
            };
            while let Ok(Some(msg)) = brain.recv(Duration::from_secs(5)) {
                let Incoming::Text(t) = msg else { continue };
                let v: Value = serde_json::from_str(&t).unwrap();
                let kind = v["type"].as_str().unwrap_or_default().to_string();
                kinds.push(kind.clone());
                if kind == ev::SESSION_CREATE {
                    send(
                        &mut brain,
                        ev::SESSION_CREATED,
                        json!({"session": "s_1", "brain": "test"}),
                    );
                } else if kind == ev::INPUT_TEXT_APPEND {
                    send(&mut brain, ev::LABEL_UPDATED, json!({"label": "Thinking"}));
                    let cmds = json!({"cmds": [{"cmd_id": "c_1", "line": "click 10 10"}]});
                    send(&mut brain, ev::COMMANDS, cmds);
                    send(&mut brain, ev::SAY, json!({"text": "Hello there"}));
                    if end {
                        let task = json!({"task_id": 1, "state": "done", "title": "t"});
                        send(&mut brain, ev::TASK_UPDATED, task);
                    }
                } else if kind == ev::INPUT_NACK && !end {
                    break;
                }
            }
            kinds
        })
    }

    #[test]
    fn a_burst_of_clicks_is_not_cut_up_by_frames_and_ends_with_one() {
        // Each frame costs a burst about 150 ms and the live capture it opens
        // holds the clicks after it, so a short burst runs through.
        let (t, mut brain) = mem_pair();
        let brain = std::thread::spawn(move || {
            let mut seq = 0;
            let mut send = |brain: &mut MemTransport, kind: &str, data: Value| {
                seq += 1;
                brain.send_text(encode(kind, Some("s_1"), 0.0, seq, &data)).unwrap();
            };
            let click = |n: usize| {
                let line = format!("click {} 10", 10 + n % 200);
                json!({"cmds": [{"cmd_id": format!("c_{n}"), "line": line, "frame_seq": 1, "mode": "drive"}]})
            };
            let (mut clicks, mut in_burst, mut after) = (0, 0, 0);
            let mut began = Instant::now();
            let mut ended = None;
            while let Ok(Some(msg)) = brain.recv(Duration::from_secs(5)) {
                let t = match msg {
                    Incoming::Binary(b) => {
                        if b[0] != 2 && clicks > 0 {
                            *(if ended.is_some() { &mut after } else { &mut in_burst }) += 1;
                        }
                        if after == 1 {
                            send(
                                &mut brain,
                                ev::TASK_UPDATED,
                                json!({"task_id": 1, "state": "done", "title": "t"}),
                            );
                        }
                        continue;
                    }
                    Incoming::Text(t) => t,
                    _ => break,
                };
                let v: Value = serde_json::from_str(&t).unwrap();
                match v["type"].as_str().unwrap_or_default() {
                    ev::SESSION_CREATE => {
                        send(
                            &mut brain,
                            ev::SESSION_CREATED,
                            json!({"session": "s_1", "brain": "test"}),
                        );
                    }
                    ev::INPUT_TEXT_APPEND => {
                        began = Instant::now();
                        send(&mut brain, ev::COMMANDS, click(0));
                    }
                    ev::COMMAND_RESULTS => {
                        assert_eq!(v["data"]["results"][0]["ok"], json!(true), "{v}");
                        clicks += 1;
                        if began.elapsed() < Duration::from_millis(700) {
                            std::thread::sleep(Duration::from_millis(5));
                            send(&mut brain, ev::COMMANDS, click(clicks));
                        } else {
                            ended = Some(Instant::now());
                        }
                    }
                    _ => {}
                }
            }
            (clicks, in_burst, after)
        });
        let mut a = args(Mode::Drive);
        a.seconds = 5;
        let stop = Arc::new(AtomicBool::new(false));
        let (backends, h) = fakes::backends(None);
        run_on(t, "test", &a, backends, RunHooks::fake(), stop, &mut |_| ()).unwrap();
        let (clicks, in_burst, after) = brain.join().unwrap();
        assert!(clicks > 20, "{clicks}");
        assert_eq!(in_burst, 0, "no frame while {clicks} clicks ran");
        assert!(after >= 1, "the screen is sent as soon as they stop");
        drop(h);
    }

    /// A brain that hears speech: `addressed` starts a task that clicks
    /// and asks to confirm, else it answers `not_addressed`.
    fn hearing_brain(mut brain: MemTransport, addressed: bool) -> std::thread::JoinHandle<Heard> {
        std::thread::spawn(move || {
            let mut kinds = Vec::new();
            let mut audio = 0;
            let mut created = Value::Null;
            let mut seq = 0;
            let mut send = |brain: &mut MemTransport, kind: &str, data: Value| {
                seq += 1;
                brain.send_text(encode(kind, Some("s_1"), 0.0, seq, &data)).unwrap();
            };
            while let Ok(Some(msg)) = brain.recv(Duration::from_secs(5)) {
                let t = match msg {
                    Incoming::Binary(b) => {
                        if b[0] == 2 {
                            audio += b.len() - 13;
                        }
                        continue;
                    }
                    Incoming::Text(t) => t,
                    _ => break,
                };
                let v: Value = serde_json::from_str(&t).unwrap();
                let kind = v["type"].as_str().unwrap_or_default().to_string();
                kinds.push(kind.clone());
                if kind == ev::SESSION_CREATE {
                    created = v["data"].clone();
                    send(
                        &mut brain,
                        ev::SESSION_CREATED,
                        json!({"session": "s_1", "brain": "test"}),
                    );
                } else if kind == ev::INPUT_AUDIO_END && !addressed {
                    send(
                        &mut brain,
                        ev::ERROR,
                        json!({"code": "not_addressed", "message": "Not for Freefall: hi"}),
                    );
                } else if kind == ev::INPUT_AUDIO_END {
                    let task = json!({"task_id": 1, "state": "running", "title": "open notepad"});
                    send(&mut brain, ev::TASK_UPDATED, task);
                    let cmds = json!({"cmds": [{"cmd_id": "c_1", "line": "click 10 10", "frame_seq": 1}]});
                    send(&mut brain, ev::COMMANDS, cmds);
                    let ask = json!({"confirm_id": "k_1", "summary": "Press Send", "countdown_s": 3.0});
                    send(&mut brain, ev::CONFIRM_REQUEST, ask);
                } else if kind == ev::CONFIRM_REPLY {
                    let task = json!({"task_id": 1, "state": "done", "title": "open notepad"});
                    send(&mut brain, ev::TASK_UPDATED, task);
                }
            }
            (kinds, audio, created)
        })
    }

    /// What the brain got: message kinds, audio bytes, the session.create.
    type Heard = (Vec<String>, usize, Value);

    fn spoken(addressed: bool) -> (Vec<Entry>, Vec<freefall_client_core::show::Shown>, Heard) {
        spoken_as(addressed, Speech::Whole(vec![0u8; 48_000], false))
    }

    fn spoken_as(addressed: bool, speech: Speech) -> (Vec<Entry>, Vec<freefall_client_core::show::Shown>, Heard) {
        let (t, brain) = mem_pair();
        let brain = hearing_brain(brain, addressed);
        let shown = Arc::new(std::sync::Mutex::new(Vec::new()));
        let seen = shown.clone();
        let (tx, rx) = std::sync::mpsc::channel();
        let answer = tx.clone();
        let observer: Observer = Box::new(move |s| {
            if let freefall_client_core::show::Shown::Confirm { id, .. } = &s {
                answer
                    .send(Inbox::Confirm {
                        id: id.clone(),
                        approved: false,
                    })
                    .unwrap();
            }
            seen.lock().unwrap().push(s);
        });
        let extras = Extras {
            observer: Some(observer),
            speech: Some(speech),
            inbox: Some(&rx),
            patience: None,
        };
        let mut a = args(Mode::DryRun);
        a.text = None;
        let mut entries = Vec::new();
        let stop = Arc::new(AtomicBool::new(false));
        run_on_with(
            t,
            "freefall-windows/0.3",
            &a,
            fakes::backends(None).0,
            RunHooks::fake(),
            stop,
            extras,
            &mut |e| entries.push(e),
        )
        .unwrap();
        drop(tx);
        let got = brain.join().unwrap();
        let shown = shown.lock().unwrap().clone();
        (entries, shown, got)
    }

    #[test]
    fn live_speech_streams_while_said_and_a_blip_sends_no_end() {
        let (tx, rx) = std::sync::mpsc::channel();
        for _ in 0..4 {
            tx.send(Live::Audio(vec![0u8; 12_000], true)).unwrap();
        }
        tx.send(Live::End(false)).unwrap();
        let (entries, _, (kinds, audio, _)) = spoken_as(true, Speech::Live(rx));
        assert_eq!(audio, 48_000, "every chunk, as it came");
        assert!(kinds.contains(&ev::INPUT_AUDIO_END.to_string()));
        assert!(entries.iter().any(|e| e.text == "heard: open notepad"), "{entries:?}");
        let (tx, rx) = std::sync::mpsc::channel();
        tx.send(Live::Audio(vec![0u8; 4_800], true)).unwrap();
        tx.send(Live::Drop).unwrap();
        let (entries, _, (kinds, ..)) = spoken_as(true, Speech::Live(rx));
        assert!(
            !kinds.contains(&ev::INPUT_AUDIO_END.to_string()),
            "a blip is never transcribed"
        );
        assert!(entries.iter().any(|e| e.text.starts_with("not speech")));
    }

    /// A brain that hears a whole short command in its pause: it asks for
    /// more time first, starts the task before the utterance ends, and ends
    /// it at once. Returns the kinds the client sent, in order.
    fn quick_brain(mut brain: MemTransport) -> std::thread::JoinHandle<Vec<(String, Value)>> {
        std::thread::spawn(move || {
            let mut kinds = Vec::new();
            let mut seq = 0;
            let mut began = false;
            let mut send = |brain: &mut MemTransport, kind: &str, data: Value| {
                seq += 1;
                brain.send_text(encode(kind, Some("s_1"), 0.0, seq, &data)).unwrap();
            };
            while let Ok(Some(msg)) = brain.recv(Duration::from_secs(5)) {
                let t = match msg {
                    Incoming::Binary(b) if b[0] == 2 && !began => {
                        began = true;
                        send(&mut brain, ev::SPEECH_PAUSE, json!({"wait_ms": 2500}));
                        let task = json!({"task_id": 1, "state": "active", "title": "mute it"});
                        send(&mut brain, ev::TASK_UPDATED, task);
                        send(
                            &mut brain,
                            ev::TASK_UPDATED,
                            json!({"task_id": 1, "state": "done", "title": "mute it"}),
                        );
                        continue;
                    }
                    Incoming::Binary(_) => continue,
                    Incoming::Text(t) => t,
                    _ => break,
                };
                let v: Value = serde_json::from_str(&t).unwrap();
                let kind = v["type"].as_str().unwrap_or_default().to_string();
                if kind == ev::SESSION_CREATE {
                    send(
                        &mut brain,
                        ev::SESSION_CREATED,
                        json!({"session": "s_1", "brain": "test"}),
                    );
                } else if kind == ev::INPUT_AUDIO_END {
                    send(&mut brain, ev::SPEECH_DONE, json!({}));
                }
                kinds.push((kind, v["data"].clone()));
            }
            kinds
        })
    }

    #[test]
    fn a_short_command_runs_in_its_pause_and_the_run_ends_with_the_utterance() {
        let (t, brain) = mem_pair();
        let brain = quick_brain(brain);
        let (tx, rx) = std::sync::mpsc::channel();
        let patience = Arc::new(AtomicUsize::new(0));
        let extras = Extras {
            observer: None,
            speech: Some(Speech::Live(rx)),
            inbox: None,
            patience: Some(patience.clone()),
        };
        let mut a = args(Mode::DryRun);
        a.text = None;
        tx.send(Live::Audio(vec![0u8; 9_600], true)).unwrap();
        let quiet = std::thread::spawn(move || {
            for _ in 0..30 {
                std::thread::sleep(Duration::from_millis(20));
                tx.send(Live::Audio(vec![0u8; 960], false)).unwrap();
            }
            tx.send(Live::End(true)).unwrap();
        });
        let stop = Arc::new(AtomicBool::new(false));
        let mut entries = Vec::new();
        let began = Instant::now();
        run_on_with(
            t,
            "freefall-windows/0.3",
            &a,
            fakes::backends(None).0,
            RunHooks::fake(),
            stop,
            extras,
            &mut |e| entries.push((began.elapsed(), e)),
        )
        .unwrap();
        let took = began.elapsed();
        quiet.join().unwrap();
        let heard = entries
            .iter()
            .find(|e| e.1.text == "heard: mute it")
            .expect("the task began");
        assert!(heard.0 < Duration::from_millis(400), "in the pause: {:?}", heard.0);
        assert!(
            took >= Duration::from_millis(600),
            "it stays until they are done talking: {took:?}"
        );
        assert!(
            took < Duration::from_millis(1500),
            "only quiet came after it: nothing to wait for ({took:?})"
        );
        assert_eq!(patience.load(Ordering::SeqCst), 2500);
        let kinds = brain.join().unwrap();
        let end = kinds
            .iter()
            .find(|k| k.0 == ev::INPUT_AUDIO_END)
            .expect("the utterance ended");
        assert_eq!(end.1, json!({"over_voice": true}));
        assert!(
            !entries.iter().any(|e| e.1.text.starts_with("speech sent")),
            "it runs already"
        );
    }

    /// A brain that wants to see the screen while the user still talks, then
    /// finds that it was not meant for it. Returns the frames it got.
    fn frames_for_a_curious_brain(provider: &'static str) -> usize {
        let (t, mut brain) = mem_pair();
        let seen = std::thread::spawn(move || {
            let (mut frames, mut asked, mut seq) = (0, false, 0);
            let mut send = |brain: &mut MemTransport, kind: &str, data: Value| {
                seq += 1;
                brain.send_text(encode(kind, Some("s_1"), 0.0, seq, &data)).unwrap();
            };
            while let Ok(Some(msg)) = brain.recv(Duration::from_secs(5)) {
                match msg {
                    Incoming::Binary(b) if b[0] == 2 && !asked => {
                        asked = true;
                        send(&mut brain, ev::SCREEN_WANT, json!({}));
                    }
                    Incoming::Binary(b) if b[0] == 1 => frames += 1,
                    Incoming::Text(t) => {
                        let v: Value = serde_json::from_str(&t).unwrap();
                        if v["type"] == ev::SESSION_CREATE {
                            assert!(v["data"]["capabilities"].to_string().contains("screen.early"));
                            let who = json!({"session": "s_1", "brain": "test", "provider": provider,
                                "decider": "local", "stt": "ollama:ears"});
                            send(&mut brain, ev::SESSION_CREATED, who);
                        } else if v["type"] == ev::INPUT_AUDIO_END {
                            let no = json!({"code": "not_addressed", "message": "Not for Freefall: hello mom"});
                            send(&mut brain, ev::ERROR, no);
                        }
                    }
                    Incoming::Binary(_) => {}
                    _ => break,
                }
            }
            frames
        });
        let (tx, rx) = std::sync::mpsc::channel();
        let extras = Extras {
            observer: Some(Box::new(|_| {})),
            speech: Some(Speech::Live(rx)),
            inbox: None,
            patience: None,
        };
        let mut a = args(Mode::DryRun);
        a.text = None;
        tx.send(Live::Audio(vec![0u8; 9_600], true)).unwrap();
        let quiet = std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(200));
            tx.send(Live::End(false)).unwrap();
        });
        let stop = Arc::new(AtomicBool::new(false));
        run_on_with(
            t,
            "freefall-windows/0.3",
            &a,
            fakes::backends(None).0,
            RunHooks::fake(),
            stop,
            extras,
            &mut |_| {},
        )
        .unwrap();
        quiet.join().unwrap();
        seen.join().unwrap()
    }

    #[test]
    fn the_brain_may_look_while_they_talk_only_when_all_of_it_runs_here() {
        assert_eq!(frames_for_a_curious_brain("ollama:qwen"), 1);
        assert_eq!(frames_for_a_curious_brain("anthropic:claude-opus-5-5"), 0);
    }

    /// A brain in dictation: each utterance types itself as a task. The
    /// second, said while the first is typed, starts its task only after the
    /// first is done (Session.type_dictated waits for the turn). Returns the
    /// command ids the client answered.
    fn dictating_brain(mut brain: MemTransport) -> std::thread::JoinHandle<Vec<String>> {
        std::thread::spawn(move || {
            let mut answered = Vec::new();
            let mut utterances = 0;
            let mut seq = 0;
            let mut send = |brain: &mut MemTransport, kind: &str, data: Value| {
                seq += 1;
                brain.send_text(encode(kind, Some("s_1"), 0.0, seq, &data)).unwrap();
            };
            let start = |brain: &mut MemTransport, send: &mut dyn FnMut(&mut MemTransport, &str, Value), n: u32| {
                let title = format!("sentence {n}");
                send(
                    brain,
                    ev::TASK_UPDATED,
                    json!({"task_id": n, "state": "active", "title": title}),
                );
                let cmds = json!({"cmds": [{"cmd_id": format!("c_{n}"), "line": format!("type \"{title} \"")}]});
                send(brain, ev::COMMANDS, cmds);
            };
            while let Ok(Some(msg)) = brain.recv(Duration::from_secs(5)) {
                let t = match msg {
                    Incoming::Text(t) => t,
                    Incoming::Binary(_) => continue,
                    _ => break, // the client closed
                };
                let v: Value = serde_json::from_str(&t).unwrap();
                match v["type"].as_str().unwrap_or_default() {
                    ev::SESSION_CREATE => send(
                        &mut brain,
                        ev::SESSION_CREATED,
                        json!({"session": "s_1", "brain": "test"}),
                    ),
                    ev::INPUT_AUDIO_END => {
                        utterances += 1;
                        if utterances == 1 {
                            start(&mut brain, &mut send, 1);
                        }
                    }
                    ev::COMMAND_RESULTS => {
                        let id = v["data"]["results"][0]["cmd_id"]
                            .as_str()
                            .unwrap_or_default()
                            .to_string();
                        answered.push(id.clone());
                        let n: u32 = id.trim_start_matches("c_").parse().unwrap();
                        let task = json!({"task_id": n, "state": "done", "title": format!("sentence {n}")});
                        send(&mut brain, ev::TASK_UPDATED, task);
                        if n == 1 && utterances >= 2 {
                            // Transcribing the next sentence takes a moment.
                            std::thread::sleep(Duration::from_millis(300));
                            start(&mut brain, &mut send, 2);
                        }
                    }
                    _ => {}
                }
            }
            answered
        })
    }

    #[test]
    fn a_sentence_said_while_the_last_is_typed_is_typed_too() {
        let (t, brain) = mem_pair();
        let brain = dictating_brain(brain);
        let (tx, rx) = std::sync::mpsc::channel();
        // The next sentence, said while the first one runs: it goes to this run.
        tx.send(Inbox::Speech(vec![0u8; 48_000], false)).unwrap();
        let extras = Extras {
            observer: None,
            speech: Some(Speech::Whole(vec![0u8; 48_000], false)),
            inbox: Some(&rx),
            patience: None,
        };
        let mut a = args(Mode::DryRun);
        a.text = None;
        let stop = Arc::new(AtomicBool::new(false));
        let started = Instant::now();
        run_on_with(
            t,
            "freefall-windows/0.3",
            &a,
            fakes::backends(None).0,
            RunHooks::fake(),
            stop,
            extras,
            &mut |_| {},
        )
        .unwrap();
        drop(tx);
        assert_eq!(
            brain.join().unwrap(),
            ["c_1", "c_2"],
            "the second sentence ran in the same request"
        );
        assert!(
            started.elapsed() < Duration::from_secs(4),
            "and the request ended soon after"
        );
    }

    #[test]
    fn room_talk_ends_a_spoken_request_with_nothing_started() {
        let (entries, _, (kinds, audio, created)) = spoken(false);
        assert_eq!(audio, 48_000, "the whole utterance, as audio");
        assert!(kinds.contains(&ev::INPUT_AUDIO_END.to_string()));
        assert!(!kinds.contains(&ev::INPUT_TEXT_APPEND.to_string()));
        let caps = created["capabilities"].to_string();
        assert!(caps.contains("hands_free") && caps.contains("draw"), "{caps}");
        assert!(entries.iter().any(|e| e.text == "Not for Freefall: hi"), "{entries:?}");
        assert!(
            !kinds.contains(&ev::FRAME_META.to_string()),
            "room talk never shares the screen: {kinds:?}"
        );
    }

    #[test]
    fn a_spoken_request_runs_with_the_overlay_and_its_confirmation_answered() {
        use freefall_client_core::show::{Aim, Shown};
        let (entries, shown, (kinds, ..)) = spoken(true);
        assert!(entries.iter().any(|e| e.text == "heard: open notepad"), "{entries:?}");
        let end = kinds.iter().position(|k| k == ev::INPUT_AUDIO_END).unwrap();
        let first_frame = kinds
            .iter()
            .position(|k| k == ev::FRAME_META)
            .expect("a frame once heard");
        assert!(
            first_frame > end,
            "the screen only after the request was heard: {kinds:?}"
        );
        assert!(
            shown.iter().any(|s| matches!(
                s,
                Shown::Aim {
                    what: Aim::Click { .. },
                    ..
                }
            )),
            "{shown:?}"
        );
        assert!(
            shown
                .iter()
                .any(|s| matches!(s, Shown::Confirm { id, .. } if id == "k_1"))
        );
        assert!(
            kinds.contains(&ev::CONFIRM_REPLY.to_string()),
            "Cancel went to the brain: {kinds:?}"
        );
    }

    #[test]
    fn each_command_result_and_reply_shows_as_it_comes() {
        let (t, brain) = mem_pair();
        let brain = scripted_brain(brain, true);
        let mut entries = Vec::new();
        let stop = Arc::new(AtomicBool::new(false));
        run_on(
            t,
            "freefall-windows/0.3",
            &args(Mode::DryRun),
            fakes::backends(None).0,
            RunHooks::fake(),
            stop,
            &mut |e| entries.push(e),
        )
        .unwrap();
        drop(brain);
        let kinds: Vec<Kind> = entries.iter().map(|e| e.kind).collect();
        let at = |k: Kind| {
            kinds
                .iter()
                .position(|x| *x == k)
                .unwrap_or_else(|| panic!("{k:?}: {entries:?}"))
        };
        assert!(
            entries
                .iter()
                .any(|e| e.kind == Kind::Command && e.text == "c_1  click 10 10")
        );
        assert!(entries.iter().any(|e| e.kind == Kind::Say && e.text == "Hello there"));
        assert!(entries.iter().any(|e| e.kind == Kind::Status && e.text == "Thinking"));
        assert!(entries.iter().any(|e| e.text.starts_with("c_1 ")), "{entries:?}");
        assert!(at(Kind::Command) < at(Kind::Say), "{entries:?}");
        assert!(entries.iter().any(|e| e.text.starts_with("brain not verified")));
        assert!(!entries.iter().any(|e| e.text == STOPPED));
        assert_eq!(Entry::new(Kind::Say, "hi").line(), "Freefall: hi");
    }

    #[test]
    fn stop_ends_the_task_as_esc_twice_does() {
        let (t, brain) = mem_pair();
        let brain = scripted_brain(brain, false);
        let stop = Arc::new(AtomicBool::new(false));
        let pressed = stop.clone();
        let presser = std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(400));
            pressed.store(true, Ordering::SeqCst);
        });
        let (backends, h) = fakes::backends(Some(FAKE_TARGET));
        let mut a = args(Mode::Background);
        a.private = Some("Fixture".into());
        let mut entries = Vec::new();
        let started = Instant::now();
        run_on(t, "test", &a, backends, RunHooks::fake(), stop, &mut |e| {
            entries.push(e)
        })
        .unwrap();
        presser.join().unwrap();
        assert!(
            started.elapsed() < Duration::from_secs(10),
            "it did not wait out the budget"
        );
        assert!(entries.iter().any(|e| e.text == STOPPED), "{entries:?}");
        let kinds = brain.join().unwrap();
        assert!(
            kinds.contains(&ev::INPUT_NACK.to_string()),
            "the brain was told: {kinds:?}"
        );
        drop(h);
    }

    #[test]
    fn no_yes_means_no_frame_and_no_task() {
        let (t, mut brain) = mem_pair();
        let created = json!({"session": "s_1", "brain": "test", "provider": "anthropic:claude-sonnet-5"});
        brain
            .send_text(encode(ev::SESSION_CREATED, Some("s_1"), 0.0, 1, &created))
            .unwrap();
        let dir = std::env::temp_dir().join(format!("freefall-gui-consent-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let asked = std::rc::Rc::new(std::cell::RefCell::new(Vec::new()));
        let log = asked.clone();
        let gate = Gate::new(
            Some(dir.join("client-consent.json")),
            false,
            Box::new(move |q: &str| {
                log.borrow_mut().push(q.to_string());
                Some("n".into())
            }),
        );
        let hooks = RunHooks {
            consent: Some(gate),
            ..RunHooks::fake()
        };
        let stop = Arc::new(AtomicBool::new(false));
        let err = run_on(
            t,
            "test",
            &args(Mode::DryRun),
            fakes::backends(None).0,
            hooks,
            stop,
            &mut |_| {},
        )
        .unwrap_err();
        assert_eq!(err, "no screen sent: you did not accept");
        assert!(asked.borrow()[0].contains("Anthropic"), "{:?}", asked.borrow());
        let (kinds, frames) = drain_kinds(&mut brain, Duration::from_millis(200));
        assert_eq!(frames, 0);
        assert_eq!(kinds, [ev::SESSION_CREATE]);
        assert!(!dir.exists());
    }

    #[test]
    fn stop_before_the_first_frame_sends_none() {
        let (t, mut brain) = mem_pair();
        let created = json!({"session": "s_1", "brain": "test"});
        brain
            .send_text(encode(ev::SESSION_CREATED, Some("s_1"), 0.0, 1, &created))
            .unwrap();
        let stop = Arc::new(AtomicBool::new(true));
        let mut entries = Vec::new();
        run_on(
            t,
            "test",
            &args(Mode::DryRun),
            fakes::backends(None).0,
            RunHooks::fake(),
            stop,
            &mut |e| entries.push(e),
        )
        .unwrap();
        assert!(entries.iter().any(|e| e.text == STOPPED));
        let (kinds, frames) = drain_kinds(&mut brain, Duration::from_millis(200));
        assert_eq!(
            (kinds.as_slice(), frames),
            ([ev::SESSION_CREATE.to_string()].as_slice(), 0)
        );
    }

    #[test]
    fn stop_adds_esc_twice_after_the_os_events_once() {
        let stop = Arc::new(AtomicBool::new(false));
        let mut m = with_stop(Box::new(Vec::new), stop.clone());
        assert!(m().is_empty());
        stop.store(true, Ordering::SeqCst);
        assert_eq!(m().len(), 2);
        assert!(m().is_empty(), "once per press");
        let mut arbiter = freefall_client_core::safety::InputArbiter::new();
        let decisions: Vec<_> = stop_events().iter().map(|e| arbiter.observe(*e, false)).collect();
        assert_eq!(decisions.last(), Some(&freefall_client_core::safety::Decision::KillAll));
    }
}
