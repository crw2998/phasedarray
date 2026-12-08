# Bird-call datasets: recording protocol and file schema

The phone app's **Dataset** card records real samples of randomized
bird-like calls from the array, each labelled with a ground-truth direction
from two reference chirps, so localization methods can be developed and
ablated on real recordings. Code: `core/src/dataset.rs` (generators, plan,
labelling, files), `server/src/dataset.rs` (capture, WebSocket messages,
download), `web/dataset.js` (the card). Evaluation happens outside this
repository's Rust code (a Python notebook reads the files below).

## One sample

The phone plays, with the phone held still or resting on something:

```
reference chirp | gap | call 0 | gap | (call 1 | gap | call 2 | gap) | reference chirp
```

* **Reference chirp:** the calibration chirp, 2-10 kHz linear, 50 ms.
* **Calls:** 1-3 per sample (screen setting), drawn by the server from the
  dataset's generator with a fresh random seed.
* **Gap:** silence from the end of one item to the start of the next,
  0.9-2.5 s (default 1.0 s): 0.6 s for the room to settle plus the largest
  window padding (0.3 s), so no call window reaches a reference chirp or
  its first 0.6 s of reverberation.
* Emission times are reported in server time exactly like calibration emits
  and probes (Web Audio output timestamp + WebSocket clock sync).
* The server cuts the audio from 0.3 s before the first chirp's reported
  emission to 0.6 s after the last chirp's end, runs each reference chirp
  through the calibration's per-call pipeline (`session::process_call`,
  its usual search window of -0.15 .. +0.5 s around the reported emission)
  with the array model a Returns probe would get (the running session's
  solution, else the newest saved `result.json`, else nominal), and writes
  the sample. No calibration session is created or touched; recording is
  refused while a calibration run is chirping and without device audio.
* **Flag:** `ref_rejected` if either chirp is rejected (or not found),
  else `moved` if the two chirp directions differ by more than the
  threshold (screen setting, default 1 deg), else `ok`. Flagged samples are
  kept.

## Continuous recording

**Start recording** plays samples back to back until **Pause**:

```
[tick] sample | move time | [tick] sample | move time | ...
```

* **Move time:** screen setting, 1.5-15 s, default 2.5 s. It runs from the
  end of a sample's last chirp to the next sample's first chirp. The screen
  shows a large **Hold still** (red) or **Move** (green) with a countdown,
  and Android phones vibrate at each change.
* **Tick:** optional, on by default. A quiet 60 ms 1.2 kHz tick 0.8 s before
  each sample's first chirp, meaning "hold still now". With the 1.5 s
  minimum move time it falls outside every sample's audio: after the
  previous sample's 0.6 s tail, and before the next one's 0.3 s lead.
* **Next plan:** the phone asks for it as soon as the current sample starts,
  and schedules it on the audio clock right away.
* **Reporting:** a sample's emissions are reported only once it has played
  in full. Pause stops the sample being played; it is never reported, and
  its plan expires on the server.
* **Saving:** the server saves samples in the background, one at a time, in
  order. Each result reaches the phone a few seconds after its sample,
  while later samples play.
* **Server busy:** while 6 samples are waiting to be saved, the server
  refuses new plans with "busy", and the phone asks again 1.5 s later.
* **Automatic pause:** recording pauses when the server refuses a plan (a
  calibration run is chirping, or there is no device audio), and when the
  app goes to the background.

## Layout

```
data_dir/datasets/<name>/
  dataset.json
  index.jsonl
  samples/<sample_id>/audio.pcm
  samples/<sample_id>/input.json      <- the only file a model may read besides audio.pcm
  samples/<sample_id>/labels.json
```

`<name>`: lower-case letters, digits, `-`, `_` (1-40). The datasets
`thrush` and `warbler` are created with the default generators when the
server starts. `<sample_id>` is the UTC time plus a random suffix,
`YYYYMMDD-HHMMSS-xxxx` (sorts by time). A sample is complete once its
`labels.json` exists (written last, to a hidden `.part` name and renamed;
a sample directory without it is incomplete and ignored). The download (`GET /api/datasets/<name>/archive.tar`,
signed-in users, the card's "Download dataset (.tar)") is an uncompressed
tar of `datasets/<name>/` as is, paths `<name>/...`.

On the deployed app `data_dir` is `/mnt/agent/appdata/phasedarray-cal`.

## dataset.json

```json
{
  "schema": 1,
  "name": "thrush",
  "kind": "thrush",
  "generator": {
    "dur_s": 0.25,
    "harmonic": 0.1,
    "mean_pitch": "arithmetic_centre",
    "mean_pitch_dist": "uniform",
    "mean_pitch_hz": [2000.0, 3500.0],
    "span_hz": 1500.0
  },
  "created_utc": "2026-12-02T21:00:00Z"
}
```

`kind` is `thrush` or `warbler`; `generator` holds the ranges and
distribution choices (keys alphabetical):

| kind | key | default | meaning |
|---|---|---|---|
| thrush | `dur_s` | 0.25 | call duration, s |
| thrush | `span_hz` | 1500 | glide span f1 - f0, Hz (upward glide) |
| thrush | `mean_pitch_hz` | [2000, 3500] | mean pitch range, Hz (1500 Hz around 2.75 kHz) |
| thrush | `mean_pitch` | `"arithmetic_centre"` | mean pitch = (f0 + f1) / 2 (the frequency at mid-call is the geometric centre sqrt(f0 f1), 0-2 % lower) |
| thrush | `mean_pitch_dist` | `"uniform"` | |
| thrush | `harmonic` | 0.1 | relative amplitude of the 2nd harmonic (-20 dB) |
| warbler | `dur_s` | 0.075 | call duration, s |
| warbler | `dev_hz` | 750 | FM deviation +-, Hz |
| warbler | `mean_pitch_hz` | [5250, 6750] | carrier range, Hz (1500 Hz around 6 kHz) |
| warbler | `mean_pitch` | `"carrier"` | mean pitch = the FM carrier fc |
| warbler | `mean_pitch_dist` | `"uniform"` | |
| warbler | `cycles` | [3, 50] | FM cycles over the call (40-667 Hz FM rate at 75 ms) |
| warbler | `cycles_dist` | `"log_uniform"` | or `"uniform"`; log-uniform puts as many calls at 3-6 cycles as at 25-50 |
| warbler | `fm_phase_dist` | `"uniform_0_2pi"` | FM start phase |

The ranges are edited on the card ("New dataset, or change the ranges"). A
dataset's ranges can change only while it has no samples, so every sample
of a dataset comes from the generator in its `dataset.json`.

## index.jsonl

One line per complete sample, appended when it is written (rewritten from
the samples if it ever disagrees with them):

```json
{"sample_id":"20261202-120000-ab12","flag":"ok","n_calls":2}
```

## audio.pcm

Signed 16-bit little-endian, interleaved by frame (channel 0..7 in each
frame), 8 channels, 24 kHz, `frames` frames: the device stream (48 kHz PDM,
the firmware's halfband to 24 kHz) from 0.3 s before the first reference
chirp's reported emission to 0.6 s after the last one's end. Stream gaps
(device upload overflow) are zero-filled and listed in `input.json`.
Python: `np.fromfile(path, "<i2").reshape(-1, 8)`.

## input.json

```json
{
  "schema": 1,
  "sample_id": "20261202-120000-ab12",
  "dataset": "thrush",
  "fs": 24000,
  "channels": 8,
  "frames": 107999,
  "start_unix_us": 1700000000000000.0,
  "channel_ports": ["1A", "1B", "2A", "2B", "3A", "3B", "4A", "4B"],
  "channel_stations": [4, 3, 2, 1, 8, 7, 6, 5],
  "geometry": {
    "mics_mm": [[31.223, 40.404, 32.0], [42.112, 15.956, 0.0], "... 8 rows, by channel"],
    "delays_us": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    "model_sigma_us": 4.0,
    "source": "nominal"
  },
  "temp_c": 21.0,
  "temp_source": "manual",
  "gaps": [],
  "calls": [{"index": 0, "window": [27071, 44467]}, {"index": 1, "window": [57760, 76134]}]
}
```

* `start_unix_us`: the device wall clock (SNTP, the stream's clock fit) of
  frame 0; null if the stream had no clock fit.
* `channel_ports` / `channel_stations`: by stream channel.
* `geometry`: the array model the labels were computed with, by channel:
  port positions (fixture CAD frame, mm, +Z up), per-channel delays (us),
  the model's timing sigma (4 us uncalibrated; calibration uncertainty
  combined with the solver's per-observation scatter, at least 0.5 us,
  after a calibration), and `source` = the calibration session id or
  `"nominal"`.
* `temp_c` / `temp_source`: room air temperature used for the sound speed:
  `"manual"` (the value on the screen, typed in), `"device"` (the
  controller's BMP388 plus the stored self-heating offset, when the phone
  uses the device sensor and the reading is fresh), `"default"` (21 C).
  In practice `temp_c` is always a number.
* `gaps`: zero-filled frames `[start, end)`.
* `calls`: the bird calls only, never the reference chirps. `window` =
  `[start_frame, end_frame)`: the call's true extent at the array with an
  independent uniform random padding of 100-300 ms on each side (the draws
  are in `labels.json`), clipped to the file and to the reference chirps
  (with the gaps above the clipping never happens). The true extent starts
  at `labels.calls[i].arrival_frame` (see below) and lasts the call's
  duration.

## labels.json

```json
{
  "schema": 1,
  "sample_id": "20261202-120000-ab12",
  "calls": [
    {"index": 0, "emit_frame": 32400.000000000004, "emit_unix_us": 1700000001350000.0,
     "spec": {"kind": "whistle", "f0": 1640.698718605563, "f1": 3140.698718605563, "dur": 0.25, "harmonic": 0.1, "seed": 99, "mean_hz": 2390.698718605563},
     "pad_before_ms": 246.42567867413163, "pad_after_ms": 228.35518554784358,
     "arrival_frame": 32985.619831414035}
  ],
  "refs": [
    {"emit_frame": 7200.0, "accepted": true, "reject": null, "az_deg": 60.0013, "el_deg": 40.0119,
     "source_mm": [528.54, 917.99, 911.39], "cone95_deg": 2.734, "snr_db": 78.0, "arrival_frame": 7785.62},
    {"emit_frame": 92399.99999999999, "accepted": true, "reject": null, "az_deg": 60.0009, "el_deg": 40.0124,
     "source_mm": [528.57, 918.02, 911.45], "cone95_deg": 2.734, "snr_db": 78.1, "arrival_frame": 92985.62}
  ],
  "label": {"az_deg": 60.0011, "el_deg": 40.0122, "source_mm": [528.56, 918.01, 911.42], "agreement_deg": 0.00064, "flag": "ok"},
  "versions": {"firmware": "0.3.3", "server": "pacal-server 0.1.0 (binary sha256 0123456789abcdef)", "calibration": "nominal"}
}
```

(Shortened numbers; the files hold full doubles. Key order inside `spec`
may differ.)

* **Frames** are frames of `audio.pcm` (0 = its first frame), fractional.
* `calls[].emit_frame`: the reported emission (server time, `emit_unix_us`)
  mapped through the stream clock. It includes the phone's output-latency
  and clock-sync error (tens of ms on real phones).
* `calls[].spec`: the full `CallSpec` (`core/src/signals.rs`, its own key
  names: `kind` is `whistle` for the thrush, `warbler` for the warbler)
  plus the sample's `seed` and the call's mean pitch `mean_hz` (the
  whistle's arithmetic centre (f0 + f1) / 2, the warbler's carrier `fc`):
  * `whistle` (thrush): instantaneous frequency f0 (f1/f0)^(t/dur), phase
    2 pi f0 (e^(g t) - 1) / g with g = ln(f1/f0) / dur; amplitude
    raised-cosine edges of min(0.2 dur, 5 ms) times (0.6 + 0.4 sin(pi t /
    dur)); sample = env (sin(phase) + harmonic sin(2 phase)).
  * `warbler`: `fc`, `dev`, `cycles`, `dur`, `phase`; instantaneous
    frequency fc + dev sin(k t + phase), k = 2 pi cycles / dur; sample =
    env sin(2 pi (fc t + dev/k (cos(phase) - cos(k t + phase)))), env =
    raised-cosine edges of min(0.2 dur, 5 ms). Its processing band follows
    Carson's rule: fc +- (dev + cycles / dur).
  * The phone plays each call normalised to peak 0.98 x volume (one volume
    for all items).
* **Reproducing the draws from `seed`:** `Mulberry32(seed)` (as in
  `signals.rs` / `app.js`) gives three uniforms u1, u2, u3 per call, in call
  order: mean pitch = lo + (hi - lo) u1; warbler cycles = exp(ln a + (ln b -
  ln a) u2) (log-uniform) or a + (b - a) u2 (uniform); FM phase = 2 pi u3
  (the thrush uses only u1 but consumes all three); thrush f0, f1 = mean
  pitch -+ span / 2. The window paddings come from `Mulberry32(seed ^
  0x5BD1E995)`: per call, pad_before = 100 + 200 u, then pad_after = 100 +
  200 u (ms). Python:

  ```python
  M = 0xFFFFFFFF
  class Mulberry32:
      def __init__(self, seed): self.a = seed & M
      def next(self):
          self.a = (self.a + 0x6D2B79F5) & M
          a = self.a
          t = ((a ^ (a >> 15)) * (1 | a)) & M
          t = ((t + (((t ^ (t >> 7)) * (61 | t)) & M)) & M) ^ t
          return ((t ^ (t >> 14)) & M) / 4294967296.0
  ```
* `refs`: the two reference chirps through the calibration pipeline:
  `accepted` (the pipeline's accept/reject), `reject` (its reason),
  direction, near-field source position, 95 % cone (deg), matched-filter
  SNR (dB). Missing values are null.
* `label`: `az_deg`/`el_deg` = direction of the mean of the accepted chirps'
  unit vectors (both, normally); `source_mm` = the mean of their near-field
  positions when both are accepted (null otherwise); `agreement_deg` = the
  angle between the two chirps' directions (null unless both are accepted);
  `flag` as above. With one accepted chirp the direction is that chirp's.
* **Directions:** azimuth from +X toward +Y (counter-clockwise seen from
  above), elevation above the XY plane, as seen from the array model's
  centroid (the sky plots' convention); positions in the fixture CAD frame,
  mm.
* `versions`: `firmware` from the device's telemetry (`fw`, null if none),
  `server` = `pacal-server <version> (binary sha256 <first 16 hex>)`,
  `calibration` = the calibration session id of the model, or `"nominal"`.

### Additions to the schema as requested (flagged)

* `labels.calls[].arrival_frame`: estimated start of the call at the array
  = `emit_frame` + the mean over the reference chirps of (detected start -
  reported emission). All items of a sample share the phone's audio clock,
  so this removes the output-latency/clock error (tens of ms) that
  `emit_frame` carries. The window's "true extent" starts here.
* `labels.refs[].arrival_frame`: detected start of the chirp
  (matched filter), null if no chirp was found.
* `labels.calls[].spec.mean_hz`: the mean pitch (derived, as defined in
  dataset.json), next to the CallSpec's own parameters.
* `spec` uses the CallSpec's key names (`whistle`/`warbler`, `f0`, `f1`,
  `dur`, `harmonic` / `fc`, `dev`, `cycles`, `dur`, `phase`), not
  `eval/synth_dataset.py`'s (`thrush`, `f0_hz`, `f1_hz`, `dur_s`, `dev_hz`,
  `phase0`); `cycles` and `mean_hz` are shared.
* `input.json` `temp_c` is never null (`"default"` gives 21.0).

## Relabelling with a later calibration

Each sample keeps its raw audio and its emission frames, so its labels can
be recomputed for another array model. Use this, for example, after a
calibration made after the dataset. `pacal-relabel <dataset-dir>
--calibration <session-dir>` reruns `record`, the same code as at capture
time, and prints how far each label moves:
* It first replays every sample with the model stored in its own input.json;
  that replay must reproduce the stored label exactly.
* With `--write --backup <dir>` it then rewrites input.json (the array model
  a model sees), labels.json and index.jsonl. The old files are copied to
  `<dir>` first, and audio.pcm is never touched.
* Restart the server afterwards: the screen keeps summaries in memory.

`versions.server` records the relabelling.

Example: thrush-48k was recorded with the Dec 2 (24 kHz) calibration, then
relabelled with the 48 kHz one made right after it. Labels moved 0.67 deg
median, mostly -0.5 deg in elevation; no flag changed.

Known limit: the labels' source ranges (`source_mm`) come out about 2x short
of the true distances: median ~0.8-1.0 m for positions at 1.5-3 m. The
calibration's own sources do the same, even with its range prior off. The
label directions barely depend on this (0.03-0.11 deg), but do not trust the
ranges until a tape-measured check settles the cause.

## Recording session

Before: run a calibration in the same setup (4-minute run, "good sample"),
so the labels use the calibrated model, not the nominal one (in simulation
the direction error drops from ~1.5 deg to < 0.1 deg; on real hardware the
unmodelled timing error leaves ~0.7-1 deg). Keep the array where it was
calibrated: raised >= 25-40 cm off hard surfaces (or on thick open-cell
foam). Set the BMP388 room-temperature offset once (Calibration run card).
Keep the room quiet and nobody moving.

On the card: pick the dataset, **Calls per sample 3** when the phone rests
on something (3 calls per label; ~5 s per thrush sample, ~4 s per warbler
sample), 1-2 when hand-held. Gap 1.0 s. Moved threshold 1 deg. Volume as
for calibration (chirp SNR 25-45 dB; lower it if a chirp is rejected for
clipping). Move time: about 2.5 s hand-held; longer (5-10 s) when you move a
stand between samples. Press **Start recording** once, move on **Move** and
keep still on **Hold still**; Pause when you need a break or switch dataset.

Positions (straight-line distance r from the array, elevation e; height
above the ports = r sin e, horizontal distance = r cos e):

| r | e | height above the ports | horizontal |
|---|---|---|---|
| 1.0 m | 15 deg | 0.26 m | 0.97 m |
| 1.0 m | 40 deg | 0.64 m | 0.77 m |
| 1.0 m | 70 deg | 0.94 m | 0.34 m |
| 2.0 m | 15 deg | 0.52 m | 1.93 m |
| 2.0 m | 35 deg | 1.15 m | 1.64 m |
| 3.0 m | 10 deg | 0.52 m | 2.95 m |
| 3.0 m | 25 deg | 1.27 m | 2.72 m |

Go round the array at 8 azimuths (every 45 deg: front, front-right, right,
...). At each azimuth use about 4 of the rows above (2 near, 2 far; the
70 deg row only at every other azimuth): ~32-40 positions. At each position
record **2 thrush and 2 warbler samples** (switch the dataset between them:
no repositioning), the phone resting on a stand, a stack of books or a
tripod, speaker toward the array. That is ~1 minute per position, 40-50
minutes in all, ~70-80 samples (200+ calls with 3 per sample) per dataset.

Aim for: all 20 sky cells green on both datasets with >= 3 ok samples
each, >= 70 ok samples per dataset, < 20 % flagged (re-record a flagged
sample from the same spot; a high flag rate means the phone moves, or the
threshold is tighter than the chirps' repeatability there: the card shows
each sample's agreement). A few samples at the same spot (the second one at
each position) measure label repeatability. Calls below the array plane
need the array tilted; the card draws them on the rim. For other rooms,
create one dataset per room and kind (e.g. `thrush-livingroom`).
