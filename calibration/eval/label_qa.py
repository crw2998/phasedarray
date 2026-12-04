"""Label QA: find samples whose reference chirps locked onto a reflection.

A sample's label is the direction the server solved from its two reference
chirps. If a chirp's picks locked onto a reflection (typically the ceiling),
the label points at that reflection's image source. The direct sound always
arrives first, so a locked label is betrayed by energy that reaches the array
*before* the label's arrival, from some other direction.

For each reference chirp: matched-filter each channel with the standard
2-10 kHz / 50 ms calibration chirp, take the envelope, and steer a
non-coherent delay-and-sum beam (envelope power, far field) over a sphere of
directions. The label direction's beam peaks at t_label. Search all
directions for beam power in [t_label - 12 ms, t_label - 1 ms] (the guard covers
the envelope width plus the array transit, up to ~0.35 ms, so the label's own
peak cannot leak into other steering directions; ceiling echoes are 3-9 ms late): its
strongest value relative to the label's peak is `early_db`. A clean label
has nothing before it (noise, chirp time side lobes: well below -15 dB); a
reflection-locked label has the direct sound there, typically within a few
dB of the label peak, from a lower elevation.

This reads labels.json (the chirps' arrival frames and the label direction),
so it is a dataset-curation tool, not a model.
"""
from __future__ import annotations

import math

import numpy as np

from pacal_dataset import Dataset, az_el_from_unit, unit_from_az_el

# ---------------------------------------------------------------- matched filter and directions
FS = 24_000


def chirp_template(fs: float = FS, f0: float = 2000.0, f1: float = 10000.0, dur: float = 0.05, edge: float = 0.003) -> np.ndarray:
    t = np.arange(int(round(dur * fs))) / fs
    x = np.sin(2 * np.pi * (f0 * t + 0.5 * (f1 - f0) / dur * t**2))
    n = int(edge * fs)
    w = np.ones(len(t))
    w[:n] = 0.5 - 0.5 * np.cos(np.pi * np.arange(n) / n)
    w[-n:] = w[:n][::-1]
    return x * w


def sphere(n: int = 3000) -> np.ndarray:
    """Fibonacci sphere: n unit vectors, full sphere (reflections can come from below)."""
    i = np.arange(n) + 0.5
    z = 1 - 2 * i / n
    r = np.sqrt(1 - z**2)
    phi = math.pi * (3 - math.sqrt(5)) * i
    return np.stack([r * np.cos(phi), r * np.sin(phi), z], axis=1)


def envelopes(x: np.ndarray, tmpl: np.ndarray, fs: float, band=(2000.0, 10000.0)) -> np.ndarray:
    """|analytic matched-filter output| per channel; index k = template starting at sample k."""
    n = 1 << int(math.ceil(math.log2(len(x) + len(tmpl))))
    X = np.fft.fft(x, n, axis=0)
    T = np.fft.fft(tmpl, n)
    f = np.fft.fftfreq(n, 1 / fs)
    keep = ((f >= band[0]) & (f <= band[1])).astype(float)  # positive band only: analytic output
    y = np.fft.ifft(X * (np.conj(T) * keep)[:, None], axis=0)
    return np.abs(y[: len(x)])


# ---------------------------------------------------------------- one chirp: energy before the label's arrival
def chirp_check(audio: np.ndarray, start_frame: int, mics_mm: np.ndarray, delays_us: np.ndarray, c_mm_per_us: float,
                label_u: np.ndarray, fs: float = FS, before_ms: float = 12.0, after_ms: float = 6.0, guard_ms: float = 1.0,
                dirs: np.ndarray | None = None) -> dict:
    tmpl = chirp_template(fs)
    pad = int(0.02 * fs)
    a = max(0, start_frame - int(before_ms * 1e-3 * fs) - pad)
    b = min(len(audio), start_frame + len(tmpl) + int(after_ms * 1e-3 * fs) + pad)
    env = envelopes(audio[a:b].astype(float), tmpl, fs) ** 2  # power envelope, [t, ch]
    t = np.arange(env.shape[0], dtype=float)
    dirs = sphere() if dirs is None else dirs
    cen = mics_mm.mean(axis=0)

    def beam(u: np.ndarray) -> np.ndarray:
        # Arrival of a plane wave from u at mic m, relative to the centroid: -(u.(p_m - c))/c + delay_m.
        tau = (-(mics_mm - cen) @ u / c_mm_per_us + delays_us) * 1e-6 * fs  # samples
        return sum(np.interp(t + tau[m], t, env[:, m], left=0.0, right=0.0) for m in range(env.shape[1]))

    s0 = start_frame - a  # label chirp start in window samples (approx.)
    lab = beam(label_u)
    lo_s, hi_s = int(s0 - 2e-3 * fs), int(s0 + 2e-3 * fs)  # the label's own peak: near the reported start
    k_lab = lo_s + int(np.argmax(lab[lo_s:hi_s]))
    peak = lab[k_lab]
    e_lo = max(0, k_lab - int(before_ms * 1e-3 * fs))
    e_hi = k_lab - int(guard_ms * 1e-3 * fs)
    best = (-np.inf, None, None)
    if e_hi > e_lo:
        # All directions at once over the early window (linear interpolation by gather).
        tt = np.arange(e_lo, e_hi, dtype=float)
        T = env.shape[0]
        for chunk in np.array_split(np.arange(len(dirs)), max(1, len(dirs) // 500)):
            tau = (-(dirs[chunk] @ (mics_mm - cen).T) / c_mm_per_us + delays_us[None, :]) * 1e-6 * fs  # [d, m]
            pos = tt[None, :, None] + tau[:, None, :]  # [d, t, m]
            i0 = np.floor(pos).astype(int)
            fr = pos - i0
            ok = (i0 >= 0) & (i0 + 1 < T)
            i0c = np.clip(i0, 0, T - 2)
            m_idx = np.arange(env.shape[1])[None, None, :]
            v = (env[i0c, m_idx] * (1 - fr) + env[i0c + 1, m_idx] * fr) * ok
            bsum = v.sum(axis=2)  # [d, t]
            j = np.unravel_index(int(np.argmax(bsum)), bsum.shape)
            if bsum[j] > best[0]:
                best = (float(bsum[j]), dirs[chunk][j[0]], e_lo + j[1])
    noise = float(np.median(lab[: max(1, e_lo)])) if e_lo > 10 else float("nan")
    early_db = 10 * math.log10(best[0] / peak) if best[1] is not None and best[0] > 0 else -np.inf
    out = {"early_db": early_db, "noise_db": 10 * math.log10(noise / peak) if noise and noise > 0 else float("nan")}
    if best[1] is not None:
        az, el = az_el_from_unit(best[1])
        out.update(early_az_deg=az, early_el_deg=el, early_ms=(best[2] - k_lab) / fs * 1e3)
    return out


# ---------------------------------------------------------------- a dataset: the worse chirp per sample
def qa_dataset(ds: Dataset, flags=None, threshold_db: float = -10.0) -> list[dict]:
    """One row per sample: the worse of its two reference chirps."""
    dirs = sphere()
    rows = []
    for sid in ds.sample_ids(flags):
        inp = ds.load_input(sid)
        lab = ds.load_labels(sid)
        L = lab["label"]
        if L.get("az_deg") is None:
            continue
        u = unit_from_az_el(L["az_deg"], L["el_deg"])
        c = inp.sound_speed_mm_per_us()
        checks = []
        for r in lab["refs"]:
            start = r.get("arrival_frame") or r.get("emit_frame")
            if start is None:
                continue
            checks.append(chirp_check(inp.audio, int(round(start)), inp.mics_mm, inp.delays_us, c, u, inp.fs, dirs=dirs))
        if not checks:
            continue
        worst = max(checks, key=lambda d: d["early_db"])
        rows.append({"dataset": ds.name, "sample_id": sid, "flag": L["flag"], "label_az_deg": L["az_deg"], "label_el_deg": L["el_deg"],
                     "suspect": worst["early_db"] > threshold_db, **worst,
                     "early_db_per_chirp": [round(d["early_db"], 1) for d in checks]})
    return rows
