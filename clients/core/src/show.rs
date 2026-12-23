//! What the session shows the user as it happens. The Windows app's overlay
//! (the model's cursor, drawings) and top bar (status, confirmations) draw
//! these; the terminal client ignores them. OS-neutral and tested anywhere.
//!
//! Points are global physical pixels, the same space input is posted in, so
//! the companion lands exactly where a click goes.

use crate::draw::Drawing;

/// What the model is about to do at a point.
#[derive(Debug, Clone, PartialEq)]
pub enum Aim {
    Move,
    Click {
        right: bool,
        count: u32,
    },
    Drag {
        to: (f64, f64),
    },
    Scroll,
    /// Guide mode's `point`: show a place, with an optional label.
    Point {
        label: Option<String>,
    },
    /// An element line (`press #3`, `type #3 "..."`, `focus #3`) on its center.
    Element {
        verb: &'static str,
    },
}

#[derive(Debug, Clone, PartialEq)]
pub enum Shown {
    /// The model aims at this point, before anything is posted, in every
    /// mode (dry-run and guide too): the companion flies here.
    Aim { x: f64, y: f64, what: Aim },
    /// Keys without a point (`type "..."`, `press ctrl+s`): a badge on the
    /// companion where it is.
    Keys(String),
    /// The brain's status word (Thinking, Working, Paused, Listening, Done...)
    /// and the step it is on ("Click Send").
    Label { label: String, detail: Option<String> },
    /// A written reply.
    Say(String),
    /// A timer or a reminder, for the app to say `after` that long; without
    /// words the one with this id is called off.
    Later {
        id: String,
        text: Option<String>,
        after: std::time::Duration,
    },
    /// The brain asks before a risky step: show a countdown with Cancel and
    /// Now, then answer with `Client::answer_confirm`.
    Confirm {
        id: String,
        summary: String,
        countdown_s: f64,
    },
    /// A drawing for the overlay (`box`, `circle`, `arrow`, `answer`...), in
    /// global points.
    Draw(Drawing),
    /// A task changed state (active, done, stopped...).
    Task { state: String, title: String },
    /// Esc twice or Stop: everything stopped and was let go.
    Stopped,
}

/// Receives what is shown, in order. The app forwards it to its UI thread.
pub type Observer = Box<dyn FnMut(Shown) + Send>;

/// What a key line looks like on the companion's badge.
pub fn keys_badge(line: &crate::lines::Line) -> Option<String> {
    use crate::lines::Line;
    Some(match line {
        Line::Type { text } => {
            let one: String = text.chars().take(24).collect();
            if text.chars().count() > 24 {
                format!("typing \u{201c}{one}\u{2026}\u{201d}")
            } else {
                format!("typing \u{201c}{one}\u{201d}")
            }
        }
        Line::Press { keys } => keys.join("+"),
        Line::Hold { key } => format!("holding {key}"),
        Line::Release { key } => format!("releasing {key}"),
        Line::Open { target } => format!("opening {target}"),
        _ => return None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lines::parse;

    #[test]
    fn key_lines_get_a_short_badge() {
        assert_eq!(keys_badge(&parse("press ctrl+s").unwrap()).as_deref(), Some("ctrl+s"));
        assert_eq!(
            keys_badge(&parse(r#"type "hello""#).unwrap()).as_deref(),
            Some("typing \u{201c}hello\u{201d}")
        );
        let long = keys_badge(&parse(&format!("type \"{}\"", "x".repeat(40))).unwrap()).unwrap();
        assert!(long.ends_with("\u{2026}\u{201d}") && long.chars().count() < 40);
        assert_eq!(
            keys_badge(&parse(r#"open "Notepad""#).unwrap()).as_deref(),
            Some("opening Notepad")
        );
        assert_eq!(keys_badge(&parse("click 1 1").unwrap()), None);
    }
}
