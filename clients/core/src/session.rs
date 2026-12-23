//! One client session with the brain: send frames and element tables, run the
//! brain's commands through the mode gate, answer confirmations and queries.
//!
//! Defaults are the safe ones: dry-run mode (plan, post nothing), full-screen
//! capture unless the user picks Private mode, confirmations denied by a
//! client without UI, Esc twice stops everything.

use std::collections::VecDeque;
use std::time::{Duration, Instant};

use serde::Serialize;
use serde_json::{Value, json};

use crate::backend::{AxAction, Backends};
use crate::draw;
use crate::lines::{self, Line};
use crate::media::{self, MediaKind};
use crate::owner;
use crate::plan::{self, Mapping};
use crate::privacy::{self, CaptureScope, FrameGuard, TargetBinding};
use crate::protocol::*;
use crate::safety::{self, ConfirmPolicy, Decision, InputArbiter, UserEvent};
use crate::show::{self, Aim, Observer, Shown};
use crate::transport::{Incoming, Transport};

/// The most `ax.result.seen` rows (the protocol's own cap).
const MAX_SEEN: usize = 400;
/// And of places where a word stands (`ax.result.found`).
const MAX_FOUND: usize = 50;

#[derive(Debug, Clone)]
pub struct ClientConfig {
    /// `client` in session.create, e.g. "freefall-windows/0.2".
    pub client_name: String,
    pub mode: Mode,
    pub scope: CaptureScope,
    pub drive_consent: bool,
    pub confirm: ConfirmPolicy,
    /// `platform` in session.create (macos, windows, linux): the brain plans
    /// ctrl shortcuts on Windows and Linux. From the client name by default.
    pub platform: Option<String>,
    /// The token the launcher started the brain with. Set: `start` sends
    /// the owner proof and fails unless the brain proves the same token, so
    /// nothing is captured for a program that only holds the port.
    pub owner_token: Option<String>,
    /// The client has an overlay that draws every draw line: the `draw`
    /// capability is sent and draw lines are answered `via: overlay`.
    pub overlay: bool,
    /// The client listens all the time (`hands_free`): the brain starts a
    /// task only from speech said to the computer, and ignores room talk.
    pub hands_free: bool,
}

impl ClientConfig {
    pub fn new(client_name: &str) -> Self {
        ClientConfig {
            client_name: client_name.to_string(),
            mode: Mode::DryRun,
            scope: CaptureScope::FullScreen { display: 1 },
            drive_consent: false,
            confirm: ConfirmPolicy::Deny,
            platform: platform_of(client_name).map(str::to_string),
            owner_token: None,
            overlay: false,
            hands_free: false,
        }
    }
}

/// `start` with an owner token, when the brain did not prove it holds it.
pub const NOT_OURS: &str = "brain not verified: the program at the brain's address did not prove it is the brain \
     this launch started, so nothing was sent. Another program may hold the port; close Freefall and start it again";

/// The brain's close reason when it serves only the app that started it
/// (in the brain's server/__init__.py).
const OWNER_ONLY_REASON: &str = "serves only the app that started it";

/// Said instead of a bare close when another Freefall's brain holds the port.
pub const ANOTHER_FREEFALL: &str = "another Freefall is running, and its brain serves only the Freefall that started it, \
     so this run sent nothing. Close that Freefall first (on Windows, the \"Freefall brain\" window on the taskbar), \
     then start Freefall again";

fn closed(reason: Option<String>) -> String {
    match reason {
        Some(r) => format!("brain closed the session: {r}"),
        None => "brain closed the session".into(),
    }
}

/// A session refused because another Freefall started the brain gets the
/// plain words; any other error stays as it is.
fn another_freefall(error: String) -> String {
    if error.contains(OWNER_ONLY_REASON) {
        ANOTHER_FREEFALL.into()
    } else {
        error
    }
}

/// Drains the user's input since the last call (the OS monitor).
pub type UserMonitor = Box<dyn FnMut() -> Vec<UserEvent>>;

/// Frame mappings kept for commands to refer to. A command names the frame
/// it was planned on, and a model on this computer can take tens of seconds
/// to plan while frames keep coming once a second (a planned `press win`
/// came back after 16 newer frames and found its frame gone). A mapping is
/// a few numbers: keep five minutes of them, at ten frames a second.
const KEEP_FRAMES: usize = 3000;
/// Windows listed in one `client.state`.
const MAX_OPEN_WINDOWS: usize = 12;
/// Element tables (Private mode) are larger; a minute of them.
const KEEP_TABLES: usize = 64;

const POINTER_REFUSAL_HINT: &str =
    "Background pointer input refused. Check that the requested point is inside the target window and unobstructed.";
const KEYBOARD_REFUSAL_HINT: &str = "Background keyboard/text input refused. Check that the target window is still open and the intended field is selected.";

struct InputRefusal {
    cmd_id: String,
    hint: &'static str,
}

/// Only attribute refusals when the plan identifies exactly one input family.
fn refusal_hint(events: &[plan::PlannedEvent]) -> Option<&'static str> {
    let (mut pointer, mut keys) = (false, false);
    for e in events {
        match e {
            plan::PlannedEvent::MouseMove { .. }
            | plan::PlannedEvent::MouseDown { .. }
            | plan::PlannedEvent::MouseUp { .. }
            | plan::PlannedEvent::Scroll { .. } => pointer = true,
            plan::PlannedEvent::KeyDown { .. }
            | plan::PlannedEvent::KeyUp { .. }
            | plan::PlannedEvent::Unicode { .. } => keys = true,
            plan::PlannedEvent::Sleep { .. } => {}
        }
    }
    match (pointer, keys) {
        (true, false) => Some(POINTER_REFUSAL_HINT),
        (false, true) => Some(KEYBOARD_REFUSAL_HINT),
        _ => None,
    }
}

pub struct Client<T: Transport> {
    pub cfg: ClientConfig,
    t: T,
    b: Backends,
    started: Instant,
    ids: u64,
    pub session: Option<String>,
    seq: u32,
    /// `screen.want` is answered: see [`Client::allow_early_screen`].
    early_screen: bool,
    audio_seq: u32,
    frames: VecDeque<(u32, Mapping)>,
    guard: FrameGuard,
    tables: VecDeque<(String, Vec<AxElement>)>,
    last_table: Option<(Vec<AxElement>, [u32; 2])>,
    table_serial: u32,
    arbiter: InputArbiter,
    /// Commands not finished yet, the running one first.
    queue: VecDeque<WireCommand>,
    /// When the `wait` at the front of the queue is over.
    wake: Option<Instant>,
    /// The last click that went out, and how many followed it within
    /// `plan::BURST` of each other (drive mode).
    last_click: Option<Instant>,
    burst: u32,
    /// Results not sent yet.
    finished: Vec<CommandResult>,
    stopped: bool,
    /// The OS user-input monitor (low-level hooks on Windows), polled between
    /// brain messages and before every command, so takeover and Esc twice
    /// fire while a batch runs.
    monitor: Option<UserMonitor>,
    /// Local-only notes (never sent to the brain or a model).
    pub log: Vec<String>,
    pub said: Vec<String>,
    pub labels: Vec<String>,
    pub results: Vec<CommandResult>,
    /// Local Windows diagnostics, kept separate from the session log and wire results.
    refusals: Vec<InputRefusal>,
    /// Gets what the user should see as it happens (the app's overlay).
    observer: Option<Observer>,
    /// Confirmations shown to the user and not answered yet.
    pending_confirms: Vec<String>,
}

impl<T: Transport> Client<T> {
    pub fn new(cfg: ClientConfig, t: T, b: Backends) -> Self {
        let guard = FrameGuard::new(&cfg.scope);
        Client {
            cfg,
            t,
            b,
            started: Instant::now(),
            ids: 0,
            session: None,
            seq: 0,
            early_screen: false,
            audio_seq: 0,
            frames: VecDeque::new(),
            guard,
            tables: VecDeque::new(),
            last_table: None,
            table_serial: 0,
            arbiter: InputArbiter::new(),
            queue: VecDeque::new(),
            wake: None,
            last_click: None,
            burst: 0,
            finished: Vec::new(),
            stopped: false,
            monitor: None,
            log: Vec::new(),
            said: Vec::new(),
            labels: Vec::new(),
            results: Vec::new(),
            refusals: Vec::new(),
            observer: None,
            pending_confirms: Vec::new(),
        }
    }

    /// Hand what is shown (aims, drawings, labels, replies, confirmations)
    /// to `observer` as it happens.
    pub fn set_observer(&mut self, observer: Observer) {
        self.observer = Some(observer);
    }

    fn show(&mut self, s: Shown) {
        if let Some(o) = self.observer.as_mut() {
            o(s);
        }
    }

    /// The user's answer to a confirmation shown with `Shown::Confirm`. An id
    /// that is not pending (answered already, or never asked) is ignored.
    pub fn answer_confirm(&mut self, confirm_id: &str, approved: bool) -> Result<(), String> {
        let Some(i) = self.pending_confirms.iter().position(|c| c == confirm_id) else {
            return Ok(());
        };
        self.pending_confirms.remove(i);
        let approved = approved && !self.stopped;
        self.log.push(format!("confirm {approved:?} (asked)"));
        self.send(
            ev::CONFIRM_REPLY,
            &ConfirmReply {
                confirm_id: confirm_id.to_string(),
                approved,
            },
        )
    }

    /// A new task after a stop: Esc twice ends what was running, not the
    /// session (the app keeps one session across many requests).
    pub fn resume(&mut self) {
        self.stopped = false;
        self.arbiter.kill.reset();
    }

    pub fn now(&self) -> f64 {
        self.started.elapsed().as_secs_f64()
    }

    /// Clicks are coming one right after another now (the third and on). A
    /// frame taken between two of them would open the live capture again,
    /// which holds each click to a screen refresh: a caller waits a little.
    pub fn bursting(&self) -> bool {
        self.burst >= 2 && self.last_click.is_some_and(|t| t.elapsed() < plan::BURST)
    }

    pub fn stopped(&self) -> bool {
        self.stopped
    }

    fn send(&mut self, kind: &str, data: &impl Serialize) -> Result<(), String> {
        self.ids += 1;
        let text = encode(kind, self.session.as_deref(), self.now(), self.ids, data);
        self.t.send_text(text)
    }

    fn binding(&self) -> Option<TargetBinding> {
        self.cfg.scope.binding()
    }

    /// Send `session.create` and wait for `session.created`.
    pub fn start(&mut self, timeout: Duration) -> Result<SessionCreated, String> {
        let mut modes = vec![Mode::DryRun];
        if self.cfg.mode != Mode::DryRun {
            modes.push(self.cfg.mode);
        }
        let target_app = match &self.cfg.scope {
            CaptureScope::Private { name, .. } => Some(name.clone()),
            CaptureScope::FullScreen { .. } => None,
        };
        let mut capabilities = vec![CAPABILITIES[0].to_string()];
        if target_app.is_some() {
            capabilities.push(CAPABILITIES[1].to_string()); // element tables need a bound target
        }
        if target_app.is_none() && self.b.ax.can_name_points() {
            capabilities.push(NAMES_POINTS_CAPABILITY.to_string());
        }
        if target_app.is_none() && self.b.ax.can_list_front() {
            capabilities.push(LISTS_FRONT_CAPABILITY.to_string());
        }
        if target_app.is_none() && self.b.ax.can_find_words() {
            capabilities.push(FINDS_WORDS_CAPABILITY.to_string());
            if self.cfg.hands_free {
                capabilities.push(READS_TEXT_CAPABILITY.to_string()); // `allow_early_screen` decides
            }
        }
        if self.cfg.overlay {
            capabilities.push(DRAW_CAPABILITY.to_string());
        }
        if self.cfg.hands_free {
            capabilities.push(HANDS_FREE_CAPABILITY.to_string());
            capabilities.push(SPEECH_PAUSE_CAPABILITY.to_string());
            capabilities.push(SPEECH_DONE_CAPABILITY.to_string());
            if self.cfg.overlay {
                capabilities.push(SAY_LATER_CAPABILITY.to_string()); // the app rings by itself
            }
            capabilities.push(SCREEN_EARLY_CAPABILITY.to_string());
        }
        // The brain uses the first display until the frame metadata arrives.
        let mut displays = self.b.capture.displays();
        if self.cfg.platform.as_deref() == Some("windows")
            && let CaptureScope::Private { display, .. } = self.cfg.scope
            && let Some(index) = displays.iter().position(|d| d.id == display)
        {
            displays[..=index].rotate_right(1);
        }
        let mut create = SessionCreate {
            client: self.cfg.client_name.clone(),
            displays,
            modes,
            mode: self.cfg.mode,
            input_backend: if self.cfg.mode.posts_nothing() {
                "dry-run".into()
            } else {
                self.b.input.name().into()
            },
            target_app,
            capabilities,
            drive_consent: (self.cfg.mode == Mode::Drive).then_some(self.cfg.drive_consent),
            platform: self.cfg.platform.clone(),
            owner_nonce: None,
            owner_proof: None,
        };
        let mut expected = None;
        if let Some(token) = &self.cfg.owner_token {
            let nonce = owner::random_hex()?;
            create.owner_proof = Some(owner::proof(token, owner::Role::App, &nonce));
            expected = Some(owner::proof(token, owner::Role::Brain, &nonce));
            create.owner_nonce = Some(nonce);
        }
        self.send(ev::SESSION_CREATE, &create)?;
        let deadline = Instant::now() + timeout;
        let Some(expected) = expected else {
            while Instant::now() < deadline {
                let event = self.pump(deadline - Instant::now()).map_err(another_freefall)?;
                if let Some(BrainEvent::SessionCreated(c)) = event {
                    return Ok(c);
                }
            }
            return Err("no session.created from the brain".into());
        };
        // Until the brain proves the token, nothing it sends is acted on:
        // only session.created is read and every other event is dropped (no
        // command runs, no element table or confirmation reply goes out), as
        // in the Mac app. A brain started with a token closes a session that
        // does not prove it; one that does not answer is no more ours.
        while Instant::now() < deadline {
            let text = match self.t.recv(deadline - Instant::now()) {
                Ok(None) | Ok(Some(Incoming::Binary(_))) => continue,
                Ok(Some(Incoming::Text(t))) => t,
                Ok(Some(Incoming::Closed)) => {
                    let why = closed(self.t.close_reason());
                    return Err(another_freefall(format!("{NOT_OURS} ({why})")));
                }
                Err(e) => return Err(format!("{NOT_OURS} ({e})")),
            };
            let Ok(BrainEvent::SessionCreated(c)) = BrainEvent::parse(&text) else {
                continue;
            };
            if !c.owner_proof.as_deref().is_some_and(|p| owner::matches(p, &expected)) {
                return Err(NOT_OURS.into());
            }
            self.handle(&BrainEvent::SessionCreated(c.clone()))?;
            return Ok(c);
        }
        Err(format!("{NOT_OURS} (no session.created from the brain)"))
    }

    pub fn send_text(&mut self, text: &str) -> Result<(), String> {
        self.send(ev::INPUT_TEXT_APPEND, &json!({ "text": text }))
    }

    /// One chunk of the user's speech: PCM16 little-endian, 24 kHz mono.
    pub fn send_audio(&mut self, pcm: &[u8]) -> Result<(), String> {
        self.audio_seq = self.audio_seq.wrapping_add(1);
        let bytes = media::encode(MediaKind::AudioIn, self.now(), self.audio_seq, pcm);
        self.t.send_binary(bytes)
    }

    /// The utterance ended: the brain transcribes what came since the last
    /// end and handles it as speech.
    pub fn end_audio(&mut self) -> Result<(), String> {
        self.end_audio_over(false)
    }

    /// [`Client::end_audio`]; `voice`: the app read a reply aloud meanwhile.
    pub fn end_audio_over(&mut self, voice: bool) -> Result<(), String> {
        let end = InputAudioEnd {
            over_voice: voice.then_some(true),
            pointer: None,
        };
        self.send(ev::INPUT_AUDIO_END, &end)
    }

    /// Capture and send one frame if the scope allows it, then the target's
    /// element table (Private mode). Returns whether a frame was sent.
    pub fn capture_once(&mut self) -> Result<bool, String> {
        if self.stopped || self.guard.tripped().is_some() {
            return Ok(false);
        }
        // Live layout first (#748): bounds, windows and input must agree
        // with the OS right now, not with startup coordinates.
        self.b.capture.refresh();
        let display = self.cfg.scope.display();
        let bounds = self.b.capture.display_bounds(display).ok_or("unknown display")?;
        let windows = self.b.capture.windows();
        let plan = match privacy::plan_capture(&self.cfg.scope, bounds, &windows) {
            Ok(p) => p,
            Err(why) => {
                self.log.push(format!("no frame: {why:?}"));
                return Ok(false);
            }
        };
        // Commands run in this same loop, so every input acknowledged so far
        // was posted before this instant and none during the grab.
        let captured = self.now();
        let frame = self.b.capture.grab(display, &plan)?;
        if !self.guard.allow(frame.owner, self.b.probe.as_ref()) {
            self.log
                .push(format!("capture stopped: {}", self.guard.tripped().unwrap_or("guard")));
            return Ok(false);
        }
        self.seq += 1;
        let seq = self.seq;
        let size = [frame.width, frame.height];
        self.t
            .send_binary(media::encode(MediaKind::ScreenFrame, self.now(), seq, &frame.jpeg))?;
        let private = plan.keep.is_some();
        let meta = FrameMeta {
            seq,
            width: frame.width,
            height: frame.height,
            display,
            scale: frame.width as f64 / plan.region[2],
            changed_rect: None,
            region: private.then_some(plan.region),
            windows: plan.windows,
            captured: Some(captured),
        };
        self.send(ev::FRAME_META, &meta)?;
        self.frames.push_back((
            seq,
            Mapping {
                region: plan.region,
                frame: size,
            },
        ));
        while self.frames.len() > KEEP_FRAMES {
            self.frames.pop_front();
        }
        if let Some(target) = self.binding() {
            self.send_table(target, seq, plan.region, size)?;
        }
        self.send_front()?;
        Ok(true)
    }

    fn send_table(&mut self, target: TargetBinding, seq: u32, region: [f64; 4], size: [u32; 2]) -> Result<(), String> {
        let tree = self.b.ax.tree(target, region, size)?;
        let (elements, truncated) = privacy::element_table(&tree, target, size);
        if self.last_table.as_ref() == Some(&(elements.clone(), size))
            && let Some((table, _)) = self.tables.back()
        {
            let table = table.clone();
            return self.send(
                ev::AX_ELEMENTS,
                &AxElements {
                    table,
                    frame_seq: seq,
                    frame: size,
                    elements: None,
                    truncated: None,
                    unchanged: Some(true),
                },
            );
        }
        self.table_serial += 1;
        let table = format!("t{}", self.table_serial);
        self.tables.push_back((table.clone(), elements.clone()));
        while self.tables.len() > KEEP_TABLES {
            self.tables.pop_front();
        }
        self.last_table = Some((elements.clone(), size));
        self.send(
            ev::AX_ELEMENTS,
            &AxElements {
                table,
                frame_seq: seq,
                frame: size,
                elements: Some(elements),
                truncated: truncated.then_some(true),
                unchanged: None,
            },
        )
    }

    /// Receive and handle at most one message, and carry on after a `wait`
    /// that is over. Returns early when a `wait` ends before `timeout`.
    pub fn pump(&mut self, timeout: Duration) -> Result<Option<BrainEvent>, String> {
        let left = |t: Instant| t.saturating_duration_since(Instant::now());
        let timeout = self.wake.map_or(timeout, |t| timeout.min(left(t)));
        let text = match self.t.recv(timeout)? {
            // Only when nothing has arrived: a stop already sent comes first.
            None => return self.run_queue().map(|_| None),
            Some(Incoming::Binary(_)) => return Ok(None), // agent voice: not in this skeleton
            Some(Incoming::Closed) => return Err(closed(self.t.close_reason())),
            Some(Incoming::Text(t)) => t,
        };
        let event = BrainEvent::parse(&text)?;
        self.handle(&event)?;
        Ok(Some(event))
    }

    fn handle(&mut self, event: &BrainEvent) -> Result<(), String> {
        match event {
            BrainEvent::SessionCreated(c) => self.session = Some(c.session.clone()),
            BrainEvent::Label(l) => {
                self.show(Shown::Label {
                    label: l.label.clone(),
                    detail: l.detail.clone(),
                });
                if matches!(l.label.as_str(), "Paused" | "Listening") {
                    // The task ended. As on macOS, what is left never runs and
                    // nothing stays held; the brain forgets its holds here too.
                    self.queue.clear();
                    self.wake = None;
                    self.release_input();
                }
                self.labels.push(l.label.clone());
            }
            BrainEvent::Say(s) => {
                self.said.push(s.text.clone());
                self.show(Shown::Say(s.text.clone()));
            }
            BrainEvent::Error(e) => self.log.push(format!("brain error {}: {}", e.code, e.message)),
            BrainEvent::Commands(c) => {
                self.queue.extend(c.cmds.iter().cloned());
                self.run_queue()?;
            }
            BrainEvent::ConfirmRequest(r) if self.cfg.confirm == ConfirmPolicy::Ask && !self.stopped => {
                self.pending_confirms.push(r.confirm_id.clone());
                self.show(Shown::Confirm {
                    id: r.confirm_id.clone(),
                    summary: r.summary.clone(),
                    countdown_s: r.countdown_s,
                });
            }
            BrainEvent::ConfirmRequest(r) => {
                let approved = self.cfg.confirm == ConfirmPolicy::Approve && !self.stopped;
                self.log.push(format!("confirm {:?}: {}", approved, r.summary));
                self.send(
                    ev::CONFIRM_REPLY,
                    &ConfirmReply {
                        confirm_id: r.confirm_id.clone(),
                        approved,
                    },
                )?;
            }
            BrainEvent::AxQuery(q) if q.seen == Some(true) => {
                let seen = self.seen();
                self.send(
                    ev::AX_RESULT,
                    &AxResult {
                        query_id: q.query_id.clone(),
                        app: None,
                        elements: Vec::new(),
                        frame: None,
                        under: None,
                        seen,
                        found: None,
                        text: None,
                    },
                )?;
            }
            BrainEvent::AxQuery(q) if q.find.is_some() => {
                let found = self.find(q.find.as_deref().unwrap_or_default());
                self.send(
                    ev::AX_RESULT,
                    &AxResult {
                        query_id: q.query_id.clone(),
                        app: None,
                        elements: Vec::new(),
                        frame: None,
                        under: None,
                        seen: None,
                        found,
                        text: None,
                    },
                )?;
            }
            BrainEvent::AxQuery(q) if q.text == Some(true) => {
                let shared = matches!(self.cfg.scope, CaptureScope::FullScreen { .. }) && self.early_screen;
                let text = if shared { self.b.ax.text() } else { None };
                self.send(
                    ev::AX_RESULT,
                    &AxResult {
                        query_id: q.query_id.clone(),
                        app: None,
                        elements: Vec::new(),
                        frame: None,
                        under: None,
                        seen: None,
                        found: None,
                        text: text.filter(|t| t.chars().count() <= MAX_TEXT),
                    },
                )?;
            }
            BrainEvent::AxQuery(q) if q.at.is_some() || q.focus == Some(true) => {
                let under = self.under(q.at, q.name.as_deref());
                self.send(
                    ev::AX_RESULT,
                    &AxResult {
                        query_id: q.query_id.clone(),
                        app: None,
                        elements: Vec::new(),
                        frame: None,
                        under,
                        seen: None,
                        found: None,
                        text: None,
                    },
                )?;
            }
            BrainEvent::AxQuery(q) => {
                // Only the bound target's elements; without one, nothing (no other app is read).
                let (elements, frame) = match (self.binding(), self.frames.back().map(|(_, m)| *m)) {
                    (Some(target), Some(m)) => {
                        let tree = self.b.ax.tree(target, m.region, m.frame)?;
                        (privacy::element_table(&tree, target, m.frame).0, Some(m.frame))
                    }
                    _ => (Vec::new(), None),
                };
                let app = match &self.cfg.scope {
                    CaptureScope::Private { name, .. } => Some(name.clone()),
                    CaptureScope::FullScreen { .. } => None,
                };
                self.send(
                    ev::AX_RESULT,
                    &AxResult {
                        query_id: q.query_id.clone(),
                        app,
                        elements,
                        frame,
                        under: None,
                        seen: None,
                        found: None,
                        text: None,
                    },
                )?;
            }
            BrainEvent::TaskUpdated(t) => self.show(Shown::Task {
                state: t.state.clone(),
                title: t.title.clone(),
            }),
            // Someone is still talking, and the brain wants to know what it
            // is about. Only when nothing it uses leaves this computer.
            BrainEvent::ScreenWant(_) => {
                if self.cfg.hands_free && self.early_screen {
                    self.capture_once()?;
                }
            }
            BrainEvent::SayLater(l) => self.show(Shown::Later {
                id: l.id.clone(),
                text: l.text.clone(),
                after: Duration::from_millis(l.after_ms.unwrap_or(0)),
            }),
            // The app's microphone waits (see the window's task loop).
            BrainEvent::SpeechPause(_) | BrainEvent::SpeechDone(_) | BrainEvent::Other(_) => {}
        }
        Ok(())
    }

    /// What is at a point of the newest frame, or what has keyboard focus.
    /// Only while the whole screen is shared: the brain sees it anyway.
    fn under(&mut self, at: Option<[f64; 2]>, words: Option<&str>) -> Option<AxUnder> {
        if !matches!(self.cfg.scope, CaptureScope::FullScreen { .. }) {
            return None;
        }
        let map = self.frames.back().map(|(_, m)| *m);
        let point = match at {
            Some([x, y]) => Some(map?.to_global(x as i64, y as i64).ok()?),
            None => None,
        };
        let short = |s: String| s.chars().take(200).collect::<String>();
        self.b.ax.at(point, words).map(|u| AxUnder {
            at: u.center.and_then(|c| map?.to_frame(c)),
            role: u.role,
            name: short(u.name),
            window: short(u.window),
            app: short(u.app),
        })
    }

    /// Whether a `screen.want` is answered: everything the brain uses runs on
    /// this computer, so words not meant for Freefall take no picture of the
    /// screen anywhere.
    pub fn allow_early_screen(&mut self, allowed: bool) {
        self.early_screen = allowed;
    }

    /// Someone is talking: read the front window's list once, for nothing.
    /// A browser names what is on its page only from a second after it was
    /// first asked, and by then the request is there. Nothing is sent.
    pub fn look_ahead(&mut self) {
        if matches!(self.cfg.scope, CaptureScope::FullScreen { .. }) && self.b.ax.can_list_front() {
            let _ = self.b.ax.seen();
        }
    }

    /// What can be pressed or typed in, in the front window, where the newest
    /// frame shows it. Only while the whole screen is shared, as `under`.
    fn seen(&mut self) -> Option<Vec<AxSeen>> {
        if !matches!(self.cfg.scope, CaptureScope::FullScreen { .. }) {
            return None;
        }
        let map = self.frames.back().map(|(_, m)| *m)?;
        let rows = self.b.ax.seen()?;
        Some(
            rows.into_iter()
                .filter_map(|r| {
                    let [x, y] = map.to_frame(r.center)?;
                    Some(AxSeen {
                        role: r.role,
                        name: r.name.chars().take(200).collect(),
                        x: x as i64,
                        y: y as i64,
                        on: r.on,
                    })
                })
                .take(MAX_SEEN)
                .collect(),
        )
    }

    /// Where these words stand in the text with the focus, where the newest
    /// frame shows them. Only while the whole screen is shared, as `under`.
    fn find(&mut self, words: &str) -> Option<Vec<AxFound>> {
        let words = words.trim();
        if !matches!(self.cfg.scope, CaptureScope::FullScreen { .. }) || words.is_empty() || words.chars().count() > 200
        {
            return None;
        }
        let map = self.frames.back().map(|(_, m)| *m)?;
        let places = self.b.ax.find(words)?;
        Some(
            places
                .into_iter()
                .filter_map(|p| {
                    let ([x1, y1], [x2, y2]) = (map.to_frame(p.from)?, map.to_frame(p.to)?);
                    Some(AxFound {
                        x1: x1 as i64,
                        y1: y1 as i64,
                        x2: x2 as i64,
                        y2: y2 as i64,
                        before: p.space_before,
                        after: p.space_after,
                    })
                })
                .take(MAX_FOUND)
                .collect(),
        )
    }

    /// Run queued commands up to a `wait` that is not over, and send their
    /// results. It never sleeps: frames, queries and stop go on meanwhile.
    fn run_queue(&mut self) -> Result<(), String> {
        while let Some(c) = self.queue.front().cloned() {
            // The user moves first: a takeover or Esc twice since the last
            // command NACKs the rest, which then never run.
            if self.poll_user()? != Decision::Ignore {
                break;
            }
            if let Ok(Line::Wait { ms }) = lines::parse(&c.line)
                && !self.stopped
            {
                let now = Instant::now();
                if now < *self.wake.get_or_insert(now + Duration::from_millis(ms)) {
                    break;
                }
                self.wake = None;
            }
            let result = self.execute(&c);
            self.finished.push(result);
            self.queue.pop_front();
        }
        self.send_results()
    }

    fn send_results(&mut self) -> Result<(), String> {
        if self.finished.is_empty() {
            return Ok(());
        }
        let results = std::mem::take(&mut self.finished);
        self.results.extend(results.iter().cloned());
        self.send(ev::COMMAND_RESULTS, &CommandResults { results })
    }

    fn execute(&mut self, c: &WireCommand) -> CommandResult {
        let outcome = self.run(c);
        let at = self.now();
        match outcome {
            Ok(observed) => CommandResult {
                cmd_id: c.cmd_id.clone(),
                ok: true,
                at,
                error: None,
                observed: Some(observed),
            },
            Err(error) => CommandResult {
                cmd_id: c.cmd_id.clone(),
                ok: false,
                at,
                error: Some(error),
                observed: None,
            },
        }
    }

    fn run(&mut self, c: &WireCommand) -> Result<Value, String> {
        if self.stopped {
            return Err("bad_command: stopped by the user".into());
        }
        // Drawings and Guide's pointer go to the overlay, in every mode.
        if self.observer.is_some() && draw::is_draw(&c.line) {
            return self.run_draw(c);
        }
        let line = lines::parse(&c.line).map_err(|e| format!("bad_command: {e}"))?;
        if !line.posts_input() {
            return Ok(json!({ "via": "noop" }));
        }
        let target = self.binding();
        safety::check_mode(self.cfg.mode, c.mode, self.cfg.drive_consent, target.is_some())?;
        if line.is_element() {
            return self.run_element(c, &line);
        }
        if matches!(&line, Line::Release { key } if key == "all") {
            if self.cfg.mode == Mode::DryRun {
                return Ok(json!({ "via": "dry-run", "planned": ["release all"] }));
            }
            // The brain's own `release all` ends a drag where the pointer is.
            let released = self.release(false);
            return Ok(json!({ "via": "hid-events", "released": released }));
        }
        if let Some(badge) = show::keys_badge(&line) {
            self.show(Shown::Keys(badge));
        }
        if let Line::Open { target } = &line {
            return self.open(target);
        }
        let seq = c.frame_seq.or(c.seq).ok_or("no_frame_mapping")?;
        let mapping = self
            .frames
            .iter()
            .find(|(s, _)| *s == seq)
            .map(|(_, m)| *m)
            .ok_or("no_frame_mapping")?;
        let events = plan::plan(&line, &mapping)?;
        self.show_aim(&line, &mapping);
        if self.cfg.mode == Mode::DryRun {
            let planned: Vec<String> = events.iter().map(ToString::to_string).collect();
            return Ok(json!({ "via": "dry-run", "planned": planned }));
        }
        let clicks = self.cfg.mode == Mode::Drive && matches!(line, Line::Click { .. } | Line::Double { .. });
        if clicks {
            self.burst = match self.last_click {
                Some(t) if t.elapsed() < plan::BURST => self.burst + 1,
                _ => 0,
            };
            if self.burst >= 2 {
                // The third click in a row and on: no live capture between
                // frames, which would hold each click to a screen refresh.
                self.b.capture.pause();
            }
        }
        let posted = self.b.input.post(&events, self.cfg.mode, target);
        if clicks {
            self.last_click = Some(Instant::now());
        }
        match posted {
            Ok(via) => Ok(json!({ "via": via })),
            Err(e) => {
                // Part of the events may have gone out: let go of anything
                // the agent still holds before reporting the failure.
                let released = self.release_input();
                if !released.is_empty() {
                    self.log.push(format!("released after a failed post: {released:?}"));
                }
                if self.cfg.platform.as_deref() == Some("windows")
                    && self.cfg.mode == Mode::Background
                    && e == "off_target_window"
                    && let Some(hint) = refusal_hint(&events)
                {
                    self.refusals.push(InputRefusal {
                        cmd_id: c.cmd_id.clone(),
                        hint,
                    });
                }
                Err(e)
            }
        }
    }

    /// The companion flies to where a pointer line acts, before it posts.
    fn show_aim(&mut self, line: &Line, mapping: &Mapping) {
        let Some((px, py)) = line.point() else { return };
        let Ok((x, y)) = mapping.to_global(px, py) else { return };
        let what = match line {
            Line::Click { button, count, .. } => Aim::Click {
                right: *button == lines::Button::Right,
                count: *count,
            },
            Line::Double { .. } => Aim::Click { right: false, count: 2 },
            Line::Drag { x2, y2, .. } => match mapping.to_global(*x2, *y2) {
                Ok(to) => Aim::Drag { to },
                Err(_) => Aim::Move,
            },
            Line::Scroll { .. } => Aim::Scroll,
            _ => Aim::Move,
        };
        self.show(Shown::Aim { x, y, what });
    }

    /// A draw line: parsed, its element resolved from the command's table,
    /// mapped to global points and handed to the overlay. Posts no input.
    fn run_draw(&mut self, c: &WireCommand) -> Result<Value, String> {
        let parsed = draw::parse(&c.line).map_err(|e| format!("bad_command: {e}"))?;
        let mapping = match c.frame_seq.or(c.seq) {
            Some(seq) => self.frames.iter().find(|(s, _)| *s == seq).map(|(_, m)| *m),
            None => self.frames.back().map(|(_, m)| *m),
        }
        .ok_or("no_frame_mapping")?;
        let table = c
            .element
            .as_ref()
            .and_then(|r| self.tables.iter().find(|(t, _)| *t == r.table))
            .map(|(_, t)| t.clone());
        let drawing = parsed.resolve(|n| {
            let el = table?.into_iter().find(|e| e.n == Some(n))?;
            Some([el.x as f64, el.y as f64, el.w as f64, el.h as f64])
        })?;
        let drawing = drawing.map(mapping.region, mapping.frame);
        if let draw::Shape::Point { at } = drawing.shape {
            self.show(Shown::Aim {
                x: at.0,
                y: at.1,
                what: Aim::Point {
                    label: drawing.label.clone(),
                },
            });
        } else {
            self.show(Shown::Draw(drawing));
        }
        Ok(json!({ "via": "overlay" }))
    }

    /// Let go of every key and button the agent holds (drive mode), as a stop
    /// does: a held mouse button goes back to where it went down first.
    /// Returns the names released; a failure is logged, never fatal.
    pub fn release_input(&mut self) -> Vec<String> {
        self.release(true)
    }

    fn release(&mut self, back: bool) -> Vec<String> {
        if self.cfg.mode.posts_nothing() {
            return Vec::new();
        }
        let res = if back {
            self.b.input.let_go()
        } else {
            self.b.input.release_all()
        };
        match res {
            Ok(names) => names,
            Err(e) => {
                self.log.push(format!("release failed: {e}"));
                Vec::new()
            }
        }
    }

    /// The OS user-input monitor, polled between brain messages and before
    /// every command.
    pub fn set_user_monitor(&mut self, monitor: UserMonitor) {
        self.monitor = Some(monitor);
    }

    /// Feed everything the user did since the last poll to the session.
    /// Returns the strongest decision (KillAll over Interrupt over Ignore).
    pub fn poll_user(&mut self) -> Result<Decision, String> {
        let events = match self.monitor.as_mut() {
            Some(m) => m(),
            None => return Ok(Decision::Ignore),
        };
        let mut strongest = Decision::Ignore;
        for e in events {
            match self.on_user_event(e)? {
                Decision::KillAll => strongest = Decision::KillAll,
                Decision::Interrupt if strongest == Decision::Ignore => strongest = Decision::Interrupt,
                _ => {}
            }
        }
        Ok(strongest)
    }

    /// `open "name"`: no input events. A session with a target app opens only
    /// that app (`Notepad` is `notepad.exe`). Dry-run plans it; these clients
    /// have a mouse and a keyboard and no launcher, so acting says so.
    fn open(&self, name: &str) -> Result<Value, String> {
        let app = |s: &str| s.trim().to_lowercase().trim_end_matches(".exe").to_string();
        if let CaptureScope::Private { name: target, .. } = &self.cfg.scope
            && app(name) != app(target)
        {
            return Err("off_target_app".into());
        }
        if self.cfg.mode == Mode::DryRun {
            return Ok(json!({ "via": "dry-run", "planned": ["open"] }));
        }
        Err("bad_command: this client cannot open apps or folders yet".into())
    }

    fn run_element(&mut self, c: &WireCommand, line: &Line) -> Result<Value, String> {
        let target = self.binding().ok_or("no_target_app")?;
        let r = c.element.as_ref().ok_or("bad_command: element line without a table")?;
        let n = match line {
            Line::PressElement { n } | Line::TypeElement { n, .. } | Line::FocusElement { n } => *n,
            _ => unreachable!(),
        };
        if n != r.n {
            return Err("bad_command: element id differs from the table reference".into());
        }
        let (_, table) = self.tables.iter().find(|(t, _)| *t == r.table).ok_or("stale_target")?;
        let el = table.iter().find(|e| e.n == Some(n)).cloned().ok_or("stale_target")?;
        // Re-read: the element must still be there with the same role, name and frame.
        let m = self.frames.back().map(|(_, m)| *m).ok_or("no_frame_mapping")?;
        let tree = self.b.ax.tree(target, m.region, m.frame)?;
        let (now, _) = privacy::element_table(&tree, target, m.frame);
        let same = |e: &AxElement| {
            e.role == el.role
                && (
                    e.title.as_ref(),
                    e.label.as_ref(),
                    e.placeholder.as_ref(),
                    e.id.as_ref(),
                ) == (
                    el.title.as_ref(),
                    el.label.as_ref(),
                    el.placeholder.as_ref(),
                    el.id.as_ref(),
                )
                && (e.x - el.x).abs() <= 1
                && (e.y - el.y).abs() <= 1
                && (e.w - el.w).abs() <= 1
                && (e.h - el.h).abs() <= 1
        };
        let current = now.into_iter().find(same).ok_or("stale_target")?;
        if let Ok((x, y)) = m.to_global(current.x + current.w / 2, current.y + current.h / 2) {
            let verb = match line {
                Line::PressElement { .. } => "press",
                Line::TypeElement { .. } => "type",
                _ => "focus",
            };
            self.show(Shown::Aim {
                x,
                y,
                what: Aim::Element { verb },
            });
        }
        if self.cfg.mode == Mode::Drive {
            return self.point_at_element(c, line, &current, &m, target);
        }
        let action = match line {
            Line::PressElement { .. } => AxAction::Press,
            Line::FocusElement { .. } => AxAction::Focus,
            Line::TypeElement { text, .. } => AxAction::Insert(text.clone()),
            _ => unreachable!(),
        };
        if current.enabled == Some(false) && action != AxAction::Focus {
            return Err("element_disabled".into());
        }
        // Background mode must not steal foreground focus (#747): a Focus
        // action (or Press on a text field, which focuses) is refused
        // recoverably so the planner can use coordinates or ask for Drive.
        // Dry-run above already planned it without posting anything.
        if self.cfg.mode == Mode::Background
            && (matches!(action, AxAction::Focus)
                || (matches!(action, AxAction::Press)
                    && matches!(current.role.as_str(), "field" | "combobox" | "document")))
        {
            return Err(
                "background_focus: focusing would steal the foreground in Background mode; use coordinates or Drive mode"
                    .into(),
            );
        }
        let read_back = json!({ "role": current.role, "title": current.title, "label": current.label });
        if self.cfg.mode == Mode::DryRun {
            let verb = match action {
                AxAction::Press => "press",
                AxAction::Focus => "focus",
                AxAction::Insert(_) => "insert",
            };
            return Ok(json!({ "via": "dry-run", "planned": [format!("ax {verb} #{n}")], "element": read_back }));
        }
        let via = self.b.ax.act(target, &current, &action)?;
        Ok(json!({ "via": via, "element": read_back }))
    }

    /// Drive mode has a mouse and a keyboard and nothing else: an element
    /// line clicks the element's center with the real pointer, then types. A
    /// line the brain passed without a check (`ax_only`) goes back first, as
    /// when a field refuses focus: the brain checks it as a click.
    fn point_at_element(
        &mut self,
        c: &WireCommand,
        line: &Line,
        el: &AxElement,
        m: &Mapping,
        target: TargetBinding,
    ) -> Result<Value, String> {
        if el.enabled == Some(false) && !matches!(line, Line::FocusElement { .. }) {
            return Err("element_disabled".into());
        }
        if c.ax_only {
            return Err("ax_focus_failed: Drive mode clicks the element with the pointer".into());
        }
        let (x, y) = m.to_global(el.x + el.w / 2, el.y + el.h / 2)?;
        let button = lines::Button::Left;
        let mut events = vec![
            plan::PlannedEvent::MouseMove { x, y },
            plan::PlannedEvent::MouseDown { button },
            plan::PlannedEvent::MouseUp { button },
        ];
        if let Line::TypeElement { text, .. } = line {
            events.push(plan::PlannedEvent::Unicode { text: text.clone() });
        }
        match self.b.input.post(&events, Mode::Drive, Some(target)) {
            Ok(via) => Ok(json!({
                "via": via,
                "element": { "role": el.role, "title": el.title, "label": el.label },
            })),
            Err(e) => {
                self.release_input();
                Err(e)
            }
        }
    }

    /// Feed one user input event from the OS monitor. Esc twice stops the
    /// session for good; other user input NACKs what is in flight.
    ///
    /// Takeover follows the macOS client: it applies while commands are in
    /// flight or the agent holds a key or button, and not in background or
    /// guide mode (the user keeps working elsewhere there). Esc twice applies
    /// in every mode. Both let go of whatever the agent holds.
    pub fn on_user_event(&mut self, e: UserEvent) -> Result<Decision, String> {
        let interrupts = !matches!(self.cfg.mode, Mode::Background | Mode::Guide) && !self.b.input.own();
        let busy = interrupts && (!self.queue.is_empty() || !self.b.input.held().is_empty());
        let d = self.arbiter.observe(e, busy);
        let scope = match d {
            Decision::Ignore => return Ok(d),
            Decision::Interrupt => NackScope::UserInput,
            Decision::KillAll => {
                self.stopped = true;
                // Pending questions are moot: the app drops its pills.
                self.pending_confirms.clear();
                self.show(Shown::Stopped);
                NackScope::Escape
            }
        };
        let released = self.release_input();
        self.wake = None;
        let cmd_ids: Vec<String> = self.queue.drain(..).map(|c| c.cmd_id).collect();
        let at = self.now();
        self.finished.extend(cmd_ids.iter().map(|id| CommandResult {
            cmd_id: id.clone(),
            ok: false,
            at,
            error: Some("bad_command: interrupted by the user".into()),
            observed: None,
        }));
        let nack = InputNack {
            scope,
            cmd_ids,
            released,
        };
        self.send(ev::INPUT_NACK, &nack)?;
        self.send_results()?;
        Ok(d)
    }

    /// `client.state` with the pointer and held keys. `frontmost` is the
    /// frontmost app instance; only the target's name is ever sent.
    pub fn send_state(
        &mut self,
        held: Vec<String>,
        pointer: Point,
        frontmost: Option<TargetBinding>,
    ) -> Result<(), String> {
        let state = ClientState {
            held,
            frontmost_app: privacy::frontmost_for_wire(frontmost, &self.cfg.scope),
            pointer,
            drive_consent: (self.cfg.mode == Mode::Drive).then_some(self.cfg.drive_consent),
            ax_focus: None,
            window_title: None,
            windows: None,
        };
        self.send(ev::CLIENT_STATE, &state)
    }

    /// `client.state` from what is in front now, after each frame, when the
    /// backend can read it (`Accessibility::front`). The front app's name
    /// and focused element go only where the brain already sees that app:
    /// the whole screen, or (Private mode) the target in front. The focus
    /// lets typed text into a text field run without asking; the pointer
    /// places `click` and the app name lets browser shortcuts run at once.
    fn send_front(&mut self) -> Result<(), String> {
        let Some(front) = self.b.ax.front() else {
            return Ok(());
        };
        let target = self.binding().filter(|t| t.pid == front.pid);
        let whole = matches!(self.cfg.scope, CaptureScope::FullScreen { .. });
        let shown = whole || target.is_some();
        let short = |s: &str| s.chars().take(200).collect::<String>();
        let frontmost_app = match &self.cfg.scope {
            CaptureScope::FullScreen { .. } => Some(front.app.clone()).filter(|a| !a.is_empty()),
            scope => privacy::frontmost_for_wire(target, scope),
        };
        let after_cmd = self.results.last().map(|r| r.cmd_id.clone());
        let ax_focus = front.focus.filter(|_| shown).map(|(role, title)| AxFocus {
            role,
            title: title.chars().take(200).collect(),
            after_cmd,
        });
        let state = ClientState {
            held: self.b.input.held(),
            frontmost_app,
            pointer: self.b.input.pointer().unwrap_or(front.pointer),
            drive_consent: (self.cfg.mode == Mode::Drive).then_some(self.cfg.drive_consent),
            ax_focus,
            window_title: whole.then(|| short(&front.title)),
            windows: front.windows.filter(|_| whole).map(|w| {
                w.iter()
                    .take(MAX_OPEN_WINDOWS)
                    .map(|(app, title)| OpenWindow {
                        app: short(app),
                        title: short(title),
                    })
                    .collect()
            }),
        };
        self.send(ev::CLIENT_STATE, &state)
    }

    /// The CLI prints these once at exit, after releasing input.
    pub fn refusal_hints(&self) -> impl Iterator<Item = String> + '_ {
        self.refusals.iter().map(|r| format!("{}: {}", r.cmd_id, r.hint))
    }
}

/// Exit, an error or a panic: never leave a key or button down.
impl<T: Transport> Drop for Client<T> {
    fn drop(&mut self) {
        let _ = self.release_input();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_refusal_hint_needs_one_unambiguous_input_family() {
        use crate::lines::parse;
        use crate::plan::plan;
        let m = Mapping {
            region: [0.0, 0.0, 10.0, 10.0],
            frame: [10, 10],
        };
        let planned = |l: &str| plan(&parse(l).unwrap(), &m).unwrap();
        assert_eq!(refusal_hint(&planned("click 1 1")), Some(POINTER_REFUSAL_HINT));
        assert_eq!(refusal_hint(&planned(r#"type "x""#)), Some(KEYBOARD_REFUSAL_HINT));
        assert_eq!(refusal_hint(&planned("press a")), Some(KEYBOARD_REFUSAL_HINT));
        assert_eq!(refusal_hint(&planned("wait 10")), None, "sleeps only");
        assert_eq!(refusal_hint(&[]), None, "nothing to post");
        let mixed = [planned("click 1 1"), planned("press a")].concat();
        assert_eq!(refusal_hint(&mixed), None, "both families: no guess");
    }

    #[test]
    fn the_overlay_sees_aims_drawings_keys_and_asked_confirmations() {
        use crate::fakes;
        use crate::transport::{Incoming, mem_pair};
        use std::sync::{Arc, Mutex};

        let (transport, mut brain) = mem_pair();
        let mut cfg = ClientConfig::new("freefall-windows/0.3");
        cfg.overlay = true;
        cfg.confirm = ConfirmPolicy::Ask;
        let (backends, _) = fakes::backends(None);
        let mut c = Client::new(cfg, transport, backends);
        let shown = Arc::new(Mutex::new(Vec::new()));
        let sink = shown.clone();
        c.set_observer(Box::new(move |s| sink.lock().unwrap().push(s)));
        let created = json!({"session": "s_1", "brain": "test"});
        brain
            .send_text(encode(ev::SESSION_CREATED, Some("s_1"), 0.0, 1, &created))
            .unwrap();
        c.start(Duration::from_secs(1)).unwrap();
        // session.create carries the draw capability.
        let Ok(Some(Incoming::Text(create))) = brain.recv(Duration::from_secs(1)) else {
            panic!("no session.create")
        };
        assert!(create.contains("\"draw\""), "{create}");
        assert!(c.capture_once().unwrap());
        let cmds = json!({"cmds": [
            {"cmd_id": "c_1", "line": "click 10 10", "frame_seq": 1},
            {"cmd_id": "c_2", "line": "box 1 1 5 5 \"Save\" keep", "frame_seq": 1},
            {"cmd_id": "c_3", "line": "point 3 3 \"here\"", "frame_seq": 1},
            {"cmd_id": "c_4", "line": "press ctrl+s", "frame_seq": 1},
        ]});
        brain
            .send_text(encode(ev::COMMANDS, Some("s_1"), 1.0, 2, &cmds))
            .unwrap();
        let confirm = json!({"confirm_id": "k_1", "summary": "Press Send", "countdown_s": 5.0});
        brain
            .send_text(encode(ev::CONFIRM_REQUEST, Some("s_1"), 1.0, 3, &confirm))
            .unwrap();
        for _ in 0..4 {
            c.pump(Duration::from_millis(200)).unwrap();
        }
        let got = shown.lock().unwrap().clone();
        assert!(
            got.iter().any(|s| matches!(
                s,
                Shown::Aim {
                    what: Aim::Click { .. },
                    ..
                }
            )),
            "{got:?}"
        );
        assert!(
            got.iter()
                .any(|s| matches!(s, Shown::Draw(d) if d.keep && d.label.as_deref() == Some("Save"))),
            "{got:?}"
        );
        assert!(
            got.iter()
                .any(|s| matches!(s, Shown::Aim { what: Aim::Point { label: Some(l) }, .. } if l == "here"))
        );
        // Keys move no pointer, so the cursor is told of none.
        let keys = got
            .iter()
            .position(|s| *s == Shown::Keys("ctrl+s".into()))
            .expect("the key badge");
        assert!(!matches!(got[keys - 1], Shown::Aim { what: Aim::Move, .. }), "{got:?}");
        assert!(got.contains(&Shown::Confirm {
            id: "k_1".into(),
            summary: "Press Send".into(),
            countdown_s: 5.0
        }));
        // Every command was answered; the draw lines via the overlay.
        let overlay = c
            .results
            .iter()
            .filter(|r| r.observed.as_ref().is_some_and(|o| o["via"] == "overlay"))
            .count();
        assert_eq!((c.results.len(), overlay), (4, 2), "{:?}", c.results);
        // Nothing was answered for the confirmation until the user does.
        let mut sent = Vec::new();
        while let Ok(Some(Incoming::Text(t))) = brain.recv(Duration::from_millis(50)) {
            sent.push(t);
        }
        assert!(!sent.iter().any(|t| t.contains("confirm.reply")));
        c.answer_confirm("k_1", true).unwrap();
        c.answer_confirm("k_1", true).unwrap(); // a second answer is ignored
        let mut replies = Vec::new();
        while let Ok(Some(Incoming::Text(t))) = brain.recv(Duration::from_millis(50)) {
            if t.contains("confirm.reply") {
                replies.push(t);
            }
        }
        assert_eq!(replies.len(), 1);
        assert!(replies[0].contains("\"approved\":true"), "{}", replies[0]);
    }

    #[test]
    fn a_command_a_slow_model_planned_on_an_early_frame_still_runs() {
        use crate::fakes;
        use crate::transport::mem_pair;

        let (transport, mut brain) = mem_pair();
        let mut c = Client::new(
            ClientConfig::new("freefall-windows/0.3"),
            transport,
            fakes::backends(None).0,
        );
        let created = json!({"session": "s_1", "brain": "test"});
        brain
            .send_text(encode(ev::SESSION_CREATED, Some("s_1"), 0.0, 1, &created))
            .unwrap();
        c.start(Duration::from_secs(1)).unwrap();
        // The model plans on frame 1 while 30 more arrive, one a second.
        for _ in 0..31 {
            assert!(c.capture_once().unwrap());
        }
        let cmds = json!({"cmds": [{"cmd_id": "c_1", "line": "click 10 10", "frame_seq": 1}]});
        brain
            .send_text(encode(ev::COMMANDS, Some("s_1"), 1.0, 2, &cmds))
            .unwrap();
        for _ in 0..3 {
            c.pump(Duration::from_millis(100)).unwrap();
        }
        assert_eq!(c.results.len(), 1);
        assert!(c.results[0].ok, "{:?}", c.results[0]);
    }
}
