// A window app: no console window opens with it.
#![cfg_attr(windows, windows_subsystem = "windows")]

fn main() {
    #[cfg(windows)]
    std::process::exit(freefall_windows_gui::ui::main());
    #[cfg(not(windows))]
    {
        eprintln!("freefall-gui runs on Windows only; use freefall-windows or freefall-linux here");
        std::process::exit(2);
    }
}
