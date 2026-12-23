//! The overlay on screen: three layered windows, all topmost, never focused,
//! and hidden from screen capture (`WDA_EXCLUDEFROMCAPTURE`), so the model
//! never sees them in its frames.
//!
//! - the arrow: the model's own mouse pointer, flying where it clicks; the
//!   user's clicks go through it. The user's pointer is never this one;
//! - the ink: what the model draws (boxes, arrows, labels, cards); clicks
//!   go through it too;
//! - the voice orb at the top center with the arrow's cloud, its caption, the
//!   confirmation pill and the reply card under it. It takes the user's clicks but never
//!   focus; the agent's own clicks go through it.
//!
//! Every rule (timing, layout, what a click hits) is `overlay_model`'s; this
//! module only paints its frames and routes clicks. It lives on the UI
//! thread; the session's observer reaches it through the window's channel.

use std::cell::RefCell;
use std::ffi::c_void;
use std::time::Instant;

use freefall_client_core::draw::{Drawing, Shape};
use freefall_client_core::safety::EVENT_TAG;
use freefall_client_core::show::{Aim, Shown};
use windows::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, RECT, WPARAM};
use windows::Win32::Graphics::Gdi::{GetMonitorInfoW, MONITOR_DEFAULTTOPRIMARY, MONITORINFO, MonitorFromPoint};
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::UI::HiDpi::{GetDpiForMonitor, MDT_EFFECTIVE_DPI};
use windows::Win32::UI::WindowsAndMessaging::*;
use windows::core::{PCWSTR, w};

use crate::companion::{Companion, CompanionFrame, arrow_outline, cloud_outline, look, resting_point};
use crate::overlay_model::{Drawings, Hit, Mic, Mood, OrbLayout, Pace, Pending, REPLY_S, TopBar, orb, orb_home, wrap};
use crate::paint::{self, Canvas, Face, argb, rgba};

/// What a tap on the voice orb asks the app to do.
#[derive(Debug, Clone, PartialEq)]
pub enum Action {
    ToggleMic,
    Stop,
    Quit,
    Confirm { id: String, approved: bool },
}

const TIMER: usize = 7;
const FAST_MS: u32 = 16;
const SLOW_MS: u32 = 250;
/// Drawings in this color unless the model names one.
pub const INK_COLOR: [u8; 4] = [255, 92, 64, 255];

struct Overlay {
    cursor: HWND,
    ink: HWND,
    bar: HWND,
    epoch: Instant,
    comp: Companion,
    drawings: Drawings,
    top: TopBar,
    /// Drive mode: the agent's clicks land on the screen.
    drive: bool,
    layout: Option<OrbLayout>,
    /// The bar's pixels per DIP (its monitor's DPI / 96).
    scale: f64,
    /// The animation timer runs at FAST_MS.
    fast: bool,
    /// Paints less often while the agent clicks in a burst.
    pace: Pace,
    badge: [u8; 4],
    /// Put the three windows in order at the next paint, and when that was
    /// last done.
    restack: bool,
    stacked_at: f64,
    /// Where the orb's window is on screen: [left, top, right, bottom].
    bar_rect: [f64; 4],
    /// The agent aims under the orb: clicks pass through it until then.
    through_until: f64,
    through: bool,
}

/// The windows are put back on top this often (another topmost window may
/// have come over them).
const RESTACK_S: f64 = 1.0;
/// The orb lets clicks through this long after the agent aims under it.
const THROUGH_S: f64 = 1.0;

pub type OnAction = Box<dyn FnMut(Action)>;

thread_local! {
    static OVERLAY: RefCell<Option<Overlay>> = const { RefCell::new(None) };
    static ON_ACTION: RefCell<Option<OnAction>> = const { RefCell::new(None) };
}

fn with<R>(f: impl FnOnce(&mut Overlay) -> R) -> Option<R> {
    OVERLAY.with(|o| o.try_borrow_mut().ok()?.as_mut().map(f))
}

/// Tell the app, outside the overlay's borrow (the app may call back in).
fn act(a: Action) {
    let taken = ON_ACTION.with(|c| c.borrow_mut().take());
    if let Some(mut f) = taken {
        f(a);
        ON_ACTION.with(|c| {
            let mut slot = c.borrow_mut();
            if slot.is_none() {
                *slot = Some(f);
            }
        });
    }
}

fn hinstance() -> windows::Win32::Foundation::HINSTANCE {
    // SAFETY: this program's own module.
    unsafe { GetModuleHandleW(None) }.unwrap_or_default().into()
}

fn window(class: PCWSTR, ex: WINDOW_EX_STYLE) -> Result<HWND, String> {
    // SAFETY: a popup of this thread; the class was registered by `create`.
    let hwnd = unsafe {
        CreateWindowExW(
            ex | WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW,
            class,
            w!("Freefall"),
            WS_POPUP,
            0,
            0,
            1,
            1,
            None,
            None,
            Some(hinstance()),
            None,
        )
    }
    .map_err(|e| format!("cannot open the overlay: {e}"))?;
    // Never in a capture: the model sees the screen, not Freefall's marks.
    // SAFETY: our own window. Older Windows (before 10 2004) refuses; then
    // the overlay still works but shows in frames.
    // FREEFALL_OVERLAY_IN_CAPTURE=1 keeps it visible to screenshots, to
    // check how it looks; never set it for a real run.
    if std::env::var_os("FREEFALL_OVERLAY_IN_CAPTURE").is_none() {
        let _ = unsafe { SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE) };
    }
    Ok(hwnd)
}

/// Open the overlay's windows on this (the UI) thread. `on_action` hears the
/// top bar's clicks.
pub fn create(on_action: OnAction) -> Result<(), String> {
    paint::startup()?;
    // SAFETY: registering this thread's window classes.
    unsafe {
        let procs: [(PCWSTR, WNDPROC); 2] = [
            (w!("FreefallOverlay"), Some(overlay_proc)),
            (w!("FreefallBar"), Some(bar_proc)),
        ];
        for (name, proc_) in procs {
            let wc = WNDCLASSEXW {
                cbSize: size_of::<WNDCLASSEXW>() as u32,
                lpfnWndProc: proc_,
                hInstance: hinstance(),
                hCursor: LoadCursorW(None, IDC_ARROW).unwrap_or_default(),
                lpszClassName: name,
                ..Default::default()
            };
            RegisterClassExW(&wc);
        }
    }
    let through = WS_EX_TRANSPARENT; // clicks pass to what is under it
    let cursor = window(w!("FreefallOverlay"), through)?;
    let ink = window(w!("FreefallOverlay"), through)?;
    let bar_hwnd = window(w!("FreefallBar"), WINDOW_EX_STYLE(0))?;
    ON_ACTION.with(|c| *c.borrow_mut() = Some(on_action));
    OVERLAY.with(|o| {
        *o.borrow_mut() = Some(Overlay {
            cursor,
            ink,
            bar: bar_hwnd,
            epoch: Instant::now(),
            comp: Companion::new((0.0, 0.0)),
            drawings: Drawings::default(),
            top: TopBar::new(),
            drive: false,
            layout: None,
            scale: 1.0,
            fast: false,
            pace: Pace::default(),
            badge: look::BADGE,
            restack: true,
            stacked_at: 0.0,
            bar_rect: [0.0; 4],
            through_until: 0.0,
            through: false,
        })
    });
    repaint();
    // SAFETY: the bar's own timer.
    unsafe { SetTimer(Some(bar_hwnd), TIMER, SLOW_MS, None) };
    Ok(())
}

pub fn destroy() {
    if let Some(o) = OVERLAY.with(|o| o.borrow_mut().take()) {
        // SAFETY: our own windows.
        unsafe {
            let _ = DestroyWindow(o.cursor);
            let _ = DestroyWindow(o.ink);
            let _ = DestroyWindow(o.bar);
        }
    }
    ON_ACTION.with(|c| c.borrow_mut().take());
}

fn now(o: &Overlay) -> f64 {
    o.epoch.elapsed().as_secs_f64()
}

/// What the session showed.
pub fn show(s: Shown) {
    with(|o| {
        let t = now(o);
        match s {
            Shown::Aim { x, y, what } => {
                if matches!(what, Aim::Click { .. }) {
                    o.pace.click(t);
                }
                if o.drive && !matches!(what, Aim::Point { .. }) {
                    let b = o.bar_rect;
                    if x >= b[0] && x < b[2] && y >= b[1] && y < b[3] {
                        o.through_until = t + THROUGH_S;
                        set_through(o, true);
                    }
                }
                o.comp.aim((x, y), &what, t)
            }
            Shown::Keys(k) => o.comp.keys(&k, t),
            Shown::Label { label, detail } => {
                o.comp.set_mood(Mood::from_label(&label), t);
                if label != WAITING_LABEL {
                    // The brain has its answer (a spoken "yes" or "no", or
                    // the task ended): the confirmation is no longer open.
                    o.top.confirm = None;
                }
                o.top.set_label(label, detail);
            }
            Shown::Say(text) => o.top.reply = Some((text, t)),
            Shown::Confirm {
                id,
                summary,
                countdown_s,
            } => {
                o.top.confirm = Some(Pending {
                    id,
                    summary,
                    deadline: t + countdown_s.max(1.0),
                })
            }
            Shown::Draw(Drawing {
                shape: Shape::Answer { at: None, text },
                ..
            }) => o.top.reply = Some((plain(&text), t)),
            Shown::Draw(d) => {
                o.drawings.add(d, t);
            }
            Shown::Task { state, .. } => match state.as_str() {
                "done" => {
                    o.comp.set_mood(Mood::Done, t);
                    o.top.status = "Done".into();
                    o.top.detail = None;
                }
                "stopped" => {
                    o.comp.set_mood(Mood::Error, t);
                    o.top.status = "Stopped".into();
                    o.top.detail = None;
                }
                _ => {}
            },
            Shown::Later { .. } => {} // the window rings it (`later`)
            Shown::Stopped => {
                o.comp.hide();
                o.drawings.clear();
                o.top.confirm = None;
                o.top.status = "Stopped".into();
                o.top.detail = None;
            }
        }
    });
    wake();
}

pub fn set_mic(m: Mic) {
    // Already animating: the next frame shows it, at its own steady pace.
    let asleep = with(|o| {
        let same = o.top.mic == m;
        o.top.mic = m;
        !same && !o.fast
    });
    if asleep == Some(true) {
        wake();
    }
}

/// What was just heard, shown in the bar for a moment.
pub fn heard(text: &str) {
    with(|o| o.top.heard = Some((text.to_string(), now(o))));
    wake();
}

pub fn set_running(running: bool) {
    with(|o| {
        o.top.running = running;
        if running {
            // A new request: the last answer goes.
            o.top.reply = None;
            o.top.status = "Thinking".into();
            o.top.detail = None;
            let t = now(o);
            o.comp.set_mood(Mood::Thinking, t);
        } else {
            o.top.confirm = None;
            if o.top.status == "Thinking" || o.top.status == "Acting" {
                o.top.status = "Ready".into();
            }
            let t = now(o);
            if matches!(o.comp.mood, Mood::Thinking | Mood::Working | Mood::Paused) {
                o.comp.set_mood(Mood::Done, t);
            }
            if o.top.status == "Done" || o.top.status == "Stopped" {
                o.top.note = Some((o.top.status.clone(), t));
            }
            // Finished: back to rest on the orb.
            o.comp.go_home();
        }
    });
    wake();
}

pub fn set_status(status: &str) {
    with(|o| {
        o.top.status = status.to_string();
        o.top.detail = None;
    });
    wake();
}

/// Drive mode: the agent's clicks land on the screen, also under the orb.
pub fn set_drive(drive: bool) {
    with(|o| o.drive = drive);
}

/// The brain's label while a confirmation is open (`dispatch.ask`).
pub const WAITING_LABEL: &str = "Waiting for you";

pub fn set_badge_color(c: [u8; 4]) {
    with(|o| o.badge = c);
    wake();
}

/// Answer cards come as markdown; the reply card shows plain text.
fn plain(md: &str) -> String {
    md.lines()
        .map(|l| l.trim_start_matches(['#', ' ', '>']).replace("**", "").replace('`', ""))
        .collect::<Vec<_>>()
        .join("\n")
}

/// Something changed: paint now and animate.
fn wake() {
    repaint();
    // Set only when it is not running: set again at every click of a burst,
    // it would start over each time and never fire.
    let start = with(|o| (!std::mem::replace(&mut o.fast, true)).then_some(o.bar)).flatten();
    if let Some(h) = start {
        // SAFETY: the bar's timer, reset to the animation rate.
        unsafe { SetTimer(Some(h), TIMER, FAST_MS, None) };
    }
}

fn tick() {
    let (busy, expired, bar_hwnd) = match with(|o| {
        let t = now(o);
        let moving = o.comp.tick(t);
        let fading = o.drawings.tick(t);
        let expired = o.top.expired(t);
        let voice = o.top.tick_voice(t);
        if o.through && t >= o.through_until {
            set_through(o, false);
        }
        let live = voice
            || o.through
            || o.top.confirm.is_some()
            // The spinner on the orb, and the ring that pulses around the cloud.
            || o.top.running
            || matches!(o.comp.mood, Mood::Thinking | Mood::Paused)
            || o.top.heard.as_ref().is_some_and(|(_, h)| t - h < 3.5)
            || o.top.reply.as_ref().is_some_and(|(_, r)| t - r < REPLY_S + 0.5);
        (moving || fading || live, expired, o.bar)
    }) {
        Some(x) => x,
        None => return,
    };
    repaint();
    // A paint left out in a burst comes at a later tick.
    let busy = busy || with(|o| o.pace.behind()).unwrap_or(false);
    if let Some(p) = expired {
        // Nobody answered: a no. It asks only before what cannot be undone.
        act(Action::Confirm {
            id: p.id,
            approved: false,
        });
    }
    let fast = with(|o| std::mem::replace(&mut o.fast, busy)).unwrap_or(false);
    if fast != busy {
        // SAFETY: the bar's timer, at the rate the overlay needs now.
        unsafe { SetTimer(Some(bar_hwnd), TIMER, if busy { FAST_MS } else { SLOW_MS }, None) };
    }
}

fn repaint() {
    with(|o| {
        let t = now(o);
        if !o.pace.paint(t) {
            return;
        }
        paint_orb(o);
        paint_cursor(o);
        paint_ink(o);
        if o.restack || t - o.stacked_at >= RESTACK_S {
            o.restack = false;
            o.stacked_at = t;
            stack(o);
        }
    });
}

/// The order on screen: the cursor, the drawings, the orb, then everything
/// else. Each window goes right under the one before it, so the orb is never
/// over the cursor, not even for a moment: raising them one by one at every
/// frame made the cursor flicker on its orb.
fn stack(o: &Overlay) {
    let flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER;
    // SAFETY: our own windows; only their order changes.
    unsafe {
        let _ = SetWindowPos(o.cursor, Some(HWND_TOPMOST), 0, 0, 0, 0, flags);
        let _ = SetWindowPos(o.ink, Some(o.cursor), 0, 0, 0, 0, flags);
        let _ = SetWindowPos(o.bar, Some(o.ink), 0, 0, 0, 0, flags);
    }
}

/// Let clicks pass through the orb to what is under it, or take them again.
fn set_through(o: &mut Overlay, through: bool) {
    if o.through == through {
        return;
    }
    o.through = through;
    let bit = WS_EX_TRANSPARENT.0 as isize;
    // SAFETY: our own window's extended style; the other bits stay.
    unsafe {
        let ex = GetWindowLongPtrW(o.bar, GWL_EXSTYLE);
        SetWindowLongPtrW(o.bar, GWL_EXSTYLE, if through { ex | bit } else { ex & !bit });
    }
}

fn hide(h: HWND) {
    // SAFETY: our own window.
    unsafe {
        let _ = ShowWindow(h, SW_HIDE);
    }
}

/// Show a window that is hidden; true when it was (`stack` orders it then).
fn show_window(h: HWND) -> bool {
    // SAFETY: our own window, shown without taking focus.
    unsafe {
        if IsWindowVisible(h).as_bool() {
            return false;
        }
        let _ = ShowWindow(h, SW_SHOWNOACTIVATE);
    }
    true
}

/// The DPI scale at a screen point (its monitor's).
fn scale_at(x: f64, y: f64) -> f64 {
    let pt = POINT {
        x: x as i32,
        y: y as i32,
    };
    let (mut dx, mut dy) = (96u32, 96u32);
    // SAFETY: plain queries.
    unsafe {
        let mon = MonitorFromPoint(pt, windows::Win32::Graphics::Gdi::MONITOR_DEFAULTTONEAREST);
        let _ = GetDpiForMonitor(mon, MDT_EFFECTIVE_DPI, &mut dx, &mut dy);
    }
    dx.max(96) as f64 / 96.0
}

/// The arrow: dust behind it, the clicks it made, and what it types.
fn paint_cursor(o: &mut Overlay) {
    let t = now(o);
    let Some(f) = o.comp.frame(t) else {
        hide(o.cursor);
        return;
    };
    let s = scale_at(f.pos.0, f.pos.1);
    let r = look::R * s;
    let arrow = arrow_outline(f.pos, &f.morph, r);
    let label_w = f
        .badge
        .as_ref()
        .map_or(0.0, |b| 24.0 * s + 8.0 * s * b.chars().count() as f64);
    let mut pts: Vec<(f64, f64)> = arrow.clone();
    let around = |p: (f64, f64), rr: f64| [(p.0 - rr, p.1 - rr), (p.0 + rr, p.1 + rr)];
    for (p, _) in &f.puffs {
        pts.extend(around(*p, 14.0 * s));
    }
    for (p, rad, ..) in &f.ripples {
        pts.extend(around(*p, rad * s * 1.5 + 4.0 * s));
    }
    pts.extend(around(f.pos, 48.0 * s));
    pts.push((f.pos.0 + 44.0 * s + label_w, f.pos.1 + 72.0 * s));
    let x0 = pts.iter().map(|p| p.0).fold(f64::MAX, f64::min).floor() - 4.0;
    let y0 = pts.iter().map(|p| p.1).fold(f64::MAX, f64::min).floor() - 4.0;
    let x1 = pts.iter().map(|p| p.0).fold(f64::MIN, f64::max).ceil() + 4.0;
    let y1 = pts.iter().map(|p| p.1).fold(f64::MIN, f64::max).ceil() + 4.0;
    let Ok(c) = Canvas::new((x1 - x0) as i32, (y1 - y0) as i32) else {
        return;
    };
    draw_arrow(&c, &f, o.badge, (x0, y0), s);
    if c.present(o.cursor, (x0 as i32, y0 as i32)).is_ok() {
        o.restack |= show_window(o.cursor);
    }
}

/// The arrow on a canvas whose top-left is `origin` on screen, at DPI scale `s`.
pub fn draw_arrow(c: &Canvas, f: &CompanionFrame, badge: [u8; 4], origin: (f64, f64), s: f64) {
    let at = |p: &(f64, f64)| ((p.0 - origin.0) as f32, (p.1 - origin.1) as f32);
    let r = look::R * s;
    let arrow = arrow_outline(f.pos, &f.morph, r);
    let a = f.alpha;
    let out = f.morph.out;
    for (p, left) in &f.puffs {
        // It comes from behind the arrow's tail, not its tip.
        let q = at(&(p.0 + 9.0 * s, p.1 + 11.0 * s));
        let rr = ((2.0 + 6.0 * left) * s) as f32;
        c.fill_ellipse(q.0, q.1, rr, rr, rgba([255, 255, 255, 255], left * a * 0.75 * out));
        c.stroke_ellipse(q.0, q.1, rr, rr, (1.4 * s) as f32, rgba(badge, left * a * out));
    }
    for (hit, rad, ra, right) in &f.ripples {
        let color = if *right { [255, 176, 64, 255] } else { badge };
        let (rr, q) = ((*rad * s) as f32, at(hit));
        let col = rgba(color, ra * a);
        c.stroke_ellipse(q.0, q.1, rr, rr, (3.5 * s) as f32, col);
        // Sparks: a click you can hear with your eyes.
        for i in 0..8 {
            let w = i as f32 / 8.0 * std::f32::consts::TAU + 0.4;
            let (r0, r1) = (rr * 1.12 + 1.0, rr * 1.42 + 1.0);
            let line = [
                (q.0 + w.cos() * r0, q.1 + w.sin() * r0),
                (q.0 + w.cos() * r1, q.1 + w.sin() * r1),
            ];
            c.lines(&line, (2.6 * s) as f32, col, false, false);
        }
    }
    let ink: Vec<(f32, f32)> = arrow.iter().map(at).collect();
    let closed: Vec<(f32, f32)> = ink.iter().chain([&ink[0]]).copied().collect();
    let size = r as f32 * (1.0 + (look::OUT - 1.0) * out) as f32;
    if out > 0.0 {
        // Its shadow and a white edge: seen on any page.
        let off = |p: &(f32, f32)| (p.0 + 2.0 * s as f32, p.1 + 3.5 * s as f32);
        let shadow: Vec<(f32, f32)> = closed.iter().map(off).collect();
        c.lines(
            &shadow,
            size * 0.34,
            argb((60.0 * a * out) as u8, 0, 0, 0),
            false,
            false,
        );
        c.lines(&closed, size * 0.38, rgba([255, 255, 255, 255], a * out), false, false);
    }
    let body = rgba(look::INK, a);
    c.fill_polygon(&ink, body);
    // The same color stroked with round joins: rounded corners.
    c.lines(&closed, size * 0.2, body, false, false);
    if let Some(text) = &f.badge {
        let pos = at(&f.pos);
        let size = (12.0 * s) as f32;
        let (tw, _) = c.measure(text, size, Face::Bold);
        let by = 1.1 + 1.0 * out;
        let rect = [
            pos.0 + (r * by) as f32,
            pos.1 + (r * by) as f32,
            tw + 16.0 * s as f32,
            22.0 * s as f32,
        ];
        c.fill_round(rect, rect[3] / 2.0, argb((235.0 * a) as u8, 16, 14, 56));
        c.text(
            text,
            rect,
            size,
            Face::Bold,
            argb((255.0 * a) as u8, 255, 255, 255),
            true,
            false,
        );
    }
}

/// The arrow's cloud on the orb: it stays when the arrow leaves, and its ring
/// says how the model is.
pub fn draw_cloud(c: &Canvas, mood: Mood, badge: [u8; 4], center: (f32, f32), s: f64, t: f64) {
    let busy = matches!(mood, Mood::Thinking | Mood::Working | Mood::Paused);
    let breath = if busy { (t * 5.0).sin() } else { 0.0 };
    let r = look::R * s;
    let cloud = cloud_outline((center.0 as f64, center.1 as f64), r, breath);
    let poly = |dx: f64, dy: f64| -> Vec<(f32, f32)> {
        cloud.iter().map(|p| ((p.0 + dx) as f32, (p.1 + dy) as f32)).collect()
    };
    c.fill_polygon(&poly(1.5 * s, 2.5 * s), argb(70, 0, 0, 0));
    c.fill_polygon(&poly(0.0, 0.0), rgba(badge, 1.0));
    let ring = match mood {
        Mood::Thinking => Some([255, 255, 255, 200]),
        Mood::Paused => Some([255, 176, 64, 255]),
        Mood::Error => Some([240, 72, 72, 255]),
        Mood::Listening => Some([120, 230, 255, 255]),
        _ => None,
    };
    if let Some(rc) = ring {
        // Steady while it only listens: a pulse at rest reads as a flicker.
        let pulse = if busy { 0.7 + 0.3 * (t * 4.0).sin() } else { 0.9 };
        let rr = (r * 1.32) as f32;
        c.stroke_ellipse(center.0, center.1, rr, rr, (2.0 * s) as f32, rgba(rc, pulse));
    }
}

fn virtual_screen() -> [f64; 4] {
    // SAFETY: plain metrics.
    unsafe {
        [
            GetSystemMetrics(SM_XVIRTUALSCREEN) as f64,
            GetSystemMetrics(SM_YVIRTUALSCREEN) as f64,
            GetSystemMetrics(SM_CXVIRTUALSCREEN) as f64,
            GetSystemMetrics(SM_CYVIRTUALSCREEN) as f64,
        ]
    }
}

fn paint_ink(o: &mut Overlay) {
    let t = now(o);
    let Some(b) = o.drawings.bounds(t, 40.0) else {
        hide(o.ink);
        return;
    };
    let v = virtual_screen();
    let x0 = b[0].max(v[0]).floor();
    let y0 = b[1].max(v[1]).floor();
    let x1 = (b[0] + b[2]).min(v[0] + v[2]).ceil();
    let y1 = (b[1] + b[3]).min(v[1] + v[3]).ceil();
    if x1 <= x0 || y1 <= y0 {
        hide(o.ink);
        return;
    }
    let Ok(c) = Canvas::new((x1 - x0) as i32, (y1 - y0) as i32) else {
        return;
    };
    let s = scale_at(x0 + 1.0, y0 + 1.0) as f32;
    let at = |p: (f64, f64)| ((p.0 - x0) as f32, (p.1 - y0) as f32);
    for (d, a) in o.drawings.visible(t) {
        draw_shape(&c, d, a, s, &at);
    }
    if c.present(o.ink, (x0 as i32, y0 as i32)).is_ok() {
        o.restack |= show_window(o.ink);
    }
}

fn label_pill(c: &Canvas, text: &str, x: f32, y: f32, color: [u8; 4], a: f64, s: f32) {
    let size = 13.0 * s;
    let (tw, _) = c.measure(text, size, Face::Bold);
    let rect = [x, y, tw + 18.0 * s, 26.0 * s];
    c.fill_round(rect, 13.0 * s, rgba(color, a));
    c.text(text, rect, size, Face::Bold, rgba([255, 255, 255, 255], a), true, false);
}

fn card(c: &Canvas, text: &str, x: f32, y: f32, width: f32, a: f64, s: f32) {
    let lines = wrap(&plain(text), (width / (7.2 * s)) as usize, 14);
    let h = 20.0 * s + 20.0 * s * lines.len() as f32;
    let rect = [x, y, width, h];
    c.fill_round(
        [x + 2.0 * s, y + 3.0 * s, width, h],
        12.0 * s,
        argb((60.0 * a) as u8, 0, 0, 0),
    );
    c.fill_round(rect, 12.0 * s, argb((248.0 * a) as u8, 255, 255, 255));
    for (i, line) in lines.iter().enumerate() {
        let r = [
            x + 12.0 * s,
            y + 10.0 * s + 20.0 * s * i as f32,
            width - 24.0 * s,
            20.0 * s,
        ];
        c.text(
            line,
            r,
            14.0 * s,
            Face::Text,
            argb((255.0 * a) as u8, 24, 24, 32),
            false,
            false,
        );
    }
}

fn draw_shape(c: &Canvas, d: &Drawing, a: f64, s: f32, at: &dyn Fn((f64, f64)) -> (f32, f32)) {
    let color = d.color.unwrap_or(INK_COLOR);
    let w = d.width.map_or(4.0 * s, |w| w as f32 * s);
    let col = rgba(color, a);
    let label_at = |x: f32, y: f32| {
        if let Some(l) = &d.label {
            label_pill(c, l, x, (y - 32.0 * s).max(0.0), color, a, s);
        }
    };
    match &d.shape {
        Shape::Box(r) => {
            let (x, y) = at((r[0], r[1]));
            let rect = [x, y, r[2] as f32, r[3] as f32];
            c.fill_round(rect, 8.0 * s, rgba(color, a * 0.08));
            c.stroke_round(rect, 8.0 * s, w, col);
            label_at(x, y);
        }
        Shape::Circle { c: center, r } => {
            let (x, y) = at(*center);
            c.stroke_ellipse(x, y, *r as f32, *r as f32, w, col);
            label_at(x - *r as f32, y - *r as f32);
        }
        Shape::Ellipse(r) => {
            let (x, y) = at((r[0] + r[2] / 2.0, r[1] + r[3] / 2.0));
            c.stroke_ellipse(x, y, (r[2] / 2.0) as f32, (r[3] / 2.0) as f32, w, col);
            label_at(x - (r[2] / 2.0) as f32, y - (r[3] / 2.0) as f32);
        }
        Shape::Line { pts, arrow, straight } => {
            let p: Vec<(f32, f32)> = pts.iter().map(|q| at(*q)).collect();
            if *arrow && p.len() == 2 && !*straight {
                c.curved_arrow(p[0], p[1], w, col);
            } else {
                c.lines(&p, w, col, !*straight, *arrow);
            }
            if let Some(first) = p.first() {
                label_at(first.0, first.1);
            }
        }
        Shape::Ink { pts, marker } => {
            let p: Vec<(f32, f32)> = pts.iter().map(|q| at(*q)).collect();
            if *marker {
                c.lines(&p, w * 3.5, rgba(color, a * 0.35), true, false);
            } else {
                c.lines(&p, w, col, true, false);
            }
        }
        Shape::Step { k, at: p } => {
            let (x, y) = at(*p);
            let r = 14.0 * s;
            c.fill_ellipse(x, y, r, r, col);
            c.text(
                &k.to_string(),
                [x - r, y - r, 2.0 * r, 2.0 * r],
                14.0 * s,
                Face::Bold,
                rgba([255; 4], a),
                true,
                false,
            );
            if let Some(l) = &d.label {
                label_pill(c, l, x + r + 6.0 * s, y - 13.0 * s, color, a, s);
            }
        }
        Shape::Label { at: p, text } => {
            let (x, y) = at(*p);
            label_pill(c, text, x, y, color, a, s);
        }
        Shape::Text { at: p, text } => {
            let (x, y) = at(*p);
            let size = 18.0 * s;
            let (tw, th) = c.measure(text, size, Face::Bold);
            let r = [x, y, tw + 4.0, th + 4.0];
            c.text(
                text,
                [r[0] + 1.5 * s, r[1] + 1.5 * s, r[2], r[3]],
                size,
                Face::Bold,
                argb((150.0 * a) as u8, 0, 0, 0),
                false,
                false,
            );
            c.text(text, r, size, Face::Bold, col, false, false);
        }
        Shape::Card { at: p, text } => {
            let (x, y) = at(*p);
            card(c, text, x, y, 340.0 * s, a, s);
        }
        Shape::Answer { at: Some(p), text } => {
            let (x, y) = at(*p);
            card(c, text, x, y, 420.0 * s, a, s);
        }
        _ => {}
    }
}

/// The primary display's work area and DPI scale.
fn primary() -> (RECT, f64) {
    let mut mi = MONITORINFO {
        cbSize: size_of::<MONITORINFO>() as u32,
        ..Default::default()
    };
    let (mut dx, mut dy) = (96u32, 96u32);
    // SAFETY: plain queries.
    unsafe {
        let mon = MonitorFromPoint(POINT { x: 0, y: 0 }, MONITOR_DEFAULTTOPRIMARY);
        let _ = GetMonitorInfoW(mon, &mut mi);
        let _ = GetDpiForMonitor(mon, MDT_EFFECTIVE_DPI, &mut dx, &mut dy);
    }
    (mi.rcWork, dx.max(96) as f64 / 96.0)
}

const MIC_GLYPH: &str = "\u{E720}";

/// The voice orb at the top center: it shows it hears you (rays as loud
/// as your voice), and the model's cursor rests on it between tasks. Tap it
/// to stop a task (or, idle, to mute). Its caption, the confirmation pill
/// and the reply card stack below it.
fn paint_orb(o: &mut Overlay) {
    let t = now(o);
    let (work, s) = primary();
    o.scale = s;
    let sf = s as f32;
    let caption = o.top.caption(t);
    // Measure on a scratch canvas: GDI+ needs a surface to measure on.
    let Ok(probe) = Canvas::new(1, 1) else { return };
    let caption_w = caption
        .as_ref()
        .map_or(0.0, |c| probe.measure(c, 14.0 * sf, Face::Text).0 as f64 / s);
    drop(probe);
    let reply_lines = o
        .top
        .reply
        .as_ref()
        .filter(|(_, r)| t - r < REPLY_S)
        .map(|(txt, _)| wrap(txt, 52, 8))
        .unwrap_or_default();
    let l = o.top.orb_layout(caption_w, reply_lines.len(), t);
    let px = |r: [f64; 4]| {
        [
            (r[0] * s) as f32,
            (r[1] * s) as f32,
            (r[2] * s) as f32,
            (r[3] * s) as f32,
        ]
    };
    // An even width around a fixed middle: the orb stays on the same pixel
    // as captions of any width come and go under it.
    let half = (l.size.0 * s / 2.0).ceil() as i32;
    let (w, h) = (2 * half, (l.size.1 * s).ceil() as i32);
    let x = (work.left + work.right) / 2 - half;
    let y = work.top + (orb::TOP * s) as i32;
    // Where the cursor rests: centered on the orb.
    let home = orb_home(
        [work.left as f64, work.top as f64, work.right as f64, work.bottom as f64],
        s,
    );
    o.comp.set_home(resting_point(home, look::R * s));
    let Ok(c) = Canvas::new(w, h) else { return };
    let (cx, cy) = (half as f32, (l.center.1 * s) as f32);
    let r = (orb::R * s) as f32;
    let away = !o.comp.at_home(t);
    // Rays: the voice, as loud as it is (eased); short and still in silence.
    let level = o.top.voice;
    let heard = (level / 0.2).min(1.0);
    let listening = matches!(o.top.mic, Mic::Listening | Mic::Hearing(_));
    if listening {
        for i in 0..orb::RAYS {
            let a = i as f64 / orb::RAYS as f64 * std::f64::consts::TAU;
            let wave = 0.5 + 0.5 * (t * 7.0 + i as f64 * 1.7).sin();
            let len = (4.0 + 2.0 * heard + 22.0 * level * (0.4 + 0.6 * wave)) * s;
            let (r0, r1) = (orb::R * s + 6.0 * s, orb::R * s + 6.0 * s + len);
            let p0 = (cx + (a.cos() * r0) as f32, cy + (a.sin() * r0) as f32);
            let p1 = (cx + (a.cos() * r1) as f32, cy + (a.sin() * r1) as f32);
            let alpha = 0.35 + 0.55 * heard;
            c.lines(&[p0, p1], 3.0 * sf, rgba(o.badge, alpha), false, false);
        }
        if level > 0.0 {
            let glow = r + (10.0 + 10.0 * level as f32) * sf;
            c.fill_ellipse(cx, cy, glow, glow, rgba(o.badge, 0.22 * heard));
        }
    }
    // The orb: a soft shadow, then the disc.
    c.fill_ellipse(cx + 1.5 * sf, cy + 3.0 * sf, r, r, argb(80, 0, 0, 0));
    let disc = match &o.top.mic {
        Mic::Muted | Mic::Unavailable(_) => argb(240, 70, 70, 82),
        _ => rgba(look::INK, 0.96),
    };
    c.fill_ellipse(cx, cy, r, r, disc);
    c.stroke_ellipse(cx, cy, r, r, 2.0 * sf, rgba(o.badge, if listening { 0.9 } else { 0.4 }));
    draw_cloud(&c, o.comp.mood, o.badge, (cx, cy), s, t);
    let inner = [cx - r, cy - r, 2.0 * r, 2.0 * r];
    if o.top.running {
        // The arrow is out working: its empty cloud is the Stop button.
        if away {
            let q = 11.0 * sf;
            c.fill_round([cx - q / 2.0, cy - q / 2.0, q, q], 3.0 * sf, argb(255, 232, 64, 72));
        } else {
            // Thinking at home: a spinning arc.
            let a0 = t * 6.0;
            let pts: Vec<(f32, f32)> = (0..=16)
                .map(|i| {
                    let a = a0 + i as f64 / 16.0 * 4.2;
                    (
                        cx + (a.cos() * (r as f64 + 5.0 * s)) as f32,
                        cy + (a.sin() * (r as f64 + 5.0 * s)) as f32,
                    )
                })
                .collect();
            c.lines(&pts, 3.0 * sf, rgba([255, 255, 255, 255], 0.85), true, false);
        }
    } else if away {
        c.text(
            MIC_GLYPH,
            inner,
            14.0 * sf,
            Face::Icons,
            rgba(look::INK, 1.0),
            true,
            false,
        );
    }
    if matches!(o.top.mic, Mic::Muted | Mic::Unavailable(_)) {
        let d = r * 0.62;
        c.lines(
            &[(cx - d, cy - d), (cx + d, cy + d)],
            3.0 * sf,
            argb(255, 235, 90, 90),
            false,
            false,
        );
    }
    if let (Some(cap), Some(cr)) = (&caption, l.caption) {
        let rr = px(cr);
        let pill = [rr[0], rr[1] + 2.0 * sf, rr[2], rr[3] - 4.0 * sf];
        c.fill_round(pill, pill[3] / 2.0, argb(236, 20, 20, 28));
        c.text(cap, pill, 14.0 * sf, Face::Text, argb(255, 240, 240, 245), true, true);
    }
    if let (Some(p), Some(cr), Some(cancel), Some(now_b)) = (&o.top.confirm, l.confirm, l.cancel, l.now) {
        let r = px(cr);
        c.fill_round(r, 12.0 * sf, argb(242, 20, 20, 28));
        let n = o.top.countdown(t).unwrap_or(0);
        let label = format!("{}  {n}", p.summary);
        let cx = px(cancel);
        c.text(
            &label,
            [r[0] + 12.0 * sf, r[1], cx[0] - r[0] - 18.0 * sf, r[3]],
            13.0 * sf,
            Face::Text,
            argb(255, 240, 240, 245),
            false,
            false,
        );
        c.fill_round(cx, 8.0 * sf, argb(255, 72, 72, 84));
        c.text("No", cx, 12.0 * sf, Face::Bold, argb(255, 255, 255, 255), true, false);
        let nx = px(now_b);
        c.fill_round(nx, 8.0 * sf, rgba(o.badge, 1.0));
        c.text("Yes", nx, 12.0 * sf, Face::Bold, rgba(look::INK, 1.0), true, false);
    }
    if let (Some(rr), Some(close)) = (l.reply, l.close_reply) {
        let r = px(rr);
        c.fill_round(
            [r[0] + 2.0 * sf, r[1] + 3.0 * sf, r[2], r[3]],
            12.0 * sf,
            argb(50, 0, 0, 0),
        );
        c.fill_round(r, 12.0 * sf, argb(248, 255, 255, 255));
        for (i, line) in reply_lines.iter().enumerate() {
            let lr = [
                r[0] + 14.0 * sf,
                r[1] + 12.0 * sf + 20.0 * sf * i as f32,
                r[2] - 44.0 * sf,
                20.0 * sf,
            ];
            c.text(line, lr, 13.0 * sf, Face::Text, argb(255, 24, 24, 32), false, false);
        }
        let x = px(close);
        let (a0, b0) = (
            (x[0] + 6.0 * sf, x[1] + 6.0 * sf),
            (x[0] + x[2] - 6.0 * sf, x[1] + x[3] - 6.0 * sf),
        );
        c.lines(&[a0, b0], 1.6 * sf, argb(255, 110, 110, 120), false, false);
        c.lines(
            &[(b0.0, a0.1), (a0.0, b0.1)],
            1.6 * sf,
            argb(255, 110, 110, 120),
            false,
            false,
        );
    }
    if c.present(o.bar, (x, y)).is_ok() {
        o.restack |= show_window(o.bar);
        o.bar_rect = [x as f64, y as f64, (x + w) as f64, (y + h) as f64];
    }
    o.layout = Some(l);
}

fn hit_at(lparam: LPARAM) -> Option<Hit> {
    let x = (lparam.0 & 0xffff) as i16 as f64;
    let y = ((lparam.0 >> 16) & 0xffff) as i16 as f64;
    with(|o| {
        let l = o.layout.as_ref()?;
        o.top.orb_hit(l, x / o.scale, y / o.scale)
    })
    .flatten()
}

fn menu(hwnd: HWND) {
    let muted = with(|o| o.top.mic == Mic::Muted).unwrap_or(false);
    // SAFETY: a popup menu of this thread, destroyed after it returns.
    let picked = unsafe {
        let Ok(m) = CreatePopupMenu() else { return };
        let mic = if muted {
            w!("Unmute the microphone")
        } else {
            w!("Mute the microphone")
        };
        let _ = AppendMenuW(m, MF_STRING, 2, mic);
        let _ = AppendMenuW(m, MF_SEPARATOR, 0, PCWSTR::null());
        let _ = AppendMenuW(m, MF_STRING, 3, w!("Quit Freefall"));
        let mut pt = POINT::default();
        let _ = GetCursorPos(&mut pt);
        // A menu closes on a click elsewhere only if its owner is in front.
        let _ = SetForegroundWindow(hwnd);
        let id = TrackPopupMenu(m, TPM_RETURNCMD | TPM_RIGHTBUTTON, pt.x, pt.y, None, hwnd, None).0;
        let _ = DestroyMenu(m);
        id
    };
    match picked {
        2 => act(Action::ToggleMic),
        3 => act(Action::Quit),
        _ => {}
    }
}

extern "system" fn bar_proc(hwnd: HWND, msg: u32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    match msg {
        WM_MOUSEACTIVATE => LRESULT(MA_NOACTIVATE as isize),
        // The agent's own click: never a Stop, a mute or a "Now".
        // SAFETY: the extra info of the message being handled.
        WM_LBUTTONDOWN if unsafe { GetMessageExtraInfo() }.0 as i64 == EVENT_TAG => LRESULT(0),
        WM_LBUTTONDOWN => {
            let hit = hit_at(lparam);
            let pending = with(|o| o.top.confirm.clone()).flatten();
            let running = with(|o| o.top.running).unwrap_or(false);
            match hit {
                Some(Hit::Orb) if running => act(Action::Stop),
                Some(Hit::Orb) => act(Action::ToggleMic),
                Some(Hit::ConfirmCancel | Hit::ConfirmNow) => {
                    if let Some(p) = pending {
                        with(|o| o.top.confirm = None);
                        act(Action::Confirm {
                            id: p.id,
                            approved: hit == Some(Hit::ConfirmNow),
                        });
                        wake();
                    }
                }
                Some(Hit::CloseReply) => {
                    with(|o| o.top.reply = None);
                    wake();
                }
                None => {}
            }
            LRESULT(0)
        }
        WM_RBUTTONUP => {
            menu(hwnd);
            LRESULT(0)
        }
        WM_SETCURSOR => {
            let mut pt = POINT::default();
            // SAFETY: where the pointer is, in this window's coordinates.
            unsafe {
                let _ = GetCursorPos(&mut pt);
                let _ = windows::Win32::Graphics::Gdi::ScreenToClient(hwnd, &mut pt);
            }
            let lp = LPARAM(((pt.y as u16 as isize) << 16) | pt.x as u16 as isize);
            let cursor = if hit_at(lp).is_some() { IDC_HAND } else { IDC_ARROW };
            // SAFETY: a system cursor.
            unsafe {
                let _ = SetCursor(LoadCursorW(None, cursor).ok());
            }
            LRESULT(1)
        }
        WM_TIMER if wparam.0 == TIMER => {
            tick();
            LRESULT(0)
        }
        // SAFETY: everything else as Windows does it.
        _ => unsafe { DefWindowProcW(hwnd, msg, wparam, lparam) },
    }
}

extern "system" fn overlay_proc(hwnd: HWND, msg: u32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    match msg {
        WM_MOUSEACTIVATE => LRESULT(MA_NOACTIVATE as isize),
        // SAFETY: as Windows does it.
        _ => unsafe { DefWindowProcW(hwnd, msg, wparam, lparam) },
    }
}

/// For the window that drives it: the overlay's raw bar handle, to post to.
pub fn bar_handle() -> Option<*mut c_void> {
    with(|o| o.bar.0)
}
