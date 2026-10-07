# Exploratory ideal bandwidth sweep

This precedes the finite-waveform study in [../call-localization](../call-localization/README.md).
It compares the 180 mm ring, 154 mm split-bank layout and 111 mm compact layout
using the same 128 random upper-hemisphere directions, plus separate boundary
probes. It integrates frequency-weighted beam power before searching for peaks.

At 7.5 kHz, a flat 5–10 kHz spectrum changes the ring's 95th-percentile strongest
competitor from −0.19 dB to −4.25 dB, while its equivalent main-beam diameter stays
about 19°. The split layout changes from −1.47 dB to −3.80 dB, with about a 27° beam.
Thus broadband information **can** reverse the ranking of ring versus split.
Only 500 Hz of flat bandwidth produces much less improvement. Two separated tones
and a dominant tone plus a weak broadband component also give less improvement
than uniform energy across the entire spectral span.

These are ideal beam-shape statistics, not bearing errors or failure rates.
Population convergence has **not** been established for this exploratory sweep.
Every geometry/profile combination passed the selected 3° versus 1.5° mesh checks.
Synthetic actual call envelopes, finite durations and noise are evaluated in the
follow-up study; their usable spectra are not flat uniform bands.

```sh
OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 python3 analysis/broadband-pilot/bandwidth_sweep.py
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s analysis/broadband-pilot -p 'test_*.py'
```

The exact uniform-band kernel is derived by integrating narrowband power. It
assumes whole-event energy with complete support. It does not claim that a
nonstationary call's instantaneous short-window output is determined solely by
its whole-event power spectrum. See Dmochowski, Benesty and Affès,
[On Spatial Aliasing in Microphone Arrays](https://www.wirelesslab.ca/File/pdf_files/journals/J030.pdf).
