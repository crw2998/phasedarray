# Narrowband geometry comparison

The three revised arrangements improve competing-lobe statistics over the existing ring, but sacrifice angular resolution. **None eliminates strong alternative directions across the entire 3–10 kHz band.** All final comparisons use the same 2,048 area-uniform random upper-hemisphere direction/frequency scenarios (1024 per independent seed [60917, 91033]), plus 20 separately counted fixed endpoint probes. All population, seven individual frequency-bin, and checked steering-search stability requirements passed.

The split irregular banks are the most useful next prototype of this shortlist: they materially reduce nearly equal competing peaks while preserving more resolution than the compact banks. The nested arrangement is a nearby alternative. The compact staggered layout has weaker separated lobes but a substantially broader main response at low frequency. These are alternatives for a new multipart fixture; **the existing v2 cartridges and printed mounts are not qualified for these coordinates.**

| Geometry | Competitor median / p95 / observed worst, dB | Cases ≥−1 dB / ≥−3 dB | Half-power equivalent diameter p95 | Main-region max radius p95 | Max cable screen |
|---|---|---|---|---|---|
| Existing 180 mm ring | -1.12 / -0.26 / -0.19 | 41.46% / 95.41% | 31.4° | 27.0° | Fails strict 130 mm target |
| Split irregular banks | -2.64 / -1.47 / -0.74 | 0.63% / 61.52% | 46.4° | 37.2° | 120.6 mm |
| Side-wired nested layout | -2.64 / -1.06 / -0.58 | 4.05% / 73.05% | 45.0° | 37.9° | 120.5 mm |
| Compact staggered banks | -3.42 / -2.12 / -0.74 | 0.93% / 33.30% | 57.7° | 48.1° | 119.4 mm |

Equivalent diameter is the diameter of a spherical cap with the connected half-power region's area. It is **not an azimuth/elevation beamwidth**; the region can be elongated or truncated at the horizon. The maximum radius and distant-response metrics expose that distinction. These widths are beam-shape/angular-separation measures, **not predicted bearing error**; a calibrated high-SNR single-source fit could locate more precisely than the beam width, but that requires a noise/error model. Similarly, the fraction with strong competing peaks is **not a measured probability of localization failure**. Competing peaks are measured outside the connected half-power region. Broad beams can merge responses and appear to have fewer competitors; they cannot be judged by that statistic alone.

![Band comparison](frequency-comparison.svg)

| Geometry | 3–4 kHz diameter p95 | 9–10 kHz competitor p95 | Distant-response p95 beyond 10° / 20° / 30° | Merged half-power peak scenarios |
|---|---|---|---|---|
| Existing 180 mm ring | 35.9° | -0.19 dB | -0.19 / -0.26 / -0.26 dB | 0 / 2048 |
| Split irregular banks | 52.6° | -1.09 dB | -0.14 / -0.62 / -1.45 dB | 0 / 2048 |
| Side-wired nested layout | 51.9° | -0.89 dB | -0.09 / -0.44 / -0.96 dB | 0 / 2048 |
| Compact staggered banks | 65.2° | -0.96 dB | -0.07 / -0.29 / -0.75 dB | 0 / 2048 |

Distant-response values include the main-lobe skirt. They are discrimination measures, not sidelobe levels. Frequency bins have roughly equal populations; their individual results are in [comparison.json](results/comparison.json). Fixed horizon/zenith/end-band probes are reported separately from population probabilities.

| Geometry | Aperture / closest pair | Acoustic XYZ span | Endpoint observed worst competitor | ≥−1 dB descriptive 95% interval |
|---|---|---|---|---|
| Existing 180 mm ring | 180.0 / 71.7 mm | 180.0 × 180.0 × 20.0 mm | -0.25 dB | 39.34–43.60% |
| Split irregular banks | 154.1 / 32.8 mm | 118.5 × 107.1 × 28.5 mm | -1.61 dB | 0.37–1.08% |
| Side-wired nested layout | 128.0 / 26.0 mm | 126.6 × 105.6 × 20.5 mm | -0.54 dB | 3.28–5.00% |
| Compact staggered banks | 110.9 / 27.0 mm | 64.9 × 109.9 × 28.8 mm | -0.80 dB | 0.59–1.44% |

## Packaging and positioning

Every proposed arrangement uses eight of the already ordered D1 module PCBs and the E4 controller. Acoustic opening coordinates use the actual bottom-port opening at local (14.68, 23) mm, not the MEMS package center. Each saved pose includes the board yaw and controller position, with an optimized one-to-one controller-port assignment. Coordinates and plots use body-relative X/Y/Z; harness azimuth is mathematical `atan2(y,x)` from +X toward +Y. Register the fixture axes to ENU before using compass bearings: for X=east/Y=north, compass azimuth is `(90 - mathematical_azimuth) % 360`. [candidate-layouts.svg](candidate-layouts.svg) shows board and cable projections.

The screening target is a maximum **130 mm** route estimate against nominal 150 mm cables. The estimate includes 20 mm straight departure at each connector plus 20 mm extra bend/slack allowance, then the distance between departure endpoints. Final screens use 3 mm cable radii, 6 mm connector-departure envelopes, conservative board/component bodies, the expanded controller antenna exclusion, 1 mm body clearance and 1.5 mm upward acoustic-port clearance. Bodies, cables and boots must not block those port columns. This is more informative than acoustic-point distance or cable length alone.

- **Split irregular banks:** 120.57 mm maximum route estimate, leaving 29.43 mm against nominal cable length. Independent OpenCASCADE verification passed 524 checks; minimum module body gap 1.78 mm; 0 assigned cable crossings found. [Coordinates and mapping](results/split-irregular-banks-0047-coordinates.csv), [full pose/results](results/split-irregular-banks-0047.json), [solid checks](results/split-irregular-banks-0047-solids.json).
- **Side-wired nested layout:** 120.54 mm maximum route estimate, leaving 29.46 mm against nominal cable length. Independent OpenCASCADE verification passed 524 checks; minimum module body gap 1.28 mm; 0 assigned cable crossings found. [Coordinates and mapping](results/side-wired-nested-0028-coordinates.csv), [full pose/results](results/side-wired-nested-0028.json), [solid checks](results/side-wired-nested-0028-solids.json).
- **Compact staggered banks:** 119.35 mm maximum route estimate, leaving 30.65 mm against nominal cable length. Independent OpenCASCADE verification passed 524 checks; minimum module body gap 3.19 mm; 0 assigned cable crossings found. [Coordinates and mapping](results/staggered-interleaved-0257-coordinates.csv), [full pose/results](results/staggered-interleaved-0257.json), [solid checks](results/staggered-interleaved-0257-solids.json).

The existing ring passes a relaxed 150 mm route ceiling at 140.32 mm maximum estimated route, leaving only 9.68 mm nominal margin. It fails the preferred 130 mm screen. This is the same geometric/slack model with only the ceiling changed; [baseline cable report](results/fixture-v2-baseline-cables150.json).

The small body gaps leave little room for generic clamps or locator features. A new fixture must deliberately place those features where the boards and connectors permit them; precisely locating the **acoustic openings** remains essential. Coordinates are nominal targets, not measured microphone positions. Actual cable length convention, plug boots, bend radii, strain relief, printed mount clearances, assembly tolerances and post-assembly coordinate measurement remain to be verified. No fixture is ready to print from these point-only pose proposals.

![Candidate board and cable projections](candidate-layouts.svg)

## Search coverage and reproducibility

The initial six families used 400 seeded attempts each, with up to 20 common-scenario acoustic screens per family. Those initial mechanical screens used **2.5 mm cable and departure envelopes**, and deferred cable-to-port-column checks; their pass counts are exploration counts, not final qualification. Initial acoustic screens used 32 random scenarios plus endpoints, a 6° steering grid and four refined competing peaks. Independent validation screens used 96 scenarios, a 4° grid and eight refinements. The shortlist retained competing-peak/area-resolution Pareto choices plus a weighted family representative, rather than a single winner by lobe level.

Additional side-wired nested and taller families used the strict final 3/6 mm and acoustic-clearance screens from the outset. They explored 350 and 180 attempts, respectively. In total there were **2,930 random pose attempts, 152 candidate acoustic screens and 18 independent shortlist validation screens**, plus baseline screens. This is a useful constrained search, not an exhaustive geometric optimum. The radial inward-connector reduced-ring family had no initial cable/obstacle-feasible cases; this does not exclude every possible reduced ring or connector orientation. Taller mutations explored 0–47 mm microphone height and controller face Z −22 to −18 mm, but did not improve the selected resolution/lobe tradeoffs enough to justify another final candidate.

The final assessment seeds are independent of both selection phases. Population sample counts were doubled until pooled and every 1 kHz bin stabilized; final common-scenario comparisons use the largest accepted count across finalists. Steering checks repeat selected severe lobe, width, radius, merged-region and horizon/zenith cases with half the grid spacing and twice the refinement count. The full stop flags, individual frequency bins, descriptive Wilson intervals and measured refinement differences remain in each result. Random sampling and finite meshes do **not** certify a mathematical worst case or arbitrarily rare ambiguity. Report generation rejects acoustic results with stale coordinates and independent solid reports whose input fingerprints no longer match poses, cable routes, radius/clearance settings or hardware constraints.

```sh
python3 -m unittest discover -s analysis/narrowband-array -v
python3 -m unittest discover -s analysis/geometry-search -v
python3 analysis/geometry-search/extract_hardware.py
python3 analysis/geometry-search/search_geometries.py --attempts-per-family 400 --screen-per-family 20
python3 analysis/geometry-search/extend_search.py
python3 analysis/geometry-search/height_search.py
python3 analysis/geometry-search/finalize.py fixture-v2-baseline split-irregular-banks-0047 side-wired-nested-0028 staggered-interleaved-0257 --min-samples 1024 --max-samples 1024
# Run the next checks using Python with FreeCAD and Part available:
for name in split-irregular-banks-0047 side-wired-nested-0028 staggered-interleaved-0257; do
  python3 analysis/geometry-search/verify_solids.py \
    "analysis/geometry-search/results/$name.json" \
    "analysis/geometry-search/results/$name-cables.json" \
    --output "analysis/geometry-search/results/$name-solids.json"
done
python3 analysis/geometry-search/make_report.py
```

To assess a new point geometry quickly, use `screen_geometry` from [the harness](../narrowband-array/README.md); repeat final checks with independent seeds. To assess an existing-board pose, use `check_geometry` from `physical.py` with the default strict radii. `hardware_constraints.json` records the reviewed PCB hashes and assumptions; `extract_hardware.py` verifies those snapshots. The independent FreeCAD/OpenCASCADE verification is optional for using the acoustic harness and requires the existing local FreeCAD Python libraries.

The ideal model assumes equal gains, perfect channel calibration/synchronization, omnidirectional microphones, sound speed 343 m/s and far-field single-source plane waves. It excludes PCB/fixture scattering, reflections, noise, near-field sources and simultaneous callers. The tested field of view is the upper hemisphere; all shortlisted point sets have rank three, but this does not qualify full-sphere up/down separation. Narrowband frequencies are assessed individually, with no broadband averaging used to rescue a geometry.
