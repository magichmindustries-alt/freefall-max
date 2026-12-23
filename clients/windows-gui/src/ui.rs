//! The window: plain Win32 controls on one top-level window, with the
//! manifest's Common Controls 6 look. One task runs at a time on a thread of
//! its own; its lines, the consent question and its end come back through a
//! channel and a posted message, so the window never waits on the brain.
//!
//! Every rule (what a choice means, what is shared, what the picker lists,
//! how Stop stops) lives in the OS-neutral modules; this one only draws.

use std::cell::RefCell;
use std::ffi::c_void;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicUsize, Ordering};
use std::sync::mpsc::{Receiver, SendError, Sender, channel};

use freefall_client_core::consent::{self, Ask, Gate};
use freefall_client_core::protocol::Mode;
use freefall_client_core::runner::{Args, FAKE_TARGET, RunHooks};
use freefall_windows::win::{self, probe};
use windows::Win32::Foundation::{COLORREF, HINSTANCE, HWND, LPARAM, LRESULT, RECT, WPARAM};
use windows::Win32::Graphics::Gdi::{
    CLEARTYPE_QUALITY, CLIP_DEFAULT_PRECIS, COLOR_WINDOW, CreateFontW, DEFAULT_CHARSET, DeleteObject, FW_NORMAL,
    FW_SEMIBOLD, GetSysColor, GetSysColorBrush, HBRUSH, HDC, HFONT, HGDIOBJ, OUT_DEFAULT_PRECIS, SetBkColor,
};
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::UI::Controls::{BST_CHECKED, EM_REPLACESEL, EM_SETCUEBANNER, EM_SETLIMITTEXT, EM_SETSEL};
use windows::Win32::UI::HiDpi::{
    DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2, GetDpiForWindow, SetProcessDpiAwarenessContext,
};
use windows::Win32::UI::Input::KeyboardAndMouse::{EnableWindow, SetFocus};
use windows::Win32::UI::WindowsAndMessaging::*;
use windows::core::{HSTRING, PCWSTR, w};

use crate::apps::{self, AppChoice};
use crate::brain::Slot;
use crate::echo::Echo;
use crate::model::{self, Form, MODES};
use crate::overlay::{self, Action};
use crate::overlay_model::Mic as MicState;
use crate::run::{self, Entry, Extras, Inbox, Kind, Live, Speech};
use crate::settings::{self, Settings};
use crate::vad::{Heard, Vad};
use crate::{inject, later, speak};
use freefall_client_core::plan::MouseSpeed;
use freefall_client_core::show::Shown;
use freefall_windows::audio::{self, Device};
use windows::Win32::Media::Audio::{PlaySoundW, SND_ASYNC, SND_MEMORY, SND_NODEFAULT, SND_SYNC};

/// What a task thread tells the window.
enum Msg {
    Entry(Entry),
    Brain(Result<String, String>),
    /// The consent question; the answer goes back on the sender.
    Ask(String, Sender<bool>),
    /// The task ended; with speech that came too late for it (and whether a
    /// reply was read aloud meanwhile), and the utterances it never began to
    /// listen to.
    Done(Result<(), String>, Vec<(Vec<u8>, bool)>, Vec<u32>),
    /// What the session shows on the overlay.
    Shown(Shown),
    /// The microphone.
    Mic(MicNews),
}

enum MicNews {
    Level(f64),
    /// Speech began: its audio streams on this channel while it is said.
    Live(u32, Receiver<Live>),
    /// The same utterance whole, 24 kHz PCM16, once it ends.
    /// True: a reply was read aloud meanwhile.
    Utterance(u32, Vec<u8>, bool),
    Failed(String),
    /// The microphone records only silence (nothing plugged in, or muted),
    /// or (false) it hears sound again.
    Silent(bool),
}

/// Nothing at all for this long since the microphone opened: it hears
/// nothing. An empty jack measured 0.0001 at its loudest; a headset in a
/// silent room also reads near 0 between words, but its speech reaches
/// 0.01, so once anything over SOUND_RMS came through, no warning.
const SILENT_S: usize = 8;
/// Numbers every utterance of this run, whichever microphone heard it.
static UTTERANCES: AtomicU32 = AtomicU32::new(1);
const SOUND_RMS: f64 = 0.001;

const ID_START: i32 = 1; // IDOK: Enter in the task box presses Start
const ID_TASK: i32 = 101;
const ID_MODE: i32 = 102;
const ID_PRIVATE: i32 = 103;
const ID_APP: i32 = 104;
const ID_REFRESH: i32 = 105;
const ID_STOP: i32 = 106;
const ID_LOG: i32 = 107;
const ID_SHARING: i32 = 108;
const ID_STATUS: i32 = 109;
const ID_TASK_LABEL: i32 = 110;
const ID_MODE_LABEL: i32 = 111;
const ID_STOP_HINT: i32 = 112;
const ID_SPEED: i32 = 113;
const ID_LISTEN: i32 = 114;
const ID_MIC: i32 = 115;
const ID_SPEED_LABEL: i32 = 116;
const ID_QUIT: i32 = 117;
const ID_SPOKEN: i32 = 118;

/// STATIC styles (in `windows` under System_SystemServices, a feature not
/// worth enabling for two numbers): one line, cut with an ellipsis.
const SS_LEFTNOWORDWRAP: u32 = 0x000C;
const SS_ENDELLIPSIS: u32 = 0x4000;

/// A task thread has news in the channel.
const WM_WORKER: u32 = WM_APP + 1;
/// Closing while a task runs: give it this long to let go, then close.
const TIMER_CLOSE: usize = 1;
/// No microphone: look for one again this often.
const TIMER_MIC: usize = 2;
const MIC_AGAIN_MS: u32 = 3000;
/// A tap on the orb this soon after a task ended was meant for its Stop.
const LATE_TAP: std::time::Duration = std::time::Duration::from_millis(900);
const CLOSE_WAIT_MS: u32 = 5000;

struct Controls {
    status: HWND,
    task_label: HWND,
    task: HWND,
    mode_label: HWND,
    mode: HWND,
    private: HWND,
    app: HWND,
    refresh: HWND,
    sharing: HWND,
    start: HWND,
    stop: HWND,
    stop_hint: HWND,
    log: HWND,
    speed_label: HWND,
    speed: HWND,
    listen: HWND,
    mic: HWND,
    quit: HWND,
    spoken: HWND,
}

struct Ui {
    hwnd: HWND,
    c: Controls,
    dpi: u32,
    font: HFONT,
    bold: HFONT,
    mono: HFONT,
    rx: Receiver<Msg>,
    tx: Sender<Msg>,
    slot: Slot,
    brain_url: String,
    apps: Vec<AppChoice>,
    /// The running task's Stop; None when idle.
    running: Option<Arc<AtomicBool>>,
    /// What the running task shares, for its consent question.
    task_sharing: String,
    closing: bool,
    brain_line: String,
    state_line: String,
    settings: Settings,
    /// The running task's inbox (confirm answers, speech during the task).
    inbox: Option<Sender<Inbox>>,
    /// The microphone while it is open.
    mic: Option<audio::Mic>,
    /// What the loudspeakers play, so a video is not taken for the user.
    playing: Option<audio::Playing>,
    mics: Vec<Device>,
    muted: Arc<AtomicBool>,
    /// A reply is being read aloud: what the mic hears meanwhile may be
    /// Freefall's own voice, and the brain is told so.
    talking: Arc<AtomicBool>,
    /// Goes up when replies being read, or about to be, are not wanted any
    /// more (`hush`).
    hushed: Arc<AtomicU32>,
    /// The quiet, in ms, the brain asked to wait for the rest of a sentence;
    /// 0 once the microphone knows.
    patience: Arc<AtomicUsize>,
    /// Speech that came as a task ended, for the next one.
    unheard: Vec<(Vec<u8>, bool)>,
    quitting: bool,
    /// The utterance whose audio streams into the running task.
    live_id: Option<u32>,
    /// The one that started it, until the brain has said what it heard; and
    /// all that streamed into it, whole, should it never get to them.
    unanswered: Option<u32>,
    streamed: Vec<(u32, Vec<u8>, bool)>,
    /// Timers and reminders that are still to ring.
    later: later::Later,
    /// The microphone records only silence: the orb says so until it hears.
    mic_silent: bool,
    /// Why there is no microphone, as last told: said once, not every time
    /// one is looked for.
    mic_problem: String,
    /// The user stopped this task: what they said before is not a new one.
    was_stopped: bool,
    /// When the orb last stopped showing a task.
    ended_at: Option<std::time::Instant>,
    /// Tests only: stops the clip player (FREEFALL_MIC_INJECT).
    inject_stop: Option<Arc<AtomicBool>>,
}

thread_local! {
    static UI: RefCell<Option<Ui>> = const { RefCell::new(None) };
}

/// Run `f` on the window's state. None before the window exists, after it
/// is gone, and inside a message the window sent itself while `f` ran (a
/// control's notification): those are left to the handler already running.
fn with<R>(f: impl FnOnce(&mut Ui) -> R) -> Option<R> {
    UI.with(|u| u.try_borrow_mut().ok()?.as_mut().map(f))
}

fn wide(s: &str) -> HSTRING {
    HSTRING::from(s.replace("\r\n", "\n").replace('\n', "\r\n"))
}

fn hinstance() -> HINSTANCE {
    // SAFETY: the module handle of this process' own executable.
    unsafe { GetModuleHandleW(None).map(|m| HINSTANCE(m.0)).unwrap_or_default() }
}

fn send(h: HWND, msg: u32, wparam: usize, lparam: isize) -> LRESULT {
    // SAFETY: a message to a control this window created; pointers passed in
    // lparam are to strings that outlive the synchronous call.
    unsafe { SendMessageW(h, msg, Some(WPARAM(wparam)), Some(LPARAM(lparam))) }
}

fn set_text(h: HWND, text: &str) {
    // SAFETY: a control of this window; the string lives through the call.
    unsafe {
        let _ = SetWindowTextW(h, &wide(text));
    }
}

fn text_of(h: HWND) -> String {
    // SAFETY: reads into a buffer of the length asked for.
    unsafe {
        let n = GetWindowTextLengthW(h);
        let mut buf = vec![0u16; n as usize + 1];
        let got = GetWindowTextW(h, &mut buf);
        String::from_utf16_lossy(&buf[..got.max(0) as usize])
    }
}

fn enable(h: HWND, on: bool) {
    // SAFETY: a control of this window.
    unsafe {
        let _ = EnableWindow(h, on);
    }
}

fn child(parent: HWND, class: PCWSTR, text: &str, style: u32, ex: WINDOW_EX_STYLE, id: i32) -> HWND {
    // SAFETY: creates a child control of `parent` on this thread.
    unsafe {
        CreateWindowExW(
            ex,
            class,
            &wide(text),
            WINDOW_STYLE(WS_CHILD.0 | WS_VISIBLE.0 | style),
            0,
            0,
            0,
            0,
            Some(parent),
            Some(HMENU(id as isize as *mut c_void)),
            Some(hinstance()),
            None,
        )
        .unwrap_or_default()
    }
}

fn font(dpi: u32, points: i32, weight: i32, face: PCWSTR) -> HFONT {
    // SAFETY: plain GDI font creation; deleted in Ui::drop_fonts.
    unsafe {
        CreateFontW(
            -(points * dpi as i32 / 72),
            0,
            0,
            0,
            weight,
            0,
            0,
            0,
            DEFAULT_CHARSET,
            OUT_DEFAULT_PRECIS,
            CLIP_DEFAULT_PRECIS,
            CLEARTYPE_QUALITY,
            0,
            face,
        )
    }
}

impl Ui {
    fn px(&self, v: i32) -> i32 {
        v * self.dpi as i32 / 96
    }

    fn fonts(&mut self) {
        self.drop_fonts();
        self.font = font(self.dpi, 9, FW_NORMAL.0 as i32, w!("Segoe UI"));
        self.bold = font(self.dpi, 9, FW_SEMIBOLD.0 as i32, w!("Segoe UI"));
        self.mono = font(self.dpi, 9, FW_NORMAL.0 as i32, w!("Consolas"));
        let c = &self.c;
        for h in [
            c.status,
            c.task,
            c.mode,
            c.private,
            c.app,
            c.refresh,
            c.sharing,
            c.start,
            c.stop,
            c.stop_hint,
            c.speed_label,
            c.speed,
            c.listen,
            c.mic,
            c.quit,
            c.spoken,
        ] {
            send(h, WM_SETFONT, self.font.0 as usize, 1);
        }
        for h in [c.task_label, c.mode_label] {
            send(h, WM_SETFONT, self.bold.0 as usize, 1);
        }
        send(c.log, WM_SETFONT, self.mono.0 as usize, 1);
    }

    fn drop_fonts(&mut self) {
        for f in [self.font, self.bold, self.mono] {
            if !f.is_invalid() {
                // SAFETY: fonts this window created and no control uses any more
                // (they get the new ones right after).
                unsafe {
                    let _ = DeleteObject(HGDIOBJ(f.0));
                }
            }
        }
    }

    /// Place every control for the client area's size.
    fn layout(&self) {
        let mut r = RECT::default();
        // SAFETY: this window's own client rectangle.
        unsafe {
            let _ = GetClientRect(self.hwnd, &mut r);
        }
        let (w, h) = (r.right - r.left, r.bottom - r.top);
        let m = self.px(14);
        let gap = self.px(8);
        let line = self.px(20);
        let field = self.px(26);
        let inner = (w - 2 * m).max(self.px(200));
        let place = |c: HWND, x: i32, y: i32, cw: i32, ch: i32| {
            // SAFETY: a control of this window.
            unsafe {
                let _ = MoveWindow(c, x, y, cw.max(0), ch.max(0), true);
            }
        };
        let mut y = m;
        place(self.c.status, m, y, inner, line);
        y += line + gap;
        place(self.c.task_label, m, y, inner, line);
        y += line;
        place(self.c.task, m, y, inner, field);
        y += field + gap + self.px(4);
        let label_w = self.px(120);
        place(self.c.mode_label, m, y + self.px(4), label_w, line);
        // A drop-down list's height is its open list's.
        place(self.c.mode, m + label_w, y, self.px(300), self.px(200));
        y += field + gap;
        let check_w = self.px(260);
        let refresh_w = self.px(90);
        place(self.c.private, m, y + self.px(3), check_w, line);
        let app_x = m + check_w;
        place(self.c.app, app_x, y, inner - check_w - refresh_w - gap, self.px(320));
        place(self.c.refresh, m + inner - refresh_w, y, refresh_w, field);
        y += field + gap;
        place(self.c.speed_label, m, y + self.px(4), label_w, line);
        place(self.c.speed, m + label_w, y, self.px(140), self.px(200));
        let listen_x = m + label_w + self.px(150);
        place(self.c.listen, listen_x, y + self.px(3), self.px(150), line);
        let mic_x = listen_x + self.px(156);
        place(
            self.c.mic,
            mic_x,
            y,
            (m + inner - mic_x).max(self.px(120)),
            self.px(260),
        );
        y += field + gap;
        place(self.c.spoken, m + label_w, y + self.px(3), inner - label_w, line);
        y += line + gap;
        let sharing_h = self.px(52);
        place(self.c.sharing, m, y, inner, sharing_h);
        y += sharing_h + gap;
        let button_w = self.px(110);
        let button_h = self.px(32);
        place(self.c.start, m, y, button_w, button_h);
        place(self.c.stop, m + button_w + gap, y, button_w, button_h);
        let hint_x = m + 2 * (button_w + gap);
        let quit_w = self.px(110);
        place(
            self.c.stop_hint,
            hint_x,
            y + self.px(7),
            inner - (hint_x - m) - quit_w - gap,
            line,
        );
        place(self.c.quit, m + inner - quit_w, y, quit_w, button_h);
        y += button_h + gap;
        place(self.c.log, m, y, inner, h - y - m);
    }

    fn mode(&self) -> Mode {
        let i = send(self.c.mode, CB_GETCURSEL, 0, 0).0;
        MODES.get(i as usize).copied().unwrap_or(Mode::DryRun)
    }

    fn speed(&self) -> MouseSpeed {
        let i = send(self.c.speed, CB_GETCURSEL, 0, 0).0;
        MouseSpeed::ALL.get(i as usize).copied().unwrap_or_default()
    }

    fn listening(&self) -> bool {
        send(self.c.listen, BM_GETCHECK, 0, 0).0 == BST_CHECKED.0 as isize
    }

    fn picked_mic(&self) -> Option<String> {
        let i = send(self.c.mic, CB_GETCURSEL, 0, 0).0;
        // The first entry is "the default microphone".
        (i > 0)
            .then(|| self.mics.get(i as usize - 1).map(|d| d.id.clone()))
            .flatten()
    }

    /// Keep what the window shows as the settings, and apply it.
    fn save_settings(&mut self) {
        let s = Settings {
            mode: self.mode(),
            private: self.checked(),
            app: self.picked_app().or(self.settings.app.clone()),
            mouse_speed: self.speed(),
            listening: self.listening(),
            mic: self.picked_mic(),
            spoken_replies: send(self.c.spoken, BM_GETCHECK, 0, 0).0 == BST_CHECKED.0 as isize,
        };
        let mic_changed = s.mic != self.settings.mic || s.listening != self.settings.listening;
        self.settings = s;
        if let Some(path) = settings::default_path()
            && let Err(e) = self.settings.save(&path)
        {
            self.append(&Entry::new(Kind::Problem, e).line());
        }
        if mic_changed {
            self.restart_mic();
        }
    }

    fn refresh_mics(&mut self) {
        self.mics = audio::devices();
        send(self.c.mic, CB_RESETCONTENT, 0, 0);
        let first = wide("The default microphone");
        send(self.c.mic, CB_ADDSTRING, 0, first.as_ptr() as isize);
        for d in &self.mics {
            let label = wide(&d.name);
            send(self.c.mic, CB_ADDSTRING, 0, label.as_ptr() as isize);
        }
        let at = self
            .settings
            .mic
            .as_ref()
            .and_then(|id| self.mics.iter().position(|d| &d.id == id))
            .map_or(0, |i| i + 1);
        send(self.c.mic, CB_SETCURSEL, at, 0);
    }

    /// Open the microphone as the settings say (or close it).
    fn restart_mic(&mut self) {
        self.mic = None;
        self.mic_silent = false;
        // SAFETY: a timer of this window, or none.
        unsafe {
            let _ = KillTimer(Some(self.hwnd), TIMER_MIC);
        }
        if !self.settings.listening {
            overlay::set_mic(MicState::Muted);
            return;
        }
        if self.muted.load(Ordering::SeqCst) {
            overlay::set_mic(MicState::Muted);
        }
        let (tx, raw, muted, talking) = (
            self.tx.clone(),
            self.hwnd.0 as isize,
            self.muted.clone(),
            self.talking.clone(),
        );
        let patience = self.patience.clone();
        let post = move |m: MicNews| {
            let _ = tx.send(Msg::Mic(m));
            // SAFETY: wakes the window; a window that is gone just drops it.
            unsafe {
                let _ = PostMessageW(Some(HWND(raw as *mut c_void)), WM_WORKER, WPARAM(0), LPARAM(0));
            }
        };
        let fail = post.clone();
        let mut vad = Vad::new();
        let since = std::time::Instant::now();
        let echo = Arc::new(std::sync::Mutex::new(Echo::default()));
        let played = echo.clone();
        self.playing = None;
        self.playing = audio::Playing::start(move |samples| {
            if let Ok(mut e) = played.lock() {
                match samples {
                    Some(s) => e.played(since.elapsed().as_millis() as u64, crate::vad::rms(s)),
                    None => e.forget(),
                }
            }
        })
        .ok();
        let mut utterance: Vec<u8> = Vec::new();
        let mut live: Option<Sender<Live>> = None;
        let mut said = 0u32;
        let mut over_voice = false;
        let mut was_muted = false;
        let (mut quiet_samples, mut silent, mut ever_heard) = (0usize, false, false);
        let mut frames = 0u32;
        let on_audio = move |samples: &[i16]| {
            if muted.load(Ordering::SeqCst) || probe::locked() {
                // Muted, or the PC is locked and anyone may be talking:
                // nothing is kept, and nothing heard before is sent.
                if !was_muted {
                    vad.reset();
                    utterance.clear();
                    if let Some(l) = live.take() {
                        let _ = l.send(Live::Drop);
                    }
                    post(MicNews::Level(0.0));
                }
                was_muted = true;
                return;
            }
            was_muted = false;
            // Never a sound since it opened: say the microphone hears nothing.
            if crate::vad::rms(samples) < SOUND_RMS {
                quiet_samples += samples.len();
                if !ever_heard && !silent && quiet_samples >= SILENT_S * crate::vad::RATE {
                    silent = true;
                    post(MicNews::Silent(true));
                }
            } else {
                quiet_samples = 0;
                ever_heard = true;
                if silent {
                    silent = false;
                    post(MicNews::Silent(false));
                }
            }
            // The brain asked for more time: the sentence is not over.
            let wait = patience.swap(0, Ordering::SeqCst);
            if wait > 0 {
                vad.wait(wait);
            }
            // It hears while Freefall talks too: the brain knows its own
            // words from yours.
            over_voice = talking.load(Ordering::SeqCst) || (over_voice && vad.speaking());
            let mut level = None;
            let ms = since.elapsed().as_millis() as u64;
            let heard = vad.push_over(samples, |l| echo.lock().map_or(0.0, |mut e| e.heard(ms, l)));
            for h in heard {
                match h {
                    Heard::Level(l) => level = Some(l),
                    Heard::Start => {
                        // Stream it as it is said: the brain is connected and
                        // transcribing in your pauses before you finish.
                        said = UTTERANCES.fetch_add(1, Ordering::SeqCst);
                        let (tx, rx) = channel();
                        live = Some(tx);
                        post(MicNews::Live(said, rx));
                    }
                    Heard::Audio(b) => {
                        if let Some(l) = &live {
                            let _ = l.send(Live::Audio(b.clone(), vad.voiced()));
                        }
                        utterance.extend_from_slice(&b);
                    }
                    Heard::End(request) => {
                        // Nothing in it but a video from the loudspeakers.
                        let request = request && !echo.lock().is_ok_and(|e| e.only_echo(vad.length()));
                        if let Some(l) = live.take() {
                            let _ = l.send(if request { Live::End(over_voice) } else { Live::Drop });
                        }
                        if request {
                            post(MicNews::Utterance(said, std::mem::take(&mut utterance), over_voice));
                        } else {
                            utterance.clear();
                            post(MicNews::Level(0.0));
                        }
                    }
                }
            }
            // The glow, about 25 times a second.
            frames += 1;
            if let Some(l) = level
                && (frames % 2 == 0 || vad.speaking())
            {
                post(MicNews::Level(if vad.speaking() { l.max(0.3) } else { 0.0 }));
            }
        };
        // One detector for the mic and, in tests, for injected clips.
        let hear = Arc::new(std::sync::Mutex::new(on_audio));
        let injecting = Arc::new(AtomicBool::new(false));
        if let Some(stop) = self.inject_stop.take() {
            stop.store(true, Ordering::SeqCst);
        }
        if let Some(dir) = inject::folder() {
            let stop = Arc::new(AtomicBool::new(false));
            self.inject_stop = Some(stop.clone());
            self.append(&format!("test: clips dropped in {} are heard as speech", dir.display()));
            let (hear, injecting, news) = (hear.clone(), injecting.clone(), self.tx.clone());
            let raw = self.hwnd.0 as isize;
            let _ = std::thread::Builder::new()
                .name("freefall-inject".into())
                .spawn(move || {
                    let _ = std::fs::create_dir_all(&dir);
                    while !stop.load(Ordering::SeqCst) {
                        let Some(path) = inject::next_clip(&dir) else {
                            std::thread::sleep(std::time::Duration::from_millis(200));
                            continue;
                        };
                        let clip = std::fs::read(&path)
                            .map_err(|e| e.to_string())
                            .and_then(|b| inject::wav_24k(&b));
                        let _ = std::fs::remove_file(&path);
                        let name = path
                            .file_name()
                            .map(|n| n.to_string_lossy().into_owned())
                            .unwrap_or_default();
                        let line = match &clip {
                            Ok(c) => format!(
                                "test: playing {name} ({:.1} s) into the mic",
                                c.len() as f64 / crate::vad::RATE as f64
                            ),
                            Err(e) => format!("test: {name}: {e}"),
                        };
                        let _ = news.send(Msg::Entry(Entry::new(Kind::Info, line)));
                        // SAFETY: wakes the window; a window that is gone just drops it.
                        unsafe {
                            let _ = PostMessageW(Some(HWND(raw as *mut c_void)), WM_WORKER, WPARAM(0), LPARAM(0));
                        }
                        let Ok(clip) = clip else { continue };
                        injecting.store(true, Ordering::SeqCst);
                        let t0 = std::time::Instant::now();
                        for (i, frame) in inject::frames(&clip).enumerate() {
                            let due = t0 + std::time::Duration::from_millis(20 * i as u64);
                            if let Some(wait) = due.checked_duration_since(std::time::Instant::now()) {
                                std::thread::sleep(wait);
                            }
                            if let Ok(mut h) = hear.lock() {
                                (*h)(frame);
                            }
                        }
                        injecting.store(false, Ordering::SeqCst);
                    }
                });
        }
        let from_mic = move |samples: &[i16]| {
            if !injecting.load(Ordering::SeqCst)
                && let Ok(mut h) = hear.lock()
            {
                (*h)(samples);
            }
        };
        match audio::Mic::start(self.settings.mic.clone(), from_mic, move |e| fail(MicNews::Failed(e))) {
            Ok(m) => {
                self.mic = Some(m);
                if !std::mem::take(&mut self.mic_problem).is_empty() {
                    self.append(&Entry::new(Kind::Info, "microphone: it hears again").line());
                }
                if !self.muted.load(Ordering::SeqCst) {
                    overlay::set_mic(MicState::Listening);
                }
            }
            Err(e) => self.no_mic(e),
        }
    }

    /// The microphone is gone (unplugged, Bluetooth lost, none at the start):
    /// say so once, and look for one until there is one again.
    fn no_mic(&mut self, why: String) {
        self.mic = None;
        overlay::set_mic(MicState::Unavailable(why.clone()));
        if self.mic_problem != why {
            self.append(&Entry::new(Kind::Problem, format!("microphone: {why}")).line());
            self.mic_problem = why;
        }
        // SAFETY: a timer on this window.
        unsafe {
            SetTimer(Some(self.hwnd), TIMER_MIC, MIC_AGAIN_MS, None);
        }
    }

    fn toggle_mic(&mut self) {
        if self.mic.is_none() && self.settings.listening && !self.muted.load(Ordering::SeqCst) {
            self.restart_mic(); // there is nothing to mute: look for a microphone now
            return;
        }
        let now_muted = !self.muted.load(Ordering::SeqCst);
        self.muted.store(now_muted, Ordering::SeqCst);
        overlay::set_mic(if now_muted {
            MicState::Muted
        } else if self.mic.is_some() {
            MicState::Listening
        } else {
            MicState::Unavailable("no microphone".into())
        });
    }

    /// Read a reply aloud with the speech model in Ollama, off this thread.
    fn speak(&self, reply: &str) {
        if !self.settings.spoken_replies {
            return;
        }
        let text = speak::spoken_text(reply);
        if text.is_empty() {
            return;
        }
        let (tx, raw, talking) = (self.tx.clone(), self.hwnd.0 as isize, self.talking.clone());
        let (hushed, before) = (self.hushed.clone(), self.hushed.load(Ordering::SeqCst));
        let _ = std::thread::Builder::new()
            .name("freefall-speak".into())
            .spawn(move || {
                let said = speak::synthesize(&speak::model(), speak::DEFAULT_VOICE, &text).map(|wav| {
                    // One reply at a time; none once the next request was heard.
                    static VOICE: std::sync::Mutex<()> = std::sync::Mutex::new(());
                    let _turn = VOICE.lock();
                    let quiet = || hushed.load(Ordering::SeqCst) != before;
                    if quiet() {
                        return;
                    }
                    talking.store(true, Ordering::SeqCst);
                    play(&wav, quiet);
                    // The room's echo dies down.
                    std::thread::sleep(std::time::Duration::from_millis(300));
                    talking.store(false, Ordering::SeqCst);
                });
                if let Err(e) = said {
                    let _ = tx.send(Msg::Entry(Entry::new(Kind::Problem, format!("spoken reply: {e}"))));
                    // SAFETY: wakes the window; a window that is gone just drops it.
                    unsafe {
                        let _ = PostMessageW(Some(HWND(raw as *mut c_void)), WM_WORKER, WPARAM(0), LPARAM(0));
                    }
                }
            });
    }

    /// A timer or a reminder: its words are shown and read out when it is
    /// time, or it is called off.
    fn ring_later(&mut self, id: &str, text: Option<String>, after: std::time::Duration) {
        let Some(text) = text else {
            return self.later.forget(id);
        };
        let off = self.later.set(id);
        let (tx, raw, due) = (
            self.tx.clone(),
            self.hwnd.0 as isize,
            std::time::SystemTime::now() + after,
        );
        let _ = std::thread::Builder::new()
            .name("freefall-later".into())
            .spawn(move || {
                if !later::wait_until(due, &off) {
                    return;
                }
                for _ in 0..later::CHIMES {
                    play(&speak::chime(), || off.load(Ordering::SeqCst));
                }
                let _ = tx.send(Msg::Shown(Shown::Say(text)));
                // SAFETY: wakes the window; a window that is gone just drops it.
                unsafe {
                    let _ = PostMessageW(Some(HWND(raw as *mut c_void)), WM_WORKER, WPARAM(0), LPARAM(0));
                }
            });
    }

    /// Stop reading aloud: the next request was heard.
    fn hush(&self) {
        self.hushed.fetch_add(1, Ordering::SeqCst);
    }

    fn show_settings(&self) {
        // SAFETY: this window, brought to the front.
        unsafe {
            let _ = ShowWindow(self.hwnd, SW_SHOWNORMAL);
            let _ = SetForegroundWindow(self.hwnd);
            let _ = SetFocus(Some(self.c.task));
        }
    }

    fn checked(&self) -> bool {
        send(self.c.private, BM_GETCHECK, 0, 0).0 == BST_CHECKED.0 as isize
    }

    fn picked_app(&self) -> Option<String> {
        let i = send(self.c.app, CB_GETCURSEL, 0, 0).0;
        (i >= 0)
            .then(|| self.apps.get(i as usize).map(|a| a.name.clone()))
            .flatten()
    }

    fn form(&self) -> Form {
        Form {
            text: text_of(self.c.task),
            mode: self.mode(),
            private: self.checked(),
            app: self.picked_app(),
            mouse_speed: self.speed(),
            ..Form::new(&self.brain_url)
        }
    }

    /// The running/idle state and the mode's rules on the controls, and the
    /// disclosure for the current choice.
    fn refresh_controls(&self) {
        let idle = self.running.is_none();
        let required = model::private_required(self.mode());
        if required && !self.checked() {
            send(self.c.private, BM_SETCHECK, BST_CHECKED.0 as usize, 0);
        }
        for h in [self.c.task, self.c.mode, self.c.start] {
            enable(h, idle);
        }
        enable(self.c.private, idle && !required);
        let private = self.checked();
        enable(self.c.app, idle && private);
        enable(self.c.refresh, idle && private);
        enable(self.c.stop, !idle && !self.closing);
        set_text(self.c.sharing, &self.form().sharing());
    }

    fn show_status(&self) {
        let state = if self.state_line.is_empty() {
            String::new()
        } else {
            format!("   ·   {}", self.state_line)
        };
        set_text(self.c.status, &format!("{}{state}", self.brain_line));
    }

    fn append(&self, line: &str) {
        let log = self.c.log;
        // SAFETY: the log control's own text length.
        let len = unsafe { GetWindowTextLengthW(log) } as usize;
        send(log, EM_SETSEL, len, len as isize);
        let text = wide(&format!("{line}\n"));
        send(log, EM_REPLACESEL, 0, text.as_ptr() as isize);
    }

    fn refresh_apps(&mut self) {
        let keep = self.picked_app();
        self.apps = apps::app_choices(
            &probe::raw_windows(),
            std::process::id(),
            &probe::start_time,
            &probe::image_path,
            &probe::title,
        );
        send(self.c.app, CB_RESETCONTENT, 0, 0);
        for a in &self.apps {
            let label = wide(&a.label());
            send(self.c.app, CB_ADDSTRING, 0, label.as_ptr() as isize);
        }
        let at = keep.and_then(|k| self.apps.iter().position(|a| a.name == k));
        send(self.c.app, CB_SETCURSEL, at.unwrap_or(usize::MAX), 0);
    }

    fn start(&mut self) {
        self.start_with(None);
    }

    /// Start a task: typed (`speech` None) or spoken.
    fn start_with(&mut self, speech: Option<Speech>) {
        if self.running.is_some() {
            return;
        }
        let form = self.form();
        let asked = if speech.is_some() {
            form.speech_args()
        } else {
            form.args()
        };
        let a = match asked {
            Ok(a) => a,
            Err(e) => {
                self.append(&Entry::new(Kind::Problem, e.clone()).line());
                if speech.is_some() {
                    // Said, but the settings cannot run it: say why up top.
                    overlay::show(Shown::Say(e));
                } else {
                    // SAFETY: focus moves to a control of this window.
                    unsafe {
                        let _ = SetFocus(Some(self.c.task));
                    }
                }
                return;
            }
        };
        let stop = Arc::new(AtomicBool::new(false));
        self.running = Some(stop.clone());
        self.was_stopped = false;
        self.task_sharing = form.sharing();
        self.state_line = "Starting".into();
        let shared = a
            .private
            .as_deref()
            .map_or("full screen".to_string(), |p| format!("only {p}"));
        self.append("");
        self.append(&format!(
            "--- {} ({}, {shared})",
            a.text.as_deref().unwrap_or("(spoken)"),
            a.mode.as_str()
        ));
        self.refresh_controls();
        self.show_status();
        // Live speech shows as running once it was a request (not a blip):
        // at "speech sent".
        let live = matches!(speech, Some(Speech::Live(_)));
        overlay::set_drive(a.mode == Mode::Drive);
        if !live {
            overlay::set_running(true);
        }
        let (inbox_tx, inbox_rx) = channel();
        self.inbox = Some(inbox_tx);
        let patience = self.patience.clone();
        let (slot, tx, hwnd, sharing) = (self.slot.clone(), self.tx.clone(), self.hwnd.0 as isize, form.sharing());
        let spawned = std::thread::Builder::new()
            .name("freefall-task".into())
            .spawn(move || task(a, sharing, slot, stop, tx, hwnd, speech, inbox_rx, patience));
        if let Err(e) = spawned {
            self.finish(Err(format!("cannot start the task: {e}")));
        }
    }

    fn stop(&mut self) {
        if let Some(stop) = &self.running {
            stop.store(true, Ordering::SeqCst);
            win::monitor::stop_typing(); // a long line ends here too
            self.was_stopped = true;
            self.append("  Stopping...");
        }
    }

    /// The orb shows no task any more.
    fn not_running(&mut self) {
        overlay::set_running(false);
        self.ended_at = Some(std::time::Instant::now());
    }

    fn finish(&mut self, result: Result<(), String>) {
        self.running = None;
        self.inbox = None;
        self.not_running();
        match result {
            Ok(()) => self.append("  Task ended."),
            Err(e) => {
                for line in e.lines() {
                    self.append(&Entry::new(Kind::Problem, line).line());
                }
                overlay::show(Shown::Say(e.lines().next().unwrap_or_default().to_string()));
                overlay::set_status("Ready");
            }
        }
        self.state_line = "Ready".into();
        self.refresh_controls();
        self.show_status();
        if self.closing || self.quitting {
            // SAFETY: this window, closing as the user asked.
            unsafe {
                let _ = DestroyWindow(self.hwnd);
            }
        }
    }

    fn handle(&mut self, m: Msg) {
        match m {
            Msg::Entry(e) if e.kind == Kind::Status => {
                self.state_line = e.text;
                self.show_status();
            }
            Msg::Entry(e) => {
                if ["heard: ", run::CALLED_ENTRY, "Not for Freefall", "No speech heard"]
                    .iter()
                    .any(|t| e.text.starts_with(t))
                {
                    self.unanswered = None;
                }
                if let Some(heard) = e.text.strip_prefix("heard: ") {
                    self.hush();
                    overlay::heard(heard);
                    overlay::set_running(true);
                }
                if let Some(reply) = e.text.strip_prefix(run::CALLED_ENTRY) {
                    // Its name was called: a chime and a line, not a spoken
                    // reply to wait for. What comes next is for it.
                    self.hush();
                    overlay::set_running(false);
                    overlay::show(Shown::Say(reply.to_string()));
                    let _ = std::thread::Builder::new()
                        .name("freefall-chime".into())
                        .spawn(|| play(&speak::chime(), || false));
                }
                if e.text.starts_with("speech sent:") {
                    overlay::set_running(true);
                }
                if e.text.starts_with("Not for Freefall") || e.text == "No speech heard" || e.text == run::OVER {
                    self.not_running();
                }
                if e.text == run::STOPPED {
                    self.was_stopped = true;
                }
                self.append(&e.line());
            }
            Msg::Shown(Shown::Later { id, text, after }) => self.ring_later(&id, text, after),
            Msg::Shown(s) => {
                if let Some(reply) = speak::reply_of(&s) {
                    self.speak(reply);
                }
                overlay::show(s);
            }
            Msg::Mic(MicNews::Level(l)) => {
                if !self.muted.load(Ordering::SeqCst) && self.mic.is_some() && !self.mic_silent {
                    overlay::set_mic(if l > 0.0 {
                        MicState::Hearing(l)
                    } else {
                        MicState::Listening
                    });
                }
            }
            Msg::Mic(MicNews::Live(id, rx)) => {
                overlay::set_mic(MicState::Hearing(0.3));
                // Idle: start now, streaming. During a task it streams into
                // that. One that is just ending takes nothing more: then the
                // whole utterance starts the next, once it ends.
                if self.running.is_none() {
                    self.live_id = Some(id);
                    self.start_with(Some(Speech::Live(rx)));
                    self.unanswered = Some(id);
                } else if self.inbox.as_ref().is_some_and(|i| i.send(Inbox::Live(id, rx)).is_ok()) {
                    self.live_id = Some(id);
                }
            }
            Msg::Mic(MicNews::Utterance(id, pcm, over_voice)) => {
                overlay::set_mic(MicState::Listening);
                if self.live_id == Some(id) {
                    // Already streamed to the task.
                    self.streamed.push((id, pcm, over_voice));
                } else if let Some(inbox) = &self.inbox {
                    // During a task: the brain hears it ("stop" stops). Too
                    // late for this one, it starts the next.
                    if let Err(SendError(Inbox::Speech(pcm, over_voice))) = inbox.send(Inbox::Speech(pcm, over_voice)) {
                        self.unheard.push((pcm, over_voice));
                    }
                } else {
                    self.start_with(Some(Speech::Whole(pcm, over_voice)));
                }
            }
            Msg::Mic(MicNews::Silent(true)) => {
                let id = self.settings.mic.clone();
                let devices = audio::devices();
                let name = devices
                    .iter()
                    .find(|d| id.as_ref().is_none_or(|i| *i == d.id))
                    .map_or("The microphone".to_string(), |d| d.name.clone());
                let why = audio::silent_reason(&name, audio::level(id.as_deref()));
                self.mic_silent = true;
                self.append(&Entry::new(Kind::Problem, format!("microphone: {why}")).line());
                overlay::set_mic(MicState::Unavailable(why));
            }
            Msg::Mic(MicNews::Silent(false)) => {
                self.mic_silent = false;
                if !self.muted.load(Ordering::SeqCst) {
                    overlay::set_mic(MicState::Listening);
                }
            }
            Msg::Mic(MicNews::Failed(e)) if e == audio::CHANGED => {
                self.append(&Entry::new(Kind::Info, "microphone: Windows uses another one now").line());
                self.restart_mic();
            }
            Msg::Mic(MicNews::Failed(e)) => self.no_mic(e),
            Msg::Brain(Ok(line)) => {
                self.brain_line = line;
                self.show_status();
            }
            Msg::Brain(Err(e)) => {
                self.brain_line = "Brain: not ready".into();
                self.show_status();
                self.append(&Entry::new(Kind::Problem, freefall_windows::explain(e)).line());
            }
            Msg::Done(result, mut unheard, mut missed) => {
                let dropped = self.was_stopped || self.quitting || self.closing;
                // It failed before the brain said what it heard: once more,
                // with the whole of it. A task that had begun is never
                // started again.
                missed.extend(self.unanswered.take().filter(|_| result.is_err()));
                self.finish(result);
                for (id, pcm, over_voice) in std::mem::take(&mut self.streamed) {
                    if missed.contains(&id) {
                        unheard.push((pcm, over_voice));
                    }
                }
                if self.live_id.is_some_and(|id| missed.contains(&id)) {
                    self.live_id = None; // still being said: it starts the next one when it ends
                }
                unheard.append(&mut self.unheard);
                if dropped {
                    return; // said before the user stopped it: not wanted any more
                }
                // Said while the last task was ending: heard now, one by one.
                let mut said = unheard.into_iter();
                if let Some((pcm, over_voice)) = said.next() {
                    self.start_with(Some(Speech::Whole(pcm, over_voice)));
                    for (pcm, over_voice) in said {
                        if let Some(inbox) = &self.inbox {
                            let _ = inbox.send(Inbox::Speech(pcm, over_voice));
                        }
                    }
                }
            }
            Msg::Ask(..) => {} // answered in `drain`, outside the borrow
        }
    }
}

/// Play a WAV to its end, or until `stop` says so.
fn play(wav: &[u8], stop: impl Fn() -> bool) {
    // A little over: Windows starts it a moment later.
    let end = std::time::Instant::now() + speak::length(wav) + std::time::Duration::from_millis(150);
    // SAFETY: a complete WAV in memory that outlives its playing: it ends, or
    // is stopped, before this returns.
    unsafe {
        let _ = PlaySoundW(
            PCWSTR(wav.as_ptr() as *const u16),
            None,
            SND_MEMORY | SND_ASYNC | SND_NODEFAULT,
        );
    }
    while std::time::Instant::now() < end && !stop() {
        std::thread::sleep(std::time::Duration::from_millis(30));
    }
    // SAFETY: stops what this process plays.
    unsafe {
        let _ = PlaySoundW(PCWSTR::null(), None, SND_SYNC);
    }
}

/// Everything the task threads sent since the last look.
fn drain() {
    while let Some(m) = with(|u| u.rx.try_recv().ok()).flatten() {
        match m {
            Msg::Ask(question, answer) => {
                let Some((hwnd, sharing)) = with(|u| (u.hwnd, u.task_sharing.clone())) else {
                    return; // the window is gone: no answer, no frame
                };
                let text = wide(&model::consent_text(&question, &sharing));
                // SAFETY: a modal box owned by this window; the strings live through it.
                let yes = unsafe {
                    MessageBoxW(
                        Some(hwnd),
                        &text,
                        w!("Freefall: before anything is shared"),
                        MB_YESNO | MB_ICONINFORMATION | MB_DEFBUTTON2,
                    )
                } == IDYES;
                let _ = answer.send(yes);
            }
            other => {
                with(|u| u.handle(other));
            }
        }
    }
}

/// One task, off the window's thread: the brain, the Windows backends, the
/// consent gate, then the session (`run::run_task`).
#[allow(clippy::too_many_arguments)]
fn task(
    a: Args,
    sharing: String,
    slot: Slot,
    stop: Arc<AtomicBool>,
    tx: Sender<Msg>,
    hwnd: isize,
    speech: Option<Speech>,
    inbox: std::sync::mpsc::Receiver<Inbox>,
    patience: Arc<AtomicUsize>,
) {
    let post = move |m: Msg| {
        let _ = tx.send(m);
        // SAFETY: wakes the window; a window that is gone just drops it.
        unsafe {
            let _ = PostMessageW(Some(HWND(hwnd as *mut c_void)), WM_WORKER, WPARAM(0), LPARAM(0));
        }
    };
    let result = (|| -> Result<(), String> {
        let (target, said) = slot.ensure().inspect_err(|e| post(Msg::Brain(Err(e.clone()))))?;
        post(Msg::Brain(Ok(said)));
        let a = Args { brain: target.url, ..a };
        win::init()?;
        let bound = a.private.as_deref().map(win::find_target).transpose()?;
        let backends = win::backends_with(bound, a.mode == Mode::Background, a.mouse_speed)?;
        let monitor = win::monitor::Monitor::start()?;
        let ask_post = post.clone();
        let ask: Ask = Box::new(move |question: &str| {
            let (answer, answered) = channel();
            ask_post(Msg::Ask(question.to_string(), answer));
            answered.recv().ok().map(|yes| if yes { "y" } else { "n" }.to_string())
        });
        let hooks = RunHooks {
            target: bound.unwrap_or(FAKE_TARGET),
            user_events: Box::new(move || {
                let mut events = monitor.drain();
                if probe::locked() {
                    events.extend(run::stop_events()); // the user left: so does the task
                }
                events
            }),
            consent: Some(Gate::new(consent::default_path(), false, ask).sharing(sharing)),
            owner_token: target.owner_token,
        };
        let client = freefall_windows::CLIENT_NAME;
        let shown = post.clone();
        let extras = Extras {
            observer: Some(Box::new(move |s| shown(Msg::Shown(s)))),
            speech,
            inbox: Some(&inbox),
            patience: Some(patience),
        };
        run::run_task_with(client, &a, backends, hooks, stop, extras, &mut |e| post(Msg::Entry(e)))
    })();
    let result = result.map_err(|e| match slot.exited() {
        Some(why) => format!("{e}\n{why}"),
        None => freefall_windows::explain(e),
    });
    let (mut unheard, mut missed) = (Vec::new(), Vec::new());
    for m in inbox.try_iter() {
        match m {
            Inbox::Speech(pcm, over_voice) => unheard.push((pcm, over_voice)),
            Inbox::Live(id, _) => missed.push(id),
            Inbox::Confirm { .. } => {}
        }
    }
    drop(inbox); // what is said from here on comes back to the window
    post(Msg::Done(result, unheard, missed));
}

/// Quit Freefall: stop the task (it lets go of every key), close the mic,
/// the overlay and the brain this app started.
fn quit() {
    let hwnd = with(|u| {
        u.quitting = true;
        u.hwnd
    });
    if let Some(h) = hwnd {
        // SAFETY: this window; WM_CLOSE now really closes.
        unsafe {
            let _ = PostMessageW(Some(h), WM_CLOSE, WPARAM(0), LPARAM(0));
        }
    }
}

fn command(id: i32, code: u32) {
    match (id, code) {
        (ID_START, BN_CLICKED) => {
            with(|u| u.start());
        }
        (ID_STOP, BN_CLICKED) => {
            with(|u| u.stop());
        }
        (ID_REFRESH, BN_CLICKED) | (ID_APP, CBN_DROPDOWN) => {
            with(|u| {
                u.refresh_apps();
                u.refresh_controls();
            });
        }
        (ID_MODE, CBN_SELCHANGE) | (ID_PRIVATE, BN_CLICKED) | (ID_APP, CBN_SELCHANGE) => {
            with(|u| {
                u.refresh_controls();
                u.save_settings();
            });
        }
        (ID_SPEED, CBN_SELCHANGE) | (ID_LISTEN, BN_CLICKED) | (ID_MIC, CBN_SELCHANGE) | (ID_SPOKEN, BN_CLICKED) => {
            with(|u| u.save_settings());
        }
        (ID_MIC, CBN_DROPDOWN) => {
            with(|u| u.refresh_mics());
        }
        (ID_QUIT, BN_CLICKED) => quit(),
        _ => {}
    }
}

extern "system" fn wndproc(hwnd: HWND, msg: u32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    match msg {
        WM_COMMAND => {
            command((wparam.0 & 0xffff) as i32, ((wparam.0 >> 16) & 0xffff) as u32);
            LRESULT(0)
        }
        WM_WORKER => {
            drain();
            LRESULT(0)
        }
        WM_SIZE => {
            with(|u| u.layout());
            LRESULT(0)
        }
        WM_GETMINMAXINFO => {
            // SAFETY: lparam points to the MINMAXINFO Windows asks to fill.
            let dpi = unsafe { GetDpiForWindow(hwnd) }.max(96) as i32;
            let info = unsafe { &mut *(lparam.0 as *mut MINMAXINFO) };
            info.ptMinTrackSize.x = 640 * dpi / 96;
            info.ptMinTrackSize.y = 560 * dpi / 96;
            LRESULT(0)
        }
        WM_DPICHANGED => {
            // SAFETY: lparam points to the suggested window rectangle.
            let r = unsafe { *(lparam.0 as *const RECT) };
            with(|u| {
                u.dpi = ((wparam.0 >> 16) & 0xffff) as u32;
                u.fonts();
            });
            // SAFETY: this window, moved where Windows suggests for the new DPI.
            unsafe {
                let _ = SetWindowPos(
                    hwnd,
                    None,
                    r.left,
                    r.top,
                    r.right - r.left,
                    r.bottom - r.top,
                    SWP_NOZORDER | SWP_NOACTIVATE,
                );
            }
            with(|u| u.layout());
            LRESULT(0)
        }
        WM_CTLCOLORSTATIC => {
            // Labels and the read-only log on the window's own color.
            // SAFETY: wparam is the control's device context for this paint.
            unsafe {
                SetBkColor(HDC(wparam.0 as *mut c_void), COLORREF(GetSysColor(COLOR_WINDOW)));
                LRESULT(GetSysColorBrush(COLOR_WINDOW).0 as isize)
            }
        }
        WM_CLOSE if !with(|u| u.quitting).unwrap_or(true) => {
            // Closing Settings hides it; Freefall keeps listening. Quit is
            // in Settings and in the top bar's right-click menu.
            // SAFETY: this window.
            unsafe {
                let _ = ShowWindow(hwnd, SW_HIDE);
            }
            LRESULT(0)
        }
        WM_CLOSE => {
            let busy = with(|u| {
                let busy = u.running.is_some();
                if busy && !u.closing {
                    u.closing = true;
                    u.stop();
                    u.refresh_controls();
                    // SAFETY: a timer on this window.
                    unsafe {
                        SetTimer(Some(hwnd), TIMER_CLOSE, CLOSE_WAIT_MS, None);
                    }
                }
                busy
            })
            .unwrap_or(false);
            if !busy {
                // SAFETY: this window.
                unsafe {
                    let _ = DestroyWindow(hwnd);
                }
            }
            LRESULT(0)
        }
        WM_TIMER if wparam.0 == TIMER_MIC => {
            with(|u| {
                if u.mic.is_none() {
                    u.restart_mic();
                }
            });
            LRESULT(0)
        }
        WM_TIMER if wparam.0 == TIMER_CLOSE => {
            // SAFETY: this window: the task did not end in time.
            unsafe {
                let _ = DestroyWindow(hwnd);
            }
            LRESULT(0)
        }
        WM_DESTROY => {
            with(|u| {
                u.mic = None;
                u.slot.release();
                u.drop_fonts();
            });
            overlay::destroy();
            // SAFETY: ends this thread's message loop.
            unsafe { PostQuitMessage(0) };
            LRESULT(0)
        }
        // SAFETY: everything else as Windows does it.
        _ => unsafe { DefWindowProcW(hwnd, msg, wparam, lparam) },
    }
}

/// Open the window and run until it closes. The exit code.
pub fn main() -> i32 {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let (brain_url, first_task) = match model::parse_cli_task(&args) {
        Ok(parsed) => parsed,
        Err(e) => {
            // SAFETY: a plain message box; no window exists yet.
            unsafe {
                MessageBoxW(None, &wide(&e), w!("Freefall"), MB_OK | MB_ICONERROR);
            }
            return 2;
        }
    };
    // SAFETY: process-wide, before any window (the manifest sets it too).
    unsafe {
        let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    }
    let hwnd = match create_window() {
        Ok(h) => h,
        Err(e) => {
            // SAFETY: as above.
            unsafe {
                MessageBoxW(None, &wide(&e), w!("Freefall"), MB_OK | MB_ICONERROR);
            }
            return 1;
        }
    };
    let exe = std::env::current_exe().unwrap_or_default();
    let (tx, rx) = channel();
    let c = controls(hwnd);
    // SAFETY: this window's DPI.
    let dpi = unsafe { GetDpiForWindow(hwnd) }.max(96);
    let ui = Ui {
        hwnd,
        c,
        dpi,
        font: HFONT::default(),
        bold: HFONT::default(),
        mono: HFONT::default(),
        rx,
        tx: tx.clone(),
        slot: Slot::new(&brain_url, &exe),
        brain_url: brain_url.clone(),
        apps: Vec::new(),
        running: None,
        task_sharing: String::new(),
        closing: false,
        brain_line: format!("Brain: looking for it at {brain_url}"),
        state_line: String::new(),
        // No settings to set: everything is primed (Drive, always listening,
        // spoken replies, the default microphone).
        settings: Settings::primed(),
        live_id: None,
        unanswered: None,
        streamed: Vec::new(),
        later: later::Later::default(),
        mic_silent: false,
        mic_problem: String::new(),
        was_stopped: false,
        ended_at: None,
        inject_stop: None,
        inbox: None,
        mic: None,
        playing: None,
        mics: Vec::new(),
        muted: Arc::new(AtomicBool::new(false)),
        talking: Arc::new(AtomicBool::new(false)),
        hushed: Arc::new(AtomicU32::new(0)),
        patience: Arc::new(AtomicUsize::new(0)),
        unheard: Vec::new(),
        quitting: false,
    };
    UI.with(|u| *u.borrow_mut() = Some(ui));
    with(|u| {
        u.fonts();
        for m in MODES {
            let label = wide(model::mode_label(m));
            send(u.c.mode, CB_ADDSTRING, 0, label.as_ptr() as isize);
        }
        let mode_at = MODES.iter().position(|m| *m == u.settings.mode).unwrap_or(0);
        send(u.c.mode, CB_SETCURSEL, mode_at, 0);
        for sp in MouseSpeed::ALL {
            let label = wide(model::speed_label(sp));
            send(u.c.speed, CB_ADDSTRING, 0, label.as_ptr() as isize);
        }
        let speed_at = MouseSpeed::ALL
            .iter()
            .position(|sp| *sp == u.settings.mouse_speed)
            .unwrap_or(1);
        send(u.c.speed, CB_SETCURSEL, speed_at, 0);
        if u.settings.listening {
            send(u.c.listen, BM_SETCHECK, BST_CHECKED.0 as usize, 0);
        }
        if u.settings.private {
            send(u.c.private, BM_SETCHECK, BST_CHECKED.0 as usize, 0);
        }
        if u.settings.spoken_replies {
            send(u.c.spoken, BM_SETCHECK, BST_CHECKED.0 as usize, 0);
        }
        u.refresh_mics();
        send(u.c.log, EM_SETLIMITTEXT, 0, 0);
        let cue = wide("For example: open Notepad and type a shopping list");
        send(u.c.task, EM_SETCUEBANNER, 1, cue.as_ptr() as isize);
        u.refresh_apps();
        if let Some(app) = u.settings.app.clone()
            && let Some(at) = u.apps.iter().position(|a| a.name == app)
        {
            send(u.c.app, CB_SETCURSEL, at, 0);
        }
        u.refresh_controls();
        u.show_status();
        u.append("Say what Freefall should do, or type it here and press Start (or Enter).");
        u.append("Nothing is shared until you start a task and accept who receives the screen.");
        // SAFETY: this window, sized for its DPI; hidden until the gear opens it.
        unsafe {
            let _ = SetWindowPos(hwnd, None, 0, 0, u.px(900), u.px(800), SWP_NOMOVE | SWP_NOZORDER);
        }
        u.layout();
    });
    let opened = overlay::create(Box::new(|a| match a {
        Action::ToggleMic => {
            with(|u| {
                // It was Stop until a moment ago: never a microphone that is
                // off without them knowing.
                if u.ended_at.is_none_or(|t| t.elapsed() > LATE_TAP) {
                    u.toggle_mic();
                }
            });
        }
        Action::Stop => {
            with(|u| u.stop());
        }
        Action::Quit => quit(),
        Action::Confirm { id, approved } => {
            with(|u| {
                if let Some(inbox) = &u.inbox {
                    let _ = inbox.send(Inbox::Confirm { id, approved });
                }
            });
        }
    }));
    if let Err(e) = opened {
        // No overlay: the window is the whole app, shown now.
        with(|u| {
            u.append(&Entry::new(Kind::Problem, e).line());
            u.show_settings();
        });
    }
    with(|u| {
        u.restart_mic();
        if let Some(text) = first_task {
            set_text(u.c.task, &text);
            u.start();
        }
    });
    // Find or start the brain now, so the first task does not wait for it.
    let slot = with(|u| u.slot.clone()).expect("the window state was just set");
    let raw = hwnd.0 as isize;
    std::thread::spawn(move || {
        let said = slot.ensure().map(|(_, said)| said);
        let _ = tx.send(Msg::Brain(said));
        // SAFETY: wakes the window; a window that is gone just drops it.
        unsafe {
            let _ = PostMessageW(Some(HWND(raw as *mut c_void)), WM_WORKER, WPARAM(0), LPARAM(0));
        }
    });
    let mut msg = MSG::default();
    // SAFETY: the standard message loop of this thread's window.
    unsafe {
        while GetMessageW(&mut msg, None, 0, 0).0 > 0 {
            // Tab between controls, Enter for Start.
            if IsDialogMessageW(hwnd, &msg).as_bool() {
                continue;
            }
            let _ = TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
    }
    UI.with(|u| u.borrow_mut().take());
    0
}

fn create_window() -> Result<HWND, String> {
    let class = w!("FreefallGui");
    // SAFETY: registers this window's class and creates it on this thread.
    unsafe {
        let wc = WNDCLASSEXW {
            cbSize: std::mem::size_of::<WNDCLASSEXW>() as u32,
            style: CS_HREDRAW | CS_VREDRAW,
            lpfnWndProc: Some(wndproc),
            hInstance: hinstance(),
            hCursor: LoadCursorW(None, IDC_ARROW).unwrap_or_default(),
            hIcon: LoadIconW(None, IDI_APPLICATION).unwrap_or_default(),
            hbrBackground: HBRUSH((COLOR_WINDOW.0 + 1) as isize as *mut c_void),
            lpszClassName: class,
            ..Default::default()
        };
        if RegisterClassExW(&wc) == 0 {
            return Err("cannot register the window class".into());
        }
        CreateWindowExW(
            WS_EX_CONTROLPARENT,
            class,
            w!("Freefall Settings"),
            WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN,
            CW_USEDEFAULT,
            CW_USEDEFAULT,
            900,
            760,
            None,
            None,
            Some(hinstance()),
            None,
        )
        .map_err(|e| format!("cannot open the window: {e}"))
    }
}

fn controls(hwnd: HWND) -> Controls {
    let none = WINDOW_EX_STYLE(0);
    let tab = WS_TABSTOP.0;
    Controls {
        status: child(
            hwnd,
            w!("STATIC"),
            "",
            SS_LEFTNOWORDWRAP | SS_ENDELLIPSIS,
            none,
            ID_STATUS,
        ),
        task_label: child(hwnd, w!("STATIC"), "What should Freefall do?", 0, none, ID_TASK_LABEL),
        task: child(
            hwnd,
            w!("EDIT"),
            "",
            tab | ES_AUTOHSCROLL as u32,
            WS_EX_CLIENTEDGE,
            ID_TASK,
        ),
        mode_label: child(hwnd, w!("STATIC"), "Mode", 0, none, ID_MODE_LABEL),
        mode: child(
            hwnd,
            w!("COMBOBOX"),
            "",
            tab | CBS_DROPDOWNLIST as u32 | WS_VSCROLL.0,
            none,
            ID_MODE,
        ),
        private: child(
            hwnd,
            w!("BUTTON"),
            "Private mode: share only this app",
            tab | BS_AUTOCHECKBOX as u32,
            none,
            ID_PRIVATE,
        ),
        app: child(
            hwnd,
            w!("COMBOBOX"),
            "",
            tab | CBS_DROPDOWNLIST as u32 | WS_VSCROLL.0,
            none,
            ID_APP,
        ),
        refresh: child(hwnd, w!("BUTTON"), "Refresh", tab, none, ID_REFRESH),
        sharing: child(hwnd, w!("STATIC"), "", 0, none, ID_SHARING),
        start: child(
            hwnd,
            w!("BUTTON"),
            "Start",
            tab | BS_DEFPUSHBUTTON as u32,
            none,
            ID_START,
        ),
        stop: child(hwnd, w!("BUTTON"), "Stop", tab, none, ID_STOP),
        stop_hint: child(
            hwnd,
            w!("STATIC"),
            "Esc twice stops too, from any app.",
            0,
            none,
            ID_STOP_HINT,
        ),
        speed_label: child(hwnd, w!("STATIC"), "Mouse speed", 0, none, ID_SPEED_LABEL),
        speed: child(hwnd, w!("COMBOBOX"), "", tab | CBS_DROPDOWNLIST as u32, none, ID_SPEED),
        listen: child(
            hwnd,
            w!("BUTTON"),
            "Always listening",
            tab | BS_AUTOCHECKBOX as u32,
            none,
            ID_LISTEN,
        ),
        mic: child(
            hwnd,
            w!("COMBOBOX"),
            "",
            tab | CBS_DROPDOWNLIST as u32 | WS_VSCROLL.0,
            none,
            ID_MIC,
        ),
        quit: child(hwnd, w!("BUTTON"), "Quit Freefall", tab, none, ID_QUIT),
        spoken: child(
            hwnd,
            w!("BUTTON"),
            "Spoken replies (read aloud by lfm3-omni in Ollama, on this PC)",
            tab | BS_AUTOCHECKBOX as u32,
            none,
            ID_SPOKEN,
        ),
        log: child(
            hwnd,
            w!("EDIT"),
            "",
            WS_VSCROLL.0 | ES_MULTILINE as u32 | ES_READONLY as u32 | ES_AUTOVSCROLL as u32,
            WS_EX_CLIENTEDGE,
            ID_LOG,
        ),
    }
}
