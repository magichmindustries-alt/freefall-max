//! A picture of the model's cursor at work, without a window: one flight out
//! of its cloud, a click, and the way back, over a light and a dark page.
//! `filmstrip OUT.ppm`

use freefall_client_core::show::Aim;
use freefall_windows_gui::companion::{Companion, look, resting_point};
use freefall_windows_gui::overlay::{draw_arrow, draw_cloud};
use freefall_windows_gui::overlay_model::Mood;
use freefall_windows_gui::paint::{self, Canvas, argb};

fn main() {
    let out = std::env::args().nth(1).expect("OUT.ppm");
    paint::startup().unwrap();
    let (w, h) = (1200, 520);
    let c = Canvas::new(w, h * 2).unwrap();
    for (row, page) in [argb(255, 250, 250, 252), argb(255, 34, 36, 44)]
        .into_iter()
        .enumerate()
    {
        c.fill_round([0.0, (row as i32 * h) as f32, w as f32, h as f32], 0.0, page);
        let top = row as f64 * h as f64;
        let cloud = (120.0, 80.0);
        c.fill_ellipse(
            cloud.0 as f32,
            (cloud.1 + top) as f32,
            26.0,
            26.0,
            argb(246, 16, 14, 56),
        );
        draw_cloud(
            &c,
            Mood::Working,
            look::BADGE,
            (cloud.0 as f32, (cloud.1 + top) as f32),
            1.0,
            0.3,
        );
        let home = resting_point(cloud, look::R);
        let mut comp = Companion::new(home);
        comp.set_home(home);
        comp.aim((1040.0, 380.0), &Aim::Click { right: false, count: 1 }, 0.0);
        let mut t = 0.0;
        let mut n = 0;
        while t < 0.62 {
            comp.tick(t);
            // Every third frame, each with its own dust and click.
            if n % 3 == 0
                && let Some(f) = comp.frame(t)
            {
                draw_arrow(&c, &f, look::BADGE, (0.0, -top), 1.0);
            }
            t += 1.0 / 60.0;
            n += 1;
        }
        // The same moments one by one, larger.
        for (i, at) in [0.0, 0.03, 0.12, 0.2, 0.28, 0.36, 0.42, 0.45, 0.5]
            .into_iter()
            .enumerate()
        {
            let mut comp = Companion::new(home);
            comp.set_home(home);
            comp.aim((1040.0, 380.0), &Aim::Click { right: false, count: 1 }, 0.0);
            let mut t = 0.0;
            while t < at {
                comp.tick(t);
                t += 1.0 / 60.0;
            }
            comp.tick(at);
            let f = comp.frame(at).unwrap();
            let cell = (60.0 + 120.0 * i as f64, 450.0 + top);
            draw_arrow(&c, &f, look::BADGE, (f.pos.0 - cell.0, f.pos.1 - cell.1), 1.5);
        }
    }
    let mut ppm = format!("P6 {} {} 255\n", c.w, c.h).into_bytes();
    for p in c.pixels() {
        ppm.extend([(p >> 16) as u8, (p >> 8) as u8, p as u8]);
    }
    std::fs::write(out, ppm).unwrap();
}
