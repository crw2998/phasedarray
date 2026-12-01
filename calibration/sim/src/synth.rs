//! 8-channel acoustic synthesis at the 48 kHz PDM output rate.
//!
//! Each call is rendered exactly (band-limited fractional delays by FFT phase
//! shift) along three paths: direct, the table under the array (image source)
//! and one side wall, with 1/r spreading, per-channel gain and delay errors,
//! a common phone-speaker coloration (high-pass + presence peak), and
//! independent white noise per channel. Positions use the true (perturbed)
//! microphone coordinates; the solver only ever sees the nominal ones.

use pacal_core::dsp::{fft_real, ifft, next_pow2};
use pacal_core::geometry::{dist, sound_speed_mm_per_us, unit_from_az_el, Geometry};
use pacal_core::signals::CallSpec;
use pacal_proto::CHANNELS;
use rustfft::{num_complex::Complex64, FftPlanner};
use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

pub const FS48: f64 = 48_000.0;

/// xorshift64* PRNG (deterministic across platforms).
#[derive(Clone)]
pub struct Rng(pub u64);
impl Rng {
    pub fn next_u64(&mut self) -> u64 {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        self.0.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }
    pub fn u(&mut self) -> f64 {
        (self.next_u64() >> 11) as f64 / (1u64 << 53) as f64
    }
    pub fn g(&mut self) -> f64 {
        let (a, b) = (self.u() + 1e-300, self.u());
        (-2.0 * a.ln()).sqrt() * (2.0 * PI * b).cos()
    }
}

/// The hidden truth the calibration should recover.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Truth {
    pub delta_mm: Vec<[f64; 3]>,
    pub delay_us: Vec<f64>,
    pub gain: Vec<f64>,
}

impl Truth {
    pub fn zero() -> Self {
        Self { delta_mm: vec![[0.0; 3]; CHANNELS], delay_us: vec![0.0; CHANNELS], gain: vec![1.0; CHANNELS] }
    }
    pub fn random(rng: &mut Rng, pos_sigma_mm: f64, delay_sigma_us: f64, gain_sigma_db: f64) -> Self {
        Self {
            delta_mm: (0..CHANNELS).map(|_| [rng.g() * pos_sigma_mm, rng.g() * pos_sigma_mm, rng.g() * pos_sigma_mm]).collect(),
            delay_us: (0..CHANNELS).map(|_| rng.g() * delay_sigma_us).collect(),
            gain: (0..CHANNELS).map(|_| 10f64.powf(rng.g() * gain_sigma_db / 20.0)).collect(),
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Room {
    /// Reflecting table plane z = table_z_mm (below the array), if any.
    pub table_z_mm: Option<f64>,
    pub table_coef: f64,
    /// Reflecting wall plane x = wall_x_mm, if any.
    pub wall_x_mm: Option<f64>,
    pub wall_coef: f64,
}

impl Default for Room {
    fn default() -> Self {
        Self { table_z_mm: Some(-110.0), table_coef: 0.5, wall_x_mm: Some(1800.0), wall_coef: 0.35 }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Scene {
    pub geom: Geometry,
    pub truth: Truth,
    pub temp_c: f64,
    /// White noise std per channel at 48 kHz, LSB.
    pub noise_lsb: f64,
    /// Peak amplitude of the direct call at 1 m, LSB.
    pub level_lsb_at_1m: f64,
    pub room: Room,
    /// Speaker high-pass corner, Hz.
    pub speaker_hp_hz: f64,
    /// Extra random arrival-time error per call and microphone, std in us
    /// (stands in for unmodelled acoustics: diffraction by the fixture,
    /// port response vs angle, early reflections from nearby objects).
    #[serde(default)]
    pub jitter_us: f64,
}

impl Scene {
    pub fn new(truth: Truth) -> Self {
        Self { geom: Geometry::nominal(), truth, temp_c: 21.0, noise_lsb: 4.0, level_lsb_at_1m: 150.0, room: Room::default(), speaker_hp_hz: 900.0, jitter_us: 0.0 }
    }

    pub fn true_positions(&self) -> Vec<[f64; 3]> {
        self.geom
            .mics
            .iter()
            .zip(&self.truth.delta_mm)
            .map(|(m, d)| [m.pos_mm[0] + d[0], m.pos_mm[1] + d[1], m.pos_mm[2] + d[2]])
            .collect()
    }

    /// Source position at (az, el, range) from the nominal centroid.
    pub fn source_at(&self, az: f64, el: f64, range_mm: f64) -> [f64; 3] {
        let c = self.geom.centroid();
        let u = unit_from_az_el(az, el);
        [c[0] + range_mm * u[0], c[1] + range_mm * u[1], c[2] + range_mm * u[2]]
    }
}

/// Simple biquad (RBJ) applied in place.
fn biquad(x: &mut [f64], b: [f64; 3], a: [f64; 3]) {
    let (mut x1, mut x2, mut y1, mut y2) = (0.0, 0.0, 0.0, 0.0);
    for v in x.iter_mut() {
        let x0 = *v;
        let y0 = (b[0] * x0 + b[1] * x1 + b[2] * x2 - a[1] * y1 - a[2] * y2) / a[0];
        x2 = x1;
        x1 = x0;
        y2 = y1;
        y1 = y0;
        *v = y0;
    }
}

fn speaker_filter(x: &mut [f64], hp_hz: f64) {
    // 2nd-order high-pass (Q 0.7) then a +5 dB peak at 3.5 kHz (Q 1.2).
    let w0 = 2.0 * PI * hp_hz / FS48;
    let alpha = w0.sin() / (2.0 * 0.7);
    let c = w0.cos();
    biquad(x, [(1.0 + c) / 2.0, -(1.0 + c), (1.0 + c) / 2.0], [1.0 + alpha, -2.0 * c, 1.0 - alpha]);
    let a_lin = 10f64.powf(5.0 / 40.0);
    let w0 = 2.0 * PI * 3500.0 / FS48;
    let alpha = w0.sin() / (2.0 * 1.2);
    let c = w0.cos();
    biquad(x, [1.0 + alpha * a_lin, -2.0 * c, 1.0 - alpha * a_lin], [1.0 + alpha / a_lin, -2.0 * c, 1.0 - alpha / a_lin]);
}

/// One call's rendered contribution: `chans[c][n]` is added at absolute
/// 48 kHz sample `start + n`.
#[derive(Clone)]
pub struct Rendered {
    pub start: i64,
    pub chans: Vec<Vec<f64>>,
}

impl Rendered {
    pub fn end(&self) -> i64 {
        self.start + self.chans[0].len() as i64
    }
}

/// Render a call emitted at `emit_sample` (48 kHz sample clock of the device,
/// fractional) from `src_mm`.
pub fn render_call(planner: &mut FftPlanner<f64>, scene: &Scene, call: &CallSpec, src_mm: [f64; 3], emit_sample: f64) -> Rendered {
    let c = sound_speed_mm_per_us(scene.temp_c);
    let mut w = call.synth(FS48);
    speaker_filter(&mut w, scene.speaker_hp_hz);
    let mics = scene.true_positions();
    // Paths: (image source, coefficient).
    let mut images = vec![(src_mm, 1.0)];
    if let Some(z) = scene.room.table_z_mm {
        images.push(([src_mm[0], src_mm[1], 2.0 * z - src_mm[2]], scene.room.table_coef));
    }
    if let Some(x) = scene.room.wall_x_mm {
        images.push(([2.0 * x - src_mm[0], src_mm[1], src_mm[2]], scene.room.wall_coef));
    }
    let mut paths: Vec<Vec<(f64, f64)>> = Vec::new(); // per mic: (delay samples, amplitude)
    let (mut dmin, mut dmax) = (f64::INFINITY, f64::NEG_INFINITY);
    for (i, m) in mics.iter().enumerate() {
        let mut v = Vec::new();
        // Deterministic per (call, mic) jitter: hash of the emission sample.
        let jitter = if scene.jitter_us > 0.0 {
            let mut h = Rng((emit_sample.to_bits() ^ (0x9E37_79B9_7F4A_7C15u64.wrapping_mul(i as u64 + 1))) | 1);
            h.next_u64();
            scene.jitter_us * h.g()
        } else {
            0.0
        };
        for &(img, coef) in &images {
            let r = dist(img, *m);
            let delay = (r / c + scene.truth.delay_us[i] + jitter) * 1e-6 * FS48;
            let amp = scene.level_lsb_at_1m * coef * scene.truth.gain[i] * 1000.0 / r.max(50.0);
            dmin = dmin.min(delay);
            dmax = dmax.max(delay);
            v.push((delay, amp));
        }
        paths.push(v);
    }
    let start = (emit_sample + dmin).floor() as i64 - 64;
    let n = next_pow2(w.len() + (dmax - dmin) as usize + 256);
    let wspec = fft_real(planner, &w, n);
    let chans = paths
        .iter()
        .map(|pv| {
            let mut y = vec![Complex64::new(0.0, 0.0); n];
            for &(delay, amp) in pv {
                let off = emit_sample + delay - start as f64;
                for k in 0..n {
                    let f = if k <= n / 2 { k as f64 } else { k as f64 - n as f64 };
                    let ph = -2.0 * PI * f * off / n as f64;
                    y[k] += wspec[k] * Complex64::new(ph.cos(), ph.sin()) * amp;
                }
            }
            y[n / 2] = Complex64::new(0.0, 0.0);
            ifft(planner, y).iter().map(|c| c.re).collect()
        })
        .collect();
    Rendered { start, chans }
}

/// Mix rendered calls and noise into interleaved 48 kHz i16 frames
/// [start, start + len).
pub fn mix(start: i64, len: usize, calls: &[&Rendered], noise_lsb: f64, rng: &mut Rng) -> Vec<i16> {
    let mut acc = vec![0.0f64; len * CHANNELS];
    for r in calls {
        let lo = r.start.max(start);
        let hi = r.end().min(start + len as i64);
        for t in lo..hi {
            let (i, j) = ((t - start) as usize, (t - r.start) as usize);
            for c in 0..CHANNELS {
                acc[i * CHANNELS + c] += r.chans[c][j];
            }
        }
    }
    acc.iter().map(|v| (v + noise_lsb * rng.g()).round().clamp(-32768.0, 32767.0) as i16).collect()
}
