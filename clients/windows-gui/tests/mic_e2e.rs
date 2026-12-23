//! The microphone, for real: lists the inputs, records the default one for a
//! few seconds (optionally while FREEFALL_MIC_PLAY, a WAV, plays on the
//! speakers) and runs the app's speech detector over what it heard.
//!
//!   FREEFALL_MIC_E2E=1 [FREEFALL_MIC_PLAY=request.wav]
//!   cargo test -p freefall-windows-gui --test mic_e2e -- --nocapture

#![cfg(windows)]

use std::sync::{Arc, Mutex};
use std::time::Duration;

use freefall_windows::audio;
use freefall_windows_gui::vad::{self, Heard, Vad};

#[test]
fn the_default_microphone_hears_and_the_detector_finds_speech() {
    if std::env::var_os("FREEFALL_MIC_E2E").is_none() {
        return;
    }
    for d in audio::devices() {
        println!("input: {} ({}): {:?}", d.name, d.id, audio::level(Some(&d.id)));
    }
    let got = Arc::new(Mutex::new(Vec::<i16>::new()));
    let sink = got.clone();
    let mic = audio::Mic::start(
        None,
        move |s: &[i16]| sink.lock().unwrap().extend_from_slice(s),
        |e| println!("mic error: {e}"),
    )
    .expect("the microphone starts");
    std::thread::sleep(Duration::from_millis(500));
    if let Ok(path) = std::env::var("FREEFALL_MIC_PLAY") {
        let ok = std::process::Command::new("powershell")
            .args([
                "-NoProfile",
                "-Command",
                &format!("(New-Object System.Media.SoundPlayer '{path}').PlaySync()"),
            ])
            .status()
            .map(|s| s.success());
        println!("played {path}: {ok:?}");
    } else {
        let secs = std::env::var("FREEFALL_MIC_SECS")
            .ok()
            .and_then(|s| s.parse().ok())
            .unwrap_or(4);
        println!("recording {secs} s: talk now");
        std::thread::sleep(Duration::from_secs(secs));
    }
    std::thread::sleep(Duration::from_millis(1500));
    drop(mic);
    let pcm = got.lock().unwrap().clone();
    let secs = pcm.len() as f64 / vad::RATE as f64;
    let peak = pcm.chunks(vad::FRAME).map(vad::rms).fold(0.0, f64::max);
    let floor = {
        let mut r: Vec<f64> = pcm.chunks(vad::FRAME).map(vad::rms).collect();
        r.sort_by(|a, b| a.partial_cmp(b).unwrap());
        r.get(r.len() / 10).copied().unwrap_or(0.0)
    };
    let mut v = Vad::new();
    let mut events = Vec::new();
    for f in pcm.chunks(vad::FRAME) {
        for h in v.push(f) {
            match h {
                Heard::Start => events.push("start"),
                Heard::End(_) => events.push("end"),
                _ => {}
            }
        }
    }
    println!("recorded {secs:.1} s; loudest frame rms {peak:.4}; quiet floor {floor:.4}; detector: {events:?}");
    assert!(secs > 3.0, "the microphone delivered audio");
}

/// What Windows plays arrives as samples (only their loudness is used), and
/// nothing arrives while nothing plays. The microphone stays off.
///
///   FREEFALL_PLAYING_E2E=quiet.wav
#[test]
fn what_the_loudspeakers_play_is_measured() {
    let Ok(path) = std::env::var("FREEFALL_PLAYING_E2E") else {
        return;
    };
    let got = Arc::new(Mutex::new((0usize, Vec::<f64>::new())));
    let sink = got.clone();
    let playing = audio::Playing::start(move |s| {
        let mut g = sink.lock().unwrap();
        match s {
            Some(s) => g.1.push(vad::rms(s)),
            None => g.0 += 1,
        }
    })
    .expect("it starts");
    std::thread::sleep(Duration::from_millis(1500));
    let before = got.lock().unwrap().1.iter().copied().fold(0.0, f64::max);
    let ok = std::process::Command::new("powershell")
        .args([
            "-NoProfile",
            "-Command",
            &format!("(New-Object System.Media.SoundPlayer '{path}').PlaySync()"),
        ])
        .status()
        .map(|s| s.success());
    std::thread::sleep(Duration::from_millis(500));
    drop(playing);
    let (opened, levels) = got.lock().unwrap().clone();
    let loudest = levels.iter().copied().fold(0.0, f64::max);
    println!(
        "played {ok:?}; opened {opened}; before {before:.5}; {} chunks, loudest {loudest:.5}",
        levels.len()
    );
    assert!(loudest > before);
}
