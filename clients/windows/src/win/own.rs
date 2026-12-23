//! Its own mouse and keyboard ([`crate::own`]): input that leaves the user's
//! pointer where it is and goes on while the user works.

use std::time::{Duration, Instant};

use freefall_client_core::backend::Input;
use freefall_client_core::lines::Button;
use freefall_client_core::plan::{Held, MouseSpeed, PlannedEvent};
use freefall_client_core::privacy::TargetBinding;
use freefall_client_core::protocol::{Mode, Point};
use windows::Win32::Foundation::{HWND, LPARAM, POINT, WPARAM};
use windows::Win32::Graphics::Gdi::ScreenToClient;
use windows::Win32::System::Com::{CLSCTX_INPROC_SERVER, CoCreateInstance};
use windows::Win32::System::Threading::{AttachThreadInput, GetCurrentThreadId};
use windows::Win32::UI::Accessibility::{
    CUIAutomation8, IUIAutomation, IUIAutomation2, IUIAutomationElement, IUIAutomationInvokePattern,
    IUIAutomationSelectionItemPattern, IUIAutomationTogglePattern, IUIAutomationTreeWalker, UIA_InvokePatternId,
    UIA_SelectionItemPatternId, UIA_TogglePatternId,
};
use windows::Win32::UI::Input::KeyboardAndMouse::{
    GetAsyncKeyState, GetKeyboardState, MAPVK_VK_TO_VSC, MapVirtualKeyW, SetKeyboardState, VK_LBUTTON, VK_MBUTTON,
    VK_RBUTTON,
};
use windows::Win32::UI::WindowsAndMessaging::{
    GA_ROOT, GA_ROOTOWNER, GUITHREADINFO, GWL_EXSTYLE, GetAncestor, GetCursorPos, GetForegroundWindow,
    GetGUIThreadInfo, GetWindowLongPtrW, GetWindowThreadProcessId, HTCAPTION, HTCLOSE, HTMAXBUTTON, HTMINBUTTON,
    IsIconic, IsWindow, IsWindowVisible, IsZoomed, PostMessageW, SC_CLOSE, SC_MAXIMIZE, SC_MINIMIZE, SC_RESTORE,
    SMTO_ABORTIFHUNG, SendMessageTimeoutW, SetForegroundWindow, WM_NCHITTEST, WM_SYSCOMMAND, WS_EX_NOACTIVATE,
    WindowFromPoint,
};

use super::input::{self, WinInput};
use super::{monitor, probe};
use crate::background::{self, Msg};
use crate::keys::{self, Vk};
use crate::own::{self, Route};
use crate::{uia, winlist};

const WM_MOUSEMOVE: u32 = 0x0200;
/// WM_xBUTTONDBLCLK comes two after its WM_xBUTTONDOWN.
const DOUBLE: u32 = 2;
/// The user typed or clicked this recently: they are at work in their window,
/// and a click in another one must not take the keyboard from them.
const AT_WORK: Duration = Duration::from_secs(4);
/// A drag inside a page: steps on the way and the time between them.
const DRAG_STEPS: u32 = 24;
const DRAG_STEP_MS: u64 = 6;

pub struct OwnInput {
    /// The real mouse and keyboard, for what nothing else reaches.
    win: WinInput,
    uia: Option<(IUIAutomation, IUIAutomationTreeWalker)>,
    /// Its pointer (global pixels), and where the user's was then.
    at: Option<(f64, f64)>,
    user_at: (i32, i32),
    /// The window it last clicked in, and the user's presses counted then.
    window: Option<HWND>,
    acted: u64,
    /// The page a button is held in with messages, and what is held there.
    drag: Option<HWND>,
    held: Held,
    /// Where the user's pointer was before a real drag took it.
    borrowed: Option<(i32, i32)>,
}

fn cursor() -> (i32, i32) {
    let mut p = POINT::default();
    // SAFETY: a plain read.
    unsafe {
        let _ = GetCursorPos(&mut p);
    }
    (p.x, p.y)
}

fn point(x: f64, y: f64) -> POINT {
    POINT {
        x: x.floor() as i32,
        y: y.floor() as i32,
    }
}

fn move_to((x, y): (i32, i32)) -> PlannedEvent {
    PlannedEvent::MouseMove {
        x: x as f64,
        y: y as f64,
    }
}

fn window_at(p: POINT) -> Option<HWND> {
    // SAFETY: a plain query.
    let h = unsafe { WindowFromPoint(p) };
    (!h.0.is_null()).then_some(h)
}

/// The window there that is not Freefall's own: its bar at the top lets
/// clicks through once it was told that one is coming, a moment later.
fn under_us(p: POINT) -> Result<HWND, String> {
    let end = Instant::now() + Duration::from_millis(250);
    loop {
        let h = window_at(p).ok_or("off_target_window")?;
        let mut pid = 0u32;
        // SAFETY: a plain query.
        unsafe { GetWindowThreadProcessId(h, Some(&mut pid)) };
        if pid != std::process::id() {
            return Ok(h);
        }
        if Instant::now() > end {
            return Err("off_target_window: Freefall's own bar is there".into());
        }
        std::thread::sleep(Duration::from_millis(5));
    }
}

fn root(h: HWND) -> HWND {
    // SAFETY: a plain query; a stale handle yields null.
    let r = unsafe { GetAncestor(h, GA_ROOT) };
    if r.0.is_null() { h } else { r }
}

/// The app window a popup or dialog belongs to.
fn owner(h: HWND) -> HWND {
    // SAFETY: as above.
    let r = unsafe { GetAncestor(h, GA_ROOTOWNER) };
    if r.0.is_null() { h } else { r }
}

fn front() -> HWND {
    // SAFETY: a plain read.
    unsafe { GetForegroundWindow() }
}

fn post(h: HWND, msg: u32, wparam: usize, lparam: isize) -> Result<(), String> {
    // SAFETY: PostMessageW copies the values; a stale handle fails.
    unsafe { PostMessageW(Some(h), msg, WPARAM(wparam), LPARAM(lparam)) }
        .map_err(|e| format!("input: this window takes no input from other apps ({e})"))
}

/// SendMessage that never waits longer than `ms`.
fn ask(h: HWND, msg: u32, wparam: usize, lparam: isize, ms: u32) -> Option<usize> {
    let mut out = 0usize;
    // SAFETY: bounded by its timeout; `out` outlives the call.
    let ok = unsafe {
        SendMessageTimeoutW(
            h,
            msg,
            WPARAM(wparam),
            LPARAM(lparam),
            SMTO_ABORTIFHUNG,
            ms,
            Some(&mut out),
        )
    };
    (ok.0 != 0).then_some(out)
}

fn client(h: HWND, p: POINT) -> isize {
    let mut c = p;
    // SAFETY: valid window and out pointer.
    unsafe {
        let _ = ScreenToClient(h, &mut c);
    }
    background::point_lparam(c.x, c.y)
}

/// The user holds a mouse button: a real click now would end their drag.
fn user_button_down() -> bool {
    [VK_LBUTTON, VK_RBUTTON, VK_MBUTTON]
        .iter()
        // SAFETY: only reads key state.
        .any(|vk| unsafe { GetAsyncKeyState(vk.0 as i32) } < 0)
}

fn wait_for_the_mouse() -> Result<(), String> {
    let end = Instant::now() + Duration::from_millis(1500);
    while user_button_down() {
        if Instant::now() > end {
            return Err("bad_command: the user is holding a mouse button; try again".into());
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    Ok(())
}

fn user_at_work() -> bool {
    monitor::since_user_input().is_some_and(|d| d < AT_WORK)
}

/// Bring a window to the front. Windows allows it to the process that made
/// the last input event: an empty one, which moves and presses nothing, counts.
fn raise(h: HWND) {
    input::empty_input();
    // SAFETY: a refusal changes nothing.
    unsafe {
        let _ = SetForegroundWindow(h);
    }
}

/// Bring a window to the front and see that it is there: a key for it must
/// not land in the user's window when Windows refuses.
fn bring(h: HWND) -> Result<(), String> {
    raise(h);
    let end = Instant::now() + Duration::from_millis(250);
    while owner(front()) != h {
        if Instant::now() > end {
            return Err("off_target_window: its window does not come to the front".into());
        }
        std::thread::sleep(Duration::from_millis(5));
    }
    Ok(())
}

/// The user was typing in `before` and the click brought its own window to
/// the front (browsers do that): put theirs back.
fn give_back(before: HWND, clicked: HWND) {
    if before.0.is_null() || owner(before) == owner(clicked) || !user_at_work() {
        return;
    }
    let end = Instant::now() + Duration::from_millis(150);
    while Instant::now() < end {
        if owner(front()) == owner(clicked) {
            raise(before);
            return;
        }
        std::thread::sleep(Duration::from_millis(5));
    }
}

impl OwnInput {
    pub fn new(speed: MouseSpeed) -> Self {
        OwnInput {
            win: WinInput::for_agent(speed),
            uia: None,
            at: None,
            user_at: cursor(),
            window: None,
            acted: 0,
            drag: None,
            held: Held::default(),
            borrowed: None,
        }
    }

    fn uia(&mut self) -> windows::core::Result<(IUIAutomation, IUIAutomationTreeWalker)> {
        if let Some(u) = &self.uia {
            return Ok(u.clone());
        }
        // SAFETY: an in-process COM object on this thread, with short timeouts.
        let made = unsafe {
            let uia: IUIAutomation2 = CoCreateInstance(&CUIAutomation8, None, CLSCTX_INPROC_SERVER)?;
            uia.SetConnectionTimeout(400)?;
            uia.SetTransactionTimeout(400)?;
            let uia: IUIAutomation = windows::core::Interface::cast(&uia)?;
            let walker = uia.ControlViewWalker()?;
            (uia, walker)
        };
        self.uia = Some(made.clone());
        Ok(made)
    }

    fn went_to(&mut self, x: f64, y: f64) {
        self.at = Some((x, y));
        self.user_at = cursor();
    }

    /// The window a click lands in takes its keys from now on, and comes to
    /// the front as after any click, unless the user is typing in another.
    fn enter(&mut self, h: HWND) {
        let (top, app) = (root(h), owner(h));
        self.acted = monitor::user_input_count();
        let class = probe::class_name(top);
        if winlist::is_shell_window(&class) || class == winlist::CORE_WINDOW_CLASS {
            self.window = None; // the taskbar or Start: what it opens takes the keys
            return;
        }
        self.window = Some(app);
        // SAFETY: a plain query.
        let quiet = unsafe { GetWindowLongPtrW(top, GWL_EXSTYLE) } as u32 & WS_EX_NOACTIVATE.0 != 0;
        if !quiet && owner(front()) != app && !user_at_work() {
            raise(app);
        }
    }

    fn click(&mut self, x: f64, y: f64, button: Button, n: u32) -> Result<&'static str, String> {
        let p = point(x, y);
        let h = under_us(p)?;
        self.went_to(x, y);
        let class = probe::class_name(h);
        if button == Button::Left && self.title_bar(h, p, n)? {
            return Ok("pid-events");
        }
        match own::route(&class, &probe::class_name(root(h))) {
            Route::Messages => {
                let before = front();
                self.enter(h);
                post_click(h, own::is_chromium(&class), p, button, n)?;
                give_back(before, h);
                Ok("pid-events")
            }
            Route::Element if button == Button::Left && n <= 2 && self.element_click(p, n) => {
                self.enter(h);
                Ok("ax-press")
            }
            _ => {
                self.real_click(p, button, n)?;
                self.enter(h);
                Ok("hid-events")
            }
        }
    }

    /// Minimize, maximize and close work through the window's own commands.
    fn title_bar(&mut self, h: HWND, p: POINT, n: u32) -> Result<bool, String> {
        if h != root(h) {
            return Ok(false);
        }
        let at = background::point_lparam(p.x, p.y);
        let Some(hit) = ask(h, WM_NCHITTEST, 0, at, 100) else {
            return Ok(false);
        };
        // SAFETY: a plain query.
        let zoomed = unsafe { IsZoomed(h) }.as_bool();
        let toggle = if zoomed { SC_RESTORE } else { SC_MAXIMIZE };
        let command = match hit as u32 {
            HTCLOSE => Some(SC_CLOSE),
            HTMINBUTTON => Some(SC_MINIMIZE),
            HTMAXBUTTON => Some(toggle),
            HTCAPTION if n == 2 => Some(toggle),
            HTCAPTION => None,
            _ => return Ok(false),
        };
        self.enter(h);
        if let Some(c) = command {
            post(h, WM_SYSCOMMAND, c as usize, at)?;
        }
        Ok(true)
    }

    /// Press the button, link or box under the point by its own action.
    /// False: it has none, so the click must be a real one.
    fn element_click(&mut self, p: POINT, n: u32) -> bool {
        let Ok((uia, walker)) = self.uia() else {
            return false;
        };
        // SAFETY: live reads and one action on the element under the point,
        // bounded by the client's timeouts.
        unsafe {
            let Ok(mut e) = uia.ElementFromPoint(p) else {
                return false;
            };
            for _ in 0..4 {
                if e.CurrentProcessId().is_ok_and(|pid| pid as u32 == std::process::id()) {
                    return false;
                }
                let role = uia::role(e.CurrentControlType().map(|c| c.0).unwrap_or_default());
                if matches!(role, "field" | "document" | "combobox" | "slider" | "window") {
                    return false;
                }
                if let Some(done) = press(&e, n) {
                    return done;
                }
                match walker.GetParentElement(&e) {
                    Ok(up) => e = up,
                    Err(_) => return false,
                }
            }
        }
        false
    }

    /// The pointer goes there, clicks and is back where the user had it, all
    /// in one call, so nothing of theirs comes in between.
    fn real_click(&mut self, p: POINT, button: Button, n: u32) -> Result<(), String> {
        wait_for_the_mouse()?;
        self.win.wait_for_the_keys()?;
        let mut events = vec![move_to((p.x, p.y))];
        for _ in 0..n {
            events.push(PlannedEvent::MouseDown { button });
            events.push(PlannedEvent::MouseUp { button });
        }
        events.push(move_to(cursor()));
        self.win.at_once(&events)
    }

    fn scroll(&mut self, x: f64, y: f64, dx: i64, dy: i64) -> Result<&'static str, String> {
        let p = point(x, y);
        let h = under_us(p)?;
        self.went_to(x, y);
        let wheel = PlannedEvent::Scroll { dx, dy };
        if own::route(&probe::class_name(h), &probe::class_name(root(h))) == Route::Messages {
            for m in background::messages(&[PlannedEvent::MouseMove { x, y }, wheel])? {
                if let Msg::Wheel { msg, delta, .. } = m {
                    let units = ((delta as u16) as usize) << 16;
                    post(h, msg, units, background::point_lparam(p.x, p.y))?;
                }
            }
            return Ok("pid-events");
        }
        wait_for_the_mouse()?;
        self.win.wait_for_the_keys()?;
        self.win.at_once(&[move_to((p.x, p.y)), wheel, move_to(cursor())])?;
        Ok("hid-events")
    }

    /// Moves, holds and drags. Inside a page they are messages; elsewhere the
    /// real pointer does them (a window being moved follows nothing else) and
    /// goes back to the user once the button is up.
    fn motion(&mut self, events: &[PlannedEvent]) -> Result<&'static str, String> {
        let first = events.iter().find_map(|e| match e {
            PlannedEvent::MouseMove { x, y } => Some((*x, *y)),
            _ => None,
        });
        let presses = events.iter().any(|e| matches!(e, PlannedEvent::MouseDown { .. }));
        if self.borrowed.is_none() {
            let mine = self.pointer().map(|p| (p.x, p.y));
            // `hold mouse` alone presses where its pointer is.
            let starts_pressed = matches!(events.first(), Some(PlannedEvent::MouseDown { .. }));
            let from = if starts_pressed { mine } else { first };
            let from = from.unwrap_or_else(|| {
                let (x, y) = cursor();
                (x as f64, y as f64)
            });
            let page = self
                .drag
                .or_else(|| window_at(point(from.0, from.1)).filter(|h| own::is_page(&probe::class_name(*h))));
            if let Some(h) = page {
                if starts_pressed {
                    self.went_to(from.0, from.1);
                }
                return self.page_motion(h, events);
            }
            if !presses {
                if let Some((x, y)) = first {
                    self.went_to(x, y); // nothing to press: only its own pointer goes
                }
                return Ok("pid-events");
            }
            wait_for_the_mouse()?;
            self.borrowed = Some(cursor());
            if starts_pressed {
                self.win.at_once(&[PlannedEvent::MouseMove { x: from.0, y: from.1 }])?;
            }
        }
        let done = self.win.post(events, Mode::Drive, None);
        for e in events {
            if let PlannedEvent::MouseMove { x, y } = e {
                self.at = Some((*x, *y));
            }
        }
        if done.is_err() || self.win.held().is_empty() {
            self.return_pointer();
        }
        done
    }

    fn return_pointer(&mut self) {
        if let Some(at) = self.borrowed.take() {
            let _ = self.win.at_once(&[move_to(at)]);
            self.user_at = cursor();
        }
    }

    fn page_motion(&mut self, h: HWND, events: &[PlannedEvent]) -> Result<&'static str, String> {
        for e in events {
            match e {
                PlannedEvent::MouseMove { x, y } => {
                    let (fx, fy) = self.at.unwrap_or((*x, *y));
                    let held = self.drag.is_some();
                    let steps = if held { DRAG_STEPS } else { 1 };
                    let buttons = if held { background::MK_LBUTTON } else { 0 };
                    for i in 1..=steps {
                        let t = i as f64 / steps as f64;
                        let p = point(fx + (x - fx) * t, fy + (y - fy) * t);
                        post(h, WM_MOUSEMOVE, buttons, client(h, p))?;
                        if held {
                            std::thread::sleep(Duration::from_millis(DRAG_STEP_MS));
                        }
                    }
                    self.went_to(*x, *y);
                }
                PlannedEvent::MouseDown { button } | PlannedEvent::MouseUp { button } => {
                    let (down, up, mk) = background::button_msgs(*button);
                    let (x, y) = self.at.ok_or("bad_command: no point for the click")?;
                    let at = client(h, point(x, y));
                    if matches!(e, PlannedEvent::MouseDown { .. }) {
                        self.enter(h);
                        self.drag = Some(h);
                        post(h, down, mk, at)?;
                    } else {
                        self.drag = None;
                        post(h, up, 0, at)?;
                    }
                }
                PlannedEvent::Sleep { ms } => std::thread::sleep(Duration::from_millis(*ms)),
                _ => {}
            }
            self.held.apply(e);
        }
        Ok("pid-events")
    }

    /// The window its keys go to when that is not the one in front. An error
    /// when that window is gone and the user is typing in another: these keys
    /// were never meant for theirs.
    fn behind(&mut self) -> Result<Option<HWND>, String> {
        let Some(own) = self.window else {
            return Ok(None);
        };
        // SAFETY: plain queries; a stale handle answers false.
        let open =
            unsafe { IsWindow(Some(own)).as_bool() && IsWindowVisible(own).as_bool() && !IsIconic(own).as_bool() };
        if !open {
            if self.acted != monitor::user_input_count() && user_at_work() {
                return Err("off_target_window: the window it worked in is gone".into());
            }
            self.window = None;
            return Ok(None);
        }
        let to_front = own::keys_go_to_front(
            Some(own.0 as isize),
            owner(front()).0 as isize,
            self.acted,
            monitor::user_input_count(),
        );
        Ok((!to_front).then_some(own))
    }

    fn keys(&mut self, events: &[PlannedEvent]) -> Result<&'static str, String> {
        if events
            .iter()
            .any(|e| matches!(e, PlannedEvent::KeyDown { key } if own::is_system_key(key)))
        {
            self.window = None;
        }
        let media = events
            .iter()
            .any(|e| matches!(e, PlannedEvent::KeyDown { key } if own::is_media_key(key)));
        // Keys it holds with the real keyboard go up there too.
        if !media
            && self.win.held().is_empty()
            && let Some(w) = self.behind()?
        {
            match post_keys(w, events) {
                Ok(via) => return Ok(via),
                Err(e) if e == IN_FRONT => {
                    // Only the real keyboard does this one: with that window
                    // in front for a moment, and never when it is not.
                    let before = front();
                    bring(w)?;
                    let done = self.win.post(events, Mode::Drive, None);
                    if self.win.held().is_empty() && owner(front()) == w && !before.0.is_null() {
                        raise(before);
                    }
                    return done;
                }
                Err(e) => return Err(e),
            }
        }
        self.win.post(events, Mode::Drive, None)
    }

    fn release(&mut self, back: bool) -> Result<Vec<String>, String> {
        let mut names = self.held.names();
        if let Some(h) = self.drag {
            let events = if back {
                self.held.let_go_events()
            } else {
                self.held.release_events()
            };
            let _ = self.page_motion(h, &events);
            self.drag = None;
        }
        self.held.clear();
        let real = if back {
            self.win.let_go()
        } else {
            self.win.release_all()
        };
        self.return_pointer();
        names.extend(real?);
        Ok(names)
    }
}

fn post_click(h: HWND, chromium: bool, p: POINT, button: Button, n: u32) -> Result<(), String> {
    let (down, up, mk) = background::button_msgs(button);
    let at = client(h, p);
    if chromium {
        post(h, WM_MOUSEMOVE, 0, at)?; // a page wants the pointer there first
    }
    for i in 0..n {
        // As Windows does for a real mouse: every second press is a double click.
        let msg = if i % 2 == 1 { down + DOUBLE } else { down };
        post(h, msg, mk, at)?;
        post(h, up, 0, at)?;
    }
    Ok(())
}

/// A press that took longer than the time given to it: it was done, or will be.
/// Pressing again would do it twice.
fn pressed(done: windows::core::Result<()>) -> bool {
    const UIA_E_TIMEOUT: i32 = 0x8013_1505_u32 as i32;
    const RPC_E_TIMEOUT: i32 = 0x8001_011F_u32 as i32;
    done.map_or_else(|e| matches!(e.code().0, UIA_E_TIMEOUT | RPC_E_TIMEOUT), |()| true)
}

/// One press of an element's own action. None: it has none, but the element
/// around it may; Some(false): only a real click does this.
fn press(e: &IUIAutomationElement, n: u32) -> Option<bool> {
    // SAFETY: pattern calls on a live element.
    unsafe {
        if e.CurrentIsEnabled().is_ok_and(|b| !b.as_bool()) {
            return Some(false);
        }
        if let Ok(p) = e.GetCurrentPatternAs::<IUIAutomationInvokePattern>(UIA_InvokePatternId) {
            // One click on a file selects it; its own action opens it.
            let file = e
                .GetCurrentPatternAs::<IUIAutomationSelectionItemPattern>(UIA_SelectionItemPatternId)
                .is_ok();
            if n == 1 && file {
                return Some(false);
            }
            return Some(pressed(p.Invoke()));
        }
        if n == 1
            && let Ok(p) = e.GetCurrentPatternAs::<IUIAutomationTogglePattern>(UIA_TogglePatternId)
        {
            return Some(pressed(p.Toggle()));
        }
        None
    }
}

/// `post_keys` cannot do it: the window must be in front.
const IN_FRONT: &str = "needs its window in front";

/// Type into a window that is not in front, while the user types in theirs.
fn post_keys(window: HWND, events: &[PlannedEvent]) -> Result<&'static str, String> {
    // Everything is worked out before the first message goes.
    enum Step {
        Chord(u16, Vec<u16>),
        Post(Msg),
    }
    let mut steps = Vec::new();
    let mut held: Vec<[u16; 2]> = Vec::new();
    for e in events {
        match e {
            PlannedEvent::KeyDown { key } | PlannedEvent::KeyUp { key } if background::is_modifier(key) => {
                let state = own::modifier_state(key).ok_or(IN_FRONT)?;
                held.retain(|h| *h != state);
                if matches!(e, PlannedEvent::KeyDown { .. }) {
                    held.push(state);
                }
            }
            PlannedEvent::KeyDown { key } if !held.is_empty() => match keys::virtual_key(key)? {
                Vk::Code(vk) => steps.push(Step::Chord(vk, held.concat())),
                Vk::NeedsLayout(_) => return Err(IN_FRONT.into()),
            },
            PlannedEvent::KeyUp { .. } if !held.is_empty() => {}
            _ => steps.extend(
                background::messages(std::slice::from_ref(e))?
                    .into_iter()
                    .map(Step::Post),
            ),
        }
    }
    if !held.is_empty() {
        return Err(IN_FRONT.into()); // a modifier that stays down is for the real keyboard
    }
    // SAFETY: a plain query.
    let thread = unsafe { GetWindowThreadProcessId(window, None) };
    let target = if own::is_chromium(&probe::class_name(window)) {
        window
    } else {
        // A shortcut is found in the app's own message loop, which a message
        // sent to one of its controls never goes through.
        if steps.iter().any(|s| matches!(s, Step::Chord(..))) {
            return Err(IN_FRONT.into());
        }
        let mut gui = GUITHREADINFO {
            cbSize: size_of::<GUITHREADINFO>() as u32,
            ..Default::default()
        };
        // SAFETY: a valid out pointer.
        match unsafe { GetGUIThreadInfo(thread, &mut gui) } {
            Ok(()) if !gui.hwndFocus.0.is_null() => gui.hwndFocus,
            _ => return Err(IN_FRONT.into()),
        }
    };
    let stops = monitor::escape_count();
    for s in steps {
        if monitor::escape_count() != stops {
            return Err("interrupted: stopped while typing".into());
        }
        match s {
            Step::Chord(vk, held) => chord(target, thread, vk, &held)?,
            Step::Post(Msg::Key { msg, vk }) => post(target, msg, vk as usize, key_lparam(msg, vk))?,
            Step::Post(Msg::Char { unit }) => post(target, background::WM_CHAR, unit as usize, 1)?,
            Step::Post(Msg::Sleep { ms }) => std::thread::sleep(Duration::from_millis(ms)),
            Step::Post(_) => {}
        }
    }
    Ok("pid-events")
}

fn key_lparam(msg: u32, vk: u16) -> isize {
    // SAFETY: a pure mapping call.
    let scan = unsafe { MapVirtualKeyW(vk as u32, MAPVK_VK_TO_VSC) };
    background::key_lparam(msg, scan, keys::EXTENDED_VKS.contains(&vk))
}

/// Ctrl+S to a window behind: the modifiers go into that window's own key
/// state for the time of the press, never onto the user's keyboard.
fn chord(target: HWND, thread: u32, vk: u16, held: &[u16]) -> Result<(), String> {
    // SAFETY: the threads are detached and the key state is put back before
    // returning; the buffers are the 256 bytes the calls require.
    unsafe {
        let me = GetCurrentThreadId();
        if !AttachThreadInput(me, thread, true).as_bool() {
            return Err("input: this window takes no shortcuts from other apps".into());
        }
        let mut old = [0u8; 256];
        let _ = GetKeyboardState(&mut old);
        let mut new = old;
        for h in held {
            new[*h as usize] = 0x80;
        }
        let _ = SetKeyboardState(&new);
        let (down, up) = (background::WM_KEYDOWN, background::WM_KEYUP);
        let took = ask(target, down, vk as usize, key_lparam(down, vk), 500);
        ask(target, up, vk as usize, key_lparam(up, vk), 500);
        let _ = SetKeyboardState(&old);
        let _ = AttachThreadInput(me, thread, false);
        took.map(|_| ())
            .ok_or_else(|| "input: this window did not take the shortcut".into())
    }
}

impl Input for OwnInput {
    fn name(&self) -> &'static str {
        "win32"
    }

    fn post(
        &mut self,
        events: &[PlannedEvent],
        mode: Mode,
        target: Option<TargetBinding>,
    ) -> Result<&'static str, String> {
        if probe::locked() {
            return Err("the PC is locked".into());
        }
        if mode != Mode::Drive || target.is_some() {
            return self.win.post(events, mode, target); // Background and Private mode as before
        }
        // A game takes only the real keyboard and mouse, and a click in it
        // must not move the pointer: that would turn the view.
        if own::is_game(&probe::class_name(front())) {
            self.window = None;
            return self.win.post(events, mode, None);
        }
        let free = self.drag.is_none() && self.borrowed.is_none();
        if free && let Some((x, y, button, n)) = own::as_click(events) {
            return self.click(x, y, button, n);
        }
        if let [PlannedEvent::MouseMove { x, y }, PlannedEvent::Scroll { dx, dy }] = events {
            return self.scroll(*x, *y, *dx, *dy);
        }
        if events.iter().any(|e| {
            matches!(
                e,
                PlannedEvent::MouseMove { .. } | PlannedEvent::MouseDown { .. } | PlannedEvent::MouseUp { .. }
            )
        }) {
            return self.motion(events);
        }
        self.keys(events)
    }

    fn own(&self) -> bool {
        true
    }

    /// Its pointer, until the user moves theirs: then "click" means there.
    fn pointer(&self) -> Option<Point> {
        self.at
            .filter(|_| cursor() == self.user_at)
            .map(|(x, y)| Point { x, y })
    }

    fn held(&self) -> Vec<String> {
        let mut names = self.win.held();
        names.extend(self.held.names());
        names
    }

    fn release_all(&mut self) -> Result<Vec<String>, String> {
        self.release(false)
    }

    fn let_go(&mut self) -> Result<Vec<String>, String> {
        self.release(true)
    }
}
