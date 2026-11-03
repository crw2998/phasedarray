# Firmware and sender contract

This is an implementation brief, not working firmware. No firmware image, BLE service implementation, host sender or measured throughput is included with A2. The hardware is a custom BLE peripheral; it does not implement Wi-Fi, A2DP or ordinary Bluetooth-speaker pairing.

## Live playback

The host must be able to start and change an arbitrary sound while connected. Uploading an entire file or stopping radio traffic before playback must never be a prerequisite. A credit-paced BLE GATT stream fills an audio ring while hardware I2S continuously consumes decoded PCM. Optional upload/cache commands may provide repeatable reference signals, but must not replace live streaming.

The baseline transport candidate is mono, 31,250 samples/s, 4-bit IMA ADPCM: **125 kbit/s payload**, plus framing and BLE overhead. Define and test one exact predictor/index state convention. Each audio packet needs stream ID, sequence number, sample count, codec/version, initial codec state or a defined reset boundary, and an integrity check. Connection setup must negotiate MTU, packet size and stream format. Require at least **180 kbit/s measured sustained application throughput** for this profile, with margin verified during simultaneous decoding and playback.

Start with 80–250 ms of buffered audio, then measure and report end-to-end latency. Credit messages describe free *decoded sample* capacity. The sender must honor credits, support stop and flush, and recover deliberately from a broken connection. On underrun, ramp to zero and report a fault or discontinuity; do not replay stale buffer contents. Reconnect must not start sound automatically. A custom desktop sender can use a BLE library such as Bleak; a phone requires a corresponding custom application. No particular host library has been integrated or qualified yet.

ADPCM is a bandwidth/power tradeoff. Its 3–10 kHz spectral error must be measured with the actual calibration waveforms. A higher-fidelity live PCM profile can be added if measured throughput, CPU load and cell power pass together. Native 16-bit mono PCM needs 500 kbit/s payload. Its availability must not be inferred from the radio's nominal over-the-air bitrate. Optional locally stored PCM can improve reference-waveform fidelity while preserving the mandatory live path.

## Audio clock and DMA

Use the nRF52832 hardware I2S peripheral, not interrupt-timed GPIO playback:

- Request the HFXO/HFCLK crystal and wait for its ready event before audio. Release the request after shutdown. The audio rate must not silently depend on the internal RC oscillator.
- Master clock: 32 MHz divided by 4 = 8 MHz. I2S ratio 256 gives **31,250 stereo frames/s**.
- Standard I2S, 16 bits per channel, stereo, 32 BCLK periods per frame; BCLK = **1 MHz**. Use the standard one-bit I2S delay and verify it with a logic analyzer.
- MAX98360A configuration A routes BCLK to DAI0/pin9, LRCLK to DAI1/pin10 and data to DAI2/pin8. It selects the LEFT audio word. Duplicate mono into both words initially, and verify nRF RAM halfword order rather than assuming it.
- Use hardware double buffering. A 512-frame stereo block is 2,048 bytes and lasts 16.384 ms; two DMA blocks use 4 KiB. The stream/ring and decoder require additional RAM.

The [MAX98360 datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/MAX98360A-MAX98360D.pdf) includes 31.25 kHz in its guaranteed 30.4–50.4 kHz sample-rate region and accepts 32 clocks/frame. Its digital interpolation/filtering replaces A1's unfiltered discrete DAC path. The actual oscillator error and sample-rate assumption must be logged for calibration.

Resample host audio to the real 31,250 Hz output rate with anti-alias filtering. A 48 kHz source uses the exact nominal ratio 125/192; it is not played faster or slower. The useful calibration band is 3–10 kHz, within the 15.625 kHz Nyquist limit. Verify the complete resampler, codec and amplifier response rather than treating that limit as a flat-response specification.

## GPIO assignment

| Function | nRF GPIO | Raytac pad | Probe |
|---|---|---:|---|
| LRCK | P0.11 | 25 | TP7 |
| BCLK / SCK | P0.12 | 26 | TP6 |
| SDOUT | P0.13 | 27 | TP13 |
| AUDIO_EN request | P0.14 | 28 | TP15 |
| POWER_OK | P0.25 | 2 | TP10 |
| VBAT_ADC | P0.30 / AIN6 | 7 | TP12 |
| Reset | P0.21 / RESET | 35 | TP5 |
| SWD clock | dedicated SWDCLK | 36 | TP3 |
| SWD data | dedicated SWDIO | 37 | TP4 |

Configure P0.21 as RESET through the appropriate UICR setting if physical reset is required. TP1 is target VDD, TP2 is GND, TP11 is the protected/switched raw-cell rail. TP14 measures the *actual* gated AMP_RUN signal. TP8/TP9 measure the two driven speaker outputs; read the probing caution below. Their final physical coordinates are recorded in the mechanical map, rather than duplicated here.

## Output limits and power sequencing

Apply resampling, codec decoding and any EQ **before** the final output limiter. The device must enforce limits independently of the sender. Start with a reconstructed-baseband limit of **250 mVrms and 750 mV peak**, with RMS enforced over a defined rolling 20 ms window and a second energy audit over 100 ms. These limits refer to the audio waveform after reconstruction, not the switching terminal voltage. MAX98360 terminal PWM can still swing to the supply rails.

R2 selects −3 dB nominal amplifier gain. Account for gain tolerance and internal reference tolerance when translating limits into signed PCM counts. The provisional conservative scale is about 0.173 of full scale for RMS and 0.518 for peak, based on the 1.447 V worst-case reconstructed full-scale peak calculation in the operating-window report. Begin lower and calibrate actual gain before adopting those values. Do not permit a host EQ boost or a clipped decoder output to bypass these limits.

Boot with AUDIO_EN held low. R1 provides a hardware pulldown and U5 implements `AMP_RUN = AUDIO_EN AND POWER_OK`. Wait for the rail and reservoir to charge, establish a stable POWER_OK indication, initialize valid zero PCM and clocks, then explicitly enable the amplifier. Ramp sound up and down. Stop in reverse order with silence before disabling audio clocks.

The TPS3839L30 supervisor trips at 2.63 V nominal, with a specified full-temperature threshold range of approximately 2.564–2.669 V. Its output gates the amplifier directly; it is also an MCU input. Latch a low-rail event in firmware until an **explicit new start command**. The AND gate itself is not a latch: if the MCU leaves AUDIO_EN high, recovered POWER_OK can re-enable the amplifier. Therefore a fault interrupt must clear AUDIO_EN promptly, invalidate pending sound and require an intentional restart. MCU reset must restore the safe low state. Do not claim the supervisor prevents every possible fast transient below the amplifier's 2.5 V operating limit; measure droop and response timing.

## Cell monitoring

VBAT_ADC is protected/switched raw cell voltage divided by three through 200 kΩ/100 kΩ resistors, with 10 nF at the ADC node. The nominal Thevenin resistance is 66.7 kΩ and the RC time constant is 0.667 ms. Allow at least five time constants after a substantial input change. Use a sufficiently long SAADC acquisition time, initially 40 µs; verify settling. An internal 0.6 V reference and gain 1/4 gives 2.4 V ADC full scale, with ample headroom at the divided node. Calibrate offset/gain and account for divider tolerance.

Check a representative **loaded** cell with BLE, CPU, I2S and a known, limited audio load active. An unloaded 3 V reading is not acceptance. A provisional raw-cell floor near 2.25 V is a starting gate, with additional margin required for transient droop, ADC error and nominal current-limit uncertainty. Continue monitoring throughout live playback and stop cleanly when the cell or regulated rail fails its gate. This board has no precision dummy-current load; do not infer an accurate cell ESR from unknown audio current. The 3/5/8 mA radio/CPU scenarios in the power report show why measured current determines the usable window.

## Qualification required

Demonstrate uninterrupted live BLE speech and 3–10 kHz test sounds while measuring CPU/radio current, raw-cell voltage, regulated rail, BCLK/LRCK/DATA and gated AMP_RUN. Test buffer starvation, reconnect, stop/restart, startup, low-cell shutdown and a deliberately injected brownout. Capture the actual output with the microphone array and inspect codec artifacts, spurs and noise, including silence with BLE active. Verify clear spoken instructions at 1 m in the assembled acoustic case.

Both speaker terminals are driven PWM nodes. Use a differential probe or two channels referenced to board GND and subtract them, followed by appropriate baseband filtering. **Never attach an earth-referenced scope ground clip to either speaker terminal.** SWD is target-powered; the debugger's VREF is a sense connection, not a cell-charging supply.
