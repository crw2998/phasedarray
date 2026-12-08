"""Naive baseline localizers for the PACAL datasets (offline only).

Each is a `Model`: f(SampleInput, CallInput) -> Estimate, using only the
inputs (audio, geometry, temperature, the coarse call window). They share
everything except the pair weighting, so their differences isolate it:

  cc_raw   plain cross-correlation of the raw signals (no filter, no weighting)
  cc_band  plain cross-correlation restricted to the call's band, estimated
           blindly from the window itself (signal vs the noise floor of its
           call-free padding; power-weighted)
  gcc_phat the same band, PHAT-weighted (phase only)

Per pair: correlation over the whole coarse window, the highest peak of its
real part within the physical lag limit, refined on an 8x upsampled grid with
a parabola. Then a far-field least-squares fit of a direction to the 28 pair
lags (after removing the calibrated per-channel delays). No validation, no
re-picking, no uncertainty: these are the zero rungs of the ladder.
"""
from __future__ import annotations

import math
from itertools import combinations

import numpy as np

from pacal_dataset import CallInput, Estimate, SampleInput, az_el_from_unit

# ---------------------------------------------------------------- settings and call segment
UPSAMPLE = 8
LAG_MARGIN_US = 30.0
PAIRS = list(combinations(range(8), 2))


def fast_len(n: int) -> int:
    """Smallest 2^a 3^b 5^c >= n: FFT lengths with large prime factors are
    many times slower (a 48 kHz window's 8x upsampled correlation took
    ~130 ms per pair at an awkward length)."""
    best = 1 << max(0, n - 1).bit_length()
    f5 = 1
    while f5 < best:
        f35 = f5
        while f35 < best:
            p = f35
            while p < n:
                p *= 2
            best = min(best, p)
            f35 *= 3
        f5 *= 5
    return best


def call_segment(inp: SampleInput, call: CallInput) -> np.ndarray:
    a, b = call.window
    a, b = max(0, a), min(len(inp.audio), b)
    x = inp.audio[a:b].astype(float)
    return x - x.mean(axis=0)


# ---------------------------------------------------------------- blind band estimate
def estimate_band(x: np.ndarray, fs: float, snr_db: float = 10.0, lo_hz: float = 300.0, hi_hz: float = 11_500.0) -> tuple[float, float]:
    """Blind band of the call: short-time spectra (21 ms frames) summed over
    channels; per frequency, the noise floor is the 20th percentile over time
    (the window's padding is call-free, so stationary rumble lands in the
    floor) and the signal the 95th percentile. The band spans the lowest to
    the highest bin whose signal/floor exceeds `snr_db` (the whole extent, so
    an FM call's sideband comb is kept, not just its strongest line)."""
    nf = int(round(512 * fs / 24_000))  # 21.3 ms at any rate (512 at 24 kHz)
    hop = nf // 2
    if len(x) < 2 * nf:
        return lo_hz, hi_hz
    win = np.hanning(nf)[:, None]
    frames = np.stack([x[i : i + nf] * win for i in range(0, len(x) - nf, hop)])  # [t, nf, ch]
    p = (np.abs(np.fft.rfft(frames, axis=1)) ** 2).sum(axis=2)  # [t, f]
    # Average 5 neighbouring bins (~230 Hz at any rate): one periodogram bin of pure noise
    # spans >11 dB between its 20th and 95th percentiles; five bins ~4 dB.
    k = np.ones(5) / 5
    p = np.apply_along_axis(lambda v: np.convolve(v, k, mode="same"), 1, p)
    f = np.fft.rfftfreq(nf, 1 / fs)
    floor = np.percentile(p, 20, axis=0) + 1e-30
    sig = np.percentile(p, 95, axis=0)
    ok = (f >= lo_hz) & (f <= hi_hz) & (10 * np.log10(sig / floor) >= snr_db)
    if not ok.any():
        return lo_hz, hi_hz
    idx = np.flatnonzero(ok)
    flo, fhi = float(f[idx[0]]), float(f[idx[-1]])
    if fhi - flo < 300.0:  # at least 300 Hz
        mid = 0.5 * (flo + fhi)
        flo, fhi = mid - 150.0, mid + 150.0
    return flo, fhi


# ---------------------------------------------------------------- pair lags and the direction fit
def pair_lag_us(Xi: np.ndarray, Xj: np.ndarray, weights: np.ndarray, n: int, fs: float, max_lag_us: float) -> tuple[float, float]:
    """Lag (us) of the highest peak of Re[corr], where corr peaks at
    t_i - t_j (channel i later than j -> positive), and its height."""
    s = Xi * np.conj(Xj) * weights
    m = fast_len(n * UPSAMPLE)
    step = n / (fs * m)  # lag per output sample (~1 / (fs * UPSAMPLE))
    r = np.fft.irfft(s, m)  # r[k] = correlation at lag k * step
    r = np.concatenate([r[-(m // 2):], r[: m // 2]])  # lags -m/2 .. m/2-1
    lag_s = (np.arange(m) - m // 2) * step
    sel = np.abs(lag_s) <= max_lag_us * 1e-6
    idx = np.flatnonzero(sel)
    k = idx[np.argmax(r[idx])]
    # Parabolic refinement on the upsampled grid.
    if 0 < k < m - 1:
        y0, y1, y2 = r[k - 1], r[k], r[k + 1]
        den = y0 - 2 * y1 + y2
        d = 0.5 * (y0 - y2) / den if den != 0 else 0.0
    else:
        d = 0.0
    return float((lag_s[k] + d * step) * 1e6), float(r[k])


def fit_direction(lags_us: dict, inp: SampleInput) -> tuple[np.ndarray, float]:
    """Far-field least squares: t_i - t_j = -(u . (p_i - p_j)) / c."""
    c = inp.sound_speed_mm_per_us()
    A, b = [], []
    for (i, j), tau in lags_us.items():
        tau_geo = tau - (inp.delays_us[i] - inp.delays_us[j])
        A.append(inp.mics_mm[i] - inp.mics_mm[j])
        b.append(-c * tau_geo)
    A, b = np.asarray(A), np.asarray(b)
    v, *_ = np.linalg.lstsq(A, b, rcond=None)
    u = v / np.linalg.norm(v)
    resid_us = (A @ u - b) / c  # residual of each pair with the unit-length direction
    return u, float(np.sqrt(np.mean(resid_us**2)))


# ---------------------------------------------------------------- the three baseline models
def _localize(inp: SampleInput, call: CallInput, weighting: str) -> Estimate:
    x = call_segment(inp, call)
    n = len(x)
    if n < 64:
        return Estimate(accepted=False, reason="window too short")
    nfft = fast_len(n)  # zero-padded to a fast length
    X = np.fft.rfft(x * np.hanning(n)[:, None], nfft, axis=0)
    f = np.fft.rfftfreq(nfft, 1 / inp.fs)
    extra = {}
    if weighting == "raw":
        band_w = np.ones_like(f)
    else:
        lo, hi = estimate_band(x, inp.fs)
        band_w = ((f >= lo) & (f <= hi)).astype(float)
        extra.update(band_lo_hz=lo, band_hi_hz=hi)
    aperture = max(np.linalg.norm(inp.mics_mm[i] - inp.mics_mm[j]) for i, j in PAIRS)
    max_lag = aperture / inp.sound_speed_mm_per_us() + LAG_MARGIN_US
    lags = {}
    for i, j in PAIRS:
        w = band_w
        if weighting == "phat":
            mag = np.abs(X[:, i] * np.conj(X[:, j]))
            w = band_w / (mag + 1e-12 * mag.max() + 1e-30)
        lags[(i, j)], _ = pair_lag_us(X[:, i], X[:, j], w, nfft, inp.fs, max_lag)
    u, rms = fit_direction(lags, inp)
    az, el = az_el_from_unit(u)
    extra.update(fit_rms_us=rms)
    return Estimate(az_deg=az, el_deg=el, cone95_deg=None, accepted=True, extra=extra)


def cc_raw(inp: SampleInput, call: CallInput) -> Estimate:
    return _localize(inp, call, "raw")


def cc_band(inp: SampleInput, call: CallInput) -> Estimate:
    return _localize(inp, call, "band")


def gcc_phat(inp: SampleInput, call: CallInput) -> Estimate:
    return _localize(inp, call, "phat")


BASELINES = {"cc_raw": cc_raw, "cc_band": cc_band, "gcc_phat": gcc_phat}
