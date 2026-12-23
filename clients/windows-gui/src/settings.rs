//! The app's settings, kept in `%USERPROFILE%\.freefall\settings.json` so
//! they survive a restart. Only choices live here: the consent answers stay
//! in `client-consent.json` (consent::Gate), and no key or token ever does.
//! A missing or broken file gives the defaults; unknown values are ignored.

use std::path::{Path, PathBuf};

use freefall_client_core::plan::MouseSpeed;
use freefall_client_core::protocol::Mode;
use serde_json::{Value, json};

#[derive(Debug, Clone, PartialEq)]
pub struct Settings {
    pub mode: Mode,
    pub private: bool,
    pub app: Option<String>,
    pub mouse_speed: MouseSpeed,
    /// The microphone is open while Freefall runs (always listening).
    pub listening: bool,
    /// The microphone's Windows id; None: the default one.
    pub mic: Option<String>,
    /// Read the model's replies aloud (a model in Ollama on this computer).
    pub spoken_replies: bool,
}

impl Settings {
    /// Ready with nothing to set: Drive (it clicks and types for you, the
    /// pointer gliding 60 ms across the screen, then jumping from click to
    /// click in a burst), always listening on the default microphone, replies read aloud.
    pub fn primed() -> Self {
        Settings {
            mode: Mode::Drive,
            mouse_speed: MouseSpeed::Fast,
            listening: true,
            spoken_replies: true,
            ..Settings::default()
        }
    }
}

impl Default for Settings {
    fn default() -> Self {
        Settings {
            mode: Mode::DryRun,
            private: false,
            app: None,
            mouse_speed: MouseSpeed::Normal,
            listening: true,
            mic: None,
            spoken_replies: false,
        }
    }
}

pub fn default_path() -> Option<PathBuf> {
    let home = std::env::var_os("USERPROFILE").or_else(|| std::env::var_os("HOME"))?;
    Some(Path::new(&home).join(".freefall").join("settings.json"))
}

fn mode_of(s: &str) -> Option<Mode> {
    crate::model::MODES.into_iter().find(|m| m.as_str() == s)
}

impl Settings {
    pub fn from_json(text: &str) -> Settings {
        let d = Settings::default();
        let Ok(v) = serde_json::from_str::<Value>(text) else {
            return d;
        };
        let s = |k: &str| v.get(k).and_then(Value::as_str);
        let text_of = |k: &str| {
            s(k).map(str::trim)
                .filter(|t| !t.is_empty() && t.len() <= 512)
                .map(String::from)
        };
        Settings {
            mode: s("mode").and_then(mode_of).unwrap_or(d.mode),
            private: v.get("private").and_then(Value::as_bool).unwrap_or(d.private),
            app: text_of("app"),
            mouse_speed: s("mouse_speed").and_then(MouseSpeed::parse).unwrap_or(d.mouse_speed),
            listening: v.get("listening").and_then(Value::as_bool).unwrap_or(d.listening),
            mic: text_of("mic"),
            spoken_replies: v
                .get("spoken_replies")
                .and_then(Value::as_bool)
                .unwrap_or(d.spoken_replies),
        }
    }

    pub fn to_json(&self) -> String {
        let v = json!({
            "mode": self.mode.as_str(),
            "private": self.private,
            "app": self.app,
            "mouse_speed": self.mouse_speed.as_str(),
            "listening": self.listening,
            "mic": self.mic,
            "spoken_replies": self.spoken_replies,
        });
        serde_json::to_string_pretty(&v).unwrap_or_default()
    }

    pub fn load(path: Option<&Path>) -> Settings {
        path.and_then(|p| std::fs::read_to_string(p).ok())
            .map(|t| Settings::from_json(&t))
            .unwrap_or_default()
    }

    /// Write the file (through a temporary file, so a crash never leaves
    /// half of one).
    pub fn save(&self, path: &Path) -> Result<(), String> {
        if let Some(dir) = path.parent() {
            std::fs::create_dir_all(dir).map_err(|e| format!("cannot save the settings: {e}"))?;
        }
        let tmp = path.with_extension("json.tmp");
        std::fs::write(&tmp, self.to_json()).map_err(|e| format!("cannot save the settings: {e}"))?;
        std::fs::rename(&tmp, path).map_err(|e| format!("cannot save the settings: {e}"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn settings_round_trip_and_bad_files_give_the_defaults() {
        let s = Settings {
            mode: Mode::Drive,
            private: true,
            app: Some("notepad".into()),
            mouse_speed: MouseSpeed::Slow,
            listening: false,
            mic: Some("{0.0.1.00000000}.{abc}".into()),
            spoken_replies: true,
        };
        assert_eq!(Settings::from_json(&s.to_json()), s);
        assert_eq!(Settings::from_json("not json"), Settings::default());
        let odd = Settings::from_json(r#"{"mode": "warp", "mouse_speed": 3, "app": "  ", "listening": false}"#);
        assert_eq!(odd.mode, Mode::DryRun);
        assert_eq!(odd.mouse_speed, MouseSpeed::Normal);
        assert_eq!(odd.app, None);
        assert!(!odd.listening);
        assert!(Settings::default().listening, "always listening unless turned off");
        assert!(
            !Settings::default().spoken_replies,
            "replies are spoken only when turned on"
        );
    }

    #[test]
    fn settings_save_and_load_from_a_file() {
        let dir = std::env::temp_dir().join(format!("ff-settings-{}", std::process::id()));
        let path = dir.join("settings.json");
        let s = Settings {
            mouse_speed: MouseSpeed::Fast,
            ..Settings::default()
        };
        s.save(&path).unwrap();
        assert_eq!(Settings::load(Some(&path)), s);
        assert_eq!(Settings::load(Some(&dir.join("missing.json"))), Settings::default());
        let _ = std::fs::remove_dir_all(dir);
    }
}
