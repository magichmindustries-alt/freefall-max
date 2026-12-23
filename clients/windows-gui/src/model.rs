//! What the window asks for, checked and turned into a run, OS-neutral.
//!
//! The window only shows these choices and texts; every rule lives here and
//! is tested on any OS.

use freefall_client_core::plan::MouseSpeed;
use freefall_client_core::protocol::{DEFAULT_BRAIN_URL, Mode};
use freefall_client_core::runner::Args;

/// How long one task may run before the window gives up on it. A model on
/// this computer can take two minutes to load and over a minute per screen,
/// so this is far above the terminal client's 30 s; Stop and Esc twice end
/// a task at any time.
pub const TASK_SECONDS: u64 = 900;

/// The modes in the picker, in order.
pub const MODES: [Mode; 4] = [Mode::DryRun, Mode::Guide, Mode::Background, Mode::Drive];

/// Whether this client may run drive mode (the whole screen, the real mouse
/// and keyboard). The core refuses it until its consent flow exists and the
/// drive fixes have run on a real Windows desktop (`runner::parse_args`);
/// the window follows the same rule, so drive shows but cannot start.
pub fn drive_available() -> bool {
    freefall_client_core::runner::parse_args(&["--mode".into(), "drive".into()]).is_ok()
}

/// The picker's words for a mode.
pub fn mode_label(mode: Mode) -> &'static str {
    match mode {
        Mode::DryRun => "Dry run: plan and show, never act",
        Mode::Guide => "Guide: explain and point, never act",
        Mode::Background => "Background: act inside one app",
        Mode::Drive if drive_available() => "Drive: the real mouse and keyboard",
        Mode::Drive => "Drive: not available yet",
    }
}

/// The speed picker's words.
pub fn speed_label(speed: MouseSpeed) -> &'static str {
    match speed {
        MouseSpeed::Slow => "Slow",
        MouseSpeed::Normal => "Normal",
        MouseSpeed::Fast => "Fast",
        MouseSpeed::Instant => "Instant",
    }
}

/// Background acts only on a bound app: Private mode is always on for it.
pub fn private_required(mode: Mode) -> bool {
    mode == Mode::Background
}

/// What the user chose in the window.
#[derive(Debug, Clone, PartialEq)]
pub struct Form {
    pub brain: String,
    pub text: String,
    pub mode: Mode,
    /// Private mode: share only the windows of `app`.
    pub private: bool,
    /// The app Private mode binds, by executable name (`notepad`).
    pub app: Option<String>,
    /// How fast the real pointer glides in Drive mode.
    pub mouse_speed: MouseSpeed,
}

impl Form {
    pub fn new(brain: &str) -> Self {
        Form {
            brain: brain.to_string(),
            text: String::new(),
            mode: Mode::DryRun,
            private: false,
            app: None,
            mouse_speed: MouseSpeed::Normal,
        }
    }

    /// The app shared, when Private mode is on (or required) and one is picked.
    fn shared_app(&self) -> Option<&str> {
        (self.private || private_required(self.mode))
            .then_some(self.app.as_deref())
            .flatten()
            .map(str::trim)
            .filter(|a| !a.is_empty())
    }

    /// The run this form asks for, or what is missing, in the window's words.
    pub fn args(&self) -> Result<Args, String> {
        let text = self.text.trim();
        if text.is_empty() {
            return Err("Type what Freefall should do first.".into());
        }
        self.run(Some(text.to_string()))
    }

    /// The run for a spoken request: the same checks, the words come as audio.
    pub fn speech_args(&self) -> Result<Args, String> {
        self.run(None)
    }

    fn run(&self, text: Option<String>) -> Result<Args, String> {
        if self.mode == Mode::Drive && !drive_available() {
            return Err(
                "Drive mode is not available yet. Use dry run or guide to see what Freefall would do, \
                 or background to let it act inside one app."
                    .into(),
            );
        }
        let wants_private = self.private || private_required(self.mode);
        let private = self.shared_app().map(str::to_string);
        if wants_private && private.is_none() {
            return Err(if private_required(self.mode) {
                "Background mode acts inside one app: pick the app first.".into()
            } else {
                "Private mode shares one app: pick the app first.".into()
            });
        }
        Ok(Args {
            brain: self.brain.clone(),
            text,
            mode: self.mode,
            private,
            fake: false,
            seconds: TASK_SECONDS,
            yes: false,
            mouse_speed: self.mouse_speed,
        })
    }

    /// What is shared and how to stop, shown before Start and again in the
    /// log once the user accepted the recipients.
    pub fn sharing(&self) -> String {
        let what = match self.shared_app() {
            Some(app) => format!("only the windows of {app} (Private mode)"),
            None if self.private || private_required(self.mode) => "only the app you pick (Private mode)".into(),
            None => "your full screen (display 1)".into(),
        };
        let acts = match self.mode {
            Mode::DryRun => "It plans and shows each step, and never clicks or types.",
            Mode::Guide => "It explains and points, and never clicks or types.",
            Mode::Background => {
                "It clicks and types inside that app only, without moving your mouse or using your keyboard."
            }
            Mode::Drive => "It uses your real mouse and keyboard.",
        };
        format!(
            "Freefall shares {what} with the brain while a task runs. {acts} \
             Windows draws a yellow border around what is shared. Press Esc twice, or Stop, to stop everything."
        )
    }
}

/// The consent gate's question as the window asks it: the terminal's
/// "Press Enter" is replaced by the dialog's own buttons, and what is shared
/// and how to stop come with it.
pub fn consent_text(question: &str, sharing: &str) -> String {
    let asked = question
        .split_once("Press Enter to accept")
        .map_or(question, |(before, _)| before)
        .trim_end();
    format!("{asked}\n\n{sharing}\n\nAccept and start? No sends nothing.")
}

/// The window's command line: `[--brain URL]`. Anything else is refused.
pub fn parse_cli(args: &[String]) -> Result<String, String> {
    parse_cli_task(args).map(|(brain, _)| brain)
}

/// [`parse_cli`] with `--task TEXT`: a typed task to start as the app opens
/// (the launcher's and a test's way in; the user says or types tasks).
pub fn parse_cli_task(args: &[String]) -> Result<(String, Option<String>), String> {
    let mut brain = DEFAULT_BRAIN_URL.to_string();
    let mut task = None;
    let mut it = args.iter();
    while let Some(flag) = it.next() {
        match flag.as_str() {
            "--brain" => brain = it.next().cloned().ok_or("--brain needs a value")?,
            "--task" => task = Some(it.next().cloned().ok_or("--task needs a value")?),
            other => {
                return Err(format!(
                    "unknown argument {other}\nusage: freefall-gui [--brain URL] [--task TEXT]"
                ));
            }
        }
    }
    Ok((brain, task))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn form(text: &str, mode: Mode) -> Form {
        Form {
            text: text.into(),
            mode,
            ..Form::new(DEFAULT_BRAIN_URL)
        }
    }

    #[test]
    fn a_task_needs_words() {
        assert!(form("   ", Mode::DryRun).args().unwrap_err().contains("Type what"));
        let a = form("  open the settings ", Mode::DryRun).args().unwrap();
        assert_eq!(a.text.as_deref(), Some("open the settings"));
        assert_eq!((a.mode, a.private, a.fake, a.yes), (Mode::DryRun, None, false, false));
        assert_eq!(a.seconds, TASK_SECONDS);
        assert_eq!(a.brain, DEFAULT_BRAIN_URL);
    }

    #[test]
    fn background_needs_an_app_and_shares_only_it() {
        let mut f = form("type hello", Mode::Background);
        assert!(f.args().unwrap_err().contains("pick the app"));
        assert!(f.sharing().contains("only the app you pick"));
        // Private mode is implied for background, even with the box unticked.
        f.app = Some("notepad".into());
        let a = f.args().unwrap();
        assert_eq!(a.private.as_deref(), Some("notepad"));
        assert!(f.sharing().contains("only the windows of notepad"));
        assert!(f.sharing().contains("inside that app only"));
    }

    #[test]
    fn private_mode_is_opt_in_for_the_other_modes() {
        let mut f = form("what is on screen", Mode::Guide);
        f.app = Some("notepad".into());
        // An app picked but the box unticked: full screen, as the box says.
        assert_eq!(f.args().unwrap().private, None);
        assert!(f.sharing().contains("full screen"));
        f.private = true;
        assert_eq!(f.args().unwrap().private.as_deref(), Some("notepad"));
        f.app = Some("  ".into());
        assert!(f.args().unwrap_err().contains("Private mode shares one app"));
    }

    #[test]
    fn drive_shows_but_follows_the_cores_rule() {
        assert_eq!(MODES.len(), 4);
        let result = form("click OK", Mode::Drive).args();
        if drive_available() {
            assert_eq!(result.unwrap().mode, Mode::Drive);
        } else {
            assert!(result.unwrap_err().contains("not available yet"));
            assert!(mode_label(Mode::Drive).contains("not available"));
        }
    }

    #[test]
    fn every_disclosure_says_how_to_stop() {
        for mode in MODES {
            let s = form("x", mode).sharing();
            assert!(s.contains("Esc twice") && s.contains("Stop"), "{mode:?}: {s}");
        }
        assert!(form("x", Mode::DryRun).sharing().contains("never clicks or types"));
    }

    #[test]
    fn the_consent_dialog_drops_the_terminals_words() {
        let q = "Freefall sends your screen ... to Anthropic, while this run lasts. No screen is sent before \
                 you accept. Press Enter to accept, or type n and Enter to stop: ";
        let text = consent_text(q, "Freefall shares your full screen.");
        assert!(text.starts_with("Freefall sends your screen ... to Anthropic"));
        assert!(text.contains("No screen is sent before you accept.\n\nFreefall shares your full screen."));
        assert!(!text.contains("Press Enter") && !text.contains("type n"), "{text}");
        assert!(text.ends_with("No sends nothing."));
        // A question in other words is kept whole.
        assert!(consent_text("Send it?", "x").starts_with("Send it?\n\nx"));
    }

    #[test]
    fn the_command_line_takes_only_a_brain() {
        let s = |v: &[&str]| v.iter().map(|x| x.to_string()).collect::<Vec<_>>();
        assert_eq!(parse_cli(&[]).unwrap(), DEFAULT_BRAIN_URL);
        assert_eq!(
            parse_cli(&s(&["--brain", "ws://127.0.0.1:8775/v1/session"])).unwrap(),
            "ws://127.0.0.1:8775/v1/session"
        );
        assert!(parse_cli(&s(&["--brain"])).is_err());
        assert!(parse_cli(&s(&["--mode", "drive"])).is_err());
        let (_, task) = parse_cli_task(&s(&["--task", "open notepad"])).unwrap();
        assert_eq!(task.as_deref(), Some("open notepad"));
        assert!(parse_cli_task(&s(&["--task"])).is_err());
    }
}
