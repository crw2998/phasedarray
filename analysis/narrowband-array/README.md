# Narrowband microphone-array assessment

This NumPy-only harness assesses arbitrary microphone coordinates over **3–10 kHz**, one narrowband frequency at a time. It compares competing directional peaks and resolution, rather than assuming that a small array with a broad beam is an improvement. It does not change the hardware or fixture.

Run from the repository root:

```sh
python3 -m unittest discover -s analysis/narrowband-array -v
python3 analysis/narrowband-array/narrowband.py \
  mechanical/prototype-fixture-v2/output/nominal-microphone-coordinates.csv \
  --samples 64 --seeds 1001 2002 --grid-deg 4 --compact \
  --output /tmp/array-smoke.json
python3 analysis/narrowband-array/narrowband.py \
  mechanical/prototype-fixture-v2/output/nominal-microphone-coordinates.csv \
  --samples 512 --seeds 1001 2002 --grid-deg 3 --until-stable \
  --max-samples 2048 --search-check-samples 24 --compact \
  --output /tmp/array-final.json
```

Input is JSON `{"positions_mm": [[x,y,z], ...]}` or a bare list of those positions. CSV accepts `x_mm,y_mm,z_mm` or the fixture's `port_x_mm,port_y_mm,port_z_mm`. Coordinates are acoustic ports, not PCB centers. Use the same axis convention for every candidate. Duplicate positions are accepted because they are useful for analytical checks, but the report flags their zero spacing. The Z-positive hemisphere is the searched field of view. Harness azimuth is measured from +X toward +Y, counterclockwise in an XY plot; elevation is above XY. This is a mathematical coordinate convention, not the project's compass bearing clockwise from true north. If coordinates have been surveyed into east–north–up, compass bearing is `(90 - harness_azimuth_deg) % 360`. The fixture's board-relative XY axes must first be registered to that surveyed frame.

## Model and sampling

For a source unit vector **u**, steering vector **v**, microphone positions **r**, frequency **f** and sound speed **c**, normalized power is:

`P(v|u,f) = |mean_n exp(i 2π f r_n · (v-u) / c)|²`

Positions are converted from millimetres to metres and centered for numerical stability. Equal weights and ideal, perfectly synchronized, calibrated omnidirectional microphones are assumed. Power at the true source is exactly one. Decibels use `10 log10(P)`. Default sound speed is 343 m/s; `--speed` can examine sensitivity to temperature.

Random source directions are **uniform in azimuth and in sin(elevation)**, giving uniform solid angle on the upper hemisphere. Each seed uses one random frequency in every equal-width band stratum, randomly assigned to the directions. Fixed horizon, low/high-elevation and zenith probes at **3 and 10 kHz** are added; those probes have separate summaries and never enter population probabilities or confidence intervals. Frequency summaries cover seven 1 kHz bins. Elevation summaries cover six 15° bins; their populations differ because the sampled distribution is uniform in area, not elevation angle.

## Steering search and metrics

The steering mesh is regular in azimuth/elevation (periodic azimuth), with a default maximum angular step of 3°. Eight-neighbor comparisons locate candidate maxima. The strongest candidates outside the source's connected half-power region are refined by bounded tangent-direction pattern search to about 0.0125°. Horizon candidates remain within the searched hemisphere. `--refine-top` controls the number of distinct competing maxima refined, default 16. Increasing it and reducing grid spacing is a separate accuracy check from increasing random source samples.

The main-lobe region is the **four-neighbor connected mesh region containing the true source and having P ≥ 0.5**. Its area uses exact solid-angle row-cell weights. The mesh cells cover 2π steradians in total, including the partial cells at the horizon and pole. If the closest mesh vertex is below half power, the source main lobe is flagged **unresolved**; a zero area in that case is a search failure, not good resolution.

Reports provide:

- Strongest competing refined local maximum outside that connected region, its level, angular separation and direction. A missing maximum means none was found by this search, not a certified absence. Summary percentiles encode missing maxima as -150 dB and report their count explicitly.
- Connected half-power area, fraction of the hemisphere, maximum angular radius and equivalent spherical-cap diameter. Equivalent diameter is an area measure, **not** an azimuth/elevation beamwidth; inspect angular radius and the spatial response if shape matters. At the horizon the region is truncated by the field of view.
- Disconnected half-power area, and grid-local peaks merged into the source's half-power component. A very broad or merged main region can be ambiguous despite the absence of an external competitor.
- Maximum response beyond **10°, 20° and 30°** from the true direction. These include the main-lobe skirt and constrained-grid extrema. They prevent a broad beam being mistaken for good angular discrimination, but must not be the only optimization target. The constrained extrema are mesh estimates; only genuine local maxima are refined.
- Median, 95th percentile, observed worst, probabilities of competitors above **-1/-3/-6 dB**, descriptive 95% Wilson intervals, worst source/frequency examples, frequency/elevation summaries.

Prefer a **tradeoff comparison** of competing-peak statistics, width, distant response and mechanical feasibility. A single weighted score can hide useful resolution or aliasing differences. No universal dB threshold guarantees successful detection in a real scene.

## Convergence and stopping

There are two independent checks:

1. **Population sampling:** each independent seed has prefix summaries at 32, 64, 128, ... samples. Prefixes are random subsets of the final full-band stratified sample, not newly stratified draws. Report changes over the last doubling, disagreement between seeds, and uncertainty intervals. The default descriptive stability requirements are ≤0.3 dB change/range in competing-peak p95, ≤0.05 change/range in exceedance probabilities, ≤0.04 Wilson half-width, and ≤5° change/range in main-lobe equivalent-diameter p95.
2. **Within-band population sampling:** all seven 1 kHz bins have separate seed/prefix diagnostics and explicit counts. Each requires at least 32 samples per seed, competing-peak p95 change/seed range ≤0.6 dB, exceedance-rate change/seed range ≤0.15, Wilson half-width ≤0.08, and equivalent-diameter p95 change/seed range ≤10°. These intentionally looser bin criteria distinguish useful whole-band screening evidence from the tighter pooled estimates. `frequency_band_stability.stable` is separate from pooled stability; a pooled pass does not imply a band pass.
3. **Steering search:** selected population-worst, uniformly distributed scenario indices, worst equivalent-width/radius scenarios and up to three merged-region scenarios are repeated with **half the mesh step and twice the refinement count**, plus horizon/zenith probes at both band endpoints. Checked peak levels must agree within 0.15 dB and main-lobe areas within 0.03 sr, with no unresolved source lobes. Maximum angular radii must agree within max(3°, twice the coarse mesh step); this is explicitly a discretized boundary check. These checks sample steering-search accuracy; they do not exhaustively certify every scenario.

`--until-stable` doubles the sample count until pooled, within-band and search checks all pass or the explicit sample ceiling is reached. If steering search fails, it stops with instructions to use a finer grid rather than spending more Monte Carlo samples on the same insufficient mesh. The report records the exact stopping reason and all intermediate summaries. **Read these flags; completion of a run is not proof of convergence.** Stability of 1 kHz bins is not a guarantee for every frequency inside a bin.

These checks concern the reported population metrics. The **largest observed sidelobe is not a mathematical worst-case bound** and cannot be certified by random sampling. Rare pathological directions can remain unsampled. Uniform-area sampling also gives the exact horizon zero population measure, which is why boundary probes are mandatory. Wilson intervals are descriptive binomial approximations because frequency stratification is not iid sampling. Independent seeds and explicit stability checks provide additional evidence, not a guarantee.

## Fast screening API

```python
import sys
sys.path.insert(0, 'analysis/narrowband-array')
from narrowband import sample_scenarios, screen_geometry, assess_until_stable

scenarios = sample_scenarios(samples=48, seed=2345)
screen = screen_geometry(candidate_positions_mm, scenarios=scenarios,
                         grid_deg=5, refine_top=4)
# Use EXACT SAME scenarios for every candidate; these are screening results only.
final = assess_until_stable(candidate_positions_mm, min_samples=512,
                           max_samples=2048, seeds=(1001, 2002), grid_deg=3,
                           search_check_samples=24, include_scenarios=False)
```

`HemisphereSearch` is reusable for a geometry and directly assesses specified directions/frequencies. `power_response` computes arbitrary steering vectors for diagnostic plots and independent checks. Geometry optimization should use separate random seeds for screening and final assessment, and account for boards, connector bodies, cable exits, bend radius and strain relief separately: this harness knows only acoustic coordinates.

## Resource use and limits

The 3° mesh has 3,720 steering vertices; the 1.5° check has 14,640. Arrays scale with mesh size × microphone count; eight microphones require only a few megabytes. Evaluation is sequential in source scenarios, so it does not allocate a source × steering × microphone cube. On this VM, an initial 256-per-seed baseline run including 16 finer-mesh checks took about **25 seconds**; runtime depends on geometry and peak count. A 48-scenario coarse screen is typically a few seconds. Avoid many competing worker processes on the 4 GB VM.

No microphone directivity, mounting scattering, reflections, noise, finite-distance wavefronts, inter-channel timing/gain errors or multiple simultaneous callers are included. Full-sphere direction finding is **not** assessed; planar microphone layouts have exact up/down ambiguity even when this hemisphere report looks good. A geometry acceptable here still needs simulation/calibration of the real fixture and measured hardware.

The test suite checks analytical ULA aliases, exact-source response, translation/permutation/rotation invariance, duplicated channels, planar mirror ambiguity, area-uniform sampling/frequency strata, solid-angle accounting, broad compact arrays, off-grid/horizon/zenith refinement, the existing ring's known strong alias and deliberately undersampled main lobes.

## Existing fixture baseline

`examples/fixture-v2-baseline.json` captures the eight nominal acoustic-port positions. `results/baseline-converged.json` is a reproducible assessment using 512 random scenarios per seed (1001 and 2002), plus 20 separate endpoint probes, a 3° steering grid and 16 candidate refinements. The final run took 57 seconds and stopped because pooled, all seven frequency-bin and checked steering-search criteria passed. Search checks include the broadest source regions in addition to strong competitors and boundary probes.

The baseline's median/p95/observed-worst competing peaks were **-1.115 / -0.273 / -0.186 dB**. Competitors exceeded -1 dB in **42.0%** of the random scenarios (descriptive interval 39.0–45.0%), -3 dB in **94.8%**, and -6 dB in **99.4%**. Its main-lobe equivalent-diameter p95 was **30.9°**. The strongest observed random competitor was 131.6° from the true source near 7.95 kHz. No random source lobe was unresolved. These results make the ring a useful poor baseline for geometry comparisons; they are not a bound on every possible source direction or frequency.

`results/independent-dense-search-check.json` records a separate 30-scenario check on two seeded asymmetric geometries (compact and sparse), including zenith, near-zenith, horizon and merged-region cases. An independently implemented 1° mesh maximum detector seeded the same local-refinement routine. No competitor was missed, and the largest deficit against dense-seeded refined peaks was **0.000006 dB**. This check exposed and fixed a pole-neighbor bug: zenith is one vertex adjacent to the entire neighboring elevation ring, not independent copies at each azimuth. The added pole regression is included in the 13-test suite. This is independent seed detection, not an independent implementation of the phase-response or local optimizer.

Reproduce that check from the repository root (about three seconds):

```sh
python3 analysis/narrowband-array/verify_dense_search.py \
  --output /tmp/independent-dense-search-check.json
```

The script records its geometry/scenario seeds and search settings, generates the same 30 cases, compares refined levels within 0.15 dB, and exits nonzero for a missing/extra competitor or excess disagreement. Omit `--output` to regenerate the checked-in report. Elapsed runtime is the only intentionally variable field.
