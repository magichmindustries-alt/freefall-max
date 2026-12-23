//! The OS seams. Each client implements these for its platform; `fakes`
//! implements them for tests on any OS.

use crate::plan::PlannedEvent;
use crate::privacy::{AxNode, CapturePlan, ProcessProbe, TargetBinding, WindowInfo};
use crate::protocol::{AxElement, DisplayInfo, Mode, Point};

/// One encoded frame.
#[derive(Debug, Clone)]
pub struct Frame {
    pub jpeg: Vec<u8>,
    pub width: u32,
    pub height: u32,
    /// The process the pixels came from: Some(binding) for a Private-mode
    /// frame built only from that process's windows, None for full screen.
    pub owner: Option<TargetBinding>,
}

pub trait Capture {
    /// Re-read the display layout before bounds are used for a frame
    /// (#748). Default: no-op for backends that already read live
    /// coordinates (X11) or cannot change (portal snapshots). The session
    /// calls this at the top of every capture cycle.
    fn refresh(&mut self) {}
    fn displays(&self) -> Vec<DisplayInfo>;
    /// `[x, y, w, h]` of a display in global points.
    fn display_bounds(&self, display: u32) -> Option<[f64; 4]>;
    /// Top-level windows with their owning process (for Private mode).
    fn windows(&self) -> Vec<WindowInfo>;
    /// Capture what `plan` allows: its region, masked to `plan.keep` when set.
    /// Windows: Windows.Graphics.Capture (per window in Private mode).
    /// Linux: X11 per-window capture, or the ScreenCast portal on Wayland.
    fn grab(&mut self, display: u32, plan: &CapturePlan) -> Result<Frame, String>;
    /// Let go of a live capture until the next `grab`. The session calls it
    /// during a fast burst of clicks: while Windows.Graphics.Capture runs, a
    /// button press after a pointer jump waits for the next screen refresh
    /// (16 ms at 60 Hz), so a burst could never pass 60 clicks a second.
    fn pause(&mut self) {}
}

#[derive(Debug, Clone, PartialEq)]
pub enum AxAction {
    Press,
    Focus,
    Insert(String),
}

/// The app in front, its focused element and the pointer, read now.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Front {
    /// The front window's process.
    pub pid: u32,
    /// Its executable's file name without ".exe"; empty when unreadable.
    pub app: String,
    /// Its title.
    pub title: String,
    /// The other open windows as (app, title), topmost first, minimized ones
    /// too; None: this backend does not list them.
    pub windows: Option<Vec<(String, String)>>,
    /// The focused element in that app: role (as in element tables) and
    /// name. None: focus is unknown or in another process.
    pub focus: Option<(String, String)>,
    /// The pointer, in the coordinates of `DisplayInfo` origins.
    pub pointer: Point,
}

/// `Accessibility::at`.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Under {
    pub role: String,
    pub name: String,
    /// The window it is in, and that window's executable without ".exe".
    pub window: String,
    pub app: String,
    /// Its middle, when the words asked for are not at the point asked about.
    pub center: Option<(f64, f64)>,
}

/// `Accessibility::seen`: one thing in the front window that can be pressed
/// or typed in.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Seen {
    pub role: String,
    /// What a user reads on it, never a value.
    pub name: String,
    /// The middle of the part of it that shows, in global coordinates.
    pub center: (f64, f64),
    /// Whether a switch, a check box or a button that stays pressed is on.
    pub on: Option<bool>,
}

/// `Accessibility::find`: where words stand in the text with the focus.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct Place {
    /// The left end of the first letter and the right end of the last, half
    /// way up the line, in global coordinates.
    pub from: (f64, f64),
    pub to: (f64, f64),
    /// Whether a space stands just before and just after them.
    pub space_before: bool,
    pub space_after: bool,
}

pub trait Accessibility {
    /// What is in front now (`client.state`). None: this backend cannot
    /// tell, and the client sends no state.
    fn front(&mut self) -> Option<Front> {
        None
    }
    /// The bound target's accessibility tree, rects in pixels of the frame
    /// that shows `region` at `frame` size. Reads only that process.
    /// Windows: UI Automation. Linux: AT-SPI.
    fn tree(&mut self, target: TargetBinding, region: [f64; 4], frame: [u32; 2]) -> Result<Vec<AxNode>, String>;
    /// What is on the screen at a global point, or (None) what has keyboard
    /// focus: the name a user would read there. Asked only while the whole
    /// screen is shared. `words`: what the brain read there. When the point
    /// is on something else, this answers with the nearest element in that
    /// window that carries them, and its middle. None: this backend cannot tell.
    fn at(&mut self, _point: Option<(f64, f64)>, _words: Option<&str>) -> Option<Under> {
        None
    }
    /// What can be pressed or typed in, in the window in front and its open
    /// menus, by name. Asked only while the whole screen is shared. None:
    /// this backend cannot tell, or not in time.
    fn seen(&mut self) -> Option<Vec<Seen>> {
        None
    }
    /// `seen` answers here: the client says so (`ax.seen` in session.create).
    fn can_list_front(&self) -> bool {
        false
    }
    /// Where these words stand in the text that has keyboard focus, whole
    /// words only, first to last. Never the text itself.
    /// None: this backend cannot tell (no text there, or a password).
    fn find(&mut self, _words: &str) -> Option<Vec<Place>> {
        None
    }
    /// The text that has keyboard focus, line breaks as `\n`. None: there is
    /// none, it is a password, it is too long, or this backend cannot tell.
    fn text(&mut self) -> Option<String> {
        None
    }
    /// `find` answers here: the client says so (`ax.find` in session.create).
    fn can_find_words(&self) -> bool {
        false
    }
    /// `at` answers here: the client says so (`ax.at` in session.create).
    fn can_name_points(&self) -> bool {
        false
    }
    /// Act on an element without the pointer (invoke, focus, set value).
    /// Returns the `observed.via` value: ax-press, ax-focus, ax-insert, ax-value.
    fn act(&mut self, target: TargetBinding, element: &AxElement, action: &AxAction) -> Result<&'static str, String>;
}

pub trait Input {
    /// `input_backend` in session.create.
    fn name(&self) -> &'static str;
    /// Post events. Background mode delivers to `target` only (no pointer
    /// takeover); drive mode posts system input. Returns `observed.via`.
    fn post(
        &mut self,
        events: &[PlannedEvent],
        mode: Mode,
        target: Option<TargetBinding>,
    ) -> Result<&'static str, String>;
    /// It has a mouse and a keyboard of its own: the user's pointer and keys
    /// stay theirs, so what they do with them is no takeover (Esc twice still
    /// stops everything).
    fn own(&self) -> bool {
        false
    }
    /// Its own pointer, while that is the one to go by (`client.state`).
    fn pointer(&self) -> Option<Point> {
        None
    }
    /// Keys and buttons the agent holds down now (`plan::Held::names`). A
    /// backend that posts system input tracks them, leaves them out of its
    /// "user holds a modifier" check, and lets go of them in `release_all`.
    fn held(&self) -> Vec<String> {
        Vec::new()
    }
    /// Let go of everything the agent holds; returns what was released. The
    /// session calls it on Esc twice, user takeover, a failed post, `release
    /// all` and exit. A backend whose post fails part way through also
    /// releases before returning the error.
    fn release_all(&mut self) -> Result<Vec<String>, String> {
        Ok(Vec::new())
    }
    /// Let go as a stop does (Esc twice, takeover, a failed post, exit): a
    /// held mouse button first goes back to where it went down
    /// (`Held::let_go_events`), so the control it was dragged onto does not
    /// fire. Backends that hold a button override it.
    fn let_go(&mut self) -> Result<Vec<String>, String> {
        self.release_all()
    }
}

/// Every OS seam a client needs, boxed so the session is OS-neutral.
pub struct Backends {
    pub capture: Box<dyn Capture>,
    pub ax: Box<dyn Accessibility>,
    pub input: Box<dyn Input>,
    pub probe: Box<dyn ProcessProbe>,
}
