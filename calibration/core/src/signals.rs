//! Calibration calls. The phone web app (`web/app.js`, `callSample`) evaluates
//! the same continuous-time formulas at its AudioContext rate; the server
//! evaluates them at the stream rate for matched-filter detection. Keep the two
//! implementations identical (`core/tests/web_parity.rs` runs app.js's synth
//! under node and compares it with [`CallSpec::synth`] sample by sample).
//!
//! Kinds:
//! * `chirp`: linear up-chirp (the recommended calibration call).
//! * `noise`: 64 random-phase tones over the band (every part of the call has
//!   the same expected spectrum).
//! * `sweeps`: `count` identical linear sweeps back to back, each with its own
//!   raised-cosine edges, so each part of 1 / `count` of the call has exactly
//!   the same spectrum (the Returns "Motion" analysis compares the first and
//!   last third of a call; with a chirp those are different bands).
//! * Realistic bird-like test calls (narrowband, not recommended for
//!   calibration): `bird_sweep` (smooth tonal glide), `sibilant` (tone with
//!   sinusoidal FM, phase-continuous), `whistle` (exponential glide with a
//!   gentle swell and an optional faint second harmonic outside the
//!   processing band), `warbler` (the sibilant's phase-continuous FM with a
//!   free start phase and up to 60 FM cycles: the dataset screen's
//!   randomized warbler calls, see `crate::dataset`).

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
    /// `count` identical linear sweeps `f0` -> `f1`, back to back, `dur` in
    /// total; each sweep has raised-cosine edges of min(10 % of a sweep, 2 ms).
    /// (A time-reversed last sweep, with the same magnitude spectrum, was
    /// tried: in a reverberant room it is worse, see README "Motion".)
    Sweeps { f0: f64, f1: f64, dur: f64, count: u32 },
    /// Smooth tonal glide `f0` -> `f1` (raised-cosine frequency trajectory:
    /// the glide starts and ends gently).
    BirdSweep { f0: f64, f1: f64, dur: f64 },
    /// Tone at `fc` with sinusoidal FM of +-`dev` Hz, `cycles` full cycles
    /// (up first) over `dur`; phase-continuous.
    Sibilant { fc: f64, dev: f64, cycles: f64, dur: f64 },
    /// Exponential glide `f0` -> `f1` with a gentle swell (0.6 + 0.4
    /// sin(pi t / dur)) and a second harmonic of relative amplitude
    /// `harmonic` (outside the processing band `f0..f1`).
    Whistle { f0: f64, f1: f64, dur: f64, harmonic: f64 },
    /// Tone at `fc` with sinusoidal FM of +-`dev` Hz, `cycles` full cycles
    /// over `dur`, starting at FM phase `phase` (rad): instantaneous
    /// frequency fc + dev sin(2 pi cycles t / dur + phase); phase-continuous.
    /// With `phase` = 0 it is the `sibilant` waveform. Its band follows
    /// Carson's rule, fc +- (dev + cycles / dur): at fast FM (50 cycles in
    /// 75 ms = 667 Hz) the energy sits in sidebands spaced by the FM rate.
    Warbler { fc: f64, dev: f64, cycles: f64, dur: f64, phase: f64 },
}

pub const NOISE_TONES: usize = 64;
/// Longest raised-cosine edge of each sweep of a `sweeps` call, s.
pub const SWEEP_EDGE_S: f64 = 0.002;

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

/// Raised-cosine edges of length `edge` at both ends of `0..d`.
fn edges(t: f64, d: f64, edge: f64) -> f64 {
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

impl CallSpec {
    /// The calls offered in the app (`web/app.js` `makeCall`), by name; the
    /// noise calls get a fixed seed here (the phone draws a random one).
    pub fn preset(name: &str) -> Option<CallSpec> {
        Some(match name {
            "chirp" => CallSpec::default(),
            "wide" => CallSpec::Chirp { f0: 1000.0, f1: 11_000.0, dur: 0.06 },
            "low" => CallSpec::Chirp { f0: 1000.0, f1: 8000.0, dur: 0.08 },
            "noise" => CallSpec::Noise { f0: 2000.0, f1: 10_000.0, dur: 0.06, seed: 7 },
            "chirp90" => CallSpec::Chirp { f0: 2000.0, f1: 10_000.0, dur: 0.09 },
            "chirp150" => CallSpec::Chirp { f0: 2000.0, f1: 10_000.0, dur: 0.15 },
            "noise90" => CallSpec::Noise { f0: 2000.0, f1: 10_000.0, dur: 0.09, seed: 7 },
            "noise150" => CallSpec::Noise { f0: 2000.0, f1: 10_000.0, dur: 0.15, seed: 7 },
            "motion60" => CallSpec::Sweeps { f0: 2000.0, f1: 10_000.0, dur: 0.06, count: 3 },
            "motion90" => CallSpec::Sweeps { f0: 2000.0, f1: 10_000.0, dur: 0.09, count: 3 },
            "motion150" => CallSpec::Sweeps { f0: 2000.0, f1: 10_000.0, dur: 0.15, count: 3 },
            "bird" => CallSpec::BirdSweep { f0: 5000.0, f1: 7000.0, dur: 0.08 },
            "sibilant" => CallSpec::Sibilant { fc: 6000.0, dev: 750.0, cycles: 4.0, dur: 0.1 },
            "thrush" => CallSpec::Whistle { f0: 2000.0, f1: 3500.0, dur: 0.25, harmonic: 0.1 },
            _ => return None,
        })
    }

    /// The band the processing uses (matched filter, pulse compression).
    pub fn band(&self) -> (f64, f64) {
        match *self {
            CallSpec::Chirp { f0, f1, .. } | CallSpec::Noise { f0, f1, .. } | CallSpec::Sweeps { f0, f1, .. } | CallSpec::BirdSweep { f0, f1, .. } | CallSpec::Whistle { f0, f1, .. } => {
                (f0.min(f1), f0.max(f1))
            }
            CallSpec::Sibilant { fc, dev, .. } => (fc - dev.abs(), fc + dev.abs()),
            CallSpec::Warbler { fc, dev, cycles, dur, .. } => {
                let h = dev.abs() + cycles.abs() / dur.max(1e-6);
                (fc - h, fc + h)
            }
        }
    }

    pub fn duration(&self) -> f64 {
        match *self {
            CallSpec::Chirp { dur, .. } | CallSpec::Noise { dur, .. } | CallSpec::Sweeps { dur, .. } | CallSpec::BirdSweep { dur, .. } | CallSpec::Sibilant { dur, .. } | CallSpec::Whistle { dur, .. } | CallSpec::Warbler { dur, .. } => dur,
        }
    }

    /// Short label for logs and the motion analysis.
    pub fn label(&self) -> String {
        let (lo, hi) = self.band();
        let ms = (self.duration() * 1000.0).round();
        let khz = |f: f64| format!("{}", (f / 100.0).round() / 10.0);
        match self {
            CallSpec::Chirp { .. } => format!("chirp {}-{} kHz {ms} ms", khz(lo), khz(hi)),
            CallSpec::Noise { .. } => format!("noise {}-{} kHz {ms} ms", khz(lo), khz(hi)),
            CallSpec::Sweeps { count, .. } => format!("{count} sweeps {}-{} kHz {ms} ms", khz(lo), khz(hi)),
            CallSpec::BirdSweep { .. } => format!("bird sweep {}-{} kHz {ms} ms", khz(lo), khz(hi)),
            CallSpec::Sibilant { cycles, .. } => format!("sibilant {}-{} kHz {cycles} FM cycles {ms} ms", khz(lo), khz(hi)),
            CallSpec::Whistle { .. } => format!("whistle {}-{} kHz {ms} ms", khz(lo), khz(hi)),
            CallSpec::Warbler { fc, dev, cycles, .. } => format!("warbler {} kHz +-{} Hz {} FM cycles {ms} ms", khz(*fc), dev.round(), (cycles * 10.0).round() / 10.0),
        }
    }

    /// The same call up to the noise seed (the bias calibration of the motion
    /// analysis groups probes by this).
    pub fn signature(&self) -> String {
        match self {
            CallSpec::Noise { f0, f1, dur, .. } => format!("noise:{f0}:{f1}:{dur}"),
            other => format!("{other:?}"),
        }
    }

    /// Check limits: band inside 300 Hz..11 kHz (stream Nyquist 12 kHz), at
    /// least 1.5 kHz wide, 10..300 ms long; sweeps 1..8 of at least 10 ms;
    /// FM 1..20 cycles (sibilant), 1..60 (warbler); a harmonic of at most 0.5
    /// below 11 kHz.
    pub fn validate(&self) -> Result<(), String> {
        let (lo, hi) = self.band();
        let d = self.duration();
        if !(lo >= 300.0 && hi <= 11_000.0 && hi - lo >= 1500.0 - 1e-9) {
            return Err(format!("band {lo}..{hi} Hz must be within 300..11000 Hz and >= 1.5 kHz wide"));
        }
        if !(0.01..=0.3).contains(&d) {
            return Err(format!("duration {d} s must be 0.01..0.3 s"));
        }
        match *self {
            CallSpec::Sweeps { count, dur, .. } => {
                if !(1..=8).contains(&count) || dur / (count as f64) < 0.01 {
                    return Err(format!("{count} sweeps in {dur} s: need 1..8 sweeps of at least 10 ms"));
                }
            }
            CallSpec::Sibilant { cycles, .. } => {
                if !(1.0..=20.0).contains(&cycles) {
                    return Err(format!("{cycles} FM cycles: need 1..20"));
                }
            }
            CallSpec::Warbler { cycles, dev, phase, .. } => {
                if !(1.0..=60.0).contains(&cycles) || !(dev > 0.0) || !phase.is_finite() {
                    return Err(format!("warbler: {cycles} FM cycles (need 1..60), deviation {dev} Hz (> 0), phase {phase}"));
                }
            }
            CallSpec::Whistle { f0, f1, harmonic, .. } => {
                if !(0.0..=0.5).contains(&harmonic) || (harmonic > 0.0 && 2.0 * f0.max(f1) > 11_000.0) {
                    return Err(format!("harmonic {harmonic}: need 0..0.5 and below 11 kHz"));
                }
            }
            _ => {}
        }
        Ok(())
    }

    /// Amplitude envelope (edge tapers; per sweep for `sweeps`; the swell of `whistle`).
    fn envelope(&self, t: f64) -> f64 {
        let d = self.duration();
        match *self {
            CallSpec::Sweeps { count, .. } => {
                if t < 0.0 || t > d {
                    return 0.0;
                }
                let ts = d / count as f64;
                let i = ((t / ts).floor() as i64).clamp(0, count as i64 - 1) as f64;
                edges(t - i * ts, ts, (0.1 * ts).min(SWEEP_EDGE_S))
            }
            CallSpec::Whistle { .. } => {
                let w = edges(t, d, (0.2 * d).min(0.005));
                if w == 0.0 {
                    0.0
                } else {
                    w * (0.6 + 0.4 * (PI * t / d).sin())
                }
            }
            _ => edges(t, d, (0.2 * d).min(0.005)),
        }
    }

    /// Instantaneous frequency at `t` s from the call start (`None` for noise).
    pub fn inst_freq(&self, t: f64) -> Option<f64> {
        let d = self.duration();
        let t = t.clamp(0.0, d);
        Some(match *self {
            CallSpec::Chirp { f0, f1, dur } => f0 + (f1 - f0) * t / dur,
            CallSpec::Noise { .. } => return None,
            CallSpec::Sweeps { f0, f1, dur, count } => {
                let ts = dur / count as f64;
                let i = ((t / ts).floor()).clamp(0.0, count as f64 - 1.0);
                f0 + (f1 - f0) * (t - i * ts) / ts
            }
            CallSpec::BirdSweep { f0, f1, dur } => f0 + (f1 - f0) * 0.5 * (1.0 - (PI * t / dur).cos()),
            CallSpec::Sibilant { fc, dev, cycles, dur } => fc + dev * (2.0 * PI * cycles * t / dur).sin(),
            CallSpec::Warbler { fc, dev, cycles, dur, phase } => fc + dev * (2.0 * PI * cycles * t / dur + phase).sin(),
            CallSpec::Whistle { f0, f1, dur, .. } => f0 * (f1 / f0).powf(t / dur),
        })
    }

    /// Frequency range the call sweeps over `t0..t1` s from its start (the
    /// whole band for noise; a harmonic is not counted).
    pub fn inst_band(&self, t0: f64, t1: f64) -> (f64, f64) {
        if self.inst_freq(0.0).is_none() {
            return self.band();
        }
        let n = 400;
        let (mut lo, mut hi) = (f64::INFINITY, f64::NEG_INFINITY);
        // The interval is half-open at its end: a sweep boundary at t1 belongs to the next sweep.
        let t1 = t1 - 1e-9 * (t1 - t0).max(1e-6);
        let mut ts: Vec<f64> = (0..=n).map(|i| t0 + (t1 - t0) * i as f64 / n as f64).collect();
        if let CallSpec::Sweeps { dur, count, .. } = *self {
            // Each sweep's first and last instant inside the interval.
            for i in 0..=count {
                let b = dur * i as f64 / count as f64;
                for t in [b, b - 1e-9] {
                    if t >= t0 && t <= t1 {
                        ts.push(t);
                    }
                }
            }
        }
        for t in ts {
            let f = self.inst_freq(t).unwrap();
            lo = lo.min(f);
            hi = hi.max(f);
        }
        (lo, hi)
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
        let w = self.envelope(t);
        if w == 0.0 {
            return 0.0;
        }
        match *self {
            CallSpec::Chirp { f0, f1, dur } => w * (2.0 * PI * (f0 * t + 0.5 * (f1 - f0) / dur * t * t)).sin(),
            CallSpec::Noise { .. } => w * tones.iter().map(|&(f, p)| (2.0 * PI * f * t + p).cos()).sum::<f64>() / (NOISE_TONES as f64).sqrt(),
            CallSpec::Sweeps { f0, f1, dur, count } => {
                let ts = dur / count as f64;
                let i = ((t / ts).floor()).clamp(0.0, count as f64 - 1.0);
                let tau = t - i * ts;
                w * (2.0 * PI * (f0 * tau + 0.5 * (f1 - f0) / ts * tau * tau)).sin()
            }
            CallSpec::BirdSweep { f0, f1, dur } => {
                // Phase of f0 + (f1 - f0) (1 - cos(pi t / dur)) / 2.
                let ph = f0 * t + (f1 - f0) * 0.5 * (t - dur / PI * (PI * t / dur).sin());
                w * (2.0 * PI * ph).sin()
            }
            CallSpec::Sibilant { fc, dev, cycles, dur } => {
                // Phase of fc + dev sin(2 pi cycles t / dur), zero at t = 0.
                let k = 2.0 * PI * cycles / dur;
                let ph = fc * t + dev / k * (1.0 - (k * t).cos());
                w * (2.0 * PI * ph).sin()
            }
            CallSpec::Warbler { fc, dev, cycles, dur, phase } => {
                // Phase of fc + dev sin(k t + phase), zero at t = 0.
                let k = 2.0 * PI * cycles / dur;
                let ph = fc * t + dev / k * (phase.cos() - (k * t + phase).cos());
                w * (2.0 * PI * ph).sin()
            }
            CallSpec::Whistle { f0, f1, dur, harmonic } => {
                // Phase of f0 (f1 / f0)^(t / dur).
                let g = (f1 / f0).ln() / dur;
                let ph = 2.0 * PI * f0 * ((g * t).exp() - 1.0) / g;
                w * (ph.sin() + harmonic * (2.0 * ph).sin())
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

    /// Band energy fractions of a waveform: share of the energy below `f`.
    fn spectrum(x: &[f64], fs: f64) -> Vec<(f64, f64)> {
        let n = crate::dsp::next_pow2(x.len() * 2);
        let mut p = rustfft::FftPlanner::new();
        let s = crate::dsp::fft_real(&mut p, x, n);
        (1..n / 2).map(|k| (k as f64 * fs / n as f64, s[k].norm_sqr())).collect()
    }

    /// Every new call validates, stays within its band (no clicks: tapered
    /// edges, phase-continuous FM), and `band()`/`inst_band` describe it.
    #[test]
    fn new_calls_band_and_edges() {
        let fs = 48_000.0;
        for name in ["motion60", "motion90", "motion150", "bird", "sibilant", "thrush", "chirp150", "noise150"] {
            let c = CallSpec::preset(name).unwrap();
            c.validate().unwrap_or_else(|e| panic!("{name}: {e}"));
            let s = c.synth(fs);
            assert!(s[0].abs() < 1e-9 && s[s.len() - 1].abs() < 1e-6, "{name}: edges {} {}", s[0], s[s.len() - 1]);
            // Sample-to-sample steps stay below what the highest frequency allows (no clicks).
            let (lo, hi) = c.band();
            let fmax = if let CallSpec::Whistle { harmonic, .. } = c { if harmonic > 0.0 { 2.0 * hi } else { hi } } else { hi };
            let step = s.windows(2).map(|w| (w[1] - w[0]).abs()).fold(0.0, f64::max);
            assert!(matches!(c, CallSpec::Noise { .. }) || step <= 2.0 * PI * fmax / fs * 1.25 + 1e-9, "{name}: step {step}");
            // >= 97 % of the energy within the band (+- 500 Hz), not counting a harmonic.
            let sp = spectrum(&s, fs);
            let tot: f64 = sp.iter().map(|x| x.1).sum();
            let inb: f64 = sp.iter().filter(|x| x.0 > lo - 500.0 && x.0 < hi + 500.0).map(|x| x.1).sum();
            let harm: f64 = sp.iter().filter(|x| x.0 > 2.0 * lo - 500.0 && x.0 < 2.0 * hi + 500.0 && x.0 > hi + 500.0).map(|x| x.1).sum();
            assert!((inb + harm) / tot > 0.97, "{name}: in band {:.3}", (inb + harm) / tot);
            let (a, b) = c.inst_band(0.0, c.duration());
            assert!((a - lo).abs() < 5.0 && (b - hi).abs() < 5.0, "{name}: inst band {a}..{b} vs {lo}..{hi}");
        }
        // The sibilant's FM: 5.25..6.75 kHz, 4 cycles in 100 ms.
        let c = CallSpec::preset("sibilant").unwrap();
        assert_eq!(c.band(), (5250.0, 6750.0));
        assert!((c.inst_freq(0.00625).unwrap() - 6750.0).abs() < 1e-6);
        assert!((c.inst_freq(0.01875).unwrap() - 5250.0).abs() < 1e-6);
        // The whistle glides exponentially 2 -> 3.5 kHz in 250 ms.
        let w = CallSpec::preset("thrush").unwrap();
        assert!((w.inst_freq(0.125).unwrap() - (2000.0f64 * 3500.0).sqrt()).abs() < 1e-6);
        assert_eq!(w.duration(), 0.25);
    }

    /// The dataset screen's parameterised calls: warblers over the whole
    /// range of FM cycles and start phases, thrush whistles at any mean pitch
    /// of their window. All validate, have click-free edges, keep >= 97 % of
    /// their energy within the band (+- 500 Hz; Carson's rule for the
    /// warbler), and a warbler with phase 0 is the sibilant.
    #[test]
    fn warbler_and_thrush_parameters() {
        let fs = 48_000.0;
        let tones = Vec::new();
        let sib = CallSpec::Sibilant { fc: 6000.0, dev: 750.0, cycles: 4.0, dur: 0.1 };
        let w0 = CallSpec::Warbler { fc: 6000.0, dev: 750.0, cycles: 4.0, dur: 0.1, phase: 0.0 };
        for i in 0..4800 {
            let t = i as f64 / fs;
            assert!((sib.sample(t, &tones) - w0.sample(t, &tones)).abs() < 1e-12);
        }
        let mut calls = Vec::new();
        for &(fc, cycles, phase) in &[(5250.0, 3.0, 0.0), (6750.0, 50.0, 5.9), (6000.0, 12.25, 2.0), (5600.0, 33.0, 4.4), (6400.0, 3.7, 1.1)] {
            calls.push(CallSpec::Warbler { fc, dev: 750.0, cycles, dur: 0.075, phase });
        }
        for c in [2000.0, 2750.0, 3500.0] {
            calls.push(CallSpec::Whistle { f0: c - 750.0, f1: c + 750.0, dur: 0.25, harmonic: 0.1 });
        }
        for c in &calls {
            c.validate().unwrap_or_else(|e| panic!("{c:?}: {e}"));
            let s = c.synth(fs);
            assert!(s[0].abs() < 1e-9 && s[s.len() - 1].abs() < 1e-6, "{c:?}: edges");
            let (lo, hi) = c.band();
            let fmax = if matches!(c, CallSpec::Whistle { .. }) { 2.0 * hi } else { hi };
            let step = s.windows(2).map(|w| (w[1] - w[0]).abs()).fold(0.0, f64::max);
            assert!(step <= 2.0 * PI * fmax / fs * 1.25 + 1e-9, "{c:?}: step {step}");
            let sp = spectrum(&s, fs);
            let tot: f64 = sp.iter().map(|x| x.1).sum();
            let inb: f64 = sp.iter().filter(|x| x.0 > lo - 500.0 && x.0 < hi + 500.0).map(|x| x.1).sum();
            let harm: f64 = sp.iter().filter(|x| x.0 > 2.0 * lo - 500.0 && x.0 < 2.0 * hi + 500.0 && x.0 > hi + 500.0).map(|x| x.1).sum();
            assert!((inb + harm) / tot > 0.97, "{c:?}: in band {:.3}", (inb + harm) / tot);
            if let CallSpec::Warbler { fc, dev, cycles, dur, phase } = *c {
                assert!((c.inst_freq(0.0).unwrap() - (fc + dev * phase.sin())).abs() < 1e-9);
                assert!((hi - lo - 2.0 * (dev + cycles / dur)).abs() < 1e-9);
                assert!(c.label().starts_with("warbler"), "{}", c.label());
            }
        }
        // Limits: up to 60 FM cycles.
        assert!(CallSpec::Warbler { fc: 6000.0, dev: 750.0, cycles: 61.0, dur: 0.075, phase: 0.0 }.validate().is_err());
        assert!(CallSpec::Warbler { fc: 6000.0, dev: 750.0, cycles: 0.5, dur: 0.075, phase: 0.0 }.validate().is_err());
    }

    /// Each third of the 3-sweep call is the same waveform (same spectrum);
    /// a chirp's thirds are three different bands.
    #[test]
    fn sweep_thirds_are_identical() {
        let fs = 24_000.0;
        let c = CallSpec::Sweeps { f0: 2000.0, f1: 10_000.0, dur: 0.06, count: 3 };
        let tones = Vec::new();
        for i in 0..480 {
            let t = i as f64 / fs;
            let a = c.sample(t, &tones);
            assert!((a - c.sample(t + 0.02, &tones)).abs() < 1e-9 && (a - c.sample(t + 0.04, &tones)).abs() < 1e-9, "t {t}");
        }
        for (a, b) in [c.inst_band(0.0, 0.02), c.inst_band(0.04, 0.06)] {
            assert!((a - 2000.0).abs() < 1.0 && (b - 10_000.0).abs() < 1.0, "{a}..{b}");
        }
        let ch = CallSpec::Chirp { f0: 2000.0, f1: 10_000.0, dur: 0.06 };
        let (a, b) = ch.inst_band(0.0, 0.02);
        assert!((a - 2000.0).abs() < 1e-9 && (b - 4666.67).abs() < 0.01);
    }
}
