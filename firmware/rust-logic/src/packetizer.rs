//! 48 kHz interleaved DMA frames -> (optional halfband /2) -> packets of
//! [`PACKET_MS`] with the pacal-proto header.
//!
//! Timing metadata per packet: `first_frame` (monotonic within the capture
//! epoch, at the output rate), `timer_us` (esp_timer when the DMA read that
//! completed the packet returned) and `unix_us` (SNTP wall clock at the same
//! instant, flagged SYNCED when valid). Gaps (ring full) are marked by
//! `FLAG_GAP_BEFORE` on the next stored packet and the cumulative
//! `dropped_frames`; a capture restart after a DMA overflow starts a new
//! epoch with `FLAG_EPOCH_START`.
//!
//! **Pipelined encoding.** When a packet's frames are complete they move to a
//! second buffer and are Rice-coded one channel per step: `feed` decimates
//! its input and then does one step, and `step` does one when the caller is
//! otherwise idle. A packet takes `CHANNELS + 1` steps (eight channels, then
//! CRC, header and `emit`), so no single call does a whole packet's work (on
//! the E7 that was a 73 ms spike every 100 ms). A completed packet is emitted
//! at the latest when the next one completes (or on `flush`). The bytes are
//! identical to `pacal_proto::packet::build` of the same frames. Only `emit`
//! timing moves: up to `CHANNELS + 1` calls after the frames are complete.

use crate::fastenc::FastEncoder;
use pacal_proto::codec::Encoder;
use pacal_proto::crc32::crc32;
use pacal_proto::halfband::Decimator;
use pacal_proto::packet::{PacketHeader, CODEC_RAW, CODEC_RICE, FLAG_CLIPPED, FLAG_EPOCH_START, FLAG_GAP_BEFORE, FLAG_SYNCED, HEADER_LEN};
use pacal_proto::{CAPTURE_RATE_HZ, CHANNELS};

/// Packet length of `new` (the firmware's default is 20 ms since 0.3.0,
/// set with `set pktms 20|50|100`).
pub const PACKET_MS: u32 = 100;
/// Rice-coding work per step, in samples: one 2400-frame channel (100 ms at
/// 24 kHz). Shorter packets encode several channels per step (20 ms: 5 + 3
/// channels, then CRC/emit), so a packet is done in 3 steps, inside the 7.5
/// DMA blocks before the next one completes.
const STEP_SAMPLES: usize = 2400;
/// Input frames decimated per chunk (one DMA read).
const CHUNK_FRAMES: usize = 128;

/// Where the time of one packet went (microseconds, from the clock given to
/// [`Packetizer::set_clock`]; zero without one).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct PacketTiming {
    /// Halfband over the input that filled the packet (100 ms of audio).
    pub decim_us: u32,
    /// Rice coding, all eight channel steps together.
    pub encode_us: u32,
    /// Longest single encoding step (`channels_per_step` channels).
    pub encode_step_max_us: u32,
    /// Padding, raw fallback check, CRC and header.
    pub finish_us: u32,
    /// The `emit` call (the firmware's ring copy).
    pub ring_us: u32,
}

/// Per-channel working space: owned, or supplied by the caller (the
/// firmware passes internal RAM).
enum Scratch {
    Owned(Vec<i32>),
    Borrowed(&'static mut [i32]),
}

impl Scratch {
    fn get(&mut self) -> &mut [i32] {
        match self {
            Scratch::Owned(v) => v,
            Scratch::Borrowed(s) => s,
        }
    }
}

/// The Rice coder: the device's fast one (default) or pacal-proto's
/// reference; both produce the same bytes.
enum Enc {
    Fast(FastEncoder),
    Ref(Encoder),
}

impl Enc {
    fn channel(&mut self, x: &mut [i32], out: &mut Vec<u8>) {
        match self {
            Enc::Fast(e) => e.channel(x, out),
            Enc::Ref(e) => e.channel(x, out),
        }
    }
    fn finish(self, out: &mut Vec<u8>) {
        match self {
            Enc::Fast(e) => e.finish(out),
            Enc::Ref(e) => e.finish(out),
        }
    }
}

impl Default for Enc {
    fn default() -> Self {
        Enc::Fast(FastEncoder::new())
    }
}

/// Interleaved 8-channel frames shared with a split helper (another
/// thread). Valid and unchanged until the helper's `finish` returns.
#[derive(Clone, Copy, Debug)]
pub struct SharedFrames {
    ptr: *const i16,
    frames: usize,
}
unsafe impl Send for SharedFrames {}
unsafe impl Sync for SharedFrames {}

impl SharedFrames {
    pub fn frames(&self) -> usize {
        self.frames
    }
    /// # Safety: only between the packetizer's `start` and `finish` calls.
    pub unsafe fn as_slice(&self) -> &[i16] {
        std::slice::from_raw_parts(self.ptr, self.frames * CHANNELS)
    }
}

/// Encodes the last channels of each packet on another thread (the
/// firmware's core-0 helper), so a packet's Rice coding is split between
/// two cores. The spliced bytes are identical to one-core encoding.
pub trait SplitEncoder: Sync {
    /// Start encoding channels `first..CHANNELS` of `frames`.
    fn start(&self, frames: SharedFrames, first: usize);
    /// Wait for it: fills `bytes`; returns (clipped, pending bits).
    fn finish(&self, bytes: &mut Vec<u8>) -> (bool, (u32, u32));
}

/// The helper's work: channels `first..CHANNELS` of `frames` with a fresh
/// fast encoder, using `scratch` (>= frames). Returns (clipped, pending).
pub fn encode_channels(frames: &[i16], first: usize, scratch: &mut [i32], out: &mut Vec<u8>) -> (bool, (u32, u32)) {
    let n = frames.len() / CHANNELS;
    let x = &mut scratch[..n];
    let mut enc = FastEncoder::new();
    let mut clipped = false;
    for c in first..CHANNELS {
        for (v, frame) in x.iter_mut().zip(frames.chunks_exact(CHANNELS)) {
            let s = frame[c];
            clipped |= s == i16::MAX || s == i16::MIN;
            *v = s as i32;
        }
        enc.channel(x, out);
    }
    (clipped, enc.pending())
}

/// Channels the packetizer encodes itself when a split helper is set.
pub const SPLIT_LOCAL_CHANNELS: usize = 4;

struct Job {
    header: PacketHeader,
    /// Channels encoded here (0..local_end); the rest by the split helper.
    local_end: usize,
    split: Option<&'static dyn SplitEncoder>,
    /// Epoch generation at completion (a later epoch must not see this
    /// packet's ring result in its flags).
    generation: u32,
    next_channel: usize,
    enc: Enc,
    clipped: bool,
    timing: PacketTiming,
}

pub struct Packetizer {
    decim: Option<Decimator>,
    /// Interleaved samples of the packet being filled.
    fill: Vec<i16>,
    /// Interleaved samples of the packet being encoded (`job`).
    ready: Vec<i16>,
    /// The packet being built (header placeholder + payload), reused.
    out: Vec<u8>,
    scratch: Scratch,
    job: Option<Job>,
    generation: u32,
    pub rate: u32,
    pub boot_id: u32,
    pub epoch: u32,
    next_frame: u64,
    flags_next: u8,
    pub dropped_frames: u32,
    pub dma_overflows: u32,
    frames_per_packet: usize,
    clock: Option<fn() -> u64>,
    decim_acc_us: u64,
    /// Use pacal-proto's reference encoder (A/B timing on the device).
    pub reference_encoder: bool,
    /// Split each packet's coding with another thread (fast encoder only).
    pub split: Option<&'static dyn SplitEncoder>,
    split_buf: Vec<u8>,
    /// Timing of the latest emitted packet; `packets_emitted` counts them.
    pub timing: PacketTiming,
    pub packets_emitted: u32,
}

/// Stamps taken right after the DMA read that delivered the latest frames.
#[derive(Clone, Copy, Debug, Default)]
pub struct Stamp {
    pub timer_us: u64,
    pub unix_us: Option<i64>,
}

impl Packetizer {
    /// `decim`: 2 for 24 kHz output, 1 for 48 kHz.
    /// 100 ms packets ([`PACKET_MS`]).
    pub fn new(boot_id: u32, decim: u8) -> Self {
        Self::new_ms(boot_id, decim, PACKET_MS)
    }

    /// `pkt_ms`: packet length (20, 50 or 100 ms).
    pub fn new_ms(boot_id: u32, decim: u8, pkt_ms: u32) -> Self {
        let fpp = Self::fpp(decim, pkt_ms);
        Self::build(boot_id, decim, pkt_ms, Scratch::Owned(vec![0; fpp]))
    }

    /// As [`new_ms`](Self::new_ms), with caller-supplied per-channel working
    /// space of at least [`frames_per_packet_for`](Self::frames_per_packet_for) elements.
    pub fn with_scratch(boot_id: u32, decim: u8, pkt_ms: u32, scratch: &'static mut [i32]) -> Self {
        assert!(scratch.len() >= Self::fpp(decim, pkt_ms), "scratch too small");
        Self::build(boot_id, decim, pkt_ms, Scratch::Borrowed(scratch))
    }

    /// Frames per packet at the output rate.
    pub fn frames_per_packet_for(decim: u8, pkt_ms: u32) -> usize {
        Self::fpp(decim, pkt_ms)
    }

    fn fpp(decim: u8, pkt_ms: u32) -> usize {
        (CAPTURE_RATE_HZ / decim.max(1) as u32 * pkt_ms.clamp(5, 1000) / 1000) as usize
    }

    /// Channels Rice-coded per step (see [`STEP_SAMPLES`]).
    pub fn channels_per_step(&self) -> usize {
        STEP_SAMPLES.div_ceil(self.frames_per_packet).clamp(1, CHANNELS)
    }

    /// Steps from a packet's completion to its `emit`.
    pub fn steps_per_packet(&self) -> usize {
        CHANNELS.div_ceil(self.channels_per_step()) + 1
    }

    fn build(boot_id: u32, decim: u8, pkt_ms: u32, scratch: Scratch) -> Self {
        let rate = CAPTURE_RATE_HZ / decim.max(1) as u32;
        let fpp = Self::fpp(decim, pkt_ms);
        let cap = (fpp + CHUNK_FRAMES) * CHANNELS;
        Self {
            decim: if decim == 2 { Some(Decimator::new()) } else { None },
            fill: Vec::with_capacity(cap),
            ready: Vec::with_capacity(cap),
            out: Vec::with_capacity(HEADER_LEN + fpp * CHANNELS * 2),
            scratch,
            job: None,
            generation: 0,
            rate,
            boot_id,
            epoch: 0,
            next_frame: 0,
            flags_next: FLAG_EPOCH_START,
            dropped_frames: 0,
            dma_overflows: 0,
            frames_per_packet: fpp,
            clock: None,
            decim_acc_us: 0,
            reference_encoder: false,
            split: None,
            split_buf: Vec::with_capacity(fpp * CHANNELS + 64),
            timing: PacketTiming::default(),
            packets_emitted: 0,
        }
    }

    pub fn frames_per_packet(&self) -> usize {
        self.frames_per_packet
    }

    /// Microsecond clock for [`PacketTiming`].
    pub fn set_clock(&mut self, clock: fn() -> u64) {
        self.clock = Some(clock);
    }

    fn now(&self) -> u64 {
        self.clock.map_or(0, |c| c())
    }

    /// Start a new capture epoch (after (re)starting the PDM driver); the
    /// epoch number advances if the previous one produced packets or ended
    /// in an overflow.
    pub fn new_epoch(&mut self, after_overflow: bool) {
        if self.next_frame > 0 || after_overflow {
            self.epoch += 1;
        }
        if after_overflow {
            self.dma_overflows += 1;
        }
        self.reset();
    }

    /// Start capture epoch `epoch` (numbered by the caller).
    pub fn start_epoch(&mut self, epoch: u32, after_overflow: bool) {
        self.epoch = epoch;
        if after_overflow {
            self.dma_overflows += 1;
        }
        self.reset();
    }

    fn reset(&mut self) {
        // A packet still being encoded keeps its own header and frames.
        self.generation = self.generation.wrapping_add(1);
        self.next_frame = 0;
        self.fill.clear();
        self.dropped_frames = 0;
        self.flags_next = FLAG_EPOCH_START;
        self.decim_acc_us = 0;
        if let Some(d) = self.decim.as_mut() {
            *d = Decimator::new();
        }
    }

    /// Feed 48 kHz frames, then do one encoding step. `emit` is called with
    /// each finished packet's bytes and must return false if it could not
    /// store it (ring full).
    pub fn feed(&mut self, frames48: &[i16], stamp: Stamp, mut emit: impl FnMut(&[u8]) -> bool) {
        let n = self.frames_per_packet * CHANNELS;
        let mut stage = [0i16; (CHUNK_FRAMES / 2 + 1) * CHANNELS];
        for chunk in frames48.chunks(CHUNK_FRAMES * CHANNELS) {
            let t0 = self.now();
            match self.decim.as_mut() {
                Some(d) => {
                    let k = d.process_into(chunk, &mut stage);
                    self.fill.extend_from_slice(&stage[..k * CHANNELS]);
                }
                None => self.fill.extend_from_slice(chunk),
            }
            self.decim_acc_us += self.now() - t0;
            if self.fill.len() >= n {
                self.complete(stamp, &mut emit);
            }
        }
        self.step(&mut emit);
    }

    /// Encoding work is pending (call [`step`](Self::step) when idle).
    pub fn busy(&self) -> bool {
        self.job.is_some()
    }

    /// One unit of pending work: `channels_per_step` channels, or CRC +
    /// header + `emit`. Returns whether work remains.
    pub fn step(&mut self, mut emit: impl FnMut(&[u8]) -> bool) -> bool {
        let Some(job) = self.job.as_ref() else { return false };
        if job.next_channel < job.local_end {
            let t0 = self.now();
            for _ in 0..self.channels_per_step() {
                if self.job.as_ref().is_some_and(|j| j.next_channel < j.local_end) {
                    self.encode_next();
                }
            }
            let dt = (self.now() - t0).min(u32::MAX as u64) as u32;
            if let Some(job) = self.job.as_mut() {
                job.timing.encode_step_max_us = job.timing.encode_step_max_us.max(dt);
            }
            true
        } else {
            self.finish(&mut emit);
            false
        }
    }

    /// Finish and emit the packet being encoded, if any.
    pub fn flush(&mut self, mut emit: impl FnMut(&[u8]) -> bool) {
        if self.job.is_some() {
            self.finish(&mut emit);
        }
    }

    /// The packet in `fill` is complete: emit the previous one (so flags
    /// and order are as if each were emitted at completion), then start
    /// encoding this one.
    fn complete(&mut self, stamp: Stamp, emit: &mut impl FnMut(&[u8]) -> bool) {
        if self.job.is_some() {
            self.finish(emit);
        }
        let n = self.frames_per_packet * CHANNELS;
        std::mem::swap(&mut self.fill, &mut self.ready);
        self.fill.clear();
        self.fill.extend_from_slice(&self.ready[n..]);
        self.ready.truncate(n);
        let mut flags = self.flags_next;
        if stamp.unix_us.is_some() {
            flags |= FLAG_SYNCED;
        }
        let header = PacketHeader {
            flags,
            sample_rate: self.rate,
            boot_id: self.boot_id,
            epoch: self.epoch,
            first_frame: self.next_frame,
            timer_us: stamp.timer_us,
            unix_us: stamp.unix_us.unwrap_or(0),
            dropped_frames: self.dropped_frames,
            dma_overflows: self.dma_overflows,
            ..Default::default()
        };
        self.next_frame += self.frames_per_packet as u64;
        self.out.clear();
        self.out.resize(HEADER_LEN, 0);
        let timing = PacketTiming { decim_us: self.decim_acc_us.min(u32::MAX as u64) as u32, ..Default::default() };
        self.decim_acc_us = 0;
        let helper = if self.reference_encoder { None } else { self.split };
        let local_end = if let Some(h) = helper {
            h.start(SharedFrames { ptr: self.ready.as_ptr(), frames: self.frames_per_packet }, SPLIT_LOCAL_CHANNELS);
            SPLIT_LOCAL_CHANNELS
        } else {
            CHANNELS
        };
        let enc = if self.reference_encoder { Enc::Ref(Encoder::new()) } else { Enc::default() };
        self.job = Some(Job { header, local_end, split: helper, generation: self.generation, next_channel: 0, enc, clipped: false, timing });
    }

    fn encode_next(&mut self) {
        let t0 = self.now();
        let fpp = self.frames_per_packet;
        let Self { job, ready, scratch, out, .. } = self;
        let job = job.as_mut().expect("job");
        let c = job.next_channel;
        let x = &mut scratch.get()[..fpp];
        let mut clipped = false;
        for (v, frame) in x.iter_mut().zip(ready.chunks_exact(CHANNELS)) {
            let s = frame[c];
            clipped |= s == i16::MAX || s == i16::MIN;
            *v = s as i32;
        }
        job.clipped |= clipped;
        job.enc.channel(x, out);
        job.next_channel += 1;
        let dt = (self.now() - t0).min(u32::MAX as u64) as u32;
        let job = self.job.as_mut().expect("job");
        job.timing.encode_us = job.timing.encode_us.saturating_add(dt);
    }

    fn finish(&mut self, emit: &mut impl FnMut(&[u8]) -> bool) {
        while self.job.as_ref().is_some_and(|j| j.next_channel < j.local_end) {
            self.encode_next();
        }
        let t0 = self.now();
        let mut job = self.job.take().expect("job");
        if let Some(h) = job.split {
            let (clipped, pending) = h.finish(&mut self.split_buf);
            job.clipped |= clipped;
            if let Enc::Fast(e) = &mut job.enc {
                e.append(&self.split_buf, pending, &mut self.out);
            }
            self.split_buf.clear();
        }
        std::mem::take(&mut job.enc).finish(&mut self.out);
        let mut h = job.header;
        h.channels = CHANNELS as u8;
        h.frames = self.frames_per_packet as u32;
        if job.clipped {
            h.flags |= FLAG_CLIPPED;
        }
        // Raw if the code is not smaller (as packet::build).
        if self.out.len() - HEADER_LEN >= self.ready.len() * 2 {
            self.out.truncate(HEADER_LEN);
            for s in &self.ready {
                self.out.extend_from_slice(&s.to_le_bytes());
            }
            h.codec = CODEC_RAW;
        } else {
            h.codec = CODEC_RICE;
        }
        h.payload_len = (self.out.len() - HEADER_LEN) as u32;
        h.payload_crc = crc32(&self.out[HEADER_LEN..]);
        let mut hb = Vec::with_capacity(HEADER_LEN);
        h.write(&mut hb);
        self.out[..HEADER_LEN].copy_from_slice(&hb);
        let t1 = self.now();
        job.timing.finish_us = (t1 - t0).min(u32::MAX as u64) as u32;
        let ok = emit(&self.out);
        job.timing.ring_us = (self.now() - t1).min(u32::MAX as u64) as u32;
        if job.generation == self.generation {
            if ok {
                self.flags_next = 0;
            } else {
                self.dropped_frames = self.dropped_frames.saturating_add(self.frames_per_packet as u32);
                self.flags_next |= FLAG_GAP_BEFORE;
            }
        }
        self.timing = job.timing;
        self.packets_emitted = self.packets_emitted.wrapping_add(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn frames(n: usize, t0: usize) -> Vec<i16> {
        let mut v = Vec::with_capacity(n * CHANNELS);
        for f in 0..n {
            for c in 0..CHANNELS {
                v.push((((f + t0) as f64 * 0.05 + c as f64).sin() * 1000.0) as i16);
            }
        }
        v
    }

    #[test]
    fn packets_have_counters_stamps_and_gaps() {
        let mut p = Packetizer::new(0xabcd, 2);
        assert_eq!(p.rate, 24_000);
        assert_eq!(p.frames_per_packet(), 2400);
        let mut out: Vec<Vec<u8>> = Vec::new();
        let mut accept = true;
        for k in 0..200usize {
            // 128-frame DMA reads, as native_pdm_read returns them.
            let st = Stamp { timer_us: 1000 + k as u64, unix_us: if k > 40 { Some(1_700_000_000_000_000 + k as i64) } else { None } };
            // Packet 1 (frames 2400..4800) completes at read 74 and is
            // emitted CHANNELS + 1 feeds later: refuse it.
            if k == 60 {
                accept = false;
            }
            if k == 90 {
                accept = true;
            }
            p.feed(&frames(128, k * 128), st, |b| {
                if accept {
                    out.push(b.to_vec());
                }
                accept
            });
        }
        let pk: Vec<_> = out.iter().map(|b| pacal_proto::packet::parse(b).unwrap().0).collect();
        assert!(pk[0].header.flags & FLAG_EPOCH_START != 0);
        assert!(pk[0].header.flags & FLAG_SYNCED == 0);
        assert_eq!(pk[0].header.first_frame, 0);
        assert_eq!(pk[1].header.first_frame, 4800); // 2400 was refused
        // A packet was refused while the ring was "full": the next one has a gap.
        let gap = pk.iter().find(|p| p.header.flags & FLAG_GAP_BEFORE != 0).expect("gap flagged");
        assert!(gap.header.dropped_frames >= 2400);
        assert!(gap.header.flags & FLAG_SYNCED != 0);
        for w in pk.windows(2) {
            assert!(w[1].header.first_frame >= w[0].header.first_frame + 2400);
        }
        p.new_epoch(true);
        p.feed(&frames(6000, 0), Stamp::default(), |b| {
            out.push(b.to_vec());
            true
        });
        p.flush(|b| {
            out.push(b.to_vec());
            true
        });
        let last = pacal_proto::packet::parse(out.last().unwrap()).unwrap().0;
        assert_eq!(last.header.epoch, 1);
        assert_eq!(last.header.dma_overflows, 1);
    }

    #[test]
    fn full_rate_mode() {
        let mut p = Packetizer::new(1, 1);
        let mut n = 0;
        let mut check = |b: &[u8]| {
            let pk = pacal_proto::packet::parse(b).unwrap().0;
            assert_eq!(pk.header.sample_rate, 48_000);
            assert_eq!(pk.header.frames, 4800);
            n += 1;
            true
        };
        p.feed(&frames(4800, 0), Stamp::default(), &mut check);
        assert!(p.busy());
        p.flush(&mut check);
        assert_eq!(n, 1);
    }

    /// A helper thread encoding channels 4..8: same bytes as one thread.
    #[test]
    fn split_helper_gives_identical_packets() {
        use std::sync::{Condvar, Mutex};
        struct Helper {
            st: Mutex<(Option<(SharedFrames, usize)>, Option<(Vec<u8>, bool, (u32, u32))>)>,
            cv: Condvar,
        }
        impl SplitEncoder for Helper {
            fn start(&self, frames: SharedFrames, first: usize) {
                self.st.lock().unwrap().0 = Some((frames, first));
                self.cv.notify_all();
            }
            fn finish(&self, bytes: &mut Vec<u8>) -> (bool, (u32, u32)) {
                let mut g = self.st.lock().unwrap();
                loop {
                    if let Some((b, c, p)) = g.1.take() {
                        bytes.extend_from_slice(&b);
                        return (c, p);
                    }
                    g = self.cv.wait(g).unwrap();
                }
            }
        }
        let helper: &'static Helper = Box::leak(Box::new(Helper { st: Mutex::new((None, None)), cv: Condvar::new() }));
        std::thread::spawn(move || {
            let mut scratch = vec![0i32; 4800];
            loop {
                let job = {
                    let mut g = helper.st.lock().unwrap();
                    loop {
                        if let Some(j) = g.0.take() {
                            break j;
                        }
                        g = helper.cv.wait(g).unwrap();
                    }
                };
                let mut out = Vec::new();
                let (c, p) = encode_channels(unsafe { job.0.as_slice() }, job.1, &mut scratch, &mut out);
                helper.st.lock().unwrap().1 = Some((out, c, p));
                helper.cv.notify_all();
            }
        });
        for (decim, ms) in [(1u8, 20u32), (2, 20), (1, 100)] {
            let mut a = Packetizer::new_ms(7, decim, ms);
            let mut b = Packetizer::new_ms(7, decim, ms);
            b.split = Some(helper);
            let (mut pa, mut pb) = (Vec::new(), Vec::new());
            let mut seed = 5u64;
            for k in 0..200usize {
                let mut x = frames(128, k * 128);
                for v in x.iter_mut() {
                    seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
                    *v = v.wrapping_add(((seed >> 52) as i16) - 2048);
                }
                if k == 50 {
                    x[5] = i16::MAX; // channel 5: the clipped flag comes from the helper
                }
                a.feed(&x, Stamp { timer_us: k as u64, unix_us: Some(1) }, |o| {
                    pa.push(o.to_vec());
                    true
                });
                b.feed(&x, Stamp { timer_us: k as u64, unix_us: Some(1) }, |o| {
                    pb.push(o.to_vec());
                    true
                });
            }
            a.flush(|o| {
                pa.push(o.to_vec());
                true
            });
            b.flush(|o| {
                pb.push(o.to_vec());
                true
            });
            assert!(!pa.is_empty());
            assert_eq!(pa, pb, "decim {decim}, {ms} ms");
        }
    }

    /// 20 ms packets (480 frames at 24 kHz): parse, match packet::build,
    /// finish within 3 steps (well inside the 7.5 DMA blocks per packet, so
    /// no synchronous catch-up), and Rice overhead vs 100 ms packets stays
    /// small.
    #[test]
    fn short_packets_480_frames() {
        let mut p = Packetizer::new_ms(0x480, 2, 20);
        assert_eq!(p.frames_per_packet(), 480);
        assert_eq!(p.channels_per_step(), 5);
        assert_eq!(p.steps_per_packet(), 3);
        assert_eq!(Packetizer::new_ms(1, 2, 50).steps_per_packet(), 5);
        assert_eq!(Packetizer::new_ms(1, 2, 100).steps_per_packet(), 9);
        assert_eq!(Packetizer::frames_per_packet_for(2, 20), 480);
        let mut seed = 3u64;
        let mut input = Vec::new();
        for k in 0..375usize {
            // 1 s of 128-frame reads
            let mut x = frames(128, k * 128);
            for v in x.iter_mut() {
                seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
                *v = v.wrapping_add(((seed >> 59) as i16) - 16);
            }
            input.push(x);
        }
        let mut emitted: Vec<(usize, Vec<u8>)> = Vec::new();
        let mut completions = Vec::new();
        for (call, x) in input.iter().enumerate() {
            let before = p.next_frame;
            p.feed(x, Stamp { timer_us: call as u64, unix_us: Some(1) }, |b| {
                emitted.push((call, b.to_vec()));
                true
            });
            if p.next_frame != before {
                completions.push(call);
            }
        }
        assert_eq!(emitted.len() + 1, completions.len(), "all but the last one emitted");
        let mut total = 0;
        for (i, (at, bytes)) in emitted.iter().enumerate() {
            let (pk, used) = pacal_proto::packet::parse(bytes).unwrap();
            assert_eq!((used, pk.header.frames, pk.header.first_frame), (bytes.len(), 480, i as u64 * 480));
            let mut rebuilt = Vec::new();
            pacal_proto::packet::build(&pk.header, &pk.samples, &mut rebuilt, &mut Vec::new(), &mut Vec::new());
            assert_eq!(&rebuilt, bytes);
            // One step per feed: emitted within steps_per_packet - 1 feeds.
            assert!(at - completions[i] <= 2, "packet {i}: completed {} emitted {at}", completions[i]);
            total += bytes.len();
        }
        // Same audio as 100 ms packets: the 20 ms stream is at most ~8% bigger.
        let mut q = Packetizer::new(0x480, 2);
        let mut total100 = 0;
        for x in &input {
            q.feed(x, Stamp::default(), |b| {
                total100 += b.len();
                true
            });
        }
        q.flush(|b| {
            total100 += b.len();
            true
        });
        let per_frame_20 = total as f64 / (emitted.len() * 480) as f64;
        let per_frame_100 = total100 as f64 / 24_000.0;
        eprintln!("20 ms {per_frame_20:.3} B/frame vs 100 ms {per_frame_100:.3}");
        assert!(per_frame_20 < per_frame_100 * 1.08, "20 ms {per_frame_20:.2} B/frame vs 100 ms {per_frame_100:.2}");
    }

    /// Pipelined packets are byte-identical to packet::build of the same
    /// frames, every step does at most one channel, and each packet is
    /// emitted within CHANNELS + 1 steps of its completion.
    #[test]
    fn pipelined_bytes_match_build_and_steps_are_bounded() {
        let mut seed = 7u64;
        let mut p = Packetizer::new(0x1234, 2);
        let mut emitted: Vec<(usize, Vec<u8>)> = Vec::new();
        let mut completions = Vec::new();
        let mut call = 0usize;
        for k in 0..600usize {
            let mut x = frames(128, k * 128);
            for v in x.iter_mut() {
                seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
                *v = v.wrapping_add(((seed >> 50) as i16) - 8000);
            }
            if k == 300 {
                p.new_epoch(true); // overflow restart while a packet is encoding
            }
            let before = p.next_frame;
            p.feed(&x, Stamp { timer_us: k as u64, unix_us: None }, |b| {
                emitted.push((call, b.to_vec()));
                true
            });
            if p.next_frame != before && p.next_frame != 0 {
                completions.push(call);
            }
            call += 1;
            // Idle steps between some reads, as the firmware processor does.
            if k % 3 == 0 {
                p.step(|b| {
                    emitted.push((call, b.to_vec()));
                    true
                });
                call += 1;
            }
        }
        p.flush(|b| {
            emitted.push((call, b.to_vec()));
            true
        });
        assert_eq!(emitted.len(), completions.len());
        assert!(emitted.len() >= 14, "{} packets", emitted.len());
        for (i, (at, bytes)) in emitted.iter().enumerate() {
            let (pk, used) = pacal_proto::packet::parse(bytes).unwrap();
            assert_eq!(used, bytes.len());
            let mut rebuilt = Vec::new();
            pacal_proto::packet::build(&pk.header, &pk.samples, &mut rebuilt, &mut Vec::new(), &mut Vec::new());
            assert_eq!(&rebuilt, bytes, "packet {i}");
            if let Some(&c) = completions.get(i) {
                assert!(*at - c <= CHANNELS + 1, "packet {i} completed at call {c}, emitted at {at}");
            }
        }
    }
}
