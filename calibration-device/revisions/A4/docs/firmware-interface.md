# A4 firmware contract

The PCB provides an ESP32-C3-MINI-1-N4, native USB serial/JTAG and a MAX98357A I2S amplifier. Firmware is not implemented by this hardware revision. The radio is Bluetooth LE and Wi-Fi; it does not support ordinary Bluetooth Classic speaker pairing.

| Function | C3 GPIO | Module pad | Hardware/default |
|---|---:|---:|---|
| CC1 ADC | 0 | 12 | 1M/(100k+100k), 4.7nF filter |
| CC2 ADC | 1 | 13 | Same, independent CC pull-down |
| Battery ADC | 3 | 6 | 1M/(100k+100k), 100nF filter |
| USB input limit | 4 | 18 | Low = about 100 mA; high = USB500; 100k pull-down |
| I2S BCLK | 5 | 19 | 1.536 MHz at 48 kHz, 16-bit stereo |
| I2S LRCLK | 6 | 20 | 48 kHz, 50% duty cycle |
| I2S DIN | 7 | 21 | Standard Philips I2S, left word used |
| Amplifier enable | 10 | 16 | Request low at boot/reset;100k pull-down, hardware AND with BUCK_EN,1k series/2.2k SD pull-down |
| USB D− / D+ | 18 / 19 | 26 / 27 | Native USB serial/JTAG; 22 ohm ±5% series |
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

The 390 mAh pack permits at most 390 mA discharge, including transients; use 350 mA as the initial design target. Qualify runtime regulated-rail peaks ≤250 mA and direct-SYS load ≤33 mA, with SYS≥3.2 V, rail≤3.40 V and measured efficiency≥85%; these conditional bounds model 345.5 mA battery current. They are acceptance limits, not measured results or guaranteed radio specifications. Start BLE at −6 dBm. For Wi-Fi, configure the PHY initialization cap to 10 dBm and call `esp_wifi_set_max_tx_power(8)` after Wi-Fi starts to select the API's minimum 2 dBm runtime limit. Runtime setting alone does not constrain startup/calibration. First full RF calibration must occur with a verified USB500 source and amplifier muted. Reduced-power battery startup has its own ≤270 mA regulated /≤5 mA direct-SYS qualification, modeling 342.5 mA battery current. Test association, ACKs, retries, reconnects and USB removal as well as steady reception. Firmware limits do not independently enforce battery current.

These startup semantics were checked in local ESP-IDF v5.5.1: `components/esp_phy/Kconfig` allows `CONFIG_ESP_PHY_MAX_WIFI_TX_POWER` 10–20 dBm, and C3 PHY initialization data uses it before the runtime API is available. Keep native USB PHY support enabled during Wi-Fi operation (`ESP_PHY_ENABLE_USB` where applicable). The [Wi-Fi API](https://docs.espressif.com/projects/esp-idf/en/v5.5.1/esp32c3/api-reference/network/esp_wifi.html) requires setting the runtime limit after `esp_wifi_start`; its minimum is 2 dBm. Re-check those semantics when changing SDK version. No firmware has been implemented or electrically qualified by this schematic update.

## USB input-current policy

EN2 is hard grounded. EN1 defaults low through R15, selecting the charger's USB100 mode. It may go high only with valid input power (`PGOOD_N=0`) and either a sufficiently strong, stable Type-C Rp advertisement or a verified USB configuration that actually permits 500 mA. USB insertion, an open serial port, or a USB-A-to-C cable alone does not justify 500 mA. The first firmware can leave legacy/default-current ports at 100 mA even after enumeration.

CC1 and CC2 have separate 5.1k 1% Rd resistors. Their ADC ratio is `200/(1000+200)=1/6`; each lower leg is two separate 100k resistors. The extra 1.2M divider changes Rd loading by less than 0.5%. Use ADC1 calibrated millivolts at 0 dB (normal CC3A maximum about 2.04 V becomes 340 mV). The revised 4.7nF filter has nominal 0.783 ms time constant. Reconstruct CC voltage with the revised 6× scale; do not reuse the earlier 3.12766× firmware constant. Calibrated ±10 mV ADC error refers to ±60 mV at CC, plus divider tolerance. Wait at least 25 ms after attachment and reject ambiguous or inconsistent readings. A conservative initial rule is to require a reconstructed active-CC voltage of at least 0.80 V, allowing error margin over the default-current range; this intentionally refuses some low-end 1.5A advertisements. Validate thresholds with actual sources in both plug orientations. Do not use Wi-Fi-affected ADC2.

Re-check CC and PGOOD continuously; return EN1 low on disconnect or ambiguous advertisement. Native USB configuration permissions must be verified against its actual descriptors and driver state before implementing that alternative. This hardware does not negotiate USB-PD or request voltages above 5 V.

The 100 mA input figure applies to U2 IN. The required external TS divider draws roughly 0.1–0.15 mA directly from VBUS, plus protection leakage, so this is an approximately 100 mA startup budget rather than an assertion of a strict 100.000 mA total. Battery assistance can supply short system demands. A missing or depleted pack may prevent radio startup on a default-current source; do not repeatedly reset at full radio demand.

## Battery monitoring

Battery ADC ratio is 1/6: R17=1M above R18+R19=200k. Use calibrated 0 dB/ATTEN0 for the specified 0–750 mV effective range. The full tolerance corner at a 4.24 V battery is 718.53 mV, so the prior ATTEN3/11 dB requirement no longer applies. The 100nF filter has nominal 16.67 ms time constant; wait at least 250 ms after power-up and filter subsequent readings. Calibrated ±10 mV ADC error plus the 1% divider spread refers to about 0.121 V static uncertainty at a 3.65 V battery, before RF noise and response delay. Keep the conservative 0.16 V static allowance pending calibration; the divider is not a precision fuel gauge.

Initially stop playback and radio transmission at 3.65 V indicated battery, then enter low-power sleep. The operating-window model requires true loaded pack voltage ≥3.4 V; verify the complete error, noise and response-time budget against a meter/scope over the operating range. A preliminary 0.16 V ADC/divider error allowance leaves further margin, but is not a measured bound. Account for the 16.67 ms analog filter and software delay during RF bursts. Do not claim a true-voltage cutoff from an uncalibrated ADC threshold. Latch this low-battery state until a valid recharge/user restart condition; do not resume merely because unloaded voltage rebounds. The independent TPS3839G33 cuts the buck enable at 3.003–3.126 V SYS over its specified temperature range. Its small hysteresis is not an anti-reboot latch.

Temperature qualification belongs to the hardware charger and attached cell NTC. CHG low does not prove charging is flowing: it can remain low during a temperature suspension. Firmware has no direct temperature readback in A4.

Sources: [Espressif module](https://documentation.espressif.com/esp32-c3-mini-1_datasheet_en.html), [C3 ADC/pin characteristics](https://documentation.espressif.com/esp32-c3_datasheet_en.html), [MAX98357A](https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf), [BQ24072T](https://www.ti.com/lit/ds/symlink/bq24072t.pdf).
