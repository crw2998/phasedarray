# Acoustic self-calibration (server, solver, phone app, simulator)

Rust workspace for calibrating the 8-microphone array (controller E7, D2 mics
on ports 1A..4B). The device streams all eight channels to a server
(`phasedarray-cal` on the microvms apps platform); a phone emits chirps from
positions nobody measures; the server detects each call, estimates its
direction with an error cone, and jointly solves the microphone positions,
per-channel delays and every source position from the audio and its timing
metadata alone. The procedure for Cole is in [PROCEDURE.md](PROCEDURE.md);
the firmware is in [`../firmware/rust-stream`](../firmware/rust-stream/README.md).
The **Dataset** card records real bird-like calls labelled with a direction
from reference chirps, for developing localization methods offline; its
protocol and file schema are in [DATASET.md](DATASET.md).

- **App:** <https://phasedarray-cal.east.colewinstanley.com/> (phone UI)
- **Upload URL (fixed):** `https://phasedarray-cal.east.colewinstanley.com/api/ingest`
  (HTTPS POST); firmware >= 0.3.0 streams over the WebSocket
  `wss://phasedarray-cal.east.colewinstanley.com/api/ingest/ws` and falls
  back to POST (see "Latency and the WebSocket uplink").

```
calibration/
  proto/    pacal-proto   upload packet format, lossless codec, 48->24 kHz halfband (shared with firmware)
  core/     pacal-core    calls, detection, GCC-PHAT TDOA, direction posterior, solver, coverage, export
  server/   pacal-server  axum: ingest, live processing, sessions, auth, WebSocket, serves web/
  sim/      pacal-sim     acoustic simulator, device impersonator, offline evaluation
  web/      phone app (vanilla JS, Web Audio, canvas), embedded into the server binary
  data/     nominal geometry (copy of the v9 long-05 as-built CSV: real boards on the da116f5 frame) and the registration template
  deploy/   app.json, entrypoint, deploy.sh for /mnt/agent/apps/phasedarray-cal
```

## Architecture

```
E7 firmware (Rust, esp-idf)            server (axum)                           phone (browser)
native_pdm.c 8 x 48 kHz  --FFI-->      WS /api/ingest/ws or POST /api/ingest
halfband -> 24 kHz                     (Bearer device token)                   WS /ws: ping/pong clock sync,
20 ms packets (0.3.0; 100 ms before),  decode, per-epoch ring (90 s),    <---  start, emit{id, server_us, call}
Rice codec  --WSS (acks) / HTTPS-->    frame->time map (lower envelope)  --->  levels (20 Hz), device (1 Hz)
PSRAM ring (10 s), resend unacked      per emit, as soon as audio covers:      detection{dir, cone, map}:
SNTP + esp_timer stamps                  early: short window (-0.15..~+0.18 s)   early (provisional), then
                                         final: wide window (-0.15..+0.45 s)     final (stored, solved with)
                                       matched filter -> GCC-PHAT (gated)            coverage{cells, verdict, hint}
                                       -> arrivals -> direction posterior           calibration{mics +- sigma}
                                       every 5 calls: joint solve                   final{result.json/.csv}
                                       sessions in /mnt/agent/appdata/phasedarray-cal
```

### Streaming format and bandwidth

Raw capture is 8 x 48 kHz x 16 bit = 6.1 Mbit/s, too much to rely on over
TLS from an ESP32-S3 while it also services PDM DMA. The calls use 1-11 kHz,
so the firmware halves the rate with a 55-tap Kaiser halfband (flat to
10 kHz within 0.002 dB, >= 78 dB above 14 kHz, integer arithmetic, identical
in firmware and simulator) to 24 kHz: 3.07 Mbit/s raw. Each packet (100 ms up
to firmware 0.2.x, 20 ms from 0.3.0, about 2 % more bytes in total) is
then losslessly coded per channel (fixed polynomial predictor order 0-3 +
partitioned Rice codes with escape; falls back to raw if not smaller). Room
noise plus calls compress about x4: ~0.75 Mbit/s in the simulator (real MEMS
noise floors will compress less; budget up to the 3.07 Mbit/s raw worst case).
A 4 MB PSRAM ring (10 s) absorbs Wi-Fi stalls; overflow drops new packets
explicitly (gap flag + dropped-frame counter), never silently.

Packet header (64 bytes, `proto/src/packet.rs`): magic/version, flags
(SYNCED, GAP_BEFORE, EPOCH_START, CLIPPED), rate, boot id, capture epoch,
frame counter (monotonic per epoch), frames, esp_timer us and SNTP unix us at
the DMA read that completed the packet, cumulative dropped frames and DMA
overflow restarts, payload length and CRC-32.

### Time synchronisation

- Device: the frame counter is the master clock. The server fits
  unix_time(frame) per epoch: slope from a 20-chunk lower-envelope regression
  (catches the PDM clock's ppm error), offset from the lower envelope of
  (stamp - frame x period) because stamps are late by DMA/scheduling latency,
  never early. Without SNTP it falls back to server receive times.
- Phone: NTP-style WebSocket pings (8 every 15 s, minimum round trip wins);
  each call is scheduled 120 ms ahead in Web Audio and its emission time is
  taken from `AudioContext.getOutputTimestamp()` (includes output latency;
  fallback adds `outputLatency`), reported in server microseconds.
- These only position a search window; the calibration uses relative arrival
  times between microphones, so emission time is a per-call nuisance unknown.
  The detections report the measured phone latency (arrival - reported
  emission) as a diagnostic.

### Per-call processing (`core/src/session.rs`, `pipeline.rs`, `tdoa.rs`, `geofit.rs`, `direction.rs`)

The server, the offline tool (`pacal-reprocess`) and the Returns mode's
probes (`returns::analyze_probe`, `pacal-returns`) run the same code,
`session::process_call`.

1. Multichannel matched filter with the call template (the phone and server
   synthesise the same call from the same formula and seed) over the search
   window; peak-to-median >= 13 dB.
2. Pulse compression per channel (phase-only matched filter, Hann spectral
   window for low sidelobes). GCC-PHAT on all 28 pairs of the compressed
   pulses within one common window around the direct sound (0.8 ms before to
   1.6 ms after the earliest strong peak of the summed pulse power), three
   peaks per pair, evaluated on a 5 us grid and refined by Newton iteration
   on the band-limited correlation (no interpolation bias; < 0.05 us on
   synthetic fractional delays). The window is the same for all channels, so
   it biases no TDOA, and it leaves out the room's later reverberation: GCC
   over the whole 50 ms segment was biased by 20-50 us in a reverberant room
   (first hardware run) and then the gated passes below failed.
3. Robust fit of 8 relative arrival times (consensus start, IRLS, per-pair
   peak re-selection), pair-closure sigma as the call's noise.
4. Reflection gating: chirps are 50 ms long, so a table echo 0.1-0.7 ms later
   overlaps the direct sound and biases plain GCC. Each channel's compressed
   pulse is gated with a Hann window (1.6 pulse widths) around its own
   direct arrival, the earliest strong aligned arrival (the direct path
   precedes its echoes), and GCC is repeated on the gated pulses (twice).
5. **Geometric validation and re-picking** (`tdoa::validate`,
   `geofit::robust_fit`). Pair closure cannot see a channel whose whole pulse
   was picked one carrier cycle off (a PHAT side lobe, 120-170 us) or on an
   echo: every pair with that channel shifts alike, so its closure stays at
   0.05 us. That was the main failure on the first hardware run (68 of 149
   calls fitting the final solve at 18-165 us, 1-3 wrong channels each). So
   the arrivals are fitted with a point source and the current array model
   (nominal, or the latest solve): a grid search over the whole sphere and
   ranges with a truncated cost finds the source most channels agree with
   (to max(15 us, 5 sigma), sigma^2 = arrival + model variance), then
   Gauss-Newton on those. Each disagreeing channel is re-gated at its
   predicted arrival and re-picked within +-(4 us + 3 sigma) of it by GCC
   against the agreeing channels; it is kept only if that peak is coherent
   (median PHAT value >= max(0.25, half the call's mean)), otherwise
   dropped. All arrivals are refined once more with narrow lag windows and
   the fit is re-checked (the worst channel dropped while any is out). Fewer
   than 5 agreeing channels, or fewer than 6 left, rejects the call:
   "arrivals inconsistent with a single source". The fit RMS and chi^2/dof
   are kept with the arrivals.
6. Direction: likelihood over a 2 x 2 deg azimuth/elevation grid of the whole
   sphere (sources below the array plane are fine: tilt the array),
   marginalised over ranges 0.4-5 m, emission time profiled out, per-channel
   variance = arrival variance + model variance (4 us before calibration;
   after, the calibration covariance's timing sigma combined with the
   solver's per-observation scatter, floor 0.5 us). The MAP is refined by
   Gauss-Newton in the tangent plane; its covariance gives the error ellipse
   and the 68/95 % cone, replaced by the grid mass radius when the posterior
   is broad or multimodal (then flagged ambiguous). **Honest cones:** the
   covariance is scaled by k = max(1, chi^2/dof) of that fit and the grid
   likelihood tempered by 1/k, so a call that fits one source badly gets a
   cone sqrt(k) wider instead of a tight cone around a wrong answer. The phone
   gets direction, range, cones, ellipse and a sparse log-scale probability
   map (upper hemisphere).
7. Reflection diagnostics (see Coverage): the gating shift (gated arrivals
   against arrivals from a wider gate reaching 0.8 ms after the direct
   sound, per channel, after removing the call's common shift = median over
   channels, which source-side multipath like the phone body or the hand
   produces), its low-port minus high-port part, and a matched detector for
   the echo of a plane under the ports.

### Self-calibration solver (`core/src/solver.rs`)

Model, units mm and us: `a_ik = t_k + |s_k - m_i| / c + d_i + e_ik` for call
k and channel i.

- Unknowns: mic positions m_i, channel delays d_i, and per call the source
  position s_k and emission time t_k (nuisance; nothing is pre-measured).
- **Gauge (array frame), explicit:** m = m_CAD + N p with N (24 x 18) an
  orthonormal basis of corrections with zero net translation and zero net
  linearised rotation about the CAD centroid; d = M q with zero mean. TDOAs
  are invariant to moving/rotating everything and to a common delay, so these
  7 directions are removed rather than left to the prior. The result is in
  the CAD frame, best-fitted to nominal.
- **CAD prior:** p ~ N(0, 3 mm^2) per component, q ~ N(0, sigma_d^2); a weak
  log-range prior (1 m, x/e^1.5) keeps far-field calls' range/emission-time
  near-degeneracy well conditioned. The solver's generic sigma_d is 25 us;
  session solves (server, `pacal-reprocess`) use `session::DELAY_PRIOR_US` =
  2 us. All channels share one PDM clock and identical decimation, so real
  channel delays are small, and with sources above the array a port 1 mm
  higher looks like a channel ~2 us later (z <-> delay degeneracy, posterior
  correlation 0.75-0.9 per mic). On the three hardware sessions of 2 Dec
  2 us left the fit RMS unchanged, halved the split-half differences and
  kept the live cones honest (see "Hardware sessions" below).
- **Robust loss:** Cauchy (scale 2.5 sigma), sigma re-estimated from the
  residual MAD with the 4 per-call degrees of freedom accounted for; calls
  whose median residual exceeds 4 sigma are dropped. Calls are weighted by
  their pair-closure noise and, if the array sits low over a hard surface,
  by a reflection guard (echo within 1.6-2.4 pulse widths -> weight 0.02-1).
- Levenberg-Marquardt on the normal equations with the per-call 4 x 4 blocks
  eliminated by a Schur complement (bundle adjustment); 60 calls solve in
  ~20 ms.
- **Uncertainties:** inverse Schur complement at convergence -> per-mic 3 x 3
  position covariance and delay sigma; "prior-dominated" flags where the data
  do not constrain a mic. The final solve adds a split-half check (odd vs
  even calls) as an empirical error estimate.
- Sound speed from the entered temperature (331.3 sqrt(1 + T/273.15) m/s).

### Coverage (`core/src/coverage.rs`)

20 sky cells (8 azimuth sectors at 0-30 deg and 30-55 deg elevation, 4 at
55-90 deg). "Good sample" requires >= 30 accepted calls, >= 75 % of cells
covered, >= 5 calls per elevation band, the solver's *predicted* worst mic
sigma <= 0.5 mm and delay sigma <= 2 us at the collected directions (this is
the real conditioning test: z offsets and delays separate only with varied
elevations), <= 25 % outlier arrivals, no strong surface echo under the
array ("reflections"), and no port that disagrees with the array model in
most calls ("channels": a port dropped by the geometric validation in more
than half of the calls points at wiring, the port map or the board).

The reflections check is a matched detector (`tdoa::surface_echo`): for a
plane h = 50-400 mm under the lowest ports, the image source of the fitted
source gives each port's echo delay; each port's pulse train after the
direct sound is correlated with its own gated direct pulse at that delay and
the complex amplitudes are averaged over the ports (a specular echo is
coherent across ports, room clutter is not). The check fails when the median
over calls of the best amplitude reaches 25 % of the direct sound at a median
height up to 25 cm (a hard surface there biases positions by 0.1-0.4 mm
while sigma stays tiny). It replaces the earlier gating-shift threshold
(0.6 us): on real hardware the gating shift is 2-3 us even with no surface
nearby (the fixture's own scattering, absent from the simulator), so that
check failed on every run. The hint
names the nearest empty cell ("low on the rear-left side") and, when the
precision target is not met, roughly how many calls in total would meet it at
the measured noise (precision ~ 1/sqrt(calls) at a fixed spread).

### Calls (`core/src/signals.rs`, `web/app.js`)

The phone synthesises each call from a formula and the server the same
formula at the stream rate (the matched filter is the call);
`core/tests/web_parity.rs` evaluates app.js's `makeCall` / `callSample` under
node for every call of the app and compares them sample by sample with
`CallSpec::preset` / `CallSpec::sample`. Kinds: `chirp` (linear; the
calibration call: 2-10 kHz 50 ms, also 1-11 kHz 60 ms, 1-8 kHz 80 ms, and
90 / 150 ms for the Motion view), `noise` (64 random-phase tones),
`sweeps` (Motion view: 3 identical 2-10 kHz sweeps, 60 / 90 / 150 ms, each
with 2 ms edges), and three **realistic bird-like test calls, not for
calibration**, selectable in the run, the Returns card and the Motion view:
`bird_sweep` 5 -> 7 kHz, 80 ms, raised-cosine frequency glide;
`sibilant` 6 kHz +-750 Hz sinusoidal FM, 4 cycles in 100 ms, phase-continuous;
`whistle` ("thrush") 2 -> 3.5 kHz exponential glide in 250 ms, a gentle swell
(0.6 + 0.4 sin) and a second harmonic at -20 dB outside the processing band
(`band()` = the fundamental's). All have raised-cosine edges (no clicks).
The Dataset card's randomized calls use `whistle` at any mean pitch and
`warbler`: the sibilant's phase-continuous FM with a start phase and up to
60 FM cycles (its band follows Carson's rule, fc +- (dev + cycles / dur),
because at fast FM the energy sits in sidebands spaced by the FM rate); the
server draws them and sends the `CallSpec`s to the phone, and
`core/tests/web_parity.rs` compares randomized draws of both too.
The search windows scale with the call's duration, so the 250 ms whistle
fits (`session::search_window_us`, the probe windows); a run's interval is
raised to max(1 s, (duration + 0.55 s) / 0.75) because the phone jitters it
by +-25 %.

Narrowband calls (bandwidth < 0.8 x centre frequency: the bird tests) have a
broad correlation envelope (1/B = 0.5-0.7 ms) and strong carrier side lobes:
picks can slip whole cycles on several channels at once and still fit a side
lobe or the mirror below the array plane, and an echo within one pulse width
(the table) cannot be gated off and shifts all picks coherently. For them
the geometric validation's source basin is chosen jointly with the
compressed pulses' envelope peaks (`geofit::anchored_fit`), and each arrival's
sigma includes 0.025 pulse widths (12.5-17 us, `tdoa::narrowband_sigma_us`):
the cones become honest (wide) instead of tight around a wrong answer. See
"Study: bird-like test calls". Wideband calls are unchanged.

### Returns mode: one chirp, three views (`core/src/returns.rs`, `server/src/returns.rs`, `web/returns.js`)

A separate card in the app ("Returns (single chirp)"): **Chirp** plays one
call and sends `{"t":"probe", id, server_us, call, temp_c, geometry}` on the
WebSocket. No calibration session is created or touched (probes are refused
only while a run is chirping). Once the device audio covers the usual search
window the server runs the calibration's per-call processing on it
(`analyze_probe` calls `session::process_call`, exactly as the session does for
each call, with the array model a call would get: detection, arrivals with
the geometric validation's re-picks and drops, direction, accept/reject; only
the session's duplicate check is not part of it) and answers that page with
`probe_result` (direction, cone, SNR, accept/reject reason, which channels the
validation re-picked or dropped, and the views' payload, ~100 kB: u8 images
in base64). The last 20 results stay in memory (`probe_list`, `probe_get`);
each probe's raw window is also written to `data_dir/probes/<id>.json` +
`.pcm`. Geometry: the running session's solution, else the newest saved
`result.json` (with the session's model sigma), else nominal ("Nominal (CAD)"
forces it).

All three views are relative to each microphone's *predicted* direct arrival,
from a robust re-fit of the source to the pipeline's picks: for validated
picks the validation's own fit (`geofit::robust_fit`), so the views show the
picks the calibration uses. When the validation re-picked or dropped a
channel, or rejected the call's arrivals ("arrivals inconsistent with a
single source"), the picks from before it are recomputed (the same pipeline
with the validation off, identical up to that step) and shown too; a rejected
call's views use those "raw picks", fitted with `geofit::anchored_fit` (basin
chosen jointly with the matched-filter envelope peaks, which cannot
cycle-slip, so four mutually consistent but slipped picks, which fit *some*
source exactly, cannot win). Without picks: the envelope peaks alone. Picks
that all locked onto a reflection fit one (image) source and pass the
validation; the views show that as the envelope fit and the direct slice's
SRP peak far from the picks' fit, and "the first strong arrival is ... before
the picks" (seven accepted calls of session 025602-MOjv, #69 and #71-76).

- **Echogram:** matched-filter envelope per microphone in dB (plain, or PHAT
  whitened; Hann band window, sidelobes -31 dB), -0.5..5 ms, +-1 ms with the
  waveform, or 0..10 ms. Markers: the pipeline's pick (amber > 5 us, red
  > 30 us off the prediction: a cycle slip), where a re-picked or dropped
  channel's pick was before the validation (hollow), the envelope peak and the
  strongest other peaks.
- **Correlogram:** 12 identical Hann sub-bands (whitened by the array-mean
  spectrum), normalised correlation with the call vs delay, per microphone;
  ridge position per band and its spread (raw and after removing the array
  median: the phone speaker's own dispersion is common to all microphones). A
  ridge is ~1.6 ms wide, so echoes nearer than that show as bent or broken
  ridges rather than a second ridge.
- **Spatial:** delay-and-sum steered response power of the whitened outputs
  (cross terms) over the sphere down to -40 deg, in the Directions plot's
  projection, for slices -0.1..0.1, 0.1..0.3, 0.3..0.6, 0.6..1.2, 1.2..2.5,
  2.5..5 and 5..10 ms after the direct sound; each focused at the image-source
  range, with the direct pulse nulled spatially in the later slices. Each map
  is normalised; its peak level re the direct sound and its coherence are shown.

Offline: `pacal-returns <session_dir> <emit id | #N> --out f.json` (or `list`,
or `--probe data_dir/probes/<id>.json`) runs the same code on recorded audio;
`tools/returns_render.mjs` + `returns_render.py` draw the page's canvases to PNG
without a browser, and `tools/returns_e2e.mjs` with `pacal-sim probe-device`
checks the live round trip against a local server.

### Returns mode, fourth view: Motion (experimental; `core/src/motion.rs`, `server/src/motion_bias.rs`)

Can one call reveal how its source moved? The Motion view compares the
direction of the first fraction `f` of a probe's call (default 1/3, set
10-50 % with the slider) with the direction of its last `f`, and turns the
difference into an angular rate with an honest uncertainty. Birds move
2-5 deg/s, 0.1-0.75 deg in one call; a swung phone tens of deg/s.

**Estimator** (`motion::estimate`, run after the calibration's per-call
processing, whose validated picks anchor it):

1. The call template (`CallSpec::synth`) is cut into its first and last `f`
   (cut edge tapered over 1 ms; `f` snapped to a sweep boundary of a
   `sweeps` call within 0.005). Each part's band is what the call sweeps
   in it (`CallSpec::inst_band`; the whole band for noise).
2. Each channel is matched-filtered with each part (plain, band-limited).
3. **Anchored search:** a part's arrival at channel c is expected at the full
   call's validated pick + the part's offset + one common offset (the
   speaker's group delay differs by band) + the change a direction change
   would cause. A steered coherent sum over the valid channels finds the
   offset (envelope, +-0.15..0.4 ms) and the direction change (grid +-12 deg,
   0.5 deg) together, so the anchor follows a coherent swing without any
   channel moving on its own; each channel's arrival is then the largest
   maximum of its correlation within +-(12 us + 3 sigma_pick) of that (at most
   0.4 carrier periods of the part's top frequency: no cycle slips; if a fast
   swing smeared the full call's pick, a second window centred on the
   model's prediction is tried). The correlation is gated around it with a
   flat-topped gate (a Hann gate pulls the peak toward its centre by ~10 %
   of their offset at 6 kHz, which showed up as false motion in the
   simulation).
4. **Noise:** each arrival's sigma is the noise of the correlation's
   derivative over the audio before the call, divided by the correlation's
   curvature at the peak.
5. **Fit:** both parts jointly, each its own direction and emission time, one
   shared range (prior: the full call's), the same channels and the same
   weights 1 / (sigma_early^2 + sigma_late^2): a per-channel array-model
   error then moves both directions alike and cancels in their difference.
   Directions live in one tangent plane at the call's direction (e1 =
   increasing azimuth, e2 = increasing elevation): d = (Delta-az cos el,
   Delta-el), well defined at the zenith.
6. **Uncertainty of d** = arrival noise (sandwich covariance), scaled by
   k = max(1, chi^2/dof) of the arrival *differences* after the direction
   change (model errors cancel there; band-dependent effects, reverberation
   and anything else that differs between the parts do not), plus the range's
   scale uncertainty (the full call's range sigma) and the array model's
   position uncertainty (timing sigma x c per axis): wrong port positions
   mis-scale and rotate a direction change by ~1-3 % per mm. Both last terms
   grow with |d| and are zero for a still source.
7. **Reported** (also `pacal-returns`): angle |d| and its 1-sigma along d
   (and from noise alone), angular speed = angle / dt with dt the time
   between the parts' *timing centres* (squared-derivative-weighted mean
   time: what a matched filter's delay averages; the end tapers pull them
   inward, e.g. 30.2 ms instead of (1 - f) x 50 = 33.3 ms for the default
   chirp), az/el rate components, bearing of travel on the sky plot
   (clockwise from +Y), significance = angle / sigma (a still source gives
   ~1.25 on average: |d| / sigma is Rayleigh distributed) with the
   Mahalanobis distance and its p-value, and per part: time span, band, RMS
   frequency, direction, 1-sigma ellipse (arrival noise only: the model error
   is common to both parts), cone, SNR, channels, residuals.

**The frequency confound.** A chirp's first and last thirds are different
bands (2-4.7 and 7.3-10 kHz). Whatever depends on frequency in the arrival
times (diffraction by the towers, the controller board's reflection
4.5-7.75 cm under the ports, the pillow, the microphones' phase responses)
moves the two directions apart for a still source. Two remedies:

* **(a) Calls whose parts have the same spectrum.** `sweeps` ("Motion: 3
  sweeps 2-10 kHz", 60 / 90 / 150 ms): three identical linear 2-10 kHz
  sweeps back to back, each with its own 2 ms raised-cosine edges, so at
  `f` = 1/3 the two parts are the same waveform. (`f` off a sweep boundary:
  the parts are different pieces of the sweeps; the view says so.) The
  noise call also works: all 64 tones are in every part, so the parts have
  the same expected spectrum (over 30 seeds, 90 ms, f = 1/3: the parts' RMS
  frequencies differ by -3 +- 40 Hz, against 5 kHz for a chirp; at f = 0.1
  the tones are no longer resolved, +-250 Hz).
* **(b) Stationary-bias calibration.** Tick "This chirp: holding still" and
  chirp >= 5 times holding the phone still (at the directions you will test).
  The server stores each still probe's raw difference per call type (the call
  up to its noise seed) and fraction (`data_dir/motion-bias.json`; a still
  probe's difference at a new fraction is recomputed from its raw window),
  and subtracts the mean of the other still probes within 25 deg of a probe's
  direction (else all of that call type and fraction) from its estimate,
  adding the mean's uncertainty (their scatter / sqrt(n), at least their
  stated sigma) to its covariance. The view shows the bias (mean, scatter, n)
  and raw against corrected values; "Clear still calls" forgets them, and a
  shown probe can be marked or unmarked as still afterwards.

**Protocol** (on the phone WebSocket; `server/src/returns.rs`):
`probe` takes `motion_fraction` (0.1..0.5) and `still`; `probe_result` adds
`motion` (`MotionEstimate`: `raw`, bias-corrected `delta`, `bias`, `segments`,
`dt_ms`, `same_spectrum`, `note`, ...), `motion_error`, `motion_fraction`,
`still`, `motion_bias` (summary of the still calls of this call type and
fraction). `{"t":"probe_motion", id, fraction}` re-analyses a stored probe at
another fraction without chirping again (the raw window of the last 20
probes is kept in memory, ~0.3 MB each; older saved probes are read back from
`probes/<id>`) and answers `probe_motion {id, fraction, motion,
motion_error, still, motion_bias}`. `probe_motion_bias {call?, fraction?}`,
`probe_motion_bias_clear {call?}` and `probe_still {id, still}` answer
`probe_motion_bias {groups, total}`.

**Compute:** the motion estimate takes 25-60 ms (more for longer calls) on
top of a probe's ~335 ms; a re-analysis at another fraction the same from
memory, plus ~80 ms per probe read back from disk.

**View** (`web/returns.js`): a sky plot in the Directions plot's projection,
zoomed around the call (scale bar, whole-sky locator), with the early and late
directions, their 1- and 2-sigma ellipses, the raw arrow and, with a bias,
the bias-corrected one; the numbers; the slider, the "holding still" toggle,
the bias summary and its buttons. `tools/returns_render.mjs` draws it
without a browser (`--call`, `--frac`).

**Offline:** `pacal-returns <session_dir> motion [--fraction F] [--ok-only]`
or `pacal-returns --probes <data_dir/probes> motion` runs it for every call
(no views) and prints the null statistics (raw, and after a leave-one-out
stationary bias as the server applies it); single calls and probes print the
motion result too.

**Simulation:** `pacal-sim motion` (`sim/src/motion.rs`): a source moving on a
great circle around the array at a constant rate, rendered per sample at its
retarded position (`synth::render_moving`: each channel a time-varying delay;
agrees with the FFT renderer to -110 dB for a still source), through the
decimator, `session::process_call` (nominal model; the true array off by
0.5 mm / 1 us) and the estimator, against the true displacement between the
parts' timing centres. Rooms: `free`, `board` (hard plate 6 cm under the
ports, coefficient 0.6), `disp` (each microphone's phase delay drifting by
+-0.2..1 us/kHz), `reverb` (walls, ceiling, floor 40 cm under, RT60 0.6 s
diffuse tail). Tests: `sim/tests/motion.rs`, `server/src/returns/tests.rs`
(`motion_probe_reanalysis_and_bias`), `core/src/motion.rs`.

**Results.** `pacal-sim motion`; error = estimate - true displacement
between the parts' timing centres; 20-24 trials per row, random directions
(el 10-80 deg) and travel directions, source 1 m away unless stated, true
array off the nominal model by 0.5 mm / 1 us; f = 1/3; MDR = minimum
detectable rate = 2 x the error spread / dt (still source). Full tables
and scripts: `/mnt/agent/scratch/phasedarray-motion-2026-12-02/` (not in the
repo).

| call | dt ms (60 / 90 / 150 ms call) | still: spread / stated sigma, deg (90 ms) | MDR deg/s, free field, 60 / 90 / 150 ms | rate est / true at 30 and 100 deg/s | MDR, reverberant room, 60 / 150 ms | MDR, board 6 cm under the ports, 60 / 150 ms |
|---|---|---|---|---|---|---|
| chirp 2-10 kHz | 36.7 / 55.9 / 94.5 | 0.010 / 0.008 | 0.8 / 0.3 / 0.2 | 0.985-0.993 | 8.6 / 3.3 | 65 / 20 |
| 3 sweeps 2-10 kHz | 40.0 / 60.0 / 100.0 | 0.007 / 0.008 | 0.5 / 0.2 / 0.1 | 0.996-1.000 | 13 / 2.9 | 0.5 / 0.1 |
| noise 2-10 kHz | 37.6 / 57.1 / 97.1 | 0.016 / 0.019 | 0.8 / 0.5 / 0.4 | 0.986-0.999 | 26 / 7.8 | 2.2 / 0.3 |

* **Unbiased:** rates come out within 1.5 % for the sweeps and noise at 30
  and 100 deg/s; the chirp reads 0.7-1.5 % low (the simulated phone speaker colours the
  low third, which moves its timing centre; the sweeps' and noise's parts
  are coloured alike).
* **Stated sigma:** for a still source z = error / sigma has a spread of
  0.8-1.2 in every row (noise only), and the sigma scales with SNR: segment
  SNR 62 / 50 / 38 dB gives MDR 0.3 / 1.0 / 4.0 deg/s for 90 ms sweeps at 1 m
  (0.7 / 2.7 / 11 at 2.5 m). For a moving source it is conservative (z 0.3-0.6)
  because the array-model term uses the uncalibrated model's 4 us; with the
  true array off by the model's own claim (1.4 mm, 3 us) z = 0.7-0.8.
* **Fraction f:** shorter parts mean a longer lever arm but less energy; at
  high SNR the two nearly cancel (90 ms sweeps: MDR 0.3 / 0.3 / 0.2 deg/s at
  f = 0.1 / 0.2 / 1/3; chirp 0.9 / 0.5 / 0.3 / 0.3 at 0.1 / 0.2 / 1/3 / 0.5;
  noise 1.1 / 0.8 / 0.8 / 0.9). For the sweeps f = 1/3 is the one to use: at
  f = 0.5 the halves are cut mid-sweep and the still-source spread is ~3x
  the stated sigma (0.025 deg; not understood, small next to the room).
* **The room decides.** In the reverberant room (RT60 0.6 s, direct and
  reverberant energy equal at 1 m) the still-source spread grows 10-30x and
  the chi^2 scaling keeps the stated sigma roughly honest (z 1.0-1.8). The
  chirp resists reverberation best (pulse compression puts each echo at its
  own delay), the sweeps next (the room's response to sweeps 1 and 2,
  delayed by exactly one and two sweeps, lines up with sweep 3), noise worst
  (every delay of the room leaks through its random autocorrelation). A
  time-reversed last sweep (same magnitude spectrum) was tried and is worse
  (0.27-0.38 deg instead of 0.19-0.36 deg): it correlates weakly with every
  delay instead of strongly with two.
* **The frequency confound** is the chirp's undoing: a hard plate 6 cm under
  the ports (the controller board is 4.5-7.75 cm under the mics) or
  +-0.2..1 us/kHz of per-microphone dispersion moves a still chirp's thirds
  apart by 0.7-1.4 deg (chi^2/dof 3000-10000); the sweeps stay at their noise
  (0.005-0.012 deg), noise nearly so (0.015-0.046 deg).

**Real data (hardware session 3, 20261202-025602-MOjv: 159 calls of the
50 ms 2-10 kHz chirp, the phone held still during each call;
`pacal-returns <session> motion --ok-only`, the session's calibration).**
143 of 159 calls give an estimate (16: fewer than 5 channels agree in both
thirds). The early (2-4.7 kHz) and late (7.3-10 kHz) directions of a still
source differ by a median 2.0 deg: mean [Delta-az cos el, Delta-el] =
[-0.31, +0.16] deg (+-0.15 / 0.21), scatter [1.79, 2.46] deg per axis,
chi^2/dof of the arrival differences ~8600 (band-dependent per-channel
differences of ~3 us: in call #81 the low third points 4.8 deg higher than the
high third, residuals up to 6 us in the low band), stated sigma 1.3 deg per
axis (noise alone 0.014 deg), 31 % of still calls "significant" at p < 5 %.
As a rate that is 59 / 81 deg/s per axis: MDR 142 deg/s. Subtracting a
leave-one-out stationary bias of the calls within 25 deg (as the server does)
does not help (scatter [1.82, 2.40] deg, MDR 141 deg/s): the bias changes from
call to call, not with the call type. At f = 0.1 / 0.2 / 0.5 the MDR is 169 /
143 / 121 deg/s (corrected). This matches the simulated board reflector
(1.4-3.1 deg for a still chirp) and is the frequency confound, not motion.
The six saved 60 ms noise probes (hand-held, not a controlled null) give
0.25-2.4 deg (median 0.75 deg) with chi^2/dof 6-15000: reverberation
(simulated noise-call null in a reverberant room: 0.4-0.5 deg) and possibly
the hand. A controlled null with the Motion sweeps has not been recorded yet.

## Dataset card: recordings of randomized bird-like calls (`core/src/dataset.rs`, `server/src/dataset.rs`, `web/dataset.js`)

Collects real recordings with ground-truth directions so localization
methods can be developed and ablated on real data. One sample = reference
chirp (2-10 kHz, 50 ms), gap, 1-3 calls drawn at random by the server, gap,
reference chirp, played with the phone held still or resting on something.
The two chirps go through `session::process_call` with the array model a
probe would get and give the label (mean direction, mean near-field
position, agreement); a sample is flagged `moved` (chirps differ by more than
1 deg, editable) or `ref_rejected`, and kept. Generators: `thrush` (whistle,
250 ms, 1.5 kHz glide, mean pitch = arithmetic centre uniform in
2.0-3.5 kHz) and `warbler` (75 ms, +-750 Hz FM, carrier uniform in
5.25-6.75 kHz, 3-50 FM cycles log-uniform, random FM start phase); every
range is editable on the card while a dataset has no samples. Storage is
`data_dir/datasets/<name>/{dataset.json, index.jsonl,
samples/<id>/{audio.pcm, input.json, labels.json}}`: `input.json` is all a
model may read besides the audio (array model, temperature, gaps, and a
coarse window per call: its true extent with 100-300 ms of random padding on
each side, never a reference chirp); `labels.json` holds the emission
times, the calls' specs and seed, the chirps' results and the label. The
card shows the counts, a sky plot of the label directions over the 20
coverage cells and the last sample's chirps; "Download dataset (.tar)"
streams `datasets/<name>/` as a tar (signed-in users). Nothing touches a
calibration session; recording is refused while a run chirps. **Start
recording** plays samples back to back, with a move time in between, until
**Pause**. The phone fetches the next plan while the current sample plays.
The server labels and saves samples in a background file worker (also used
for deletes and dataset edits, in order), so the phone never waits for a
save. Each save is ~0.2 s of labelling plus the file writes, ~0.3 s per file
operation on the app's network data directory. Protocol messages:
`server/src/dataset.rs`; schema, continuous recording and the recording
session: [DATASET.md](DATASET.md). Tests: `core/src/dataset.rs` (generators,
an analytically rendered sample through `record`, written and read back, a
moved source flagged), `server/src/dataset/tests.rs` (simulated device ->
two plans in flight -> emits -> labelled samples on disk, in order ->
archive; refusals; delete keeps the other samples' index lines).

## Latency and the WebSocket uplink

Before: 100 ms packets in POST batches (~4.6 posts/s), level meters in the
1 Hz `device` status, a processing loop polling every 200 ms, and every call
searched in a window ending 0.45 s + the call after its reported emission, so
no result could appear before the stream covered that. Now:

- **Measured** (Diagnostics, Server view, and `diag.latency` in the `device`
  status): *packet age* = server receive time minus the device clock at the
  packet's last frame (`unix_us`, SNTP; relative to the fastest packet of
  the epoch without SNTP), p50/p90/max over the last 10 s; *call results* and
  *probe results* = the call's end at the array (mapped arrival + duration)
  to the result being pushed, with its compute part; *level updates* per
  second. `diag.server` has the transport (`ws`/`post`) and the WebSocket's
  counters; firmware 0.3.0's `uplink_transport`, `ws_rtt_ms`, `ring_age_ms`,
  `pkt_ms`, `ws_connects`, `ws_failures` are shown in the device report.
- **WebSocket uplink** `GET /api/ingest/ws` (`server/src/ingest_ws.rs`),
  device token in `Authorization` as for POST. Device -> server: binary
  message = one PAC1 packet (fed to the same `State::ingest`), text = the
  telemetry JSON of `POST /api/ingest/status` (`cmd_ack`/`cmd_result` as
  before), optionally `{"t":"cmd_ack","id","result"}` or
  `{"t":"ping","c"}`; WebSocket pings are answered with the payload echoed.
  Server -> device: `{"t":"ack","boot_id","epoch","end_frame"}` (every frame
  of that epoch before `end_frame` is held or never needed; at most every
  100 ms while data flows, duplicates included, after the last message,
  and on connect), `{"t":"cmd","id","name"}` pushed the moment the web app
  queues it (and on connect / after telemetry while unacknowledged; POST
  devices still get it in the telemetry response),
  `{"t":"reject","boot_id","epoch","first_frame","reason"}` for a packet
  that does not parse (null ids if its header does not either), counted in
  the diagnostics. Messages up to 1 MiB (fragmented ones are reassembled);
  a connection silent for 35 s is closed. The POST endpoints are unchanged
  (fallback, firmware <= 0.2.x).
- **Gateway:** the microvms gateway is L4 (SNI, TLS termination offering
  ALPN `http/1.1`, then a byte splice; it never parses HTTP and has no idle
  timeout beyond TCP keepalive), so the upgrade on `/api/ingest/ws` passes
  exactly like the phone's `/ws`.
- **Idempotent ingest:** a packet the stream holds, the overlapping part of
  one, or a packet of an epoch already replaced by a newer one (a resend
  after a reconnect) changes nothing and is counted (`dup_packets`); only new
  audio goes to the session's `audio.pac`.
- **Level meters:** on new audio the server pushes `{"t":"levels",
  levels_dbfs, peak_dbfs, online, age_ms}` (RMS and peak over all audio since
  the previous message, `age_ms` = audio age) at most every 50 ms (20 Hz);
  the page animates the bars (90 ms CSS transition).
- **Event-driven processing:** the processing and probe loops wake on new
  audio or emits (`State::wake`, a `tokio::sync::watch`) instead of polling.
- **Two passes per call.** The *early* pass runs as soon as the stream covers
  a short window: -0.15 s .. +(0.10 s latest arrival after the reported
  emission + 0.01 s propagation + call + 0.02 s) (`session::search_window_us`;
  arrival minus reported emission was -45..+32 ms on the hardware sessions,
  +20..+66 ms in the simulator). Its result goes to the phones at once as a
  provisional `detection`. The *final* pass runs when the old wide window
  (-0.15 .. +0.45 s + call) is covered, exactly as before; it is what is
  stored, solved with and shown afterwards (`detection_final` with the SNR,
  or a full `detection` if anything else changed, counted as "early results
  corrected"). The early SNR differs: the short window's median includes the
  room's reverberation (-17..+2 dB median on the hardware sessions). If the
  short window holds no complete call (`session::needs_wide_window`: no call
  found, or one ending within 8 ms of its end) the phone waits for the final
  pass. Probes have one pass: the short window, or the wide one when the call
  plus the views' 14 ms margin does not fit.
- **Checked on the recorded sessions:** `pacal-reprocess` now runs both passes
  like the server. On the five sessions in appdata (three hardware, two
  simulated) the final detections and `result.json` are byte-identical to the
  code before this change, and all 652 early results agreed with their final
  pass in decision, reject reason, arrivals and direction (4 simulated calls
  had no early result). The short window closes 119 / 134 / 170 ms after the
  call's end (median; S1 / S2 / S3), against ~440-490 ms for the wide one.

Measured with the simulator against a local server (this VM, 2 vCPU; see
"Build, test, run locally"):

| setup (24 calls, 1.5 s apart, real time) | packet age p50 / p90 | call result after the call ends, p50 / p90 (max) | level meter updates | probe result after the call ends, p50 (range) |
|---|---|---|---|---|
| before: old server; POST device, 100 ms packets, ~2 per POST, 200 ms simulated round trip (like 0.2.5) | not measured (same uplink as the next row) | 742 / 859 ms (946) | 1 Hz (`device` status) | 962 ms (907-1001) |
| after: this server, the same POST device | 106 / 177 ms | 329 / 371 ms (436) | 4.9 Hz (one per POST) | - |
| after: this server, WebSocket device, 20 ms packets (like 0.3.0) | 3.6 / 5.5 ms | 184 / 208 ms (221) | 19.5 Hz (every 51 ms) | 451 ms (430-509) |

Compute is ~82 ms per call (early pass) and ~335 ms per probe (the views);
every early result agreed with its final pass. These runs are on one machine
(`pacal-sim stream ... --ws --packet-ms 20` or `--packet-ms 100 --post-rtt-ms
200`, `tools/latency_e2e.mjs`; probes: `pacal-sim probe-device --lag 0` and
`tools/returns_e2e.mjs`): the real uplink adds Wi-Fi, TLS and the gateway to
the packet age, and so to every result.

## Simulation results

The simulator
(`sim/src/synth.rs`) renders each call exactly (FFT fractional delays) along
the direct path, a table reflection and a wall reflection, with 1/r
spreading, per-channel gain (1 dB) and delay errors, a phone-speaker filter,
white noise, and a sample-clock error, then runs the firmware decimator and
packetiser (`sim/src/device.rs`).

### Study: simulated recovery

Truth per trial: random mic position errors (1 mm per axis, in the gauge),
channel delays (5 us), gains (1 dB); hard surface 40 cm below the ports, a
wall 1.8 m away, room noise 4 LSB, call 150 LSB peak at 1 m, sources at
0.5-2 m, phone-reported emission time off by up to +-80 ms, PDM clock +35 ppm.
Errors are against the truth expressed in the same gauge; "uncal" is the
direction error of the nominal geometry. 4 trials per row
(`pacal-sim sweep --trials 4 --table-z -400`):

| directions | calls | solved | pos err RMS mm (worst trial) | delay err RMS us (worst) | reported max sigma mm / us | errors within 1.96 sigma | dir err deg uncal -> cal | 'good' verdicts |
|---|---|---|---|---|---|---|---|---|
| full hemisphere | 10 | 4/4 | 0.021 (0.028) | 0.08 (0.11) | 0.122 / 0.33 | 100% | 1.75 -> 0.04 | 0/4 |
| full hemisphere | 15 | 4/4 | 0.025 (0.056) | 0.09 (0.21) | 0.084 / 0.24 | 100% | 1.15 -> 0.04 | 0/4 |
| full hemisphere | 20 | 4/4 | 0.021 (0.031) | 0.08 (0.12) | 0.047 / 0.12 | 99% | 1.45 -> 0.04 | 0/4 |
| full hemisphere | 30 | 4/4 | 0.008 (0.011) | 0.03 (0.04) | 0.033 / 0.08 | 100% | 1.86 -> 0.02 | 2/4 |
| full hemisphere | 45 | 4/4 | 0.007 (0.014) | 0.03 (0.05) | 0.026 / 0.06 | 100% | 1.50 -> 0.01 | 4/4 |
| full hemisphere | 60 | 4/4 | 0.005 (0.010) | 0.02 (0.03) | 0.021 / 0.05 | 100% | 1.31 -> 0.01 | 4/4 |
| full hemisphere | 90 | 4/4 | 0.003 (0.004) | 0.01 (0.01) | 0.016 / 0.04 | 100% | 1.89 -> 0.01 | 4/4 |
| ring 25-40 deg | 10 | 4/4 | 0.111 (0.206) | 0.42 (0.71) | 0.533 / 1.35 | 100% | 1.45 -> 0.24 | 0/4 |
| ring 25-40 deg | 15 | 4/4 | 0.114 (0.210) | 0.38 (0.70) | 0.396 / 0.97 | 100% | 1.16 -> 0.19 | 0/4 |
| ring 25-40 deg | 20 | 4/4 | 0.089 (0.100) | 0.30 (0.32) | 0.298 / 0.73 | 100% | 1.51 -> 0.17 | 0/4 |
| ring 25-40 deg | 30 | 4/4 | 0.058 (0.087) | 0.20 (0.28) | 0.196 / 0.48 | 100% | 1.89 -> 0.10 | 0/4 |
| ring 25-40 deg | 45 | 4/4 | 0.034 (0.081) | 0.11 (0.27) | 0.179 / 0.43 | 100% | 1.66 -> 0.06 | 0/4 |
| ring 25-40 deg | 60 | 4/4 | 0.038 (0.051) | 0.13 (0.17) | 0.136 / 0.33 | 100% | 1.24 -> 0.07 | 0/4 |
| ring 25-40 deg | 90 | 4/4 | 0.018 (0.027) | 0.06 (0.09) | 0.111 / 0.27 | 100% | 1.97 -> 0.03 | 0/4 |
| overhead only (50-85 deg) | 10 | 4/4 | 0.176 (0.288) | 0.89 (1.41) | 0.902 / 3.21 | 100% | 1.01 -> 0.41 | 0/4 |
| overhead only (50-85 deg) | 15 | 4/4 | 0.160 (0.190) | 0.56 (0.66) | 0.768 / 2.08 | 100% | 1.03 -> 0.21 | 0/4 |
| overhead only (50-85 deg) | 20 | 4/4 | 0.156 (0.315) | 0.46 (0.88) | 0.688 / 1.79 | 100% | 1.31 -> 0.18 | 0/4 |
| overhead only (50-85 deg) | 30 | 4/4 | 0.071 (0.096) | 0.49 (0.80) | 0.517 / 1.31 | 100% | 1.31 -> 0.20 | 0/4 |
| overhead only (50-85 deg) | 45 | 4/4 | 0.144 (0.236) | 0.46 (0.70) | 0.469 / 1.15 | 100% | 1.25 -> 0.13 | 0/4 |
| overhead only (50-85 deg) | 60 | 4/4 | 0.073 (0.173) | 0.30 (0.50) | 0.381 / 0.97 | 100% | 1.13 -> 0.12 | 0/4 |
| overhead only (50-85 deg) | 90 | 4/4 | 0.082 (0.119) | 0.30 (0.44) | 0.294 / 0.71 | 100% | 1.58 -> 0.09 | 0/4 |
| one side (+-60 deg) | 10 | 4/4 | 0.112 (0.259) | 0.43 (0.98) | 0.955 / 2.92 | 100% | 2.26 -> 0.10 | 0/4 |
| one side (+-60 deg) | 15 | 4/4 | 0.172 (0.251) | 0.74 (1.01) | 0.780 / 2.43 | 100% | 1.37 -> 0.15 | 0/4 |
| one side (+-60 deg) | 20 | 4/4 | 0.065 (0.164) | 0.29 (0.76) | 0.499 / 1.49 | 100% | 1.93 -> 0.07 | 0/4 |
| one side (+-60 deg) | 30 | 4/4 | 0.050 (0.061) | 0.22 (0.26) | 0.411 / 1.23 | 100% | 1.61 -> 0.05 | 0/4 |
| one side (+-60 deg) | 45 | 4/4 | 0.030 (0.057) | 0.13 (0.25) | 0.213 / 0.63 | 100% | 1.88 -> 0.03 | 0/4 |
| one side (+-60 deg) | 60 | 4/4 | 0.038 (0.047) | 0.18 (0.22) | 0.203 / 0.60 | 100% | 1.63 -> 0.04 | 0/4 |
| one side (+-60 deg) | 90 | 4/4 | 0.047 (0.068) | 0.22 (0.32) | 0.177 / 0.52 | 100% | 1.44 -> 0.05 | 0/4 |

What this says:

- With the calls spread over the hemisphere, the solver recovers 1 mm / 5 us
  perturbations to 0.01-0.03 mm and 0.03-0.1 us, and direction errors drop
  from ~1.5 deg (CAD geometry) to ~0.01-0.04 deg. Stated uncertainties match
  the actual errors (99-100 % within 1.96 sigma).
- The *spread* of directions matters far more than the count. A ring at one
  elevation, only overhead, or only one side is 5-30x worse conditioned
  (z offsets and delays separate only with varied elevation; horizontal
  offsets need azimuth spread). The coverage check never calls those
  "good"; with full-hemisphere calls it does by 30-45 calls (half the 30-call
  trials, all 45+ call trials).
- These numbers are the noise floor of an idealised room (point sources,
  three paths). Real accuracy will be limited by unmodelled acoustics; see the
  jitter and reflection rows below.

### Study: realistic conditions

Same setup, with the effects an idealised simulation leaves out (4 trials per
row): extra random arrival-time error per call and mic (stands in for
diffraction by the fixture, port response vs angle and nearby reflectors), a
hard table close under the ports, and a weaker phone in a noisier room. The
'good' column uses the shipped checks, including the reflections check (its
median gating shift is shown for the table rows).

| condition | calls | solved | pos err RMS mm (worst) | delay err RMS us (worst) | reported max sigma mm / us | within 1.96 sigma | dir err deg uncal -> cal | 'good' |
|---|---|---|---|---|---|---|---|---|
| full, 2 us arrival jitter | 15 | 4/4 | 0.614 (0.804) | 2.36 (3.60) | 1.227 / 3.97 | 96% | 1.94 -> 1.24 | 0/4 |
| full, 2 us arrival jitter | 30 | 4/4 | 0.435 (0.561) | 1.37 (1.55) | 0.904 / 2.26 | 98% | 1.93 -> 0.81 | 0/4 |
| full, 2 us arrival jitter | 45 | 4/4 | 0.349 (0.391) | 1.25 (1.70) | 0.731 / 1.73 | 96% | 1.89 -> 0.82 | 0/4 |
| full, 2 us arrival jitter | 60 | 4/4 | 0.297 (0.373) | 1.26 (1.58) | 0.636 / 1.51 | 95% | 1.98 -> 0.83 | 0/4 |
| full, 2 us arrival jitter | 90 | 4/4 | 0.239 (0.339) | 0.96 (1.17) | 0.517 / 1.22 | 96% | 2.16 -> 0.71 | 2/4 |
| full, 5 us arrival jitter | 15 | 4/4 | 0.839 (0.950) | 2.81 (3.72) | 1.806 / 5.56 | 100% | 2.59 -> 1.90 | 0/4 |
| full, 5 us arrival jitter | 30 | 4/4 | 0.778 (0.836) | 2.41 (3.06) | 1.464 / 3.94 | 98% | 2.47 -> 1.99 | 0/4 |
| full, 5 us arrival jitter | 45 | 4/4 | 0.640 (0.748) | 2.44 (2.64) | 1.303 / 3.27 | 96% | 2.57 -> 1.98 | 0/4 |
| full, 5 us arrival jitter | 60 | 4/4 | 0.564 (0.671) | 2.57 (3.19) | 1.169 / 2.97 | 94% | 2.69 -> 1.90 | 0/4 |
| full, 5 us arrival jitter | 90 | 4/4 | 0.518 (0.539) | 2.21 (2.62) | 0.995 / 2.58 | 96% | 2.61 -> 1.72 | 0/4 |
| full, hard table 11 cm below, no guard | 60 | 4/4 | 0.226 (0.396) | 0.79 (1.35) | 0.033 / 0.08 | 7% | 1.67 -> 0.41 | 0/4 (median gating shift 0.76 us) |
| full, hard table 11 cm below, guard 110 mm | 60 | 4/4 | 0.096 (0.158) | 0.37 (0.51) | 0.052 / 0.14 | 35% | 1.67 -> 0.22 | 0/4 (median gating shift 0.76 us) |
| full, hard table 25 cm below | 60 | 4/4 | 0.006 (0.010) | 0.02 (0.04) | 0.022 / 0.05 | 100% | 1.74 -> 0.01 | 4/4 (median gating shift 0.26 us) |
| full, low SNR (call 40 LSB at 1 m, noise 8 LSB) | 45 | 4/4 | 0.047 (0.052) | 0.17 (0.23) | 0.086 / 0.23 | 94% | 1.20 -> 0.09 | 4/4 |
| full, low SNR + 2 us jitter | 60 | 4/4 | 0.412 (0.620) | 1.43 (1.93) | 0.648 / 1.59 | 93% | 1.32 -> 0.86 | 0/4 |

Reading it:

- **Unmodelled timing error dominates in practice.** With 2 us per arrival
  (~0.7 mm of path) the positions come out to 0.24-0.43 mm RMS and the delays
  to ~1-1.4 us; with 5 us, 0.5-0.8 mm and 2-3 us, still roughly halving the
  CAD error. The stated sigma tracks this (93-100 % of errors within 1.96
  sigma), and the precision check holds the verdict until enough calls are in:
  "good" at 2 us needs ~90+ calls, which a 4-minute run at 1.5 s provides; at
  5 us the hint asks for more calls than one run gives (repeat, or accept
  "almost" knowing the stated sigma).
- **The table echo is the one bias sigma cannot see:** 11 cm below the ports
  gives 0.23 mm error with a stated sigma of 0.03 mm (0.10 mm with the
  surface option set). The reflections check now catches it (0/4 "good");
  at 25 cm the bias is gone. Hence step 1 of the procedure: raise the array.
- A 4x weaker phone with 2x the noise (14 dB less SNR) still gives 0.05 mm.
- How many calls: with honest full-hemisphere coverage, 30-45 calls reach
  the noise floor in an ideal room; in a real room plan on 90-160 (the
  default 4 minutes) and let the precision check decide.



### Study: hard acoustics, old against new picking

`pacal-sim eval --calls 60 --trials 2 --seed 11` (plus the options below;
table under the array at 40 cm unless stated), the code of 1 Dec ("old")
against this one ("new"). "Shadowed": on 1-3 channels of each affected
call the direct sound is 10 dB down and a local echo 3x stronger follows
60-400 us later (the real failure). "Reverb": floor, four walls, ceiling
and a diffuse tail (RT60 0.6 s). Wrong picks: valid arrivals of accepted
calls more than 20 us from the truth. Live cone: the 95 % cone of each call
as first shown (nominal model) against the true direction.

| scenario | wrong picks old -> new | live cone95 covers old -> new | calls > 10 deg off | pos err mm old -> new |
|---|---|---|---|---|
| clean room | 0 -> 0 of 480 | 92-100 % -> 97-100 % | 0 -> 0 | 0.007-0.012 -> 0.007-0.012 |
| reverb | 1-8 -> 1-8 of 480 | 88-97 % -> 93-97 % | 0-1 -> 0-1 | 0.007-0.009 -> 0.007-0.010 |
| reverb, 60 % of calls shadowed | 43-55 -> 5-8 of ~460 | 50-52 % -> 90-97 % | 24-28 -> 0-1 | 0.013 -> 0.011-0.038 |
| every call shadowed, no wall | 73-78 -> 2-4 of ~440 | 20-28 % -> 89-98 % | 38-42 -> 0 | 0.05-0.21 -> 0.11-0.24 |
| reverb, hard table 10 cm under the ports | 1 -> 1-8 of 480 | 82-90 % -> 83-92 % | 0-3 -> 1-2 | 0.30-0.62 -> 0.28-0.56 |
| reverb, absorbing table 10 cm under | 1-8 -> 1-8 of 480 | 88-95 % -> 92-95 % | 0-1 -> 0-1 | 0.014-0.078 -> 0.027-0.079 |

A hard surface close under the ports still biases the calibration (the
echo overlaps the direct pulse); the reflections check is what catches it:
the surface-echo detector reads 0.52 (110 mm, reflection coefficient 0.5),
0.70 (150 mm, 0.7), 0.64 (250 mm, 0.7), 0.21 (110 mm, absorbing) and 0.06
without a surface, each time at the right height. Calls from below the
array plane (`--below 0.3`: 30 % of calls at -60..0 deg, 90 calls, 2 us
unmodelled jitter) cut the z error from 0.39-0.53 mm to 0.06-0.15 mm, the
largest stated z sigma from ~0.5 to ~0.22 mm, the delay error from 0.8-1.6
to 0.15-0.43 us, and the per-mic z/delay posterior correlation from 0.86
to ~0.5. Tests: `sim/tests/robust_picks.rs`.

### Study: bird-like test calls

`pacal-sim eval --calls 60 --trials 3 --call NAME` (the default simulated
room: a hard table 11 cm under the ports and a wall; `--reverb`: walls,
ceiling and an RT60 0.6 s tail; `--jitter 2`: 2 us unmodelled per-arrival
error), with the narrowband handling of "Calls" (envelope-anchored
validation, 0.025 pulse widths of extra arrival sigma). Live = the nominal
model, as before the first solve. Truth perturbation 1 mm / 5 us.

| room | call | accepted / rejected | wrong picks (> 20 us) | live direction error, median | live cone95, median | truth inside cone95 | accepted calls > 10 deg off | calibration: position error RMS (stated max sigma, errors within 1.96 sigma) |
|---|---|---|---|---|---|---|---|---|
| table 11 cm | chirp 2-10 kHz 50 ms | 180 / 0 | 0 % | 1.6 deg | 3.6 deg | 92 % | 0 | 0.12 mm (0.04, 16 %) |
| table 11 cm | bird sweep 5-7 kHz 80 ms | 164 / 16 | 1.2 % | 2.7 deg | 10.2 deg | 98 % | 19 (12 %) | 1.15 mm (0.42, 26 %) |
| table 11 cm | sibilant 6 kHz +-750 Hz 100 ms | 149 / 31 | 4.5 % | 2.2 deg | 11.6 deg | 88 % | 21 (14 %) | 1.19 mm (0.55, 41 %) |
| table 11 cm | thrush 2-3.5 kHz 250 ms | 154 / 26 | 13 % | 4.3 deg | 15.6 deg | 99 % | 22 (14 %) | 3.75 mm (0.62, 30 %) |
| reverberant | chirp | 180 / 0 | 0.8 % | 1.5 deg | 4.5 deg | 92 % | 2 | 0.22 mm (0.04, 20 %) |
| reverberant | bird sweep | 156 / 24 | 1.5 % | 2.4 deg | 9.4 deg | 97 % | 18 (12 %) | 1.20 mm |
| reverberant | sibilant | 128 / 52 | 7 % | 2.5 deg | 11.0 deg | 82 % | 29 (23 %) | 1.30 mm |
| reverberant | thrush | 160 / 20 | 14 % | 4.5 deg | 14.5 deg | 99 % | 30 (19 %) | 4.01 mm |
| 2 us jitter | chirp | 180 / 0 | 0 % | 1.7 deg | 4.3 deg | 98 % | 0 | 0.44 mm (0.54, 80 %) |
| 2 us jitter | bird / sibilant / thrush | 156 / 134 / 155 accepted | 0.7 / 8 / 13 % | 2.0 / 3.1 / 4.8 deg | 9.3 / 11.2 / 15.5 deg | 97 / 82 / 97 % | 10-23 % | 1.1 / 1.1 / 3.8 mm |

What to expect from real bird calls with this array:

* **Direction:** a few degrees typical (median 2-5 deg, against 1.5 deg for
  the chirp), with 95 % cones of 9-16 deg that hold the truth in 82-99 % of
  accepted calls; 9-29 % of calls rejected ("arrivals inconsistent with a
  single source"), and 10-23 % of accepted calls more than 10 deg off (mostly inside
  their wide cones). Before the narrowband handling the cones were ~4 deg and
  held the truth in only 53-76 % of calls (sibilant: 26 % of calls > 10 deg
  off, wrong lobes and the mirror below the array); the envelope anchoring
  cut the sibilant's wrong picks from 8 % to 3-5 % and its far-off calls by
  about half; for the 2-3.5 kHz whistle the envelope (0.7 ms wide) cannot tell
  cycles (0.36 ms) apart well and 13 % of its picks stay wrong. Most of
  the error is the table echo inside the long pulse, which no gate removes.
* **Self-calibration:** useless or harmful (1.1-4 mm position error against
  ~1 mm uncalibrated in this simulation, with a stated sigma that covers it
  26-59 % of the time). A run with a narrowband call therefore gets a failing
  "call" check and is never "good"; calibrate with a chirp.
* **Motion** (`pacal-sim motion --calls bird,sibilant,thrush`): in free field
  the bird sweep and the whistle behave (still-source spread = stated sigma,
  MDR 0.3 and 0.1 deg/s at 61-67 dB), the sibilant fails now and then
  (spread 0.2 deg against a stated 0.006: occasional wrong lobes; at
  30 deg/s some estimates are off by degrees). In the reverberant room all
  three are far worse than the chirp (MDR 17-32 deg/s, chirp 5.5): their
  parts are different bands (sweep, whistle) or overlap their own
  reverberation, and their narrow band makes each pick fragile. None has
  parts with the same spectrum (the sibilant's thirds each hold 1.3 FM
  cycles, similar but not identical), so the frequency confound applies too.

## Hardware sessions (2 Dec 2026), reprocessed

Three phone runs, all with the array on pillows (ports ~9-12 cm above the
pillow), surface option unset: S1 a very reverberant room, S2 a less echoey
room, S3 on a large heap of pillows. `pacal-reprocess <session>` replays
the raw audio through this code (live solves every 5 calls, 2 us delay
prior) and compares with what the live server stored.

| | S1 old -> new | S2 old -> new | S3 old -> new |
|---|---|---|---|
| accepted / rejected | 149/12 -> 138/23 | 159/0 -> 158/1 | 159/0 -> 154/5 |
| calls with RMS > 10 us in the final solve | 68 (46 %) -> 0 | 34 (21 %) -> 0 | 20 (13 %) -> 0 |
| outlier arrivals | 11.4 % -> 1.5 % | 4.7 % -> 2.9 % | 5.1 % -> 3.7 % |
| split-half, mm / us | 0.65 / 2.69 -> 0.23 / 0.67 | 0.49 / 1.81 -> 0.20 / 0.32 | 0.19 / 1.08 -> 0.16 / 0.31 |
| stated max sigma, mm / us | 0.67 / 2.10 -> 0.43 / 1.23 | 0.59 / 1.44 -> 0.37 / 0.98 | 0.39 / 1.09 -> 0.31 / 0.89 |
| live direction vs solved source, median (> 10 deg) | 8.6 deg (61) -> 0.8 deg (0) | 1.6 deg (19) -> 0.7 deg (0) | 2.4 deg (11) -> 0.7 deg (0) |
| solved source inside the live 95 % cone | 21 % -> 97 % | 67 % -> 97 % | 52 % -> 88 % |
| live cone95 median | 3.0 -> 2.8 deg | 2.4 -> 1.9 deg | 1.8 -> 2.2 deg |
| per-call processing, median ms (this VM) | 82 -> 72 | 90 -> 72 | 100 -> 82 |

The new reflections check finds the pillow: "a surface about 8 cm under
the ports echoes 36 % / 30 % / 31 % of the sound" in S1 / S2 / S3. With
the surface option at 100 mm (S1) the corrections move by 0.97 mm
horizontally and 0.88 mm in z (RMS), as much as the runs differ from each
other: between runs the corrections differ by 1.2-1.3 mm horizontally and
1.3 mm in z per port (old or new picking alike, 5-10x the split-half), and
the z differences follow the delay differences (r = +0.86..+0.97, ~1.4-1.8
us/mm). With the delays fixed at zero the z differences drop to ~0.5 mm,
the horizontal ones stay. Raise the array off its support (>= 25-40 cm) or
use a thick open-cell foam under it, and add calls from below the array
plane, before trusting sub-millimetre corrections.

## Build, test, run locally

Rust per `/mnt/agent/context/rust.md`; keep target dirs under /root.

```sh
cd calibration
export CARGO_TARGET_DIR=/root/cargo-target/pacal
cargo test -j 2                      # proto, core, server unit tests
cargo build -j 2 --release
# local server without auth (only allowed on 127.0.0.1)
PACAL_DATA_DIR=/tmp/pacal PACAL_BIND=127.0.0.1:8090 PACAL_DEV_NO_AUTH=1 target/release/pacal-server &
PACAL_DATA_DIR=/tmp/pacal target/release/pacal-server token-add sim > /tmp/pacal-token   # prints a device token
target/release/pacal-sim stream --url http://127.0.0.1:8090 --token-file /tmp/pacal-token --calls 60 --fast --truth-out /tmp/truth.json
target/release/pacal-sim compare --truth /tmp/truth.json --result /tmp/pacal/sessions/<id>/result.json
target/release/pacal-sim eval --calls 45 --dist full --trials 5     # offline, no server
target/release/pacal-sim sweep --trials 4                          # the study table
target/release/pacal-sim eval --calls 60 --reverb --shadow 0.6      # hard acoustics (see --help in sim/src/main.rs)
target/release/pacal-reprocess /path/to/sessions/<id> --out /tmp/rerun-<id> [--surface-mm 100]   # replay a recorded session (also checks the early pass against the final)
target/release/pacal-reprocess cross /tmp/rerun-A /tmp/rerun-B     # run-to-run consistency
target/release/pacal-reprocess /path/to/sessions/<id> --out /tmp/rp --priors none --range-prior 3000,1.5   # re-solve with another source-range prior (default 1000 mm, ln sd 1.5)
target/release/pacal-relabel /path/to/datasets/<name> --calibration /path/to/sessions/<id>   # dry run: how labels move with another calibration
target/release/pacal-relabel /path/to/datasets/<name> --calibration /path/to/sessions/<id> --write --backup /path/outside/the/dataset   # rewrite input.json + labels.json (restart the server after)
target/release/pacal-returns /path/to/sessions/<id> '#81' --out /tmp/call81.json   # Returns views of one recorded call (or `list`)
target/release/pacal-returns /path/to/sessions/<id> motion --ok-only [--fraction 0.2]   # Motion view of every call + null statistics
target/release/pacal-sim motion --calls chirp,motion,noise --durs 60,90,150 --rates 0,5,30,100 [--room reverb|board|disp]   # motion Monte Carlo
target/release/pacal-sim eval --calls 60 --call thrush        # any call of the app (bird tests: bird, sibilant, thrush)
# Firmware-0.3.0-like device: WebSocket uplink, 20 ms packets, real time; a script playing the phone reports latencies
target/release/pacal-sim stream --url http://127.0.0.1:8090 --token-file /tmp/pacal-token --calls 24 --ws --packet-ms 20 &
node tools/latency_e2e.mjs ws://127.0.0.1:8090/ws /tmp/latency.json --seconds 75
#   (0.2.x-like POST device instead: --packet-ms 100 --post-rtt-ms 200; --batch N caps packets per POST)
# Returns mode round trip: device emulator + a script playing the phone, against the local server
target/release/pacal-sim probe-device --url http://127.0.0.1:8090 --token-file /tmp/pacal-token --schedule /tmp/pacal/sched.jsonl --calls 6 &
node tools/returns_e2e.mjs ws://127.0.0.1:8090/ws /tmp/pacal/sched.jsonl /tmp/returns-e2e --calls 6
node tools/returns_render.mjs /tmp/call81.json /tmp/r81 && python3 tools/returns_render.py /tmp/r81/frames-light.json /tmp/r81   # views to PNG
target/release/pacal-sim follow --url ... --token-file ...           # render calls for a real phone page
```

## Deploy

`deploy/deploy.sh [--restart]` builds a static musl binary and publishes
`/mnt/agent/apps/phasedarray-cal/` (`app.json`, `entrypoint`, `pacal-server`).
`scale` is min = max = 1: device and phones must reach the same instance, and
open WebSockets do not count as activity. The app VM has one vCPU and its data
dir is a network (FUSE) mount, so all session file I/O runs on one writer
thread and tokio uses four workers; with synchronous writes in the request
path the deployed server fell behind real time during testing. State is in
`/mnt/agent/appdata/phasedarray-cal/`: `device-tokens.json` (SHA-256 only),
`ui-sessions.json` (hashes), `sessions/<id>/` (meta,
events, detections, raw `audio.pac`, `result.json`, `result.csv`).

## Sign-in

- **Device:** `Authorization: Bearer <token>`. Create tokens in the app
  (Device tokens: shown once, only the hash is stored), or from a shell with
  `PACAL_DATA_DIR=/mnt/agent/appdata/phasedarray-cal pacal-server token-add <label>`
  (prints it to that terminal). Revoke in the app or with `token-revoke <id>`.
  The running server picks up tokens added or revoked from the shell.
- **People:** a server-side session (30 days) in a `__Host-` HttpOnly, Secure,
  SameSite=Strict cookie; WebSockets and state-changing requests must come
  from the app's own Origin. Two ways to get one:
  1. **Access key (active now):** Cole runs, in his own shell on any VM with
     the `/mnt/agent` mount,
     `PACAL_DATA_DIR=/mnt/agent/appdata/phasedarray-cal /mnt/agent/apps/phasedarray-cal/pacal-server access-key-add my-phone`.
     It prints a key (`xxxxxx-xxxxxx-xxxxxx-xxxxxx`, ~118 bits) once and stores
     only its SHA-256; he types it on the phone's sign-in page once. Keys are
     separate from device tokens (neither works as the other), rate-limited
     (10 failures per 10 minutes) and revocable (`token-list`,
     `token-revoke <id>`). No plaintext secret is kept at rest. Don't have an
     agent run this for you: the key would land in its transcript.
  2. **login.east OIDC (ready, not yet registered):** the server implements
     the code + PKCE flow as backend-for-frontend (Ed25519 token checked
     against login's JWKS, `aud` = this host, `sub` must be listed in the
     app's `allowed-users`). It turns on when the app directory contains
     `oidc-client-id`. Registering the client is a change to the platform's
     login app plus a login restart (about a minute of sign-in downtime for
     every app), so it was not done here: add
     `phasedarray-cal=https://phasedarray-cal.$LOGIN_COOKIE_DOMAIN/auth/callback/`
     to `LOGIN_CLIENTS` in the microvms repo's `apps/login/entrypoint` (as
     tasks/fsadmin/credentials are), publish login, then
     `echo phasedarray-cal > /mnt/agent/apps/phasedarray-cal/oidc-client-id`,
     put Cole's login user id in `allowed-users`, and restart this app.
