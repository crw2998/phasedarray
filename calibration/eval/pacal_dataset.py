"""Load PACAL bird-call datasets and score localization models against them.

Dataset layout: calibration/DATASET.md (schema 1). In short, per sample:
  audio.pcm    s16le, 8 interleaved channels, 24 kHz
  input.json   what a model may use: geometry, temperature, coarse call windows
  labels.json  truth: reference-chirp direction, exact emit times, call params

Rule enforced here: a model is called with a `SampleInput` (input.json +
audio only). `labels.json` is read only after the model has returned, and only
by the scoring code. Sample selection by flag uses index.jsonl, which is a
label-side file read by the harness, never passed to a model.

Conventions (same as the app's sky plots): azimuth from +X toward +Y,
elevation above the array's XY plane, both in degrees, as seen from the
centroid of the eight microphones.
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import numpy as np

SCHEMA = 1


# ---------------------------------------------------------------- inputs (what a model sees)
@dataclass(frozen=True)
class CallInput:
    index: int
    window: tuple[int, int]  # [start, end) frames: the call plus 100-300 ms random padding each side


@dataclass(frozen=True)
class SampleInput:
    sample_id: str
    dataset: str
    fs: float
    audio: np.ndarray  # float32 [frames, 8], full scale = 1.0, channel order as channel_ports
    channel_ports: tuple[str, ...]
    mics_mm: np.ndarray  # [8, 3], by channel
    delays_us: np.ndarray  # [8], per-channel delay from the calibration (subtract from arrivals)
    model_sigma_us: float
    temp_c: float | None
    gaps: tuple[tuple[int, int], ...]  # zero-filled stream gaps [f0, f1)
    calls: tuple[CallInput, ...]

    def sound_speed_mm_per_us(self, default_temp_c: float = 21.0) -> float:
        t = self.temp_c if self.temp_c is not None else default_temp_c
        return 331.3 * math.sqrt(1.0 + t / 273.15) / 1000.0

    def centroid_mm(self) -> np.ndarray:
        return self.mics_mm.mean(axis=0)


@dataclass
class Estimate:
    """A model's answer for one call. accepted=False means the model declines
    to give a direction (it may still fill az/el for diagnostics; they are
    then not scored as an answer)."""

    az_deg: float | None = None
    el_deg: float | None = None
    cone95_deg: float | None = None  # None: the model gives no uncertainty
    accepted: bool = True
    reason: str | None = None
    extra: dict = field(default_factory=dict)


Model = Callable[[SampleInput, CallInput], Estimate]


# ---------------------------------------------------------------- dataset access
class Dataset:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.meta = json.loads((self.path / "dataset.json").read_text())
        if self.meta.get("schema") != SCHEMA:
            raise ValueError(f"unsupported dataset schema {self.meta.get('schema')}")
        self.name = self.meta["name"]

    def index(self) -> list[dict]:
        idx = self.path / "index.jsonl"
        if idx.exists():
            return [json.loads(l) for l in idx.read_text().splitlines() if l.strip()]
        # Fallback: every sample directory, flag read from its labels (harness side).
        out = []
        for d in sorted((self.path / "samples").iterdir()):
            if (d / "input.json").exists():
                lab = json.loads((d / "labels.json").read_text())
                out.append({"sample_id": d.name, "flag": lab["label"]["flag"], "n_calls": len(lab["calls"])})
        return out

    def sample_ids(self, flags: Iterable[str] | None = ("ok",)) -> list[str]:
        keep = None if flags is None else set(flags)
        return [r["sample_id"] for r in self.index() if keep is None or r["flag"] in keep]

    def load_input(self, sample_id: str) -> SampleInput:
        d = self.path / "samples" / sample_id
        j = json.loads((d / "input.json").read_text())
        if j.get("schema") != SCHEMA:
            raise ValueError(f"{sample_id}: unsupported input schema")
        n_ch = int(j["channels"])
        raw = np.fromfile(d / "audio.pcm", dtype="<i2")
        audio = (raw.reshape(-1, n_ch).astype(np.float32) / 32768.0)
        g = j["geometry"]
        return SampleInput(
            sample_id=sample_id,
            dataset=j["dataset"],
            fs=float(j["fs"]),
            audio=audio,
            channel_ports=tuple(j["channel_ports"]),
            mics_mm=np.asarray(g["mics_mm"], dtype=float),
            delays_us=np.asarray(g.get("delays_us") or [0.0] * n_ch, dtype=float),
            model_sigma_us=float(g.get("model_sigma_us") or 0.0),
            temp_c=j.get("temp_c"),
            gaps=tuple(tuple(x) for x in j.get("gaps", [])),
            calls=tuple(CallInput(int(c["index"]), (int(c["window"][0]), int(c["window"][1]))) for c in j["calls"]),
        )

    def load_labels(self, sample_id: str) -> dict:
        return json.loads((self.path / "samples" / sample_id / "labels.json").read_text())


# ---------------------------------------------------------------- geometry helpers
def unit_from_az_el(az_deg: float, el_deg: float) -> np.ndarray:
    az, el = math.radians(az_deg), math.radians(el_deg)
    return np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])


def az_el_from_unit(u: np.ndarray) -> tuple[float, float]:
    u = np.asarray(u, dtype=float)
    u = u / np.linalg.norm(u)
    return math.degrees(math.atan2(u[1], u[0])) % 360.0, math.degrees(math.asin(max(-1.0, min(1.0, u[2]))))


def angle_between_deg(a: np.ndarray, b: np.ndarray) -> float:
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    return math.degrees(math.acos(max(-1.0, min(1.0, float(a @ b)))))


# ---------------------------------------------------------------- scoring
def _flatten(prefix: str, d: dict) -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(_flatten(f"{prefix}{k}_", v))
        elif isinstance(v, (int, float, str, bool)) or v is None:
            out[f"{prefix}{k}"] = v
    return out


def evaluate(ds: Dataset, model: Model, name: str | None = None, flags: Iterable[str] | None = ("ok",), limit: int | None = None, exclude: Iterable[str] = ()) -> list[dict]:
    """Run `model` on every call of the selected samples (minus `exclude`,
    e.g. the label-QA suspects); one row per call.

    Error = angle between the model's direction and the label direction (the
    mean of the two reference chirps' directions). Rejected calls get no error.
    """
    name = name or getattr(model, "__name__", "model")
    rows = []
    skip = set(exclude)
    for sid in [s for s in ds.sample_ids(flags) if s not in skip][:limit]:
        inp = ds.load_input(sid)
        answers = {}
        for call in inp.calls:
            t0 = time.perf_counter()
            try:
                est = model(inp, call)
            except Exception as e:  # a crashing model is a rejection, not a harness failure
                est = Estimate(accepted=False, reason=f"exception: {e!r}")
            answers[call.index] = (est, (time.perf_counter() - t0) * 1e3)
        # Labels are read only now, after the model has answered every call of this sample.
        lab = ds.load_labels(sid)
        truth = lab["label"]
        u_true = unit_from_az_el(truth["az_deg"], truth["el_deg"])
        for c in lab["calls"]:
            est, ms = answers.get(c["index"], (Estimate(accepted=False, reason="no answer"), 0.0))
            has_dir = est.az_deg is not None and est.el_deg is not None
            err = angle_between_deg(unit_from_az_el(est.az_deg, est.el_deg), u_true) if (est.accepted and has_dir) else None
            row = {
                "model": name,
                "dataset": ds.name,
                "sample_id": sid,
                "call": c["index"],
                "accepted": bool(est.accepted and has_dir),
                "reason": est.reason,
                "az_deg": est.az_deg,
                "el_deg": est.el_deg,
                "cone95_deg": est.cone95_deg,
                "err_deg": err,
                "covered": (err <= est.cone95_deg) if (err is not None and est.cone95_deg is not None) else None,
                "runtime_ms": ms,
                "label_az_deg": truth["az_deg"],
                "label_el_deg": truth["el_deg"],
                "label_agreement_deg": truth.get("agreement_deg"),
            }
            row.update(_flatten("spec_", c.get("spec", {})))
            row.update({f"x_{k}": v for k, v in est.extra.items() if isinstance(v, (int, float, str, bool))})
            rows.append(row)
    return rows


def summarize(rows: list[dict]) -> dict:
    """Headline numbers for one model on one dataset."""
    n = len(rows)
    acc = [r for r in rows if r["accepted"]]
    errs = np.array([r["err_deg"] for r in acc], dtype=float)
    cov = [r["covered"] for r in acc if r["covered"] is not None]
    pct = lambda q: float(np.percentile(errs, q)) if len(errs) else float("nan")
    return {
        "calls": n,
        "accepted": len(acc),
        "accept_rate": len(acc) / n if n else float("nan"),
        "err_median_deg": pct(50),
        "err_p90_deg": pct(90),
        "within_2deg": float(np.mean(errs <= 2)) if len(errs) else float("nan"),
        "within_5deg": float(np.mean(errs <= 5)) if len(errs) else float("nan"),
        "within_10deg": float(np.mean(errs <= 10)) if len(errs) else float("nan"),
        # Share of ALL calls answered within 5 deg: rejecting hard calls does not help this one.
        "all_within_5deg": float(np.sum(errs <= 5) / n) if n else float("nan"),
        "cone_coverage": float(np.mean(cov)) if cov else float("nan"),
        "runtime_ms_median": float(np.median([r["runtime_ms"] for r in rows])) if n else float("nan"),
    }


def by_bins(rows: list[dict], key: str, edges: list[float]) -> list[dict]:
    """summarize() per bin of a numeric column (e.g. spec_mean_hz, spec_cycles)."""
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = [r for r in rows if isinstance(r.get(key), (int, float)) and lo <= r[key] < hi]
        s = summarize(sel)
        s.update({"bin": f"{lo:g}-{hi:g}"})
        out.append(s)
    return out


def print_table(summaries: dict[str, dict], cols: tuple[str, ...] = ("calls", "accept_rate", "err_median_deg", "err_p90_deg", "within_5deg", "all_within_5deg", "cone_coverage", "runtime_ms_median")) -> None:
    w = max(len(k) for k in summaries) + 2
    print("model".ljust(w) + "".join(c[:16].rjust(17) for c in cols))
    for name, s in summaries.items():
        cells = []
        for c in cols:
            v = s.get(c)
            cells.append((f"{v:.3f}" if isinstance(v, float) else str(v)).rjust(17))
        print(name.ljust(w) + "".join(cells))
