"""Regenerate eval.ipynb from the cell sources below (keeps the notebook
reviewable as plain Python):  uv run --with nbformat python make_notebook.py"""
CELLS = []  # ("md" | "code", source); also used by make_thin_md.py
md = lambda s: CELLS.append(("md", s.strip()))
code = lambda s: CELLS.append(("code", s.strip()))

md(r"""
# PACAL bird-call localization: evaluation

Scores localization **models** on recorded **datasets** (schema: `calibration/DATASET.md`).

**Rules** (enforced in `pacal_dataset.evaluate`):
- A model is a function `model(inp: SampleInput, call: CallInput) -> Estimate`. It sees only the inputs: the raw
  8-channel audio of the sample, the array geometry and calibrated channel delays, the temperature, and a **coarse**
  window around each call (the call plus 100-300 ms of random padding on each side).
- Labels (reference-chirp direction, exact emit times, the call's true parameters) are read only after the model has
  answered, and only by the scoring code. Parameters appear in the results for *analysis* (error vs pitch, etc.), never
  as model input.

**Definitions**
- **Label direction**: the mean of the two reference chirps' directions (standard calibration chirp, same position),
  from the array centroid. Its own accuracy is roughly 1 deg (`label_agreement_deg` is the two chirps' disagreement), so
  errors below ~1 deg are not resolvable.
- **Error**: great-circle angle between the model's direction and the label direction.
- **accept_rate**: share of calls the model answered (`Estimate.accepted`). `err_*` and `within_*` are over answered calls;
  `all_within_5deg` counts answered calls within 5 deg over **all** calls, so declining hard calls does not improve it.
- **cone_coverage**: share of answered calls whose error is within the model's own 95 % cone (should be ~0.95).
""")

code(r"""
import os, json, time
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

from pacal_dataset import Dataset, Estimate, SampleInput, CallInput, evaluate, summarize, by_bins, print_table
import baselines

# Datasets to evaluate: directories containing dataset.json. On the app host they live in
# /mnt/agent/appdata/phasedarray-cal/datasets/<name>; a downloaded tar extracts to the same layout.
REAL = Path("/mnt/agent/appdata/phasedarray-cal/datasets")
SYNTH = Path("/mnt/agent/scratch/phasedarray-eval-synth")  # synthetic stand-in (synth_dataset.py)
ROOT = Path(os.environ["PACAL_DATASETS"]) if os.environ.get("PACAL_DATASETS") else REAL

def has_samples(p):
    idx = p / "index.jsonl"
    return (p / "dataset.json").exists() and idx.exists() and any(l.strip() for l in idx.read_text().splitlines())

DATASETS = [p for p in sorted(ROOT.iterdir()) if has_samples(p)]
if not DATASETS and ROOT == REAL:
    print(f"No recorded samples in {REAL} yet: using the SYNTHETIC stand-in datasets in {SYNTH}.")
    ROOT = SYNTH
    DATASETS = [p for p in sorted(ROOT.iterdir()) if has_samples(p)]
FLAGS = ("ok",)      # samples to use: "ok" only (excludes "moved" / "ref_rejected")
LIMIT = None         # max samples per dataset (None = all)
print("datasets:", [p.name for p in DATASETS])
""")

md("## Datasets")

code(r"""
def sky_xy(az_deg, el_deg):
    # Same view as the app's sky plots: from above, centre = straight up, edge = horizon,
    # +X to the right, +Y (rear) to the top.
    r = (90 - np.asarray(el_deg)) / 90
    a = np.radians(az_deg)
    return r * np.cos(a), r * np.sin(a)

def sky_axes(ax, title):
    t = np.linspace(0, 2 * np.pi, 200)
    for e in (0, 30, 60):
        rr = (90 - e) / 90
        ax.plot(rr * np.cos(t), rr * np.sin(t), lw=0.5, color="0.7")
    ax.set_aspect("equal"); ax.set_xlim(-1.05, 1.05); ax.set_ylim(-1.05, 1.05); ax.axis("off"); ax.set_title(title)

for p in DATASETS:
    ds = Dataset(p)
    idx = ds.index()
    flags = {}
    for r in idx:
        flags[r["flag"]] = flags.get(r["flag"], 0) + 1
    labs = [ds.load_labels(r["sample_id"]) for r in idx]  # overview only; never passed to models
    print(f"{ds.name}: kind={ds.meta.get('kind')} samples={len(idx)} flags={flags} calls={sum(len(l['calls']) for l in labs)}")
    fig, axs = plt.subplots(1, 2, figsize=(9, 4))
    ok = [l for l in labs if l["label"]["flag"] in FLAGS]
    x, y = sky_xy([l["label"]["az_deg"] for l in ok], [l["label"]["el_deg"] for l in ok])
    sky_axes(axs[0], f"{ds.name}: label directions")
    axs[0].scatter(x, y, s=12)
    means = [c["spec"].get("mean_hz") for l in ok for c in l["calls"] if c["spec"].get("mean_hz") is not None]
    axs[1].hist(means, bins=20); axs[1].set_xlabel("call mean pitch (Hz)"); axs[1].set_title("call parameters")
    plt.tight_layout(); plt.show()
""")

md(r"""
## Label QA

A label is wrong when a reference chirp locked onto a reflection (usually the ceiling): the label then points at the
reflection's image source. The direct sound always arrives first, so `label_qa` steers a beam over all directions and
measures energy arriving 1-12 ms *before* the label's arrival (`early_db`, relative to the label's peak). Clean labels
sit near -25 to -30 dB; a locked label shows the direct sound there, within a few dB, typically from the same azimuth
and a lower elevation. Suspects (above `QA_THRESHOLD_DB`) are excluded from the evaluation below and listed here;
delete them in the app if they are wrong.
""")

code(r"""
from label_qa import qa_dataset

QA_THRESHOLD_DB = -10.0
QA = {}
EXCLUDE = {}   # dataset name -> sample ids left out of the evaluation
for p in DATASETS:
    ds = Dataset(p)
    rows = qa_dataset(ds, flags=FLAGS, threshold_db=QA_THRESHOLD_DB)
    QA[ds.name] = rows
    sus = [r for r in rows if r["suspect"]]
    EXCLUDE[ds.name] = {r["sample_id"] for r in sus}
    med = np.median([r["early_db"] for r in rows]) if rows else float("nan")
    print(f"{ds.name}: {len(rows)} samples checked, median early_db {med:.1f} dB, {len(sus)} suspect(s)")
    for r in sorted(sus, key=lambda r: -r["early_db"]):
        print(f"  {r['sample_id']}: {r['early_db']:+.1f} dB, {r['early_ms']:.1f} ms before the label, from az/el "
              f"{r['early_az_deg']:.0f}/{r['early_el_deg']:.0f}; label az/el {r['label_az_deg']:.0f}/{r['label_el_deg']:.0f}")
""")

md(r"""
## Models

`baselines.py` holds the zero rungs (plain cross-correlation raw / band-limited, GCC-PHAT; no validation).
Add a model by defining a function with the same signature and putting it in `MODELS`.
""")

code(r"""
def my_model(inp: SampleInput, call: CallInput) -> Estimate:
    # Template: replace with a real method. inp.audio[call.window[0]:call.window[1]] is the call region.
    return baselines.cc_band(inp, call)

MODELS = {
    "cc_raw": baselines.cc_raw,
    "cc_band": baselines.cc_band,
    "gcc_phat": baselines.gcc_phat,
    # "my_model": my_model,
}
""")

md("## Run")

code(r"""
RESULTS = {}   # (dataset, model) -> rows
for p in DATASETS:
    ds = Dataset(p)
    for name, model in MODELS.items():
        t0 = time.time()
        RESULTS[(ds.name, name)] = evaluate(ds, model, name, flags=FLAGS, limit=LIMIT, exclude=EXCLUDE.get(ds.name, ()))
        print(f"{ds.name:24s} {name:12s} {len(RESULTS[(ds.name, name)]):4d} calls in {time.time() - t0:.1f} s")

out = Path("results") / time.strftime("%Y%m%d-%H%M%S")
out.mkdir(parents=True, exist_ok=True)
(out / "rows.json").write_text(json.dumps({f"{d}|{m}": r for (d, m), r in RESULTS.items()}, indent=0, default=float))
print("saved", out / "rows.json")
""")

md("## Summary")

code(r"""
for p in DATASETS:
    name = Dataset(p).name
    print(f"\n{name}")
    print_table({m: summarize(RESULTS[(name, m)]) for m in MODELS})
""")

code(r"""
fig, axs = plt.subplots(1, len(DATASETS), figsize=(5 * len(DATASETS), 3.6), squeeze=False)
for ax, p in zip(axs[0], DATASETS):
    name = Dataset(p).name
    for m in MODELS:
        rows = RESULTS[(name, m)]
        e = np.sort([r["err_deg"] for r in rows if r["accepted"]])
        if len(e):
            # Fraction of ALL calls answered within x deg (declined calls never count).
            ax.step(e, np.arange(1, len(e) + 1) / len(rows), where="post", label=m)
    ax.set_xscale("log"); ax.set_xlim(0.3, 180); ax.set_ylim(0, 1); ax.grid(alpha=0.3)
    ax.set_xlabel("direction error (deg)"); ax.set_ylabel("share of all calls"); ax.set_title(name); ax.legend()
plt.tight_layout(); plt.show()
""")

md("## Error vs call parameters")

code(r"""
def binned_median(rows, key, edges):
    out = []
    for s in by_bins(rows, key, edges):
        out.append(s["err_median_deg"])
    return np.array(out)

PARAMS = {  # column -> bin edges; columns come from labels.json call spec (analysis only)
    "spec_mean_hz": None,
    "spec_cycles": [3, 5, 8, 13, 20, 32, 50.01],
}
for p in DATASETS:
    name = Dataset(p).name
    for key, edges in PARAMS.items():
        vals = [r.get(key) for r in RESULTS[(name, next(iter(MODELS)))] if isinstance(r.get(key), (int, float))]
        if not vals:
            continue
        edges = edges or list(np.linspace(min(vals), max(vals) + 1e-6, 7))
        mids = 0.5 * (np.array(edges[:-1]) + np.array(edges[1:]))
        plt.figure(figsize=(5, 3.2))
        for m in MODELS:
            plt.plot(mids, binned_median(RESULTS[(name, m)], key, edges), "o-", label=m)
        plt.xlabel(key); plt.ylabel("median error (deg)"); plt.title(name); plt.grid(alpha=0.3); plt.legend()
        if key == "spec_cycles":
            plt.xscale("log")
        plt.tight_layout(); plt.show()
""")

md("## Where each model fails")

code(r"""
for p in DATASETS:
    ds = Dataset(p)
    fig, axs = plt.subplots(1, len(MODELS), figsize=(4 * len(MODELS), 4), squeeze=False)
    for ax, m in zip(axs[0], MODELS):
        rows = [r for r in RESULTS[(ds.name, m)] if r["accepted"]]
        x, y = sky_xy([r["label_az_deg"] for r in rows], [r["label_el_deg"] for r in rows])
        sky_axes(ax, f"{ds.name}: {m}")
        sc = ax.scatter(x, y, c=np.clip([r["err_deg"] for r in rows], 0, 30), s=18, cmap="viridis_r", vmin=0, vmax=30)
    fig.colorbar(sc, ax=axs[0].tolist(), shrink=0.8, label="error (deg, clipped at 30)")
    plt.show()

WORST = 10
for (name, m), rows in RESULTS.items():
    bad = sorted([r for r in rows if r["accepted"]], key=lambda r: -r["err_deg"])[:WORST]
    print(f"\n{name} / {m}: worst {len(bad)}")
    for r in bad:
        print(f"  {r['sample_id']} call {r['call']}: err {r['err_deg']:.1f} deg  label az/el {r['label_az_deg']:.0f}/{r['label_el_deg']:.0f}"
              f"  spec mean {r.get('spec_mean_hz', float('nan')):.0f} Hz cycles {r.get('spec_cycles', float('nan'))}")
""")

if __name__ == "__main__":
    import nbformat as nbf

    nb = nbf.v4.new_notebook()
    nb["cells"] = [nbf.v4.new_markdown_cell(src) if kind == "md" else nbf.v4.new_code_cell(src) for kind, src in CELLS]
    nb["metadata"]["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    nbf.write(nb, "eval.ipynb")
    print("wrote eval.ipynb with", len(CELLS), "cells")
