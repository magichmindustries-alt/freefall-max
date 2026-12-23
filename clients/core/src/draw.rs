//! Draw lines (`box`, `circle`, `arrow`, `label`, `answer`, `point`...) from
//! `computer.commands`, parsed for the overlay. The grammar is the brain's
//! (`src/freefall/draw.py`, `x-draw` in protocol/freefall-protocol.v1.json):
//!
//! ```text
//! box X Y W H ["label"] | box #N ["label"]        (highlight is the same)
//! circle X Y R ["label"] | circle #N               ellipse X Y W H ["label"]
//! line X1 Y1 X2 Y2       arrow X1 Y1 X2 Y2 ["label"] | arrow #N ["label"]
//! stroke X1 Y1 X2 Y2 ...                           step K X Y ["label"] | step K #N
//! label X Y "text" | label #N "text"               card X Y "text" | card #N "text"
//! text X Y "text"        pen X Y DX DY [...]       marker X Y DX DY [...]
//! erase @id | erase X Y W H                        clear
//! answer "markdown" | answer #N "..." | answer X Y "..."
//! point X Y ["label"] | point #N ["label"]
//! options: @id (or id=name), color=NAME|#RRGGBB[AA] (or a bare name), keep,
//!          width=1..24, straight; icon= and speed= are accepted and ignored
//! ```
//!
//! Coordinates are frame pixels here; the session maps them to global points
//! with the frame's mapping (`Drawing::map`). `#N` names an element of the
//! command's table, resolved by the session to the element's frame.

/// A frame-pixel rectangle `[x, y, w, h]`.
pub type Rect = [f64; 4];

#[derive(Debug, Clone, PartialEq)]
pub enum Shape {
    Box(Rect),
    Circle {
        c: (f64, f64),
        r: f64,
    },
    Ellipse(Rect),
    /// A polyline: `line`, `arrow` (with a head at the end) and `stroke`.
    Line {
        pts: Vec<(f64, f64)>,
        arrow: bool,
        straight: bool,
    },
    /// Ink drawn from a start through relative moves (`pen`, `marker`).
    Ink {
        pts: Vec<(f64, f64)>,
        marker: bool,
    },
    Step {
        k: u32,
        at: (f64, f64),
    },
    Label {
        at: (f64, f64),
        text: String,
    },
    Card {
        at: (f64, f64),
        text: String,
    },
    Text {
        at: (f64, f64),
        text: String,
    },
    /// The written answer card; `at` None: the overlay picks its place.
    Answer {
        at: Option<(f64, f64)>,
        text: String,
    },
    /// Guide mode's pointer: the companion flies here with a label.
    Point {
        at: (f64, f64),
    },
    EraseId(String),
    EraseRect(Rect),
    Clear,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Drawing {
    pub shape: Shape,
    pub id: Option<String>,
    /// RGBA.
    pub color: Option<[u8; 4]>,
    pub keep: bool,
    pub width: Option<f64>,
    /// The label drawn next to a shape (box, circle, arrow, step, point).
    pub label: Option<String>,
}

/// A parsed line, before an element reference is resolved.
#[derive(Debug, Clone)]
pub enum Parsed {
    Ready(Drawing),
    /// The shape is drawn on element `#n`: `make` builds it from the element's
    /// frame-pixel rect.
    OnElement {
        n: u32,
        make: fn(Rect, &mut Drawing),
        drawing: Drawing,
    },
}

const VERBS: &[&str] = &[
    "box",
    "highlight",
    "circle",
    "ellipse",
    "line",
    "arrow",
    "stroke",
    "step",
    "label",
    "card",
    "text",
    "pen",
    "marker",
    "erase",
    "clear",
    "answer",
    "point",
];

/// Whether `line` is a draw line (by its verb).
pub fn is_draw(line: &str) -> bool {
    let verb = line.split_whitespace().next().unwrap_or_default().to_ascii_lowercase();
    VERBS.contains(&verb.as_str())
}

const COLORS: &[(&str, [u8; 3])] = &[
    ("red", [255, 69, 58]),
    ("orange", [255, 159, 10]),
    ("yellow", [255, 214, 10]),
    ("green", [48, 209, 88]),
    ("mint", [99, 230, 226]),
    ("teal", [64, 200, 224]),
    ("cyan", [100, 210, 255]),
    ("blue", [10, 132, 255]),
    ("indigo", [94, 92, 230]),
    ("purple", [191, 90, 242]),
    ("pink", [255, 55, 95]),
    ("brown", [172, 142, 104]),
    ("gray", [152, 152, 157]),
    ("grey", [152, 152, 157]),
    ("white", [255, 255, 255]),
    ("black", [0, 0, 0]),
];

/// `red` or `#RRGGBB[AA]` to RGBA.
pub fn color(s: &str) -> Option<[u8; 4]> {
    let s = s.trim().to_ascii_lowercase();
    if let Some(hex) = s.strip_prefix('#') {
        let byte = |i: usize| u8::from_str_radix(hex.get(i..i + 2)?, 16).ok();
        return match hex.len() {
            6 => Some([byte(0)?, byte(2)?, byte(4)?, 255]),
            8 => Some([byte(0)?, byte(2)?, byte(4)?, byte(6)?]),
            _ => None,
        };
    }
    COLORS
        .iter()
        .find(|(n, _)| *n == s)
        .map(|(_, [r, g, b])| [*r, *g, *b, 255])
}

/// Split into tokens: quoted strings stay whole (with `\n` and `\"` read).
fn tokens(rest: &str) -> Result<Vec<Tok>, String> {
    let mut out = Vec::new();
    let mut chars = rest.chars().peekable();
    while let Some(&c) = chars.peek() {
        if c.is_whitespace() || c == ',' {
            chars.next();
            continue;
        }
        if c == '"' || c == '\'' {
            let q = c;
            chars.next();
            let mut s = String::new();
            let mut closed = false;
            while let Some(c) = chars.next() {
                match c {
                    '\\' => match chars.next() {
                        Some('n') => s.push('\n'),
                        Some(o) => s.push(o),
                        None => break,
                    },
                    c if c == q => {
                        closed = true;
                        break;
                    }
                    c => s.push(c),
                }
            }
            if !closed {
                return Err("unclosed quote".into());
            }
            out.push(Tok::Text(s));
            continue;
        }
        let mut w = String::new();
        while let Some(&c) = chars.peek() {
            if c.is_whitespace() || c == ',' {
                break;
            }
            w.push(c);
            chars.next();
        }
        out.push(Tok::Word(w));
    }
    Ok(out)
}

#[derive(Debug, Clone, PartialEq)]
enum Tok {
    Word(String),
    Text(String),
}

struct Reader {
    toks: Vec<Tok>,
    i: usize,
}

impl Reader {
    fn num(&mut self) -> Result<f64, String> {
        match self.toks.get(self.i) {
            Some(Tok::Word(w)) => {
                let v: f64 = w.parse().map_err(|_| format!("not a number: {w}"))?;
                if !v.is_finite() {
                    return Err("not a number".into());
                }
                self.i += 1;
                Ok(v)
            }
            _ => Err("missing number".into()),
        }
    }
    fn peek_num(&self) -> bool {
        matches!(self.toks.get(self.i), Some(Tok::Word(w)) if w.parse::<f64>().is_ok())
    }
    fn element(&mut self) -> Option<u32> {
        if let Some(Tok::Word(w)) = self.toks.get(self.i)
            && let Some(n) = w.strip_prefix('#').and_then(|n| n.parse().ok())
        {
            self.i += 1;
            return Some(n);
        }
        None
    }
    fn text(&mut self) -> Option<String> {
        if let Some(Tok::Text(t)) = self.toks.get(self.i) {
            self.i += 1;
            return Some(t.clone());
        }
        None
    }
    /// Options after the geometry and text.
    fn options(&mut self, d: &mut Drawing) -> Result<bool, String> {
        let mut straight = false;
        while let Some(t) = self.toks.get(self.i).cloned() {
            self.i += 1;
            let Tok::Word(w) = t else {
                return Err("unexpected text".into());
            };
            let lower = w.to_ascii_lowercase();
            if let Some(id) = w.strip_prefix('@').or_else(|| w.strip_prefix("id=")) {
                if id.is_empty()
                    || id.len() > 24
                    || !id.chars().all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-')
                {
                    return Err("bad @id".into());
                }
                d.id = Some(id.to_string());
            } else if let Some(c) = lower.strip_prefix("color=") {
                d.color = Some(color(c).ok_or("unknown color")?);
            } else if let Some(c) = color(&lower) {
                d.color = Some(c);
            } else if lower == "keep" {
                d.keep = true;
            } else if lower == "straight" {
                straight = true;
            } else if let Some(v) = lower.strip_prefix("width=") {
                let v: f64 = v.parse().map_err(|_| "bad width")?;
                d.width = Some(v.clamp(1.0, 24.0));
            } else if lower.starts_with("icon=") || lower.starts_with("speed=") {
                // Mac-only icon names and ink pace: accepted, not shown here.
            } else {
                return Err(format!("unknown option {w}"));
            }
        }
        Ok(straight)
    }
}

fn blank(shape: Shape) -> Drawing {
    Drawing {
        shape,
        id: None,
        color: None,
        keep: false,
        width: None,
        label: None,
    }
}

fn center(r: Rect) -> (f64, f64) {
    (r[0] + r[2] / 2.0, r[1] + r[3] / 2.0)
}

/// Parse one draw line. Err for a malformed one (the session answers it as a
/// bad command, as the brain would).
pub fn parse(line: &str) -> Result<Parsed, String> {
    let line = line.trim();
    let (verb, rest) = line.split_once(char::is_whitespace).unwrap_or((line, ""));
    let verb = verb.to_ascii_lowercase();
    let mut r = Reader {
        toks: tokens(rest)?,
        i: 0,
    };
    let ready = |d: Drawing| Ok(Parsed::Ready(d));
    match verb.as_str() {
        "clear" => {
            let mut d = blank(Shape::Clear);
            r.options(&mut d)?;
            ready(d)
        }
        "erase" => {
            if let Some(Tok::Word(w)) = r.toks.first()
                && let Some(id) = w.strip_prefix('@')
            {
                return ready(blank(Shape::EraseId(id.to_string())));
            }
            let rect = [r.num()?, r.num()?, r.num()?, r.num()?];
            ready(blank(Shape::EraseRect(rect)))
        }
        "box" | "highlight" | "ellipse" | "circle" | "arrow" | "point" | "label" | "card" | "answer" | "step"
            if r.toks.iter().any(|t| matches!(t, Tok::Word(w) if w.starts_with('#'))) =>
        {
            on_element(&verb, &mut r)
        }
        "box" | "highlight" | "ellipse" => {
            let rect = [r.num()?, r.num()?, r.num()?, r.num()?];
            if rect[2] <= 0.0 || rect[3] <= 0.0 {
                return Err("box needs a width and height".into());
            }
            let shape = if verb == "ellipse" {
                Shape::Ellipse(rect)
            } else {
                Shape::Box(rect)
            };
            let mut d = blank(shape);
            d.label = r.text();
            r.options(&mut d)?;
            ready(d)
        }
        "circle" => {
            let (c, rad) = ((r.num()?, r.num()?), r.num()?);
            if rad <= 0.0 {
                return Err("circle needs a radius".into());
            }
            let mut d = blank(Shape::Circle { c, r: rad });
            d.label = r.text();
            r.options(&mut d)?;
            ready(d)
        }
        "line" | "arrow" | "stroke" => {
            let mut pts = Vec::new();
            while r.peek_num() {
                pts.push((r.num()?, r.num()?));
            }
            let max = if verb == "stroke" { 48 } else { 2 };
            if pts.len() < 2 || pts.len() > max {
                return Err(format!("{verb} needs 2{} points", if max > 2 { "-48" } else { "" }));
            }
            let mut d = blank(Shape::Line {
                pts,
                arrow: verb == "arrow",
                straight: verb != "arrow",
            });
            d.label = r.text();
            let straight = r.options(&mut d)?;
            if let Shape::Line { straight: s, .. } = &mut d.shape {
                *s |= straight;
            }
            ready(d)
        }
        "pen" | "marker" => {
            let mut at = (r.num()?, r.num()?);
            let mut pts = vec![at];
            while r.peek_num() {
                at = (at.0 + r.num()?, at.1 + r.num()?);
                pts.push(at);
            }
            if pts.len() < 2 || pts.len() > 65 {
                return Err(format!("{verb} needs 1-64 moves"));
            }
            let mut d = blank(Shape::Ink {
                pts,
                marker: verb == "marker",
            });
            r.options(&mut d)?;
            ready(d)
        }
        "step" => {
            let k = r.num()?;
            if !(1.0..=99.0).contains(&k) || k.fract() != 0.0 {
                return Err("step needs a number 1-99".into());
            }
            let at = (r.num()?, r.num()?);
            let mut d = blank(Shape::Step { k: k as u32, at });
            d.label = r.text();
            r.options(&mut d)?;
            ready(d)
        }
        "label" | "card" | "text" => {
            let at = (r.num()?, r.num()?);
            let text = r.text().ok_or(format!("{verb} needs quoted text"))?;
            let limit = if verb == "card" { 600 } else { 120 };
            if text.is_empty() || text.chars().count() > limit {
                return Err(format!("{verb} text is 1-{limit} characters"));
            }
            let shape = match verb.as_str() {
                "label" => Shape::Label { at, text },
                "card" => Shape::Card { at, text },
                _ => Shape::Text { at, text },
            };
            let mut d = blank(shape);
            r.options(&mut d)?;
            ready(d)
        }
        "answer" => {
            let at = if r.peek_num() { Some((r.num()?, r.num()?)) } else { None };
            let text = r.text().ok_or("answer needs quoted text")?;
            if text.is_empty() || text.chars().count() > 4000 {
                return Err("answer text is 1-4000 characters".into());
            }
            let mut d = blank(Shape::Answer { at, text });
            r.options(&mut d)?;
            ready(d)
        }
        "point" => {
            let at = (r.num()?, r.num()?);
            let mut d = blank(Shape::Point { at });
            d.label = r.text();
            r.options(&mut d)?;
            ready(d)
        }
        other => Err(format!("unknown draw verb {other}")),
    }
}

fn on_element(verb: &str, r: &mut Reader) -> Result<Parsed, String> {
    let k = if verb == "step" {
        let k = r.num()?;
        if !(1.0..=99.0).contains(&k) || k.fract() != 0.0 {
            return Err("step needs a number 1-99".into());
        }
        k as u32
    } else {
        0
    };
    let n = r.element().ok_or("expected #N")?;
    let text = r.text();
    let mut drawing = blank(Shape::Clear);
    let make: fn(Rect, &mut Drawing) = match verb {
        "box" | "highlight" => |rect, d| d.shape = Shape::Box(rect),
        "ellipse" => |rect, d| d.shape = Shape::Ellipse(rect),
        "circle" => |rect, d| {
            d.shape = Shape::Circle {
                c: center(rect),
                r: rect[2].max(rect[3]) / 2.0 + 6.0,
            }
        },
        "arrow" => |rect, d| {
            // From up-left of the element to its edge.
            let (cx, cy) = center(rect);
            let from = (rect[0] - 80.0, rect[1] - 60.0);
            d.shape = Shape::Line {
                pts: vec![from, (cx - rect[2] / 4.0, cy - rect[3] / 4.0)],
                arrow: true,
                straight: false,
            };
        },
        "point" => |rect, d| d.shape = Shape::Point { at: center(rect) },
        "step" => |rect, d| {
            let k = match d.shape {
                Shape::Step { k, .. } => k,
                _ => 1,
            };
            d.shape = Shape::Step {
                k,
                at: (rect[0], rect[1]),
            }
        },
        "label" | "card" | "answer" => |rect, d| {
            let at = (rect[0], rect[1] + rect[3] + 6.0);
            d.shape = match std::mem::replace(&mut d.shape, Shape::Clear) {
                Shape::Card { text, .. } => Shape::Card { at, text },
                Shape::Answer { text, .. } => Shape::Answer { at: Some(at), text },
                Shape::Label { text, .. } => Shape::Label { at, text },
                other => other,
            };
        },
        _ => return Err(format!("{verb} #N is not a draw line")),
    };
    // Text verbs keep their text in the shape until the rect is known.
    match verb {
        "label" | "card" | "answer" => {
            let text = text.ok_or(format!("{verb} #N needs quoted text"))?;
            drawing.shape = match verb {
                "label" => Shape::Label { at: (0.0, 0.0), text },
                "card" => Shape::Card { at: (0.0, 0.0), text },
                _ => Shape::Answer { at: None, text },
            };
        }
        "step" => {
            drawing.shape = Shape::Step { k, at: (0.0, 0.0) };
            drawing.label = text;
        }
        _ => drawing.label = text,
    }
    r.options(&mut drawing)?;
    Ok(Parsed::OnElement { n, make, drawing })
}

impl Parsed {
    /// The drawing, with an element reference resolved by `rect_of`
    /// (frame-pixel rect of element `#n`, None when it is not in the table).
    pub fn resolve(self, rect_of: impl FnOnce(u32) -> Option<Rect>) -> Result<Drawing, String> {
        match self {
            Parsed::Ready(d) => Ok(d),
            Parsed::OnElement { n, make, mut drawing } => {
                let rect = rect_of(n).ok_or("stale_target")?;
                make(rect, &mut drawing);
                Ok(drawing)
            }
        }
    }
}

impl Drawing {
    /// The same drawing in global points, given how frame pixels map to them
    /// (`region` `[x, y, w, h]` in points shown at `frame` pixels).
    pub fn map(mut self, region: [f64; 4], frame: [u32; 2]) -> Drawing {
        let sx = region[2] / frame[0].max(1) as f64;
        let sy = region[3] / frame[1].max(1) as f64;
        let p = |(x, y): (f64, f64)| (region[0] + x * sx, region[1] + y * sy);
        let rect = |r: Rect| [region[0] + r[0] * sx, region[1] + r[1] * sy, r[2] * sx, r[3] * sy];
        self.shape = match self.shape {
            Shape::Box(r) => Shape::Box(rect(r)),
            Shape::Ellipse(r) => Shape::Ellipse(rect(r)),
            Shape::EraseRect(r) => Shape::EraseRect(rect(r)),
            Shape::Circle { c, r } => Shape::Circle { c: p(c), r: r * sx },
            Shape::Line { pts, arrow, straight } => Shape::Line {
                pts: pts.into_iter().map(p).collect(),
                arrow,
                straight,
            },
            Shape::Ink { pts, marker } => Shape::Ink {
                pts: pts.into_iter().map(p).collect(),
                marker,
            },
            Shape::Step { k, at } => Shape::Step { k, at: p(at) },
            Shape::Label { at, text } => Shape::Label { at: p(at), text },
            Shape::Card { at, text } => Shape::Card { at: p(at), text },
            Shape::Text { at, text } => Shape::Text { at: p(at), text },
            Shape::Answer { at, text } => Shape::Answer { at: at.map(p), text },
            Shape::Point { at } => Shape::Point { at: p(at) },
            other => other,
        };
        self
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ready(line: &str) -> Drawing {
        match parse(line).unwrap() {
            Parsed::Ready(d) => d,
            other => panic!("{other:?}"),
        }
    }

    #[test]
    fn shapes_with_labels_and_options() {
        let d = ready(r#"box 10 20 30 40 "Save" color=red keep @save width=3"#);
        assert_eq!(d.shape, Shape::Box([10.0, 20.0, 30.0, 40.0]));
        assert_eq!(d.label.as_deref(), Some("Save"));
        assert_eq!(
            (d.color, d.keep, d.id.as_deref(), d.width),
            (Some([255, 69, 58, 255]), true, Some("save"), Some(3.0))
        );
        assert_eq!(ready("highlight 1 2 3 4 blue").color, Some([10, 132, 255, 255]));
        assert_eq!(ready("circle 5 6 7").shape, Shape::Circle { c: (5.0, 6.0), r: 7.0 });
        assert!(matches!(
            ready("arrow 1 2 3 4 straight").shape,
            Shape::Line {
                arrow: true,
                straight: true,
                ..
            }
        ));
        assert!(matches!(ready("stroke 1 1 2 2 3 3").shape, Shape::Line { ref pts, .. } if pts.len() == 3));
        assert_eq!(
            ready("pen 10 10 5 0 0 5").shape,
            Shape::Ink {
                pts: vec![(10.0, 10.0), (15.0, 10.0), (15.0, 15.0)],
                marker: false
            }
        );
        assert_eq!(
            ready(r#"step 2 50 60 "then this""#).shape,
            Shape::Step { k: 2, at: (50.0, 60.0) }
        );
        assert_eq!(
            ready(r#"card 1 2 "a\nb""#).shape,
            Shape::Card {
                at: (1.0, 2.0),
                text: "a\nb".into()
            }
        );
        assert_eq!(
            ready(r#"answer "**Yes**""#).shape,
            Shape::Answer {
                at: None,
                text: "**Yes**".into()
            }
        );
        assert_eq!(ready(r#"point 3 4 "here""#).label.as_deref(), Some("here"));
        assert_eq!(ready("erase @save").shape, Shape::EraseId("save".into()));
        assert_eq!(ready("clear").shape, Shape::Clear);
        assert_eq!(ready("box 1 1 2 2 color=#00ff0080").color, Some([0, 255, 0, 128]));
    }

    #[test]
    fn malformed_lines_are_refused() {
        for bad in [
            "box 1 2 3",
            "box 1 2 0 4",
            "circle 1 2 -3",
            "arrow 1 2",
            "label 1 2",
            "label 1 2 \"unclosed",
            "step 100 1 1",
            "box 1 2 3 4 color=plaid",
            "box 1 2 3 4 @bad!id",
            "answer",
            "pen 1 1",
        ] {
            assert!(parse(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn element_lines_draw_on_the_elements_frame() {
        let rect = [100.0, 50.0, 40.0, 20.0];
        let d = parse(r#"box #3 "here" green"#)
            .unwrap()
            .resolve(|n| (n == 3).then_some(rect))
            .unwrap();
        assert_eq!((d.shape, d.label.as_deref()), (Shape::Box(rect), Some("here")));
        let p = parse("point #3").unwrap().resolve(|_| Some(rect)).unwrap();
        assert_eq!(p.shape, Shape::Point { at: (120.0, 60.0) });
        let s = parse("step 4 #3").unwrap().resolve(|_| Some(rect)).unwrap();
        assert_eq!(
            s.shape,
            Shape::Step {
                k: 4,
                at: (100.0, 50.0)
            }
        );
        let c = parse(r#"card #3 "Click here""#)
            .unwrap()
            .resolve(|_| Some(rect))
            .unwrap();
        assert_eq!(
            c.shape,
            Shape::Card {
                at: (100.0, 76.0),
                text: "Click here".into()
            }
        );
        assert_eq!(parse("box #9").unwrap().resolve(|_| None), Err("stale_target".into()));
    }

    #[test]
    fn frame_pixels_map_to_global_points() {
        // A 960-px frame of a 1920-pt display at x = 1920 (a second monitor).
        let d = ready("box 10 20 30 40").map([1920.0, 0.0, 1920.0, 1080.0], [960, 540]);
        assert_eq!(d.shape, Shape::Box([1940.0, 40.0, 60.0, 80.0]));
        let c = ready("circle 100 100 10").map([0.0, 0.0, 200.0, 200.0], [100, 100]);
        assert_eq!(
            c.shape,
            Shape::Circle {
                c: (200.0, 200.0),
                r: 20.0
            }
        );
    }

    #[test]
    fn draw_verbs_are_known() {
        assert!(is_draw("box 1 2 3 4") && is_draw("Answer \"x\"") && is_draw("point 1 2"));
        assert!(!is_draw("click 1 2") && !is_draw("say \"hi\""));
    }
}
