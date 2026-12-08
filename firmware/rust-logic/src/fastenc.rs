//! Rice encoder for the device, byte-identical to
//! `pacal_proto::codec::Encoder` (same predictor, partition and k choices,
//! same bit stream) but cheaper on the ESP32-S3's 32-bit core:
//!
//! * 32-bit sums (bounded: |order-3 residual| < 2^18, <= 16384 frames per
//!   channel; longer channels fall back to the reference encoder);
//! * one pass for the predictor sums, one for residuals + zig-zag + the
//!   per-partition sum/max (forward, keeping the original samples in
//!   registers), one for the k candidates, one to write;
//! * a 32-bit bit writer storing whole words into a pre-sized buffer.
//!
//! On the device the hot functions can be placed in IRAM (feature `iram`):
//! the instruction cache is shared with Wi-Fi/TLS on the other core and
//! misses go to DIO flash.

use pacal_proto::codec::{MAX_ENCODED_QUOTIENT, PARTITION};

const ESCAPE: u32 = 31;
/// Longest channel handled with 32-bit sums.
pub const MAX_FAST_FRAMES: usize = 16_384;

#[inline(always)]
fn zigzag(r: i32) -> u32 {
    ((r << 1) ^ (r >> 31)) as u32
}

#[inline(always)]
fn bits(v: u32) -> u32 {
    32 - v.leading_zeros()
}

/// MSB-first bit writer: up to 31 pending bits in `acc`, whole 32-bit words
/// stored big-endian into `buf` (pre-sized; `w` is the byte position).
struct Writer<'a> {
    buf: &'a mut [u8],
    w: usize,
    acc: u32,
    n: u32,
}

impl Writer<'_> {
    #[inline(always)]
    fn put(&mut self, v: u32, bits: u32) {
        // v < 2^bits, 1 <= bits <= 32
        let free = 32 - self.n;
        if bits < free {
            self.acc = (self.acc << bits) | v;
            self.n += bits;
        } else {
            let rem = bits - free;
            let word = if self.n == 0 { v } else { (self.acc << free) | (v >> rem) };
            self.buf[self.w..self.w + 4].copy_from_slice(&word.to_be_bytes());
            self.w += 4;
            self.acc = if rem == 0 { 0 } else { v & ((1u32 << rem) - 1) };
            self.n = rem;
        }
    }
    #[inline(always)]
    fn put_masked(&mut self, v: u32, bits: u32) {
        if bits == 0 {
            return;
        }
        let v = if bits == 32 { v } else { v & ((1u32 << bits) - 1) };
        self.put(v, bits);
    }
    fn put_unary(&mut self, mut q: u32) {
        while q >= 24 {
            self.put(0xFF_FFFF, 24);
            q -= 24;
        }
        self.put(((1u32 << q) - 1) << 1, q + 1);
    }
}

/// Drop-in replacement for `pacal_proto::codec::Encoder`.
#[derive(Default)]
pub struct FastEncoder {
    acc: u32,
    n: u32,
}

/// Per-partition statistics from the residual pass.
#[derive(Clone, Copy, Default)]
struct Part {
    sum: u32,
    max: u32,
}

impl FastEncoder {
    pub fn new() -> Self {
        Self::default()
    }

    /// Encode the next channel; `x` (its samples as i32) is overwritten.
    #[cfg_attr(all(feature = "iram", target_os = "espidf"), link_section = ".iram1.pacal_enc_ch")]
    pub fn channel(&mut self, x: &mut [i32], out: &mut Vec<u8>) {
        let frames = x.len();
        // The packetizer never exceeds this (<= 4800 frames per packet).
        assert!(frames <= MAX_FAST_FRAMES, "FastEncoder: {frames} frames per channel");
        // Worst case: 2 + 3*16 bits header, per partition 10 bits + 20 bits
        // per sample (escape width <= 20), plus the pending word.
        let parts = frames.div_ceil(PARTITION).max(1);
        let worst = (2 + 48 + parts * 10 + frames * 20).div_ceil(8) + 8;
        let start = out.len();
        out.resize(start + worst, 0);
        let mut wr = Writer { buf: &mut out[start..], w: 0, acc: self.acc, n: self.n };

        // 1. Predictor sums (orders 0..3), as the reference encoder.
        let mut s = [0u32; 4];
        for n in 0..frames.min(3) {
            s[0] += x[n].unsigned_abs();
            if n >= 1 {
                s[1] += (x[n] - x[n - 1]).unsigned_abs();
            }
            if n >= 2 {
                s[2] += (x[n] - (2 * x[n - 1] - x[n - 2])).unsigned_abs();
            }
        }
        if frames > 3 {
            let (mut x1, mut x2, mut x3) = (x[2], x[1], x[0]);
            let (mut a0, mut a1, mut a2, mut a3) = (s[0], s[1], s[2], s[3]);
            for &x0 in &x[3..] {
                a0 += x0.unsigned_abs();
                a1 += (x0 - x1).unsigned_abs();
                a2 += (x0 - 2 * x1 + x2).unsigned_abs();
                a3 += (x0 - 3 * x1 + 3 * x2 - x3).unsigned_abs();
                x3 = x2;
                x2 = x1;
                x1 = x0;
            }
            s = [a0, a1, a2, a3];
        }
        let mut order = 0usize;
        for o in 1..=3usize.min(frames) {
            if s[o] < s[order] {
                order = o;
            }
        }
        wr.put(order as u32, 2);
        for &v in &x[..order] {
            wr.put_masked(v as u32, 16);
        }

        // 2. Residuals -> zig-zag in place (forward, originals in
        //    registers) + per-partition sum and max.
        let mut stats = [Part::default(); 64];
        let res = &mut x[..];
        let (mut p1, mut p2, mut p3) = (0i32, 0i32, 0i32);
        if order >= 1 {
            p1 = res[order - 1];
        }
        if order >= 2 {
            p2 = res[order - 2];
        }
        if order >= 3 {
            p3 = res[order - 3];
        }
        {
            let tail = &mut res[order..];
            for (pi, chunk) in tail.chunks_mut(PARTITION).enumerate() {
                let (mut sum, mut max) = (0u32, 0u32);
                match order {
                    0 => {
                        for v in chunk.iter_mut() {
                            let u = zigzag(*v);
                            sum += u;
                            max = max.max(u);
                            *v = u as i32;
                        }
                    }
                    1 => {
                        for v in chunk.iter_mut() {
                            let x0 = *v;
                            let u = zigzag(x0 - p1);
                            p1 = x0;
                            sum += u;
                            max = max.max(u);
                            *v = u as i32;
                        }
                    }
                    2 => {
                        for v in chunk.iter_mut() {
                            let x0 = *v;
                            let u = zigzag(x0 - (2 * p1 - p2));
                            p2 = p1;
                            p1 = x0;
                            sum += u;
                            max = max.max(u);
                            *v = u as i32;
                        }
                    }
                    _ => {
                        for v in chunk.iter_mut() {
                            let x0 = *v;
                            let u = zigzag(x0 - (3 * p1 - 3 * p2 + p3));
                            p3 = p2;
                            p2 = p1;
                            p1 = x0;
                            sum += u;
                            max = max.max(u);
                            *v = u as i32;
                        }
                    }
                }
                if pi < stats.len() {
                    stats[pi] = Part { sum, max };
                }
            }
        }

        // 3. Per partition: k (as the reference), then write.
        for (pi, chunk) in res[order..].chunks(PARTITION).enumerate() {
            let Part { sum, max } = if pi < stats.len() { stats[pi] } else { part_stats(chunk) };
            let n = chunk.len() as u64;
            let width = bits(max).max(1);
            let mean = (sum as u64 / n.max(1)).max(1);
            let k_est = 63 - mean.leading_zeros() as i32;
            let mut k_min = 0i32;
            while k_min < 30 && (max >> k_min) > MAX_ENCODED_QUOTIENT {
                k_min += 1;
            }
            let mut best_k = ESCAPE;
            let mut best_cost = 5 + n * width as u64;
            let lo = (k_est - 1).max(k_min);
            let hi = (k_est + 1).max(lo).min(30);
            if lo <= hi {
                let k0 = lo as u32;
                let m = (hi - lo + 1) as usize;
                let (mut q0, mut q1, mut q2) = (0u32, 0u32, 0u32);
                for &v in chunk {
                    let u = (v as u32) >> k0;
                    q0 += u;
                    q1 += u >> 1;
                    q2 += u >> 2;
                }
                for (j, qs) in [q0, q1, q2].into_iter().enumerate().take(m) {
                    let k = k0 + j as u32;
                    let cost = qs as u64 + n * (1 + k as u64);
                    if cost < best_cost {
                        best_cost = cost;
                        best_k = k;
                    }
                }
            }
            wr.put(best_k, 5);
            if best_k == ESCAPE {
                wr.put(width, 5);
                for &v in chunk {
                    let u = v as u32;
                    let r = ((u >> 1) as i32) ^ -((u & 1) as i32);
                    wr.put_masked(r as u32, width);
                }
            } else {
                let k = best_k;
                let low_mask = if k == 0 { 0 } else { u32::MAX >> (32 - k) };
                for &v in chunk {
                    let u = v as u32;
                    let q = u >> k;
                    if q + 1 + k <= 32 {
                        let code = if q + 1 + k == 32 { (u32::MAX << (k + 1)) | (u & low_mask) } else { (((1u32 << q) - 1) << (k + 1)) | (u & low_mask) };
                        wr.put(code, q + 1 + k);
                    } else {
                        wr.put_unary(q);
                        wr.put_masked(u, k);
                    }
                }
            }
        }
        let (w, acc, nb) = (wr.w, wr.acc, wr.n);
        out.truncate(start + w);
        self.acc = acc;
        self.n = nb;
    }

    /// Bits written but not yet stored (`(acc, n)`, n < 32), for splicing
    /// streams encoded separately (e.g. on the other core).
    pub fn pending(&self) -> (u32, u32) {
        (self.acc, self.n)
    }

    /// Append a bit stream encoded by another `FastEncoder` from an empty
    /// state: its stored bytes, then its pending bits. The result is the
    /// same as encoding those channels here, after ours.
    pub fn append(&mut self, bytes: &[u8], pending: (u32, u32), out: &mut Vec<u8>) {
        let start = out.len();
        out.resize(start + bytes.len() + 8, 0);
        let mut wr = Writer { buf: &mut out[start..], w: 0, acc: self.acc, n: self.n };
        for c in bytes.chunks(4) {
            let mut v = 0u32;
            for &b in c {
                v = (v << 8) | b as u32;
            }
            wr.put(v, 8 * c.len() as u32);
        }
        wr.put_masked(pending.0, pending.1);
        let (w, acc, n) = (wr.w, wr.acc, wr.n);
        out.truncate(start + w);
        self.acc = acc;
        self.n = n;
    }

    /// Pad the last byte and flush.
    pub fn finish(self, out: &mut Vec<u8>) {
        let mut n = self.n;
        let mut acc = self.acc;
        while n >= 8 {
            n -= 8;
            out.push((acc >> n) as u8);
            acc &= (1u32 << n).wrapping_sub(1);
        }
        if n > 0 {
            out.push((acc << (8 - n)) as u8);
        }
    }
}

fn part_stats(chunk: &[i32]) -> Part {
    let mut p = Part::default();
    for &v in chunk {
        p.sum += v as u32;
        p.max = p.max.max(v as u32);
    }
    p
}

/// `pacal_proto::codec::encode` with the fast encoder (for tests/benches).
pub fn encode(samples: &[i16], out: &mut Vec<u8>, scratch: &mut Vec<i32>) {
    let frames = samples.len() / pacal_proto::CHANNELS;
    if frames > MAX_FAST_FRAMES {
        return pacal_proto::codec::encode(samples, out, scratch);
    }
    let mut e = FastEncoder::new();
    for c in 0..pacal_proto::CHANNELS {
        scratch.clear();
        scratch.extend((0..frames).map(|f| samples[f * pacal_proto::CHANNELS + c] as i32));
        e.channel(scratch, out);
    }
    e.finish(out);
}

#[cfg(test)]
mod tests {
    use super::*;
    use pacal_proto::CHANNELS;

    struct Rng(u64);
    impl Rng {
        fn next(&mut self) -> u64 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            self.0
        }
        fn gauss(&mut self) -> f64 {
            let u1 = (self.next() >> 11) as f64 / (1u64 << 53) as f64 + 1e-12;
            let u2 = (self.next() >> 11) as f64 / (1u64 << 53) as f64;
            (-2.0 * u1.ln()).sqrt() * (2.0 * std::f64::consts::PI * u2).cos()
        }
    }

    #[test]
    fn byte_identical_to_the_reference_encoder() {
        let mut rng = Rng(0x5eed_1234);
        let mut n_cases = 0;
        for frames in [0usize, 1, 2, 3, 4, 5, 255, 256, 257, 258, 259, 480, 960, 1200, 2400, 4800, 9600] {
            for kind in 0..8 {
                let s: Vec<i16> = (0..frames * CHANNELS)
                    .map(|i| match kind {
                        0 => 0,
                        1 => (rng.gauss() * 3.0) as i16,
                        2 => (rng.gauss() * 900.0) as i16,
                        3 => rng.next() as i16,
                        4 => if (i / CHANNELS / 5) % 2 == 0 { i16::MAX } else { i16::MIN },
                        5 => if i % 997 == 0 { i16::MIN } else { (rng.gauss() * 2.0) as i16 },
                        6 => (-20_000.0 + rng.gauss() * 4.0) as i16,
                        _ => ((i as f64 * 0.37).sin() * 30000.0 + rng.gauss() * 50.0) as i16,
                    })
                    .collect();
                let (mut a, mut b) = (Vec::new(), Vec::new());
                pacal_proto::codec::encode(&s, &mut a, &mut Vec::new());
                encode(&s, &mut b, &mut Vec::new());
                assert_eq!(a, b, "{frames} frames, kind {kind}");
                n_cases += 1;
            }
        }
        assert!(n_cases > 100);
    }

    #[test]
    fn split_streams_splice_to_the_same_bytes() {
        let mut rng = Rng(77);
        for frames in [1usize, 3, 255, 480, 960] {
            let s: Vec<i16> = (0..frames * CHANNELS).map(|_| (rng.gauss() * 700.0) as i16).collect();
            let chan = |c: usize| -> Vec<i32> { (0..frames).map(|f| s[f * CHANNELS + c] as i32).collect() };
            for split in [0usize, 1, 4, 7, 8] {
                // Channels 0..split here, split..8 "on the other core".
                let mut out = vec![0x55u8; 64];
                let mut a = FastEncoder::new();
                for c in 0..split {
                    a.channel(&mut chan(c), &mut out);
                }
                let mut other = Vec::new();
                let mut b = FastEncoder::new();
                for c in split..CHANNELS {
                    b.channel(&mut chan(c), &mut other);
                }
                a.append(&other, b.pending(), &mut out);
                a.finish(&mut out);
                let mut reference = Vec::new();
                pacal_proto::codec::encode(&s, &mut reference, &mut Vec::new());
                assert_eq!(&out[64..], &reference[..], "{frames} frames, split {split}");
            }
        }
    }

    #[test]
    fn incremental_matches_and_decodes() {
        // Channel by channel with leftover bits carried across, into a
        // non-empty buffer (as the packetizer does after the header).
        let mut rng = Rng(9);
        let frames = 960;
        let s: Vec<i16> = (0..frames * CHANNELS).map(|_| (rng.gauss() * 400.0) as i16).collect();
        let mut out = vec![0xAAu8; 64];
        let mut e = FastEncoder::new();
        let mut x = vec![0i32; frames];
        for c in 0..CHANNELS {
            for (f, v) in x.iter_mut().enumerate() {
                *v = s[f * CHANNELS + c] as i32;
            }
            e.channel(&mut x, &mut out);
        }
        e.finish(&mut out);
        let mut reference = Vec::new();
        pacal_proto::codec::encode(&s, &mut reference, &mut Vec::new());
        assert_eq!(&out[64..], &reference[..]);
        let mut dec = Vec::new();
        pacal_proto::codec::decode(&out[64..], frames, &mut dec).unwrap();
        assert_eq!(dec, s);
    }
}
