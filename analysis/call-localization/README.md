# One-bird call localization study

This extends the [narrowband geometry study](../geometry-search/README.md) with
finite calls, microphone noise, and actual direction estimates. It preserves
the previous layouts and fixture files. Three existing geometries are compared:
the 180 mm ring, 154 mm irregular split banks, and 111 mm compact layout.

The question is whether the narrower beam of the larger array is worth its
stronger competing lobes once useful frequencies throughout a real call are
combined. The simulation's answer is conditional on signal strength: the ring
is more precise for recoverable calls, while the split layout is more robust
near the weak-signal limit. This synthetic mixture does not establish the
distribution of outdoor signal strengths or justify freezing a fixture design.

The final run uses **2,560 distinct random calls** from two independent seeds and
30,720 direction estimates. The four cleaner SNR levels have 1,280 calls each;
the two weakest levels have 2,560 each. Every level has the exact equal mixture.

| Layout | p95 error at −10 dB | p95 error at 0 dB | Errors ≥20° at −15 dB |
|---|---:|---:|---:|
| 180 mm ring | 2.23° | 0.42° | 4.92% |
| 154 mm split banks | 3.04° | 0.52° | 0.98% |
| 111 mm compact | 3.87° | 0.70° | 1.05% |

At −15 dB, the ring's single-upsweep large-error rate is 12.1% versus 1.6% for
split banks. Its sibilant rate is 7.8% versus 2.1%. Both layouts have very few
thrush outliers at that level. At −20 dB, all layouts have large-error rates over
30%; this estimator is not reliably localizing that population.

All 108 rate stability checks pass. **105 of 108 combined rate/p95 groups pass**;
the ring's −20 dB thrush-upsweep p95, −15 dB mixture p95, and −15 dB sibilant p95
remain unsettled. Global strict population convergence is therefore **false**.
For example, the ring mixture's −15 dB p95 estimate is about 15°, but its
bootstrap interval is broad because the large-error rate is close to 5%.
The head-to-head rate comparison is better resolved: the ring has about four
percentage points more large errors than split banks at that level.

All 60 initial numerical checks and 24 additional challenging-case checks pass.
The latter use a 1° mesh and change the selected bearing by at most 0.039°.

## Calls specified by the user

Each type accounts for exactly 20% of the trials. Double upsweeps are one bird
with two simultaneous voices arriving from the **same direction**. There are no
multiple-bird trials.

| Call | Duration, uniform | Frequency trajectory |
|---|---|---|
| Double upsweep | 50–300 ms | Two independent starts; each rises 750–1,250 Hz, stays within 5.5–8 kHz |
| Single upsweep | 50–300 ms | Rise 750–1,250 Hz; random start keeping it within 5.5–8 kHz |
| Sibilant | 50–300 ms | Sinusoidal frequency modulation; excursion 562.5–937.5 Hz about a random center within 5–10 kHz |
| Thrush upsweep | 250–700 ms | Rise 1,125–1,500 Hz; random start keeping it within 2.5–4 kHz |
| Thrush steady | 250–700 ms | One tone at a random 3–4 kHz frequency |

The first two nominal 1 kHz rises vary ±25%. Thrush rises vary up to 25% shorter
than the full nominal rise, to preserve the requested 2.5–4 kHz limits. Sibilant
excursions vary ±25% around 750 Hz; their modulation rate is uniformly 30–150 Hz.
That rate, equal energy between the two voices, independent double-voice starts,
sinusoidal quivering and a sin-squared amplitude envelope are **model choices**,
not measured call statistics. Voice bands may overlap; relative phases are
random. All calls are normalized to the same active-call RMS for comparison.

The envelope is relevant: the complete-event spectrum of an upsweep is weighted
toward its center, so its full frequency excursion overstates its useful energy
bandwidth. Inspect [call-examples.svg](call-examples.svg) and
[call-examples.json](call-examples.json) to check the call model.

## Propagation, noise and estimator

* 48 kHz PCM, static far-field plane wave, eight microphones, 343 m/s sound speed.
* Source directions are uniform in solid angle over the upper hemisphere:
  uniform azimuth and uniform sine of elevation. The estimator also searches
  that hemisphere, as appropriate for overhead flight calls.
* The same call, direction and eight noise realizations are used for all arrays.
  The same noise is rescaled across SNR levels for paired comparisons.
* Per-microphone SNR means **active-call signal RMS divided by analysis-band
  noise RMS**, converted to dB. It is not a post-beamforming or detector SNR.
  Long calls provide more accumulated evidence at the same per-mic SNR.
* Independent Gaussian noise is filtered to 2–10.5 kHz and normalized separately
  per channel. There is no coherent background source, echo or wind in this model.
* Exact fractional delays are applied in the Fourier domain, with four ms of
  zero guard on both sides to prevent delay wraparound. The source spectrum is
  filtered to the same analysis band. No microphone response or air attenuation
  is applied.
* Conventional broadband energy SRP combines the complete event before selecting
  the direction. It has a fixed 2–10.5 kHz band; it receives no source direction,
  frequency tracks, clean waveform template, occupied-bin mask or ideal beam
  membership. It does not yet implement noise-aware frequency selection or
  regularized PHAT from the processing plan.
* A 3° hemisphere mesh seeds the 12 strongest local maxima. All are refined on
  the sphere to a 0.0125° step. That search precision is a numerical setting,
  **not a hardware accuracy claim**.

The FFT steering convention is `X_i(f) = S(f) exp(+j 2π f u·r_i/c)` and steering
uses the negative phase. The objective, omitting a direction-independent diagonal
energy term, is `sum_i<j Re[sum_f X_i(f) conj(X_j(f)) exp(-j 2π f v·(r_i-r_j)/c)]`.
Cross spectra are deposited linearly onto a 4,096-point frequency grid, then
transformed to an 8× oversampled correlation grid. Cubic interpolation evaluates
the predicted pair delays. This is whole-event spectral integration, **not**
averaging short-window direction estimates or assuming the call has a flat
spectrum. Numerical checks compare it against uncompressed direct steering.

## Outputs and verification

* [comparison.svg](comparison.svg): mixture angular error and large-error rates.
* [summary.csv](summary.csv): mixture and each type at every SNR.
* [results.json](results.json): every waveform's parameters, source and estimated
  direction, paired comparisons, settings, code/input fingerprints and convergence
  checks. Call IDs identify independent seed, sample index and type.
* [search-audit.json](search-audit.json): reconstructed challenging cases checked
  with a 1° mesh, 32 refinement seeds, twice the frequency resolution and twice
  the correlation oversampling.
* [ideal-patterns.json](ideal-patterns.json): 640 matched noiseless calls, connected
  half-power main-beam diameter and strongest refined competitor. Exploratory
  beam-shape results; their population convergence is not claimed.
* [mismatch-results.json](mismatch-results.json): separate 200-call, 0 dB SNR
  sensitivity demonstration. Hypothetical position errors have sigma 0.25 mm per
  axis, gains sigma 0.5 dB, constant channel offsets sigma 1 us, and true sound
  speed uniform 341–345 m/s. These are not measured hardware tolerances.

Errors ≥20° are called **large angular errors**, not automatically false-lobe
selections: a weak broad main lobe can also yield large errors. Beam diameter is
not angular error. Likewise, a competitor within 1 dB is not a failure probability.

Wilson intervals accompany error-threshold rates. A paired call-ID bootstrap
compares arrays; whole calls, not individual frequency bins, are resampled.
Resampling is stratified by call type to preserve the specified equal mixture.
Bootstrap intervals also accompany p95 errors. A zero-event paired bootstrap can
be degenerate; the individual nonzero Wilson upper bounds still apply and zero
observed failures must not be treated as a zero population failure rate.
Convergence checks compare independent seeds and half versus full populations,
and require bounded Wilson uncertainty. The `convergence` object lists every
pass/fail and tolerance. A global pass must not be inferred from a stable pooled
rate if an individual type's tail remains unstable. The SNR level where the rate
of large errors is close to 5% can make the 95th percentile particularly unstable:
it can jump between the small-error cluster and distant-error cluster.

Only the weak SNR levels are extended when their tails need more samples; each
level retains exactly the 20% type mixture and common calls across geometries.
`samples_per_type_per_seed_by_snr` records the separate populations. The overall
rate convergence flag and strict combined rate/p95 flag are reported separately.

The calibration demonstration raises combined-error p95 to about 1.2° for both
the ring and split arrays, versus much smaller ideal calibrated errors. It
illustrates why measurement of acoustic inlet positions, channel delay, gain and
ambient sound speed matters. It does not establish an achievable error floor.

## Practical interpretation

Combining frequencies across a call helps: a true direction aligns throughout
the event, whereas false peaks usually move with frequency. However, these
synthetic rises are only about 1 kHz and the sibilant excursion about 750 Hz.
They do not behave like uniform energy across all of 5–10 kHz. In the matched
noiseless mixture, approximately 6% of ring cases have a competitor within 1 dB;
the split and compact arrays have none in that sample. Among ring single
upsweeps the fraction is about 20%. This explains why broadband improvement
does not erase the weak-signal geometry tradeoff.

The study supports retaining the split layout as a conservative prototype
default until field SNR and usable spectra are measured. A larger aperture is
attractive if real data show that calls of interest are usually localized with
adequate signal strength, and the application values its smaller errors over
the split layout's reduced weak-signal outliers. The compact layout sacrifices
more precision; weaker ideal competing peaks alone do not make it best.
These layouts differ in both aperture and spatial arrangement. This is not a
proof that larger arrays must have stronger competing peaks; an optimized larger
irregular layout could change the result.

The ring's screened maximum cable path is about 140 mm versus 121 mm for the
split layout. With nominal 150 mm cables, the ring has only about 10 mm remaining
margin in the existing mechanical model. Neither the acoustics simulation nor
the earlier collision checks qualify actual cable bend radii, strain relief or
connector-to-connector length. Fit must be confirmed before adopting that fixture.

These are synthetic, single-source comparisons. Outdoor noise, reflections,
frequency-dependent attenuation, call amplitude imbalance, event-boundary errors,
microphone directivity, fixture scattering, calibration errors and bird motion
may alter the ranking. A 700 ms thrush call is not necessarily stationary for
localization. Use short-window tracking or accumulation that allows source motion
where required; do not claim the whole-event static-source result for one 10–25 ms
window. Estimated frequency selection may also improve the baseline estimator.

## Reproduction

Only NumPy is required. Run from the repository root:

```sh
export OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s analysis/call-localization -p 'test_*.py'
python3 analysis/call-localization/simulate.py --samples-per-type-seed 64
python3 analysis/call-localization/simulate.py --samples-per-type-seed 128 --resume
python3 analysis/call-localization/simulate.py --samples-per-type-seed 256 --resume --only-snrs -20 -15
python3 analysis/call-localization/audit_search.py
python3 analysis/call-localization/analyze.py
python3 analysis/call-localization/call_examples.py
python3 analysis/call-localization/ideal_patterns.py
python3 analysis/call-localization/mismatch.py
```

Resume requires matching geometry coordinates, seed list, SNR levels and call
model ID. Changing waveform definitions or other model assumptions requires a
fresh output, rather than mixing incompatible populations. The exploratory
[ideal bandwidth sweep](../broadband-pilot/README.md) provides a separate check
that sufficiently wide, well-weighted broadband energy *can* reverse the
ring-versus-split competitor ranking.

For the spectrum dependence of broadband array patterns and the distinction
between stationary spectra and short-window nonstationary behavior, see
Dmochowski, Benesty and Affès,
[On Spatial Aliasing in Microphone Arrays](https://www.wirelesslab.ca/File/pdf_files/journals/J030.pdf).
