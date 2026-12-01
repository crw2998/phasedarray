//! Calibration calls. The phone web app (`web/app.js`, `callSample`) evaluates
//! the same continuous-time formulas at its AudioContext rate; the server
//! evaluates them at the stream rate for matched-filter detection. Keep the two
//! implementations identical (tests/web_parity checks constants).

use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum CallSpec {
    /// Linear up-chirp from `f0` to `f1` Hz over `dur` seconds.
    Chirp { f0: f64, f1: f64, dur: f64 },
    /// Pseudo-noise: 64 equal-amplitude sines spread over `f0..f1` with
    /// phases and jitter from mulberry32(`seed`).
    Noise { f0: f64, f1: f64, dur: f64, seed: u32 },
}

pub const NOISE_TONES: usize = 64;

impl Default for CallSpec {
    fn default() -> Self {
        CallSpec::Chirp { f0: 2000.0, f1: 10_000.0, dur: 0.05 }
    }
}

/// mulberry32, identical to the JS version in app.js.
pub struct Mulberry32(pub u32);
impl Mulberry32 {
    pub fn next_f64(&mut self) -> f64 {
        self.0 = self.0.wrapping_add(0x6D2B_79F5);
        let a = self.0;
        let mut t = (a ^ (a >> 15)).wrapping_mul(1 | a);
        t = (t.wrapping_add((t ^ (t >> 7)).wrapping_mul(61 | t))) ^ t;
        ((t ^ (t >> 14)) as f64) / 4_294_967_296.0
    }
}

impl CallSpec {
    pub fn band(&self) -> (f64, f64) {
        match *self {
            CallSpec::Chirp { f0, f1, .. } | CallSpec::Noise { f0, f1, .. } => (f0.min(f1), f0.max(f1)),
        }
    }
    pub fn duration(&self) -> f64 {
        match *self {
            CallSpec::Chirp { dur, .. } | CallSpec::Noise { dur, .. } => dur,
        }
    }

    /// Check limits: band inside 300 Hz..11 kHz (stream Nyquist 12 kHz), at
    /// least 1.5 kHz wide, 10..300 ms long.
    pub fn validate(&self) -> Result<(), String> {
        let (lo, hi) = self.band();
        let d = self.duration();
        if !(lo >= 300.0 && hi <= 11_000.0 && hi - lo >= 1500.0) {
            return Err(format!("band {lo}..{hi} Hz must be within 300..11000 Hz and >= 1.5 kHz wide"));
        }
        if !(0.01..=0.3).contains(&d) {
            return Err(format!("duration {d} s must be 0.01..0.3 s"));
        }
        Ok(())
    }

    fn taper(&self, t: f64) -> f64 {
        let d = self.duration();
        let edge = (0.2 * d).min(0.005);
        if t < 0.0 || t > d {
            0.0
        } else if t < edge {
            0.5 - 0.5 * (PI * t / edge).cos()
        } else if t > d - edge {
            0.5 - 0.5 * (PI * (d - t) / edge).cos()
        } else {
            1.0
        }
    }

    /// Tone table for the noise call: (frequency Hz, phase rad).
    pub fn noise_tones(f0: f64, f1: f64, seed: u32) -> Vec<(f64, f64)> {
        let mut rng = Mulberry32(seed);
        (0..NOISE_TONES)
            .map(|m| {
                let jitter = rng.next_f64() - 0.5;
                let phase = 2.0 * PI * rng.next_f64();
                (f0 + (f1 - f0) * (m as f64 + 0.5 + 0.8 * jitter) / NOISE_TONES as f64, phase)
            })
            .collect()
    }

    /// Unnormalised waveform at `t` seconds from the call start.
    pub fn sample(&self, t: f64, tones: &[(f64, f64)]) -> f64 {
        let w = self.taper(t);
        if w == 0.0 {
            return 0.0;
        }
        match *self {
            CallSpec::Chirp { f0, f1, dur } => w * (2.0 * PI * (f0 * t + 0.5 * (f1 - f0) / dur * t * t)).sin(),
            CallSpec::Noise { .. } => {
                w * tones.iter().map(|&(f, p)| (2.0 * PI * f * t + p).cos()).sum::<f64>() / (NOISE_TONES as f64).sqrt()
            }
        }
    }

    /// Samples at rate `fs`, starting at t = 0, normalised to peak 1.
    pub fn synth(&self, fs: f64) -> Vec<f64> {
        let tones = match *self {
            CallSpec::Noise { f0, f1, seed, .. } => Self::noise_tones(f0, f1, seed),
            _ => Vec::new(),
        };
        let n = (self.duration() * fs).ceil() as usize + 1;
        let mut v: Vec<f64> = (0..n).map(|i| self.sample(i as f64 / fs, &tones)).collect();
        let peak = v.iter().fold(0.0f64, |m, x| m.max(x.abs())).max(1e-12);
        v.iter_mut().for_each(|x| *x /= peak);
        v
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn mulberry_matches_js_reference() {
        // Reference values from the JS implementation (node: mulberry32(1)()).
        let mut r = Mulberry32(1);
        let a = r.next_f64();
        let b = r.next_f64();
        assert!((a - 0.6270739405881613).abs() < 1e-15, "{a}");
        assert!((b - 0.002735721180215478).abs() < 1e-15, "{b}");
    }
    #[test]
    fn synth_shapes() {
        let c = CallSpec::default();
        c.validate().unwrap();
        let s = c.synth(24_000.0);
        assert_eq!(s.len(), 1201);
        assert!(s[0].abs() < 1e-12);
        let n = CallSpec::Noise { f0: 2000.0, f1: 9000.0, dur: 0.06, seed: 7 };
        n.validate().unwrap();
        let s = n.synth(48_000.0);
        assert!((s.iter().fold(0.0f64, |m, x| m.max(x.abs())) - 1.0).abs() < 1e-12);
        assert!(CallSpec::Chirp { f0: 2000.0, f1: 15_000.0, dur: 0.05 }.validate().is_err());
    }
}
