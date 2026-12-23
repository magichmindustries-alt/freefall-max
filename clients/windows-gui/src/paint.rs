//! Painting the overlay's layered windows: a 32-bit premultiplied-alpha
//! canvas (a DIB section that GDI+ draws into through a PARGB bitmap over
//! the same memory), a few antialiased primitives, and `present`, which hands
//! the pixels to `UpdateLayeredWindow` with per-pixel alpha.
//!
//! GDI+ drawing straight onto a DIB's DC ignores alpha; drawing into a
//! `PixelFormat32bppPARGB` bitmap built on the DIB's bits keeps it, and the
//! bits are already the premultiplied BGRA the layered window wants.

use std::cell::RefCell;
use std::ffi::c_void;

use windows::Win32::Foundation::{COLORREF, HWND, POINT, SIZE};
use windows::Win32::Graphics::Gdi::{
    AC_SRC_ALPHA, AC_SRC_OVER, BI_RGB, BITMAPINFO, BITMAPINFOHEADER, BLENDFUNCTION, CreateCompatibleDC,
    CreateDIBSection, DIB_RGB_COLORS, DeleteDC, DeleteObject, HBITMAP, HDC, HGDIOBJ, SelectObject,
};
use windows::Win32::Graphics::GdiPlus::*;
// GDI+ names its success status `Ok`: keep Result's Ok as the plain name.
use std::result::Result::Ok;
use windows::Win32::Graphics::GdiPlus::Ok as GP_OK;
use windows::Win32::UI::WindowsAndMessaging::{ULW_ALPHA, UpdateLayeredWindow};
use windows::core::PCWSTR;

/// GDI+ PixelFormat32bppPARGB.
const PARGB: i32 = 0x000E_200B;

/// ARGB as GDI+ takes it.
pub fn argb(a: u8, r: u8, g: u8, b: u8) -> u32 {
    (a as u32) << 24 | (r as u32) << 16 | (g as u32) << 8 | b as u32
}

/// `rgba` with its alpha scaled by `alpha` (0..1).
pub fn rgba(c: [u8; 4], alpha: f64) -> u32 {
    let a = (c[3] as f64 * alpha.clamp(0.0, 1.0)).round() as u8;
    argb(a, c[0], c[1], c[2])
}

/// Starts GDI+ once per process (the UI thread); kept for the process's life.
pub fn startup() -> Result<(), String> {
    thread_local!(static STARTED: RefCell<bool> = const { RefCell::new(false) });
    STARTED.with(|s| {
        if *s.borrow() {
            return Ok(());
        }
        let input = GdiplusStartupInput {
            GdiplusVersion: 1,
            ..Default::default()
        };
        let mut token = 0usize;
        // SAFETY: valid in and out pointers; the output is unused without a hook.
        let status = unsafe { GdiplusStartup(&mut token, &input, std::ptr::null_mut()) };
        if status != GP_OK {
            return Err(format!("GDI+ did not start ({})", status.0));
        }
        *s.borrow_mut() = true;
        Ok(())
    })
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

/// A canvas of `w` x `h` pixels, cleared to transparent.
pub struct Canvas {
    dc: HDC,
    bmp: HBITMAP,
    old: HGDIOBJ,
    image: *mut GpBitmap,
    g: *mut GpGraphics,
    bits: *const u32,
    pub w: i32,
    pub h: i32,
}

/// The fonts this overlay uses.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Face {
    Text,
    Bold,
    /// Segoe Fluent Icons (Windows 11), else Segoe MDL2 Assets (Windows 10).
    Icons,
}

impl Canvas {
    pub fn new(w: i32, h: i32) -> Result<Canvas, String> {
        let (w, h) = (w.max(1), h.max(1));
        let info = BITMAPINFO {
            bmiHeader: BITMAPINFOHEADER {
                biSize: size_of::<BITMAPINFOHEADER>() as u32,
                biWidth: w,
                biHeight: -h, // top-down
                biPlanes: 1,
                biBitCount: 32,
                biCompression: BI_RGB.0,
                ..Default::default()
            },
            ..Default::default()
        };
        let mut bits: *mut c_void = std::ptr::null_mut();
        // SAFETY: a memory DC and a DIB section owned by this canvas until Drop.
        unsafe {
            let dc = CreateCompatibleDC(None);
            if dc.is_invalid() {
                return Err("no memory DC".into());
            }
            let bmp = match CreateDIBSection(Some(dc), &info, DIB_RGB_COLORS, &mut bits, None, 0) {
                Ok(b) => b,
                Err(e) => {
                    let _ = DeleteDC(dc);
                    return Err(format!("no DIB section: {e}"));
                }
            };
            let old = SelectObject(dc, bmp.into());
            let mut image = std::ptr::null_mut();
            let mut g = std::ptr::null_mut();
            let ok = GdipCreateBitmapFromScan0(w, h, w * 4, PARGB, Some(bits as *const u8), &mut image) == GP_OK
                && GdipGetImageGraphicsContext(image as *mut GpImage, &mut g) == GP_OK;
            let canvas = Canvas {
                dc,
                bmp,
                old,
                image,
                g,
                bits: bits as *const u32,
                w,
                h,
            };
            if !ok {
                return Err("GDI+ could not draw on the canvas".into());
            }
            GdipSetSmoothingMode(g, SmoothingModeAntiAlias);
            GdipSetTextRenderingHint(g, TextRenderingHintAntiAlias);
            GdipGraphicsClear(g, 0);
            Ok(canvas)
        }
    }

    fn brush(color: u32) -> *mut GpBrush {
        let mut b = std::ptr::null_mut();
        // SAFETY: an out pointer; deleted by the caller.
        unsafe { GdipCreateSolidFill(color, &mut b) };
        b as *mut GpBrush
    }

    fn pen(color: u32, width: f32) -> *mut GpPen {
        let mut p = std::ptr::null_mut();
        // SAFETY: an out pointer; deleted by the caller.
        unsafe {
            GdipCreatePen1(color, width, UnitPixel, &mut p);
            GdipSetPenStartCap(p, LineCapRound);
            GdipSetPenEndCap(p, LineCapRound);
            GdipSetPenLineJoin(p, LineJoinRound);
        }
        p
    }

    fn round_path(r: [f32; 4], radius: f32) -> *mut GpPath {
        let mut path = std::ptr::null_mut();
        let d = (radius * 2.0).min(r[2]).min(r[3]).max(0.1);
        // SAFETY: a path built and owned by the caller.
        unsafe {
            GdipCreatePath(FillModeAlternate, &mut path);
            GdipAddPathArc(path, r[0], r[1], d, d, 180.0, 90.0);
            GdipAddPathArc(path, r[0] + r[2] - d, r[1], d, d, 270.0, 90.0);
            GdipAddPathArc(path, r[0] + r[2] - d, r[1] + r[3] - d, d, d, 0.0, 90.0);
            GdipAddPathArc(path, r[0], r[1] + r[3] - d, d, d, 90.0, 90.0);
            GdipClosePathFigure(path);
        }
        path
    }

    pub fn fill_round(&self, r: [f32; 4], radius: f32, color: u32) {
        let (b, path) = (Self::brush(color), Self::round_path(r, radius));
        // SAFETY: objects made above, deleted here.
        unsafe {
            GdipFillPath(self.g, b, path);
            GdipDeletePath(path);
            GdipDeleteBrush(b);
        }
    }

    pub fn stroke_round(&self, r: [f32; 4], radius: f32, width: f32, color: u32) {
        let (p, path) = (Self::pen(color, width), Self::round_path(r, radius));
        // SAFETY: as above.
        unsafe {
            GdipDrawPath(self.g, p, path);
            GdipDeletePath(path);
            GdipDeletePen(p);
        }
    }

    pub fn fill_ellipse(&self, cx: f32, cy: f32, rx: f32, ry: f32, color: u32) {
        let b = Self::brush(color);
        // SAFETY: as above.
        unsafe {
            GdipFillEllipse(self.g, b, cx - rx, cy - ry, rx * 2.0, ry * 2.0);
            GdipDeleteBrush(b);
        }
    }

    pub fn stroke_ellipse(&self, cx: f32, cy: f32, rx: f32, ry: f32, width: f32, color: u32) {
        let p = Self::pen(color, width);
        // SAFETY: as above.
        unsafe {
            GdipDrawEllipse(self.g, p, cx - rx, cy - ry, rx * 2.0, ry * 2.0);
            GdipDeletePen(p);
        }
    }

    pub fn fill_polygon(&self, pts: &[(f32, f32)], color: u32) {
        let pts: Vec<PointF> = pts.iter().map(|&(x, y)| PointF { X: x, Y: y }).collect();
        let b = Self::brush(color);
        // SAFETY: a slice of points and a brush made above.
        unsafe {
            GdipFillPolygon(self.g, b, pts.as_ptr(), pts.len() as i32, FillModeWinding);
            GdipDeleteBrush(b);
        }
    }

    /// A polyline; `curve` smooths it through its points, `arrow` puts a head
    /// at the end.
    pub fn lines(&self, pts: &[(f32, f32)], width: f32, color: u32, curve: bool, arrow: bool) {
        if pts.len() < 2 {
            return;
        }
        let gp: Vec<PointF> = pts.iter().map(|&(x, y)| PointF { X: x, Y: y }).collect();
        let p = Self::pen(color, width);
        // SAFETY: points and a pen made here.
        unsafe {
            if curve && gp.len() > 2 {
                GdipDrawCurve(self.g, p, gp.as_ptr(), gp.len() as i32);
            } else {
                GdipDrawLines(self.g, p, gp.as_ptr(), gp.len() as i32);
            }
            GdipDeletePen(p);
        }
        if arrow {
            let (a, b) = (pts[pts.len() - 2], pts[pts.len() - 1]);
            let ang = (b.1 - a.1).atan2(b.0 - a.0);
            let len = 10.0 + width * 2.5;
            let wing = |d: f32| (b.0 - len * (ang + d).cos(), b.1 - len * (ang + d).sin());
            self.fill_polygon(&[b, wing(0.45), wing(-0.45)], color);
        }
    }

    /// A curved arrow from `a` to `b` (bulging to the left of the way).
    pub fn curved_arrow(&self, a: (f32, f32), b: (f32, f32), width: f32, color: u32) {
        let (dx, dy) = (b.0 - a.0, b.1 - a.1);
        let mid = (a.0 + dx / 2.0 - dy * 0.18, a.1 + dy / 2.0 + dx * 0.18);
        let pts: Vec<(f32, f32)> = (0..=16)
            .map(|i| {
                let t = i as f32 / 16.0;
                let u = 1.0 - t;
                (
                    u * u * a.0 + 2.0 * u * t * mid.0 + t * t * b.0,
                    u * u * a.1 + 2.0 * u * t * mid.1 + t * t * b.1,
                )
            })
            .collect();
        self.lines(&pts, width, color, false, true);
    }

    fn font(face: Face, size: f32) -> (*mut GpFont, *mut GpFontFamily) {
        let names: &[&str] = match face {
            Face::Text | Face::Bold => &["Segoe UI Variable Text", "Segoe UI"],
            Face::Icons => &["Segoe Fluent Icons", "Segoe MDL2 Assets"],
        };
        let mut family = std::ptr::null_mut();
        for name in names {
            let w = wide(name);
            // SAFETY: a NUL-terminated name; the family is deleted by the caller.
            if unsafe { GdipCreateFontFamilyFromName(PCWSTR(w.as_ptr()), std::ptr::null_mut(), &mut family) } == GP_OK {
                break;
            }
        }
        let style = if face == Face::Bold {
            FontStyleBold.0
        } else {
            FontStyleRegular.0
        };
        let mut font = std::ptr::null_mut();
        // SAFETY: a family made above (or null, which GDI+ refuses safely).
        unsafe { GdipCreateFont(family, size, style, UnitPixel, &mut font) };
        (font, family)
    }

    fn format(center: bool, wrap: bool) -> *mut GpStringFormat {
        let mut f = std::ptr::null_mut();
        let flags = if wrap { 0 } else { StringFormatFlagsNoWrap.0 };
        // SAFETY: an out pointer; deleted by the caller.
        unsafe {
            GdipCreateStringFormat(flags, 0, &mut f);
            let align = if center {
                StringAlignmentCenter
            } else {
                StringAlignmentNear
            };
            GdipSetStringFormatAlign(f, align);
            GdipSetStringFormatLineAlign(f, StringAlignmentCenter);
        }
        f
    }

    /// Text in `r`, vertically centered; `center` centers it horizontally too.
    #[allow(clippy::too_many_arguments)]
    pub fn text(&self, s: &str, r: [f32; 4], size: f32, face: Face, color: u32, center: bool, wrap: bool) {
        let w: Vec<u16> = s.encode_utf16().collect();
        let (font, family) = Self::font(face, size);
        let format = Self::format(center, wrap);
        let b = Self::brush(color);
        let rect = RectF {
            X: r[0],
            Y: r[1],
            Width: r[2],
            Height: r[3],
        };
        // SAFETY: GDI+ objects made here and deleted here.
        unsafe {
            GdipDrawString(self.g, PCWSTR(w.as_ptr()), w.len() as i32, font, &rect, format, b);
            GdipDeleteBrush(b);
            GdipDeleteStringFormat(format);
            GdipDeleteFont(font);
            GdipDeleteFontFamily(family);
        }
    }

    /// The width and height `s` takes at `size`.
    pub fn measure(&self, s: &str, size: f32, face: Face) -> (f32, f32) {
        if s.is_empty() {
            return (0.0, size);
        }
        let w: Vec<u16> = s.encode_utf16().collect();
        let (font, family) = Self::font(face, size);
        let format = Self::format(false, false);
        let layout = RectF {
            X: 0.0,
            Y: 0.0,
            Width: 10_000.0,
            Height: 1_000.0,
        };
        let mut out = RectF::default();
        // SAFETY: GDI+ objects made here and deleted here.
        unsafe {
            GdipMeasureString(
                self.g,
                PCWSTR(w.as_ptr()),
                w.len() as i32,
                font,
                &layout,
                format,
                &mut out,
                std::ptr::null_mut(),
                std::ptr::null_mut(),
            );
            GdipDeleteStringFormat(format);
            GdipDeleteFont(font);
            GdipDeleteFontFamily(family);
        }
        (out.Width, out.Height)
    }

    /// The pixels, premultiplied 0xAARRGGBB, top row first (a picture of what
    /// would be shown: `examples/filmstrip.rs`).
    pub fn pixels(&self) -> Vec<u32> {
        // SAFETY: the DIB section of `new`, `w` x `h` 32-bit pixels, alive
        // until Drop; flushed so every stroke is in it.
        unsafe {
            GdipFlush(self.g, FlushIntentionSync);
            std::slice::from_raw_parts(self.bits, (self.w * self.h) as usize).to_vec()
        }
    }

    /// Show the pixels in `hwnd` with its top-left at `at` (screen pixels).
    pub fn present(&self, hwnd: HWND, at: (i32, i32)) -> Result<(), String> {
        // SAFETY: GDI+ has finished; flush so every stroke is in the bits.
        unsafe { GdipFlush(self.g, FlushIntentionSync) };
        let dst = POINT { x: at.0, y: at.1 };
        let size = SIZE { cx: self.w, cy: self.h };
        let src = POINT::default();
        let blend = BLENDFUNCTION {
            BlendOp: AC_SRC_OVER as u8,
            BlendFlags: 0,
            SourceConstantAlpha: 255,
            AlphaFormat: AC_SRC_ALPHA as u8,
        };
        // SAFETY: a layered window of this thread and this canvas's DC.
        unsafe {
            UpdateLayeredWindow(
                hwnd,
                None,
                Some(&dst),
                Some(&size),
                Some(self.dc),
                Some(&src),
                COLORREF(0),
                Some(&blend),
                ULW_ALPHA,
            )
        }
        .map_err(|e| format!("cannot show the overlay: {e}"))
    }
}

impl Drop for Canvas {
    fn drop(&mut self) {
        // SAFETY: everything below was made by `new` and is released once.
        unsafe {
            if !self.g.is_null() {
                GdipDeleteGraphics(self.g);
            }
            if !self.image.is_null() {
                GdipDisposeImage(self.image as *mut GpImage);
            }
            SelectObject(self.dc, self.old);
            let _ = DeleteObject(self.bmp.into());
            let _ = DeleteDC(self.dc);
        }
    }
}
