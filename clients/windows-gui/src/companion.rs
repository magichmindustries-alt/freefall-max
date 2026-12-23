//! The model's own cursor, frame by frame, without drawing it. A cartoon
//! arrow rests in its cloud on the voice orb; to work, the arrow alone hops
//! out: it winds up, flies in an arc, stretches and leans on the way, lands a
//! little too far and springs back. The cloud stays home and waits.
//!
//! It shows what the model does and never holds it up: the click has gone out
//! already when the arrow gets there. The user's pointer is another one.
//!
//! Pure and OS-neutral, as `overlay_model`. Times are seconds on one
//! monotonic clock; points are global physical pixels.

use std::collections::VecDeque;
use std::f64::consts::{PI, TAU};

use freefall_client_core::show::Aim;

use crate::overlay_model::Mood;

type Pt = (f64, f64);

/// How long one flight takes: far ones longer, all of them slow enough to
/// see and quick enough to keep up.
pub fn flight_s(from: Pt, to: Pt) -> f64 {
    0.18 + 0.24 * (dist(from, to) / 1400.0).min(1.0)
}

fn dist(a: Pt, b: Pt) -> f64 {
    (b.0 - a.0).hypot(b.1 - a.1)
}

fn smoothstep(t: f64) -> f64 {
    let t = t.clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

/// The wind-up before a flight and the overshoot after it, as parts of it.
const WIND: f64 = 0.2;

/// Where a flight is at `t` (0..1): back a little first, up over an arc, and
/// a little past the end before it settles there.
fn along(from: Pt, to: Pt, t: f64) -> Pt {
    if t <= 0.0 {
        return from;
    }
    if t >= 1.0 {
        return to;
    }
    let d = dist(from, to).max(1e-9);
    let extra = (22.0 / d).min(0.12);
    let mut s = smoothstep((t - WIND * 0.5) / (1.0 - WIND));
    if t < WIND {
        s -= extra * (PI * t / WIND).sin();
    } else if t > 1.0 - WIND {
        s += extra * (PI * (t - (1.0 - WIND)) / WIND).sin();
    }
    let (dx, dy) = (to.0 - from.0, to.1 - from.1);
    let lift = (PI * s.clamp(0.0, 1.0)).sin() * (0.16 * d).min(90.0) / d;
    // Always over the top, whichever way it goes.
    let side = if dx >= 0.0 { 1.0 } else { -1.0 };
    (from.0 + dx * s + side * dy * lift, from.1 + dy * s - side * dx * lift)
}

/// The arrow's cartoon shape at one instant.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct Morph {
    /// Longer along the way and thinner across: 0 at rest, up to about 0.6.
    pub stretch: f64,
    /// The way it flies, radians (0: right, y down).
    pub angle: f64,
    /// It leans into the way, and wobbles after landing (radians).
    pub tilt: f64,
    /// Pressed flat by a click: 0 to 1, below 0 as it springs back.
    pub press: f64,
    /// 0: small, in its cloud; 1: out, full size with its white edge.
    pub out: f64,
}

/// A click shown at a point: a ring and sparks that fly out and fade.
#[derive(Debug, Clone, PartialEq)]
struct Ripple {
    at: Pt,
    start: f64,
    right: bool,
}

pub const RIPPLE_S: f64 = 0.45;
/// A badge (keys, a label) stays this long after its last change.
pub const BADGE_S: f64 = 2.5;
/// The arrow fades out after this long without anything to show.
pub const IDLE_HIDE_S: f64 = 8.0;
/// Ripples shown at once: a fast burst shows its newest clicks.
pub const MAX_RIPPLES: usize = 6;
/// A ripple this far from the arrow is not drawn (the window stays small and
/// quick to paint while clicks jump across the screen).
pub const RIPPLE_REACH: f64 = 320.0;
/// The wobble after landing, and the squash of a click.
pub const SPRING_S: f64 = 0.7;
/// It looks at a place this long before the next flight, and after the last.
const STOP_S: f64 = 0.07;
const LINGER_S: f64 = 0.6;
/// Stops it still visits when the model is ahead of it. More, and it skips
/// to the newest.
const MAX_STOPS: usize = 2;
/// A puff of dust behind it lives this long.
pub const PUFF_S: f64 = 0.32;

#[derive(Debug, Clone, PartialEq)]
struct Stop {
    at: Pt,
    /// A click there: Some(right button).
    click: Option<bool>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Companion {
    from: Pt,
    to: Pt,
    start: f64,
    dur: f64,
    landed_at: Option<f64>,
    /// A click to show when it lands.
    click: Option<bool>,
    stops: VecDeque<Stop>,
    ripples: Vec<Ripple>,
    pressed_at: f64,
    badge: Option<(String, f64)>,
    pub mood: Mood,
    /// When something last happened (hide after IDLE_HIDE_S of nothing).
    last: f64,
    shown: bool,
    puffs: Vec<(Pt, f64)>,
    /// Where it rests between tasks (in its cloud): with a home it never
    /// hides, and flies back there when a task ends.
    home: Option<Pt>,
    /// The task ended: home once it has been everywhere.
    going_home: bool,
}

/// What the arrow looks like at one instant.
#[derive(Debug, Clone, PartialEq)]
pub struct CompanionFrame {
    /// The tip.
    pub pos: Pt,
    /// 0..1: fades in and out.
    pub alpha: f64,
    pub mood: Mood,
    /// Clicks: (where, radius px, alpha 0..1, right click).
    pub ripples: Vec<(Pt, f64, f64, bool)>,
    pub badge: Option<String>,
    /// Dust behind it: (where, how much is left of it 0..1).
    pub puffs: Vec<(Pt, f64)>,
    pub morph: Morph,
}

impl Companion {
    pub fn new(at: Pt) -> Self {
        Companion {
            from: at,
            to: at,
            start: 0.0,
            dur: 0.0,
            landed_at: None,
            click: None,
            stops: VecDeque::new(),
            ripples: Vec::new(),
            pressed_at: f64::NEG_INFINITY,
            badge: None,
            mood: Mood::Idle,
            last: f64::NEG_INFINITY,
            shown: false,
            puffs: Vec::new(),
            home: None,
            going_home: false,
        }
    }

    fn landed(&self, now: f64) -> bool {
        self.dur <= 0.0 || now >= self.start + self.dur
    }

    fn rest_at(&mut self, at: Pt) {
        (self.from, self.to, self.dur, self.landed_at) = (at, at, 0.0, None);
    }

    fn fly(&mut self, to: Pt, click: Option<bool>, now: f64) {
        let from = self.pos(now);
        (self.from, self.to, self.start) = (from, to, now);
        self.dur = if self.shown { flight_s(from, to) } else { 0.0 };
        if !self.shown {
            self.from = to;
        }
        self.landed_at = None;
        self.click = click;
        self.shown = true;
    }

    /// Rest at `at` between tasks. Idle at home, it moves there at once.
    pub fn set_home(&mut self, at: Pt) {
        if self.home == Some(at) {
            return;
        }
        let was_home = self.home.is_none_or(|h| self.to == h) || !self.shown;
        self.home = Some(at);
        if was_home && !matches!(self.mood, Mood::Thinking | Mood::Working | Mood::Paused) {
            self.rest_at(at);
        }
        self.shown = true;
    }

    /// The task ended: back into the cloud, once it has shown every stop.
    pub fn go_home(&mut self) {
        self.going_home = self.home.is_some();
    }

    /// Resting on its home.
    pub fn at_home(&self, now: f64) -> bool {
        self.home.is_some_and(|h| self.to == h) && self.landed(now) && self.stops.is_empty()
    }

    /// Where its tip is now.
    pub fn pos(&self, now: f64) -> Pt {
        if self.dur <= 0.0 {
            return self.to;
        }
        along(self.from, self.to, (now - self.start) / self.dur)
    }

    /// The model acts at `at`: go there and show it. When the model is
    /// ahead, the last few places are still visited in turn.
    pub fn aim(&mut self, at: Pt, what: &Aim, now: f64) {
        self.last = now;
        self.going_home = false;
        if self.mood == Mood::Idle {
            self.mood = Mood::Working;
        }
        if let Aim::Point { label: Some(l) } = what {
            self.badge = Some((l.clone(), now));
        }
        let click = match what {
            Aim::Click { right, .. } => Some(*right),
            Aim::Element { verb: "press" } => Some(false),
            _ => None,
        };
        let mut stops = vec![Stop { at, click }];
        if let Aim::Drag { to } = what {
            stops.push(Stop { at: *to, click: None });
        }
        self.stops.extend(stops);
        if self.stops.len() > MAX_STOPS {
            // Far ahead (a burst): show those clicks where they were, now.
            if let Some(right) = self.click.take() {
                self.ripple(self.to, right, now);
            }
            while self.stops.len() > 1 {
                let Some(s) = self.stops.pop_front() else { break };
                if let Some(right) = s.click {
                    self.ripple(s.at, right, now);
                }
                self.rest_at(s.at); // it is there already: no flight keeps up
            }
            self.next(now);
        } else if !self.shown || self.landed(now) && self.click.is_none() {
            self.next(now);
        }
    }

    fn next(&mut self, now: f64) {
        if let Some(s) = self.stops.pop_front() {
            self.fly(s.at, s.click, now);
        }
    }

    fn ripple(&mut self, at: Pt, right: bool, start: f64) {
        self.ripples.push(Ripple { at, start, right });
        let old = self.ripples.len().saturating_sub(MAX_RIPPLES);
        self.ripples.drain(..old);
    }

    pub fn keys(&mut self, text: &str, now: f64) {
        self.badge = Some((text.to_string(), now));
        self.last = now;
    }

    pub fn set_mood(&mut self, mood: Mood, now: f64) {
        self.mood = mood;
        self.last = now;
    }

    /// Advance to `now`. True while it still moves, ripples or fades: the
    /// window keeps its animation timer on only then.
    pub fn tick(&mut self, now: f64) -> bool {
        if self.landed(now) {
            if self.landed_at.is_none() && self.dur > 0.0 {
                self.landed_at = Some(self.start + self.dur);
            }
            if let Some(right) = self.click.take() {
                self.ripple(self.to, right, now);
                self.pressed_at = now;
            }
            let since = now - self.landed_at.unwrap_or(f64::NEG_INFINITY);
            if !self.stops.is_empty() {
                if since >= STOP_S {
                    self.next(now);
                }
            } else if self.going_home && since >= LINGER_S {
                self.going_home = false;
                if let Some(h) = self.home.filter(|h| self.to != *h) {
                    self.fly(h, None, now);
                }
            }
        } else if self.puffs.last().is_none_or(|(_, t)| now - t >= 0.028) {
            self.puffs.push((self.pos(now), now));
        }
        self.puffs.retain(|(_, t)| now - t < PUFF_S);
        self.ripples.retain(|r| now - r.start < RIPPLE_S);
        if self.badge.as_ref().is_some_and(|(_, t)| now - t > BADGE_S) {
            self.badge = None;
        }
        !self.landed(now)
            || self.landed_at.is_some_and(|l| now - l < SPRING_S)
            || now - self.pressed_at < SPRING_S
            || !self.ripples.is_empty()
            || !self.puffs.is_empty()
            || !self.stops.is_empty()
            || self.click.is_some()
            || self.going_home
            || (self.shown && self.fade(now) > 0.0 && self.fade(now) < 1.0)
    }

    /// 1 while active, fading to 0 over half a second once idle.
    fn fade(&self, now: f64) -> f64 {
        if !self.shown {
            return 0.0;
        }
        if self.home.is_some() || matches!(self.mood, Mood::Thinking | Mood::Working | Mood::Paused) {
            return 1.0;
        }
        let idle = now - self.last - IDLE_HIDE_S;
        (1.0 - idle / 0.5).clamp(0.0, 1.0)
    }

    pub fn morph(&self, now: f64) -> Morph {
        let pos = self.pos(now);
        let mut m = Morph {
            out: self.home.map_or(1.0, |h| smoothstep(dist(pos, h) / 70.0)),
            ..Morph::default()
        };
        if !self.landed(now) {
            // Its speed right now, from two moments close together.
            let h = 0.008;
            let (a, b) = (self.pos(now - h), self.pos(now + h));
            let (vx, vy) = ((b.0 - a.0) / (2.0 * h), (b.1 - a.1) / (2.0 * h));
            let speed = vx.hypot(vy);
            m.stretch = 0.6 * (speed / 3200.0).min(1.0);
            m.angle = vy.atan2(vx);
            m.tilt = 0.55 * (vx / 2600.0).clamp(-1.0, 1.0);
        } else if let Some(landed) = self.landed_at {
            let tau = now - landed;
            if (0.0..SPRING_S).contains(&tau) {
                let full = (dist(self.from, self.to) / 300.0).clamp(0.3, 1.0);
                let way = if self.to.0 >= self.from.0 { 1.0 } else { -1.0 };
                m.angle = (self.to.1 - self.from.1).atan2(self.to.0 - self.from.0);
                m.stretch = -0.34 * full * (-tau * 8.0).exp() * (tau * 26.0).cos();
                m.tilt = -0.4 * full * way * (-tau * 6.0).exp() * (tau * 20.0).sin();
            }
        }
        let tau = now - self.pressed_at;
        if (0.0..SPRING_S).contains(&tau) {
            m.press = if tau < 0.06 {
                (tau / 0.06 * PI / 2.0).sin()
            } else {
                let u = tau - 0.06;
                (-u * 10.0).exp() * (u * 30.0).cos()
            };
        }
        if m.out > 0.99 && self.mood == Mood::Thinking {
            // Out there and wondering what next.
            m.tilt += 0.1 * (now * 5.0).sin();
        }
        m
    }

    pub fn frame(&self, now: f64) -> Option<CompanionFrame> {
        let alpha = self.fade(now);
        if alpha <= 0.0 {
            return None;
        }
        let pos = self.pos(now);
        Some(CompanionFrame {
            pos,
            alpha,
            mood: self.mood,
            ripples: self
                .ripples
                .iter()
                .filter(|r| dist(r.at, pos) <= RIPPLE_REACH)
                .map(|r| {
                    let t = ((now - r.start) / RIPPLE_S).clamp(0.0, 1.0);
                    (r.at, 8.0 + 24.0 * smoothstep(t), 1.0 - t, r.right)
                })
                .collect(),
            badge: self.badge.as_ref().map(|(b, _)| b.clone()),
            morph: self.morph(now),
            puffs: self
                .puffs
                .iter()
                .filter(|(p, _)| dist(*p, pos) <= RIPPLE_REACH)
                .map(|(p, t)| (*p, (1.0 - (now - t) / PUFF_S).clamp(0.0, 1.0)))
                .collect(),
        })
    }

    /// Stopped (Esc twice): straight back to rest.
    pub fn hide(&mut self) {
        self.stops.clear();
        self.click = None;
        self.going_home = false;
        self.badge = None;
        self.ripples.clear();
        self.puffs.clear();
        self.mood = Mood::Idle;
        match self.home {
            Some(h) => self.rest_at(h),
            None => self.shown = false,
        }
    }
}

/// The look: a soft scalloped cloud with a dark rounded arrow in it. Sizes in
/// pixels at 100% scale.
pub mod look {
    pub const LOBES: usize = 8;
    /// The cloud's radius.
    pub const R: f64 = 15.0;
    /// The arrow's corners relative to the cloud's center, in radii: the tip
    /// up and to the left, as a mouse pointer.
    pub const POINTER: [(f64, f64); 3] = [(-0.42, -0.46), (0.46, -0.02), (-0.02, 0.46)];
    /// The arrow's size out of its cloud.
    pub const OUT: f64 = 1.9;
    pub const BADGE: [u8; 4] = [94, 205, 245, 255];
    pub const INK: [u8; 4] = [16, 14, 56, 255];
}

/// A closed outline, in screen pixels.
pub type Outline = Vec<Pt>;

/// The cloud around `center` with radius `r`; `breath` puffs its lobes.
pub fn cloud_outline(center: Pt, r: f64, breath: f64) -> Outline {
    let depth = 0.16 + 0.04 * breath;
    let n = 96;
    (0..n)
        .map(|i| {
            let a = i as f64 / n as f64 * TAU;
            // Round lobes with pinched valleys between them.
            let lobe = (a * look::LOBES as f64 / 2.0).cos().abs().powf(0.55);
            let rr = r * (1.0 - depth + depth * lobe) * (1.0 + 0.04 * breath);
            (center.0 + rr * a.cos(), center.1 + rr * a.sin())
        })
        .collect()
}

/// The arrow with its tip at `pos` and `m` applied, for a cloud of radius `r`.
/// The tip never leaves `pos`: that is where the click is.
pub fn arrow_outline(pos: Pt, m: &Morph, r: f64) -> Outline {
    let size = r * (1.0 + (look::OUT - 1.0) * m.out) * (1.0 - 0.22 * m.press);
    let tip = look::POINTER[0];
    let (long, thin) = (1.0 + m.stretch, 1.0 / (1.0 + m.stretch * 0.9).max(0.4));
    let (c, s) = (m.angle.cos(), m.angle.sin());
    let (tc, ts) = (m.tilt.cos(), m.tilt.sin());
    look::POINTER
        .iter()
        .map(|&(x, y)| {
            let (x, y) = ((x - tip.0) * size, (y - tip.1) * size);
            let (x, y) = (x * tc - y * ts, x * ts + y * tc);
            // In the flight's frame: u along the way, v across it.
            let (u, v) = ((x * c + y * s) * long, (-x * s + y * c) * thin);
            (pos.0 + u * c - v * s, pos.1 + u * s + v * c)
        })
        .collect()
}

/// Where the arrow's tip goes so that it sits in the middle of its cloud.
pub fn resting_point(center: Pt, r: f64) -> Pt {
    let tip = look::POINTER[0];
    (center.0 + tip.0 * r, center.1 + tip.1 * r)
}

#[cfg(test)]
mod tests {
    use super::*;

    const CLICK: Aim = Aim::Click { right: false, count: 1 };

    /// Tick from `t` to `end` at 60 frames a second.
    fn play(c: &mut Companion, mut t: f64, end: f64) {
        while t < end {
            c.tick(t);
            t += 1.0 / 60.0;
        }
        c.tick(end);
    }

    #[test]
    fn a_flight_winds_up_arcs_overshoots_and_lands_exactly() {
        let (from, to) = ((100.0, 500.0), (900.0, 500.0));
        let path: Vec<Pt> = (0..=100).map(|i| along(from, to, i as f64 / 100.0)).collect();
        assert_eq!((path[0], path[100]), (from, to));
        assert!(path.iter().any(|p| p.0 < 95.0), "back a little first");
        assert!(path.iter().any(|p| p.0 > 905.0), "a little too far");
        assert!(path.iter().all(|p| p.0 > 70.0 && p.0 < 930.0), "but only a little");
        assert!(path[50].1 < 440.0, "over the top");
        // The other way it goes over the top too.
        assert!(along(to, from, 0.5).1 < 440.0);
        assert!(
            flight_s(from, to) < 0.45 && flight_s(from, from) >= 0.18,
            "seen, and quick"
        );
    }

    #[test]
    fn it_shows_a_click_where_and_when_it_lands() {
        let mut c = Companion::new((0.0, 0.0));
        // First aim: appears there at once.
        c.aim((100.0, 100.0), &Aim::Move, 0.0);
        assert_eq!(c.pos(0.0), (100.0, 100.0));
        play(&mut c, 0.0, 1.0);
        c.aim((900.0, 100.0), &CLICK, 1.0);
        assert!(c.tick(1.1) && c.frame(1.1).unwrap().ripples.is_empty());
        let there = 1.0 + flight_s((100.0, 100.0), (900.0, 100.0));
        assert_eq!(c.pos(there), (900.0, 100.0));
        c.tick(there);
        let f = c.frame(there + 0.05).unwrap();
        assert_eq!(f.ripples.len(), 1);
        assert_eq!(f.ripples[0].0, (900.0, 100.0));
        assert!(f.morph.press > 0.8, "squashed by the click: {:?}", f.morph);
        play(&mut c, there, there + 2.0);
        let f = c.frame(there + 2.0).unwrap();
        assert!(f.ripples.is_empty() && f.puffs.is_empty());
        assert_eq!(
            (f.morph.press, f.morph.stretch, f.morph.tilt),
            (0.0, 0.0, 0.0),
            "at rest again"
        );
    }

    #[test]
    fn it_stretches_and_leans_in_flight_and_wobbles_after() {
        let mut c = Companion::new((0.0, 0.0));
        c.aim((100.0, 500.0), &Aim::Move, 0.0);
        play(&mut c, 0.0, 1.0);
        c.aim((1100.0, 500.0), &Aim::Move, 1.0);
        let d = flight_s((100.0, 500.0), (1100.0, 500.0));
        let mid = c.morph(1.0 + d / 2.0);
        assert!(mid.stretch > 0.3 && mid.tilt > 0.3, "{mid:?}");
        play(&mut c, 1.0, 1.0 + d + 0.02);
        assert!(c.morph(1.0 + d + 0.02).stretch < -0.1, "squashed on landing");
        let after: Vec<f64> = (2..60).map(|i| c.morph(1.0 + d + i as f64 * 0.01).stretch).collect();
        assert!(after.iter().any(|s| *s > 0.03), "then springs back past its shape");
        assert!(c.tick(1.0 + d + 0.3), "keeps animating through the spring");
        // The tip is where the click is, whatever the shape.
        for m in [mid, c.morph(1.0 + d + 0.1), Morph::default()] {
            assert_eq!(arrow_outline((500.0, 300.0), &m, look::R)[0], (500.0, 300.0));
        }
    }

    #[test]
    fn only_the_arrow_leaves_the_cloud_and_grows_as_it_does() {
        let cloud = (960.0, 56.0);
        let rest = resting_point(cloud, look::R);
        let mut c = Companion::new(rest);
        c.set_home(rest);
        let inside = c.morph(0.0);
        assert_eq!(inside.out, 0.0);
        let far = |o: &[Pt]| o.iter().map(|p| dist(*p, cloud)).fold(0.0, f64::max);
        assert!(
            far(&arrow_outline(rest, &inside, look::R)) < look::R,
            "it fits in its cloud"
        );
        c.aim((400.0, 700.0), &CLICK, 1.0);
        play(&mut c, 1.0, 2.5);
        assert_eq!(c.morph(2.5).out, 1.0);
        let small = arrow_outline(rest, &inside, look::R);
        let big = arrow_outline((400.0, 700.0), &c.morph(2.5), look::R);
        assert!(dist(big[0], big[1]) > 1.8 * dist(small[0], small[1]));
        // The cloud is round, and centered.
        let o = cloud_outline(cloud, look::R, 0.0);
        let n = o.len() as f64;
        let mid = (
            o.iter().map(|p| p.0).sum::<f64>() / n,
            o.iter().map(|p| p.1).sum::<f64>() / n,
        );
        assert!(dist(mid, cloud) < 0.5);
    }

    #[test]
    fn when_the_model_is_ahead_it_still_visits_the_last_places() {
        let mut c = Companion::new((0.0, 0.0));
        c.set_home((960.0, 56.0));
        // Three clicks in 20 ms, and the task is over.
        for (i, at) in [(300.0, 300.0), (800.0, 600.0), (1500.0, 400.0)]
            .into_iter()
            .enumerate()
        {
            c.aim(at, &CLICK, 1.0 + i as f64 * 0.01);
        }
        c.go_home();
        let (mut seen, mut t) = (Vec::new(), 1.02);
        while t < 6.0 {
            c.tick(t);
            for (at, ..) in c.frame(t).unwrap().ripples {
                if !seen.contains(&at) {
                    seen.push(at);
                }
            }
            t += 1.0 / 60.0;
        }
        assert_eq!(seen, [(300.0, 300.0), (800.0, 600.0), (1500.0, 400.0)]);
        assert!(c.at_home(6.0), "then home");
        assert!(!c.tick(8.0), "and still");
    }

    #[test]
    fn a_burst_of_clicks_ripples_where_each_landed_and_stays_small() {
        let mut c = Companion::new((0.0, 0.0));
        for i in 0..50 {
            c.aim((i as f64 * 10.0, 0.0), &CLICK, i as f64 * 0.01);
            assert!(c.stops.len() <= MAX_STOPS);
        }
        let f = c.frame(0.5).unwrap();
        assert!(
            f.ripples.len() >= 3 && f.ripples.len() <= MAX_RIPPLES,
            "{}",
            f.ripples.len()
        );
        assert!(f.ripples.iter().all(|(at, ..)| dist(*at, f.pos) <= RIPPLE_REACH));
        play(&mut c, 0.5, 2.0);
        assert_eq!(c.pos(2.0), (490.0, 0.0), "it ends where the last click was");
    }

    #[test]
    fn a_drag_goes_to_its_start_and_then_along_it() {
        let mut c = Companion::new((0.0, 0.0));
        c.set_home((960.0, 56.0));
        c.aim((200.0, 200.0), &Aim::Drag { to: (600.0, 500.0) }, 1.0);
        assert_eq!(c.to, (200.0, 200.0));
        play(&mut c, 1.0, 3.0);
        assert_eq!(c.pos(3.0), (600.0, 500.0));
    }

    #[test]
    fn it_rests_at_home_flies_back_when_done_and_stops_at_once() {
        let mut c = Companion::new((0.0, 0.0));
        c.set_home((500.0, 900.0));
        assert!(c.at_home(0.0));
        assert_eq!(c.frame(100.0).unwrap().pos, (500.0, 900.0), "never hides at home");
        c.aim((100.0, 100.0), &CLICK, 1.0);
        assert!(!c.at_home(1.0));
        play(&mut c, 1.0, 5.0);
        assert_eq!(c.pos(5.0), (100.0, 100.0));
        c.set_mood(Mood::Done, 5.0);
        c.go_home();
        c.tick(5.0);
        assert!(c.frame(5.2).unwrap().morph.stretch > 0.0, "the cartoon flight home");
        play(&mut c, 5.0, 6.0);
        assert!(c.at_home(6.0));
        // Moving the home (a display change) while resting moves it at once.
        c.set_home((600.0, 900.0));
        assert_eq!(c.pos(10.0), (600.0, 900.0));
        // Stop: straight home.
        c.aim((50.0, 50.0), &Aim::Move, 11.0);
        c.hide();
        assert!(c.at_home(11.0) && c.frame(11.0).is_some());
    }

    #[test]
    fn without_a_home_it_hides_when_idle_but_never_while_working() {
        let mut c = Companion::new((0.0, 0.0));
        assert!(c.frame(0.0).is_none(), "not shown before the first aim");
        c.aim((5.0, 5.0), &Aim::Move, 0.0);
        c.set_mood(Mood::Working, 0.0);
        assert!(c.frame(100.0).is_some(), "working: stays");
        c.set_mood(Mood::Done, 100.0);
        assert_eq!(c.frame(100.0 + IDLE_HIDE_S - 0.1).unwrap().alpha, 1.0);
        assert!(c.frame(100.0 + IDLE_HIDE_S + 0.6).is_none());
        c.keys("ctrl+s", 200.0);
        assert_eq!(c.frame(200.0).unwrap().badge.as_deref(), Some("ctrl+s"));
        c.tick(200.0 + BADGE_S + 0.1);
        assert_eq!(c.frame(200.0 + BADGE_S + 0.1).unwrap().badge, None);
        c.hide();
        assert!(c.frame(200.0).is_none());
    }

    #[test]
    fn a_point_label_shows_as_the_badge() {
        let mut c = Companion::new((0.0, 0.0));
        c.aim(
            (1.0, 1.0),
            &Aim::Point {
                label: Some("Layers".into()),
            },
            0.0,
        );
        assert_eq!(c.frame(0.0).unwrap().badge.as_deref(), Some("Layers"));
    }
}
