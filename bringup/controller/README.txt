Controller E7 first-stage diagnostics
====================================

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

Checks:
- Keeps GPIO21 low (mic power off) and GPIO12 high (clocks disabled).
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

The ADC voltage is diagnostic data, not an implemented USB-C current policy.
Compare both cable orientations and the intended supply. Do not use these nominal
voltages as automatic enable thresholds. The microphone rail is never enabled by
this image, even when the voltage appears to indicate a 1.5 A or 3 A source.

Record board ID, supply/cable, connector orientation, PSRAM result, CC voltage,
sensor ID, and TP2/TP3 voltages. R67-R70 remain unpopulated. This stage does not
qualify PDM timing, PSRAM temperature corners, SD throughput or microphone audio.

API references:
https://github.com/espressif/esp-idf/tree/v5.5.1/examples/peripherals/adc/oneshot_read
https://github.com/espressif/esp-idf/blob/v5.5.1/components/esp_driver_i2c/include/driver/i2c_master.h
https://github.com/espressif/esp-idf/blob/v5.5.1/components/esp_psram/esp32s3/Kconfig.spiram
https://github.com/boschsensortec/BMP3_SensorAPI/blob/master/bmp3_defs.h

Validation: see VALIDATION.txt beside this file for the current build/test status.
