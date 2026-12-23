//! Timers and reminders (`say.later`): the brain names the moment and the
//! words, and the app rings by itself, since no connection stays open
//! between two requests.

use std::collections::HashMap;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, SystemTime};

/// Two notes, a breath and two notes again, before the words.
pub const CHIMES: usize = 3;
const LOOK_EVERY: Duration = Duration::from_millis(250);

/// The ones that are still to ring, each with the flag that calls it off.
#[derive(Default)]
pub struct Later {
    set: HashMap<String, Arc<AtomicBool>>,
}

impl Later {
    /// The flag of the one that is set now; one with the same id is over.
    pub fn set(&mut self, id: &str) -> Arc<AtomicBool> {
        self.forget(id);
        self.set.retain(|_, off| Arc::strong_count(off) > 1); // those that rang
        let off = Arc::new(AtomicBool::new(false));
        self.set.insert(id.to_string(), off.clone());
        off
    }

    pub fn forget(&mut self, id: &str) {
        if let Some(off) = self.set.remove(id) {
            off.store(true, Ordering::SeqCst);
        }
    }

    pub fn len(&self) -> usize {
        self.set.len()
    }

    pub fn is_empty(&self) -> bool {
        self.set.is_empty()
    }
}

/// Wait until `due`; false when it was called off. By the clock on the wall:
/// a computer that slept rings as soon as it wakes.
pub fn wait_until(due: SystemTime, off: &AtomicBool) -> bool {
    loop {
        if off.load(Ordering::SeqCst) {
            return false;
        }
        match due.duration_since(SystemTime::now()) {
            Ok(left) if !left.is_zero() => std::thread::sleep(left.min(LOOK_EVERY)),
            _ => return true,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rings_when_it_is_time() {
        let mut later = Later::default();
        let off = later.set("a");
        let from = std::time::Instant::now();
        assert!(wait_until(SystemTime::now() + Duration::from_millis(40), &off));
        assert!(from.elapsed() >= Duration::from_millis(35));
    }

    #[test]
    fn one_that_is_called_off_never_rings() {
        let mut later = Later::default();
        let off = later.set("a");
        later.forget("a");
        assert!(!wait_until(SystemTime::now() + Duration::from_secs(60), &off));
        assert!(later.is_empty());
    }

    #[test]
    fn the_same_one_again_replaces_it() {
        let mut later = Later::default();
        let (first, second) = (later.set("a"), later.set("a"));
        assert!(!wait_until(SystemTime::now() + Duration::from_secs(60), &first));
        assert!(wait_until(SystemTime::now(), &second));
        assert_eq!(later.len(), 1);
        drop((first, second));
        let _other = later.set("b");
        assert_eq!(later.len(), 1); // the one that rang is not kept
    }
}
