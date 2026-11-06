ESP32-S3 microphone capture bring-up
===================================

Controller E7, microphone D2, ESP-IDF v5.5.1, 48 kHz / signed 16-bit PCM,
four DATA lines, eight DMA word positions, nominal 3.072 MHz microphone clock.
The power-test application remains separately available in ../controller/.
Five-second capture followed by a verified microSD WAV save is available as
the separate ../sd_capture/ application; see its README.txt for card preparation.

Before starting
--------------
Use the completed controller and one microphone which passed the 1.8 V tests.
Unplug USB and allow the rail to discharge before changing microphone cables.
First connect only that microphone to controller port 1A using a 15 cm cable.
Keep the acoustic hole clear. Do not wash the boards or blow into the port.
Use the same USB-C source checked in both orientations (~440 mV CC sense).

Build and flash from an activated ESP-IDF shell on the Mac:

    cd ~/projects/phasedarray/bringup/capture
    idf.py set-target esp32s3
    idf.py build
    idf.py -p /dev/cu.usbmodem1101 flash monitor

Release BOOT and press RESET once if the monitor says "waiting for download".
Expected startup: ARRAY READY, PSRAM=8388608 bytes, power and clocks off.
Nothing records automatically after boot. Confirm no errors, then exit the
monitor with Control+]. Only one program may open the serial port at a time.

Record and retrieve a three-second sample:

    cd ~/projects/phasedarray
    uv run --script bringup/capture/tools/capture.py \
      --port /dev/cu.usbmodem1101 --seconds 3 \
      --board-id M1 --connector 1A --output recordings/M1-1A

Speak, snap fingers or play a steady tone near the mic when the tool prints
"Recording". Do not tap the microphone package or blow into its acoustic port.
The tool retains actual signed samples; it does not normalize/gain-adjust them.
Downloading all eight slots may take roughly half a minute; progress is printed.
You can listen to each mono WAV on the Mac, for example:

    afplay recordings/M1-1A/slot-0.wav

Try slot-0 through slot-7 and find the one that contains the stimulus clearly.
Use a fresh output directory for each attempt; existing measurements are never
overwritten. Record the physical port and responsive slot in your notes. The
metadata's connector label describes what was plugged in, not a proved mapping.
An unpopulated slot is invalid data: it may be noisy, nonzero, correlated, or
saturated. Highest RMS alone is NOT an automatic microphone/port identification.

An alternative is to keep idf_monitor open and briefly press/release BOOT
(0.15..1.5 seconds) to record three seconds and print all slot levels. Pressing
BOOT during a capture aborts it; that recording is invalidated. A stop press
cannot retrigger capture on release. After closing the monitor, retrieve a
retained valid sample without recording again:

    uv run --script bringup/capture/tools/capture.py \
      --port /dev/cu.usbmodem1101 --download-only \
      --board-id M1 --connector 1A --output recordings/M1-1A-button

What the app does
-----------------
- Defaults to microphone power OFF and clock buffers DISABLED.
- Takes fresh calibrated CC readings before every request. Every sample must be
  in the conservative 380..1000 mV bench window, and /FAULT must be high. This
  is the same bench-source interlock as the power test, not a full USB-C policy.
- Allocates PSRAM before enabling power; refuses capture without PSRAM/ADC
  calibration, with bad duration, insufficient memory, or failed preflight.
- Uses the existing firmware/native_pdm.c with all eight slots and an identity
  DMA permutation. Physical connector-to-slot mapping remains unverified.
- Drains startup data for ~100 ms, then records 1..5 seconds continuously into
  PSRAM. No console prints, sensor reads, USB transfers or ADC work during DMA.
- Checks power fault and BOOT between reads. A read can block for up to 1 s;
  there is also a seconds+2 wall-time limit between reads. This is a bounded
  bench capture, not a hardware protection or hard real-time timeout guarantee.
- Rejects dropped-frame/driver errors, wrong frame count, and gross duration
  errors (outside +/-10% of nominal). No failed/partial sample can be downloaded
  as valid. The old sample is invalidated when starting a new valid-duration
  request, even if that request subsequently fails.
- Disables clocks and power before statistics, CRC calculation or download.
- Retains only the latest successful recording, up to 3.84 MB for five seconds.
  Reboot, loss of power, or another recording discards it.
- Uses request/response chunks with capture ID, byte offset and base64, plus a
  full PCM CRC32 verified on the Mac before WAV files are written. Transfer
  occurs after acquisition, so USB latency does not create DMA drops.
- The 115200 serial setting is USB CDC line coding, not an actual UART-rate
  limit. Stop idf_monitor before opening the Python tool.
- Does not initialize Wi-Fi, write SD, or expose firmware commands over a network.

Outputs
-------
all-slots.wav: eight interleaved raw DMA slots, 48 kHz, 16-bit PCM.
slot-0.wav through slot-7.wav: the same samples separated into mono files.
capture.json: board/connector labels, sample count, wall time, payload CRC,
unverified mapping status, and per-slot min/max, DC, AC RMS and clipping counts.

Next bench sequence
-------------------
1. One known mic on 1A; identify a slot using a repeatable audible stimulus.
2. The same mic on 1B, then the other six connectors, with power off for changes.
   Record the complete mapping rather than assuming LEFT/RIGHT enum order.
3. All other mic boards through a known-working port; check audible response.
4. One complete A/B pair, then all eight; confirm independent channels and no
   capture errors. Repeat sparse configurations if they will be used.
5. Scope microphone CLOCK/DATA at the module and returned DATA at the ESP, with
   suitable probes. Verify clock frequency, duty, edges, levels and timing.
6. Sustained recording, SD/Wi-Fi load, temperature and acoustic/position/delay
   calibration remain separate work. Short WAVs do not prove full timing margin,
   simultaneous channel phase, long-run integrity or localization accuracy.

Implementation notes
--------------------
The eight-channel component uses eight DMA descriptors. For IDF 5.5.1,
dma_frame_num=512 produces a 2048-byte descriptor: the driver's PDM allocation
counts two 16-bit slots even with four lines selected. That holds 128 complete
eight-word sample frames. The former setting 128 produced only 512 bytes,
unnecessarily reducing software scheduling margin. This does not change clocks.

Source references:
https://github.com/espressif/esp-idf/blob/v5.5.1/components/esp_driver_i2s/i2s_pdm.c
https://github.com/espressif/esp-idf/blob/v5.5.1/components/esp_driver_i2s/i2s_common.c
https://github.com/espressif/esp-idf/blob/v5.5.1/components/esp_driver_i2s/include/driver/i2s_pdm.h

Host tests:
    uv run --with pyserial==3.5 python -B -m unittest discover -s bringup/capture/tests -v
    bash firmware/tests/run.sh
    python3 -B bringup/controller/tests/host_check.py

See VALIDATION.txt for actual build/test evidence and the hardware boundary.
