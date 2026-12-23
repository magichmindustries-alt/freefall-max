//! What the loudspeakers play, heard again by the microphone: a video that
//! says "close the window and open it again" is not the user talking. The
//! app listens to the loudness of what Windows plays (never kept, never
//! sent: one number for every 20 ms) and compares it with the loudness of
//! the microphone. While the two rise and fall together, the microphone
//! hears the loudspeakers, and how loudly is learned from it. With
//! headphones nothing is alike, and nothing is held back.

use std::collections::VecDeque;

/// The two are compared over this many frames of 20 ms in which something
/// played, however far back they lie (up to `LOOK_BACK`): one word of the
/// user can fit one word of a video, but not three seconds of it. This often.
const PLAYING: usize = 150;
const LOOK_BACK: usize = 750;
const EVERY: usize = 25;
/// The sound arrives up to this many frames later (Bluetooth, buffers).
const MAX_LAG: usize = 25;
/// How alike they are (correlation) when one is heard in the other.
const ALIKE: f64 = 0.75;
/// The same, for a whole utterance that is thrown away because of it.
const ONLY_ECHO: f64 = 0.8;
/// This often in a row, at the same distance, before it is believed.
const TIMES: usize = 3;
/// Quieter than this, nothing is playing.
const PLAYS: f64 = 0.0005;
/// Speech must be this much louder than the echo that is expected.
pub const OVER_ECHO: f64 = 1.6;
/// The room keeps a sound for this many frames.
const RINGS: usize = 10;
/// Frames remembered: the longest utterance and some.
const KEPT: usize = 6_000;

#[derive(Default)]
pub struct Echo {
    /// What was played lately: when (ms) and how loud.
    played: VecDeque<(u64, f64)>,
    /// For each frame of the microphone: its loudness, and what played then.
    frames: VecDeque<(f64, f64)>,
    since: usize,
    /// Loudness in the microphone for one of the loudspeakers; 0: none.
    gain: f64,
    lag: usize,
    maybe: (usize, usize),
}

/// How alike `mic` and `out` are (-1..1), and by how much one follows the other.
fn alike(pairs: impl Iterator<Item = (f64, f64)> + Clone) -> (f64, f64) {
    let n = pairs.clone().count() as f64;
    if n < 2.0 {
        return (0.0, 0.0);
    }
    let (sm, so) = pairs.clone().fold((0.0, 0.0), |a, p| (a.0 + p.0, a.1 + p.1));
    let (mm, mo) = (sm / n, so / n);
    let (mut mic, mut out, mut both) = (0.0, 0.0, 0.0);
    for (m, o) in pairs {
        mic += (m - mm).powi(2);
        out += (o - mo).powi(2);
        both += (m - mm) * (o - mo);
    }
    if mic <= f64::EPSILON || out <= f64::EPSILON {
        return (0.0, 0.0);
    }
    (both / (mic * out).sqrt(), both / out)
}

impl Echo {
    /// Windows played something this loud (RMS, 0..1) at `ms`.
    pub fn played(&mut self, ms: u64, level: f64) {
        self.played.push_back((ms, level));
        while self.played.front().is_some_and(|p| p.0 + 1_000 < ms) {
            self.played.pop_front();
        }
    }

    /// Other loudspeakers, or headphones, now.
    pub fn forget(&mut self) {
        *self = Echo::default();
    }

    /// A frame of the microphone, this loud, at `ms`: how loud the echo in
    /// it can be.
    pub fn heard(&mut self, ms: u64, level: f64) -> f64 {
        let now = self
            .played
            .iter()
            .filter(|p| p.0 + 30 > ms && p.0 <= ms)
            .map(|p| p.1)
            .fold(0.0, f64::max);
        self.frames.push_back((level, now));
        if self.frames.len() > KEPT {
            self.frames.pop_front();
        }
        self.since += 1;
        if self.since >= EVERY {
            self.since = 0;
            self.learn();
        }
        if self.gain == 0.0 {
            return 0.0;
        }
        let end = self.frames.len();
        let last = end.saturating_sub(self.lag.saturating_sub(2));
        let first = end.saturating_sub(self.lag + 1 + RINGS);
        self.gain * self.frames.range(first..last).map(|f| f.1).fold(0.0, f64::max)
    }

    fn at_lag(&self, from: usize, lag: usize) -> (f64, f64) {
        let from = from.max(lag);
        if from >= self.frames.len() {
            return (0.0, 0.0);
        }
        alike((from..self.frames.len()).map(move |i| (self.frames[i].0, self.frames[i - lag].1)))
    }

    fn best(&self, from: usize) -> (f64, f64, usize) {
        (0..=MAX_LAG)
            .map(|lag| (self.at_lag(from, lag), lag))
            .fold(
                (0.0, 0.0, 0),
                |best, ((r, g), lag)| {
                    if r > best.0 { (r, g, lag) } else { best }
                },
            )
    }

    /// Where the last `PLAYING` frames with sound in them start, `n` frames
    /// back at least; None: not enough was played.
    fn enough(&self, n: usize) -> Option<usize> {
        let len = self.frames.len();
        let mut playing = 0;
        for i in (len.saturating_sub(LOOK_BACK.max(n))..len).rev() {
            playing += (self.frames[i].1 >= PLAYS) as usize;
            if playing >= PLAYING && len - i >= n {
                return Some(i);
            }
        }
        (playing >= PLAYING).then(|| len.saturating_sub(LOOK_BACK.max(n)))
    }

    fn learn(&mut self) {
        let Some(from) = self.enough(0) else { return };
        let (r, gain, lag) = self.best(from);
        if r >= ALIKE {
            let same = self.maybe.0 > 0 && lag.abs_diff(self.maybe.1) <= 2;
            self.maybe = (if same { self.maybe.0 + 1 } else { 1 }, lag);
            if self.maybe.0 >= TIMES {
                self.gain = if self.gain == 0.0 {
                    gain
                } else {
                    (self.gain + gain) / 2.0
                };
                self.lag = lag;
            }
            return;
        }
        self.maybe.0 = 0;
        // Much quieter than it would be: turned down, or headphones now.
        let (mut mic, mut out) = (0.0f64, 0.0f64);
        for f in self.frames.range(from..) {
            mic = mic.max(f.0);
            out = out.max(f.1);
        }
        if mic < self.gain * out / 2.0 {
            self.gain = if self.gain * out < PLAYS { 0.0 } else { self.gain / 2.0 };
        }
    }

    /// The utterance that just ended, `n` frames long, was nothing but the
    /// loudspeakers.
    pub fn only_echo(&self, n: usize) -> bool {
        let Some(from) = self.enough(n) else { return false };
        if self.gain > 0.0 {
            return (self.lag.saturating_sub(2)..=self.lag + 2).any(|lag| self.at_lag(from, lag).0 >= ONLY_ECHO);
        }
        self.best(from).0 >= ONLY_ECHO
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// How loud somebody talks: syllables of 100-300 ms with gaps, 0..0.3.
    fn talk(mut seed: u64, frames: usize) -> Vec<f64> {
        let mut out = Vec::new();
        let mut rnd = |n: u64| {
            seed = seed
                .wrapping_mul(6_364_136_223_846_793_005)
                .wrapping_add(1_442_695_040_888_963_407);
            (seed >> 33) % n
        };
        while out.len() < frames {
            let (on, off, loud) = (
                5 + rnd(11),
                if rnd(5) == 0 { 25 } else { 2 + rnd(6) },
                0.08 + rnd(200) as f64 / 1000.0,
            );
            for i in 0..on {
                out.push(loud * (1.0 - (2.0 * i as f64 / on as f64 - 1.0).powi(2) * 0.7));
            }
            out.extend((0..off).map(|_| 0.0));
        }
        out.truncate(frames);
        out
    }

    /// Runs both through it: what the echo is expected to be, by frame.
    fn run(e: &mut Echo, mic: &[f64], out: &[f64]) -> Vec<f64> {
        mic.iter()
            .enumerate()
            .map(|(i, m)| {
                let ms = 20 * (e.frames.len().max(i) as u64 + 1);
                e.played(ms, out.get(i).copied().unwrap_or(0.0));
                e.heard(ms, *m)
            })
            .collect()
    }

    fn later(x: &[f64], lag: usize, gain: f64) -> Vec<f64> {
        (0..x.len())
            .map(|i| 0.0008 + gain * i.checked_sub(lag).map_or(0.0, |j| x[j]))
            .collect()
    }

    #[test]
    fn a_video_from_the_loudspeakers_is_known_for_what_it_is() {
        let video = talk(7, 1_000);
        let mut e = Echo::default();
        let mic = later(&video, 6, 0.2);
        let expected = run(&mut e, &mic, &video);
        assert!((e.gain - 0.2).abs() < 0.05, "{}", e.gain);
        assert!(e.lag.abs_diff(6) <= 2, "{}", e.lag);
        // From a few seconds on the video itself never counts as speech.
        let last = (0..1_000)
            .filter(|&i| mic[i] > 0.003 && mic[i] > expected[i] * OVER_ECHO)
            .max();
        assert!(last < Some(320), "{last:?}");
        assert!(e.only_echo(400));
    }

    #[test]
    fn with_headphones_nothing_is_held_back() {
        for seed in 1..60 {
            let mut e = Echo::default();
            let (video, them) = (talk(seed, 1_500), talk(seed + 1_000, 1_500));
            // They listen for four seconds, say something short, then talk on.
            let mic: Vec<f64> = them
                .iter()
                .enumerate()
                .map(|(i, t)| if (200..260).contains(&i) || i > 500 { *t } else { 0.0008 })
                .collect();
            let expected = run(&mut e, &mic[..310], &video[..310]);
            assert!(expected.iter().all(|x| *x == 0.0) && !e.only_echo(110), "seed {seed}");
            let expected = run(&mut e, &mic[310..], &video[310..]);
            assert!(expected.iter().all(|x| *x == 0.0) && !e.only_echo(600), "seed {seed}");
        }
    }

    #[test]
    fn they_are_heard_over_the_video_and_after_it() {
        let video = talk(3, 1_000);
        let mut e = Echo::default();
        run(&mut e, &later(&video, 4, 0.1), &video);
        // The video is over: any word counts at once.
        assert!(*run(&mut e, &[0.0008; 60], &[]).last().unwrap() == 0.0);
        // Over it, they are louder than what is expected of it.
        let more = talk(4, 300);
        let mut both = later(&more, 4, 0.1);
        for x in &mut both[100..200] {
            *x += 0.12;
        }
        let expected = run(&mut e, &both, &more);
        let heard = (100..200).filter(|&i| both[i] > expected[i] * OVER_ECHO).count();
        assert!(heard > 95, "{heard}");
        assert!(!e.only_echo(150));
    }

    #[test]
    fn nothing_playing_or_other_loudspeakers_is_no_echo() {
        let mut e = Echo::default();
        run(&mut e, &talk(5, 400), &[]);
        assert!(e.gain == 0.0 && !e.only_echo(300));
        let video = talk(6, 600);
        run(&mut e, &later(&video, 4, 0.1), &video);
        assert!(e.gain > 0.0);
        // Headphones in: what the microphone no longer hears is forgotten.
        run(&mut e, &[0.0008; 1_500], &talk(8, 1_500));
        assert!(e.gain < 0.01, "{}", e.gain);
        e.forget();
        assert!(e.gain == 0.0 && e.frames.is_empty());
    }
}
