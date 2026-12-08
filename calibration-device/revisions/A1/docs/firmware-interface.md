# Firmware and host implementation contract

This is a design brief. No firmware binary or functioning BLE sender is delivered with A1.

## Transport

Use a custom BLE GATT service on nRF52832, with a control characteristic, write-without-response audio characteristic, and notified status/credit characteristic. The UUIDs and packet format are application-owned. Host implementations can use Python Bleak on macOS/Linux or a native mobile BLE application. Operating-system A2DP audio routing does not apply.

Negotiate BLE 2M PHY where the host supports it, Data Length Extension and ATT MTU 247. Require measured application throughput of at least 180 kbit/s before streaming 31.25 kHz 4-bit ADPCM (125 kbit/s compressed payload). This is a qualification target, not a guaranteed link rate. A1 also supports 1M BLE if measured throughput passes; lower throughput must use cached playback or reduced-rate speech. Use 0 dBm transmit power first. Intended control distance is several metres in an unobstructed quiet room; range is not RF-qualified and metal/hand/case proximity can reduce it.

Define START/STOP/STATUS, VOLUME, UPLOAD_BEGIN/CHUNK/END with byte count and CRC32, PLAY_CACHED, STREAM_BEGIN and STREAM_END. Include stream ID, sequence, sample index, codec, actual sample rate and initial ADPCM predictor/index in each independent block. Never reuse stale audio after disconnect. A status notification reports VDD, POWER_OK, buffer occupancy, underrun counter and playback sample counter. Use host credit pacing, so a slow receiver cannot overwrite unread data. On underflow, ramp toward midpoint, mute, and mark that calibration run invalid. Do not conceal repeated data or missing samples.

Reserve around 250 ms compressed jitter buffering: 3907 bytes at 31.25 kHz ADPCM4; use at least 8 KiB ring capacity. Two 512-word stereo I2S DMA buffers take 4096 bytes total and provide 16.384 ms pointer-update lead. ADPCM decode needs bounded blocks, with predictor reset headers allowing packet recovery. CPU should sleep between radio/decoder/DMA work; continuous busy loops invalidate the coin-cell power budget.

Reserve 128 KiB internal flash for cache, giving 8.39 s raw packed ADPCM before per-block metadata. Firmware/BLE stack/bootloader must demonstrate fit in 512 KiB; this allocation is not a checked linker map. Do not erase/program flash during calibration playback. Pause upload credits while programming pages; use CRC and atomic metadata to reject interrupted uploads. Disable flash writes below a safe battery threshold and use Nordic POF protection. PCM16 cached chirps are approximately 2.10 s in 128 KiB. Raw 48 kHz 16-bit mono streaming is not the baseline operating mode because its 768 kbit/s payload and radio duty are unsuitable for the power allocation.

## I2S to DAC7311

Configure nRF I2S as master, FORMAT=Aligned, SWIDTH=16Bit, CHANNELS=Stereo, MCKFREQ=32MDIV4 and RATIO=256X. MCK is 8 MHz internally; LRCK=31,250 Hz and SCK=1 MHz. An external MCK pin is unnecessary. Software resamples all input content to 31,250 Hz before this path; do not play 48 kHz samples at 31.25 kHz and change pitch.

In Aligned mode, Nordic transmits LEFT while LRCK is high and RIGHT while it is low. LRCK is wired to DAC active-low /SYNC, so the RIGHT word updates the DAC. Nordic SDOUT changes on falling SCK. U3 inverts SCK, making each DAC falling SCLK correspond to Nordic rising SCK. The first data bit is therefore sampled on the first rising Nordic SCK after LRCK goes low. There are exactly 16 clocks per half-frame. During high /SYNC the unused LEFT word is ignored.

For DAC7311 the two most significant serial bits are power-down control 00 in normal operation; DAC data occupy bits 13:2 and bits 1:0 are don't-care. Form `uint16_t word=(sample12 & 0x0FFF)<<2`. Midpoint 2048 produces 0x2000, maximum 4095 produces 0x3FFC. Confirm Nordic RAM stereo half-word order with a logic analyzer; correct byte endianness in DMA RAM does not follow merely from the SPI drawing. The unused LEFT sample can be 0x2000 too, making initial alignment errors benign.

Explicitly request the high-frequency crystal oscillator (HFXO/HFCLK) before playback and wait for the clock-started event, even if BLE is idle; do not rely on the RC oscillator or a radio event to provide a stable audio clock. Release that request after I2S stops. Record the clock configuration and expected crystal tolerance; fit source/capture drift in calibration when needed.

The I2S TXD.PTR register is double-buffered in hardware. Configure two full RAM buffers before START, use TXPTRUPD to replenish the next pointer, and keep a full buffer of lead. This is not an interrupt per sample. A 512-word block gives 16.384 ms CPU deadline, which must be respected alongside the chosen BLE stack's priorities. On any missed deadline stop playback, count the fault, and invalidate the run. Nordic I2S format, clock ratios, edge definitions and pointer behavior are specified at https://docs.nordicsemi.com/r/bundle/ps_nrf52832/page/i2s.html.

At SCK 1 MHz the half-cycle setup budget is approximately 500 ns before gate propagation and line delay. The AUP inverter delay is small relative to that interval and DAC serial timing operates much faster than 1 MHz over the selected supply range. DAC analog settling is typically 6 µs with specified loading; the sample interval is 32 µs. Large-signal low-voltage settling still needs checking under the actual RC load; it is not guaranteed by simply quoting a typical 5 V number.

## Safe sequencing

Boot with AUDIO_EN=P0.14 low; R1 also pulls it low during reset. Configure P0.25 as POWER_OK input, P0.21 as reset through both UICR PSELRESET registers, and P0.11/12/13 as LRCK/SCK/SDOUT. These high-speed pins are outside the Raytac low-drive/low-frequency GPIO restriction list. Enable DC/DC mode only when the specified external LC network is fitted. Select the external 32.768 kHz crystal, and qualify load capacitance/startup.

Initialize all digital outputs before enabling the waveform path. Run midpoint words, wait at least 300 ms for the 100 kΩ/100 kΩ/1 µF midpoint divider, verify POWER_OK and VDD, then ramp waveform amplitude over 5–20 ms and assert AUDIO_EN. The AND gate requires both AUDIO_EN and POWER_OK high for either amplifier to run. Hardware C11 blocks steady differential DC, even when DAC POR produces zero. Firmware sequencing reduces the transient but does not replace that hardware safeguard.

On STOP, disconnect, underflow, CRC error or low battery: ramp midpoint, clear AUDIO_EN, stop I2S, park SCK and SDOUT low, and hold /SYNC high. DAC power-down commands can be sent by temporarily controlling the same pins as SPI while amplifiers remain disabled. Do not attempt loud full-scale square-wave calibration first. Log actual clock rate and calibration signal IDs so recordings can distinguish source clock drift from array geometry.

## Calibration mode and supply-noise check

Cache uncompressed PCM chirps first, then pause radio traffic/advertising during each calibration playback. Streamed speech uses its separate buffered mode. This reduces radio peaks and deterministic modulation during phase/geometry measurements. It does not make the power rail an ideal reference. The DAC reference follows the cell while VMID has a 50 ms low-pass; at midpoint, rail ripple can therefore appear as differential audio, approximately proportional to the difference between the audio-path and VMID transfer functions. Record the array and probe midpoint output with BLE busy and quiet to check spurs/noise before treating the source as calibrated.
