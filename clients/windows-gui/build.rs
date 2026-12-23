//! Embeds `freefall-gui.manifest` in the window app with the MSVC linker:
//! Common Controls 6 (the controls look like Windows 11's, not Windows 95's)
//! and per-monitor DPI awareness (sharp text, and coordinates in physical
//! pixels as the capture backends use). Nothing is downloaded or generated.
fn main() {
    println!("cargo:rerun-if-changed=freefall-gui.manifest");
    let target = std::env::var("TARGET").unwrap_or_default();
    if target.ends_with("-windows-msvc") {
        let dir = std::env::var("CARGO_MANIFEST_DIR").expect("cargo sets CARGO_MANIFEST_DIR");
        let manifest = std::path::Path::new(&dir).join("freefall-gui.manifest");
        println!("cargo:rustc-link-arg-bin=freefall-gui=/MANIFEST:EMBED");
        println!(
            "cargo:rustc-link-arg-bin=freefall-gui=/MANIFESTINPUT:{}",
            manifest.display()
        );
    }
}
