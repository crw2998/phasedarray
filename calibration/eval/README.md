# Bird-call localization: offline evaluation

Thin Python harness for scoring localization methods on recorded datasets
(the app's Dataset screen; layout in `../DATASET.md`). Nothing here runs in
the live server or the app.

| file | what |
|---|---|
| `pacal_dataset.py` | loader + scoring. Models get a `SampleInput` (audio, geometry, delays, temperature, coarse call windows) and return an `Estimate`; `labels.json` is read only afterwards, by the scorer. |
| `baselines.py` | zero-rung models: `cc_raw` (plain cross-correlation, unfiltered), `cc_band` (plain, band-limited to the call's blindly estimated band), `gcc_phat` (same band, PHAT). Pair lags -> far-field least-squares direction; no validation. |
| `eval.ipynb` | the notebook: dataset overview, run models, summary table, error CDFs, error vs call parameters, failure maps, worst calls. Generated from `make_notebook.py` (edit that, then regenerate). |
| `make_thin_md.py` | builds the Thin notebook **"Bird-call localization eval"** (doc `LxDAZ-ObGl`, folder Phased array) from these files: the modules become code cells, then the evaluation cells. Thin is where it's reviewed and run. |
| `synth_dataset.py` | writes a synthetic dataset in the same schema (board reflector, ceiling, rumble, noise) for testing models and the harness before real data exists. |

On Thin (Python 3.13, numpy, matplotlib; the kernel runs where `thin py run` runs, so on an agent VM, where /mnt/agent holds the datasets):

```sh
python3 make_thin_md.py > /tmp/eval-thin.md     # after editing the .py files here
mkdir -p /tmp/thin-eval-wd && cd /tmp/thin-eval-wd   # clean dir: a run publishes its working directory into the doc
thin py run LxDAZ-ObGl                           # restart the kernel, run every cell, write outputs
```

Locally (from this directory; `uv` provides the packages):

```sh
# datasets on the app host (default) or wherever a downloaded tar was extracted
export PACAL_DATASETS=/mnt/agent/appdata/phasedarray-cal/datasets
uvx --with numpy --with matplotlib jupyter lab eval.ipynb
# headless:
uv run --with numpy --with matplotlib --with nbconvert --with ipykernel \
  jupyter nbconvert --to notebook --execute eval.ipynb --output-dir /tmp --output eval-out.ipynb
# synthetic test data:
uv run --with numpy python synth_dataset.py /tmp/pacal-synth --kind thrush --samples 30
uv run --with numpy python synth_dataset.py /tmp/pacal-synth --kind warbler --samples 30 --seed 2
PACAL_DATASETS=/tmp/pacal-synth uvx --with numpy --with matplotlib jupyter lab eval.ipynb
```

Add a model: a function `f(inp: SampleInput, call: CallInput) -> Estimate`,
added to `MODELS` in the notebook (or in a module next to `baselines.py`).
Set `Estimate.accepted=False` to decline a call, and `cone95_deg` if the model
estimates its own uncertainty (scored as `cone_coverage`).

Synthetic sanity check (30 calls each; not real data):

| model | thrush median / p90 | warbler median / p90 |
|---|---|---|
| cc_raw | 16.1 / 58 deg | 38.5 / 127 deg |
| cc_band | 9.8 / 18 deg | 3.0 / 33 deg |
| gcc_phat | 12.4 / 125 deg | 11.1 / 64 deg |

Isolated impairments (8 calls, 1.2 m): clean, all three ~0.6 deg; correlated
low-frequency rumble breaks `cc_raw` (7 / 40 deg) but not the band-limited
two; the board reflector 4.5 cm under the ports costs every method ~8 deg on
the 250 ms thrush and ~1 deg on the 75 ms warbler.
