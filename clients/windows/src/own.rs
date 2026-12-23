//! Its own mouse and keyboard, the pure part: which way a click reaches the
//! window under it without the user's pointer.
//!
//! Windows has one pointer and one keyboard focus, and both are the user's.
//! So a click goes to the window itself as messages wherever windows take
//! them (browsers, Electron apps, classic controls), or through UI Automation
//! (buttons of modern apps, the taskbar and Start). Only what neither reaches
//! gets a real click: the pointer jumps there and back in one go.

use freefall_client_core::lines::Button;
use freefall_client_core::plan::PlannedEvent;

use crate::winlist;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Route {
    /// Window messages.
    Messages,
    /// The element's own action, else a real click.
    Element,
    /// A real click that puts the pointer back.
    Pointer,
}

/// Window classes (a prefix, lower case) that act on posted mouse messages.
const TAKES_MESSAGES: [&str; 21] = [
    "chrome_", // Chrome, Edge, Electron, WebView2
    "intermediate d3d window",
    "mozilla",
    "button",
    "edit",
    "richedit",
    "static",
    "listbox",
    "combobox",
    "combolbox",
    "systreeview32",
    "syslistview32",
    "systabcontrol32",
    "sysheader32",
    "syslink",
    "toolbarwindow32",
    "msctls_",
    "scrollbar",
    "#32770", // a dialog
    "scintilla",
    "tkchild",
];

/// Classes drawn by modern Windows UI: posted messages do nothing there.
const MODERN: [&str; 8] = [
    "windows.ui.",
    "microsoft.ui.",
    "applicationframe",
    "winuidesktop",
    "xaml",
    "toplevelwindowforoverflowxamlisland",
    "directuihwnd",
    "netuihwnd", // Office ribbons
];

fn starts(class: &str, list: &[&str]) -> bool {
    let class = class.to_ascii_lowercase();
    list.iter().any(|c| class.starts_with(c))
}

/// The way to a click on a window of `class` inside a top-level `root` class.
pub fn route(class: &str, root: &str) -> Route {
    if winlist::is_shell_window(root) {
        Route::Element // the taskbar: modern inside, whatever the child is called
    } else if starts(class, &TAKES_MESSAGES) {
        Route::Messages
    } else if starts(class, &MODERN) || starts(root, &MODERN) {
        Route::Element
    } else {
        Route::Pointer
    }
}

/// A browser page: its drags and pointer moves work as messages too. Not its
/// tab strip (`Chrome_WidgetWin_1`), where a drag moves the window.
/// Windows of games: Minecraft (GLFW, LWJGL, Bedrock), Unity, Unreal, SDL
/// and Source.
pub fn is_game(class: &str) -> bool {
    ["GLFW30", "LWJGL", "UnityWndClass", "UnrealWindow", "SDL_app", "Valve001", "Bedrock"].contains(&class)
}

pub fn is_page(class: &str) -> bool {
    class.eq_ignore_ascii_case("Chrome_RenderWidgetHostHWND")
}

/// Any window of a Chromium app: keys go to its top-level window.
pub fn is_chromium(class: &str) -> bool {
    starts(class, &["chrome_"])
}

/// The keys that belong to Windows, not to a window: they always go through
/// the real keyboard, and what they open takes the next keys.
pub fn is_system_key(key: &str) -> bool {
    matches!(
        key.to_ascii_lowercase().as_str(),
        "cmd" | "win" | "rightcmd" | "printscreen"
    )
}

/// Volume, music and the like: Windows itself takes them, whatever is in
/// front, and nothing opens. A window that got one as a message ignores it.
pub fn is_media_key(key: &str) -> bool {
    matches!(
        key.to_ascii_lowercase().as_str(),
        "mute" | "volumeup" | "volumedown" | "playpause" | "nexttrack" | "prevtrack"
    )
}

/// Do its keys go to the window in front? Yes, unless the user went to
/// another window (`now` counts more of their presses than `acted`) since it
/// clicked in `own`.
pub fn keys_go_to_front(own: Option<isize>, front: isize, acted: u64, now: u64) -> bool {
    own.is_none_or(|w| w == front) || acted == now
}

/// The user's key and button state a chord needs in the window's own thread:
/// the plain key and the left one. Alt is a menu key, sent another way: None.
pub fn modifier_state(key: &str) -> Option<[u16; 2]> {
    match key.to_ascii_lowercase().as_str() {
        "control" | "ctrl" | "rightcontrol" | "rightctrl" => Some([0x11, 0xA2]),
        "shift" | "rightshift" => Some([0x10, 0xA0]),
        _ => None,
    }
}

/// `click`, `double` and `clicks`: one point, then whole presses of one button.
pub fn as_click(events: &[PlannedEvent]) -> Option<(f64, f64, Button, u32)> {
    let (PlannedEvent::MouseMove { x, y }, rest) = events.split_first()? else {
        return None;
    };
    let PlannedEvent::MouseDown { button } = rest.first()? else {
        return None;
    };
    let whole = rest.chunks(2).all(|c| {
        matches!(c, [PlannedEvent::MouseDown { button: d }, PlannedEvent::MouseUp { button: u }]
            if d == button && u == button)
    });
    whole.then_some((*x, *y, *button, rest.len() as u32 / 2))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn browsers_and_classic_controls_take_messages() {
        for (class, root) in [
            ("Chrome_RenderWidgetHostHWND", "Chrome_WidgetWin_1"),
            ("Chrome_WidgetWin_1", "Chrome_WidgetWin_1"),
            ("MozillaWindowClass", "MozillaWindowClass"),
            ("Edit", "Notepad"),
            ("Button", "#32770"),
            ("RICHEDIT50W", "SomeApp"),
        ] {
            assert_eq!(route(class, root), Route::Messages, "{class} in {root}");
        }
    }

    #[test]
    fn modern_apps_the_taskbar_and_start_go_through_their_elements() {
        for (class, root) in [
            ("Shell_TrayWnd", "Shell_TrayWnd"),
            ("Windows.UI.Core.CoreWindow", "Windows.UI.Core.CoreWindow"),
            ("Windows.UI.Core.CoreWindow", "ApplicationFrameWindow"),
            ("Microsoft.UI.Content.DesktopChildSiteBridge", "Notepad"),
            ("Windows.UI.Input.InputSite.WindowClass", "CabinetWClass"),
            ("DirectUIHWND", "CabinetWClass"),
        ] {
            assert_eq!(route(class, root), Route::Element, "{class} in {root}");
        }
    }

    #[test]
    fn a_window_nobody_knows_gets_a_real_click() {
        assert_eq!(route("SomeGameWindow", "SomeGameWindow"), Route::Pointer);
        assert_eq!(route("#32768", "#32768"), Route::Pointer, "a menu");
    }

    #[test]
    fn keys_stay_with_its_window_when_the_user_moves_to_another() {
        assert!(keys_go_to_front(None, 5, 0, 9), "it has not clicked anywhere");
        assert!(keys_go_to_front(Some(5), 5, 0, 9), "its window is in front");
        assert!(
            keys_go_to_front(Some(5), 6, 3, 3),
            "a window that opened by itself: a dialog, an app it started"
        );
        assert!(!keys_go_to_front(Some(5), 6, 3, 4), "the user went to another window");
    }

    #[test]
    fn windows_keys_are_the_systems() {
        assert!(is_system_key("win") && is_system_key("cmd"));
        assert!(!is_system_key("ctrl") && !is_system_key("return"));
        assert!(is_media_key("volumeup") && is_media_key("PlayPause") && !is_media_key("k"));
        assert!(!is_system_key("mute"));
        assert_eq!(modifier_state("ctrl"), Some([0x11, 0xA2]));
        assert_eq!(modifier_state("alt"), None);
    }

    #[test]
    fn whole_presses_at_one_point_are_a_click() {
        let at = PlannedEvent::MouseMove { x: 4.5, y: 9.5 };
        let down = PlannedEvent::MouseDown { button: Button::Left };
        let up = PlannedEvent::MouseUp { button: Button::Left };
        let twice = [at.clone(), down.clone(), up.clone(), down.clone(), up.clone()];
        assert_eq!(as_click(&twice), Some((4.5, 9.5, Button::Left, 2)));
        assert_eq!(as_click(&[at.clone(), down.clone()]), None, "a hold");
        assert_eq!(as_click(&[at.clone(), down, at.clone(), up]), None, "a drag");
        assert_eq!(as_click(&[at]), None, "a move");
    }
}
