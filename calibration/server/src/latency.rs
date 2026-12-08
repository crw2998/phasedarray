//! Rolling statistics for the latency diagnostics: packet age, detection
//! latency, level-push cadence.

use serde::Serialize;
use std::collections::VecDeque;

/// Samples (time us, value) of the last `span_us`, at most `cap` of them.
pub struct Rolling {
    span_us: f64,
    cap: usize,
    v: VecDeque<(f64, f64)>,
}

#[derive(Serialize, Clone, Debug, PartialEq)]
pub struct Stats {
    pub n: usize,
    pub min: f64,
    pub p50: f64,
    pub p90: f64,
    pub max: f64,
    pub last: f64,
}

impl Rolling {
    pub fn new(span_s: f64, cap: usize) -> Self {
        Self { span_us: span_s * 1e6, cap, v: VecDeque::new() }
    }

    pub fn push(&mut self, t_us: f64, x: f64) {
        if !x.is_finite() {
            return;
        }
        if self.v.len() == self.cap {
            self.v.pop_front();
        }
        self.v.push_back((t_us, x));
        self.prune(t_us);
    }

    fn prune(&mut self, now_us: f64) {
        while self.v.front().is_some_and(|s| now_us - s.0 > self.span_us) {
            self.v.pop_front();
        }
    }

    fn live(&self, now_us: f64) -> impl Iterator<Item = &(f64, f64)> {
        self.v.iter().filter(move |s| now_us - s.0 <= self.span_us)
    }

    /// Nearest-rank percentiles of the samples within the span; values rounded to 0.1.
    pub fn stats(&self, now_us: f64) -> Option<Stats> {
        let mut xs: Vec<f64> = self.live(now_us).map(|s| s.1).collect();
        let last = self.live(now_us).last()?.1;
        xs.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let q = |p: f64| xs[((xs.len() - 1) as f64 * p).round() as usize];
        let r = |x: f64| (x * 10.0).round() / 10.0;
        Some(Stats { n: xs.len(), min: r(xs[0]), p50: r(q(0.5)), p90: r(q(0.9)), max: r(xs[xs.len() - 1]), last: r(last) })
    }

    /// Events per second within the span, from the first to the last sample
    /// (None with fewer than 2).
    pub fn rate_hz(&self, now_us: f64) -> Option<f64> {
        let mut it = self.live(now_us);
        let first = it.next()?.0;
        let (n, last) = it.fold((1usize, first), |(n, _), s| (n + 1, s.0));
        (n >= 2 && last > first).then(|| (n - 1) as f64 / ((last - first) / 1e6))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn percentiles_span_and_rate() {
        let mut r = Rolling::new(10.0, 1000);
        let t0 = 1e15;
        for i in 0..100 {
            r.push(t0 + i as f64 * 50_000.0, i as f64);
        }
        let s = r.stats(t0 + 99.0 * 50_000.0).unwrap();
        assert_eq!((s.n, s.p50, s.p90, s.max, s.last), (100, 50.0, 89.0, 99.0, 99.0));
        assert!((r.rate_hz(t0 + 99.0 * 50_000.0).unwrap() - 20.0).abs() < 1e-9);
        // Old samples leave the span (10 s).
        let s = r.stats(t0 + 14e6).unwrap();
        assert_eq!(s.n, 100 - 80);
        assert!(r.stats(t0 + 30e6).is_none());
        // Capacity bound.
        let mut c = Rolling::new(100.0, 3);
        for i in 0..10 {
            c.push(t0 + i as f64, i as f64);
        }
        assert_eq!(c.stats(t0 + 10.0).unwrap().n, 3);
    }
}
