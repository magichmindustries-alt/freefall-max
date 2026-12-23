//! For tests only: recorded speech "said into the microphone". When
//! FREEFALL_MIC_INJECT names a folder, a WAV dropped into it is played into
//! the app's speech detector in real time, as if it came from the mic (the
//! real mic is ignored meanwhile), then deleted. Everything after the mic
//! runs as it does for a voice: detector, live stream, brain, task.
//! Unset (always, outside tests): nothing here runs.

use std::path::{Path, PathBuf};

use crate::vad;

pub const ENV: &str = "FREEFALL_MIC_INJECT";

/// The test folder, when the variable is set.
pub fn folder() -> Option<PathBuf> {
    std::env::var_os(ENV).filter(|v| !v.is_empty()).map(PathBuf::from)
}

/// A 16-bit PCM WAV (mono or stereo, any rate) as 24 kHz mono samples.
pub fn wav_24k(bytes: &[u8]) -> Result<Vec<i16>, String> {
    if bytes.len() < 12 || &bytes[..4] != b"RIFF" || &bytes[8..12] != b"WAVE" {
        return Err("not a WAV".into());
    }
    let (mut at, mut fmt, mut data) = (12, None, None);
    while at + 8 <= bytes.len() {
        let size = u32::from_le_bytes(bytes[at + 4..at + 8].try_into().unwrap()) as usize;
        let body = &bytes[at + 8..(at + 8 + size).min(bytes.len())];
        match &bytes[at..at + 4] {
            b"fmt " if body.len() >= 16 => fmt = Some(body),
            b"data" => data = Some(body),
            _ => {}
        }
        at += 8 + size + (size & 1);
    }
    let (fmt, data) = (fmt.ok_or("no fmt chunk")?, data.ok_or("no data chunk")?);
    let channels = u16::from_le_bytes([fmt[2], fmt[3]]).max(1) as usize;
    let rate = u32::from_le_bytes(fmt[4..8].try_into().unwrap());
    let bits = u16::from_le_bytes([fmt[14], fmt[15]]);
    if bits != 16 {
        return Err(format!("{bits}-bit audio: only 16-bit PCM"));
    }
    let mono: Vec<f32> = data
        .chunks_exact(2 * channels)
        .map(|f| {
            f.chunks_exact(2)
                .map(|c| i16::from_le_bytes([c[0], c[1]]) as f32 / 32768.0)
                .sum::<f32>()
                / channels as f32
        })
        .collect();
    Ok(vad::resample(&mono, rate))
}

/// The oldest WAV waiting in `dir`.
pub fn next_clip(dir: &Path) -> Option<PathBuf> {
    let mut clips: Vec<(std::time::SystemTime, PathBuf)> = std::fs::read_dir(dir)
        .ok()?
        .flatten()
        .filter(|e| e.path().extension().is_some_and(|x| x.eq_ignore_ascii_case("wav")))
        .filter_map(|e| Some((e.metadata().ok()?.modified().ok()?, e.path())))
        .collect();
    clips.sort();
    clips.into_iter().next().map(|(_, p)| p)
}

/// The clip then the room's quiet after it (so the detector hears the end),
/// in 20 ms frames.
pub fn frames(clip: &[i16]) -> impl Iterator<Item = &[i16]> {
    static QUIET: [i16; vad::RATE * 3 / 2] = [0; vad::RATE * 3 / 2];
    clip.chunks(vad::FRAME).chain(QUIET.chunks(vad::FRAME))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn wav(rate: u32, channels: u16, samples: &[i16]) -> Vec<u8> {
        let data: Vec<u8> = samples.iter().flat_map(|s| s.to_le_bytes()).collect();
        let mut w = b"RIFF".to_vec();
        w.extend(((36 + data.len()) as u32).to_le_bytes());
        w.extend(b"WAVEfmt ");
        w.extend(16u32.to_le_bytes());
        w.extend(1u16.to_le_bytes());
        w.extend(channels.to_le_bytes());
        w.extend(rate.to_le_bytes());
        w.extend((rate * 2 * channels as u32).to_le_bytes());
        w.extend((2 * channels).to_le_bytes());
        w.extend(16u16.to_le_bytes());
        w.extend(b"LIST\x04\x00\x00\x00INFO");
        w.extend(b"data");
        w.extend((data.len() as u32).to_le_bytes());
        w.extend(data);
        w
    }

    #[test]
    fn clips_of_any_rate_and_channels_become_24k_mono() {
        let one_s_16k = wav(16_000, 1, &vec![1000; 16_000]);
        assert_eq!(wav_24k(&one_s_16k).unwrap().len(), vad::RATE);
        let stereo = wav(48_000, 2, &[2000, 0].repeat(48_000));
        let s = wav_24k(&stereo).unwrap();
        assert_eq!(s.len(), vad::RATE);
        assert!((s[100] - 1000).abs() < 50, "the channels averaged: {}", s[100]);
        assert!(wav_24k(b"RIFF....WAVEjunk").is_err());
        assert!(wav_24k(b"not audio").is_err());
    }

    #[test]
    fn the_oldest_clip_goes_first_and_quiet_follows_it() {
        let dir = std::env::temp_dir().join(format!("ff-inject-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("b.wav"), b"x").unwrap();
        std::thread::sleep(std::time::Duration::from_millis(30));
        std::fs::write(dir.join("a.wav"), b"x").unwrap();
        std::fs::write(dir.join("notes.txt"), b"x").unwrap();
        assert_eq!(next_clip(&dir).unwrap().file_name().unwrap(), "b.wav");
        std::fs::remove_dir_all(&dir).unwrap();
        let clip = vec![1i16; vad::FRAME * 10];
        assert_eq!(frames(&clip).count(), 10 + 75);
    }
}
