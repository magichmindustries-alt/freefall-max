//! The microphone (WASAPI, shared mode): 24 kHz mono PCM16, which Windows
//! converts to from whatever the device runs at (`AUTOCONVERTPCM`). It runs
//! on its own thread and hands chunks of about 20 ms to a callback until
//! it is stopped. Nothing here decides what is speech or sends anything:
//! the app's speech detector does that.
//!
//! Windows shows its microphone-in-use icon while this runs, and the
//! privacy setting "Let desktop apps access your microphone" can block it;
//! then `start` fails and says so.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread::JoinHandle;
use std::time::Duration;

use windows::Win32::Devices::FunctionDiscovery::PKEY_Device_FriendlyName;
use windows::Win32::Media::Audio::Endpoints::IAudioEndpointVolume;
use windows::Win32::Media::Audio::{
    AUDCLNT_BUFFERFLAGS_SILENT, AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM,
    AUDCLNT_STREAMFLAGS_LOOPBACK, AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY, DEVICE_STATE_ACTIVE, IAudioCaptureClient,
    IAudioClient, IMMDevice, IMMDeviceEnumerator, MMDeviceEnumerator, WAVE_FORMAT_PCM, WAVEFORMATEX, eCapture,
    eConsole, eRender,
};
use windows::Win32::System::Com::StructuredStorage::PropVariantToStringAlloc;
use windows::Win32::System::Com::{
    CLSCTX_ALL, COINIT_MULTITHREADED, CoCreateInstance, CoInitializeEx, CoTaskMemFree, CoUninitialize, STGM_READ,
};
use windows::core::{HSTRING, PWSTR};

pub const RATE: u32 = 24_000;

/// A capture device: its Windows id and the name the Sound settings show.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Device {
    pub id: String,
    pub name: String,
}

struct Com;

impl Com {
    fn init() -> Com {
        // SAFETY: per thread; S_FALSE (already initialized) is fine too.
        let _ = unsafe { CoInitializeEx(None, COINIT_MULTITHREADED) };
        Com
    }
}

impl Drop for Com {
    fn drop(&mut self) {
        // SAFETY: balances `init` on this thread.
        unsafe { CoUninitialize() };
    }
}

fn take_pwstr(p: PWSTR) -> String {
    // SAFETY: a COM-allocated string, read then freed once.
    unsafe {
        let s = p.to_string().unwrap_or_default();
        CoTaskMemFree(Some(p.0 as *const _));
        s
    }
}

fn enumerator() -> Result<IMMDeviceEnumerator, String> {
    // SAFETY: the system's device enumerator, on a COM thread.
    unsafe { CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL) }
        .map_err(|e| format!("cannot list microphones: {e}"))
}

fn describe(d: &IMMDevice) -> Option<Device> {
    // SAFETY: reading a device's id and name.
    unsafe {
        let id = take_pwstr(d.GetId().ok()?);
        let name = d
            .OpenPropertyStore(STGM_READ)
            .ok()
            .and_then(|store| store.GetValue(&PKEY_Device_FriendlyName).ok())
            .and_then(|v| PropVariantToStringAlloc(&v).ok())
            .map(take_pwstr)
            .unwrap_or_else(|| "Microphone".into());
        Some(Device { id, name })
    }
}

/// The microphones that are plugged in and on, the default first.
pub fn devices() -> Vec<Device> {
    let _com = Com::init();
    let Ok(en) = enumerator() else {
        return Vec::new();
    };
    let mut out = Vec::new();
    // SAFETY: COM calls on this thread.
    unsafe {
        let default = en
            .GetDefaultAudioEndpoint(eCapture, eConsole)
            .ok()
            .and_then(|d| describe(&d));
        if let Some(d) = &default {
            out.push(d.clone());
        }
        if let Ok(all) = en.EnumAudioEndpoints(eCapture, DEVICE_STATE_ACTIVE) {
            for i in 0..all.GetCount().unwrap_or(0) {
                if let Some(d) = all.Item(i).ok().and_then(|d| describe(&d))
                    && Some(&d) != default.as_ref()
                {
                    out.push(d);
                }
            }
        }
    }
    out
}

/// The microphone's Windows level: muted, and its volume 0..1.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Level {
    pub muted: bool,
    pub volume: f32,
}

/// The level Windows sets for `device` (None: the default microphone).
pub fn level(device: Option<&str>) -> Option<Level> {
    let _com = Com::init();
    let en = enumerator().ok()?;
    // SAFETY: COM calls on this thread.
    unsafe {
        let dev = match device {
            Some(id) => en.GetDevice(&HSTRING::from(id)).ok()?,
            None => en.GetDefaultAudioEndpoint(eCapture, eConsole).ok()?,
        };
        let vol: IAudioEndpointVolume = dev.Activate(CLSCTX_ALL, None).ok()?;
        Some(Level {
            muted: vol.GetMute().ok()?.as_bool(),
            volume: vol.GetMasterVolumeLevelScalar().ok()?,
        })
    }
}

/// What to tell the user when the microphone records only silence.
pub fn silent_reason(name: &str, level: Option<Level>) -> String {
    match level {
        Some(l) if l.muted => format!("{name} is muted in Windows: unmute it in Sound settings"),
        Some(l) if l.volume < 0.05 => format!("{name} is at volume 0 in Windows: turn it up in Sound settings"),
        _ => format!("{name} hears nothing: is a microphone plugged in?"),
    }
}

/// The microphone while it records. Dropping it stops it.
pub struct Mic {
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

/// The microphone that should be used is another one now (a headset was
/// plugged in, or the default was changed): open it again.
pub const CHANGED: &str = "another microphone is to be used now";
/// How often that is looked at.
const LOOK_EVERY: Duration = Duration::from_secs(2);

/// The id of the microphone to use: `wanted` while it is there, else the
/// default one.
fn to_use(en: &IMMDeviceEnumerator, wanted: Option<&str>) -> Option<String> {
    // SAFETY: COM calls on this thread.
    unsafe {
        if let Some(id) = wanted
            && let Ok(d) = en.GetDevice(&HSTRING::from(id))
            && d.GetState().is_ok_and(|s| s == DEVICE_STATE_ACTIVE)
        {
            return Some(id.to_string());
        }
        let d = en.GetDefaultAudioEndpoint(eCapture, eConsole).ok()?;
        Some(take_pwstr(d.GetId().ok()?))
    }
}

impl Mic {
    /// Open `device` (None: the default microphone; the default one also
    /// while `device` is not there) and call `on_audio` with each chunk of
    /// samples from the capture thread. `on_error` is told once if the
    /// microphone is lost later (unplugged, blocked), or `CHANGED`.
    pub fn start(
        device: Option<String>,
        mut on_audio: impl FnMut(&[i16]) + Send + 'static,
        on_error: impl FnOnce(String) + Send + 'static,
    ) -> Result<Mic, String> {
        let stop = Arc::new(AtomicBool::new(false));
        let (ready_tx, ready_rx) = std::sync::mpsc::channel();
        let flag = stop.clone();
        let thread = std::thread::Builder::new()
            .name("freefall-mic".into())
            .spawn(move || {
                let _com = Com::init();
                let en = enumerator().ok();
                let used = en.as_ref().and_then(|e| to_use(e, device.as_deref()));
                let opened = open(used.as_deref().or(device.as_deref()));
                let (client, capture) = match opened {
                    Ok(c) => {
                        let _ = ready_tx.send(Ok(()));
                        c
                    }
                    Err(e) => {
                        let _ = ready_tx.send(Err(e));
                        return;
                    }
                };
                let mut looked = std::time::Instant::now();
                let changed = || {
                    if looked.elapsed() < LOOK_EVERY {
                        return false;
                    }
                    looked = std::time::Instant::now();
                    let now = en.as_ref().and_then(|e| to_use(e, device.as_deref()));
                    now.is_some() && now != used
                };
                if let Err(e) = record(&capture, &flag, changed, &mut on_audio) {
                    on_error(e);
                }
                // SAFETY: the client started in `open`.
                let _ = unsafe { client.Stop() };
            })
            .map_err(|e| format!("cannot start the microphone thread: {e}"))?;
        match ready_rx.recv_timeout(Duration::from_secs(5)) {
            Ok(Ok(())) => Ok(Mic {
                stop,
                thread: Some(thread),
            }),
            Ok(Err(e)) => {
                let _ = thread.join();
                Err(e)
            }
            Err(_) => {
                stop.store(true, Ordering::SeqCst);
                Err("the microphone did not open within 5 s".into())
            }
        }
    }
}

impl Drop for Mic {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::SeqCst);
        if let Some(t) = self.thread.take() {
            let _ = t.join();
        }
    }
}

/// What Windows plays (WASAPI loopback of the default loudspeakers or
/// headphones), as samples like the microphone's. The app takes its loudness
/// to tell a video from the user (`echo`) and keeps nothing of it. Nothing
/// arrives while nothing plays. Dropping it stops it.
pub struct Playing {
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

impl Playing {
    /// `on_audio` gets each chunk; None: other loudspeakers from now on.
    pub fn start(mut on_audio: impl FnMut(Option<&[i16]>) + Send + 'static) -> Result<Playing, String> {
        let stop = Arc::new(AtomicBool::new(false));
        let flag = stop.clone();
        let thread = std::thread::Builder::new()
            .name("freefall-playing".into())
            .spawn(move || {
                let _com = Com::init();
                let default = || {
                    let en = enumerator().ok()?;
                    // SAFETY: COM calls on this thread.
                    unsafe {
                        Some(take_pwstr(
                            en.GetDefaultAudioEndpoint(eRender, eConsole).ok()?.GetId().ok()?,
                        ))
                    }
                };
                while !flag.load(Ordering::SeqCst) {
                    on_audio(None);
                    let used = default();
                    if let Some(id) = used.as_deref()
                        && let Ok((client, capture)) = open_as(Some(id), true)
                    {
                        let mut looked = std::time::Instant::now();
                        let changed = || {
                            if looked.elapsed() < LOOK_EVERY {
                                return false;
                            }
                            looked = std::time::Instant::now();
                            default() != used
                        };
                        let _ = record(&capture, &flag, changed, &mut |s| on_audio(Some(s)));
                        // SAFETY: the client started in `open_as`.
                        let _ = unsafe { client.Stop() };
                    }
                    // Changed, unplugged or none there: look again in a while.
                    for _ in 0..20 {
                        if flag.load(Ordering::SeqCst) {
                            return;
                        }
                        std::thread::sleep(Duration::from_millis(50));
                    }
                }
            })
            .map_err(|e| format!("cannot start the thread that hears what plays: {e}"))?;
        Ok(Playing {
            stop,
            thread: Some(thread),
        })
    }
}

impl Drop for Playing {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::SeqCst);
        if let Some(t) = self.thread.take() {
            let _ = t.join();
        }
    }
}

fn open(device: Option<&str>) -> Result<(IAudioClient, IAudioCaptureClient), String> {
    open_as(device, false)
}

/// `playing`: `device` is one that plays, and what it plays is wanted.
fn open_as(device: Option<&str>, playing: bool) -> Result<(IAudioClient, IAudioCaptureClient), String> {
    let en = enumerator()?;
    let blocked = "Windows did not let Freefall use the microphone. Turn on Settings > Privacy & security > \
                   Microphone > Let desktop apps access your microphone";
    // SAFETY: COM calls on this (the capture) thread.
    unsafe {
        let dev = match device {
            Some(id) => en
                .GetDevice(&HSTRING::from(id))
                .map_err(|e| format!("that microphone is not available: {e}"))?,
            None => en
                .GetDefaultAudioEndpoint(eCapture, eConsole)
                .map_err(|_| "no microphone found".to_string())?,
        };
        let client: IAudioClient = dev
            .Activate(CLSCTX_ALL, None)
            .map_err(|e| format!("cannot open the microphone: {e}"))?;
        let format = WAVEFORMATEX {
            wFormatTag: WAVE_FORMAT_PCM as u16,
            nChannels: 1,
            nSamplesPerSec: RATE,
            nAvgBytesPerSec: RATE * 2,
            nBlockAlign: 2,
            wBitsPerSample: 16,
            cbSize: 0,
        };
        // 200 ms of buffer, in 100 ns units; Windows converts to our format.
        client
            .Initialize(
                AUDCLNT_SHAREMODE_SHARED,
                AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM
                    | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY
                    | if playing { AUDCLNT_STREAMFLAGS_LOOPBACK } else { 0 },
                2_000_000,
                0,
                &format,
                None,
            )
            .map_err(|e| {
                if e.code().0 as u32 == 0x8007_0005 {
                    blocked.to_string()
                } else {
                    format!("cannot open the microphone: {e}")
                }
            })?;
        let capture: IAudioCaptureClient = client
            .GetService()
            .map_err(|e| format!("cannot read the microphone: {e}"))?;
        client
            .Start()
            .map_err(|e| format!("cannot start the microphone: {e}"))?;
        Ok((client, capture))
    }
}

fn record(
    capture: &IAudioCaptureClient,
    stop: &AtomicBool,
    mut changed: impl FnMut() -> bool,
    on_audio: &mut dyn FnMut(&[i16]),
) -> Result<(), String> {
    let mut chunk: Vec<i16> = Vec::with_capacity(4096);
    while !stop.load(Ordering::SeqCst) {
        std::thread::sleep(Duration::from_millis(10));
        if changed() {
            return Err(CHANGED.into());
        }
        loop {
            // SAFETY: the capture client's packet loop; each GetBuffer is
            // released before the next.
            let size = unsafe { capture.GetNextPacketSize() }.map_err(|e| format!("the microphone stopped: {e}"))?;
            if size == 0 {
                break;
            }
            let mut data: *mut u8 = std::ptr::null_mut();
            let mut frames = 0u32;
            let mut flags = 0u32;
            unsafe { capture.GetBuffer(&mut data, &mut frames, &mut flags, None, None) }
                .map_err(|e| format!("the microphone stopped: {e}"))?;
            chunk.clear();
            if flags & AUDCLNT_BUFFERFLAGS_SILENT.0 as u32 != 0 || data.is_null() {
                chunk.resize(frames as usize, 0);
            } else {
                // SAFETY: `frames` mono 16-bit samples at `data`, valid until ReleaseBuffer.
                let samples = unsafe { std::slice::from_raw_parts(data as *const i16, frames as usize) };
                chunk.extend_from_slice(samples);
            }
            unsafe { capture.ReleaseBuffer(frames) }.map_err(|e| format!("the microphone stopped: {e}"))?;
            on_audio(&chunk);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_silent_microphone_says_why_when_windows_knows() {
        let muted = Level {
            muted: true,
            volume: 0.8,
        };
        assert!(silent_reason("Jack Mic", Some(muted)).contains("muted"));
        let zero = Level {
            muted: false,
            volume: 0.0,
        };
        assert!(silent_reason("Jack Mic", Some(zero)).contains("volume 0"));
        let on = Level {
            muted: false,
            volume: 0.8,
        };
        assert!(silent_reason("Jack Mic", Some(on)).contains("plugged in"));
        assert!(silent_reason("Jack Mic", None).contains("plugged in"));
    }
}
