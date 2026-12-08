Controller E7 diagnostics and timed microphone-rail test
======================================================

ESP-IDF v5.5.1; ESP32-S3-WROOM-1-N16R8. Application lives beside the
user's bringup/hello_world example and does not replace firmware/native_pdm.c.

Keep microphones and the SD card disconnected for the initial run. No other
sensor needs to be connected: the BMP388 is already on the controller.

Build from an activated ESP-IDF shell:

    cd ~/projects/phasedarray/bringup/controller
    idf.py set-target esp32s3
    idf.py build
    idf.py -p /dev/cu.usbmodem1101 flash monitor

If the monitor says "waiting for download", release BOOT and press RESET once.
Exit the monitor with Control+]. This image stays running; no reset countdown.

Power test (stage 2):
1. Leave all microphones disconnected for the first test.
2. After startup, hold BOOT (SW2) for one second and release. Do not press RESET.
3. The app takes a fresh calibrated CC measurement, requires every sample to be
   within 380..1000 mV, and checks /FAULT before enabling GPIO21.
4. Measure controller TP3 against TP5: expect approximately 1.8 V. TP4 against
   TP6 should be approximately 5 V. Clocks remain disabled throughout.
5. Another BOOT press/release stops the test. Otherwise it times out after
   nominally 60 seconds. Verify TP3 falls near 0 V after shutdown.
6. Send the rail readings and any fault/refusal message before attaching mics.

An independent esp_timer callback checks fault and expiry every 50 ms. It does
not wait for the main task's ADC, sensor or console calls. This is a software
bench guard, not a guaranteed hardware protection response time. The main task
also disables power if its periodic CC reading becomes invalid or out of range.
It does not automatically restart after a fault, timeout or CC loss.

Checks:
- Defaults GPIO21 low (mic power off), always keeps GPIO12 high (clocks disabled).
- Enables octal PSRAM at 40 MHz, retains IDF's boot memory test, reports its
  detected size, and checks two address-dependent patterns in a 1 MiB allocation.
  Expected size is 8388608 bytes. Failure to find PSRAM does not intentionally
  stop the remaining diagnostics; report every failure, including boot messages.
- Reads calibrated ADC1 channel 8 / GPIO9, with 64 samples and a raw-count range.
  Calibration failure is reported; raw counts are not converted with a guessed Vref.
- Reads BMP388 CHIP_ID register 0x00 at I2C address 0x77 (SDA=GPIO1, SCL=GPIO2).
  Expected ID is 0x50. This checks identification only, not calibrated pressure.
- Reports the upstream power-switch /FAULT input. High with the rail disabled
  is not evidence that the downstream 1.8 V rail is healthy.

The CC window is a conservative bench interlock for the source checked in stage 1
(about 440 mV in both orientations), not a complete USB-C current policy. It can
reject some valid sources. Do not infer cable/source current or power capability
from arbitrary CC-sense voltages, or use this test policy in production firmware.
The rail is never enabled merely by booting or by a qualifying ADC reading: an
explicit BOOT press/release is required. Attach/remove cables only with USB power
disconnected, and confirm the microphone rail has discharged before handling.

Record board ID, supply/cable, connector orientation, PSRAM result, CC voltage,
sensor ID, and TP2/TP3 voltages. R67-R70 remain unpopulated. This stage does not
qualify PDM timing, PSRAM temperature corners, SD throughput or microphone audio.

API references:
https://github.com/espressif/esp-idf/tree/v5.5.1/examples/peripherals/adc/oneshot_read
https://github.com/espressif/esp-idf/blob/v5.5.1/components/esp_driver_i2c/include/driver/i2c_master.h
https://github.com/espressif/esp-idf/blob/v5.5.1/components/esp_psram/esp32s3/Kconfig.spiram
https://github.com/boschsensortec/BMP3_SensorAPI/blob/master/bmp3_defs.h

Validation: see VALIDATION.txt beside this file for the current build/test status.
