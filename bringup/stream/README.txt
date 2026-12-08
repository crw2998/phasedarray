Simultaneous eight-channel SD recording and HTTPS upload
=======================================================

ESP32-S3 controller E7, ESP-IDF v5.5.1. Short BOOT press/release starts a
bounded recording, default 60 seconds, configurable from 1 to 300 seconds.
Both destinations receive audio while acquisition is running. The earlier
../capture and ../sd_capture applications remain available independently.

Prepare CONFIG.TXT on the FAT32 card
-----------------------------------
Use the existing full-size FAT32/MBR card. Do not reformat it for this image.
Copy CONFIG.EXAMPLE.TXT to the SD root as CONFIG.TXT and fill in:

    {
      "wifi_ssid": "YOUR_2.4_GHZ_WIFI_NAME",
      "wifi_password": "YOUR_WIFI_PASSWORD",
      "upload_url": "https://YOUR_RECEIVER_HOST",
      "upload_password": "YOUR_RECEIVER_UPLOAD_PASSWORD",
      "seconds": 60
    }

Use the URL and generated upload password supplied with the running receiver.
They are not committed into the repository or compiled into the firmware.
CONFIG.TXT is plain UTF-8 JSON, at most 2048 bytes, saved as plain text. Keep
its exact filename; TextEdit must not turn it into CONFIG.TXT.rtf.

Wi-Fi is 2.4 GHz. WPA2/WPA3 personal networks are supported; captive portals
and enterprise authentication are not implemented. SSID is at most 32 UTF-8
bytes. Password is an 8..63-byte passphrase or 64 hex digits; empty is accepted
for an open AP. Upload uses HTTPS with certificate/hostname verification and
the ESP-IDF CA bundle. Time is obtained with SNTP before TLS; the network must
allow DNS and NTP. No insecure-certificate fallback or automatic card format.
Wi-Fi settings use RAM storage rather than NVS, and passwords are not logged.

Flash from an activated ESP-IDF shell
------------------------------------
If using the separate test worktree from the previous SD test:

    cd ~/projects/phasedarray-sd-test
    git fetch origin
    git switch --detach origin/wifi-sd-stream
    cd bringup/stream
    idf.py set-target esp32s3
    idf.py -p /dev/cu.usbmodem1101 flash monitor

This image has a 3 MiB app partition for Wi-Fi/TLS and CPU frequency 240 MHz.
It retains the tested octal PSRAM setting of 40 MHz and native PDM clocking.
Version 0.3.2 retains the 8 KiB system event-task stack and increases the TCP
send buffer to 64800 bytes and outgoing TLS record size to 16384 bytes. Network
allocations can use PSRAM, with 32 static Wi-Fi TX buffers in internal memory.
When updating an existing checkout, the set-target step above is required to
replace old generated sdkconfig values; editing sdkconfig.defaults alone does
not update them. Stale undersized stack or network settings are rejected at
compile time. The stack-end watchpoint remains enabled. This app requires
working PSRAM; it cannot record with PSRAM missing.
Do not use old app-only flash commands with the previous 1 MiB partition table;
idf.py flash writes this application's bootloader, partition table and app.

Eject the configured SD card on the Mac, unplug the controller's USB power,
insert the card, and reconnect. Keep the validated microphone wiring in place.
Expected startup: ARRAY READY stream_bringup PSRAM=8388608.
Startup must also report: ARRAY NOTE sys_evt configured stack=8192 bytes.
Nothing records automatically. Keep idf_monitor open and briefly press/release
BOOT (0.15..1.5 seconds). The device reads settings, connects Wi-Fi, synchronizes
time, opens the receiver session and upload, and performs a fresh calibrated
CC/fault check. Initial network setup can take tens of seconds. The connection
log reports Wi-Fi RSSI/channel, TCP/TLS buffer settings and free internal heap.
Expect upload TCP send buffer=64800 TLS record=16384 bytes.

ARRAY E2E BEGIN means acquisition is about to start. Make test sounds throughout
the run. Progress is printed every five seconds. Pressing BOOT during capture
aborts; the incomplete capture is not published as valid. SD/network work is
performed in separate tasks while capture continues. After capture, allow time
for queued output to finish and SD readback verification.

Success:
    ARRAY E2E DONE id=... frames=2880000 crc32=... sd_verified=1 upload_verified=1 card_unmounted=1
    ARRAY E2E METRICS {...}
    ARRAY NOTE local file /sdcard/REC00002/AUDIO.WAV

A 60-second run has 2880000 frames/channel, 46080000 PCM bytes and a 46080044-byte
WAV. Each attempt uses a new RECnnnnn directory shared with the prior SD image's
numbering. INFO.TXT is JSON with source dimensions/CRC, receiver ID, acquisition
time, SD verification and upload CRC comparison. The receiver's status records
the final upload verification and whether local SD publication succeeded.
Physical connector mapping remains unverified; WAV channels are raw DMA slots.

ARRAY E2E FAIL or ARRAY ERROR is not an end-to-end pass. A failed sink detaches
from the queue so the other can continue. If a sink stalls until the queue is
full, capture stops and the recording is invalidated instead of silently losing
samples. A blocked card operation can delay final cleanup; a worker timeout
forces microphone power/clocks off and reports that it is waiting for the I/O
to return. Do not remove a mounted card during the test. Incomplete attempts
can retain AUDIO.TMP on SD or AUDIO.PART on the receiver for diagnosis.

After DONE, unplug USB before removing the card. Compare both files on the Mac,
substituting the actual folder printed by the firmware:

    cd ~/projects/phasedarray-sd-test
    uv run --script bringup/stream/check_capture.py /Volumes/ARRAY/REC00002 \
      --output recordings/e2e-1

The checker reads the receiver password from /Volumes/ARRAY/CONFIG.TXT, checks
the SD payload's dimensions and CRC against both metadata copies, downloads
the receiver WAV, and requires identical full-file SHA256. It saves receiver.wav
and verification.json in a fresh output directory. CONFIG.TXT is not copied.
The checker requires Python 3.11 or newer; uv run --script can supply Python.

Buffering and integrity
-----------------------
Input is 768000 bytes/s. The producer runs on core 1 at priority 20 and drains
native PDM DMA into a 4 MiB PSRAM broadcast queue (256 x 16 KiB). The SD consumer
and TLS consumer run on core 0 at priorities 8 and 6, with independent cursors
and private internal-memory 16 KiB scratch buffers. A slot cannot be reused
until both enabled consumers have copied it. Each consumer releases its slot
before blocking on output, so its scratch stays valid during a storage stall.
An empty 4 MiB queue holds about 5.46 seconds at the nominal input rate.

The producer computes a CRC of captured PCM. SD writes use an internal,
DMA-capable bounce buffer; network writes use a separate internal buffer. On
completion SD is flushed, closed, reopened and CRC-checked; only a valid capture
is promoted to AUDIO.WAV. The receiver independently calculates a streaming
CRC and checks it against the source completion message before publishing its
WAV. Local and server WAVs use the same 44-byte header, so full files can be
compared directly. The source never waits for receiver disk readback during
capture. Post-capture SD verification does not require a second full recording
buffer. Long per-slot PSRAM statistics are omitted during acquisition.

Metrics: ring_overruns, maximum queued bytes for each sink, largest 16 KiB write
duration for each sink, byte counts, capture elapsed time and per-sink errors.
Progress net_Bps is the number of bytes accepted by the HTTPS writer per second
over the last report interval. It should approach the input's required_Bps=768000
with a bounded pending_blocks_net queue; it can exceed input speed while draining
a backlog. It measures writes accepted by the client stack, not server receipt.
net_elapsed_us and net_average_Bps measure the upload worker's body interval,
including waits for audio, and exclude its final server reply and SD readback.
The Wi-Fi connection log and sys_evt_min_free_bytes metric report the smallest
observed free event-task stack, in bytes, to check its margin on the board.
Queue high-water values count allocated whole blocks; they include at most one
partially filled final block. A 5-second timeout applies to HTTP operations;
partial writes are completed. There is no upload resume/retry of a partial
stream. Save the successful SD copy if Wi-Fi fails, and repeat explicitly.

TCP send space matters for an internet receiver: a 5760-byte send buffer can
only keep about 0.14 MB/s in flight at a 40 ms round-trip time, below the required
0.768 MB/s. The larger buffer and TLS records address this bottleneck without
enlarging the finite audio queue. Actual performance still depends on Wi-Fi,
uplink capacity and latency; the next board run must establish sustained rate.

Receiver
--------
The deployed instance listens on 0.0.0.0:8796 behind the VM's HTTPS gateway.
The password-protected API is:
    GET  /health
    GET  /v1/captures
    POST /v1/captures                  {seconds, device_id} -> {id, bytes}
    POST /v1/captures/ID/audio         raw little-endian PCM, exact Content-Length
    POST /v1/captures/ID/finish        source frames/CRC and completion metrics
    GET  /v1/captures/ID               status and metrics
    GET  /v1/captures/ID/audio.wav     verified WAV only

Every request requires Authorization: Bearer <upload_password>. The server
does not serve directories or arbitrary files. IDs and content lengths are
validated, uploads are capped at 300 seconds, there are at most two concurrent
uploads, and the default retained-data reservation quota is 2 GiB. It does not
automatically delete recordings. Password/configuration files live outside
the repository and receiver data directory. Running the server directly:

    python3 -u bringup/stream/receiver.py --bind 0.0.0.0 --port 8796 \
      --data /path/to/private/recordings --password-file /path/to/password.txt

receiver.py and check_capture.py require Python 3.11+. The deployed process is
managed by array-stream-receiver.service with restart-on-failure. TLS terminates
at the hosting gateway; the guest receiver listens over HTTP behind it. Its
port must be opened in the VM Ports UI. Stop the receiver when testing is done.

Validation
----------
    IDF_PATH=/path/to/esp-idf python3 -B -m unittest discover -s bringup/stream/tests -v

The concurrent queue tests compile actual C code; config tests compile the
actual parser with the selected SDK's cJSON. Receiver tests use real sockets
and temporary files. No credentials or raw voice recordings belong in git.
See VALIDATION.txt for actual target build and public receiver test evidence.
