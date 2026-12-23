//! Speech, end to end, against a real brain: a recorded request goes through
//! the app's own speech detector at real-time pace and streams live to the
//! brain, which transcribes it (with its speech-to-text, e.g. lfm3-omni in
//! Ollama) and starts the task. Measures how long after the last word the
//! words were heard. Fake screen and input: nothing on this desktop is
//! touched.
//!
//!   FREEFALL_VOICE_E2E=ws://127.0.0.1:8798/v1/session
//!   FREEFALL_VOICE_WAV=request.wav (16-bit mono; any rate)
//!   FREEFALL_VOICE_ROOM=room-talk.wav (optional: must start nothing)
//!   cargo test -p freefall-windows-gui --test voice_e2e -- --nocapture

use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::mpsc::channel;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use freefall_client_core::fakes;
use freefall_client_core::protocol::Mode;
use freefall_client_core::runner::{Args, RunHooks};
use freefall_windows_gui::run::{self, Extras, Live, Speech};
use freefall_windows_gui::vad::{self, Heard, Vad};

fn wav_24k(path: &str) -> Vec<i16> {
    let b = std::fs::read(path).unwrap_or_else(|e| panic!("{path}: {e}"));
    let rate = u32::from_le_bytes(b[24..28].try_into().unwrap());
    let mut at = 12;
    while &b[at..at + 4] != b"data" {
        at += 8 + u32::from_le_bytes(b[at + 4..at + 8].try_into().unwrap()) as usize;
    }
    let data = &b[at + 8..];
    let f: Vec<f32> = data
        .chunks_exact(2)
        .map(|c| i16::from_le_bytes([c[0], c[1]]) as f32 / 32768.0)
        .collect();
    vad::resample(&f, rate)
}

struct Said {
    entries: Vec<(Duration, String)>,
    /// From the start, when the last word was over.
    words_end: Duration,
}

/// Say `path` to the brain the way the app does, and stop once it was
/// heard (or ignored).
fn say(brain: &str, path: &str) -> Said {
    let pcm = wav_24k(path);
    let words_end = Duration::from_secs_f64(pcm.len() as f64 / vad::RATE as f64);
    let (tx, rx) = channel();
    let stop = Arc::new(AtomicBool::new(false));
    let patience = Arc::new(AtomicUsize::new(0));
    let asked = patience.clone();
    let t0 = Instant::now();
    // The microphone: 20 ms frames in real time, then the room's quiet.
    let speaker = std::thread::spawn(move || {
        let mut v = Vad::new();
        let mut live = Some(tx);
        let quiet = vec![0i16; vad::RATE * 4];
        for (i, frame) in pcm.chunks(vad::FRAME).chain(quiet.chunks(vad::FRAME)).enumerate() {
            let due = t0 + Duration::from_millis(20 * i as u64);
            if let Some(wait) = due.checked_duration_since(Instant::now()) {
                std::thread::sleep(wait);
            }
            let wait = asked.swap(0, Ordering::SeqCst);
            if wait > 0 {
                v.wait(wait);
            }
            for h in v.push(frame) {
                if let Some(l) = &live {
                    match h {
                        Heard::Audio(b) => {
                            let _ = l.send(Live::Audio(b, v.voiced()));
                        }
                        Heard::End(speech) => {
                            let _ = l.send(if speech { Live::End(false) } else { Live::Drop });
                            live = None;
                        }
                        _ => {}
                    }
                }
            }
        }
    });
    let entries = Arc::new(Mutex::new(Vec::new()));
    let seen = entries.clone();
    let stopper = stop.clone();
    let a = Args {
        brain: brain.into(),
        text: None,
        mode: Mode::DryRun,
        private: None,
        fake: false,
        seconds: 60,
        yes: true,
        mouse_speed: Default::default(),
    };
    let extras = Extras {
        observer: Some(Box::new(move |s| {
            println!("{:>6.2} s  shown {s:?}", t0.elapsed().as_secs_f64())
        })),
        speech: Some(Speech::Live(rx)),
        inbox: None,
        patience: Some(patience),
    };
    let result = run::run_task_with(
        "freefall-windows/0.3",
        &a,
        fakes::backends(None).0,
        RunHooks::fake(),
        stop,
        extras,
        &mut |e| {
            let at = t0.elapsed();
            println!("{:>6.2} s  {}", at.as_secs_f64(), e.text);
            // Heard (or ignored): the rest is the model planning; stop there.
            if e.text.starts_with("heard: ") {
                stopper.store(true, Ordering::SeqCst);
            }
            seen.lock().unwrap().push((at, e.text));
        },
    );
    speaker.join().unwrap();
    if let Err(e) = result {
        println!("run ended: {e}");
    }
    let entries = entries.lock().unwrap().clone();
    Said { entries, words_end }
}

/// Every clip of a folder, one line each: what was heard, or why not, and
/// how long after the last word (FREEFALL_VOICE_CLIPS).
#[test]
fn a_folder_of_clips_is_heard_and_reported() {
    let (Some(brain), Some(dir)) = (
        std::env::var("FREEFALL_VOICE_E2E").ok(),
        std::env::var("FREEFALL_VOICE_CLIPS").ok(),
    ) else {
        return;
    };
    let mut clips: Vec<_> = std::fs::read_dir(dir).unwrap().map(|e| e.unwrap().path()).collect();
    clips.sort();
    for clip in clips {
        let said = say(&brain, &clip.to_string_lossy());
        let news = said.entries.iter().filter(|(_, t)| {
            ["heard: ", "Not for", "No speech", "called: ", "not speech"]
                .iter()
                .any(|p| t.starts_with(p))
        });
        let line: Vec<String> = news
            .map(|(at, t)| format!("{t} [{:+.2} s]", at.as_secs_f64() - said.words_end.as_secs_f64()))
            .collect();
        println!(
            "CLIP {}: {}",
            clip.file_stem().unwrap().to_string_lossy(),
            line.join(" | ")
        );
    }
}

#[test]
fn a_spoken_request_is_heard_soon_after_the_last_word() {
    let (Some(brain), Some(wav)) = (
        std::env::var("FREEFALL_VOICE_E2E").ok(),
        std::env::var("FREEFALL_VOICE_WAV").ok(),
    ) else {
        return;
    };
    let said = say(&brain, &wav);
    let heard = said
        .entries
        .iter()
        .find(|(_, t)| t.starts_with("heard: "))
        .unwrap_or_else(|| panic!("never heard: {:?}", said.entries));
    let sent = said.entries.iter().find(|(_, t)| t.starts_with("speech sent")).unwrap();
    let after = heard.0.saturating_sub(said.words_end);
    println!(
        "words end {:.2} s; utterance closed {:.2} s; heard {:.2} s: {:.2} s after the last word",
        said.words_end.as_secs_f64(),
        sent.0.as_secs_f64(),
        heard.0.as_secs_f64(),
        after.as_secs_f64()
    );
    assert!(heard.1.to_lowercase().contains("notepad"), "{}", heard.1);
    assert!(
        after < Duration::from_millis(2_500),
        "heard {after:?} after the last word"
    );
}

#[test]
fn room_talk_streams_and_starts_nothing() {
    let (Some(brain), Some(wav)) = (
        std::env::var("FREEFALL_VOICE_E2E").ok(),
        std::env::var("FREEFALL_VOICE_ROOM").ok(),
    ) else {
        return;
    };
    let said = say(&brain, &wav);
    assert!(
        !said.entries.iter().any(|(_, t)| t.starts_with("heard: ")),
        "{:?}",
        said.entries
    );
    assert!(
        said.entries.iter().any(|(_, t)| t.contains("Not for Freefall")),
        "{:?}",
        said.entries
    );
}
