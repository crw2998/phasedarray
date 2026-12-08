"""Write a small synthetic dataset in the PACAL dataset schema (DATASET.md).

For testing the evaluation notebook and models before real recordings exist;
not a substitute for them. Each sample: reference chirp, one randomized call
(thrush or warbler), reference chirp, from a point source at a random
direction and range, with a reflector under the ports (the controller board),
a ceiling reflection, correlated low-frequency rumble and sensor noise.

    uv run --with numpy python synth_dataset.py OUT_DIR [--kind thrush|warbler] [--samples 40] [--seed 1]
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

FS = 24_000
PORTS = ["1A", "1B", "2A", "2B", "3A", "3B", "4A", "4B"]
NOMINAL = Path(__file__).resolve().parent.parent / "data" / "nominal-microphone-coordinates-long-05.csv"


def geometry() -> tuple[np.ndarray, list[int]]:
    rows = {r["controller_port"]: r for r in csv.DictReader(NOMINAL.open())}
    mics = np.array([[float(rows[p]["port_x_mm"]), float(rows[p]["port_y_mm"]), float(rows[p]["port_z_mm"])] for p in PORTS])
    stations = [int(rows[p]["station"]) for p in PORTS]
    return mics, stations


def taper(n: int, edge: int) -> np.ndarray:
    w = np.ones(n)
    e = 0.5 - 0.5 * np.cos(np.pi * np.arange(edge) / edge)
    w[:edge] = e
    w[-edge:] = e[::-1]
    return w


def chirp(f0=2000.0, f1=10000.0, dur=0.05) -> np.ndarray:
    t = np.arange(int(dur * FS)) / FS
    ph = 2 * np.pi * (f0 * t + 0.5 * (f1 - f0) / dur * t**2)
    return np.sin(ph) * taper(len(t), int(0.003 * FS))


def thrush(rng, mean_lo=2000.0, mean_hi=3500.0, span=1500.0, dur=0.25) -> tuple[np.ndarray, dict]:
    mean = rng.uniform(mean_lo, mean_hi)
    fa, fb = mean - span / 2, mean + span / 2
    t = np.arange(int(dur * FS)) / FS
    k = math.log(fb / fa) / dur
    ph = 2 * np.pi * fa * (np.exp(k * t) - 1) / k  # exponential glide fa -> fb
    swell = np.sin(np.pi * t / dur) ** 0.6
    x = (np.sin(ph) + 0.1 * np.sin(2 * ph)) * swell * taper(len(t), int(0.005 * FS))
    # Same keys as the app's CallSpec for the thrush ("whistle"), plus mean_hz.
    return x, {"kind": "whistle", "f0": fa, "f1": fb, "dur": dur, "harmonic": 0.1, "mean_hz": mean}


def warbler(rng, mean_lo=5250.0, mean_hi=6750.0, dev=750.0, cyc_lo=3.0, cyc_hi=50.0, dur=0.075) -> tuple[np.ndarray, dict]:
    mean = rng.uniform(mean_lo, mean_hi)
    cycles = math.exp(rng.uniform(math.log(cyc_lo), math.log(cyc_hi)))
    phi = rng.uniform(0, 2 * np.pi)
    t = np.arange(int(dur * FS)) / FS
    fm = cycles / dur
    ph = 2 * np.pi * mean * t - dev / fm * (np.cos(2 * np.pi * fm * t + phi) - np.cos(phi))  # phase-continuous FM
    x = np.sin(ph) * taper(len(t), int(0.004 * FS))
    # Same keys as the app's CallSpec for the warbler, plus mean_hz.
    return x, {"kind": "warbler", "fc": mean, "dev": dev, "cycles": cycles, "dur": dur, "phase": phi, "mean_hz": mean}


def delayed(sig: np.ndarray, delay_s: float, n_out: int, gain: float) -> np.ndarray:
    """sig placed at a fractional delay (frequency-domain shift)."""
    n = 1 << int(math.ceil(math.log2(n_out + len(sig) + 64)))
    S = np.fft.rfft(sig, n)
    f = np.fft.rfftfreq(n, 1 / FS)
    y = np.fft.irfft(S * np.exp(-2j * np.pi * f * delay_s), n)
    return gain * y[:n_out]


def render(sig: np.ndarray, t_emit_s: float, src: np.ndarray, mics: np.ndarray, delays_us: np.ndarray, n_out: int, c_mm_s: float, reflectors) -> np.ndarray:
    out = np.zeros((n_out, len(mics)))
    for m, p in enumerate(mics):
        paths = [(src, 1.0)]
        for normal_axis, plane, coef in reflectors:  # mirror the source in an axis-aligned plane
            img = src.copy()
            img[normal_axis] = 2 * plane - img[normal_axis]
            paths.append((img, coef))
        for s, coef in paths:
            r = np.linalg.norm(s - p)
            out[:, m] += delayed(sig, t_emit_s + r / c_mm_s + delays_us[m] * 1e-6, n_out, coef * 1000.0 / r)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--kind", choices=["thrush", "warbler"], default="thrush")
    ap.add_argument("--samples", type=int, default=40)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--snr-db", type=float, default=35.0)
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    mics, stations = geometry()
    cen = mics.mean(axis=0)
    temp_c = 21.0
    c_mm_s = 331.3 * math.sqrt(1 + temp_c / 273.15) * 1000.0
    delays_us = rng.normal(0, 1.0, 8)
    delays_us -= delays_us.mean()
    root = Path(a.out) / f"synth-{a.kind}"
    (root / "samples").mkdir(parents=True, exist_ok=True)
    gen = thrush if a.kind == "thrush" else warbler
    (root / "dataset.json").write_text(json.dumps({"schema": 1, "name": root.name, "kind": a.kind, "generator": {"synthetic": True, "seed": a.seed}, "created_utc": "synthetic"}, indent=1))
    index = []
    reflectors = [(2, -45.0, 0.35), (2, 1500.0, 0.5)]  # board plane under the ports, ceiling
    for s in range(a.samples):
        sid = f"synth-{a.kind}-{s:04d}"
        az, el, rng_mm = rng.uniform(0, 360), rng.uniform(10, 75), rng.uniform(700, 2000)
        u = np.array([math.cos(math.radians(el)) * math.cos(math.radians(az)), math.cos(math.radians(el)) * math.sin(math.radians(az)), math.sin(math.radians(el))])
        src = cen + rng_mm * u
        call, spec = gen(rng)
        spec["seed"] = int(rng.integers(1 << 31))
        ch = chirp()
        t_c1 = 0.3
        t_call = t_c1 + len(ch) / FS + 0.9
        t_c2 = t_call + len(call) / FS + 0.9
        n_out = int((t_c2 + len(ch) / FS + 0.6) * FS)
        x = np.zeros((n_out, 8))
        for sig, t in ((ch, t_c1), (call, t_call), (ch, t_c2)):
            x += render(sig, t, src, mics, delays_us, n_out, c_mm_s, reflectors)
        level = np.sqrt(np.mean(x[int(t_call * FS) : int((t_call + len(call) / FS) * FS)] ** 2))
        noise = rng.normal(0, level * 10 ** (-a.snr_db / 20), x.shape)
        rumble = np.convolve(rng.normal(0, 1, n_out), np.ones(120) / 120, mode="same")  # < ~200 Hz, common to all mics
        x += noise + (3 * level / (rumble.std() + 1e-12)) * rumble[:, None]
        x *= 0.25 / np.abs(x).max()
        d = root / "samples" / sid
        d.mkdir(exist_ok=True)
        (np.clip(x, -1, 1) * 32767).astype("<i2").tofile(d / "audio.pcm")
        f_emit = t_call * FS
        f_end = f_emit + len(call)
        pb, pa = rng.uniform(0.1, 0.3), rng.uniform(0.1, 0.3)
        win = [int(f_emit - pb * FS), int(f_end + pa * FS)]
        (d / "input.json").write_text(json.dumps({
            "schema": 1, "sample_id": sid, "dataset": root.name, "fs": FS, "channels": 8, "frames": n_out, "start_unix_us": None,
            "channel_ports": PORTS, "channel_stations": stations,
            "geometry": {"mics_mm": mics.tolist(), "delays_us": delays_us.tolist(), "model_sigma_us": 1.0, "source": "nominal"},
            "temp_c": temp_c, "temp_source": "default", "gaps": [], "calls": [{"index": 0, "window": win}],
        }, indent=1))
        dirs = {"az_deg": az, "el_deg": el, "source_mm": src.tolist()}
        (d / "labels.json").write_text(json.dumps({
            "schema": 1, "sample_id": sid,
            "calls": [{"index": 0, "emit_frame": f_emit, "emit_unix_us": None, "spec": spec, "pad_before_ms": pb * 1e3, "pad_after_ms": pa * 1e3}],
            "refs": [{"emit_frame": t * FS, "accepted": True, "reject": None, **dirs, "cone95_deg": 0.0, "snr_db": a.snr_db} for t in (t_c1, t_c2)],
            "label": {**dirs, "agreement_deg": 0.0, "flag": "ok"},
            "versions": {"firmware": "synthetic", "server": "synthetic", "calibration": "nominal"},
        }, indent=1))
        index.append({"sample_id": sid, "flag": "ok", "n_calls": 1})
    (root / "index.jsonl").write_text("".join(json.dumps(r) + "\n" for r in index))
    print(f"wrote {len(index)} samples to {root}")


if __name__ == "__main__":
    main()
