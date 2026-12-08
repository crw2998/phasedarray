//! One seekable file is shared by the SD writer and uploader. The lock is
//! held only for card I/O, never for a network write. Committed audio can
//! grow on disk independently of the finite capture buffer pool.
use std::fs::File;
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::sync::{Condvar, Mutex};

struct State {
    file: Option<File>,
    committed: u32,
    finished: bool,
}

pub struct Spool {
    state: Mutex<State>,
    ready: Condvar,
    expected: u32,
}

impl Spool {
    pub fn new(file: File, expected: u32) -> Self {
        Self {
            state: Mutex::new(State {
                file: Some(file),
                committed: 0,
                finished: false,
            }),
            ready: Condvar::new(),
            expected,
        }
    }

    pub fn append(&self, bytes: &[u8]) -> io::Result<()> {
        let mut state = self
            .state
            .lock()
            .map_err(|_| io::Error::other("spool lock poisoned"))?;
        let end = u64::from(state.committed) + bytes.len() as u64;
        if state.finished || end > u64::from(self.expected) {
            return Err(io::Error::other(
                "spool write after completion or beyond expected length",
            ));
        }
        let offset = u64::from(state.committed) + 44;
        let file = state
            .file
            .as_mut()
            .ok_or_else(|| io::Error::other("spool closed"))?;
        file.seek(SeekFrom::Start(offset))?;
        file.write_all(bytes)?;
        state.committed = end as u32;
        self.ready.notify_all();
        Ok(())
    }

    /// Return a full block while recording, or the final short block at EOF.
    /// Waiting releases the file lock so the writer can make progress.
    pub fn read_at(&self, offset: u32, output: &mut [u8]) -> io::Result<usize> {
        if output.is_empty() {
            return Ok(0);
        }
        let mut state = self
            .state
            .lock()
            .map_err(|_| io::Error::other("spool lock poisoned"))?;
        loop {
            if offset > state.committed {
                return Err(io::Error::other("read beyond committed audio"));
            }
            let available = (state.committed - offset) as usize;
            if available >= output.len() || state.finished {
                let length = available.min(output.len());
                if length == 0 {
                    return Ok(0);
                }
                let file = state
                    .file
                    .as_mut()
                    .ok_or_else(|| io::Error::other("spool closed"))?;
                file.seek(SeekFrom::Start(44 + u64::from(offset)))?;
                file.read_exact(&mut output[..length])?;
                return Ok(length);
            }
            state = self
                .ready
                .wait(state)
                .map_err(|_| io::Error::other("spool lock poisoned"))?;
        }
    }

    /// Always wake readers, including when final synchronization fails.
    pub fn finish(&self) -> io::Result<()> {
        let mut state = self
            .state
            .lock()
            .map_err(|_| io::Error::other("spool lock poisoned"))?;
        let result = match state.file.as_mut() {
            Some(file) => file.sync_all(),
            None => Err(io::Error::other("spool closed")),
        };
        state.finished = true;
        self.ready.notify_all();
        result
    }

    /// Called only after writer and reader have joined. The platform caller
    /// explicitly closes the returned VFS descriptor and checks the result.
    pub fn into_file(self) -> io::Result<File> {
        let mut state = self
            .state
            .into_inner()
            .map_err(|_| io::Error::other("spool lock poisoned"))?;
        if !state.finished {
            return Err(io::Error::other("spool is still active"));
        }
        state
            .file
            .take()
            .ok_or_else(|| io::Error::other("spool already closed"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::wire::wav_header;
    use std::fs::OpenOptions;
    use std::sync::{
        atomic::{AtomicUsize, Ordering},
        Arc,
    };

    static NEXT: AtomicUsize = AtomicUsize::new(0);

    fn fixture(size: u32) -> (Spool, std::path::PathBuf) {
        let path = std::env::temp_dir().join(format!(
            "array-rust-spool-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        let mut file = OpenOptions::new()
            .read(true)
            .write(true)
            .create_new(true)
            .open(&path)
            .unwrap();
        file.write_all(&wav_header(size)).unwrap();
        (Spool::new(file, size), path)
    }

    #[test]
    fn concurrent_reader_gets_exact_audio_as_writer_extends_same_file() {
        const SIZE: u32 = 16384 * 64 + 160;
        let (spool, path) = fixture(SIZE);
        let spool = Arc::new(spool);
        let reader_spool = spool.clone();
        let reader = std::thread::spawn(move || {
            let mut received = Vec::new();
            let mut scratch = vec![0; 16384];
            loop {
                let got = reader_spool
                    .read_at(received.len() as u32, &mut scratch)
                    .unwrap();
                if got == 0 {
                    break;
                }
                received.extend_from_slice(&scratch[..got]);
                std::thread::yield_now();
            }
            received
        });
        let input: Vec<u8> = (0..SIZE).map(|i| (i.wrapping_mul(17) >> 7) as u8).collect();
        for chunk in input.chunks(4096) {
            spool.append(chunk).unwrap();
        }
        spool.finish().unwrap();
        assert_eq!(reader.join().unwrap(), input);
        let mut file = Arc::try_unwrap(spool).ok().unwrap().into_file().unwrap();
        file.seek(SeekFrom::Start(0)).unwrap();
        let mut actual = Vec::new();
        file.read_to_end(&mut actual).unwrap();
        assert_eq!(&actual[..44], &wav_header(SIZE));
        assert_eq!(&actual[44..], input);
        drop(file);
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn stalled_upload_does_not_stop_the_card_writer() {
        const SIZE: u32 = 16384 * 40;
        let (spool, path) = fixture(SIZE);
        let spool = Arc::new(spool);
        let (first_read, first_received) = std::sync::mpsc::sync_channel(1);
        let (resume, paused) = std::sync::mpsc::sync_channel(1);
        let reader_spool = spool.clone();
        let reader = std::thread::spawn(move || {
            let mut output = vec![0; 16384];
            let first = reader_spool.read_at(0, &mut output).unwrap();
            let mut crc = crc32fast::Hasher::new();
            crc.update(&output[..first]);
            first_read.send(()).unwrap();
            paused.recv().unwrap();
            let mut total = first;
            loop {
                let got = reader_spool.read_at(total as u32, &mut output).unwrap();
                if got == 0 {
                    break;
                }
                crc.update(&output[..got]);
                total += got;
            }
            (total, crc.finalize())
        });
        let block = vec![37; 16384];
        spool.append(&block).unwrap();
        first_received.recv().unwrap();
        // The uploader is explicitly paused until the entire recording has
        // reached the card. Network progress cannot be required by append().
        for _ in 1..40 {
            spool.append(&block).unwrap();
        }
        spool.finish().unwrap();
        resume.send(()).unwrap();
        let (bytes, crc) = reader.join().unwrap();
        assert_eq!(bytes, SIZE as usize);
        assert_eq!(crc, crc32fast::hash(&vec![37; SIZE as usize]));
        drop(Arc::try_unwrap(spool).ok().unwrap().into_file().unwrap());
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn partial_capture_wakes_reader_and_rejects_late_writes() {
        let (spool, path) = fixture(1024);
        spool.append(b"partial").unwrap();
        spool.finish().unwrap();
        let mut scratch = [0; 1024];
        assert_eq!(spool.read_at(0, &mut scratch).unwrap(), 7);
        assert_eq!(&scratch[..7], b"partial");
        assert_eq!(spool.read_at(7, &mut scratch).unwrap(), 0);
        assert!(spool.append(b"late").is_err());
        assert!(spool.read_at(8, &mut scratch).is_err());
        drop(spool.into_file().unwrap());
        std::fs::remove_file(path).unwrap();
    }
}
