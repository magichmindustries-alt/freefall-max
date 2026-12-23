//! The apps the target picker offers: one entry per executable that has a
//! window on screen, the names `--private` accepts. OS-neutral; the window
//! feeds it the raw window list (`win::probe`).

use freefall_windows::winlist::{self, RawWindow};

/// One app in the picker.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AppChoice {
    /// The executable without `.exe`: what Private mode binds (`notepad`).
    pub name: String,
    /// The title of its topmost window, shortened, to tell apps apart.
    pub title: String,
}

impl AppChoice {
    /// The picker's line: `notepad  (Untitled - Notepad)`.
    pub fn label(&self) -> String {
        if self.title.is_empty() {
            self.name.clone()
        } else {
            format!("{}  ({})", self.name, self.title)
        }
    }
}

/// The most characters of a window title the picker shows.
const MAX_TITLE: usize = 50;

/// Apps Private mode never binds (`winlist` refuses them with a reason).
const REFUSED: [&str; 2] = ["WindowsTerminal", "ApplicationFrameHost"];

/// The apps with a window on screen, topmost first, each once. Left out:
/// the shell (taskbar, desktop), tool windows, processes whose start time
/// cannot be read (Private mode could never bind them), names Private mode
/// refuses, and `own_pid` (this window: sharing it would show the agent its
/// own log).
pub fn app_choices(
    raws: &[RawWindow],
    own_pid: u32,
    start_time: &dyn Fn(u32) -> Option<u64>,
    image: &dyn Fn(u32) -> Option<String>,
    title: &dyn Fn(isize) -> String,
) -> Vec<AppChoice> {
    let mut out: Vec<AppChoice> = Vec::new();
    for w in raws {
        if !w.on_screen() || w.tool || winlist::is_shell_window(&w.class) {
            continue;
        }
        let (pid, hwnd) = winlist::owner(w);
        if pid == own_pid || start_time(pid).is_none() {
            continue;
        }
        let Some(path) = image(pid) else { continue };
        let file = path.rsplit(['\\', '/']).next().unwrap_or(&path);
        let name = file
            .strip_suffix(".exe")
            .or_else(|| file.strip_suffix(".EXE"))
            .unwrap_or(file)
            .to_string();
        if name.is_empty()
            || REFUSED.iter().any(|r| winlist::exe_matches(&name, r))
            || out.iter().any(|c| c.name.eq_ignore_ascii_case(&name))
        {
            continue;
        }
        let t = title(hwnd);
        let t = if t.is_empty() { title(w.hwnd) } else { t };
        let mut shown: String = t.chars().take(MAX_TITLE).collect();
        if t.chars().count() > MAX_TITLE {
            shown.push('…');
        }
        out.push(AppChoice { name, title: shown });
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn raw(hwnd: isize, pid: u32, class: &str) -> RawWindow {
        RawWindow {
            hwnd,
            pid,
            visible: true,
            cloaked: false,
            iconic: false,
            tool: false,
            bounds: [0, 0, 100, 100],
            class: class.into(),
            hosted: Vec::new(),
            frame_host: false,
        }
    }

    #[test]
    fn one_entry_per_app_on_screen_topmost_first() {
        let mut minimized = raw(5, 50, "Calc");
        minimized.iconic = true;
        let mut tool = raw(6, 60, "Tip");
        tool.tool = true;
        let raws = [
            raw(1, 10, "Notepad"),
            raw(2, 20, "Shell_TrayWnd"),
            raw(3, 10, "Notepad"),
            raw(4, 30, "CASCADIA_HOSTING_WINDOW_CLASS"),
            minimized,
            tool,
            raw(7, 70, "FreefallGui"),
            raw(8, 80, "Chrome_WidgetWin_1"),
            raw(9, 90, "Gone"),
        ];
        let image = |pid: u32| {
            Some(match pid {
                10 => r"C:\Windows\System32\notepad.exe".to_string(),
                20 => r"C:\Windows\explorer.exe".into(),
                30 => r"C:\Program Files\WindowsApps\WindowsTerminal.exe".into(),
                70 => r"C:\Freefall\bin\freefall-gui.exe".into(),
                80 => r"C:\Program Files\Google\Chrome\chrome.EXE".into(),
                _ => format!("app{pid}.exe"),
            })
        };
        let start_time = |pid: u32| (pid != 90).then_some(1);
        let title = |hwnd: isize| format!("window {hwnd} with a rather long title that goes on and on and on");
        let apps = app_choices(&raws, 70, &start_time, &image, &title);
        let names: Vec<&str> = apps.iter().map(|a| a.name.as_str()).collect();
        assert_eq!(names, ["notepad", "chrome"]);
        assert!(apps[0].title.starts_with("window 1 "));
        assert!(apps[0].title.ends_with('…'));
        assert_eq!(apps[0].title.chars().count(), MAX_TITLE + 1);
        assert!(apps[1].label().starts_with("chrome  (window 8"));
        let bare = AppChoice {
            name: "x".into(),
            title: String::new(),
        };
        assert_eq!(bare.label(), "x");
    }
}
