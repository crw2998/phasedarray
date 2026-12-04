# Acoustic self-calibration: procedure

Goal: measure, for each of the eight microphones, the effective acoustic-port
position (mm, in the fixture CAD frame) and the channel delay (µs), using only
recorded phone calls from positions that nobody measures. Takes about 5
minutes once the device streams.

## What you need

- The assembled array (controller E7, eight D2 mics on 1A..4B), on USB power.
  A USB-C source advertising 1.5 A or more (a Mac port reads about 440 mV CC sense)
  passes the default `supply usbc` check. A USB-A port (e.g. the probe Pi,
  about 190 mV) needs `set supply usb-default` once (firmware ≥ 0.2.3; see
  `firmware/rust-stream/README.md` and `firmware/probe-pi/`). Cable it by the real port labels (1 Dec handedness fix):
  station 1→2B, 2→2A, 3→1B, 4→1A, 5→4B, 6→4A, 7→3B, 8→3A (ports 1A–2B on
  the controller's right edge, 3A–4B on its left). The app's nominal geometry
  is the as-built one for the da116f5 frame with the real boards
  (`mechanical/optimized-fixtures-v9/.../as-built-microphone-coordinates.csv`).
- Wi-Fi the controller can join, and the device provisioned (below).
- A phone with a loudspeaker and a browser (iPhone: iOS 17+ plays through the
  silent switch; otherwise turn the ringer on).
- A room thermometer, or a guess of the room temperature to within ~2 °C
  (1 °C error scales every distance by 0.17 %).

## 1. Set up the array (this matters for accuracy)

1. **Raise the array at least 25 cm (better 40 cm) above any hard surface**:
   put it on a box, a stack of books or a stool. A hard table right under the
   ports (about 10 cm) reflects each call back up within a fraction of a
   millisecond and biases the result by 0.1–0.4 mm in simulation. If you can't
   raise it, lay a folded towel or foam under it and pick the matching
   "Hard surface below the ports" option in the app (the solver then
   down-weights calls whose echo would overlap).
2. Keep at least 1 m of clear space around it; stay away from walls if you
   can. Don't touch or move the array during the run.
3. Note the room temperature.

## 2. Provision and start the device (once per device)

1. First time only, create a sign-in key in your own shell (any VM with
   `/mnt/agent`; not through an agent, so the key stays out of transcripts):
   ```
   PACAL_DATA_DIR=/mnt/agent/appdata/phasedarray-cal /mnt/agent/apps/phasedarray-cal/pacal-server access-key-add my-phone
   ```
   It prints the key once. On the phone open
   <https://phasedarray-cal.east.colewinstanley.com/>, enter the key (the
   phone stays signed in for 30 days).
2. In the app open **Device tokens**, enter a label (e.g. `E7 #1`) and
   **Create token**. Copy it; it is shown only once.
3. Flash `firmware/rust-stream` (see its README) and open the serial monitor
   (`espflash monitor`). Type:
   ```
   set ssid <your Wi-Fi name>
   set pass <your Wi-Fi password>
   set token <the token you just copied>
   reboot
   ```
   The token and password stay in the device's NVS; `show` masks them.
4. After the reboot the monitor shows `Wi-Fi connected` and `SNTP synced`.
   Type `start` (or press BOOT briefly). The firmware checks the USB CC
   voltage (380–1000 mV window, or 150–1000 mV with `supply usb-default`) and
   /FAULT before it powers the mics, exactly like the bring-up app; `stop` or
   another BOOT press turns them off. The app's **Device → Diagnostics**
   section shows the supply reading, capture state, uplink counters and the
   device's recent log lines.
5. In the web app the **Device** card turns green ("device streaming") and the
   eight level bars move when you talk. A bar that stays flat is a dead or
   unplugged mic; the calibration still runs with 6–7 channels but that mic
   gets no calibration.

## 3. Run the calibration

1. In **Calibration run**: enter the temperature, the surface option, keep
   the call at "Chirp 2–10 kHz" (use "1–8 kHz" if your phone's speaker is
   weak), every 1.5 s, run for 4 min. Press **Test sound** once and set the
   phone volume to maximum.
2. Press **Start**. The phone chirps every ~1.5 s (randomly jittered). Hold the
   phone with the speaker facing the array, 0.5–2 m away, and **keep moving
   slowly**: walk around the array, and vary the height from just above the
   level of the array (low) to well above it (overhead). The exact positions
   do not matter and are never entered.
3. Each detected call appears on the hemisphere plot within about a second:
   a dot for its direction and a ring for its 95 % error cone, plus the
   probability map of the latest call. Sky cells turn green as you cover them.
   The line under the plot says where to go next ("Next: move the phone low
   on the rear-left side").
   - Plot orientation: seen from above; centre = straight up, edge = level
     with the ports; top = rear (+Y), bottom = front (−Y, the side with the two
     front stand rods), right = +X.
   - Hold the phone still for each chirp if you can (the chirp is 50 ms; slow
     walking is fine).
   - A red dot/ring is a rejected call (too quiet, clipped, ambiguous). If
     several are "clipping", step back or lower the volume.
4. Watch the badge: **collecting → almost there → good sample**. "Good" needs
   all of:
   - at least 30 accepted calls;
   - at least 75 % of the 20 sky cells covered (8 low, 8 middle, 4 overhead);
   - at least 5 calls in each elevation band (low 0–30°, middle 30–55°,
     high 55–90°);
   - predicted worst-case mic position uncertainty ≤ 0.5 mm and delay
     uncertainty ≤ 2 µs at the directions collected;
   - after the first solves, ≤ 25 % of arrivals flagged as outliers;
   - no strong surface echo under the array ("reflections" check; it names
     the estimated height of the surface). If it fails, a hard surface is
     too close under the ports: raise the array or put a towel under it, and
     start a new run;
   - no port that disagrees with the array model in most calls
     ("channels" check). If it fails for a port, check its cable, the port
     map (`set portmap`) and that board.

   Calls whose arrival times cannot be explained by one sound source (an
   echo or a correlation side lobe won on several mics) are rejected with
   "arrivals inconsistent with a single source"; a few per run in an echoey
   room are normal. A call that fits poorly but is kept is drawn with a
   wide cone.

   If only the precision check fails, the hint says roughly how many calls
   in total reach the target at the noise level measured in your room; keep
   going (or extend the run) until then.

   In simulation a good sample typically takes 30–45 calls (about a minute)
   with honest coverage. Keep going to the end of the 4 minutes for extra
   margin, or press **Finish** once it says good.
5. After **Finish** the server waits for the last calls, solves once more
   (plus two half-sample solves as a consistency check) and shows the
   **Calibration** table: per station and port, the position correction dx, dy,
   dz (mm, ±1σ) and the channel delay (µs, ±1σ, zero mean). Download the
   **JSON** (everything, including per-mic covariance, coverage, split-half
   check) and the **CSV** (the columns of
   `calibration-registration-template.csv` followed by the calibrated values).

## 4. Check the result

- Corrections should be within a few mm of CAD and delays within a few µs.
  A port that moved by > 12 mm, or with residuals far above the others, is
  reported as a warning: suspect the DMA slot mapping (`set portmap`, see the
  firmware README) or a damaged/misseated board.
- `split_half` in the JSON is the RMS difference between solutions from the
  odd and even calls, scaled to the full set: if it is several times larger
  than the stated σ, something systematic (reflections, a moving array, a
  wrong temperature) is going on. Repeat with the array raised.
- Runs repeated in different rooms (2 Dec 2026) agreed to about 1.1 mm
  horizontally and 1.3 mm in z per port, several times the stated σ: treat
  the stated σ as a lower bound until repeated runs agree better. Port
  heights and channel delays trade against each other when every call comes
  from above (see the note on tilting below).
- Rows marked "prior-dominated" were not determined by the data (too few
  directions for that mic): collect more calls, especially low and overhead.

## 5. Optional: the Motion experiment (Returns card, Motion view)

Can one call show how its source moved? This tests it. Calibrate first (the
Returns card uses the latest calibration), set the array up as for a run,
and stand 1-1.5 m away.

1. **Call:** "Motion: 3 sweeps 2-10 kHz, 150 ms" (also try 90 and 60 ms).
   Keep the fraction at 33 % (each part is then exactly one sweep). The
   50 ms chirp is not usable for this: on the hardware its first and last
   thirds disagree by ~2 deg even when nothing moves (frequency-dependent
   effects of the board and the room).
2. **Null test (bias calibration):** tick "This chirp: holding still". Rest
   the phone on something (a chair back, a tripod), not in your hand, and
   chirp 8-10 times from each of 3-4 directions you will later swing through
   (e.g. low front, high front, side). The Motion view shows the bias
   estimate (n, mean, scatter) for this call and fraction; the scatter is the
   real null, i.e. the smallest motion you can hope to see. Untick the box
   afterwards.
3. **Still check:** 5 more still chirps *without* the box: they should come
   out "not significant" (Delta/sigma below ~2.5) after the bias subtraction.
4. **Swings at known rates:** hold the phone at arm's length (about 0.7 m from
   your shoulder) and turn on the spot, or sweep the arm, at a steady pace
   through the chirp, e.g. 90 deg in 3 s (30 deg/s), 90 deg in 1 s
   (90 deg/s), 90 deg in 10 s (9 deg/s), each 5 times, horizontally and
   vertically. Note the direction you moved. Compare the reported rate and
   bearing with what you did; a phone metronome helps with the pace. Then try
   the slow end (2-5 deg/s, a bird) to see where it disappears into the
   null scatter.
5. Use the slider to re-run a probe at 10-50 % without chirping again
   (shorter parts: a longer lever arm but less sound in each part).

Repeat 2-4 with "Noise 2-10 kHz, 150 ms" and "Chirp 2-10 kHz, 150 ms" for
comparison, and with the array lifted off its support or on thick foam (the
board/pillow reflection is what spoils the chirp).

## 6. Optional: record bird-call datasets (Dataset card)

After a good calibration in the same setup, the **Dataset** card records
real samples of randomized thrush and warbler calls, each labelled with the
direction of two reference chirps played before and after the calls. Rest
the phone on something (or hold it very still) for each ~2.5-5 s sample; the
card flags a sample whose chirps disagree by more than 1 deg. Go round the
array at 8 azimuths, near (1 m) and far (2-3 m), low and high, 2 thrush and
2 warbler samples per position, until all 20 sky cells are green on both
datasets. Details, positions and the file schema: [DATASET.md](DATASET.md).
Download a dataset with the card's "Download dataset (.tar)".

## Notes

- The solution frame is the fixture CAD frame with an explicit gauge: the
  corrections have no net translation and no net rotation relative to CAD,
  and the delays have zero mean. Absolute array pose and a common delay are
  physically unobservable from time differences.
- Phone timing is only used to find each call in the stream (±0.15/+0.45 s
  window); the calibration uses the microphones' relative arrival times.
- Sessions are stored on the server (`/mnt/agent/appdata/phasedarray-cal/sessions/<id>/`:
  raw audio packets, emits, detections, result) and can be reprocessed with
  the current code, read-only, into a separate directory:
  ```
  pacal-reprocess /mnt/agent/appdata/phasedarray-cal/sessions/<id> --out /tmp/rerun-<id> [--surface-mm 100]
  pacal-reprocess cross /tmp/rerun-A /tmp/rerun-B   # compare two runs' corrections
  ```
  It writes `report.md` (old against new), `report.json`, `detections.jsonl`
  and `result.json/csv`.
- Calls from below the array plane (tilting the array on a soft support,
  e.g. on its side, for part of the run) are processed like any other: in
  simulation 30 % such calls cut the z error about 3x and decouple port
  heights from channel delays. The hemisphere plot does not show them yet
  and the coverage cells count them as "low"; until the app guides it, tilt
  the array only for the second half of a run and keep it still otherwise.
