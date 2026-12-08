//! Lossless block codec for interleaved `i16` audio ("pacal-rice v1").
//!
//! Per channel: a FLAC-style fixed polynomial predictor (order 0..=3, chosen
//! per block by minimum absolute residual), `order` raw warm-up samples, then
//! the residuals in partitions of [`PARTITION`] samples. Each partition starts
//! with a 5-bit Rice parameter `k` (0..=30) or 31 = escape, followed by a 5-bit
//! width `w` and `w`-bit two's-complement values. Rice values are zig-zag
//! mapped, unary quotient (`q` ones, one zero), then `k` low bits. Bits are
//! written MSB-first. The encoder computes the exact cost of the candidate
//! parameters and the escape, so the worst case is bounded at
//! ~20 bits/sample (order-3 residuals of i16 fit in 19 bits).
//!
//! Typical MEMS room noise compresses 2-4x; a loud call less. The firmware
//! falls back to raw packets when encoding would not be smaller.
//!
//! The encoder never writes a unary quotient above [`MAX_ENCODED_QUOTIENT`]
//! (it picks a larger `k` or the escape instead). Decoders before 2026-12-01
//! lost sync when a run of 63 ones ended exactly at the end of their 64-bit
//! window, so this keeps new firmware readable by them. The format is
//! unchanged and the current decoder accepts any run length up to its bound.

use crate::CHANNELS;

pub const PARTITION: usize = 256;
const ESCAPE: u32 = 31;
/// Decoder bound on a unary run; a valid stream never exceeds it because the
/// encoder would choose the escape (cost check) long before.
const MAX_QUOTIENT: u32 = 1 << 20;
/// Longest unary run the encoder emits (see the module docs).
pub const MAX_ENCODED_QUOTIENT: u32 = 62;

#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub enum CodecError {
    Truncated,
    BadOrder,
    BadWidth,
    RunTooLong,
    Overflow,
}

impl core::fmt::Display for CodecError {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        write!(f, "codec: {self:?}")
    }
}
impl std::error::Error for CodecError {}

struct BitWriter<'a> {
    out: &'a mut Vec<u8>,
    acc: u64,
    nbits: u32,
}

impl<'a> BitWriter<'a> {
    #[cfg(test)]
    fn new(out: &'a mut Vec<u8>) -> Self {
        Self { out, acc: 0, nbits: 0 }
    }
    #[inline]
    fn put(&mut self, value: u32, bits: u32) {
        debug_assert!(bits <= 32);
        if bits == 0 {
            return;
        }
        let v = (value as u64) & ((1u64 << bits) - 1);
        self.acc = (self.acc << bits) | v;
        self.nbits += bits;
        while self.nbits >= 8 {
            self.nbits -= 8;
            self.out.push((self.acc >> self.nbits) as u8);
        }
        self.acc &= (1u64 << self.nbits) - 1;
    }
    #[inline]
    fn put_unary(&mut self, mut q: u32) {
        while q >= 24 {
            self.put(0xFF_FFFF, 24);
            q -= 24;
        }
        // q ones then a zero.
        self.put(((1u32 << q) - 1) << 1, q + 1);
    }
    fn finish(mut self) {
        if self.nbits > 0 {
            let pad = 8 - self.nbits;
            self.put(0, pad);
        }
    }
}

struct BitReader<'a> {
    data: &'a [u8],
    pos: usize,
    acc: u64,
    nbits: u32,
}

impl<'a> BitReader<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, pos: 0, acc: 0, nbits: 0 }
    }
    #[inline]
    fn refill(&mut self) {
        while self.nbits <= 56 && self.pos < self.data.len() {
            self.acc |= (self.data[self.pos] as u64) << (56 - self.nbits);
            self.pos += 1;
            self.nbits += 8;
        }
    }
    #[inline]
    fn get(&mut self, bits: u32) -> Result<u32, CodecError> {
        if bits == 0 {
            return Ok(0);
        }
        if self.nbits < bits {
            self.refill();
            if self.nbits < bits {
                return Err(CodecError::Truncated);
            }
        }
        let v = (self.acc >> (64 - bits)) as u32;
        self.acc <<= bits;
        self.nbits -= bits;
        Ok(v)
    }
    #[inline]
    fn get_unary(&mut self) -> Result<u32, CodecError> {
        let mut q = 0u32;
        loop {
            if self.nbits == 0 {
                self.refill();
                if self.nbits == 0 {
                    return Err(CodecError::Truncated);
                }
            }
            let lead = self.acc.leading_ones().min(self.nbits);
            q += lead;
            if q > MAX_QUOTIENT {
                return Err(CodecError::RunTooLong);
            }
            if lead < self.nbits {
                // Consume the ones and the terminating zero. With a full
                // window (63 ones then the zero) this is a shift by 64, which
                // `<<` would mask to 0 in release builds and leave stale bits.
                self.acc = self.acc.checked_shl(lead + 1).unwrap_or(0);
                self.nbits -= lead + 1;
                return Ok(q);
            }
            self.acc = 0;
            self.nbits = 0;
        }
    }
}

#[inline]
fn zigzag(r: i32) -> u32 {
    ((r << 1) ^ (r >> 31)) as u32
}
#[inline]
fn unzigzag(u: u32) -> i32 {
    ((u >> 1) as i32) ^ -((u & 1) as i32)
}

#[inline]
fn predict(order: usize, x: &[i32], n: usize) -> i32 {
    match order {
        0 => 0,
        1 => x[n - 1],
        2 => 2 * x[n - 1] - x[n - 2],
        _ => 3 * x[n - 1] - 3 * x[n - 2] + x[n - 3],
    }
}

fn encode_partition(w: &mut BitWriter, res: &[i32]) {
    let n = res.len() as u64;
    // One pass for the zig-zag sum and maximum. The escape width (largest
    // two's-complement width of the residuals) follows from the maximum:
    // bits(zigzag(r)) is exactly that width, and bits() is monotonic.
    let (mut sum, mut max_u) = (0u64, 0u32);
    for &r in res {
        let u = zigzag(r);
        sum += u as u64;
        max_u = max_u.max(u);
    }
    let width = (32 - max_u.leading_zeros()).max(1);
    // Estimate k from the mean, then check neighbours exactly.
    let mean = (sum / n.max(1)).max(1);
    let k_est = 63 - mean.leading_zeros() as i32; // floor(log2(mean))
    // Smallest k whose largest quotient stays within MAX_ENCODED_QUOTIENT.
    let mut k_min = 0i32;
    while k_min < 30 && (max_u >> k_min) > MAX_ENCODED_QUOTIENT {
        k_min += 1;
    }
    let mut best_k = ESCAPE;
    let mut best_cost = 5 + n * width as u64;
    // Up to three candidate k (lo..=hi), costed in one pass.
    let lo = (k_est - 1).max(k_min);
    let hi = (k_est + 1).max(lo).min(30);
    if lo <= hi {
        let (k0, m) = (lo as u32, (hi - lo + 1) as usize);
        let mut q = [0u64; 3];
        for &r in res {
            let u = zigzag(r);
            q[0] += (u >> k0) as u64;
            if m > 1 {
                q[1] += (u >> (k0 + 1)) as u64;
            }
            if m > 2 {
                q[2] += (u >> (k0 + 2)) as u64;
            }
        }
        for (j, &qs) in q.iter().enumerate().take(m) {
            let k = k0 + j as u32;
            let cost = qs + n * (1 + k as u64);
            if cost < best_cost {
                best_cost = cost;
                best_k = k;
            }
        }
    }
    w.put(best_k, 5);
    if best_k == ESCAPE {
        w.put(width, 5);
        for &r in res {
            w.put(r as u32, width);
        }
    } else {
        let k = best_k;
        let low_mask = if k == 0 { 0 } else { u32::MAX >> (32 - k) };
        for &r in res {
            let u = zigzag(r);
            let q = u >> k;
            if q + 1 + k <= 32 {
                // q ones, a zero, then the k low bits, in one write.
                let code = (((1u64 << q) - 1) << (k + 1)) as u32 | (u & low_mask);
                w.put(code, q + 1 + k);
            } else {
                w.put_unary(q);
                w.put(u, k);
            }
        }
    }
}

/// Incremental form of [`encode`]: one channel at a time, so a packet's
/// encoding can be spread over several steps (the firmware encodes one
/// channel per processing step). The output is identical to `encode`.
#[derive(Default)]
pub struct Encoder {
    acc: u64,
    nbits: u32,
}

impl Encoder {
    pub fn new() -> Self {
        Self::default()
    }

    /// Encode the next channel. `x` holds its samples (as i32) and is used as
    /// working space: it is left holding the prediction residuals.
    pub fn channel(&mut self, x: &mut [i32], out: &mut Vec<u8>) {
        let frames = x.len();
        // Absolute residual sums of the four fixed predictors in one pass;
        // predictor `o` covers samples o..frames.
        let mut s = [0u64; 4];
        for n in 0..frames.min(3) {
            s[0] += x[n].unsigned_abs() as u64;
            if n >= 1 {
                s[1] += (x[n] - predict(1, x, n)).unsigned_abs() as u64;
            }
            if n >= 2 {
                s[2] += (x[n] - predict(2, x, n)).unsigned_abs() as u64;
            }
        }
        for n in 3..frames {
            let (x0, x1, x2, x3) = (x[n], x[n - 1], x[n - 2], x[n - 3]);
            s[0] += x0.unsigned_abs() as u64;
            s[1] += (x0 - x1).unsigned_abs() as u64;
            s[2] += (x0 - (2 * x1 - x2)).unsigned_abs() as u64;
            s[3] += (x0 - (3 * x1 - 3 * x2 + x3)).unsigned_abs() as u64;
        }
        // Smallest sum, lowest order on ties (as `encode` always did).
        let mut order = 0usize;
        for o in 1..=3usize.min(frames) {
            if s[o] < s[order] {
                order = o;
            }
        }
        let mut w = BitWriter { out, acc: self.acc, nbits: self.nbits };
        w.put(order as u32, 2);
        for &v in &x[..order] {
            w.put(v as u32, 16);
        }
        // Residuals in place, last first (each prediction reads only
        // earlier, still unmodified samples).
        for n in (order..frames).rev() {
            x[n] -= predict(order, x, n);
        }
        for part in x[order..].chunks(PARTITION) {
            encode_partition(&mut w, part);
        }
        self.acc = w.acc;
        self.nbits = w.nbits;
    }

    /// Pad the last byte.
    pub fn finish(self, out: &mut Vec<u8>) {
        BitWriter { out, acc: self.acc, nbits: self.nbits }.finish();
    }
}

/// Encode `frames` interleaved frames of [`CHANNELS`] channels; appends to `out`.
/// `scratch` is reused between calls to avoid allocation on the device.
pub fn encode(samples: &[i16], out: &mut Vec<u8>, scratch: &mut Vec<i32>) {
    let frames = samples.len() / CHANNELS;
    let mut e = Encoder::new();
    for c in 0..CHANNELS {
        scratch.clear();
        scratch.extend((0..frames).map(|f| samples[f * CHANNELS + c] as i32));
        e.channel(scratch, out);
    }
    e.finish(out);
}

/// Decode `frames` interleaved frames from `data` (exactly as produced by [`encode`]).
pub fn decode(data: &[u8], frames: usize, out: &mut Vec<i16>) -> Result<(), CodecError> {
    decode_inner(data, frames, out, &mut 0)
}

/// [`decode`], also reporting the longest unary quotient read.
fn decode_inner(data: &[u8], frames: usize, out: &mut Vec<i16>, max_q: &mut u32) -> Result<(), CodecError> {
    let base = out.len();
    out.resize(base + frames * CHANNELS, 0);
    let mut r = BitReader::new(data);
    let mut x: Vec<i32> = Vec::with_capacity(frames);
    for c in 0..CHANNELS {
        x.clear();
        let order = r.get(2)? as usize;
        if order > frames {
            return Err(CodecError::BadOrder);
        }
        for _ in 0..order {
            x.push(r.get(16)? as u16 as i16 as i32);
        }
        let mut remaining = frames - order;
        while remaining > 0 {
            let n = remaining.min(PARTITION);
            let k = r.get(5)?;
            if k == ESCAPE {
                let width = r.get(5)?;
                if width == 0 {
                    return Err(CodecError::BadWidth);
                }
                for _ in 0..n {
                    let raw = r.get(width)?;
                    let shift = 32 - width;
                    let res = ((raw << shift) as i32) >> shift;
                    let i = x.len();
                    let v = res.checked_add(predict(order, &x, i)).ok_or(CodecError::Overflow)?;
                    if v < i16::MIN as i32 || v > i16::MAX as i32 {
                        return Err(CodecError::Overflow);
                    }
                    x.push(v);
                }
            } else {
                for _ in 0..n {
                    let q = r.get_unary()?;
                    *max_q = (*max_q).max(q);
                    let low = r.get(k)?;
                    let u = q.checked_shl(k).ok_or(CodecError::Overflow)? | low;
                    if k > 0 && (q >> (32 - k)) != 0 {
                        return Err(CodecError::Overflow);
                    }
                    let res = unzigzag(u);
                    let i = x.len();
                    let v = res.checked_add(predict(order, &x, i)).ok_or(CodecError::Overflow)?;
                    if v < i16::MIN as i32 || v > i16::MAX as i32 {
                        return Err(CodecError::Overflow);
                    }
                    x.push(v);
                }
            }
            remaining -= n;
        }
        for (f, &v) in x.iter().enumerate() {
            out[base + f * CHANNELS + c] = v as i16;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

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

    fn roundtrip(samples: &[i16]) -> usize {
        let frames = samples.len() / CHANNELS;
        let mut enc = Vec::new();
        encode(samples, &mut enc, &mut Vec::new());
        let mut dec = Vec::new();
        decode(&enc, frames, &mut dec).expect("decode");
        assert_eq!(dec, samples);
        enc.len()
    }

    #[test]
    fn roundtrip_noise_levels() {
        let mut rng = Rng(0x1234_5678_9abc_def1);
        for sigma in [0.0, 0.5, 3.0, 40.0, 900.0, 12_000.0] {
            let frames = 2400;
            let s: Vec<i16> = (0..frames * CHANNELS)
                .map(|_| (rng.gauss() * sigma).round().clamp(-32768.0, 32767.0) as i16)
                .collect();
            let bytes = roundtrip(&s);
            let raw = frames * CHANNELS * 2;
            if sigma <= 40.0 {
                assert!(bytes * 2 < raw, "sigma {sigma}: {bytes} vs raw {raw}");
            }
        }
    }

    #[test]
    fn roundtrip_extremes_and_edges() {
        // Full-scale square wave: order-3 residuals up to 8 * 32768.
        let mut s = Vec::new();
        for n in 0..1000usize {
            let v = if (n / 3) % 2 == 0 { i16::MAX } else { i16::MIN };
            for c in 0..CHANNELS {
                s.push(if c % 2 == 0 { v } else { -(v as i32).clamp(-32767, 32767) as i16 });
            }
        }
        roundtrip(&s);
        // Tiny blocks, including fewer frames than the predictor order.
        for frames in 0..6usize {
            let s: Vec<i16> = (0..frames * CHANNELS).map(|i| (i as i16).wrapping_mul(7919)).collect();
            roundtrip(&s);
        }
        // A single spike in silence (unary run bound by escape choice).
        let mut s = vec![0i16; 2400 * CHANNELS];
        s[1234 * CHANNELS + 3] = i16::MIN;
        s[77 * CHANNELS + 5] = i16::MAX;
        roundtrip(&s);
    }

    #[test]
    fn roundtrip_chirp_plus_noise_compresses() {
        let mut rng = Rng(99);
        let frames = 2400;
        let mut s = Vec::with_capacity(frames * CHANNELS);
        for n in 0..frames {
            let t = n as f64 / 24_000.0;
            let ph = 2.0 * std::f64::consts::PI * (2000.0 * t + 0.5 * 80_000.0 * t * t);
            for c in 0..CHANNELS {
                let v = 3000.0 * (ph + c as f64 * 0.3).sin() + 20.0 * rng.gauss();
                s.push(v.round() as i16);
            }
        }
        let bytes = roundtrip(&s);
        assert!(bytes < frames * CHANNELS * 2);
    }

    /// The encoder as of 2026-12-01 (with the quotient cap), before the
    /// single-pass rewrite: the byte-exact reference.
    fn bits_signed(v: i32) -> u32 {
        if v >= 0 {
            33 - (v as u32).leading_zeros().min(32)
        } else {
            33 - (!(v as u32)).leading_zeros().min(32)
        }
    }
    fn ref_partition(w: &mut BitWriter, res: &[i32]) {
        let n = res.len() as u64;
        let sum: u64 = res.iter().map(|&r| zigzag(r) as u64).sum();
        let mean = (sum / n.max(1)).max(1);
        let k_est = 63 - mean.leading_zeros() as i32;
        let max_u = res.iter().map(|&r| zigzag(r)).max().unwrap_or(0);
        let mut k_min = 0i32;
        while k_min < 30 && (max_u >> k_min) > MAX_ENCODED_QUOTIENT {
            k_min += 1;
        }
        let mut best_k = ESCAPE;
        let mut best_cost = {
            let width = res.iter().map(|&r| bits_signed(r)).max().unwrap_or(1).max(1);
            5 + n * width as u64
        };
        let lo = (k_est - 1).max(k_min);
        for k in lo..=(k_est + 1).max(lo).min(30) {
            let k = k as u32;
            let cost: u64 = res.iter().map(|&r| ((zigzag(r) >> k) as u64) + 1 + k as u64).sum();
            if cost < best_cost {
                best_cost = cost;
                best_k = k;
            }
        }
        w.put(best_k, 5);
        if best_k == ESCAPE {
            let width = res.iter().map(|&r| bits_signed(r)).max().unwrap_or(1).max(1);
            w.put(width, 5);
            for &r in res {
                w.put(r as u32, width);
            }
        } else {
            for &r in res {
                let u = zigzag(r);
                w.put_unary(u >> best_k);
                w.put(u, best_k);
            }
        }
    }
    fn ref_encode(samples: &[i16], out: &mut Vec<u8>) {
        let frames = samples.len() / CHANNELS;
        let mut w = BitWriter::new(out);
        for c in 0..CHANNELS {
            let x: Vec<i32> = (0..frames).map(|f| samples[f * CHANNELS + c] as i32).collect();
            let mut best = (0usize, u64::MAX);
            for order in 0..=3usize.min(frames) {
                let s: u64 = (order..frames).map(|n| (x[n] - predict(order, &x, n)).unsigned_abs() as u64).sum();
                if s < best.1 {
                    best = (order, s);
                }
            }
            let order = best.0;
            w.put(order as u32, 2);
            for &v in &x[..order] {
                w.put(v as u32, 16);
            }
            let residuals: Vec<i32> = (order..frames).map(|n| x[n] - predict(order, &x, n)).collect();
            for part in residuals.chunks(PARTITION) {
                ref_partition(&mut w, part);
            }
        }
        w.finish();
    }

    #[test]
    fn byte_exact_with_reference_encoder() {
        let mut rng = Rng(0xfeed_beef);
        let mut cases: Vec<Vec<i16>> = Vec::new();
        for frames in [0usize, 1, 2, 3, 4, 5, 255, 256, 257, 259, 2400, 4800] {
            for kind in 0..6 {
                let mut d = crate::halfband::Decimator::new();
                let raw: Vec<i16> = (0..frames * 2 * CHANNELS)
                    .map(|i| match kind {
                        0 => (rng.gauss() * 3.0) as i16,
                        1 => (rng.gauss() * 900.0) as i16,
                        2 => rng.next() as i16,
                        3 => if (i / CHANNELS / 5) % 2 == 0 { i16::MAX } else { i16::MIN },
                        4 => if i % 997 == 0 { i16::MIN } else { (rng.gauss() * 2.0) as i16 },
                        _ => -20_000 + (rng.gauss() * 4.0) as i16,
                    })
                    .collect();
                let mut s = Vec::new();
                d.process(&raw, &mut s); // includes the start-up step
                s.truncate(frames * CHANNELS);
                s.resize(frames * CHANNELS, 0);
                cases.push(s);
            }
        }
        for s in &cases {
            let (mut a, mut b) = (Vec::new(), Vec::new());
            ref_encode(s, &mut a);
            encode(s, &mut b, &mut Vec::new());
            assert_eq!(a, b, "{} frames", s.len() / CHANNELS);
        }
    }

    /// A unary run of 63 ones ending on the last bit of a full 64-bit reader
    /// window (the stream the E7 produced at every epoch start, 2026-12-01).
    #[test]
    fn unary_run_filling_the_reader_window() {
        let frames = 4;
        let mut enc = Vec::new();
        let mut w = BitWriter::new(&mut enc);
        // Channel 0: order 0, k = 0, then quotients 56 (ends at bit 64 of the
        // first window: 2 + 5 + 57) and 63 (exactly fills the next window).
        w.put(0, 2);
        w.put(0, 5);
        for q in [56, 63, 0, 0] {
            w.put_unary(q);
        }
        for _ in 1..CHANNELS {
            w.put(0, 2);
            w.put(0, 5);
            for _ in 0..frames {
                w.put_unary(0);
            }
        }
        w.finish();
        let mut dec = Vec::new();
        decode(&enc, frames, &mut dec).expect("decode");
        let ch0: Vec<i16> = dec.iter().step_by(CHANNELS).cloned().collect();
        assert_eq!(ch0, vec![unzigzag(56) as i16, unzigzag(63) as i16, 0, 0]);
        assert!(dec.iter().enumerate().all(|(i, &v)| i % CHANNELS == 0 || v == 0));
    }

    /// Step transients (halfband start-up from zero history to a DC level, as
    /// at every capture epoch start) round-trip, and the encoder keeps every
    /// unary run within MAX_ENCODED_QUOTIENT.
    #[test]
    fn step_transients_roundtrip_with_bounded_runs() {
        let mut rng = Rng(5);
        for dc in [i16::MIN, -20_000, -3000, -300, 0, 450, 12_000, i16::MAX] {
            let mut d = crate::halfband::Decimator::new();
            let input: Vec<i16> = (0..4800 * CHANNELS)
                .map(|i| (dc as f64 + if i % CHANNELS == 3 { 0.0 } else { rng.gauss() * 8.0 }).round().clamp(-32768.0, 32767.0) as i16)
                .collect();
            let mut s = Vec::new();
            d.process(&input, &mut s);
            for frames in [1usize, 2, 3, 4, 63, 64, 255, 256, 257, 2400] {
                let s = &s[..frames * CHANNELS];
                let mut enc = Vec::new();
                encode(s, &mut enc, &mut Vec::new());
                let (mut dec, mut max_q) = (Vec::new(), 0);
                decode_inner(&enc, frames, &mut dec, &mut max_q).unwrap_or_else(|e| panic!("dc {dc} frames {frames}: {e}"));
                assert_eq!(dec, s, "dc {dc} frames {frames}");
                assert!(max_q <= MAX_ENCODED_QUOTIENT, "dc {dc} frames {frames}: run {max_q}");
            }
        }
        // Isolated clicks in near-silence: large outliers in a small-k partition.
        let mut s = vec![0i16; 2400 * CHANNELS];
        for (i, v) in s.iter_mut().enumerate() {
            *v = (rng.gauss() * 2.0).round() as i16;
            if i % 997 == 0 {
                *v = if i % 2 == 0 { 9000 } else { -32768 };
            }
        }
        let mut enc = Vec::new();
        encode(&s, &mut enc, &mut Vec::new());
        let (mut dec, mut max_q) = (Vec::new(), 0);
        decode_inner(&enc, 2400, &mut dec, &mut max_q).expect("decode");
        assert_eq!(dec, s);
        assert!(max_q <= MAX_ENCODED_QUOTIENT);
    }

    #[test]
    fn corrupt_input_errors_not_panics() {
        let mut rng = Rng(7);
        let s: Vec<i16> = (0..512 * CHANNELS).map(|_| (rng.gauss() * 30.0) as i16).collect();
        let mut enc = Vec::new();
        encode(&s, &mut enc, &mut Vec::new());
        for cut in [0, 1, enc.len() / 2, enc.len() - 1] {
            let mut dec = Vec::new();
            assert!(decode(&enc[..cut], 512, &mut dec).is_err());
        }
        for i in 0..200 {
            let mut bad = enc.clone();
            let idx = (rng.next() as usize) % bad.len();
            bad[idx] ^= 1 << (i % 8);
            let mut dec = Vec::new();
            let _ = decode(&bad, 512, &mut dec); // must not panic
        }
        let ones = vec![0xFFu8; 4096];
        let mut dec = Vec::new();
        assert!(decode(&ones, 512, &mut dec).is_err());
    }
}
