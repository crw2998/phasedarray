# Turbulence, aircraft source size and useful microphone separation

**Evidence reassessment · 18 September 2026.** Atmospheric turbulence is a physically founded concern, but the earlier expanded review gave an aircraft-derived processing radius too much weight. No quantitative one-metre limit is established for this bird-call array. The priority remains azimuth and elevation accuracy. The current [hardware proposal](#review=02-array-hardware-and-calibration-plan.md) specifies manufactured PCB options and incorporates this propagation reassessment.

## What the aircraft result establishes

Sijtsma and Stoker inferred coherence loss by changing the processed aperture and examining aircraft images. They explicitly describe the inference as indirect and explain that a controlled single-source measurement above the array was not performed (§3.1). Their approximately 4000/f processing-radius rule belongs to that experiment. It cannot be converted into a bird-call coherence radius at 300 m. [[sijtsma-2004-flyover-array]]

Source size is a genuine confound. Several spatially separated, partly independent sound generators do not produce the same signal at every microphone after one time shift, even in still air. The aircraft paper itself identifies finite source size as the likely cause of an approximately 4 dB shortfall in summed image peak levels (§4.2). A bird's vocal source is a much better compact-source approximation than a whole aircraft; that is a physical inference, not a measured turbulence comparison. [[sijtsma-2004-flyover-array]]

Aircraft-associated flow could additionally modify propagation near the source. The cited experiment does not quantify how much of the observed effect came from the wake or exhaust flow versus the ambient atmosphere. Attributing most of the effect to aircraft-generated turbulence would therefore also exceed the evidence.

## Evidence without aircraft

Controlled measurements used a ground loudspeaker and microphones on a 135 m meteorological tower, with vertical and slanted paths. They found atmospheric fluctuations without an aircraft; the examined theory overpredicted phase variance. [[kamrath-2021-vertical-phase]] The companion study nevertheless found good predictions of spatial coherence. [[ostashev-2021-vertical-coherence]] A later model including ground blocking improved the vertical phase-variance comparison. [[ostashev-2023-ground-blocking]] These quantities differ: reduced single-receiver phase variance does not establish negligible phase differences between microphones.

The experiment used upward propagation and narrowband signals. It is strong evidence for the mechanism, but does not directly supply performance figures for downward-propagating short bird calls at migration altitude. The directly relevant NFC study successfully used filtered-waveform cross-correlation with 20 m baselines and playback validation up to about 90 m. This supports testing substantial separation, while leaving performance at greater height open. [[stepanian-2016-nfc-3d]]

## Consequences for direction estimation

The relevant physical quantity is the difference in propagation delay between paths to different microphones. A delay shared by all channels does not change the bearing. Differential delays can distort or tilt the received wavefront and bias the apparent direction. Temperature and wind fluctuations can cause this even for a quiet compact source; source loudness is not required.

For a short call, a path perturbation may remain nearly constant over the event. A usable correlation peak can then survive despite reduced coherence over a longer observation, while its delay is biased. Rapid fluctuations and fading can also degrade the peak. Consequently, both waveform cross-correlation and coherent beamforming need validation; neither a long-duration coherence statistic nor a scalar fitted sound speed fully diagnoses bearing accuracy.

Longer baselines increase sensitivity to direction in the ideal timing model. Retain them as candidates and measure their net benefit, including correlated atmospheric errors. Do not reject distant microphones solely from aircraft results, or reserve them exclusively for range.

## Validation change

Use a compact elevated playback source with independent position truth. Prefer quiet suspension for the first propagation experiment; a drone introduces rotor sound and local flow. Replay short calls and diagnostic signals across the intended band. Compare frequency bands, microphone separations, source height, elevation and daytime/nighttime conditions using:

- Delay bias, variance and the frequency of incorrect correlation peaks over call-length windows.
- Spatial and temporal coherence, with averaging duration stated.
- Independent azimuth/elevation error and uncertainty coverage as microphones are added.

Select baseline and frequency weights from angular performance. Coherence loss belongs in the error budget alongside SNR, geometry, calibration and mean atmospheric structure; its dominance is not established. No layout or assembly is specified by this revision.

**Reading status.** Aircraft and NFC findings were checked in the local full texts. The new propagation papers were checked through primary abstracts and selected author-manuscript passages; the 2023 paper was abstract-only. Their numerical plots have not been used to set a design threshold.
