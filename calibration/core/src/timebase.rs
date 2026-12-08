//! Mapping from a stream's frame counter to wall-clock microseconds.
//!
//! Each packet reports (last frame index, timestamp taken when the DMA read
//! holding that frame returned). Stamps are late by a non-negative, jittery
//! latency (DMA descriptor granularity 2.7 ms plus scheduling), so the offset
//! is the *lower envelope* of (stamp - frame * period), and the period is
//! fitted over a long baseline (the PDM clock's ppm error). The same code maps
//! device SNTP time (preferred) or, if the device is not synced, server
//! receive time (upload latency is again a non-negative delay).

use std::collections::VecDeque;

#[derive(Clone, Debug)]
pub struct TimeBase {
    pub nominal_rate: f64,
    points: VecDeque<(f64, f64)>,
    period_us: f64,
    offset_us: f64,
    pub synced: bool,
}

const KEEP: usize = 4000;

impl TimeBase {
    pub fn new(rate: f64, synced: bool) -> Self {
        Self { nominal_rate: rate, points: VecDeque::new(), period_us: 1e6 / rate, offset_us: f64::NAN, synced }
    }

    pub fn len(&self) -> usize {
        self.points.len()
    }
    pub fn is_empty(&self) -> bool {
        self.points.is_empty()
    }

    /// Add an observation: `frame_end` (exclusive end frame) was available at `stamp_us`.
    pub fn add(&mut self, frame_end: u64, stamp_us: f64) {
        self.points.push_back((frame_end as f64, stamp_us));
        while self.points.len() > KEEP {
            self.points.pop_front();
        }
        self.refit();
    }

    fn refit(&mut self) {
        let n = self.points.len();
        let (f0, t0) = self.points[0];
        let (f1, t1) = self.points[n - 1];
        let mut period = 1e6 / self.nominal_rate;
        if f1 - f0 > 20.0 * self.nominal_rate && n >= 20 {
            // Least squares on lower-envelope points: take per-chunk minima.
            let chunks = 20usize;
            let mut pts = Vec::new();
            for c in 0..chunks {
                let lo = c * n / chunks;
                let hi = ((c + 1) * n / chunks).max(lo + 1);
                let best = (lo..hi)
                    .map(|i| self.points[i])
                    .min_by(|a, b| (a.1 - a.0 * period).partial_cmp(&(b.1 - b.0 * period)).unwrap())
                    .unwrap();
                pts.push(best);
            }
            let mf = pts.iter().map(|p| p.0).sum::<f64>() / pts.len() as f64;
            let mt = pts.iter().map(|p| p.1).sum::<f64>() / pts.len() as f64;
            let sff: f64 = pts.iter().map(|p| (p.0 - mf).powi(2)).sum();
            let sft: f64 = pts.iter().map(|p| (p.0 - mf) * (p.1 - mt)).sum();
            let fitted = sft / sff;
            // Accept only plausible clock errors (+-500 ppm).
            if (fitted / period - 1.0).abs() < 5e-4 {
                period = fitted;
            }
        }
        let _ = (t0, t1);
        self.period_us = period;
        // Lower envelope over the most recent points (robust to a stale start).
        let recent = self.points.len().min(600);
        self.offset_us = self
            .points
            .iter()
            .rev()
            .take(recent)
            .map(|&(f, t)| t - f * period)
            .fold(f64::INFINITY, f64::min);
    }

    pub fn ready(&self) -> bool {
        self.offset_us.is_finite()
    }
    pub fn frame_to_us(&self, frame: f64) -> f64 {
        self.offset_us + frame * self.period_us
    }
    pub fn us_to_frame(&self, us: f64) -> f64 {
        (us - self.offset_us) / self.period_us
    }
    pub fn rate_ppm(&self) -> f64 {
        (1e6 / self.period_us / self.nominal_rate - 1.0) * 1e6
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn lower_envelope_and_drift() {
        let rate = 24_000.0;
        let true_rate = rate * (1.0 + 40e-6);
        let mut tb = TimeBase::new(rate, true);
        let t_start = 1.7e15;
        let mut seed = 1u32;
        for k in 0..1200u64 {
            let frame_end = (k + 1) * 2400;
            seed = seed.wrapping_mul(1_103_515_245).wrapping_add(12345);
            let lat = 300.0 + ((seed >> 8) % 6000) as f64; // 0.3..6.3 ms late
            tb.add(frame_end, t_start + frame_end as f64 / true_rate * 1e6 + lat);
        }
        let f = 2_000_000.0;
        let err = tb.frame_to_us(f) - (t_start + f / true_rate * 1e6);
        assert!(err > 0.0 && err < 1500.0, "err {err}");
        assert!((tb.rate_ppm() - 40.0).abs() < 15.0, "ppm {}", tb.rate_ppm());
    }
}
