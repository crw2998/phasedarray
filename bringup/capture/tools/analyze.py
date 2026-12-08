# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy>=2", "scipy>=1.14", "matplotlib>=3.9"]
# ///
"""Inspect a downloaded capture. These checks do not qualify electrical timing.

uv run --script bringup/capture/tools/analyze.py RECORDING_DIR --output REPORT_DIR
"""
import argparse
import hashlib
import json
from pathlib import Path
import wave
import zlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import signal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    wav = args.recording / "all-slots.wav"
    with wave.open(str(wav)) as w:
        assert w.getsampwidth() == 2, "16-bit PCM required"
        fs, channels, frames = w.getframerate(), w.getnchannels(), w.getnframes()
        raw = w.readframes(frames)
    x = np.frombuffer(raw, dtype="<i2").reshape(-1, channels)
    y = x.astype(float) - x.mean(axis=0)
    metadata = json.loads((args.recording / "capture.json").read_text())
    frequency, psd = signal.welch(y, fs, nperseg=4096, noverlap=2048, axis=0)
    df = frequency[1] - frequency[0]
    bands = [(0, 100), (100, 300), (300, 3000), (3000, 10000), (10000, fs / 2)]
    report = {
        "source_wav_sha256": hashlib.sha256(wav.read_bytes()).hexdigest(),
        "sample_rate_nominal": fs, "channels": channels, "frames": frames,
        "duration_nominal_seconds": frames / fs,
        "payload_crc32": zlib.crc32(raw),
        "crc_matches_metadata": zlib.crc32(raw) == metadata["device"]["crc32"],
        "metadata_acquisition_us": metadata["device"]["elapsed_us"],
        "zero_lag_correlation": np.corrcoef(y.T).tolist(),
        "slots": [], "pairs": [],
        "limitations": [
            "Physical ports have not been identified by localized stimulus.",
            "Software integrity checks do not prove electrical setup/hold margins or absolute clock accuracy.",
            "Speech provides little excitation in 3-10 kHz; use controlled tones/sweep and silence to assess that band.",
            "Lag correlation depends on source positions and room reflections, not just capture synchronization.",
        ],
    }
    block_bytes = 128 * channels * 2
    blocks = [raw[i:i + block_bytes] for i in range(0, len(raw) - block_bytes + 1, block_bytes)]
    report["repeated_complete_128_frame_blocks"] = len(blocks) - len(set(blocks))
    step = np.abs(np.diff(x.astype(np.int32), axis=0))
    boundary = (np.arange(1, frames) % 128) == 0
    for ch in range(channels):
        mono = args.recording / f"slot-{ch}.wav"
        with wave.open(str(mono)) as w:
            same = w.getframerate() == fs and w.getnchannels() == 1 and w.getsampwidth() == 2 and w.readframes(w.getnframes()) == x[:, ch].astype("<i2").tobytes()
        report["slots"].append({
            "slot": ch, "mono_matches": same,
            "dc_counts": float(x[:, ch].mean()),
            "ac_rms_counts": float(np.sqrt(np.mean(y[:, ch] ** 2))),
            "clipped": int(np.count_nonzero((x[:, ch] == -32768) | (x[:, ch] == 32767))),
            "maximum_step_counts": int(step[:, ch].max()),
            "boundary_step_rms_counts": float(np.sqrt(np.mean(step[boundary, ch].astype(float) ** 2))),
            "other_step_rms_counts": float(np.sqrt(np.mean(step[~boundary, ch].astype(float) ** 2))),
            "band_rms_counts": {f"{lo:g}-{hi:g}_Hz": float(np.sqrt(psd[(frequency >= lo) & (frequency < hi), ch].sum() * df)) for lo, hi in bands},
        })
    for a in range(channels):
        for b in range(a):
            corr = signal.correlate(y[:, a], y[:, b], mode="full", method="fft")
            center = frames - 1
            window = corr[center - 128:center + 129]
            k = int(np.argmax(window))
            norm = np.linalg.norm(y[:, a]) * np.linalg.norm(y[:, b])
            report["pairs"].append({"slots": [a, b], "sample_identical": bool(np.array_equal(x[:, a], x[:, b])), "constant_difference": bool(np.ptp(x[:, a].astype(np.int32) - x[:, b]) == 0), "maximum_correlation_within_128_samples": float(window[k] / norm) if norm else None, "lag_samples": k - 128})
    (args.output / "analysis.json").write_text(json.dumps(report, indent=2) + "\n")
    fig, axes = plt.subplots(channels, 1, figsize=(11, 12), sharex=True)
    # Show min/max per 10 ms bin without hiding short peaks through subsampling.
    n = int(fs * .01)
    t = (np.arange(frames // n) + .5) * n / fs
    for ch, ax in enumerate(np.atleast_1d(axes)):
        bins = y[:len(t) * n, ch].reshape(-1, n)
        ax.fill_between(t, bins.min(axis=1), bins.max(axis=1), alpha=.65)
        ax.set_ylabel(f"Slot {ch}\ncounts")
        ax.grid(alpha=.2)
    axes[-1].set_xlabel("Time (s)")
    fig.suptitle("Eight-microphone capture: DC removed, 10 ms min/max envelopes")
    fig.tight_layout()
    fig.savefig(args.output / "waveforms.png", dpi=140)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(11, 5))
    for ch in range(channels):
        ax.plot(frequency / 1000, 10 * np.log10(np.maximum(psd[:, ch], 1e-20) / 32768 ** 2), label=f"Slot {ch}", linewidth=.8)
    ax.axvspan(3, 10, color="gray", alpha=.12, label="Target call band")
    ax.set(xlabel="Frequency (kHz)", ylabel="PSD (dBFS/Hz, reference 32768 counts)", xlim=(0, fs / 2000), ylim=(-165, -65))
    ax.grid(alpha=.2)
    ax.legend(ncol=5)
    fig.tight_layout()
    fig.savefig(args.output / "spectra.png", dpi=150)
    plt.close(fig)
    peak = int(np.argmax(step[:, -1])) + 1
    lo, hi = max(0, peak - 100), min(frames, peak + 100)
    fig, ax = plt.subplots(figsize=(11, 4))
    for ch in range(channels):
        ax.plot(np.arange(lo, hi) / fs, y[lo:hi, ch], label=f"Slot {ch}", linewidth=.8)
    ax.set(xlabel="Time (s)", ylabel="DC-removed PCM counts", title="Largest adjacent-sample step in slot 7: context across channels")
    ax.grid(alpha=.2)
    ax.legend(ncol=4)
    fig.tight_layout()
    fig.savefig(args.output / "transient.png", dpi=150)
    plt.close(fig)
    print(json.dumps({"crc_matches": report["crc_matches_metadata"], "all_mono_match": all(s["mono_matches"] for s in report["slots"]), "repeated_blocks": report["repeated_complete_128_frame_blocks"], "slot_7_peak_step_time_seconds": peak / fs, "maximum_pair_correlation": max(p["maximum_correlation_within_128_samples"] for p in report["pairs"])}))


if __name__ == "__main__":
    main()
