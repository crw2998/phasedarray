# A3 firmware contract

The PCB provides an ESP32-C3-MINI-1-N4, native USB serial/JTAG and a MAX98357A I2S amplifier. Firmware is not implemented by this hardware revision. The radio is Bluetooth LE and Wi-Fi; it does not support ordinary Bluetooth Classic speaker pairing.

| Function | C3 GPIO | Module pad | Hardware/default |
|---|---:|---:|---|
| CC1 ADC | 0 | 12 | 1M/470k divider, 10nF filter |
| CC2 ADC | 1 | 13 | Same, independent CC pull-down |
| Battery ADC | 3 | 6 | 1M/470k divider, 100nF filter |
| USB input limit | 4 | 18 | Low = about 100 mA; high = USB500; 100k pull-down |
| I2S BCLK | 5 | 19 | 1.536 MHz at 48 kHz, 16-bit stereo |
| I2S LRCLK | 6 | 20 | 48 kHz, 50% duty cycle |
| I2S DIN | 7 | 21 | Standard Philips I2S, left word used |
| Amplifier enable | 10 | 16 | Request low at boot/reset;100k pull-down, hardware AND with BUCK_EN,2k series/4.7k SD pull-down |
| USB D− / D+ | 18 / 19 | 26 / 27 | Native USB serial/JTAG; 22 ohm series |
| Power-good input | 20 | 30 | Active-low charger PGOOD, 10k pull-up to 3.3 V |
| UART TX test point | 21 | 31 | ROM recovery/debug output; no UART RX connector |
| Boot straps | 2 / 8 / 9 | 5 / 22 / 23 | 10k pull-ups; BOOT button grounds GPIO9 |

`AMP_EN` is a request: the Schmitt hardware gate additionally requires BUCK_EN high. OFF/UVLO overrides the request before normal MCU supply decay; this does not replace the software shutdown sequence. `AMP_EN` and `USB_500` must be configured low before starting radio activity. Retain brownout detection and watchdogs. No RF or audio state is restored automatically after reset, undervoltage, disconnect or transport failure.

Initialize GPIO4 and GPIO10 by loading LOW into their output latches, disabling internal pull-ups and then enabling their outputs. Do not use `gpio_reset_pin()` as the mute or USB100 operation: [Espressif’s GPIO API](https://docs.espressif.com/projects/esp-idf/en/v6.1/esp32c3/api-reference/peripherals/gpio.html) says that call enables a pull-up, which can oppose the external 100 kΩ pull-down. Keep these outputs explicitly low during teardown and recovery. Hardware reset defaults are a separate state from this API operation.

## Live transport

A host must be able to send fresh arbitrary samples at arbitrary times, including spoken instructions. Prefer Wi-Fi for uncompressed 48 kHz mono 16-bit (768 kbit/s payload). BLE requires a custom service and a measured negotiated payload budget; use bounded-latency ADPCM or another validated codec if necessary. Do not promise an untested BLE PCM rate. The host needs explicit start/stop, stream ID, monotonically increasing sequence/sample position, format, length and integrity checks. Buffer perhaps 50–150 ms initially, then tune from measured underrun rate. This is a latency/robustness policy, not a fixed hardware limit.

On underrun, corrupt packet, stale sequence, disconnect, low battery or watchdog failure: ramp to zero if safe, drive `AMP_EN` low, clear DMA and queued samples, and require an explicit new stream start. Do not loop or resume the last calibration sound. Cached sounds can be an additional mode, not a replacement for live streaming.

## I2S and output limits

Transmit 48 kHz standard Philips I2S,16-bit samples in two 16-bit slots, BCLK=1.536 MHz. Duplicate mono data into both words for diagnostics; hardware selects LEFT. C3 fractional clock generation and resulting sample rate must be measured; nominal 48 kHz is not a claim of perfect clock calibration. No MCLK is required.

Start I2S with zero-filled buffers and valid clocks, then enable the amplifier and ramp the fresh stream. On shutdown drive SD_MODE low before stopping either clock. In particular, **never remove LRCLK while BCLK continues**: ADI warns this can cause a large DC output. Stop the I2S peripheral coherently after muting. Check turn-on/off behavior on a differential scope before attaching the final speaker.

The gain strap sets 3 dB. The DAC full-scale reference is 2.1dBV, so a full-scale sine would nominally produce `10^((2.1+3)/20)=1.80Vrms` before supply/load clipping. For the initial test image, impose a post-resampling, post-EQ limiter of **250 mVrms and 750 mV peak** at the reconstructed differential output. The sine RMS ceiling corresponds to about−17.14 dBFS at nominal gain, which is not a safe fixed implementation ceiling by itself. Accounting for the amplifier's +0.6 dB gain tolerance and an additional 1% DAC full-scale allowance, use initial signed 16-bit post-EQ limits of **2900 counts RMS and 8800 counts absolute peak**. With the resulting conservative 2.75319 V per normalized PCM unit, those bounds represent at most about 244 mVrms and 740 mV peak. Still check actual scope voltage before increasing them. An RMS limiter alone does not constrain transient peaks. Nominal electrical sine power is 7.8mW into 8ohms at 250 mVrms; speaker SPL in the small enclosure still needs measurement.

Use moderate RF transmit power; begin with Wi-Fi maximum 10 dBm or BLE0 dBm and change only after battery-current qualification. The pack is rated 525 mA continuous with no separately qualified higher pulse allowance. The regulator's 1.5A headline capacity is not the pack's available current. Verify battery-side peak current under worst radio/audio concurrency, low battery and USB attachment/removal. Firmware settings reduce demand but are not an independent hardware current limiter.

## USB input-current policy

EN2 is hard grounded. EN1 defaults low through R15, selecting the charger's USB100 mode. It may go high only with valid input power (`PGOOD_N=0`) and either a sufficiently strong, stable Type-C Rp advertisement or a verified USB configuration that actually permits 500 mA. USB insertion, an open serial port, or a USB-A-to-C cable alone does not justify 500 mA. The first firmware can leave legacy/default-current ports at 100 mA even after enumeration.

CC1 and CC2 have separate 5.1k 1% Rd resistors. Their ADC ratio is `470/(1000+470)=0.319728`; the extra 1.47M divider changes Rd loading by less than 0.4%. Use ADC1 calibrated millivolts at 0 dB (normal CC3A maximum about 2.04 V becomes 652 mV). Wait at least 25 ms after attachment and reject ambiguous or inconsistent readings. A conservative initial rule is to require a reconstructed active-CC voltage of at least 0.80 V, allowing error margin over the default-current range; this intentionally refuses some low-end 1.5A advertisements. Validate thresholds with actual sources in both plug orientations. Do not use Wi-Fi-affected ADC2.

Re-check CC and PGOOD continuously; return EN1 low on disconnect or ambiguous advertisement. Native USB configuration permissions must be verified against its actual descriptors and driver state before implementing that alternative. This hardware does not negotiate USB-PD or request voltages above 5 V.

The 100 mA input figure applies to U2 IN. The required external TS divider draws roughly 0.1–0.15 mA directly from VBUS, plus protection leakage, so this is an approximately 100 mA startup budget rather than an assertion of a strict 100.000 mA total. Battery assistance can supply short system demands. A missing or depleted pack may prevent radio startup on a default-current source; do not repeatedly reset at full radio demand.

## Battery monitoring

Battery ADC ratio is also 0.319728. Use a calibrated range covering at least 1.35 V: C3 ATTEN3/11 dB gives a specified 0–2.5 V effective range; ATTEN2/6 dB is specified only to 1.30 V and would saturate near full charge. Its 100nF filter has about 32 ms time constant; wait at least 250 ms after power-up and filter subsequent readings. Divider tolerance and ADC error are too large for precision fuel gauging without calibration.

At about 3.3 V measured battery, stop playback and radio transmission, then enter low-power sleep. Latch this low-battery state until a valid recharge/user restart condition; do not resume merely because unloaded voltage rebounds. The independent TPS3839G33 cuts the buck enable at 3.003–3.126 V SYS over its specified temperature range. Its small hysteresis is not an anti-reboot latch.

Temperature qualification belongs to the hardware charger and attached cell NTC. CHG low does not prove charging is flowing: it can remain low during a temperature suspension. Firmware has no direct temperature readback in A3.

Sources: [Espressif module](https://documentation.espressif.com/esp32-c3-mini-1_datasheet_en.html), [C3 ADC/pin characteristics](https://documentation.espressif.com/esp32-c3_datasheet_en.html), [MAX98357A](https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf), [BQ24072T](https://www.ti.com/lit/ds/symlink/bq24072t.pdf).
