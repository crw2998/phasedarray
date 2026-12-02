//! FFT helpers, GCC-PHAT with exact sub-sample peak refinement, and the
//! multichannel matched-filter detector.

use rustfft::{num_complex::Complex64, FftPlanner};
use std::f64::consts::PI;

pub fn next_pow2(n: usize) -> usize {
    n.max(2).next_power_of_two()
}

pub fn fft_real(planner: &mut FftPlanner<f64>, x: &[f64], n: usize) -> Vec<Complex64> {
    let mut buf: Vec<Complex64> = x.iter().map(|&v| Complex64::new(v, 0.0)).collect();
    buf.resize(n, Complex64::new(0.0, 0.0));
    planner.plan_fft_forward(n).process(&mut buf);
    buf
}

pub fn ifft(planner: &mut FftPlanner<f64>, mut buf: Vec<Complex64>) -> Vec<Complex64> {
    let n = buf.len();
    planner.plan_fft_inverse(n).process(&mut buf);
    let s = 1.0 / n as f64;
    buf.iter_mut().for_each(|c| *c *= s);
    buf
}

/// Raised-cosine band weight: 1 inside `lo..hi`, cosine roll-off over `edge` Hz.
pub fn band_weight(f: f64, lo: f64, hi: f64, edge: f64) -> f64 {
    if f < lo - edge || f > hi + edge {
        0.0
    } else if f < lo {
        0.5 - 0.5 * (PI * (f - (lo - edge)) / edge).cos()
    } else if f > hi {
        0.5 - 0.5 * (PI * ((hi + edge) - f) / edge).cos()
    } else {
        1.0
    }
}

/// Tukey window (fraction `alpha` tapered in total).
pub fn tukey(n: usize, alpha: f64) -> Vec<f64> {
    let edge = ((alpha * n as f64) / 2.0).max(1.0);
    (0..n)
        .map(|i| {
            let x = i as f64;
            let y = (n - 1) as f64 - x;
            let d = x.min(y);
            if d < edge {
                0.5 - 0.5 * (PI * d / edge).cos()
            } else {
                1.0
            }
        })
        .collect()
}

/// One candidate correlation peak.
#[derive(Clone, Copy, Debug)]
pub struct Peak {
    /// Lag in microseconds: arrival(i) - arrival(j).
    pub lag_us: f64,
    /// PHAT-normalised height (1 = perfectly coherent within the band).
    pub value: f64,
}

/// Precomputed GCC-PHAT evaluator for one segment length / band / lag grid.
/// The cross-spectrum is evaluated directly at fine lags (no zero-padded IFFT),
/// then each peak is refined by Newton iteration on the band-limited
/// correlation's derivative, so there is no interpolation bias.
pub struct Gcc {
    pub n: usize,
    pub fs: f64,
    /// Bin indices and weights inside the band.
    bins: Vec<(usize, f64)>,
    weight_sum: f64,
    /// Coarse lag grid in samples.
    lags: Vec<f64>,
    /// exp(j 2 pi k lag / n) for every (lag, bin).
    twiddle: Vec<Complex64>,
}

impl Gcc {
    pub fn new(n: usize, fs: f64, band: (f64, f64), max_lag_us: f64, step_us: f64) -> Self {
        let df = fs / n as f64;
        let edge = 400.0;
        let mut bins = Vec::new();
        for k in 1..n / 2 {
            let w = band_weight(k as f64 * df, band.0, band.1, edge);
            if w > 0.0 {
                bins.push((k, w));
            }
        }
        debug_assert!(bins.windows(2).all(|w| w[1].0 == w[0].0 + 1), "band bins must be consecutive");
        let weight_sum: f64 = bins.iter().map(|b| b.1).sum();
        let max_lag = max_lag_us * 1e-6 * fs;
        let step = step_us * 1e-6 * fs;
        let count = (max_lag / step).ceil() as i64;
        let lags: Vec<f64> = (-count..=count).map(|i| i as f64 * step).collect();
        let mut twiddle = Vec::with_capacity(lags.len() * bins.len());
        for &l in &lags {
            for &(k, _) in &bins {
                let ph = 2.0 * PI * k as f64 * l / n as f64;
                twiddle.push(Complex64::new(ph.cos(), ph.sin()));
            }
        }
        Self { n, fs, bins, weight_sum, lags, twiddle }
    }

    /// PHAT-weighted cross-spectrum of two channel spectra (length n), on
    /// the band bins.
    pub fn cross(&self, xi: &[Complex64], xj: &[Complex64]) -> Vec<Complex64> {
        let raw: Vec<Complex64> = self.bins.iter().map(|&(k, _)| xi[k] * xj[k].conj()).collect();
        let maxmag = raw.iter().fold(0.0f64, |m, c| m.max(c.norm()));
        let eps = 1e-3 * maxmag + 1e-30;
        raw.iter().zip(&self.bins).map(|(c, &(_, w))| c * (w / (c.norm() + eps))).collect()
    }

    /// Correlation and its first two derivatives at a lag (samples). The
    /// band bins are consecutive, so e^{jw lag} is advanced by a complex
    /// rotation per bin instead of a cos/sin per bin.
    fn eval(&self, g: &[Complex64], lag: f64) -> (f64, f64, f64) {
        let (mut r, mut d1, mut d2) = (0.0, 0.0, 0.0);
        let Some(&(k0, _)) = self.bins.first() else { return (0.0, 0.0, 0.0) };
        let dw = 2.0 * PI / self.n as f64;
        let ph0 = dw * k0 as f64 * lag;
        let mut e = Complex64::new(ph0.cos(), ph0.sin());
        let rot = Complex64::new((dw * lag).cos(), (dw * lag).sin());
        for (idx, c) in g.iter().enumerate() {
            let w = dw * (k0 + idx) as f64;
            let v = c * e;
            r += v.re;
            // d/dlag of Re(c e^{jw lag}) = Re(j w c e) = -w Im(c e)
            d1 += -w * v.im;
            d2 += -w * w * v.re;
            e *= rot;
        }
        (r / self.weight_sum, d1 / self.weight_sum, d2 / self.weight_sum)
    }

    /// The strongest correlation peak within `center_us +- half_us`: the
    /// correlation is evaluated on a 2 us grid over the window, the best
    /// interior local maximum is refined by Newton iteration and kept inside
    /// the window. `None` if the correlation has no maximum inside the window
    /// (it rises toward an edge: the real peak is elsewhere).
    pub fn peak_near(&self, xi: &[Complex64], xj: &[Complex64], center_us: f64, half_us: f64) -> Option<Peak> {
        let g = self.cross(xi, xj);
        self.peak_near_cross(&g, center_us, half_us)
    }

    pub fn peak_near_cross(&self, g: &[Complex64], center_us: f64, half_us: f64) -> Option<Peak> {
        let to_s = 1e-6 * self.fs;
        let (lo, hi) = ((center_us - half_us) * to_s, (center_us + half_us) * to_s);
        let steps = ((2.0 * half_us / 2.0).ceil() as usize).max(2);
        let h = (hi - lo) / steps as f64;
        let vals: Vec<f64> = (0..=steps).map(|i| self.eval(g, lo + i as f64 * h).0).collect();
        let best = (1..steps).filter(|&i| vals[i] >= vals[i - 1] && vals[i] >= vals[i + 1]).max_by(|&a, &b| vals[a].partial_cmp(&vals[b]).unwrap())?;
        let mut lag = lo + best as f64 * h;
        for _ in 0..8 {
            let (_, d1, d2) = self.eval(g, lag);
            if d2 >= 0.0 {
                break;
            }
            let delta = (-d1 / d2).clamp(-h, h);
            lag = (lag + delta).clamp(lo, hi);
            if delta.abs() < 1e-6 {
                break;
            }
        }
        let (v, _, _) = self.eval(g, lag);
        Some(Peak { lag_us: lag / self.fs * 1e6, value: v })
    }

    /// Up to `max_peaks` local maxima within +-`limit_us`, strongest first.
    pub fn peaks(&self, xi: &[Complex64], xj: &[Complex64], limit_us: f64, max_peaks: usize) -> Vec<Peak> {
        let g = self.cross(xi, xj);
        let nb = self.bins.len();
        let limit = limit_us * 1e-6 * self.fs;
        let vals: Vec<f64> = (0..self.lags.len())
            .map(|li| {
                if self.lags[li].abs() > limit + 1e-9 {
                    return f64::NEG_INFINITY;
                }
                let tw = &self.twiddle[li * nb..(li + 1) * nb];
                g.iter().zip(tw).map(|(c, t)| (c * t).re).sum::<f64>() / self.weight_sum
            })
            .collect();
        let mut cands: Vec<(usize, f64)> = Vec::new();
        for i in 0..vals.len() {
            if !vals[i].is_finite() {
                continue;
            }
            let left = if i > 0 { vals[i - 1] } else { f64::NEG_INFINITY };
            let right = if i + 1 < vals.len() { vals[i + 1] } else { f64::NEG_INFINITY };
            if vals[i] >= left && vals[i] >= right && vals[i] > 0.0 {
                cands.push((i, vals[i]));
            }
        }
        cands.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap());
        cands.truncate(max_peaks);
        let step = if self.lags.len() > 1 { self.lags[1] - self.lags[0] } else { 1.0 };
        cands
            .iter()
            .map(|&(i, _)| {
                let mut lag = self.lags[i];
                for _ in 0..8 {
                    let (_, d1, d2) = self.eval(&g, lag);
                    if d2 >= 0.0 {
                        break;
                    }
                    let delta = (-d1 / d2).clamp(-step, step);
                    lag += delta;
                    if delta.abs() < 1e-6 {
                        break;
                    }
                }
                lag = lag.clamp(-limit - step, limit + step);
                let (v, _, _) = self.eval(&g, lag);
                Peak { lag_us: lag / self.fs * 1e6, value: v }
            })
            .collect()
    }
}

/// Result of a matched-filter search in a window.
#[derive(Clone, Debug)]
pub struct MatchedPeak {
    /// Sample index (within the window) where the call starts, sub-sample.
    pub start: f64,
    /// Peak-to-median ratio of the summed matched-filter power, dB.
    pub snr_db: f64,
    /// Per-channel peak power relative to that channel's median, dB.
    pub channel_snr_db: Vec<f64>,
}

/// Multichannel non-coherent matched filter: sum over channels of
/// |analytic(x_c * template)|^2. Finds the strongest start position.
pub fn matched_filter(planner: &mut FftPlanner<f64>, chans: &[Vec<f64>], template: &[f64], fs: f64, band: (f64, f64)) -> Option<MatchedPeak> {
    let len = chans.first()?.len();
    if len <= template.len() + 8 {
        return None;
    }
    let n = next_pow2(len + template.len());
    let tspec = fft_real(planner, template, n);
    let df = fs / n as f64;
    let valid = len - template.len();
    let mut total = vec![0.0; valid];
    let mut per_chan = Vec::with_capacity(chans.len());
    for x in chans {
        let xs = fft_real(planner, x, n);
        let mut y = vec![Complex64::new(0.0, 0.0); n];
        for k in 1..n / 2 {
            let w = band_weight(k as f64 * df, band.0, band.1, 500.0);
            if w > 0.0 {
                // Analytic correlation: positive frequencies only, doubled.
                y[k] = xs[k] * tspec[k].conj() * (2.0 * w);
            }
        }
        let corr = ifft(planner, y);
        let p: Vec<f64> = corr[..valid].iter().map(|c| c.norm_sqr()).collect();
        let med = median(&p).max(1e-300);
        let mx = p.iter().cloned().fold(0.0, f64::max);
        per_chan.push(10.0 * (mx / med).log10());
        for (t, v) in total.iter_mut().zip(&p) {
            *t += v;
        }
    }
    let (imax, &vmax) = total.iter().enumerate().max_by(|a, b| a.1.partial_cmp(b.1).unwrap())?;
    let med = median(&total).max(1e-300);
    let mut start = imax as f64;
    if imax > 0 && imax + 1 < total.len() {
        let (a, b, c) = (total[imax - 1], total[imax], total[imax + 1]);
        let den = a - 2.0 * b + c;
        if den < 0.0 {
            start += (0.5 * (a - c) / den).clamp(-0.5, 0.5);
        }
    }
    Some(MatchedPeak { start, snr_db: 10.0 * (vmax / med).log10(), channel_snr_db: per_chan })
}

pub fn median(v: &[f64]) -> f64 {
    if v.is_empty() {
        return 0.0;
    }
    let mut s: Vec<f64> = v.to_vec();
    let mid = s.len() / 2;
    s.select_nth_unstable_by(mid, |a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    s[mid]
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::signals::CallSpec;

    /// Band-limited fractional delay by frequency-domain phase shift.
    pub fn delayed(planner: &mut FftPlanner<f64>, x: &[f64], delay_samples: f64, n: usize) -> Vec<f64> {
        let mut s = fft_real(planner, x, n);
        for k in 0..n {
            let f = if k <= n / 2 { k as f64 } else { k as f64 - n as f64 };
            let ph = -2.0 * PI * f * delay_samples / n as f64;
            s[k] *= Complex64::new(ph.cos(), ph.sin());
        }
        if n % 2 == 0 {
            s[n / 2] = Complex64::new(0.0, 0.0);
        }
        ifft(planner, s).iter().map(|c| c.re).collect()
    }

    #[test]
    fn gcc_recovers_fractional_lag() {
        let fs = 24_000.0;
        let call = CallSpec::default();
        let mut x = vec![0.0; 300];
        x.extend(call.synth(fs));
        x.resize(2048, 0.0);
        let mut p = FftPlanner::new();
        let gcc = Gcc::new(2048, fs, call.band(), 600.0, 5.0);
        for &true_us in &[-417.3, -12.34, 0.0, 3.21, 77.7, 401.9] {
            let a = delayed(&mut p, &x, 0.0, 2048);
            let b = delayed(&mut p, &x, -true_us * 1e-6 * fs, 2048);
            let (xa, xb) = (fft_real(&mut p, &a, 2048), fft_real(&mut p, &b, 2048));
            let pk = gcc.peaks(&xa, &xb, 550.0, 3);
            assert!((pk[0].lag_us - true_us).abs() < 0.05, "{} vs {}", pk[0].lag_us, true_us);
            assert!(pk[0].value > 0.95);
        }
    }

    #[test]
    fn peak_near_finds_the_local_peak_only() {
        let fs = 24_000.0;
        let call = CallSpec::default();
        let mut x = vec![0.0; 300];
        x.extend(call.synth(fs));
        x.resize(2048, 0.0);
        let mut p = FftPlanner::new();
        let gcc = Gcc::new(2048, fs, call.band(), 600.0, 5.0);
        for &true_us in &[-417.3, -12.34, 0.0, 3.21, 77.7, 401.9] {
            let a = delayed(&mut p, &x, 0.0, 2048);
            let b = delayed(&mut p, &x, -true_us * 1e-6 * fs, 2048);
            let (xa, xb) = (fft_real(&mut p, &a, 2048), fft_real(&mut p, &b, 2048));
            for off in [-9.0, -3.0, 0.0, 4.0, 9.0] {
                let pk = gcc.peak_near(&xa, &xb, true_us + off, 12.0).expect("peak inside the window");
                assert!((pk.lag_us - true_us).abs() < 0.05, "{} vs {} (offset {off})", pk.lag_us, true_us);
                assert!(pk.value > 0.95);
            }
            // A window one carrier cycle away holds a side lobe, never the main peak.
            if let Some(pk) = gcc.peak_near(&xa, &xb, true_us + 160.0, 30.0) {
                assert!(pk.value < 0.5, "side lobe {}", pk.value);
            }
        }
    }

    #[test]
    fn matched_filter_finds_start() {
        let fs = 24_000.0;
        let call = CallSpec::default();
        let t = call.synth(fs);
        let mut chans = vec![vec![0.0; 12_000]; 8];
        for (c, ch) in chans.iter_mut().enumerate() {
            for (i, v) in t.iter().enumerate() {
                ch[5000 + c + i] += 0.1 * v;
            }
            for (i, v) in ch.iter_mut().enumerate() {
                *v += 0.01 * ((i * 7919 + c * 104729) % 1000) as f64 / 1000.0 - 0.005;
            }
        }
        let mut p = FftPlanner::new();
        let m = matched_filter(&mut p, &chans, &t, fs, call.band()).unwrap();
        assert!((m.start - 5003.5).abs() < 5.0, "{}", m.start);
        assert!(m.snr_db > 20.0);
    }
}
