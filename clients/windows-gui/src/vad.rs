//! Speech detection for always-listening: it decides from the microphone's
//! energy when speech starts and ends, and keeps a short pre-roll so the
//! first syllable is not cut. OS-neutral and tested here; the Windows mic
//! (`freefall_windows::audio`) feeds it 24 kHz mono PCM16.
//!
//! Only speech is ever sent: silence never leaves the PC, and an utterance
//! is cut at `MAX_UTTERANCE_S` (the brain's own cap is 120 s).

use std::collections::VecDeque;

/// 24 kHz mono PCM16, the brain's audio-in format.
pub const RATE: usize = 24_000;
/// Frames are 20 ms.
pub const FRAME: usize = RATE / 50;
/// Speech must last this long to count (a cough or click does not).
pub const START_MS: usize = 160;
/// Silence this long ends an utterance: longer than the pauses people make
/// between words, so nobody is cut off. It costs a short command nothing, as
/// the brain starts it in the pause (`speech.pause`).
pub const END_MS: usize = 900;
/// Kept from before the start, so the first word is whole.
pub const PREROLL_MS: usize = 300;
/// From here on the next short quiet ends an utterance...
pub const MAX_UTTERANCE_S: usize = 30;
const LONG_END_MS: usize = 240;
/// ...and here it ends whatever is being said (the brain takes 120 s).
pub const CAP_S: usize = 100;
/// Less speech than this in all is a knock or a cough, not a word.
const LEAST_VOICE_MS: usize = 200;
/// Once the brain asked for more time, sound this long is speech again; a
/// breath or a key is shorter.
const BACK_MS: usize = 100;
/// The quietest tenth of a second in this long is the room, also while
/// something counts as speech: nobody talks for that long without a gap,
/// and a fan that was switched on never has one.
const ROOM_MS: usize = 5_000;
const ROOM_PART_MS: usize = 100;
const ROOM_SHARE: f64 = 0.8;
/// Speech is this many times the noise floor...
pub const OVER_FLOOR: f64 = 4.0;
/// ...and goes on while it is this many times the floor: the end of a word
/// and a softly said one are much quieter than its start.
pub const STAYS_OVER: f64 = 2.0;
/// How much of the way to a louder and to a quieter level the floor goes in
/// one quiet frame: quiet talk must not teach it that talk is the room.
const FLOOR_UP: f64 = 0.01;
/// Of what speech has to be louder than to start over the loudspeakers, this
/// much keeps it going: the soft end of a sentence is part of it.
const STAYS_OVER_ECHO: f64 = 0.75;
const FLOOR_DOWN: f64 = 0.2;
/// ...and at least this loud (RMS, about -63 dBFS: a whisper): a quiet headset mic
/// whose room is near silent still counts as heard.
pub const VOICE_MIN: f64 = 0.0007;

#[derive(Debug, Clone, PartialEq)]
pub enum Heard {
    /// The level now, 0..1, for the mic glow (every frame).
    Level(f64),
    /// Speech started.
    Start,
    /// Speech audio to send, PCM16 LE bytes (the pre-roll first).
    Audio(Vec<u8>),
    /// The utterance ended. False: it was a knock, not speech.
    End(bool),
}

pub struct Vad {
    /// The noise floor (RMS, 0..1), tracked while quiet.
    floor: f64,
    pending: Vec<i16>,
    preroll: std::collections::VecDeque<Vec<i16>>,
    /// Frames of speech before the start (counted to START_MS); a quiet
    /// frame between two syllables takes one off instead of all.
    voiced: usize,
    /// Frames of silence in a row in speech (counted to END_MS).
    quiet: usize,
    speaking: bool,
    /// Silence that ends this utterance, when longer than END_MS (`wait`).
    patience: usize,
    /// Frames of speech in a row in a pause the brain asked to wait out.
    back: usize,
    /// Frames sent in this utterance, and those of them with speech.
    sent: usize,
    spoken: usize,
    /// The level of this tenth of a second so far (sum, frames), and those
    /// of the last ROOM_MS.
    part: (f64, usize),
    parts: VecDeque<f64>,
    /// Frames held while deciding whether it is speech.
    held: Vec<Vec<i16>>,
}

fn ms_frames(ms: usize) -> usize {
    ms / 20
}

fn bytes(samples: &[i16]) -> Vec<u8> {
    samples.iter().flat_map(|s| s.to_le_bytes()).collect()
}

/// RMS of a frame, 0..1.
pub fn rms(frame: &[i16]) -> f64 {
    if frame.is_empty() {
        return 0.0;
    }
    let sum: f64 = frame.iter().map(|&s| (s as f64 / 32768.0).powi(2)).sum();
    (sum / frame.len() as f64).sqrt()
}

impl Default for Vad {
    fn default() -> Self {
        Vad::new()
    }
}

impl Vad {
    pub fn new() -> Self {
        Vad {
            floor: 0.003,
            pending: Vec::new(),
            preroll: std::collections::VecDeque::new(),
            voiced: 0,
            quiet: 0,
            speaking: false,
            patience: 0,
            back: 0,
            sent: 0,
            spoken: 0,
            part: (0.0, 0),
            parts: VecDeque::new(),
            held: Vec::new(),
        }
    }

    /// The sentence is not over (`speech.pause`): this pause ends the
    /// utterance only after `ms` of quiet.
    pub fn wait(&mut self, ms: usize) {
        if self.speaking {
            self.patience = ms;
        }
    }

    /// The last frame of this utterance was speech, not a pause in it.
    pub fn voiced(&self) -> bool {
        self.speaking && self.quiet == 0
    }

    pub fn speaking(&self) -> bool {
        self.speaking
    }

    /// Speech when the frame is well over the noise floor, and over an
    /// absolute minimum (a silent room's floor is near zero).
    fn is_voice(&self, level: f64) -> bool {
        level > self.threshold()
    }

    fn threshold(&self) -> f64 {
        (self.floor * OVER_FLOOR).max(VOICE_MIN)
    }

    /// Feed samples; returns what was heard, in order.
    pub fn push(&mut self, samples: &[i16]) -> Vec<Heard> {
        self.push_over(samples, |_| 0.0)
    }

    /// The same while something plays: `echo` tells for each frame (its
    /// loudness) how loud the loudspeakers can be in it.
    pub fn push_over(&mut self, samples: &[i16], mut echo: impl FnMut(f64) -> f64) -> Vec<Heard> {
        self.pending.extend_from_slice(samples);
        let mut out = Vec::new();
        while self.pending.len() >= FRAME {
            let frame: Vec<i16> = self.pending.drain(..FRAME).collect();
            let over = echo(rms(&frame)) * crate::echo::OVER_ECHO;
            self.frame(frame, over, &mut out);
        }
        out
    }

    /// The room got louder: a floor that only learns in the quiet would take
    /// a fan for speech from then on.
    fn learn_the_room(&mut self, level: f64) {
        self.part = (self.part.0 + level, self.part.1 + 1);
        if self.part.1 < ms_frames(ROOM_PART_MS) {
            return;
        }
        let part = self.part.0 / self.part.1 as f64;
        self.part = (0.0, 0);
        self.parts.push_back(part);
        if self.parts.len() > ROOM_MS / ROOM_PART_MS {
            self.parts.pop_front();
            let lowest = self.parts.iter().copied().fold(f64::INFINITY, f64::min);
            self.floor = self.floor.max(lowest * ROOM_SHARE);
        }
    }

    /// Frames of the utterance so far (or of the one that just ended).
    pub fn length(&self) -> usize {
        self.sent
    }

    fn frame(&mut self, frame: Vec<i16>, over: f64, out: &mut Vec<Heard>) {
        let level = rms(&frame);
        self.learn_the_room(level);
        let voice = if self.speaking {
            level
                > (self.floor * STAYS_OVER)
                    .max(VOICE_MIN / 2.0)
                    .max(over * STAYS_OVER_ECHO)
        } else {
            self.is_voice(level) && level > over
        };
        // Shown level: relative to the floor, squashed into 0..1.
        let shown = ((level / self.threshold()) - 0.5).clamp(0.0, 4.0) / 4.0;
        out.push(Heard::Level(if voice { shown.max(0.25) } else { shown.min(0.2) }));
        if !self.speaking {
            if voice {
                self.voiced += 1;
                self.held.push(frame);
                if self.voiced >= ms_frames(START_MS) {
                    self.speaking = true;
                    self.patience = 0;
                    self.quiet = 0;
                    self.back = 0;
                    self.sent = 0;
                    self.spoken = self.voiced;
                    out.push(Heard::Start);
                    let mut first: Vec<i16> = self.preroll.drain(..).flatten().collect();
                    for f in self.held.drain(..) {
                        first.extend(f);
                    }
                    self.sent += first.len() / FRAME;
                    out.push(Heard::Audio(bytes(&first)));
                }
            } else {
                // Not speech: the floor learns, and once no syllable is
                // pending, what was held becomes pre-roll.
                self.voiced = self.voiced.saturating_sub(1);
                if self.voiced > 0 {
                    self.held.push(frame);
                } else {
                    for f in self.held.drain(..) {
                        self.preroll.push_back(f);
                    }
                    self.preroll.push_back(frame);
                    while self.preroll.len() > ms_frames(PREROLL_MS) {
                        self.preroll.pop_front();
                    }
                }
                let step = if level > self.floor { FLOOR_UP } else { FLOOR_DOWN };
                self.floor += (level - self.floor) * step;
            }
            return;
        }
        self.spoken += voice as usize;
        self.back = if voice { self.back + 1 } else { 0 };
        if voice && (self.patience == 0 || self.quiet == 0 || self.back >= ms_frames(BACK_MS)) {
            // They went on: the next pause is judged by itself.
            self.quiet = 0;
            if self.back >= ms_frames(BACK_MS) {
                self.patience = 0;
            }
        } else {
            self.quiet += 1;
        }
        self.sent += 1;
        out.push(Heard::Audio(bytes(&frame)));
        let long = self.sent >= MAX_UTTERANCE_S * 50;
        let end = if long { LONG_END_MS } else { END_MS.max(self.patience) };
        if self.quiet >= ms_frames(end) || self.sent >= CAP_S * 50 {
            self.speaking = false;
            self.voiced = 0;
            self.quiet = 0;
            out.push(Heard::End(self.spoken >= ms_frames(LEAST_VOICE_MS)));
        }
    }

    /// Muted or stopped: forget everything held (nothing is sent later).
    /// Returns End when an utterance was cut, so the brain is told.
    pub fn reset(&mut self) -> Option<Heard> {
        let was = self.speaking;
        self.pending.clear();
        self.preroll.clear();
        self.held.clear();
        self.voiced = 0;
        self.quiet = 0;
        self.speaking = false;
        was.then_some(Heard::End(false))
    }
}

/// Mono f32 or i16 at any rate to 24 kHz PCM16: for a mic that will not
/// convert itself. Linear interpolation is plenty for speech recognition.
pub fn resample(input: &[f32], from_rate: u32) -> Vec<i16> {
    if from_rate == RATE as u32 {
        return input.iter().map(|&s| (s.clamp(-1.0, 1.0) * 32767.0) as i16).collect();
    }
    let step = from_rate as f64 / RATE as f64;
    let n = (input.len() as f64 / step) as usize;
    (0..n)
        .map(|i| {
            let pos = i as f64 * step;
            let j = pos as usize;
            let frac = (pos - j as f64) as f32;
            let a = input.get(j).copied().unwrap_or(0.0);
            let b = input.get(j + 1).copied().unwrap_or(a);
            ((a + (b - a) * frac).clamp(-1.0, 1.0) * 32767.0) as i16
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tone(ms: usize, amp: f64) -> Vec<i16> {
        (0..RATE * ms / 1000)
            .map(|i| ((i as f64 * 0.07).sin() * amp * 32767.0) as i16)
            .collect()
    }

    fn audio_len(out: &[Heard]) -> usize {
        out.iter()
            .map(|h| if let Heard::Audio(b) = h { b.len() / 2 } else { 0 })
            .sum()
    }

    #[test]
    fn speech_starts_after_a_moment_ends_after_silence_and_keeps_its_preroll() {
        let mut v = Vad::new();
        let quiet = v.push(&tone(1000, 0.001));
        assert!(
            !quiet.iter().any(|h| matches!(h, Heard::Start | Heard::Audio(_))),
            "silence sends nothing"
        );
        let blip = v.push(&tone(60, 0.3));
        assert!(!blip.contains(&Heard::Start), "too short to be speech");
        v.push(&tone(200, 0.001));
        let speech = v.push(&tone(1000, 0.3));
        assert!(speech.contains(&Heard::Start));
        // Everything said is sent, plus the pre-roll (and the blip within it).
        assert!(audio_len(&speech) >= RATE * 1000 / 1000);
        let tail = v.push(&tone(1000, 0.001));
        assert!(tail.contains(&Heard::End(true)));
        let after_end = tail.iter().position(|h| *h == Heard::End(true)).unwrap();
        assert!(
            !tail[after_end..].iter().any(|h| matches!(h, Heard::Audio(_))),
            "nothing after the end"
        );
        assert!(!v.speaking());
    }

    #[test]
    fn a_quiet_headset_mic_in_a_silent_room_is_heard() {
        // Measured on a wired headset: floor 0.0001, speech peaks 0.015.
        let mut v = Vad::new();
        v.push(&tone(2000, 0.00014));
        let heard = v.push(&tone(600, 0.009));
        assert!(heard.contains(&Heard::Start), "speech at rms 0.006 over a 0.0001 floor");
        // Over a noisy laptop mic, the same level is the room, not speech.
        let mut v = Vad::new();
        v.push(&tone(3000, 0.004));
        assert!(!v.push(&tone(600, 0.009)).contains(&Heard::Start));
    }

    #[test]
    fn a_pause_between_words_ends_nothing_and_a_hanging_sentence_gets_longer() {
        let mut v = Vad::new();
        v.push(&tone(500, 0.001));
        assert!(v.push(&tone(700, 0.3)).contains(&Heard::Start));
        assert!(
            !v.push(&tone(700, 0.001)).contains(&Heard::End(true)),
            "they are thinking"
        );
        assert!(!v.voiced());
        v.push(&tone(300, 0.3));
        assert!(v.voiced());
        v.wait(2500);
        assert!(
            !v.push(&tone(2300, 0.001)).contains(&Heard::End(true)),
            "search for ..."
        );
        assert!(v.push(&tone(400, 0.001)).contains(&Heard::End(true)));
        // Once they went on, the next pause is an ordinary one.
        v.push(&tone(700, 0.3));
        v.wait(2500);
        v.push(&tone(1500, 0.001));
        v.push(&tone(300, 0.3));
        assert!(v.push(&tone(1000, 0.001)).contains(&Heard::End(true)));
        // The next utterance is an ordinary one again.
        assert!(v.push(&tone(700, 0.3)).contains(&Heard::Start));
        assert!(v.push(&tone(1000, 0.001)).contains(&Heard::End(true)));
    }

    #[test]
    fn the_soft_end_of_a_sentence_is_part_of_it() {
        let mut v = Vad::new();
        v.push(&tone(2000, 0.002));
        assert!(v.push(&tone(600, 0.1)).contains(&Heard::Start));
        // Too soft to start speech, loud enough to be the rest of it.
        let mut fresh = Vad::new();
        fresh.push(&tone(2000, 0.002));
        assert!(!fresh.push(&tone(1500, 0.006)).contains(&Heard::Start));
        assert!(!v.push(&tone(1500, 0.006)).contains(&Heard::End(true)));
    }

    #[test]
    fn quiet_talk_does_not_become_the_room_and_a_loud_room_is_forgotten() {
        let mut v = Vad::new();
        v.push(&tone(2000, 0.002));
        // Someone murmurs for four seconds, then says something.
        v.push(&tone(4000, 0.0075));
        assert!(v.push(&tone(600, 0.04)).contains(&Heard::Start), "floor {}", v.floor);
        let mut v = Vad::new();
        v.push(&tone(60_000, 0.012));
        v.push(&tone(400, 0.001));
        assert!(v.push(&tone(600, 0.02)).contains(&Heard::Start), "floor {}", v.floor);
    }

    #[test]
    fn a_dip_between_two_short_syllables_does_not_start_over() {
        let mut v = Vad::new();
        v.push(&tone(1000, 0.001));
        let mut heard = v.push(&tone(120, 0.3));
        heard.extend(v.push(&tone(40, 0.001)));
        heard.extend(v.push(&tone(120, 0.3)));
        assert!(heard.contains(&Heard::Start), "\"open\" with a dip in it");
    }

    #[test]
    fn the_level_rises_with_speech() {
        let mut v = Vad::new();
        v.push(&tone(500, 0.001));
        let lvl = |out: Vec<Heard>| {
            out.iter()
                .filter_map(|h| if let Heard::Level(l) = h { Some(*l) } else { None })
                .fold(0.0, f64::max)
        };
        let quiet = lvl(v.push(&tone(200, 0.001)));
        let loud = lvl(v.push(&tone(200, 0.3)));
        assert!(quiet < 0.25 && loud >= 0.25, "{quiet} {loud}");
    }

    #[test]
    fn a_long_utterance_is_cut_in_a_gap_and_mute_forgets_everything() {
        let mut v = Vad::new();
        v.push(&tone(300, 0.001));
        // Words of 1.7 s with gaps of 0.3 s: none ends it before 30 s.
        let mut ended = None;
        for i in 0..20 {
            assert!(
                !v.push(&tone(1700, 0.3)).contains(&Heard::End(true)),
                "never inside a word ({i})"
            );
            if v.push(&tone(300, 0.001)).contains(&Heard::End(true)) {
                ended = Some(i);
                break;
            }
        }
        assert_eq!(ended, Some(14), "in the first gap after 30 s");
        let mut v = Vad::new();
        v.push(&tone(300, 0.001));
        v.push(&tone(400, 0.3));
        assert_eq!(v.reset(), Some(Heard::End(false)));
        assert_eq!(v.reset(), None);
        assert!(!v.push(&tone(100, 0.001)).iter().any(|h| matches!(h, Heard::Audio(_))));
    }

    #[test]
    fn a_fan_that_was_switched_on_becomes_the_room() {
        let mut v = Vad::new();
        v.push(&tone(2000, 0.0015));
        let on = v.push(&tone(8000, 0.02));
        assert!(
            on.iter().any(|h| matches!(h, Heard::End(_))),
            "it is no speech that never ends"
        );
        assert!(
            !v.push(&tone(5000, 0.02)).contains(&Heard::Start),
            "nor does it start again"
        );
        assert!(
            v.push(&tone(600, 0.2)).contains(&Heard::Start),
            "they are heard over it"
        );
        // A long sentence with ordinary gaps is not taken for a room.
        let mut v = Vad::new();
        v.push(&tone(1000, 0.001));
        for _ in 0..10 {
            v.push(&tone(900, 0.1));
            assert!(!v.push(&tone(120, 0.002)).iter().any(|h| matches!(h, Heard::End(_))));
        }
        assert!(v.floor < 0.004, "floor {}", v.floor);
    }

    #[test]
    fn a_breath_does_not_take_the_extra_time_away() {
        let mut v = Vad::new();
        v.push(&tone(500, 0.001));
        v.push(&tone(700, 0.3));
        v.push(&tone(300, 0.001));
        v.wait(2500);
        v.push(&tone(700, 0.001));
        v.push(&tone(40, 0.02)); // a breath
        assert!(
            !v.push(&tone(1300, 0.001)).contains(&Heard::End(true)),
            "search for ... red shoes"
        );
        assert!(v.push(&tone(400, 0.001)).contains(&Heard::End(true)));
    }

    #[test]
    fn a_knock_is_no_word() {
        let mut v = Vad::new();
        v.push(&tone(500, 0.001));
        let mut heard = v.push(&tone(165, 0.3));
        heard.extend(v.push(&tone(1000, 0.0005)));
        assert!(!heard.contains(&Heard::End(true)), "{:?}", v.spoken);
        // "No" is one.
        let mut heard = v.push(&tone(260, 0.3));
        heard.extend(v.push(&tone(1000, 0.0005)));
        assert!(heard.contains(&Heard::End(true)));
    }

    #[test]
    fn resampling_keeps_the_duration() {
        let one_second = vec![0.5f32; 48_000];
        assert_eq!(resample(&one_second, 48_000).len(), RATE);
        assert_eq!(resample(&vec![0.5f32; 16_000], 16_000).len(), RATE);
        assert_eq!(resample(&[1.5], 24_000), vec![32767]);
    }
}
