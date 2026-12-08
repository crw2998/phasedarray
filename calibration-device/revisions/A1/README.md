# A1 wireless acoustic calibration source

**Design candidate, not a manufacturing release.** The hardware has a 12-bit analog waveform path and a BLE radio. Firmware and the host audio sender are specified, not implemented. The 12 mm piezo sounder is a low-current calibration-source candidate; audible, intelligible speech at 1 m and usable response throughout 2.5–10 kHz remain prototype acceptance tests.

The current design uses one replaceable CR2032, a Raytac MDBT42Q-512KV2/nRF52832 module, DAC7311, shutdown-capable TLV9002S differential driver, and Murata PKLCS1212E4001-R1. It implements a **custom BLE peripheral**. It does not provide Wi-Fi, Bluetooth Classic/A2DP, or ordinary operating-system Bluetooth-speaker pairing. A small desktop/mobile application must send audio through its custom GATT service.

## Files and physical layout

- `hardware/cal-source-a1.kicad_sch`: root schematic, with power, radio and audio hierarchy.
- `hardware/cal-source-a1.kicad_pcb`: compact placed/routed board candidate.
- `exports/`: plotted schematics and board previews.
- `generator/`: reproducible schematic authoring, placement plan and analytical checks.
- `review/`: build logs, electrical/geometric checks and source calculations.
- `docs/firmware-interface.md`: audio framing, BLE buffering and startup contract.
- `docs/sources-and-footprints.md`: component sources, pin mappings and remaining qualifications.

PCB outline is **33 × 40 mm**, with a single CR2032 holder on the back and piezo on the front. Use **ENIG** fabrication finish: the MPD drawing requires a nickel- or gold-plated negative battery contact. HASL is unsuitable for this contact specification.

Four copper layers permit short fine-pitch fanout and ground pours. The module antenna lies at the short end, beyond the coin and holder. No cell, enclosure screw, metal bracket, foil label or hand-held metal fixture may overlap the antenna exclusion. Provide a plastic case with an opening at the piezo's side port; do not encapsulate or seal the sounder. The final case and grille alter acoustic response and need to be included in qualification.

The holder and piezo do not overlap mechanically because they are on opposite faces. Allow approximately **33 × 40 × 9 mm for the bare assembled device**, subject to the holder's verified drawing and the selected capacitor height; this excludes a protective enclosure. A 1.6 mm board is currently used. The nominal stacked thickness is 3.56 + 1.6 + 3.0 = 8.16 mm before case/tolerance allowances. Battery access needs extra service clearance beyond the board outline.

## Operating window and power

The DAC requires at least 2.0 V. A TPS3839G25 supervisor drives POWER_OK low at **2.325 V nominal** and hardware-gates the two amplifier shutdown inputs through U6. Firmware must stop playback and sleep when POWER_OK falls, then require deliberate restart, avoiding repeated brownout chirps. The MCU may still run below that threshold; the analog amplifier is kept disabled. Its nominal operating rail is the primary cell's roughly 2.33–3.3 V range. The PMOS protects against cell reversal. There is no charging circuit or external power connector. Programmer VREF is **sense-only**: use a target-powered SWD probe, or remove the primary cell before bench power. Primary cells must never be charged or reflowed.

The cell is intended for short calibration sessions at room temperature. Energizer's 235 mAh rating is measured around 0.19 mA, and its published 6.8 mA pulses occur for 2 s only 12 times/day. Neither rating establishes capacity or voltage stability during continuous audio streaming. Cell impedance, temperature, state of charge and vendor matter. See [Energizer lithium-coin application manual](https://data.energizer.com/pdfs/lithiumcoin_appman.pdf) and [CR2032 product data](https://data.energizer.com/pdfs/cr2032_eu.pdf); the latter URL returned an error when archiving, so it is not represented by a valid local PDF.

The following is an engineering allocation, not measured consumption:

| Load at about 3 V | Budget |
|---|---:|
| nRF radio active receive/transmit, DC/DC enabled | 5.4–5.8 / 5.3 mA typical during radio activity |
| MCU active, cache enabled, DC/DC | 3.7 mA typical during CPU activity |
| Radio plus sleeping/active MCU and clocks, time averaged | allocate 2–5 mA during streaming; firmware measurement required |
| DAC | about 0.08–0.14 mA, plus its output load |
| Two enabled opamps | about 0.12 mA quiescent, plus piezo-drive current |
| Piezo drive, 19.5 nF nominal, maximum 3 V peak differential sine | about 0.59 mA average at 2.5 kHz to 2.34 mA at 10 kHz, ideal class-B estimate before filtering |
| Midpoint divider | 15 µA at 3 V |
| Supervisor/gates | order of µA, apart from gate switching |
| Combined design target | roughly 3–7 mA average; about 14 mA coincident peaks |

Radio/CPU data come from Nordic's [radio specification](https://docs.nordicsemi.com/r/bundle/ps_nrf52832/page/radio.html) and [CPU specification](https://docs.nordicsemi.com/r/bundle/ps_nrf52832/page/cpu.html). These individual activity currents cannot simply be added as a guaranteed average. The piezo estimate is calculated from `Ipk=2πfCVpeak` and `Irail≈2Ipk/π`; acoustic energy and opamp losses are not a perfect capacitor model. Explore 9.75–40 nF in `review/piezo-load-budget.json` because the public product sheet does not give a guaranteed capacitance range. Use lower amplitude initially.

C1/C2 provide 200 µF nominal bulk capacitance. Until vendor DC-bias data and measurement establish a tighter minimum, the transient calculation assumes only **80 µF effective**. An extra 8 mA for 1 ms then causes approximately 0.10 V droop. At 3.0 V open-circuit, 30 Ω cell impedance and 5 mA average, a simplified bound gives 2.75 V during that pulse; at 80 Ω it gives 2.50 V. At 2.8 V open-circuit, 80 Ω and 5 mA it gives 2.30 V and the amplifier gate should turn off. Aged/cold cells can therefore stop playback well before their low-current nameplate capacity is exhausted. The bulk capacitor cannot cure sustained excessive average current.

`python3 generator/analytical_budget.py` reproduces these scenarios. Qualification must measure current and loaded rail voltage with the intended cell while streaming and playing a full-band waveform. Do not advertise runtime until that test exists. A first acceptance session is 15 minutes of representative intermittent calibration and streamed speech without POWER_OK dropping; this is a test goal, not an established result.

## Audio and acoustic limits

Output is **31,250 samples/s**, chosen from an exact supported nRF I2S clock configuration. Host material at 44.1/48 kHz is properly resampled; the array's 48 kHz recording rate is unchanged. Use 4-bit IMA ADPCM for speech streaming (125 kbit/s payload before framing), and PCM16 for uploaded calibration waveforms when waveform fidelity matters. Reserve 128 KiB internal flash for cached sound, approximately 8.39 s of packed ADPCM, subject to actual firmware/BLE stack partition fit. Uploaded PCM can instead be short RAM clips. Longer speech streams continuously through RAM; there is no external flash.

The DAC samples are offset binary, packed into the I2S **RIGHT** word as `(dac12 & 0x0FFF)<<2`; midpoint is **0x2000**. U3 inverts SCK to meet the DAC's falling-edge capture requirement. A 16-bit stereo I2S frame has one unused LEFT word and one DAC word. This hardware DMA path keeps the sample edges independent of BLE interrupt scheduling. See the interface brief for the exact clock and double-buffer contract.

Two 3.3 kΩ / 2.2 nF RC sections precede the analog buffer. Their loaded transfer function is `H(s)=1/[1+3sRC+(sRC)^2]`; at 10 kHz this attenuates about 4 dB, in addition to DAC zero-order-hold rolloff. Do not call it a flat audio response. The first `fs+f` image for a 10 kHz tone is at 41.25 kHz, attenuated by approximately 24 dB relative to the wanted tone by RC+ZOH alone (see `review/filter-budget.csv`). The sounder response and microphone PDM decimation provide additional, presently unmeasured, rejection. Verify recorded spectra for in-band aliases and distortion using the actual array. Fixed source filtering can be included in calibration; strong spurious components cannot be assumed harmless.

The differential driver can provide up to almost **6 Vpp at a 3 V rail**, subject to output headroom, filter attenuation and series resistance. This is twice the differential peak-to-peak voltage of Murata's ±1.5 V square-wave test. R6/R7 isolate the opamp from the sounder's capacitive load; feedback is before these resistors. C11 blocks steady differential DC even if the DAC resets to zero, and R8 discharges the transducer. Start with modest amplitude and inspect both outputs for oscillation and clipping. TI's 500 pF load example does not itself guarantee stability with a 19.5 nF piezo; output isolation and prototype verification are necessary.

Murata's [2024 PV-inverter application guide, page 20](https://go.murata.com/rs/382-MEZ-125/images/K12EU-1_APP%20GUIDE%20-%20PV%20Inverter.pdf?version=0) plots about 60 dBA at 10 kHz and 84 dBA at 4 kHz, at 10 cm with square-wave excitation. The roughly 24 dB difference is substantial: a simple distance extrapolation gives only about 40 dBA at 1 m at 10 kHz before our sine/reconstruction losses. Equalization cannot recover unlimited headroom; it may need to attenuate the resonance instead of boosting the weak band. Matched-filter chirps can still be useful at low acoustic SNR, but the usable distance must be measured.

Murata's typical 84 dB at 10 cm is for a **4 kHz square wave**, with A-weighted measurement; it is not a specified sinusoidal frequency response or speech intelligibility rating. Geometric free-field spreading would reduce the 4 kHz number by about 20 dB at 1 m, but this does not establish other-frequency loudness. The sounder is resonant and speech may be thin or unintelligible. The requirement to stream spoken instructions is electrically supported by the DAC path but **acoustic usefulness remains unverified**. If it fails, use a characterized miniature dynamic speaker with a limited-power audio amplifier, or relax the battery/size/audibility target; swapping in a random buzzer is not a validated fix. The selected Murata family is [scheduled to discontinue 2027-09-30](https://www.murata.com/en-us/products/sound/sounder/eol), so this is a prototype part selection.

## Bring-up and acceptance

1. With no cell fitted, inspect assembly, measure VDD-to-GND resistance, and use a current-limited 3.0 V bench supply on TP1/TP2. Keep AUDIO_EN low. Verify supervisor transition and idle current. Never bench-power with a CR2032 fitted.
2. Program through target-powered SWD: TP3=SWDCLK, TP4=SWDIO, TP5=RESET, TP1=VREF, TP2=GND. Configure nRF UICR PSELRESET[0/1] for P0.21. Enable internal DC/DC only with L1/L2 fitted. Verify the 32.768 kHz crystal starts; its two 9 pF loading capacitors are a first-pass estimate including board/pin parasitics.
3. Send midpoint DAC words with amplifiers disabled. Check LRCK 31.25 kHz, Nordic SCK 1 MHz, inverted DAC SCLK phase, and exactly 16 falling DAC clocks per low /SYNC interval. Confirm the midpoint output is VDD/2.
4. Wait at least 300 ms for VMID settling, then enable and ramp audio. At supply 2.4–3.3 V, test 2.5, 3, 4, 6, 8 and 10 kHz sines, sweeps and speech. Measure clipping, capacitive-drive stability, net DC across BZ1, and shutdown transient. Check source images in array recordings.
5. **Both piezo terminals are driven signals.** Use a differential probe or two oscilloscope channels referenced to TP2/GND and subtract them. Never connect an earth-grounded probe ground clip to PIEZO_A or PIEZO_B.
6. Repeat with fresh and partially discharged intended-brand cells, worst audio, BLE stream and intended enclosure. Log minimum VDD, average/peak current, POWER_OK and stream underflows. Test quiet-room instruction intelligibility at 0.3 m and 1 m and chirp SNR throughout 2.5–10 kHz at intended calibration distances.
7. Only after those tests should component substitutions, case details and a manufacturing release be finalized.

## Release status and reproducibility

The checked board is a prototype hardware candidate. Firmware, host software, acoustic speech/range qualification and coin-cell runtime qualification remain open. No purchasing, PCB order or manufacture approval was made. The BOM selects actual MPNs, without reserving supplier stock or an assembly-house inventory allocation.

Read `docs/reproduction.md` before regeneration: the schematic generator changes UUIDs, and does not reproduce the reviewed final interactive routing automatically. The saved PCB is the placement/routing authority. The final netlist and schematic-to-board path report are regenerated from the final hierarchy.
