//! Freefall for Windows in a window (`freefall-gui`): type a task, pick a
//! mode and, for Private or background mode, the app; accept who receives
//! the screen before the first frame; watch each command, result and reply
//! as it comes; stop with Stop or Esc twice.
//!
//! The session, safety and consent rules are `freefall-client-core`'s and
//! the Windows backends `freefall-windows`'; this crate adds only the
//! window. Everything that decides something ([`model`], [`apps`],
//! [`run`], [`brain`]) is OS-neutral and tested on any OS; `ui` only draws
//! Win32 controls and is compiled on Windows.

pub mod apps;
pub mod brain;
pub mod companion;
pub mod echo;
pub mod inject;
pub mod later;
pub mod model;
pub mod overlay_model;
pub mod run;
pub mod settings;
pub mod speak;
pub mod vad;

#[cfg(windows)]
pub mod overlay;
#[cfg(windows)]
pub mod paint;
#[cfg(windows)]
pub mod ui;
