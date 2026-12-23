//! The brain the window talks to, found or started once and kept while the
//! window is open (the terminal client starts one per run).
//!
//! The rules are `freefall_windows::brain::ensure`'s: a launcher's brain
//! (its token in the environment) is used while it listens; in an install
//! the bundled brain is started with a fresh owner token; any other brain
//! is used but named unverified. A brain this window started is asked again
//! only once it has exited: asking `ensure` while it runs would find a
//! Freefall brain on the port and use it unverified.

use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use freefall_windows::brain::{self, Ensured};

/// Where the window's tasks connect, and the token that brain must prove.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Target {
    pub url: String,
    pub owner_token: Option<String>,
}

/// The brain shared by the window and its task threads.
#[derive(Clone)]
pub struct Slot {
    asked: String,
    exe: PathBuf,
    held: Arc<Mutex<Option<Ensured>>>,
}

impl Slot {
    /// `asked`: the brain URL (`--brain`); `exe`: this program, to find the
    /// bundled brain next to it.
    pub fn new(asked: &str, exe: &Path) -> Self {
        Slot {
            asked: asked.to_string(),
            exe: exe.to_path_buf(),
            held: Arc::new(Mutex::new(None)),
        }
    }

    /// The brain to use now, starting the bundled one when needed. Blocks
    /// up to `brain::START_WAIT` while a brain starts; the window calls it
    /// off its own thread.
    pub fn ensure(&self) -> Result<(Target, String), String> {
        self.ensure_with(&|url, exe| brain::ensure(url, exe, brain::START_WAIT))
    }

    fn ensure_with(&self, ensure: &dyn Fn(&str, &Path) -> Result<Ensured, String>) -> Result<(Target, String), String> {
        let mut held = self
            .held
            .lock()
            .map_err(|_| "the brain slot broke; close Freefall and start it again")?;
        // Ours, still running: keep it. Ours, gone: start again below.
        if let Some(e) = held.as_mut()
            && let Some(b) = e.started.as_mut()
            && b.exited().is_none()
        {
            let target = Target {
                url: e.url.clone(),
                owner_token: e.owner_token.clone(),
            };
            let said = describe(e);
            return Ok((target, said));
        }
        let e = ensure(&self.asked, &self.exe)?;
        let target = Target {
            url: e.url.clone(),
            owner_token: e.owner_token.clone(),
        };
        let said = describe(&e);
        *held = Some(e);
        Ok((target, said))
    }

    /// After a failed task: why the brain this window started stopped, if
    /// it did (its own last output), so the next task starts a new one.
    pub fn exited(&self) -> Option<String> {
        let mut held = self.held.lock().ok()?;
        let why = held.as_mut()?.started.as_mut()?.exited()?;
        *held = None;
        Some(why)
    }

    /// Stop the brain this window started (closing the window).
    pub fn release(&self) {
        if let Ok(mut held) = self.held.lock() {
            *held = None;
        }
    }
}

/// The status line for a brain.
pub fn describe(e: &Ensured) -> String {
    match (&e.started, &e.owner_token) {
        (Some(_), _) => format!(
            "Brain: started by this window at {}; it stops when the window closes",
            e.url
        ),
        (None, Some(_)) => format!("Brain: the launcher's brain at {}", e.url),
        (None, None) => format!("Brain: {} (not started by this window, so not verified)", e.url),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;

    fn ensured(url: &str, token: Option<&str>) -> Ensured {
        Ensured {
            started: None,
            url: url.into(),
            owner_token: token.map(String::from),
        }
    }

    #[test]
    fn the_status_says_whose_brain_it_is() {
        let launcher = describe(&ensured("ws://127.0.0.1:8765/v1/session", Some("t")));
        assert!(launcher.contains("launcher's brain"), "{launcher}");
        let other = describe(&ensured("ws://127.0.0.1:8765/v1/session", None));
        assert!(other.contains("not verified"), "{other}");
    }

    #[test]
    fn a_brain_not_started_here_is_asked_again_each_time() {
        // A launcher's brain may be closed between tasks: each task asks
        // ensure again, which then starts the bundled one or reports it.
        let slot = Slot::new("ws://127.0.0.1:8765/v1/session", Path::new("freefall-gui.exe"));
        let calls = Cell::new(0);
        let ensure = |url: &str, _: &Path| {
            calls.set(calls.get() + 1);
            Ok(ensured(url, Some("tok")))
        };
        let (t, said) = slot.ensure_with(&ensure).unwrap();
        assert_eq!(t.owner_token.as_deref(), Some("tok"));
        assert!(said.starts_with("Brain:"));
        slot.ensure_with(&ensure).unwrap();
        assert_eq!(calls.get(), 2);
        assert_eq!(slot.exited(), None, "no brain of ours to report");
        let failing = |_: &str, _: &Path| Err("cannot reach the brain".to_string());
        assert!(slot.ensure_with(&failing).is_err());
        slot.release();
    }
}
