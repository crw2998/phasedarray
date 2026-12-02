# Acoustic self-calibration (server, solver, phone app, simulator)

Rust workspace for calibrating the 8-microphone array (controller E7, D2 mics
on ports 1A..4B). The device streams all eight channels to a server
(`phasedarray-cal` on the microvms apps platform); a phone emits chirps from
positions nobody measures; the server detects each call, estimates its
direction with an error cone, and jointly solves the microphone positions,
per-channel delays and every source position from the audio and its timing
metadata alone. The procedure for Cole is in [PROCEDURE.md](PROCEDURE.md);
the firmware is in [`../firmware/rust-stream`](../firmware/rust-stream/README.md).

- **App:** <https://phasedarray-cal.east.colewinstanley.com/> (phone UI)
- **Upload URL (fixed):** `https://phasedarray-cal.east.colewinstanley.com/api/ingest`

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
native_pdm.c 8 x 48 kHz  --FFI-->      POST /api/ingest (Bearer device token)
halfband -> 24 kHz                     decode, per-epoch ring (90 s),          WS /ws: ping/pong clock sync,
100 ms packets, Rice codec  --HTTPS->  frame->time map (lower envelope)  <---  start, emit{id, server_us, call}
PSRAM ring (10 s), retries             per emit: window -0.15..+0.45 s         --->  detection{dir, cone, map}
SNTP + esp_timer stamps                matched filter -> GCC-PHAT (gated)            coverage{cells, verdict, hint}
                                       -> arrivals -> direction posterior           calibration{mics +- sigma}
                                       every 5 calls: joint solve                   final{result.json/.csv}
                                       sessions in /mnt/agent/appdata/phasedarray-cal
```

### Streaming format and bandwidth

Raw capture is 8 x 48 kHz x 16 bit = 6.1 Mbit/s, too much to rely on over
TLS from an ESP32-S3 while it also services PDM DMA. The calls use 1-11 kHz,
so the firmware halves the rate with a 55-tap Kaiser halfband (flat to
10 kHz within 0.002 dB, >= 78 dB above 14 kHz, integer arithmetic, identical
in firmware and simulator) to 24 kHz: 3.07 Mbit/s raw. Each 100 ms packet is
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

### Per-call processing (`core/src/pipeline.rs`, `tdoa.rs`, `direction.rs`)

1. Multichannel matched filter with the call template (the phone and server
   synthesise the same call from the same formula and seed) over the search
   window; peak-to-median >= 13 dB.
2. GCC-PHAT on all 28 pairs of the call segment, three peaks per pair within
   the physical lag limit, evaluated directly on a 5 us grid and refined by
   Newton iteration on the band-limited correlation (no interpolation bias;
   < 0.05 us on synthetic fractional delays).
3. Robust fit of 8 relative arrival times (consensus start, IRLS, per-pair
   peak re-selection), pair-closure sigma as the call's noise.
4. Reflection gating: chirps are 50 ms long, so a table echo 0.1-0.7 ms later
   overlaps the direct sound and biases plain GCC. Each channel is
   pulse-compressed (phase-only matched filter, Hann spectral window for low
   sidelobes), gated with a Hann window around its own direct arrival, and
   GCC is repeated on the gated pulses (twice). In simulation this cut the
   bias from a table 11 cm below the ports from 0.4 mm to ~0.06-0.2 mm, and to
   the noise floor at >= 25 cm.
5. Direction: likelihood over a 2 x 2 deg azimuth/elevation grid of the upper
   hemisphere, marginalised over ranges 0.4-5 m, emission time profiled out,
   per-channel variance = arrival variance + model variance (4 us before
   calibration, from the calibration covariance after, floor 0.5 us). The MAP
   is refined by Gauss-Newton in the tangent plane; its covariance gives the
   error ellipse and the 68/95 % cone, replaced by the grid mass radius when
   the posterior is broad or multimodal (then flagged ambiguous). The phone
   gets direction, range, cones, ellipse and a sparse log-scale probability
   map.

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
- **CAD prior:** p ~ N(0, 3 mm^2) per component, q ~ N(0, 25 us^2); a weak
  log-range prior (1 m, x/e^1.5) keeps far-field calls' range/emission-time
  near-degeneracy well conditioned.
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
elevations), <= 25 % outlier arrivals, and no strong early echo: the median
over calls of the largest arrival shift caused by reflection gating must stay
below max(0.6 us, 3 x the pair-closure sigma). That last check catches the one
failure mode the statistical sigma cannot see (a hard surface ~10-15 cm under
the ports biases positions by 0.1-0.4 mm while sigma stays tiny). The hint
names the nearest empty cell ("low on the rear-left side") and, when the
precision target is not met, roughly how many calls in total would meet it at
the measured noise (precision ~ 1/sqrt(calls) at a fixed spread).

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
