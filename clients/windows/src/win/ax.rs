//! UI Automation on the bound target only: ElementFromHandleBuildCache on each
//! of the target's top-level windows with one cache request (control view,
//! subtree), then `uia::to_ax`. Field values are read afterwards for plain
//! text fields only; a password field, and anything under one, is never read.
//!
//! A Store app is read from its CoreWindow (winlist::owner), never from the
//! frame host that draws every Store app.
//!
//! Acting never touches the pointer: InvokePattern, TogglePattern,
//! SelectionItemPattern, ExpandCollapsePattern, ValuePattern.SetValue and
//! SetFocus on the element the session picked from the table, and as the last
//! press choice LegacyIAccessible DoDefaultAction (classic Win32 controls with
//! none of those patterns). One action is chosen in `uia::plan_act`; never a
//! password field.

use std::collections::HashMap;

use freefall_client_core::backend::{Accessibility, AxAction, Front, Place, Seen, Under};
use freefall_client_core::privacy::{AxNode, TargetBinding};
use freefall_client_core::protocol::AxElement;
use freefall_client_core::protocol::Point;
use windows::Win32::Foundation::{HWND, POINT};
use windows::Win32::System::Com::{CLSCTX_INPROC_SERVER, CoCreateInstance};
use windows::Win32::System::Ole::{SafeArrayAccessData, SafeArrayDestroy, SafeArrayUnaccessData};
use windows::Win32::System::Variant::VARIANT;
use windows::Win32::UI::Accessibility::{
    CUIAutomation, CUIAutomation8, IUIAutomation, IUIAutomation2, IUIAutomationCacheRequest, IUIAutomationCondition,
    IUIAutomationElement, IUIAutomationExpandCollapsePattern, IUIAutomationInvokePattern,
    IUIAutomationLegacyIAccessiblePattern, IUIAutomationSelectionItemPattern, IUIAutomationTextPattern,
    IUIAutomationTextRange, IUIAutomationTogglePattern, IUIAutomationValuePattern, PropertyConditionFlags,
    PropertyConditionFlags_IgnoreCase, PropertyConditionFlags_MatchSubstring, TextPatternRangeEndpoint_End,
    TextPatternRangeEndpoint_Start, TextUnit_Character, TreeScope_Descendants, TreeScope_Subtree,
    UIA_AutomationIdPropertyId, UIA_BoundingRectanglePropertyId, UIA_ClassNamePropertyId, UIA_ControlTypePropertyId,
    UIA_ExpandCollapsePatternId, UIA_HelpTextPropertyId, UIA_InvokePatternId, UIA_IsDialogPropertyId,
    UIA_IsEnabledPropertyId, UIA_IsOffscreenPropertyId, UIA_IsPasswordPropertyId, UIA_LegacyIAccessiblePatternId,
    UIA_NamePropertyId, UIA_PROPERTY_ID, UIA_ProcessIdPropertyId, UIA_SelectionItemPatternId, UIA_TextPatternId,
    UIA_TogglePatternId, UIA_ToggleToggleStatePropertyId, UIA_ValuePatternId, UIA_WindowIsModalPropertyId,
};
use windows::Win32::UI::WindowsAndMessaging::{
    FindWindowW, GA_ROOT, GetAncestor, GetCursorPos, GetForegroundWindow, WindowFromPoint,
};
use windows::core::{BSTR, w};

use super::probe;
use crate::uia::{self, Patterns, UiaAct, UiaElement, property};
use crate::winlist;

// The pure module's ids are the SDK's: checked when this compiles for Windows.
const _: () = {
    assert!(UIA_BoundingRectanglePropertyId.0 == property::BOUNDING_RECTANGLE);
    assert!(UIA_ProcessIdPropertyId.0 == property::PROCESS_ID);
    assert!(UIA_ControlTypePropertyId.0 == property::CONTROL_TYPE);
    assert!(UIA_NamePropertyId.0 == property::NAME);
    assert!(UIA_IsEnabledPropertyId.0 == property::IS_ENABLED);
    assert!(UIA_AutomationIdPropertyId.0 == property::AUTOMATION_ID);
    assert!(UIA_HelpTextPropertyId.0 == property::HELP_TEXT);
    assert!(UIA_IsPasswordPropertyId.0 == property::IS_PASSWORD);
    assert!(UIA_ClassNamePropertyId.0 == property::CLASS_NAME);
    assert!(UIA_WindowIsModalPropertyId.0 == property::WINDOW_IS_MODAL);
    assert!(UIA_IsDialogPropertyId.0 == property::IS_DIALOG);
};

/// Bounds of one read, so a huge app cannot stall the session.
const MAX_NODES: usize = 3000;
const MAX_DEPTH: usize = 40;
/// How often one word is looked for in a text.
const MAX_FINDS: usize = 200;

fn err(what: &'static str) -> impl Fn(windows::core::Error) -> String {
    move |e| format!("uia: {what}: {e}")
}

/// A cached boolean property; false when it is not cached, not supported or
/// not a boolean.
unsafe fn cached_bool(e: &IUIAutomationElement, id: i32) -> bool {
    // SAFETY: a cached read on an element from this thread's UIA client.
    unsafe { e.GetCachedPropertyValue(UIA_PROPERTY_ID(id)) }
        .ok()
        .and_then(|v| bool::try_from(&v).ok())
        .unwrap_or(false)
}

pub struct WinAx {
    /// Background mode (#747): focus-stealing UIA actions are refused.
    background: bool,
    uia: IUIAutomation,
    cache: IUIAutomationCacheRequest,
    /// Live elements of the last read, indexed by `UiaElement::handle`.
    store: Vec<IUIAutomationElement>,
    last: Vec<UiaElement>,
    /// Reads the focused element after each frame, with short timeouts: a
    /// hung app costs at most FOCUS_TIMEOUT_MS, never the session.
    focus_uia: Option<IUIAutomation>,
    /// Lists the front window: a big page takes longer than one element.
    list_uia: Option<IUIAutomation>,
}

const FOCUS_TIMEOUT_MS: u32 = 250;
/// Just under what the brain waits for the list.
const LIST_TIMEOUT_MS: u32 = 1500;

/// A UI Automation client that gives up on an app after `ms`.
fn patient(ms: u32) -> Option<IUIAutomation> {
    // SAFETY: COM is initialized (MTA) by win::init.
    unsafe {
        CoCreateInstance::<_, IUIAutomation2>(&CUIAutomation8, None, CLSCTX_INPROC_SERVER)
            .ok()
            .filter(|u| u.SetConnectionTimeout(ms).is_ok() && u.SetTransactionTimeout(ms).is_ok())
            .map(|u| u.into())
    }
}

/// File name without the folder and ".exe": `chrome`, `notepad`.
fn exe_stem(path: &str) -> String {
    let name = path.rsplit(['\\', '/']).next().unwrap_or(path);
    let lower = name.to_ascii_lowercase();
    match lower.strip_suffix(".exe") {
        Some(stem) => name[..stem.len()].to_string(),
        None => name.to_string(),
    }
}

impl WinAx {
    pub fn new(background: bool) -> Result<WinAx, String> {
        // SAFETY: COM is initialized (MTA) by win::init.
        unsafe {
            let uia: IUIAutomation =
                CoCreateInstance(&CUIAutomation, None, CLSCTX_INPROC_SERVER).map_err(err("CUIAutomation"))?;
            let cache = uia.CreateCacheRequest().map_err(err("cache request"))?;
            for id in property::CACHED {
                cache.AddProperty(UIA_PROPERTY_ID(id)).map_err(err("cache property"))?;
            }
            for id in property::DIALOG {
                // An older system refuses IsDialog: the others still tell a dialog.
                let _ = cache.AddProperty(UIA_PROPERTY_ID(id));
            }
            cache.SetTreeScope(TreeScope_Subtree).map_err(err("tree scope"))?;
            cache
                .SetTreeFilter(&uia.ControlViewCondition().map_err(err("control view"))?)
                .map_err(err("tree filter"))?;
            Ok(WinAx {
                background,
                uia,
                cache,
                store: Vec::new(),
                last: Vec::new(),
                focus_uia: patient(FOCUS_TIMEOUT_MS),
                list_uia: patient(LIST_TIMEOUT_MS),
            })
        }
    }

    /// One cached element to the pure struct; its value read only when allowed.
    fn read(&mut self, e: &IUIAutomationElement, under_password: bool, depth: usize) -> Result<UiaElement, String> {
        // SAFETY: cached reads on an element from this thread's UIA client.
        unsafe {
            let control_type = e.CachedControlType().map(|c| c.0).unwrap_or(0); // unknown: "group", never listed as a control
            let is_password = e.CachedIsPassword().map(|b| b.as_bool()).unwrap_or(true); // unknown: treat as secret
            let r = e.CachedBoundingRectangle().unwrap_or_default();
            let mut out = UiaElement {
                handle: self.store.len(),
                control_type,
                name: e.CachedName().map(|s| s.to_string()).unwrap_or_default(),
                automation_id: e.CachedAutomationId().map(|s| s.to_string()).unwrap_or_default(),
                help_text: e.CachedHelpText().map(|s| s.to_string()).unwrap_or_default(),
                is_enabled: e.CachedIsEnabled().map(|b| b.as_bool()).unwrap_or(false),
                is_password,
                process_id: e.CachedProcessId().unwrap_or(0) as u32,
                class_name: e.CachedClassName().map(|s| s.to_string()).unwrap_or_default(),
                is_dialog: cached_bool(e, property::IS_DIALOG),
                is_modal: cached_bool(e, property::WINDOW_IS_MODAL),
                // Screen rect for now; mapped to frame pixels by `tree`.
                rect: [
                    r.left as i64,
                    r.top as i64,
                    (r.right - r.left) as i64,
                    (r.bottom - r.top) as i64,
                ],
                ..Default::default()
            };
            self.store.push(e.clone());
            if uia::reads_value(control_type, is_password, under_password)
                && let Ok(p) = e.GetCurrentPatternAs::<IUIAutomationValuePattern>(UIA_ValuePatternId)
                && let Ok(v) = p.CurrentValue()
            {
                out.value = Some(uia::clip_value(&v.to_string()));
            }
            if depth < MAX_DEPTH
                && self.store.len() < MAX_NODES
                && let Ok(children) = e.GetCachedChildren()
            {
                let n = children.Length().unwrap_or(0);
                for i in 0..n {
                    if self.store.len() >= MAX_NODES {
                        break;
                    }
                    if let Ok(c) = children.GetElement(i) {
                        let child = self.read(&c, under_password || is_password, depth + 1)?;
                        out.children.push(child);
                    }
                }
            }
            Ok(out)
        }
    }

    fn patterns(e: &IUIAutomationElement) -> Patterns {
        // SAFETY: pattern queries on a live element; failures mean "not supported".
        unsafe {
            Patterns {
                invoke: e
                    .GetCurrentPatternAs::<IUIAutomationInvokePattern>(UIA_InvokePatternId)
                    .is_ok(),
                toggle: e
                    .GetCurrentPatternAs::<IUIAutomationTogglePattern>(UIA_TogglePatternId)
                    .is_ok(),
                selection_item: e
                    .GetCurrentPatternAs::<IUIAutomationSelectionItemPattern>(UIA_SelectionItemPatternId)
                    .is_ok(),
                expand_collapse: e
                    .GetCurrentPatternAs::<IUIAutomationExpandCollapsePattern>(UIA_ExpandCollapsePatternId)
                    .is_ok(),
                value: e
                    .GetCurrentPatternAs::<IUIAutomationValuePattern>(UIA_ValuePatternId)
                    .is_ok(),
                default_action: e
                    .GetCurrentPatternAs::<IUIAutomationLegacyIAccessiblePattern>(UIA_LegacyIAccessiblePatternId)
                    .and_then(|p| p.CurrentDefaultAction())
                    .is_ok_and(|a| !a.is_empty()),
            }
        }
    }
}

fn map_rects(e: &mut UiaElement, region: [f64; 4], frame: [u32; 2]) {
    let r = e.rect;
    e.rect = uia::frame_rect([r[0] as f64, r[1] as f64, r[2] as f64, r[3] as f64], region, frame);
    for c in &mut e.children {
        map_rects(c, region, frame);
    }
}

/// The front window's title, and the other open windows as (app, title),
/// topmost first. Freefall's own windows and the shell's are no apps.
fn open_windows(front: isize) -> (String, Vec<(String, String)>) {
    let mut apps: HashMap<u32, String> = HashMap::new();
    let others = winlist::open_windows(&probe::raw_windows(), front, std::process::id())
        .into_iter()
        .filter_map(|(pid, hwnd)| {
            let title = probe::title(hwnd);
            let title = title.trim();
            if title.is_empty() {
                return None;
            }
            let app = apps
                .entry(pid)
                .or_insert_with(|| probe::image_path(pid).map(|p| exe_stem(&p)).unwrap_or_default());
            Some((app.clone(), title.to_string()))
        })
        .collect();
    (probe::title(front).trim().to_string(), others)
}

impl WinAx {
    /// The element of `window` near `point` that carries the words the model
    /// read on its target: role, name and middle. Containers are left out: a
    /// page is named after its title, and its middle is nothing.
    fn nearby(&self, window: HWND, point: (f64, f64), words: &str) -> Option<(String, String, (f64, f64))> {
        const MOST: i32 = 60;
        let uia = self.focus_uia.as_ref()?;
        let search = uia::search_words(words);
        if search.is_empty() {
            return None;
        }
        // SAFETY: one cached search on this thread's UIA client, bounded by its timeouts.
        unsafe {
            let named = uia
                .CreatePropertyConditionEx(
                    UIA_NamePropertyId,
                    &VARIANT::from(BSTR::from(search)),
                    PropertyConditionFlags(
                        PropertyConditionFlags_IgnoreCase.0 | PropertyConditionFlags_MatchSubstring.0,
                    ),
                )
                .ok()?;
            let shown = uia
                .CreatePropertyCondition(UIA_IsOffscreenPropertyId, &VARIANT::from(false))
                .ok()?;
            let both = uia.CreateAndCondition(&named, &shown).ok()?;
            let cache = uia.CreateCacheRequest().ok()?;
            for id in [
                UIA_NamePropertyId,
                UIA_ControlTypePropertyId,
                UIA_BoundingRectanglePropertyId,
            ] {
                cache.AddProperty(id).ok()?;
            }
            let root = uia.ElementFromHandle(window).ok()?;
            let all = root.FindAllBuildCache(TreeScope_Descendants, &both, &cache).ok()?;
            let mut found = Vec::new();
            let mut roles = Vec::new();
            for i in 0..all.Length().ok()?.min(MOST) {
                let Ok(e) = all.GetElement(i) else { continue };
                let role = uia::role(e.CachedControlType().map(|c| c.0).unwrap_or_default());
                if matches!(role, "group" | "window" | "document") {
                    continue;
                }
                let r = e.CachedBoundingRectangle().unwrap_or_default();
                let rect = [r.left, r.top, r.right - r.left, r.bottom - r.top].map(f64::from);
                found.push((e.CachedName().map(|n| n.to_string()).unwrap_or_default(), rect));
                roles.push(role);
            }
            let i = uia::meant(words, point, &found)?;
            let (name, [l, t, w, h]) = &found[i];
            Some((
                roles[i].to_string(),
                name.trim().to_string(),
                (l + w / 2.0, t + h / 2.0),
            ))
        }
    }
}

impl WinAx {
    /// The named things of one window that can be pressed or typed in.
    fn list(&self, window: HWND, shown: [f64; 4], app: &str, out: &mut Vec<Seen>) -> windows::core::Result<()> {
        const MOST: i32 = 1200;
        let Some(uia) = self.list_uia.as_ref() else {
            return Ok(());
        };
        // SAFETY: one cached search on this thread's UIA client, bounded by its timeouts.
        unsafe {
            let kinds = uia::control::LISTED
                .iter()
                .map(|id| {
                    uia.CreatePropertyCondition(UIA_ControlTypePropertyId, &VARIANT::from(*id))
                        .map(Some)
                })
                .collect::<windows::core::Result<Vec<Option<IUIAutomationCondition>>>>()?;
            let kind = uia.CreateOrConditionFromNativeArray(&kinds)?;
            let on = uia.CreatePropertyCondition(UIA_IsOffscreenPropertyId, &VARIANT::from(false))?;
            let both = uia.CreateAndCondition(&kind, &on)?;
            let cache = uia.CreateCacheRequest()?;
            for id in [
                UIA_NamePropertyId,
                UIA_ControlTypePropertyId,
                UIA_BoundingRectanglePropertyId,
                UIA_ToggleToggleStatePropertyId,
                UIA_HelpTextPropertyId,
                UIA_AutomationIdPropertyId,
            ] {
                cache.AddProperty(id)?;
            }
            let root = uia.ElementFromHandle(window)?;
            let all = root.FindAllBuildCache(TreeScope_Descendants, &both, &cache)?;
            for i in 0..all.Length()?.min(MOST) {
                let Ok(e) = all.GetElement(i) else { continue };
                let mut name = e.CachedName().map(|n| n.to_string()).unwrap_or_default();
                let kind = e.CachedControlType().map(|c| c.0).unwrap_or_default();
                if name.trim().is_empty() {
                    let help = e.CachedHelpText().map(|n| n.to_string()).unwrap_or_default();
                    let id = e.CachedAutomationId().map(|n| n.to_string()).unwrap_or_default();
                    name = uia::other_name(&help, &id);
                }
                let Some(role) = uia::listed(kind, &name, app) else {
                    continue;
                };
                let r = e.CachedBoundingRectangle().unwrap_or_default();
                let rect = [r.left, r.top, r.right - r.left, r.bottom - r.top].map(f64::from);
                if let Some(center) = uia::middle(rect, shown) {
                    // 0 off, 1 on; 2 also stands for "no switch at all".
                    let state = e.GetCachedPropertyValue(UIA_ToggleToggleStatePropertyId);
                    let on = match state.ok().and_then(|v| i32::try_from(&v).ok()) {
                        Some(0) => Some(false),
                        Some(1) => Some(true),
                        _ => None,
                    };
                    out.push(Seen {
                        role: role.to_string(),
                        name: name.trim().to_string(),
                        center,
                        on,
                    });
                }
            }
        }
        Ok(())
    }
}

/// The apps on the taskbar, open or pinned, as "taskbar" rows ("Notepad -
/// 1 running window"): the way to a window that is not in front. Nothing when
/// the taskbar is hidden or cannot be read. It has a client of its own, so
/// that it can be read while another thread reads the window in front.
pub fn taskbar() -> Vec<Seen> {
    fn read(out: &mut Vec<Seen>) -> windows::core::Result<()> {
        let Some(uia) = patient(LIST_TIMEOUT_MS / 3) else {
            return Ok(());
        };
        // SAFETY: one cached search on this thread's UIA client, bounded by
        // its timeouts; the process has a multithreaded COM apartment (win::init).
        unsafe {
            let bar = FindWindowW(w!("Shell_TrayWnd"), None)?;
            let on = uia.CreatePropertyCondition(UIA_IsOffscreenPropertyId, &VARIANT::from(false))?;
            let cache = uia.CreateCacheRequest()?;
            for id in [
                UIA_NamePropertyId,
                UIA_AutomationIdPropertyId,
                UIA_BoundingRectanglePropertyId,
            ] {
                cache.AddProperty(id)?;
            }
            let all = uia
                .ElementFromHandle(bar)?
                .FindAllBuildCache(TreeScope_Descendants, &on, &cache)?;
            for i in 0..all.Length()?.min(200) {
                let Ok(e) = all.GetElement(i) else { continue };
                let id = e.CachedAutomationId().map(|n| n.to_string()).unwrap_or_default();
                let name = e.CachedName().map(|n| n.to_string()).unwrap_or_default();
                let r = e.CachedBoundingRectangle().unwrap_or_default();
                if id.starts_with("Appid:") && !name.trim().is_empty() && r.right - r.left > 4 && r.bottom - r.top > 4 {
                    out.push(Seen {
                        role: "taskbar".into(),
                        name: name.trim().to_string(),
                        center: (f64::from(r.left + r.right) / 2.0, f64::from(r.top + r.bottom) / 2.0),
                        on: None,
                    });
                }
            }
        }
        Ok(())
    }
    let mut out = Vec::new();
    let _ = read(&mut out);
    out
}

impl WinAx {
    /// `seen` for the window `front`, whichever is in front.
    pub fn seen_in(&self, front: isize) -> Option<Vec<Seen>> {
        self.list_uia.as_ref()?;
        let raws = probe::raw_windows();
        let mut out = Vec::new();
        // The front window, and first the menus and lists it has open.
        for (hwnd, rect) in winlist::front_and_menus(&raws, front, std::process::id()) {
            let (pid, root) = probe::owner_of(probe::hwnd(hwnd));
            let app = probe::image_path(pid).map(|p| exe_stem(&p)).unwrap_or_default();
            let listed = self.list(probe::hwnd(root), rect, &app, &mut out);
            if listed.is_err() && hwnd == front {
                return None; // hung, closing or too slow: it cannot tell
            }
        }
        Some(out)
    }
}

/// Where `words` stand in the text of `e` (`Accessibility::find`). Compared
/// here, whole words only; the text goes nowhere.
///
/// # Safety
/// `e` is an element of a UIA client of this thread.
pub unsafe fn words_in(e: &IUIAutomationElement, words: &str) -> Option<Vec<Place>> {
    let mut out = Vec::new();
    // SAFETY: live reads on the caller's UIA client, bounded by its timeouts.
    unsafe {
        let text: IUIAutomationTextPattern = e.GetCurrentPatternAs(UIA_TextPatternId).ok()?;
        let rest = text.DocumentRange().ok()?;
        for _ in 0..MAX_FINDS {
            // An error is also how "not there" comes back.
            let Ok(hit) = rest.FindText(&BSTR::from(words), false, true) else {
                break;
            };
            if rest
                .MoveEndpointByRange(TextPatternRangeEndpoint_Start, &hit, TextPatternRangeEndpoint_End)
                .is_err()
            {
                break;
            }
            let Some((before, after)) = beside(&hit) else { break };
            if uia::whole_word(before, after) {
                let rects = rects_of(&hit);
                if let (Some(a), Some(b)) = (rects.first(), rects.last()) {
                    out.push(Place {
                        from: (a[0], a[1] + a[3] / 2.0),
                        to: (b[0] + b[2], b[1] + b[3] / 2.0),
                        space_before: before == Some(' '),
                        space_after: after == Some(' '),
                    });
                }
            }
        }
    }
    Some(out)
}

/// The whole text of `e` (`Accessibility::text`); None when it is too long.
///
/// # Safety
/// As `words_in`.
pub unsafe fn text_of(e: &IUIAutomationElement) -> Option<String> {
    let most = freefall_client_core::protocol::MAX_TEXT as i32;
    // SAFETY: as `words_in`.
    let text = unsafe {
        let text: IUIAutomationTextPattern = e.GetCurrentPatternAs(UIA_TextPatternId).ok()?;
        text.DocumentRange().ok()?.GetText(2 * most).ok()?.to_string()
    };
    let text = text.replace("\r\n", "\n").replace(['\r', '\u{b}', '\u{2028}'], "\n");
    (text.chars().count() as i32 <= most).then_some(text)
}

/// The letters just before and just after a range.
unsafe fn beside(hit: &IUIAutomationTextRange) -> Option<(Option<char>, Option<char>)> {
    // SAFETY: as `words_in`.
    unsafe {
        let before = hit.Clone().ok()?;
        before
            .MoveEndpointByRange(TextPatternRangeEndpoint_End, hit, TextPatternRangeEndpoint_Start)
            .ok()?;
        let back = before
            .MoveEndpointByUnit(TextPatternRangeEndpoint_Start, TextUnit_Character, -1)
            .ok()?;
        let after = hit.Clone().ok()?;
        after
            .MoveEndpointByRange(TextPatternRangeEndpoint_Start, hit, TextPatternRangeEndpoint_End)
            .ok()?;
        let on = after
            .MoveEndpointByUnit(TextPatternRangeEndpoint_End, TextUnit_Character, 1)
            .ok()?;
        let read = |r: &IUIAutomationTextRange| r.GetText(4).map(|t| t.to_string()).unwrap_or_default();
        Some((
            if back == 0 { None } else { read(&before).chars().last() },
            if on == 0 { None } else { read(&after).chars().next() },
        ))
    }
}

/// The lines a range covers, in screen coordinates; none when it is scrolled away.
unsafe fn rects_of(range: &IUIAutomationTextRange) -> Vec<[f64; 4]> {
    // SAFETY: the array is owned here: read while locked, then destroyed.
    unsafe {
        let Ok(array) = range.GetBoundingRectangles() else {
            return Vec::new();
        };
        if array.is_null() {
            return Vec::new();
        }
        let mut data = std::ptr::null_mut();
        let mut out = Vec::new();
        if SafeArrayAccessData(array, &mut data).is_ok() {
            let n = (*array).rgsabound[0].cElements as usize;
            let v = std::slice::from_raw_parts(data as *const f64, if data.is_null() { 0 } else { n });
            out = v
                .chunks_exact(4)
                .map(|c| [c[0], c[1], c[2], c[3]])
                .filter(|r| r[2] > 0.0 && r[3] > 0.0)
                .collect();
            let _ = SafeArrayUnaccessData(array);
        }
        let _ = SafeArrayDestroy(array);
        out
    }
}

impl Accessibility for WinAx {
    fn seen(&mut self) -> Option<Vec<Seen>> {
        // SAFETY: a plain read.
        let front = unsafe { GetForegroundWindow() }.0 as isize;
        std::thread::scope(|s| {
            let bar = s.spawn(taskbar);
            let rows = self.seen_in(front);
            let mut all = bar.join().unwrap_or_default();
            all.extend(rows?); // the taskbar first: a page can have more rows than are sent
            Some(all)
        })
    }

    fn can_list_front(&self) -> bool {
        self.list_uia.is_some()
    }

    fn front(&mut self) -> Option<Front> {
        let mut p = POINT::default();
        // SAFETY: plain reads.
        let fg = unsafe {
            GetCursorPos(&mut p).ok()?;
            GetForegroundWindow()
        };
        // A Store app's frame belongs to the frame host: name the app inside.
        let (pid, _) = probe::owner_of(fg);
        let app = probe::image_path(pid).map(|path| exe_stem(&path)).unwrap_or_default();
        let focus = self.focus_uia.as_ref().and_then(|uia| {
            // SAFETY: live reads on this thread's UIA client, bounded by its timeouts.
            unsafe {
                let e = uia.GetFocusedElement().ok()?;
                // Only focus inside the front app: never another process's element.
                if e.CurrentProcessId().ok()? as u32 != pid {
                    return None;
                }
                let role = uia::role(e.CurrentControlType().ok()?.0);
                let name = e.CurrentName().map(|b| b.to_string()).unwrap_or_default();
                Some((role.to_string(), name.trim().to_string()))
            }
        });
        let (title, windows) = open_windows(fg.0 as isize);
        Some(Front {
            pid,
            app,
            title,
            windows: Some(windows),
            focus,
            pointer: Point {
                x: p.x as f64,
                y: p.y as f64,
            },
        })
    }

    fn can_find_words(&self) -> bool {
        self.list_uia.is_some()
    }

    fn find(&mut self, words: &str) -> Option<Vec<Place>> {
        let uia = self.list_uia.as_ref()?;
        // SAFETY: live reads on this thread's UIA client, bounded by its timeouts.
        unsafe {
            let e = uia.GetFocusedElement().ok()?;
            let (front, _) = probe::owner_of(GetForegroundWindow());
            // Only focus inside the front app, and never a password.
            if e.CurrentProcessId().ok()? as u32 != front || e.CurrentIsPassword().map_or(true, |p| p.as_bool()) {
                return None;
            }
            words_in(&e, words)
        }
    }

    fn text(&mut self) -> Option<String> {
        let uia = self.list_uia.as_ref()?;
        // SAFETY: live reads on this thread's UIA client, bounded by its timeouts.
        unsafe {
            let e = uia.GetFocusedElement().ok()?;
            let (front, _) = probe::owner_of(GetForegroundWindow());
            if e.CurrentProcessId().ok()? as u32 != front || e.CurrentIsPassword().map_or(true, |p| p.as_bool()) {
                return None;
            }
            text_of(&e)
        }
    }

    fn can_name_points(&self) -> bool {
        self.focus_uia.is_some()
    }

    fn at(&mut self, point: Option<(f64, f64)>, words: Option<&str>) -> Option<Under> {
        let uia = self.focus_uia.as_ref()?;
        // SAFETY: live reads on this thread's UIA client, bounded by its timeouts.
        unsafe {
            let (e, window) = match point {
                Some((x, y)) => {
                    let p = POINT {
                        x: x.floor() as i32,
                        y: y.floor() as i32,
                    };
                    (uia.ElementFromPoint(p).ok(), GetAncestor(WindowFromPoint(p), GA_ROOT))
                }
                None => (uia.GetFocusedElement().ok(), GetForegroundWindow()),
            };
            let (pid, _) = probe::owner_of(window);
            let mut under = Under {
                window: probe::title(window.0 as isize).trim().to_string(),
                app: probe::image_path(pid).map(|p| exe_stem(&p)).unwrap_or_default(),
                ..Default::default()
            };
            let walker = uia.ControlViewWalker().ok();
            let mut next = e;
            // An icon or a word inside a button: the button is what is there.
            for _ in 0..5 {
                let Some(e) = next else { break };
                let role = uia::role(e.CurrentControlType().map(|c| c.0).unwrap_or_default());
                let name = e.CurrentName().map(|n| n.to_string()).unwrap_or_default();
                let name = name.trim();
                let acts = !matches!(role, "text" | "image" | "group" | "window" | "document");
                if under.role.is_empty() || (acts && !name.is_empty()) {
                    under.role = role.to_string();
                    under.name = name.to_string();
                }
                if acts && !name.is_empty() {
                    break;
                }
                next = walker.as_ref().and_then(|w| w.GetParentElement(&e).ok());
            }
            if let (Some(p), Some(words)) = (point, words)
                && uia::carries(&under.name, words).is_none()
                && let Some((role, name, center)) = self.nearby(window, p, words)
            {
                (under.role, under.name, under.center) = (role, name, Some(center));
            }
            Some(under)
        }
    }

    fn tree(&mut self, target: TargetBinding, region: [f64; 4], frame: [u32; 2]) -> Result<Vec<AxNode>, String> {
        self.store.clear();
        self.last.clear();
        if probe::start_time(target.pid) != Some(target.start_time) {
            return Err("uia: the target app exited".into());
        }
        // Only the target's own top-level windows: no other process is read.
        // File Explorer's desktop and taskbars are left out (winlist::ax_windows).
        let windows = probe::windows();
        let classes: Vec<(isize, String)> = winlist::paint_order(&windows, target)
            .into_iter()
            .rev()
            .map(|(hwnd, _)| (hwnd, probe::class_name(probe::hwnd(hwnd))))
            .collect();
        let classes: Vec<(isize, &str)> = classes.iter().map(|(h, c)| (*h, c.as_str())).collect();
        for hwnd in winlist::ax_windows(&classes) {
            // A Store app is read from its CoreWindow: the frame around it
            // belongs to the frame host, and to_ax drops other processes' nodes.
            let (pid, root) = probe::owner_of(probe::hwnd(hwnd));
            if pid != target.pid {
                continue; // changed owner between the list and the read
            }
            // SAFETY: a window of the target, checked just above.
            let root = match unsafe { self.uia.ElementFromHandleBuildCache(probe::hwnd(root), &self.cache) } {
                Ok(r) => r,
                Err(_) => continue, // closed between the list and the read
            };
            let mut e = self.read(&root, false, 0)?;
            map_rects(&mut e, region, frame);
            self.last.push(e);
        }
        let start = probe::memo_start_time();
        Ok(self.last.iter().map(|e| uia::to_ax(e, &start)).collect())
    }

    fn act(&mut self, target: TargetBinding, element: &AxElement, action: &AxAction) -> Result<&'static str, String> {
        let start = probe::memo_start_time();
        let found = uia::locate(&self.last, element, &start, target)
            .ok_or("stale_target")?
            .clone();
        let live = self.store.get(found.handle).ok_or("stale_target")?.clone();
        let mut e = found;
        e.patterns = Self::patterns(&live);
        // The current text, to append to (never read for a password field:
        // plan_act refuses those before anything is read or written).
        let current = if matches!(action, AxAction::Insert(_)) && !e.is_password {
            // SAFETY: ValuePattern on a live, non-password element of the target.
            unsafe {
                let p = live
                    .GetCurrentPatternAs::<IUIAutomationValuePattern>(UIA_ValuePatternId)
                    .ok();
                if let Some(p) = &p
                    && p.CurrentIsReadOnly().map(|b| b.as_bool()).unwrap_or(true)
                {
                    return Err("bad_command: the field is read-only".into());
                }
                p.and_then(|p| p.CurrentValue().ok()).map(|v| v.to_string())
            }
        } else {
            None
        };
        let act = uia::plan_act(&e, action, current.as_deref(), self.background)?;
        // SAFETY: pattern calls on a live element of the bound target.
        unsafe {
            match &act {
                UiaAct::Invoke => live
                    .GetCurrentPatternAs::<IUIAutomationInvokePattern>(UIA_InvokePatternId)
                    .and_then(|p| p.Invoke()),
                UiaAct::Toggle => live
                    .GetCurrentPatternAs::<IUIAutomationTogglePattern>(UIA_TogglePatternId)
                    .and_then(|p| p.Toggle()),
                UiaAct::Select => live
                    .GetCurrentPatternAs::<IUIAutomationSelectionItemPattern>(UIA_SelectionItemPatternId)
                    .and_then(|p| p.Select()),
                UiaAct::Expand => live
                    .GetCurrentPatternAs::<IUIAutomationExpandCollapsePattern>(UIA_ExpandCollapsePatternId)
                    .and_then(|p| p.Expand()),
                UiaAct::DefaultAction => live
                    .GetCurrentPatternAs::<IUIAutomationLegacyIAccessiblePattern>(UIA_LegacyIAccessiblePatternId)
                    .and_then(|p| p.DoDefaultAction()),
                UiaAct::Focus => live.SetFocus(),
                UiaAct::SetValue(v) => live
                    .GetCurrentPatternAs::<IUIAutomationValuePattern>(UIA_ValuePatternId)
                    .and_then(|p| p.SetValue(&BSTR::from(v.as_str()))),
            }
        }
        .map_err(err("act"))?;
        Ok(act.via())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_front_app_is_named_by_its_executable() {
        assert_eq!(
            exe_stem(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            "chrome"
        );
        assert_eq!(exe_stem(r"C:\Windows\System32\NOTEPAD.EXE"), "NOTEPAD");
        assert_eq!(exe_stem("msedge"), "msedge");
    }

    #[test]
    fn this_desktop_reports_its_front_app_and_pointer() {
        // Reads only: the front window's process, its focus and the pointer.
        super::super::init().unwrap();
        let mut ax = WinAx::new(false).unwrap();
        let front = ax.front().expect("a pointer");
        // A locked screen has no front window: no app, no focus.
        if front.pid == 0 {
            assert_eq!((front.app.as_str(), &front.focus), ("", &None));
        } else {
            assert!(!front.app.is_empty(), "{front:?}");
        }
        if let Some((role, _)) = &front.focus {
            assert!(!role.is_empty());
        }
    }
}
