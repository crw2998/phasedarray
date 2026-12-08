# A2 power and acoustic operating window

The selected circuit has a plausible fresh-cell, limited-output operating window. It does not establish cell life or guarantee the required 1 m speech performance in the printed case. The most consequential unknowns are active BLE/CPU current, efficiency at this small audio load, and the speaker's response in a small sealed cavity. These are measured acceptance gates.

## Audio power and loudness

The [PUI AS01508MR-6-R](https://puiaudio.com/file/specs-AS01508MR-6-R.pdf) is an 8 Ω ±15%, 15 mm dynamic speaker. Its specified sensitivity is 88 ±3 dB at 100 mW and 10 cm, averaged over 0.8, 1.0, 1.2 and 1.5 kHz. **The manufacturer's measurement drawing identifies a recommended IEC268-5 baffle, 1650 × 1350 mm, with the rear open.** Our sealed printed enclosure, approximately 1.16 cm³ conservative rear air volume, is a materially different condition. The typical frequency-response curve is evidence of useful broadband output, not a guaranteed flat 3–10 kHz response or a compact-enclosure SPL guarantee.

Use 250 mVrms and 750 mV peak reconstructed baseband as the initial output envelope. For a resistive load, `Pavg = Vrms²/R`, `Ppeak = Vpeak²/R` and `Ipeak = Vpeak/R`:

| Load model | Average power | Instantaneous peak power | Voice-coil peak current |
|---|---:|---:|---:|
| Nominal 8 Ω | 7.81 mW | 70.31 mW | 93.75 mA |
| Minimum specified nominal impedance, 6.8 Ω | 9.19 mW | 82.72 mW | 110.29 mA |
| Provisional incoming DCR floor, 6 Ω | 10.42 mW | 93.75 mW | 125.00 mA |

The speaker sheet does not provide a guaranteed DC resistance floor. Measure DCR on incoming speakers and use **6 Ω or the actual lower accepted value**, with corresponding recalculated current and power limits. Nominal impedance alone does not bound current at every frequency. The MAX98360 is the power driver; the previous A1 opamp cannot drive this load.

Extrapolating the manufacturer's sensitivity using `SPL1m = 88 + 10 log10(P/0.1 W) − 20 log10(1/0.1)` gives **56.93 dB at 1 m** for 7.81 mW into nominal 8 Ω, under the same acoustic conditions. Subtracting 3 dB sensitivity tolerance and an assumed 3 dB compact-case allowance gives **50.93 dB**. The 3 dB case allowance is an engineering assumption, **not a manufacturer-backed worst-case bound**. It may be inadequate, particularly in the lower speech band. Speech spectra and crest factor differ from the manufacturer's sensitivity test. Clear speech at 1 m must therefore be demonstrated with the final grille, gasket, rear cavity and intended speech content before claiming the requirement is met.

The typical response has a dip around 6–7 kHz and stronger output in other parts of the band. Characterize the assembled source with swept tones; apply EQ within the final amplitude/energy limit. Do not boost a dip past available headroom. Matched-filter calibration may tolerate an uneven but known source spectrum; a deep null or severe distortion still requires a changed speaker/cavity or signal strategy.

## Amplifier gain and waveform limits

The [MAX98360A](https://www.analog.com/media/en/technical-documentation/data-sheets/MAX98360A-MAX98360D.pdf) runs from the regulated 3.2 V rail. A 100 kΩ resistor to GND selects −3 dB nominal gain. The conservative digital-scale calculation uses −2.4 dB upper gain, +0.3 dB passband allowance and 2.3 dBV upper full-scale reference:

`VFS,peak = sqrt(2) × 10^((2.3 − 2.4 + 0.3)/20) ≈ 1.447 V`.

That gives provisional normalized limits of 0.750/1.447 ≈ **0.518 peak** and 0.250/1.447 ≈ **0.173 RMS**. Verify these against the exact amplifier revision and measured output before setting production firmware values. Begin bring-up below these values. All resampling, codec decoding, mixing and EQ precede the enforced limiter. A 20 ms rolling RMS window and 100 ms energy audit are proposed; attack/release behavior must preserve the power envelope without audible fault bursts.

These values describe the reconstructed audio waveform. The bridge output is PWM; instantaneous terminal voltage is approximately the supply switching swing and is not constrained to 750 mV. Measure baseband differentially with appropriate filtering. Neither terminal is GND.

## Continuous power model

The [scenario CSV](power-spl-scenarios.csv) deliberately varies active MCU/radio current across **3, 5 and 8 mA**. None is a measured or guaranteed current for the final firmware. Each row includes amplifier idle allocation 2.4 mA, reservoir leakage allowance 0.624 mA, other-load allowance 0.05 mA, rail voltage 3.2 V, 250 mVrms into the provisional 6 Ω floor, 85% incremental amplifier efficiency and 85% converter efficiency. Both efficiency figures are assumptions at this load. The capacitor leakage is a conservative data-sheet allowance, not measured typical leakage.

`Prail = 3.2 V × (IMCU + 2.4 mA + 0.624 mA + 0.05 mA) + Paudio/0.85`

`Pcell = Prail/0.85`.

| MCU/radio allocation | Rail power | Cell power | Cell V/I at 3.0 V open circuit, 30 Ω model |
|---|---:|---:|---:|
| 3 mA | 31.69 mW | 37.28 mW | 2.564 V / 14.54 mA |
| 5 mA | 38.09 mW | 44.81 mW | 2.452 V / 18.28 mA |
| 8 mA | 47.69 mW | 56.11 mW | 2.253 V / 24.91 mA |

The 8 mA case is already near the provisional 2.25 V loaded-cell gate and nominal 25 mA converter input setting, with essentially no useful margin. At 3.0 V/50 Ω, even the 3 mA case falls to about 2.121 V; the 5 mA case mathematically demands 28.07 mA and is outside the converter setting. All 2.8 V/80 Ω rows have no stable constant-power equilibrium in this simple model. These examples explain why an unloaded-voltage check or a capacity calculation alone cannot qualify the cell.

The cell model is `Vloaded = (Voc + sqrt(Voc² − 4 Rcell Pcell))/2`, using the high-voltage root. It is a first-order Thevenin model; real coin-cell resistance varies with temperature, state of charge, pulse duration and recovery. Rows with a real solution still require input-current, transient and voltage margin. The nominal converter current setting has no specified min/max tolerance in the data-sheet electrical table, so 25 mA is not a precision cell-protection threshold.

## Selected cell and stored energy

Use the [Murata CR2032R high-drain cell](https://www.murata.com/-/media/webrenewal/products/batteries/micro/cr/high-drain/ds-cr2032r-004-je_202307.ashx?la=en). Its manufacturer pulse rating includes 50 mA for 3 s at 50% discharge and 23°C to a 2.0 V cutoff. That is a specified test condition, not permission to draw 50 mA indefinitely. Murata recommends continuous current no more than 3 mA for high available capacity. Our live-streaming load exceeds that recommendation; available capacity and runtime must be measured. Ordinary low-drain CR2032 ratings do not establish this design window.

The TPS63900 is configured for 3.2 V with a nominal 25 mA input limit. **SEL is tied HIGH to VIN**. CFG1=30.1 kΩ and CFG2=1.87 kΩ select VO2=3.2 V/current setting; CFG3=13.3 kΩ makes the unused SEL-low VO1 fallback 3.0 V. CFG3=24.9 kΩ would select 4.0 V whenever SEL is low; do not fit that value. The fitted 13.3 kΩ makes SEL-low select a safe 3.0 V, while this operating model requires SEL tied high for 3.2 V.

Three 100 µF input MLCCs plus the local 10 µF capacitor target approximately **100 µF effective input capacitance** after tolerance/DC-bias derating. Three 330 µF ±20% output polymer capacitors give 792 µF at tolerance minimum, before the local ceramics; use **0.8 mF** as the provisional output-buffer model. Verify the selected MLCC bias curves and actual capacitance before treating that input value as a guaranteed minimum. The [TPS63900](https://www.ti.com/lit/ds/symlink/tps63900.pdf) explicitly supports large input/output capacitance and shows a 1000 µF startup example. Bulk buffering does not replace local VIN/VOUT ceramics and short LX/inductor loops.

As a simple transient check, an *additional* 35 mA drawn from 0.8 mF for 10 ms gives `ΔV = I Δt/C = 0.438 V`. Starting at 3.2 V leaves about 2.76 V. This illustrates a limited peak window; it does not prove every BLE/audio coincidence fits. Lower starting voltage, capacitor tolerance, prolonged peaks, converter recovery, actual radio peaks and ESR consume margin. A 20 ms burst at that deficit would exceed the available headroom. Measure the real deficit waveform and recovery under the enforced RMS limit.

Three 6TPE330MIL reservoirs have specified maximum leakage of approximately **0.624 mA total**. Switch S1 OFF between sessions. Do not claim months of standby from low radio sleep current while this reservoir remains energized.

## Safe operating gate

The [TPS3839L30](https://www.ti.com/lit/ds/symlink/tps3839.pdf) supervises the regulated rail at 2.63 V nominal, full-temperature threshold approximately 2.564–2.669 V. Its lower threshold is only about 64 mV above the amplifier's 2.5 V minimum; its typical 20 µs falling response is not a guaranteed bound for an arbitrary rapid collapse. The reservoir and measured droop rate must make this hardware gate effective. U5 independently ANDs POWER_OK with the MCU's AUDIO_EN request. Firmware must clear and latch the request on faults until an explicit restart.

Perform a representative loaded-cell qualification and monitor both raw-cell ADC and POWER_OK continuously. Begin with a provisional raw-cell floor near 2.25 V plus measured margin; account for ADC/divider error. Stop rather than extending playback into an unqualified battery region. If measured active current, speaker/case losses or cold-cell behavior close the one-cell window, the next hardware option is a separately engineered two-cell supply. This revision does not include or permit improvised series/parallel primary-cell wiring.

Acceptance requires measured live BLE throughput and power, safe startup/shutdown and fault behavior, intelligible 1 m speech, and useful 3–10 kHz spectra with the actual case. No fixed runtime is claimed.
