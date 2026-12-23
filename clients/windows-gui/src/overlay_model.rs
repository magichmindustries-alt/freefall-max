//! What the overlay draws, frame by frame, without drawing it: the model's
//! cursor (the companion), the drawings, and the top bar. Pure and
//! OS-neutral, so every timing and layout rule is tested on any OS; the
//! Win32 side (`overlay`) only paints these frames.
//!
//! Times are seconds on one monotonic clock; points are global physical
//! pixels, the space input is posted in.

use freefall_client_core::draw::{Drawing, Shape};

/// The companion's states, as the brain's labels name them.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Mood {
    Idle,
    Listening,
    Thinking,
    Working,
    Paused,
    Done,
    Error,
}

impl Mood {
    /// The brain's `computer.label.updated` word to a mood.
    pub fn from_label(label: &str) -> Mood {
        match label.to_ascii_lowercase().as_str() {
            // Idle: "Dictating" types what is said, and needs no look of its own.
            "listening" | "dictating" => Mood::Listening,
            "thinking" | "planning" | "looking" | "reading" => Mood::Thinking,
            "acting" | "working" | "typing" | "clicking" | "moving" | "pointing" => Mood::Working,
            // "Waiting for you": a confirmation is open (the brain's `dispatch.ask`).
            "paused" | "waiting" | "waiting for you" | "confirm" => Mood::Paused,
            "done" | "finished" => Mood::Done,
            "error" | "failed" | "stopped" => Mood::Error,
            _ => Mood::Thinking,
        }
    }
}

/// Clicks closer together than this are a burst.
pub const BURST_S: f64 = 0.15;
/// During a burst the overlay is painted this often: 20 times a second.
pub const BURST_PAINT_S: f64 = 0.05;

/// When the overlay may paint. Every new picture of a window on top reaches
/// the screen at its next refresh, and a click right after it waits for that:
/// painted at every refresh, the overlay held a burst to one click a refresh
/// (60 a second). So during a burst it paints less often.
#[derive(Debug, Default, Clone, Copy)]
pub struct Pace {
    last_click: Option<f64>,
    run: u32,
    painted_at: Option<f64>,
    /// A paint was left out: what is on screen is not the latest.
    behind: bool,
}

impl Pace {
    /// The agent clicks at `now`.
    pub fn click(&mut self, now: f64) {
        self.run = if self.last_click.is_some_and(|t| now - t < BURST_S) {
            self.run + 1
        } else {
            0
        };
        self.last_click = Some(now);
    }

    /// The third click in a row and on, until they stop.
    pub fn bursting(&self, now: f64) -> bool {
        self.run >= 2 && self.last_click.is_some_and(|t| now - t < BURST_S)
    }

    /// Paint now? A no is made up for by a later paint (`behind`).
    pub fn paint(&mut self, now: f64) -> bool {
        let wait = self.bursting(now) && self.painted_at.is_some_and(|t| now - t < BURST_PAINT_S);
        self.behind = wait;
        if !wait {
            self.painted_at = Some(now);
        }
        !wait
    }

    pub fn behind(&self) -> bool {
        self.behind
    }
}

/// A drawing on screen.
#[derive(Debug, Clone, PartialEq)]
struct Drawn {
    d: Drawing,
    born: f64,
}

pub const DRAWING_S: f64 = 6.0;
pub const FADE_S: f64 = 0.6;
pub const MAX_DRAWINGS: usize = 24;
pub const MAX_KEPT: usize = 8;

#[derive(Debug, Clone, Default, PartialEq)]
pub struct Drawings {
    items: Vec<Drawn>,
}

fn rect_of(shape: &Shape) -> Option<[f64; 4]> {
    let union = |pts: &[(f64, f64)]| {
        let (mut x0, mut y0, mut x1, mut y1) = (f64::MAX, f64::MAX, f64::MIN, f64::MIN);
        for (x, y) in pts {
            x0 = x0.min(*x);
            y0 = y0.min(*y);
            x1 = x1.max(*x);
            y1 = y1.max(*y);
        }
        [x0, y0, x1 - x0, y1 - y0]
    };
    Some(match shape {
        Shape::Box(r) | Shape::Ellipse(r) => *r,
        Shape::Circle { c, r } => [c.0 - r, c.1 - r, 2.0 * r, 2.0 * r],
        Shape::Line { pts, .. } | Shape::Ink { pts, .. } => union(pts),
        Shape::Step { at, .. } => [at.0 - 16.0, at.1 - 16.0, 32.0, 32.0],
        // Text: a generous guess, the painter clips nothing it measures.
        Shape::Label { at, text } | Shape::Text { at, text } => {
            [at.0, at.1 - 4.0, 12.0 + 9.0 * text.chars().count() as f64, 32.0]
        }
        Shape::Card { at, text } => [
            at.0,
            at.1,
            360.0,
            40.0 + 22.0 * text.lines().count() as f64 + text.len() as f64 / 2.0,
        ],
        Shape::Answer { at: Some(at), text } => [at.0, at.1, 440.0, 60.0 + text.len() as f64 / 1.5],
        Shape::Answer { at: None, .. }
        | Shape::Point { .. }
        | Shape::EraseId(_)
        | Shape::EraseRect(_)
        | Shape::Clear => {
            return None;
        }
    })
}

fn overlaps(a: [f64; 4], b: [f64; 4]) -> bool {
    a[0] < b[0] + b[2] && b[0] < a[0] + a[2] && a[1] < b[1] + b[3] && b[1] < a[1] + a[3]
}

impl Drawings {
    /// Add a drawing, or apply an erase or clear. Returns true when what is
    /// shown changed.
    pub fn add(&mut self, d: Drawing, now: f64) -> bool {
        match &d.shape {
            Shape::Clear => {
                let had = !self.items.is_empty();
                self.items.clear();
                return had;
            }
            Shape::EraseId(id) => {
                let before = self.items.len();
                self.items.retain(|i| i.d.id.as_deref() != Some(id));
                return self.items.len() != before;
            }
            Shape::EraseRect(r) => {
                let before = self.items.len();
                self.items
                    .retain(|i| !rect_of(&i.d.shape).is_some_and(|b| overlaps(b, *r)));
                return self.items.len() != before;
            }
            Shape::Point { .. } => return false, // the companion shows those
            _ => {}
        }
        if let Some(id) = &d.id {
            self.items.retain(|i| i.d.id.as_deref() != Some(id));
        }
        // Over the limits: the oldest drawing that is not kept goes first,
        // and past MAX_KEPT the oldest kept one.
        if d.keep
            && self.items.iter().filter(|i| i.d.keep).count() >= MAX_KEPT
            && let Some(i) = self.items.iter().position(|i| i.d.keep)
        {
            self.items.remove(i);
        }
        if self.items.len() >= MAX_DRAWINGS {
            let i = self.items.iter().position(|i| !i.d.keep).unwrap_or(0);
            self.items.remove(i);
        }
        self.items.push(Drawn { d, born: now });
        true
    }

    fn alpha(item: &Drawn, now: f64) -> f64 {
        if item.d.keep {
            return 1.0;
        }
        let age = now - item.born;
        let fade_in = (age / 0.15).clamp(0.0, 1.0);
        let fade_out = (1.0 - (age - DRAWING_S) / FADE_S).clamp(0.0, 1.0);
        fade_in.min(fade_out)
    }

    /// Forget drawings that have faded. True while any is fading in or out
    /// (the window repaints then).
    pub fn tick(&mut self, now: f64) -> bool {
        self.items.retain(|i| i.d.keep || now - i.born < DRAWING_S + FADE_S);
        self.items.iter().any(|i| {
            let a = Self::alpha(i, now);
            a > 0.0 && a < 1.0
        })
    }

    /// What to paint now, oldest first, with its alpha.
    pub fn visible(&self, now: f64) -> Vec<(&Drawing, f64)> {
        self.items
            .iter()
            .map(|i| (&i.d, Self::alpha(i, now)))
            .filter(|(_, a)| *a > 0.0)
            .collect()
    }

    /// The area all drawings cover, with `margin` for strokes and labels;
    /// None when nothing is shown. Answer cards without a place are the top
    /// bar's, not counted here.
    pub fn bounds(&self, now: f64, margin: f64) -> Option<[f64; 4]> {
        let rects: Vec<[f64; 4]> = self
            .visible(now)
            .iter()
            .filter_map(|(d, _)| rect_of(&d.shape))
            .collect();
        if rects.is_empty() {
            return None;
        }
        let x0 = rects.iter().map(|r| r[0]).fold(f64::MAX, f64::min) - margin;
        let y0 = rects.iter().map(|r| r[1]).fold(f64::MAX, f64::min) - margin;
        let x1 = rects.iter().map(|r| r[0] + r[2]).fold(f64::MIN, f64::max) + margin;
        let y1 = rects.iter().map(|r| r[1] + r[3]).fold(f64::MIN, f64::max) + margin;
        Some([x0, y0, x1 - x0, y1 - y0])
    }

    /// Answer cards that have no place: the top bar shows them under itself.
    pub fn unplaced_answers(&self, now: f64) -> Vec<(String, f64)> {
        self.items
            .iter()
            .filter_map(|i| match &i.d.shape {
                Shape::Answer { at: None, text } => Some((text.clone(), Self::alpha(i, now))),
                _ => None,
            })
            .filter(|(_, a)| *a > 0.0)
            .collect()
    }

    pub fn is_empty(&self) -> bool {
        self.items.is_empty()
    }

    /// One Esc clears every drawing (the user's own clear).
    pub fn clear(&mut self) {
        self.items.clear();
    }
}

/// The microphone, as the top bar shows it.
#[derive(Debug, Clone, PartialEq)]
pub enum Mic {
    /// The user turned listening off.
    Muted,
    /// Listening, nothing heard now.
    Listening,
    /// Speech heard now, at this level (0..1).
    Hearing(f64),
    /// Not available, and why (no microphone, no speech model).
    Unavailable(String),
}

/// Something in the top bar a click lands on.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Hit {
    /// The voice orb: Stop while a task runs, else mute or unmute.
    Orb,
    ConfirmCancel,
    ConfirmNow,
    CloseReply,
}

/// A confirmation waiting on the user.
#[derive(Debug, Clone, PartialEq)]
pub struct Pending {
    pub id: String,
    pub summary: String,
    pub deadline: f64,
}

/// An answer stays this long (or until closed, or the next request): a
/// model on this computer may take a while to finish after answering.
pub const REPLY_S: f64 = 45.0;

#[derive(Debug, Clone, PartialEq)]
pub struct TopBar {
    pub mic: Mic,
    pub status: String,
    pub detail: Option<String>,
    /// A task is running: Stop shows.
    pub running: bool,
    pub confirm: Option<Pending>,
    /// The last written reply and when it came.
    pub reply: Option<(String, f64)>,
    /// What the user just said, as heard (shown briefly).
    pub heard: Option<(String, f64)>,
    /// A short note after a task ("Done", "Stopped"), shown briefly.
    pub note: Option<(String, f64)>,
    /// Dictation is on: what is said is typed (the brain's idle status
    /// "Dictating", until "Listening").
    pub dictating: bool,
    /// The voice as the orb shows it (0..1): eased toward the microphone's
    /// level, so it swells and settles instead of flashing on and off.
    pub voice: f64,
    /// When `voice` was last eased.
    voice_at: f64,
}

/// How fast the shown voice rises and falls (time constants, seconds).
const VOICE_RISE_S: f64 = 0.05;
const VOICE_FALL_S: f64 = 0.25;

/// The voice orb's geometry in device-independent pixels (scaled by DPI
/// when painted). The orb sits at the top center of the primary display;
/// its caption, the confirmation pill and the reply card stack below it.
pub mod orb {
    /// The orb's square, with room for its sound rays.
    pub const BOX: f64 = 112.0;
    pub const R: f64 = 26.0;
    /// Rays from just outside the orb, as long as the voice is loud.
    pub const RAYS: usize = 18;
    pub const GAP: f64 = 6.0;
    pub const CAPTION_H: f64 = 30.0;
    pub const CAPTION_MAX_W: f64 = 520.0;
    pub const CONFIRM_W: f64 = 360.0;
    pub const CONFIRM_H: f64 = 44.0;
    pub const REPLY_W: f64 = 420.0;
    /// Below the work area's top (the box already leaves room for the rays).
    pub const TOP: f64 = 0.0;
    pub const PAD: f64 = 8.0;
}

/// Where each part of the orb window is, for painting and for clicks.
#[derive(Debug, Clone, PartialEq)]
pub struct OrbLayout {
    pub size: (f64, f64),
    pub center: (f64, f64),
    pub caption: Option<[f64; 4]>,
    pub confirm: Option<[f64; 4]>,
    pub cancel: Option<[f64; 4]>,
    pub now: Option<[f64; 4]>,
    pub reply: Option<[f64; 4]>,
    pub close_reply: Option<[f64; 4]>,
}

fn inside(r: Option<[f64; 4]>, x: f64, y: f64) -> bool {
    r.is_some_and(|r| x >= r[0] && x < r[0] + r[2] && y >= r[1] && y < r[1] + r[3])
}

/// The orb's center on screen: top center of the work area
/// `[left, top, right, bottom]` at DPI `scale`. The cursor rests here.
pub fn orb_home(work: [f64; 4], scale: f64) -> (f64, f64) {
    ((work[0] + work[2]) / 2.0, work[1] + (orb::TOP + orb::BOX / 2.0) * scale)
}

/// The brain's idle status while dictation is on.
pub const DICTATING: &str = "Dictating";
/// The caption under the orb meanwhile.
pub const DICTATING_CAPTION: &str = "Dictating \u{00b7} say \u{201c}stop dictation\u{201d}";

impl TopBar {
    pub fn new() -> Self {
        TopBar {
            mic: Mic::Listening,
            status: "Ready".into(),
            detail: None,
            running: false,
            confirm: None,
            reply: None,
            heard: None,
            note: None,
            dictating: false,
            voice: 0.0,
            voice_at: 0.0,
        }
    }

    /// Ease the shown voice toward the microphone's level. True while it
    /// still moves.
    pub fn tick_voice(&mut self, now: f64) -> bool {
        let level = match self.mic {
            Mic::Hearing(l) => l.clamp(0.0, 1.0),
            _ => 0.0,
        };
        // A long gap (the timer was slow) counts as one ordinary frame, so
        // it still starts softly.
        let dt = (now - self.voice_at).clamp(0.0, 0.05);
        self.voice_at = now;
        let tau = if level > self.voice { VOICE_RISE_S } else { VOICE_FALL_S };
        self.voice += (level - self.voice) * (1.0 - (-dt / tau).exp());
        if level == 0.0 && self.voice < 0.01 {
            self.voice = 0.0;
        }
        self.voice > 0.0 || level > 0.0
    }

    /// The brain's status word: "Dictating" turns dictation on for the orb,
    /// "Listening" (idle) off; a task's own words leave it as it is.
    pub fn set_label(&mut self, label: String, detail: Option<String>) {
        match label.as_str() {
            DICTATING => self.dictating = true,
            "Listening" => self.dictating = false,
            _ => {}
        }
        self.status = label;
        self.detail = detail;
    }

    /// The status text (the step, else the status word, else what was just heard).
    pub fn text(&self, now: f64) -> String {
        if let Some((h, t)) = &self.heard
            && now - t < 3.0
        {
            return format!("\u{201c}{h}\u{201d}");
        }
        match &self.detail {
            Some(d) if !d.is_empty() => d.clone(),
            _ => self.status.clone(),
        }
    }

    /// The caption under the orb, when there is something to say: what was
    /// just heard, the step while a task runs, a note after it, why the
    /// microphone is not available, or that dictation is on. Idle and quiet:
    /// nothing.
    pub fn caption(&self, now: f64) -> Option<String> {
        if let Some((h, t)) = &self.heard
            && now - t < 3.0
        {
            return Some(format!("\u{201c}{h}\u{201d}"));
        }
        if self.running {
            return Some(self.text(now));
        }
        if let Some((n, t)) = &self.note
            && now - t < 3.0
        {
            return Some(n.clone());
        }
        match &self.mic {
            Mic::Unavailable(why) => Some(why.clone()),
            _ if self.dictating => Some(DICTATING_CAPTION.into()),
            _ => None,
        }
    }

    /// The layout for a caption `caption_w` wide (as measured; 0: none) and a
    /// reply `reply_lines` lines tall (0: none).
    pub fn orb_layout(&self, caption_w: f64, reply_lines: usize, now: f64) -> OrbLayout {
        use orb::*;
        let caption_shown = caption_w > 0.0;
        let cw = (caption_w + 2.0 * 14.0).min(CAPTION_MAX_W);
        let reply_shown = self.reply.as_ref().is_some_and(|(_, t)| now - t < REPLY_S) && reply_lines > 0;
        let reply_h = 24.0 + 20.0 * reply_lines as f64;
        let mut w = BOX;
        if caption_shown {
            w = w.max(cw);
        }
        if self.confirm.is_some() {
            w = w.max(CONFIRM_W);
        }
        if reply_shown {
            w = w.max(REPLY_W);
        }
        // The orb never moves in its window: the rest comes and goes below.
        let center = (w / 2.0, BOX / 2.0);
        let mut y = BOX;
        let caption = caption_shown.then(|| {
            let r = [(w - cw) / 2.0, y, cw, CAPTION_H];
            y += CAPTION_H + GAP;
            r
        });
        let (confirm, cancel, now_b) = if self.confirm.is_some() {
            let c = [(w - CONFIRM_W) / 2.0, y, CONFIRM_W, CONFIRM_H];
            y += CONFIRM_H + GAP;
            let bw = 64.0;
            let now_b = [c[0] + CONFIRM_W - PAD - bw, c[1] + 8.0, bw, CONFIRM_H - 16.0];
            let cancel_b = [now_b[0] - PAD - bw, c[1] + 8.0, bw, CONFIRM_H - 16.0];
            (Some(c), Some(cancel_b), Some(now_b))
        } else {
            (None, None, None)
        };
        let (reply, close_reply) = if reply_shown {
            let r = [(w - REPLY_W) / 2.0, y, REPLY_W, reply_h];
            y += reply_h + GAP;
            (Some(r), Some([r[0] + REPLY_W - 24.0, r[1] + 4.0, 20.0, 20.0]))
        } else {
            (None, None)
        };
        OrbLayout {
            size: (w, y),
            center,
            caption,
            confirm,
            cancel,
            now: now_b,
            reply,
            close_reply,
        }
    }

    pub fn orb_hit(&self, l: &OrbLayout, x: f64, y: f64) -> Option<Hit> {
        let (dx, dy) = (x - l.center.0, y - l.center.1);
        if dx.hypot(dy) <= orb::R + 10.0 {
            return Some(Hit::Orb);
        }
        [
            (l.cancel, Hit::ConfirmCancel),
            (l.now, Hit::ConfirmNow),
            (l.close_reply, Hit::CloseReply),
        ]
        .into_iter()
        .find(|(r, _)| inside(*r, x, y))
        .map(|(_, h)| h)
    }

    /// Seconds left on the confirmation; None without one.
    pub fn countdown(&self, now: f64) -> Option<u64> {
        self.confirm.as_ref().map(|p| (p.deadline - now).max(0.0).ceil() as u64)
    }

    /// The confirmation whose countdown ran out with no answer: refused. It
    /// asks only before what cannot be undone (an email, a payment).
    pub fn expired(&mut self, now: f64) -> Option<Pending> {
        if self.confirm.as_ref().is_some_and(|p| now >= p.deadline) {
            return self.confirm.take();
        }
        None
    }
}

impl Default for TopBar {
    fn default() -> Self {
        TopBar::new()
    }
}

/// Wrap `text` to lines of at most `width` characters (the reply card).
/// Breaks at spaces; a word longer than a line is cut.
pub fn wrap(text: &str, width: usize, max_lines: usize) -> Vec<String> {
    let mut lines = Vec::new();
    for para in text.lines() {
        let mut line = String::new();
        for word in para.split_whitespace() {
            let mut word = word.to_string();
            while word.chars().count() > width {
                let head: String = word.chars().take(width).collect();
                word = word.chars().skip(width).collect();
                if !line.is_empty() {
                    lines.push(std::mem::take(&mut line));
                }
                lines.push(head);
            }
            if line.chars().count() + word.chars().count() + usize::from(!line.is_empty()) > width {
                lines.push(std::mem::take(&mut line));
            }
            if !line.is_empty() {
                line.push(' ');
            }
            line.push_str(&word);
        }
        lines.push(line);
    }
    while lines.last().is_some_and(String::is_empty) {
        lines.pop();
    }
    if lines.len() > max_lines {
        lines.truncate(max_lines);
        if let Some(last) = lines.last_mut() {
            last.push('\u{2026}');
        }
    }
    lines
}

#[cfg(test)]
mod tests {
    use super::*;

    fn drawing(shape: Shape) -> Drawing {
        Drawing {
            shape,
            id: None,
            color: None,
            keep: false,
            width: None,
            label: None,
        }
    }

    #[test]
    fn a_burst_of_clicks_paints_the_overlay_twenty_times_a_second() {
        let mut p = Pace::default();
        // One second of clicks, 2 ms apart, each asking for a paint.
        let paints = (0..500)
            .filter(|i| {
                let t = *i as f64 * 0.002;
                p.click(t);
                p.paint(t)
            })
            .count();
        assert!((18..=24).contains(&paints), "{paints}");
        assert!(p.behind(), "the last click is still to be painted");
        // The burst ends: at once back to every frame, and caught up.
        assert!(p.paint(1.2) && !p.behind());
        assert!(p.paint(1.216));
    }

    #[test]
    fn single_clicks_and_everything_else_paint_at_every_frame() {
        let mut p = Pace::default();
        for i in 0..50 {
            let t = i as f64 * 0.016;
            if i % 20 == 0 {
                p.click(t);
            }
            assert!(p.paint(t), "frame {i}");
        }
        // A double click is not a burst.
        p.click(2.0);
        p.click(2.1);
        assert!(p.paint(2.1) && p.paint(2.11));
    }

    #[test]
    fn labels_map_to_moods() {
        assert_eq!(Mood::from_label("Listening"), Mood::Listening);
        assert_eq!(Mood::from_label("Acting"), Mood::Working);
        assert_eq!(Mood::from_label("Paused"), Mood::Paused);
        assert_eq!(Mood::from_label("Done"), Mood::Done);
        assert_eq!(Mood::from_label("something new"), Mood::Thinking);
    }

    #[test]
    fn drawings_fade_replace_erase_and_respect_limits() {
        let mut d = Drawings::default();
        let mut boxed = drawing(Shape::Box([0.0, 0.0, 10.0, 10.0]));
        boxed.id = Some("a".into());
        assert!(d.add(boxed.clone(), 0.0));
        boxed.shape = Shape::Box([50.0, 50.0, 10.0, 10.0]);
        d.add(boxed, 0.1);
        assert_eq!(d.visible(0.5).len(), 1, "same id replaces");
        assert_eq!(d.bounds(0.5, 0.0), Some([50.0, 50.0, 10.0, 10.0]));
        assert!(d.tick(DRAWING_S + 0.4), "fading out");
        d.tick(DRAWING_S + FADE_S + 0.2);
        assert!(d.is_empty(), "gone after the fade");
        let mut kept = drawing(Shape::Circle { c: (5.0, 5.0), r: 5.0 });
        kept.keep = true;
        for i in 0..(MAX_KEPT + 2) {
            d.add(kept.clone(), i as f64);
        }
        assert_eq!(d.visible(100.0).len(), MAX_KEPT, "kept drawings stay, at most 8");
        for i in 0..40 {
            d.add(drawing(Shape::Box([i as f64, 0.0, 1.0, 1.0])), 100.0);
        }
        assert_eq!(d.visible(100.2).len(), MAX_DRAWINGS);
        assert!(d.add(drawing(Shape::EraseRect([0.0, 0.0, 10.0, 10.0])), 101.0));
        assert!(d.visible(101.0).len() < MAX_DRAWINGS);
        assert!(d.add(drawing(Shape::Clear), 102.0));
        assert!(d.is_empty());
        let mut e = drawing(Shape::Box([0.0, 0.0, 1.0, 1.0]));
        e.id = Some("x".into());
        d.add(e, 0.0);
        assert!(d.add(drawing(Shape::EraseId("x".into())), 0.0));
        assert!(
            !d.add(drawing(Shape::Point { at: (1.0, 1.0) }), 0.0),
            "points are the companion's"
        );
    }

    #[test]
    fn answers_without_a_place_go_under_the_top_bar() {
        let mut d = Drawings::default();
        d.add(
            drawing(Shape::Answer {
                at: None,
                text: "**Yes**".into(),
            }),
            0.0,
        );
        assert_eq!(d.bounds(1.0, 4.0), None);
        assert_eq!(d.unplaced_answers(1.0).len(), 1);
    }

    #[test]
    fn the_orb_sits_at_the_top_with_its_caption_confirm_and_reply_below() {
        let mut t = TopBar::new();
        assert_eq!(t.caption(0.0), None, "idle and quiet: no caption");
        let l = t.orb_layout(0.0, 0, 0.0);
        assert_eq!(l.size, (orb::BOX, orb::BOX));
        assert_eq!(t.orb_hit(&l, l.center.0 + 5.0, l.center.1 - 5.0), Some(Hit::Orb));
        assert_eq!(t.orb_hit(&l, 1.0, 1.0), None);
        t.running = true;
        t.detail = Some("Click Send".into());
        assert_eq!(t.caption(0.0).as_deref(), Some("Click Send"));
        t.confirm = Some(Pending {
            id: "k".into(),
            summary: "Press Send".into(),
            deadline: 5.0,
        });
        t.reply = Some(("Done: the file is saved.".into(), 0.0));
        let l = t.orb_layout(120.0, 2, 0.0);
        let (reply, confirm, caption) = (l.reply.unwrap(), l.confirm.unwrap(), l.caption.unwrap());
        assert!(
            l.center.1 < caption[1] && caption[1] < confirm[1] && confirm[1] < reply[1],
            "stacked under the orb"
        );
        assert!(reply[1] + reply[3] <= l.size.1);
        assert_eq!(
            l.center.1,
            orb::BOX / 2.0,
            "the orb at the top, where it was without them"
        );
        let cancel = l.cancel.unwrap();
        assert_eq!(
            t.orb_hit(&l, cancel[0] + 1.0, cancel[1] + 1.0),
            Some(Hit::ConfirmCancel)
        );
        let now = l.now.unwrap();
        assert_eq!(t.orb_hit(&l, now[0] + 1.0, now[1] + 1.0), Some(Hit::ConfirmNow));
        assert_eq!(t.countdown(2.2), Some(3));
        assert_eq!(t.expired(5.0).unwrap().id, "k");
        assert_eq!(t.orb_layout(120.0, 2, REPLY_S + 1.0).reply, None);
        t.running = false;
        t.note = Some(("Done".into(), 10.0));
        assert_eq!(t.caption(11.0).as_deref(), Some("Done"));
        assert_eq!(t.caption(14.0), None);
        t.mic = Mic::Unavailable("no microphone found".into());
        assert_eq!(t.caption(14.0).as_deref(), Some("no microphone found"));
    }

    #[test]
    fn dictation_shows_under_the_orb_until_the_brain_is_listening_again() {
        let mut t = TopBar::new();
        t.set_label(DICTATING.into(), None);
        assert_eq!(t.caption(0.0).as_deref(), Some(DICTATING_CAPTION));
        assert_eq!(Mood::from_label(DICTATING), Mood::Listening);
        // Each dictated utterance runs as a task: its own words show meanwhile...
        t.running = true;
        t.set_label("Working".into(), Some("type \"hello \"".into()));
        assert_eq!(t.caption(0.0).as_deref(), Some("type \"hello \""));
        // ... and dictation is still on after it, whatever label came last.
        t.running = false;
        assert_eq!(t.caption(0.0).as_deref(), Some(DICTATING_CAPTION));
        t.set_label("Listening".into(), None);
        assert_eq!(t.caption(0.0), None);
        assert_eq!(Mood::from_label("Waiting for you"), Mood::Paused);
    }

    #[test]
    fn the_voice_swells_and_settles_instead_of_flashing() {
        let mut t = TopBar::new();
        assert!(!t.tick_voice(10.0), "quiet: nothing to animate");
        // A microphone on the edge of hearing something: on, off, on, off.
        let mut now = 10.0;
        let mut last = 0.0;
        for i in 0..60 {
            t.mic = if i % 2 == 0 { Mic::Hearing(0.3) } else { Mic::Listening };
            now += 0.016;
            t.tick_voice(now);
            assert!((t.voice - last).abs() < 0.1, "no jump: {last} to {}", t.voice);
            last = t.voice;
        }
        assert!(t.voice > 0.1, "it still shows it hears something");
        t.mic = Mic::Listening;
        for _ in 0..200 {
            now += 0.016;
            t.tick_voice(now);
        }
        assert_eq!(t.voice, 0.0);
        assert!(!t.tick_voice(now + 0.016), "and rests");
    }

    #[test]
    fn the_status_prefers_what_was_heard_then_the_step() {
        let mut t = TopBar::new();
        t.status = "Thinking".into();
        assert_eq!(t.text(0.0), "Thinking");
        t.detail = Some("Click Send".into());
        assert_eq!(t.text(0.0), "Click Send");
        t.heard = Some(("open notepad".into(), 0.0));
        assert_eq!(t.text(1.0), "\u{201c}open notepad\u{201d}");
        assert_eq!(t.text(4.0), "Click Send");
    }

    #[test]
    fn replies_wrap_at_spaces_and_stop_at_the_line_limit() {
        assert_eq!(wrap("one two three", 7, 5), ["one two", "three"]);
        assert_eq!(wrap("abcdefghij", 4, 5), ["abcd", "efgh", "ij"]);
        assert_eq!(wrap("a\nb", 10, 5), ["a", "b"]);
        let w = wrap(&"word ".repeat(100), 20, 3);
        assert_eq!(w.len(), 3);
        assert!(w[2].ends_with('\u{2026}'));
    }
}
