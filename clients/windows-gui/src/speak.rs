//! Spoken replies: the model's words read aloud by a model in Ollama on this
//! computer (`lfm3-omni:2b`), through Ollama's OpenAI-compatible
//! `/v1/audio/speech`. Only 127.0.0.1 is ever asked, so the words never
//! leave the computer; nothing here needs a key.
//!
//! A plain HTTP/1.1 request on a loopback socket: the client adds no HTTP
//! crate for one call. OS-neutral and tested; the app plays the WAV.

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::time::Duration;

/// Where Ollama listens.
pub const OLLAMA: &str = "127.0.0.1:11434";
pub const DEFAULT_MODEL: &str = "lfm3-omni:2b";
/// Names the speaking model instead (`.scratch/freefall-app.ps1` sets the
/// copy the brain hears with: a second copy would not fit beside the
/// planner on a 16 GB GPU, and Ollama would evict one for the other).
pub const MODEL_ENV: &str = "FREEFALL_SPEAK_MODEL";

/// The Ollama model that reads replies aloud.
pub fn model() -> String {
    model_from(std::env::var(MODEL_ENV).ok())
}

fn model_from(var: Option<String>) -> String {
    var.map(|m| m.trim().to_string())
        .filter(|m| {
            !m.is_empty() && m.len() <= 200 && m.chars().all(|c| c.is_ascii_alphanumeric() || "._:/-".contains(c))
        })
        .unwrap_or_else(|| DEFAULT_MODEL.to_string())
}
pub const DEFAULT_VOICE: &str = "female-american-english";
/// Longer replies are cut: a spoken reply is a sentence or two.
pub const MAX_CHARS: usize = 400;

/// What is read aloud: the reply as plain words, cut at a sentence end
/// near MAX_CHARS.
pub fn spoken_text(reply: &str) -> String {
    let plain: String = reply
        .replace("**", "")
        .replace(['`', '#', '*', '_'], "")
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ");
    if plain.chars().count() <= MAX_CHARS {
        return plain;
    }
    let head: String = plain.chars().take(MAX_CHARS).collect();
    match head.rfind(['.', '!', '?']) {
        Some(i) if i > MAX_CHARS / 3 => head[..=i].to_string(),
        _ => format!("{}…", head.trim_end()),
    }
}

/// What of the session's news is read aloud: a reply, and an answer card
/// (the model's `answer` line, placed or not).
pub fn reply_of(s: &freefall_client_core::show::Shown) -> Option<&str> {
    use freefall_client_core::draw::Shape;
    use freefall_client_core::show::Shown;
    match s {
        Shown::Say(text) => Some(text),
        Shown::Draw(d) => match &d.shape {
            Shape::Answer { text, .. } => Some(text),
            _ => None,
        },
        _ => None,
    }
}

pub fn request(model: &str, voice: &str, text: &str) -> Vec<u8> {
    let body = serde_json::json!({
        "model": model,
        "input": text,
        "voice": voice,
        "response_format": "wav",
    })
    .to_string();
    format!(
        "POST /v1/audio/speech HTTP/1.1\r\nHost: {OLLAMA}\r\nContent-Type: application/json\r\n\
         Content-Length: {}\r\nConnection: close\r\n\r\n{body}",
        body.len()
    )
    .into_bytes()
}

fn dechunk(mut body: &[u8]) -> Result<Vec<u8>, String> {
    let mut out = Vec::new();
    loop {
        let end = body
            .windows(2)
            .position(|w| w == b"\r\n")
            .ok_or("a broken chunked answer")?;
        let size_text = std::str::from_utf8(&body[..end]).map_err(|_| "a broken chunk size")?;
        let size = usize::from_str_radix(size_text.split(';').next().unwrap_or("").trim(), 16)
            .map_err(|_| "a broken chunk size")?;
        body = &body[end + 2..];
        if size == 0 {
            return Ok(out);
        }
        if body.len() < size {
            return Err("a cut chunked answer".into());
        }
        out.extend_from_slice(&body[..size]);
        body = body.get(size + 2..).unwrap_or_default();
    }
}

/// The WAV in an HTTP answer, or why there is none.
pub fn parse_response(raw: &[u8]) -> Result<Vec<u8>, String> {
    let split = raw
        .windows(4)
        .position(|w| w == b"\r\n\r\n")
        .ok_or("no answer from Ollama")?;
    let head = String::from_utf8_lossy(&raw[..split]).to_ascii_lowercase();
    let body = &raw[split + 4..];
    let status = head.split_whitespace().nth(1).unwrap_or("");
    if status != "200" {
        return Err(format!(
            "Ollama could not speak (HTTP {status}); check that the speech model is pulled"
        ));
    }
    let body = if head.contains("transfer-encoding: chunked") {
        dechunk(body)?
    } else {
        body.to_vec()
    };
    if body.len() < 44 || &body[..4] != b"RIFF" || &body[8..12] != b"WAVE" {
        return Err("Ollama's answer was not audio".into());
    }
    Ok(body)
}

/// A streamed WAV carries placeholder sizes (0xFFFFFFFF): set the RIFF and
/// `data` sizes to what arrived, so any player takes it.
pub fn fix_sizes(mut wav: Vec<u8>) -> Vec<u8> {
    if wav.len() < 12 {
        return wav;
    }
    let total = (wav.len() - 8) as u32;
    wav[4..8].copy_from_slice(&total.to_le_bytes());
    let mut at = 12;
    while at + 8 <= wav.len() {
        let size = u32::from_le_bytes([wav[at + 4], wav[at + 5], wav[at + 6], wav[at + 7]]) as usize;
        if &wav[at..at + 4] == b"data" {
            let real = wav.len() - at - 8;
            if size > real {
                wav[at + 4..at + 8].copy_from_slice(&(real as u32).to_le_bytes());
            }
            break;
        }
        at += 8 + size + (size & 1);
    }
    wav
}

/// Ask Ollama to say `text`; the WAV.
pub fn synthesize(model: &str, voice: &str, text: &str) -> Result<Vec<u8>, String> {
    let addr: SocketAddr = OLLAMA.parse().map_err(|_| "bad Ollama address")?;
    let mut s = TcpStream::connect_timeout(&addr, Duration::from_secs(2))
        .map_err(|_| "Ollama is not running, so replies cannot be spoken".to_string())?;
    // The first reply waits while Ollama loads the model.
    s.set_read_timeout(Some(Duration::from_secs(120))).ok();
    s.write_all(&request(model, voice, text))
        .map_err(|e| format!("cannot reach Ollama: {e}"))?;
    let mut raw = Vec::new();
    s.read_to_end(&mut raw)
        .map_err(|e| format!("Ollama did not answer: {e}"))?;
    parse_response(&raw).map(fix_sizes)
}

/// How long a PCM WAV plays, from its header; zero when it is none.
pub fn length(wav: &[u8]) -> Duration {
    let rate = wav
        .get(28..32)
        .map_or(0, |b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]));
    if rate == 0 || !wav.starts_with(b"RIFF") {
        return Duration::ZERO;
    }
    Duration::from_secs_f64(wav.len().saturating_sub(44) as f64 / rate as f64)
}

/// Two soft notes that say "I'm listening" (a WAV, a quarter second).
pub fn chime() -> Vec<u8> {
    const RATE: u32 = 24_000;
    let note = |hz: f64, ms: u32| {
        let n = RATE * ms / 1000;
        (0..n).map(move |i| {
            let (t, left) = (i as f64 / RATE as f64, (n - i) as f64 / n as f64);
            let rise = (i as f64 / 120.0).min(1.0);
            ((t * hz * std::f64::consts::TAU).sin() * 0.12 * rise * left * 32767.0) as i16
        })
    };
    let pcm: Vec<u8> = note(659.3, 90)
        .chain(note(987.8, 160))
        .flat_map(i16::to_le_bytes)
        .collect();
    let mut wav = Vec::with_capacity(44 + pcm.len());
    wav.extend_from_slice(b"RIFF");
    wav.extend_from_slice(&(36 + pcm.len() as u32).to_le_bytes());
    wav.extend_from_slice(b"WAVEfmt ");
    wav.extend_from_slice(&16u32.to_le_bytes());
    wav.extend_from_slice(&1u16.to_le_bytes()); // PCM
    wav.extend_from_slice(&1u16.to_le_bytes()); // mono
    wav.extend_from_slice(&RATE.to_le_bytes());
    wav.extend_from_slice(&(RATE * 2).to_le_bytes());
    wav.extend_from_slice(&2u16.to_le_bytes());
    wav.extend_from_slice(&16u16.to_le_bytes());
    wav.extend_from_slice(b"data");
    wav.extend_from_slice(&(pcm.len() as u32).to_le_bytes());
    wav.extend_from_slice(&pcm);
    wav
}

#[cfg(test)]
mod tests {
    use super::*;

    fn wav() -> Vec<u8> {
        let mut w = b"RIFF\xff\xff\xff\xffWAVEfmt ".to_vec();
        w.resize(60, 0);
        w
    }

    #[test]
    fn replies_are_read_as_plain_words_and_long_ones_are_cut_at_a_sentence() {
        assert_eq!(
            spoken_text("**Done.** The `file`   is saved."),
            "Done. The file is saved."
        );
        let long = "This is a sentence. ".repeat(40);
        let cut = spoken_text(&long);
        assert!(cut.len() <= MAX_CHARS && cut.ends_with('.'), "{cut}");
    }

    #[test]
    fn streamed_wav_sizes_are_set_to_what_arrived() {
        let mut w = b"RIFF\xff\xff\xff\xffWAVEfmt \x10\x00\x00\x00".to_vec();
        w.extend([0u8; 16]);
        w.extend(b"data\xff\xff\xff\xff");
        w.extend([7u8; 100]);
        let f = fix_sizes(w.clone());
        assert_eq!(u32::from_le_bytes(f[4..8].try_into().unwrap()) as usize, w.len() - 8);
        assert_eq!(u32::from_le_bytes(f[40..44].try_into().unwrap()), 100);
        assert_eq!(&f[44..], &[7u8; 100][..]);
    }

    #[test]
    fn the_speaking_model_can_be_named_and_a_bad_name_is_ignored() {
        assert_eq!(model_from(None), DEFAULT_MODEL);
        assert_eq!(
            model_from(Some(" freefall-lfm3-omni-8k ".into())),
            "freefall-lfm3-omni-8k"
        );
        assert_eq!(model_from(Some("lfm3-omni:2b".into())), "lfm3-omni:2b");
        assert_eq!(model_from(Some("".into())), DEFAULT_MODEL);
        assert_eq!(
            model_from(Some("a\"b".into())),
            DEFAULT_MODEL,
            "it goes into a JSON body"
        );
    }

    #[test]
    fn replies_and_answer_cards_are_read_aloud_and_nothing_else() {
        use freefall_client_core::draw;
        use freefall_client_core::show::Shown;
        let answer = draw::parse(r#"answer "The capital of France is **Paris**.""#).unwrap();
        let card = answer.resolve(|_| None).unwrap();
        assert_eq!(
            reply_of(&Shown::Draw(card)),
            Some("The capital of France is **Paris**.")
        );
        assert_eq!(reply_of(&Shown::Say("Done.".into())), Some("Done."));
        assert_eq!(reply_of(&Shown::Keys("ctrl+s".into())), None);
    }

    #[test]
    fn the_request_is_ollamas_openai_speech_call() {
        let r = String::from_utf8(request("lfm3-omni:2b", "default", "Hi \"there\"")).unwrap();
        assert!(r.starts_with("POST /v1/audio/speech HTTP/1.1\r\n"));
        let (head, body) = r.split_once("\r\n\r\n").unwrap();
        assert!(head.contains(&format!("Content-Length: {}", body.len())));
        let v: serde_json::Value = serde_json::from_str(body).unwrap();
        assert_eq!(v["input"], "Hi \"there\"");
        assert_eq!(v["response_format"], "wav");
    }

    #[test]
    fn answers_plain_or_chunked_give_the_wav_and_errors_say_why() {
        let mut plain = b"HTTP/1.1 200 OK\r\nContent-Type: audio/wav\r\n\r\n".to_vec();
        plain.extend(wav());
        assert_eq!(parse_response(&plain).unwrap(), wav());
        let w = wav();
        let mut chunked = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n".to_vec();
        chunked.extend(format!("{:x}\r\n", 10).as_bytes());
        chunked.extend(&w[..10]);
        chunked.extend(format!("\r\n{:x}\r\n", w.len() - 10).as_bytes());
        chunked.extend(&w[10..]);
        chunked.extend(b"\r\n0\r\n\r\n");
        assert_eq!(parse_response(&chunked).unwrap(), w);
        let missing = parse_response(b"HTTP/1.1 404 Not Found\r\n\r\n{\"error\":\"model not found\"}");
        assert!(missing.unwrap_err().contains("HTTP 404"));
        assert!(parse_response(b"HTTP/1.1 200 OK\r\n\r\n{\"text\":1}").is_err());
    }

    /// Against the Ollama on this computer: FREEFALL_OLLAMA_E2E=1 with
    /// lfm3-omni:2b pulled.
    #[test]
    fn ollama_on_this_computer_speaks_a_reply() {
        if std::env::var_os("FREEFALL_OLLAMA_E2E").is_none() {
            return;
        }
        let wav = synthesize(DEFAULT_MODEL, DEFAULT_VOICE, "Done. Notepad is open.").unwrap();
        let riff = u32::from_le_bytes(wav[4..8].try_into().unwrap()) as usize;
        assert_eq!(riff, wav.len() - 8, "sizes fixed");
        assert!(wav.len() > 24_000, "about a second of audio or more: {}", wav.len());
    }

    #[test]
    fn the_chime_is_short_soft_and_a_wav() {
        let wav = chime();
        assert_eq!(length(&wav).as_millis(), 250);
        let loudest = wav[44..]
            .chunks(2)
            .map(|b| i16::from_le_bytes([b[0], b[1]]).unsigned_abs())
            .max()
            .unwrap();
        assert!((1000..5000).contains(&loudest), "{loudest}");
        assert_eq!(length(b"not a wav"), Duration::ZERO);
    }
}
