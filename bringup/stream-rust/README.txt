Rust simultaneous SD recording and HTTPS upload
===============================================

Controller E7 / ESP32-S3, 16 MB flash, 8 MB octal PSRAM at 40 MHz.
Rust application v0.4.0 on the pinned ESP-IDF v5.5.1 driver stack.
No project C capture, queue, configuration, storage or networking code is linked
into this image. Rust calls ESP-IDF's C SDK through the esp-idf Rust crates.
The existing Python receiver and check_capture.py protocol remain compatible.

Flash the prebuilt package on the Mac
------------------------------------
The prebuilt archive is also committed in releases/ on branch rust-sd-stream.
To obtain it through the existing separate test worktree:

    cd ~/projects/phasedarray-sd-test
    git fetch origin
    git switch --detach origin/rust-sd-stream
    cd bringup/stream-rust
    unzip releases/array-stream-rust-v0.4.0.zip
    cd array-stream-rust-v0.4.0

Close any idf.py monitor (Ctrl+]) or other program using the serial port.
Download and unzip the supplied array-stream-rust-v0.4.0.zip, then run inside
the extracted directory:

    uv run --script flash.py --port /dev/cu.usbmodem1101 --monitor

The script checks all three image SHA256 hashes before flashing bootloader,
partition table and application. It does not erase the NVS or SD card and never
formats the card. Rust/espup is not needed for this prebuilt package. The monitor
is raw pyserial miniterm; Ctrl+] exits it. Use this ELF for later backtrace
decoding; the old C ELF cannot decode Rust addresses.

Use the same CONFIG.TXT on the existing FAT32/MBR card:
wifi_ssid, wifi_password, upload_url, upload_password, seconds. Keep seconds=60
for the comparison test. No receiver password or Wi-Fi credentials are compiled
into the binary or committed. The same 2.4 GHz Wi-Fi, verified HTTPS URL and
receiver password work unchanged. Time is obtained with SNTP for TLS validation.

Power down before inserting/removing the card. Expected startup:

    ARRAY READY stream_rust version=0.4.0 PSRAM=8388608; power_and_clocks_off

Short press/release BOOT (0.15..1.5 seconds) starts one recording. Pressing BOOT
during capture aborts and leaves the capture invalid. Source CC must be calibrated
within 380..1000 mV, FAULT high. Power/clocks start only after resources/network
are ready and stop on normal completion, abort, overflow, fault or cleanup.

Progress and success
--------------------
The upload socket must report TCP_NODELAY=1, configured_send_bytes=115200 and
TLS_record_bytes=16384. Larger send space and NODELAY address network latency;
Rust alone does not guarantee throughput or sufficient internet upload capacity.

Acquisition is 48000 frames/s, eight 16-bit raw DMA slots, 768000 PCM bytes/s.
The 4 MiB preallocated PSRAM pool feeds the SD writer. The uploader concurrently
reads committed PCM from the same SD file, through a single mutex-protected
read/write handle with explicit seeks. No network operation holds the file lock.
Both SD writes and upload reads use private 16 KiB internal DMA-capable scratch.

A slow uploader leaves its backlog on SD, rather than exhausting the audio pool
and aborting capture. Upload continues after capture until the file is delivered
or an I/O error/timeout occurs. This doubles card traffic compared with a pure
live memory broadcast and needs testing on this card. No partial upload resume
after disconnect or power loss is implemented. SD failure still aborts capture;
an independent upload failure allows the complete SD recording to be verified
and saved, though the end-to-end result is FAIL.

Every five seconds the log reports frames, SD and network bytes, SD backlog,
upload_backlog_bytes, net_Bps and capture_done. The input rate is 768000 B/s.
Success requires 2880000 frames / 46080000 PCM bytes at 60 seconds, exact source,
SD readback and receiver CRC agreement, successful local publication and unmount:

    ARRAY E2E DONE rust id=... frames=2880000 ... sd_verified=1 upload_verified=1 card_unmounted=1

DONE establishes complete matching copies. It does not claim upload stayed
current throughout acquisition. net_lag_at_capture_end_bytes and upload_drain_us
show how much remained when capture ended and how long the upload took afterward
(including its final receipt response). net_average_Bps includes waits for audio
and receipt; net_Bps in progress measures client-accepted body writes per interval.
The firmware calls out an upload drain longer than two seconds. Zero DMA/pool
overruns are still required. Queue high-water for SD counts buffers currently
held, including a producer block; network high-water is backlog stored on SD.

Each recording uses a new RECnnnnn directory, AUDIO.TMP until verification,
then AUDIO.WAV and INFO.TXT. Incomplete attempts are not promoted as valid.
Physical microphone/connector mapping and phase calibration remain unverified.
After DONE, compare local and remote WAVs with the existing tool:

    uv run --script bringup/stream/check_capture.py /Volumes/ARRAY/REC00004 \
      --output recordings/rust-e2e-1

Substitute the directory printed by the new firmware. Keep the full console
log including startup buffer settings and final METRICS for throughput comparison.

Build from source
-----------------
Requires the ESP Xtensa Rust toolchain (espup), ldproxy, Python and ESP-IDF v5.5.1.
Example after the ESP-IDF shell is activated:

    cargo +stable install espup --locked
    espup install --targets esp32s3 --std --toolchain-version 1.97.0.0
    . "$HOME/export-esp.sh"
    cargo +stable install ldproxy --locked
    cd bringup/stream-rust
    ESP_IDF_TOOLS_INSTALL_DIR=fromenv python build.py

build.py regenerates its managed sdkconfig from the committed defaults and an
absolute partition path for esp-idf-sys's generated CMake project. Do not edit
.build/sdkconfig; change sdkconfig.defaults and rebuild. CPU=240 MHz, release
optimization, PSRAM-backed network allocation, 112.5 KiB TCP send window, 32 static
Wi-Fi TX buffers, main/event stacks 16/12 KiB. Rust standard library, FreeRTOS and
the ESP-IDF drivers are retained. Cargo.lock pins the complete dependency set.

Host verification:

    cargo +stable test --locked --target x86_64-unknown-linux-gnu --lib

Core config, ownership pool, WAV, response parser, SD publication and spool tests
run on the host. They do not substitute for target compilation or a hardware run.
See VALIDATION.txt for the checks actually completed for the delivered image.
