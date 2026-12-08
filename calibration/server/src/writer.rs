//! All session file I/O happens on one background thread, in order, so a
//! slow network filesystem (the app's data dir is a FUSE mount) never blocks
//! the state lock, the async workers, device ingest or the WebSockets.

use std::collections::HashMap;
use std::io::Write;
use std::path::PathBuf;
use std::sync::mpsc::{channel, Sender};

enum Op {
    Append(PathBuf, Vec<u8>),
    Replace(PathBuf, Vec<u8>),
    Close(PathBuf),
}

#[derive(Clone)]
pub struct Writer {
    tx: Sender<Op>,
}

impl Writer {
    pub fn spawn() -> Self {
        let (tx, rx) = channel::<Op>();
        std::thread::Builder::new()
            .name("pacal-writer".into())
            .spawn(move || {
                let mut open: HashMap<PathBuf, std::io::BufWriter<std::fs::File>> = HashMap::new();
                let mut last_flush = std::time::Instant::now();
                loop {
                    let op = match rx.recv_timeout(std::time::Duration::from_secs(1)) {
                        Ok(op) => Some(op),
                        Err(std::sync::mpsc::RecvTimeoutError::Timeout) => None,
                        Err(_) => break,
                    };
                    match op {
                        Some(Op::Append(p, b)) => {
                            if !open.contains_key(&p) {
                                match std::fs::OpenOptions::new().create(true).append(true).open(&p) {
                                    Ok(f) => {
                                        open.insert(p.clone(), std::io::BufWriter::with_capacity(1 << 20, f));
                                    }
                                    Err(e) => {
                                        eprintln!("writer: open {}: {e}", p.display());
                                        continue;
                                    }
                                }
                            }
                            if let Err(e) = open.get_mut(&p).unwrap().write_all(&b) {
                                eprintln!("writer: append {}: {e}", p.display());
                            }
                        }
                        Some(Op::Replace(p, b)) => {
                            if let Some(mut f) = open.remove(&p) {
                                let _ = f.flush();
                            }
                            let tmp = p.with_extension("tmp");
                            if let Err(e) = std::fs::write(&tmp, &b).and_then(|_| std::fs::rename(&tmp, &p)) {
                                eprintln!("writer: write {}: {e}", p.display());
                            }
                        }
                        Some(Op::Close(p)) => {
                            if let Some(mut f) = open.remove(&p) {
                                let _ = f.flush();
                            }
                        }
                        None => {}
                    }
                    if last_flush.elapsed().as_secs_f64() > 2.0 {
                        for f in open.values_mut() {
                            let _ = f.flush();
                        }
                        last_flush = std::time::Instant::now();
                    }
                }
            })
            .expect("writer thread");
        Self { tx }
    }
    pub fn append(&self, p: PathBuf, b: Vec<u8>) {
        let _ = self.tx.send(Op::Append(p, b));
    }
    pub fn replace(&self, p: PathBuf, b: Vec<u8>) {
        let _ = self.tx.send(Op::Replace(p, b));
    }
    pub fn close(&self, p: PathBuf) {
        let _ = self.tx.send(Op::Close(p));
    }
}
