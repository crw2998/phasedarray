# Calibration streaming firmware (Rust, ESP32-S3 / controller E7)

Streams all eight microphone slots to the calibration server
(`https://phasedarray-cal.east.colewinstanley.com/api/ingest`, see
[`calibration/`](../../calibration/README.md)) over HTTPS. Procedure:
[`calibration/PROCEDURE.md`](../../calibration/PROCEDURE.md).

## Approach

- **Rust on esp-idf (std)** — `esp-idf-svc` 0.54 / `esp-idf-hal` 0.48 /
  `esp-idf-sys` 0.39, pinned to **ESP-IDF v5.5.1**, the release the C capture
  component was target-built and host-tested with. Wi-Fi, TLS (CA bundle),
  HTTP client keep-alive, SNTP and NVS come from ESP-IDF.
- **Capture reuses the validated C component through FFI.**
  `firmware/native_pdm.c` (all 8 slots, 48 kHz/16 bit, 64x decimation,
  measured-permutation API, receive-overflow latch, `usb_supply_qualified`
  gate, power/clock sequencing) is linked unchanged as an ESP-IDF extra
  component (`component_dirs = [".."]`, bindings from `src/pdm.h`). Porting
  the multi-line PDM RX setup and its DMA sizing to Rust (or to `esp-hal`,
  whose I2S driver has no multi-line PDM RX) would discard the bring-up
  validation for no gain; everything else is Rust.
- **USB-supply and mic-power gating are unchanged:** the mics are powered
  only by `native_pdm_start`, which the app calls only after 64 calibrated CC
  readings all lie in the CC window (380..1000 mV by default; see the supply
  mode below) and /FAULT is high (the
  same check as `bringup/capture`). The pre-start gate is strict: all 64
  samples, taken with the mics off, must be in the window.
  - **In-capture re-check (0.2.4):** every 5 s, 16 samples judged by their
    **median** against the same window. Wi-Fi TX bursts make single samples
    dip: on a Pi USB-A port, 16-sample ranges such as 80..191 mV against a
    steady 187..191 mV, so about a quarter of 0.2.3's min/max checks failed
    their first attempt.
  - A failed attempt (median outside the window, or an ADC error) is logged
    with min/median/max and re-sampled up to 3 more times ~100 ms apart.
    Streaming stops only if all four fail.
  - A supply loss or unplug moves all samples, so the median and all four
    attempts fail. Host tests show 1..3 outlier samples pass and a sustained
    drop fails (`rust-logic/src/cc.rs`).
  - Samples outside the window in an attempt whose median passes are only
    counted (`cc_outliers`), not logged.
  - Before 0.2.2 a single glitch stopped streaming (after ~30 s on the E7). /FAULT is checked by the C driver on every read. Power defaults off at boot; streaming
  starts only on `start`, a short BOOT press, or `set autostart 1`.
- **What the CC window means:** the sense pin is the average of CC1 and CC2
  through R62/R63 (100 k each). Only one CC pin is pulled up by the source,
  so the pin reads about 0.51 x the voltage on the connected CC pin.
  - ~440 mV sense is ~0.88 V on CC: a **1.5 A** Rp, e.g. Cole's Mac.
  - A **3 A** Rp gives ~0.86 V sense and passes.
  - **Default-USB** Rp (USB-A-to-C cables, 56 k) gives ~0.21 V sense and
    fails the 380..1000 mV gate, as do USB-A sources in general.
  The gate itself is unchanged.
- **Supply mode (0.2.3, NVS `supply`, opt-in):**
  - `set supply usbc` is the default and unchanged: CC sense window
    380..1000 mV, USB-C sources advertising 1.5 A or 3 A.
  - `set supply usb-default` widens the window to **150..1000 mV**, for
    default-USB ports such as a USB-A port with an A-to-C cable. A default-USB
    Rp gives V_CC ~0.25..0.61 V, so a sense of ~0.13..0.31 V; the Pi's USB-A
    port measures 187..197 mV with two cables. 150 mV is still above an
    unattached CC (sense under ~0.1 V).
  - The window applies to the pre-capture gate and to the in-capture re-check
    with its 3 re-samples. `/FAULT` high is always required.
  - The mode is latched at each start, and `set supply` takes effect at the
    next `start` without a reboot.
  - A start in usb-default mode logs `PACAL NOTE supply mode usb-default:
    accepting default-USB sources (CC sense >= 150 mV); host must supply
    ~500 mA` once (not on overflow restarts).
  - `show` (CONFIG line), STATUS (`supply_mode=`) and telemetry
    (`supply_mode`, `cc_window_mv` = the window in force) show the mode.
  - A default-USB port is only rated 500 mA (USB 2.0). Mics, Wi-Fi and the
    ESP32-S3 must stay within it.
- **Signal path:** `native_pdm_read` (128 frames per DMA descriptor) ->
  internal-RAM block queue -> shared `pacal-proto` halfband 48 -> 24 kHz ->
  100 ms packets, lossless Rice coding -> 4 MB PSRAM ring (100 slots, 10 s)
  -> uploader. All of that logic is in `../rust-logic` (`pacal-fw-logic`)
  and `calibration/proto`, and is host-tested; the simulator runs the same
  code.
- **Tasks:** two capture threads on core 1. The *reader* (priority 20) does
  only the supply gate, `native_pdm_start/stop` and `native_pdm_read`
  straight into a slot of a lock-free single-producer/single-consumer block
  queue. The *processor* (priority 15) runs the halfband, packetizer and Rice
  coder and copies packets into the PSRAM ring. Uploader (priority 10),
  Wi-Fi + SNTP (8) and the console/BOOT/CC loop are on core 0.
- **Overflow budget (0.2.1):**
  - The I2S DMA ring is 32 x 2048-byte descriptors: 85 ms, 64 kB of internal
    DMA RAM. With 8 descriptors (21 ms), the first E7 run overflowed on every
    epoch.
  - The block queue is 128 blocks in PSRAM (341 ms). The reader writes each
    2 kB block sequentially, which is cheap even in PSRAM.
  - The packetizer encodes a completed packet one channel per step. A block
    gets one step after its decimation, and more steps run whenever the queue
    is empty. A packet takes 9 steps: eight channels, then CRC, header and
    ring copy. No step does a whole packet's work. In 0.2.0 that work was a
    73 ms spike every 100 ms against a 74 ms internal queue, and every epoch
    ended `queue_full`.
  - The per-channel working set (2400 x i32) is in internal RAM. The
    interleaved sample buffers (2 x 39 kB) and the packet buffer stay in PSRAM.
    They are allocated once and reused.
  - The halfband reads one contiguous 55-sample window: no modulo per tap. The
    Rice coder costs predictors, partitions and k candidates in single passes
    and computes residuals in place, with no allocation. Both are bit-exact
    with the previous code (tests against the old implementations).
  - `pacal-proto` and `pacal-fw-logic` are built with `opt-level = 3`.
  - A full queue stops capture like a DMA overflow (new epoch).
  - PSRAM stays at 40 MHz, the speed validated at bring-up.
  - The boot log shows the layout: `PACAL capture queue 128 blocks (341 ms;
    ...); packetizer scratch 9 kB in internal RAM`.
- **Timing metadata:** per packet the frame counter (monotonic within a
  capture epoch), `esp_timer` us and SNTP unix us at the DMA read that
  completed it, a SYNCED flag, cumulative dropped frames (ring full, packet
  marked GAP_BEFORE), DMA-overflow restarts (new epoch, EPOCH_START).
- **Bandwidth:** 24 kHz x 8 x 16 bit = 3.07 Mbit/s raw, ~0.75 Mbit/s after
  coding in simulation (real noise floors compress less).
- **Uplink (0.3.0):** WebSocket streaming of 20 ms packets (see "Uplink
  transport"), with the HTTPS POST batches of 0.2.x as the fallback.

## Provisioning (runtime, never in the repo)

Open either console (see "Consoles" below): USB-Serial-JTAG (`espflash
monitor`, any terminal on the USB port) or UART0 on J3 at 115200 8N1. Type:

```
set ssid <Wi-Fi name>          (spaces allowed)
set pass <Wi-Fi password>      (8..64 chars; 'clear pass' for open networks)
set token <device token>       (web app -> Device tokens -> Create token)
set url https://phasedarray-cal.east.colewinstanley.com/api/ingest   (default; only to change it)
set portmap 0,1,2,3,4,5,6,7    (DMA slot of ports 1A,1B,2A,2B,3A,3B,4A,4B once measured)
set decim 2                    (2 = 24 kHz stream, default; 1 = 48 kHz)
set autostart 0|1
set supply usbc|usb-default    (CC gate 380..1000 mV, default; or 150..1000 mV for USB-A/default-USB ports)
set pktms 20|50|100            (packet length, default 20 ms; reboot to apply)
set wifips none|min            (Wi-Fi modem sleep, default none; reboot to apply)
reboot
show | status | start | stop | scan | env | bootloader | clear <key> | erase | help
```

Secrets are never printed. `show` and the `set` echo give only "(set, N
chars)" for the password and token; firmware up to 0.2.1 also printed their
last 4 characters on every boot. A console error does not echo a word that
could be a pasted secret, and console errors stay out of telemetry.

`scan` lists the networks in range (channel, RSSI, security, SSID); it works
before an ssid is set. The Wi-Fi driver keeps its configuration in RAM
(`WIFI_STORAGE_RAM`): the credentials come from the `pacal` namespace at
every boot, and the driver no longer writes its own NVS copy (a flash write
stalls both cores' caches) on every connect. Disconnects are logged with the
reason code and name (e.g. `reason 15 (4WAY_HANDSHAKE_TIMEOUT)`, usually a
wrong password; `201 (NO_AP_FOUND)`). The connect line shows the channel,
RSSI and security. The auth threshold is WPA2-Personal as a minimum, so WPA2
and WPA3-SAE (verified on the E7: WPA3-SAE, channel 1) both connect.

**Connecting (0.3.2).** With 0.3.1, each boot took ~40 s to join a WPA2/WPA3
transition-mode AP:
1. attempt 1 got `reason 4 (ASSOC_EXPIRE)`;
2. attempt 2 got `205 (CONNECTION_FAIL)`;
3. attempt 3 connected.

The cause was mostly our wait: esp-idf-svc's blocking `connect()` waits out
its 15 s timeout even when the driver has already reported the disconnect,
and then we waited another 5 s. The rejections themselves fit the PMF
(802.11w, mandatory with WPA3) behaviour after a reboot without
deauthentication: the AP still holds the old protected association and
rejects the new one until its SA Query times out (~1..3 s). The fixes:
- **Event-driven attempts.** An attempt ends as soon as the interface has an
  IP address, the driver reports a disconnect, or after 15 s.
- **Fast first retries.** 1, 1, 2, 3 s, then every 5 s.
- **Deauthenticate before software restarts** (`reboot`, `bootloader`), so
  the AP drops the association at once. After a hard reset or esptool's
  reset the fast retries cover the AP's SA Query time.
- **PMF and SAE settings:** PMF capable but not required (WPA2-only APs
  still work), and `sae_pwe_h2e = WPA3_SAE_PWE_BOTH`, so the station uses
  hash-to-element when the AP offers it and hunting-and-pecking otherwise.
  The threshold is still WPA2-Personal.
- **Logging:** the connect line gives the time and attempt number, e.g.
  `Wi-Fi connected in 2.4 s after boot (attempt 2), ... WPA3-SAE`.
- **Options considered and not used:**
  - an NVS hint (BSSID/channel): it would mean a flash write when the AP
    changes, and the fast scan finds the AP on channel 1 first anyway;
  - the driver's `failure_retry_cnt`: it needs the slower all-channel scan,
    and our 1 s retries do the same job.

**Modem sleep.** It has been off since 0.2.0 (`esp_wifi_set_ps(WIFI_PS_NONE)`
after start). The driver's `wifi:pm start, type: 0` line confirms it: type
0 is WIFI_PS_NONE, and MIN_MODEM would be type 1. Since 0.3.2 it is a setting,
`set wifips none|min` (default none; reboot to apply), and it is re-applied
after every (re)connect. No Bluetooth is used, so coexistence does not force
modem sleep. With PS none the receiver stays on: more current (USB powered),
and no waiting for DTIM beacons.

Values are stored in NVS namespace `pacal`; `show` prints the password and
token masked as "(set, N chars)". Lines starting `PACAL` are the
firmware's output.

**Port mapping:** the DMA word order is still unmeasured
(`bringup/capture/VALIDATION.txt`). The default is identity and `show` says
"UNMEASURED". Do the single-port stimulus test from the bring-up README (or
use the calibration: a wrong mapping shows up as ports "moved" by tens of mm
and large residuals) and `set portmap`.

## Build

Built on the agent VM on 2026-12-01 (see "Build record" below). With the defaults ESP-IDF and its tools go to `~/.espressif` (`esp_idf_tools_install_dir = "global"`).

```sh
# once: Rust + the Xtensa toolchain
curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
cargo install espup ldproxy espflash          # espflash needs libudev-dev on Linux
espup install --targets esp32s3 --export-file ~/export-esp.sh
# each shell
. ~/export-esp.sh
cd firmware/rust-stream
cargo build --release                         # first build clones ESP-IDF v5.5.1 into ~/.espressif (~2 GB)
```

`cargo build -j 2` and `CMAKE_BUILD_PARALLEL_LEVEL=2` keep memory under
~2 GB. The ELF is `target/xtensa-esp32s3-espidf/release/pacal-firmware`.

## Consoles (0.2.2)

- **Output:** every line (ROM and bootloader logs, ESP_LOG, `PACAL ...`)
  goes to both ports.
  - **UART0** is the primary ESP-IDF console: GPIO43 TX / GPIO44 RX,
    115200 8N1, on J3.
  - **USB-Serial-JTAG** gets everything as the secondary console
    (`CONFIG_ESP_CONSOLE_SECONDARY_USB_SERIAL_JTAG`).
- **Input:** commands are accepted from both, each port with its own line
  buffer. ESP-IDF's secondary console is output-only, so
  `src/console_io.rs` reads each port itself: UART0 through the UART driver
  (2 kB RX / 4 kB TX ring buffers), USB through its VFS without a driver.
- **No USB host** (USB-C charger only): USB output is dropped. ESP-IDF waits
  at most 50 ms once, when the 64-byte FIFO first fills, then drops bytes
  without waiting. That is the ESP-IDF v5.5.1 USB-Serial-JTAG VFS. Nothing
  else depends on the USB port. The ROM and bootloader also print to both;
  their USB behaviour with no host was not tested on the E7.

**J3 probe wiring (Raspberry Pi, 3.3 V UART):**

| E7 J3 | signal | Pi |
|---|---|---|
| GND | ground | any GND (e.g. pin 6) |
| pin 7 | IO43 = U0TXD | RXD (GPIO15, pin 10) |
| pin 8 | IO44 = U0RXD | TXD (GPIO14, pin 8) |

**Never connect J3 pin 1 (+3V3) to the Pi.** The E7 is powered from its
USB-C port. A USB-C charger is enough: no USB host is needed, and USB-A
sources fail the CC gate. EN and IO0 are not wired; resets and download mode
are done in software. On the Pi, `/dev/serial0` must have its login console
disabled.

**`bootloader` command:**
1. It stops capture the same way as `stop`: the reader stops the PDM
   driver, mic power and clocks go off, and the outputs are then forced safe
   again.
2. It prints `PACAL entering ROM download mode`.
3. It sets `RTC_CNTL_OPTION1_REG.FORCE_DOWNLOAD_BOOT`, as ESP-IDF's own USB
   console does for esptool, and restarts.

The ROM loader then answers on UART0 and USB-Serial-JTAG.

**Caveat, checked in esptool 4.14 and 5.1.0 (`targets/esp32s3.py`):** the
force-download flag is in the RTC domain and survives every reset except
power-on. The ROM does not clear it. Here is what each esptool `--after`
option does on the S3:

| `--after` | clears the flag | resets the chip |
|---|---|---|
| `hard-reset` | yes | no (it pulses RTS, and EN is not wired) |
| `watchdog-reset` | no | yes (RTC watchdog) |

So `--after watchdog-reset` alone brings the board back into download mode
(the console shows the ROM's `waiting for download`). Clear the flag in the
same session as the watchdog reset, from the Pi:

```sh
stty -F /dev/serial0 115200 raw -echo; printf 'bootloader\r' > /dev/serial0
# wait for "PACAL entering ROM download mode"
esptool --chip esp32s3 --port /dev/serial0 --baud 921600 --before no-reset --after no-reset write-flash 0x10000 pacal-firmware.bin
esptool --chip esp32s3 --port /dev/serial0 --before no-reset --after watchdog-reset write-mem 0x6000812c 0 0x1
```

The second command clears FORCE_DOWNLOAD_BOOT (bit 0 of 0x6000812C), then
resets with the RTC watchdog. The new app boots without a button. The same
command recovers a board left in download mode. Verify this sequence once on
the bench.

## Flash

Connect the E7 by USB-C (native USB Serial/JTAG), then from
`firmware/rust-stream`:

```sh
cargo run --release
# = espflash flash --monitor --partition-table partitions.csv target/xtensa-esp32s3-espidf/release/pacal-firmware
```

Or flash a prebuilt image: `espflash flash --partition-table partitions.csv
pacal-firmware.elf` (espflash writes the bootloader, partition table and
app), or with esptool the merged `pacal-firmware-merged.bin` at offset 0x0.
If the monitor says "waiting for download", release BOOT and press RESET once.

**Updating a provisioned board:** write only the app at 0x10000. The NVS
partition (0x9000, ssid/pass/token/portmap) is untouched, so nothing needs
re-entering:

```sh
esptool.py --chip esp32s3 --port <port> write_flash 0x10000 pacal-firmware.bin
# 0.2.2 also changed the bootloader (UART console); this keeps NVS too:
esptool.py --chip esp32s3 --port <port> write_flash 0x0 bootloader.bin 0x10000 pacal-firmware.bin
```

The merged image covers 0x0..end of app, including NVS (filled with 0xFF), so
flashing it at 0x0 erases the settings. Only do that on a new board, or
when the bootloader or partition table changed (compare their lines in
`SHA256SUMS`).
Expected boot output: `PACAL READY ... mic power and clocks off`, the PSRAM
size, `CC ADC calibrated`, the configuration, then Wi-Fi/SNTP lines.

## STATUS line

Printed every 10 s while streaming (and by `status`). Fields after the `|`
are maxima over the 10 s since the previous line (the console `status`
command shows them without resetting).

| field | meaning |
|---|---|
| `dma_overflows` | capture restarts because the I2S DMA ring overflowed (the reader was more than 85 ms late) |
| `queue_overflows` | restarts because the block queue was full (processing more than the queue depth behind) |
| `temp_c`, `p_hpa` | BMP388 board temperature (reads above room air once warm) and pressure; `-` if unavailable |
| `uplink` | `ws` (WebSocket streaming) or `post` (HTTPS POST fallback) |
| `ws_conn` / `ws_fail` | WebSocket connections made / failed connection attempts since boot |
| `rtt_ms` | WebSocket round trip from the last timestamped ping (every 10 s) |
| `ring_age_ms` | age of the oldest queued (unacked) packet: the device-side part of the latency |
| `pktms` | packet length (ms) |
| `supply_mode` | `usbc` or `usb-default`: the supply mode whose CC window is in force (latched while capturing, else the configured one) |
| `last_stop` | cause of the latest stop: `stop`, `dma_overflow`, `dma_overflow_at_start` (during the 100 ms mic settling), `queue_full`, `read_error`, `start_error`, `supply_gate` (pre-capture gate or in-capture CC check) |
| `cc_mv` | latest CC range (mV) and where it was measured: `/gate` (pre-capture, 64 samples, all must be in the window), `/capture` (in-capture check, judged by the median), `/idle` (non-gating reading every ~2 s while stopped) |
| `cc_med_mv` | median of that latest CC reading |
| `cc_outliers` | samples outside the window in in-capture checks that passed on the median (Wi-Fi TX dips), since boot |
| `rejected` | packets the server rejected as malformed (HTTP 400/413/422), isolated by halving the batch and dropped; the server's reason is printed |
| `read_gap_max_us` | longest time between two consecutive `native_pdm_read` returns. Normally about 2700 (one 128-frame block at 48 kHz); a stall shows up here. Above ~85 000 the DMA ring overflows |
| `proc_max_us` | longest single processing step: one block's halfband plus at most one encoding step, or one idle encoding step. It must stay well under the queue depth (341 ms) |
| `pkt_decim_us` | per 100 ms packet, avg/max: halfband time for the packet's audio |
| `pkt_encode_us` | per packet, avg/max: Rice coding, all 8 channel steps together |
| `pkt_step_max_us` | longest single channel step |
| `pkt_crc_us` | per packet, avg/max: padding, raw-fallback check, CRC-32, header |
| `pkt_ring_us` | per packet, avg/max: copy into the PSRAM upload ring |
| `proc_load` | processing thread busy time / wall time (core 1). Halfband + encode + CRC + ring per packet, over 100 ms, is the same figure |
| `queue_max` | deepest block-queue fill / capacity (blocks of 2.67 ms) |
| `int_free_kb`, `int_min_kb` | free internal RAM now / lowest since boot |

The reader logs `capture started: epoch N` when the mics are running.
Epochs are numbered by the reader: 0 for the first start since boot, +1 for
every start. A stop that arrives during the restart's supply gate or queue
drain now skips the start: the mics no longer power up briefly. Every stop
also prints `PACAL capture stopped (cause=...) epoch N after T s, N
blocks; this epoch: read_gap_max_us=... queue_max=.../...`, so the
conditions that led to an overflow are on the same line.

## Not verified on hardware

First E7 run (2026-12-01, first build): Wi-Fi WPA3-SAE, TLS, the token,
SNTP and the CC gate (435..450 mV) worked. Two problems showed up and are
fixed in the second build:

- a DMA overflow on every epoch: 8 descriptors, and the reader also ran the
  packetizer;
- HTTP 400 on every upload. The cause was a bit-reader bug in the
  `pacal-proto` Rice decoder (server side). A unary run of 63 ones ending
  exactly at the end of its 64-bit window was shifted by 64, which release
  builds turn into a shift by 0. The halfband start-up step at every epoch
  start produced such runs on real signals, but never in the simulator. The
  server decoder is fixed. The encoder now never writes a run longer than 62
  (same format), so this firmware's packets also parse on an unfixed server.
  The old uplink retried a rejected batch forever, which wedged the ring.

Still unverified: overflow-free capture with the second build, Wi-Fi/TLS
throughput while PDM DMA runs, the CC re-check during capture, PSRAM ring
behaviour, actual compression on real mic noise, current draw with Wi-Fi on
the bench USB-C source (~440 mV CC sense = a 1.5 A Rp; see "What the CC
window means"), and the DMA port mapping.

## Telemetry

Besides the audio, the uplink posts a JSON status object to
`{base}/api/ingest/status` (base = the ingest URL without `/api/ingest`),
with the same bearer token. It posts every 2 s whether or not streaming is
running, and straight after an ERROR/WARN line or a capture stop (at most one
per 250 ms). Posts go between audio posts on the same connection; a failed
one is dropped, never queued behind audio. The console only prints changes
(`PACAL telemetry: posting` / `HTTP 404; dropped`).

Fields:
- `fw` (`0.2.0+<git sha>[-dirty]`), `boot_id`, `uptime_ms`, `run`,
  `capturing`, `stop_reason`, `cmd_ack`, `cmd_result` (remote start/stop);
- `uplink_transport` (`ws` | `post`), `ws_connects`, `ws_failures`,
  `ws_rtt_ms`, `ring_age_ms`, `pkt_ms`;
- `env {temp_c, pressure_pa, age_ms, temp_boot_c, boot_at_ms}` (BMP388), or
  `env: null` if the sensor is missing or failing;
- the STATUS counters: `epoch`, `dma_overflows`, `queue_overflows`,
  `dropped_frames`, `queued`, `sent`, `sent_bytes`, `rejected`, `ring_used`,
  `ring_cap`, `http_last`, `failed_posts`, `sntp`;
- `wifi {connected, rssi, channel, auth, disconnect_reason}`;
- `cc {lo_mv, med_mv, hi_mv, ok, phase: gate|capture|idle, age_ms}`
  (`ok`: all samples in the window at the gate, the median otherwise),
  `cc_window_mv` (the window in force), `supply_mode` and `cc_outliers`;
- `fault_ok`, `heap_free`, `heap_min` (internal), `psram_free`;
- `timing`: `read_gap_max_us`, `proc_max_us`, `proc_busy_us`, `queue_max`,
  `queue_cap`, `queue_internal`, `window_ms`, and `pkt_n` with
  `pkt_{decim,encode,crc,ring}_us_{avg,max}` and `pkt_step_max_us`;
- `log`: the last 16 ERROR/WARN, capture start/stop and Wi-Fi lines, as
  `{seq, ms, level, msg}`. `seq` is per boot.

It never contains the token, the Wi-Fi password or the SSID. While idle, the
main loop takes a non-gating 16-sample CC reading every ~2 s so the supply
voltage stays live. That reading never starts or stops anything.

## 48 kHz capture (0.4.x, experimental)

The design assumes 48 kHz: harmonics above 10 kHz matter for localization
(a warbler's 2nd harmonic is 10.5-13.5 kHz). `set decim 1` (reboot)
streams 48 kHz with no halfband. The 0.4.x builds make that affordable
and measurable. 24 kHz (`decim 2`) is unchanged.

**Measurement hooks** (console; not saved, gone after a reboot):
- `test noise <peak>`: the processor replaces the mic audio with uniform
  noise of that peak amplitude. This is the worst case for the coder and the
  radio (broadband, ~14 bits/sample at peak 12000). Generation time is
  excluded from `proc_load` and shown as `test_gen_us`.
- `encoder fast|dual|ref`: Rice coder for new packets. All three produce
  the same bytes:
  - `fast`: the device coder (`rust-logic/src/fastenc.rs`);
  - `dual`: channels 4-7 of every packet on a core-0 helper (priority 11),
    spliced bit-exactly;
  - `ref`: pacal-proto's reference coder.
- `bench`: coder (ref vs fast, internal RAM vs PSRAM input) and halfband
  timing on the device, per 100 ms of audio.
- STATUS adds `up_kBps` (upload rate over the window), `encoder`,
  `helper_load`, `test_noise` and `test_gen_us`; telemetry adds
  `test_noise_peak` and `encoder`.

**Fast Rice coder:** byte-identical to pacal-proto's (host tests on >100
cases, plus split/splice tests). It uses 32-bit sums, a fused residual,
zig-zag and partition-statistics pass, and a 32-bit word bit writer. On the
host it is 2.5x faster than the reference. With the `iram` feature of
`pacal-fw-logic` its main loop sits in IRAM: the instruction cache is 16 kB,
shared with Wi-Fi/TLS on core 0, and misses go to DIO flash.

**Build variants:**

| version | what | sdkconfig |
|---|---|---|
| 0.4.0 | hooks + fast coder | default |
| 0.4.1 | + coder in IRAM | default |
| 0.4.2 | + execute from PSRAM, PSRAM 80 MHz | + `sdkconfig.perf48` |
| 0.4.3 | + TCP window scaling, 112 kB send buffer | + `sdkconfig.wnd48` |
| 0.4.4 | 0.4.1 + `encoder dual` | default |
| 0.4.5 | 0.4.4 + perf48 + wnd48 | + both |

All are app-only (NVS kept). The perf variants are built in their own
target directory with
`ESP_IDF_SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.perf48[;sdkconfig.wnd48]"`.
0.4.6 = 0.4.5 + lwIP's tcpip thread pinned to core 0
(`CONFIG_LWIP_TCPIP_TASK_AFFINITY_CPU0`, in `sdkconfig.perf48`).
0.4.2-0.4.5 were built but not flashed; 0.4.6 contains all of them.

**Measurements on the E7** (2026-12-04; quiet room; supply usb-default; 20
ms packets; WebSocket; STATUS medians per phase; packet age from the
server's `latency` lines; `test noise` = uniform noise of that peak on all
8 channels):

| build, rate, encoder | input | proc_load | Rice code per packet | up (needed) | result |
|---|---|---|---|---|---|
| 0.3.3, 24 kHz | quiet | 63 % | 7.0 ms + halfband 4.6 ms | ~68 kB/s | stable; packet age p50 ~135 ms |
| 0.4.0, 48 kHz, `ref` | quiet | 97 % | 17.3 ms | 158 kB/s | **not viable**: queue_full every ~8 s |
| 0.4.0, 48 kHz, `fast` | quiet | 53 % (max 84) | 7.6 ms | 171 kB/s | stable 5.5 min; age p50 90 / p90 101 ms |
| 0.4.0, 48 kHz, `fast` | noise 12000 | 65-83 % | 9.8 ms | ~300 of 721 kB/s | **not viable**: queue_full, WS send timeouts, ring full |
| 0.4.1, 48 kHz, `fast` | quiet | 46 % (max 54) | 6.5 ms | 170 kB/s | stable; age p50 117 ms |
| 0.4.1, 48 kHz, `fast` | noise 12000 | 64 % (max 72) | 9.0 ms | 187 of 721 kB/s | CPU ok, uplink far short: ring 19-30 s behind, frames dropped |
| **0.4.6, 48 kHz, `fast`** | quiet | **31 %** (max 33) | 5.4 ms | 166 kB/s | stable; proc_max 2.8 ms, queue_max 3; age p50 81 / p90 93 ms |
| 0.4.6, 48 kHz, `dual` | quiet | 23 % + helper 15 % on core 0 | 3.4 ms on core 1 | 164 kB/s | stable; age p50 78 ms; internal heap min 27 kB (fast: 40) |
| 0.4.6, 48 kHz, `dual` | noise 50 | 25 % | 3.1 ms | 341 kB/s | keeps up; age p50 80 ms |
| 0.4.6, 48 kHz, `dual` | noise 300 | 33 % | 3.6 ms | 471 kB/s | keeps up; age p50 110 ms |
| 0.4.6, 48 kHz, `dual` | noise 3000 | 38 % | 3.7 ms | 557 of ~600 kB/s | short: ring 4-6 s behind, 56 k frames dropped in 60 s |
| 0.4.6, 48 kHz, `dual` | noise 12000 | 42 % | 3.9 ms | 582 of 721 kB/s | short: ring full (6.6 s), ~8 % of frames dropped |
| 0.4.6, 48 kHz, `fast` | noise 12000 | 48 % | 6.9 ms | 703-721 of 721 kB/s | almost: backlog drained 6.4 -> 3.5 s in 2 min, but dips to ~610 kB/s every ~30 s drop ~2 % of frames |
| 0.4.6, 24 kHz, `fast` | quiet | 31 % | 2.5 ms + halfband 3.4 ms | 45 kB/s | stable; age p50 106 ms |
| 0.4.6, 24 kHz, `fast` | noise 12000 | 38 % | 3.2 ms + halfband 3.6 ms | 350 kB/s | keeps up; age p50 110 ms |

All phases: dma_overflows 0, queue_overflows 0; recovery after the noise
was immediate (ring back to ~150 ms within 10 s). Under heavy traffic `dual`
moves less data than `fast`: its helper runs on core 0 with Wi-Fi, lwIP
and TLS, which need that core at 500+ kB/s. So `fast` is the better
default; `dual` only helps when core 1 is short of time, which it is not
on 0.4.6.

`bench` on core 0, per 100 ms at 48 kHz (min of 5 runs):

| input | 0.4.0 ref / fast | 0.4.1 ref / fast | 0.4.6 ref / fast |
|---|---|---|---|
| quiet, internal RAM | 107 / 25 ms | 56 / 23.2 ms | 53.8 / 21.8 ms |
| quiet, PSRAM | 147 / 37 ms | 118 / 40 ms | 62.5 / 24.1 ms |
| loud, internal RAM | 119 / 35 ms | 102 / 28 ms | 59.7 / 24.8 ms |
| loud, PSRAM | 134 / 51 ms | 130 / 39 ms | 62.4 / 26.4 ms |
| halfband (PSRAM) | 40 ms | 38.6 ms | 21.5 ms |

Loud noise needs ~721 kB/s of uplink at 48 kHz (~350 kB/s at 24 kHz).
`bench` takes its internal-RAM buffers from the internal heap; on 0.4.6
`int_min_kb` fell to 10 kB during it, so run it only for measurements.

**What 0.4.6 changes:** executing from PSRAM (XIP) with PSRAM at 80 MHz
roughly halves code-fetch stalls on both cores (bench, `pkt_decim_us`
1.2 -> 0.44 ms); TCP window scaling with a 112 kB send buffer lifts the
uplink from ~190-300 to ~710 kB/s at a ~90 ms RTT; lwIP's thread is
pinned to core 0. The 0.4.6 app runs on the existing bootloader (c9a10920,
since 0.2.2). The published merged image uses that bootloader, not the
one built with the perf sdkconfig (6fb4079b, never run on the E7).

**Recommendation:** 0.4.6 at 48 kHz (`set decim 1`, reboot), encoder
`fast` (the default after every boot). Quiet and realistic loud audio
(broadband noise up to a few hundred counts peak, ~470 kB/s) stream
without loss and with lower latency than 0.3.3 at 24 kHz. Only
full-scale broadband noise on all channels (~721 kB/s) is at the radio's
limit, with brief drops and a seconds-long backlog. 24 kHz still works
on 0.4.6 (`set decim 2`, reboot).

**Images:** 0.4.6 is served from the app's `/firmware/` (app
`c6535d4b9d38…`, merged with bootloader c9a10920 `9d8fca1e80c7…`; full sums
in `SHA256SUMS`). Every 0.4.x build is in the scratch `firmware-images/v0.4.x`
folders, and 0.3.3 is in `v0.3.3` for rollback (app-only: `write_flash 0x10000
pacal-firmware.bin`).

**Levels:** the odd channels (1, 3, 5, 7) show a peak of about -43 dBFS in
every `levels` message at both 24 and 48 kHz, while their AC RMS matches
the even channels. The server's peak is not DC-removed, so this looks
like a fixed offset of ~236 counts on those channels. It is not new at
48 kHz.

## Temperature and pressure: onboard BMP388 (0.3.1)

The speed of sound changes ~0.17 %/C, and the solved array scales with it.
Calibration used a hand-entered room temperature, often the 21 C default.
The controller's BMP388 is U24 at I2C 0x77 (SDA GPIO1, SCL GPIO2, external
pull-ups, 100 kHz; CHIP_ID 0x50 confirmed by `bringup/controller`).

- **Driver** (`src/env.rs`; the compensation in `rust-logic/src/bmp388.rs`):
  - Reads the 21 NVM calibration bytes once and uses the datasheet's
    floating-point compensation, the same as Bosch BMP3_SensorAPI with
    `BMP3_FLOAT_COMPENSATION`, with its clamps.
  - Host test: it matches Bosch's independent 64-bit integer path within
    0.01 C and 0.02 Pa over 615 temperature/pressure points.
  - Settings: pressure x8 / temperature x2 oversampling, IIR coefficient 3,
    normal mode at 1.5 Hz (a measurement takes ~21 ms).
  - Read once a second from the main loop on core 0, never from the capture
    threads; a read is a 7-byte I2C transfer, < 1 ms.
  - It uses esp-idf-hal's I2C driver (ESP-IDF's legacy driver). The legacy
    driver's object is linked into the firmware anyway, and its start-up
    check aborts the boot if the new `i2c_master` driver is linked as well.
- **Boot reading:** one forced measurement right after reset, before Wi-Fi
  starts, reported as `temp_boot_c` (and `boot_at_ms`). Normal mode follows.
- **No correction in firmware.** The board warms the sensor; the server
  holds a calibratable offset and can model the warm-up from `uptime_ms`.
- **Missing or failed sensor:** logged once (`BMP388 not available ...`,
  or after 5 failed reads in a row); telemetry then has `env: null` and
  STATUS `temp_c=- p_hpa=-`.
- **Reporting:**
  - telemetry: `env {temp_c, pressure_pa, age_ms, temp_boot_c, boot_at_ms}`
    plus top-level `uptime_ms`;
  - STATUS: `temp_c=` and `p_hpa=`;
  - console: `env`.

**Where the sensor sits** (`cad/native/controller-E7/mic-controller.kicad_pcb`):
- **Board:** 90 x 94 mm, four layers.
- **Position:** U24 is at (56, 59) mm, near the middle of the board, about
  34 mm from the nearest board edge.
- **Heat sources:**

| part | position | distance from U24 |
|---|---|---|
| ESP32-S3-WROOM-1 (U5), body x 36..54, y -4.6..21 | top edge | ~38 mm to the nearest point of the module, ~52 mm to its centre |
| 3.3 V buck AP63203 (U2) | (44, 68) | 15.0 mm |
| buck inductor L1 | (50, 70) | 12.5 mm |
| TPS2553 mic power switch (U4) | (43, 83) | 27 mm |
| TPS7A20 mic LDO (U31) | (43, 90) | 34 mm |
| PDM clock buffers SN74AUC1G125 (U39, U38) | | 4.1 / 5.0 mm (low power) |
| 100 nF decoupling caps C46/C47 | | 2.4..2.8 mm |

- **Thermal isolation: none.**
  - No slots or cut-outs: no Edge.Cuts item within 15 mm.
  - No keep-out around it (the board's keep-outs are at the antenna).
  - Solid GND planes on In1 and In2 and a GND pour on B.Cu run under the
    sensor. F.Cu GND pour comes within 0.4 mm. Pads use the default
    thermal reliefs.
  - So the sensor sits on copper planes that also spread the heat of the
    ESP32 (Wi-Fi TX) and the buck converter. Expect it to read several
    degrees above room air once warm, rising over minutes after boot.
  - The 15 mm to the buck converter matters more than the 38 mm to the
    module. Compare the boot reading and the warm reading with a reference
    thermometer to set the server's offset.

## Uplink transport (0.3.0)

The aim is lower end-to-end latency. With 0.2.x the ring held 2..7 packets
of 100 ms, there were ~4.6 batched POSTs/s, and the phone's level bars lagged
1..2 s. The targets are ~100..200 ms for the levels and 250..400 ms for chirp
placement.

**Packets:** `set pktms 20|50|100` sets the length (default **20 ms** = 480
frames at 24 kHz); it applies after a reboot.
- The wire format is unchanged (PAC1, `frames` in the header).
- Rice partitions are still 256 samples. A 20 ms channel is 1.9 partitions,
  and the whole stream is ~2 % bigger than with 100 ms packets (mostly the
  64-byte header; host test).
- The coder does about one 2400-sample channel's worth of work per step,
  i.e. 5 channels per step at 20 ms. A packet is done in 3 steps (5 + 3
  channels, then CRC/emit), inside the 7.5 DMA blocks before the next one
  completes. 50 ms takes 5 steps, 100 ms 9, so `proc_max_us` stays where
  0.2.x had it.
- The ring is 4 MB of PSRAM in slots sized for a raw packet: 541 x 7.7 kB at
  20 ms, ~10 s of audio.

**WebSocket** (`wss://{host}/api/ingest/ws`, derived from the ingest URL;
`Authorization: Bearer <token>` on the upgrade; TLS with the CA bundle;
component `espressif/esp_websocket_client` 1.4.0 from the ESP registry,
pinned in `components_esp32s3.lock`):
- Device to server, **binary** frames: one PAC1 packet each, sent as soon
  as it is encoded. The uplink polls the ring every 5 ms.
- Device to server, **text** frames: the telemetry JSON (the same body as
  `/api/ingest/status`, including `cmd_ack`), every 2 s and on events.
- Server to device, text:
  - `{"t":"ack","boot_id":u32,"epoch":u32,"end_frame":u64}` (at least every
    250 ms while data flows) frees ring slots through the newest queued
    packet of that boot/epoch ending at or before `end_frame`, and everything
    queued before it (sent earlier on the same, ordered connection).
    `end_frame` may jump over rejected packets.
  - `{"t":"cmd","id":u64,"name":"start"|"stop"}` runs start/stop exactly as
    the telemetry-response commands do: same dedupe by id, acked through
    `cmd_ack`, telemetry sent soon after.
  - `{"t":"reject","boot_id":..,"epoch":..,"first_frame":..,"reason":".."}`
    drops that packet from the ring (never resent) and counts it in
    `rejected`.
- Unacked packets stay in the ring. After a reconnect everything unacked is
  sent again from the oldest; the server de-duplicates by frame index.
- **TCP_NODELAY (0.3.3).** esp_websocket_client never sets it, so Nagle
  could hold each ~0.9 kB 20 ms frame until the peer's (delayed) ACK.
  - **WebSocket:** the firmware builds the client's transport itself (SSL
    or TCP + WS, configured exactly as esp_websocket_client 1.4.0 does), so
    the socket is reachable. It passes the transport as `ext_transport`,
    sets `TCP_NODELAY` once connected (every connection is a new client and
    socket) and reads it back. The log line is `uplink: TCP_NODELAY on
    (WebSocket, fd N)`, or why it could not be set.
  - **HTTPS POST fallback:** esp_http_client keeps its socket private, so
    after each request NODELAY is set on any TCP socket that lacks it (the
    uplink's are the only TCP sockets in this firmware): `uplink:
    TCP_NODELAY on (HTTPS POST, fd N)`.
  - lwIP send buffer and window stay at 64 kB.
- Keep-alive: the client pings every 10 s and drops the connection with no
  pong for 30 s. The uplink also sends a timestamped ping every 10 s; its
  pong gives `ws_rtt_ms`.
- Reconnect: 1 s after a drop, then backoff 1, 2 s. After **3 failed
  attempts in a row** it falls back to the HTTPS POST uplink and telemetry
  of 0.2.x (commands in the status response), and retries the WebSocket
  every 60 s. The console logs which transport is in use (`uplink:
  WebSocket connected ...`, `... using HTTPS POST ...`). STATUS and
  telemetry show `uplink_transport`, `ws_connects` and `ws_failures`.
- `ring_age_ms` is the age of the oldest unacked packet. Packet headers
  carry SNTP `unix_us`, so the server can also compute packet age itself.

## Remote start/stop (0.2.5)

The web app can start and stop capture. The command rides on the telemetry
POST, so there is no extra connection or listener on the device.

- **Server to device:** the `/api/ingest/status` response is
  `{"ok":true,"server_us":...}`. If a command is pending it also carries
  `"cmd":{"id":<u64>,"name":"start"|"stop"}`. `id` is the server's wall-clock
  ms, monotonic across server restarts.
- **Device to server:** every telemetry body has `cmd_ack` (the id of the
  last command handled this boot, 0 if none). After a command it also has
  `cmd_result`: `"ok"` when run, `"unknown command"` for other names.
- **Running a command:**
  - The device runs a command once, when its id is above the last one it
    handled.
  - `start` is exactly the console `start`: `cc_stop` cleared, run
    requested. The supply gate, the CC checks and /FAULT still apply; if the
    gate refuses, that shows as the normal ERROR and `stop_reason`.
  - `stop` is exactly the console `stop`.
  - Unknown names are acked and not run.
  - Each command logs `PACAL remote <name> (id N) from server` and asks for
    the next telemetry post right away (>= 250 ms after the previous one).
    The ack and the new run state reach the UI quickly; the normal 2 s
    telemetry rate is unchanged, so a command lands within ~2 s.
- **Robustness:**
  - The response is parsed with a small strict JSON reader
    (`rust-logic/src/remote.rs`): at most 512 bytes, depth limit 8.
  - Anything malformed is ignored without a panic. The host tests cover
    truncations, bad numbers and ids, deep nesting and 20,000 random inputs.
- **Security:**
  - Commands are only taken from the HTTPS response of the configured server
    (certificate checked against the ESP-IDF CA bundle). If the URL is not
    `https://`, commands are ignored.
  - Only `start` and `stop` exist; no other console command is reachable
    remotely.
- **State:** the last handled id is kept in RAM only. After a reboot it is
  0, so a command the server still holds (it expires them after 30 s) runs
  once more. The server should drop a command once it sees
  `cmd_ack >= id` for the current `boot_id`.

## Build record

**Eleventh build, 2026-12-02 (firmware 0.3.3, `0.3.3+db45548-dirty`):**
TCP_NODELAY on the uplink sockets (WebSocket through our own
`ext_transport`; HTTPS POST by socket scan); nothing else changed. Same
build script, no warnings. Host tests pass: rust-logic 28, proto 15,
`firmware/tests/run.sh`. App image 1,425,136 bytes, image_info valid.
Bootloader and partition table are byte-identical to 0.2.2..0.3.2.

| file | offset | sha256 |
|---|---|---|
| `pacal-firmware.bin` | 0x10000 | `73d18f41cef3…` |
| `bootloader.bin` | 0x0 | `c9a10920370a…` (same as 0.2.2) |
| `partitions.bin` | 0x8000 | `73c0b5c3e5fc…` (unchanged) |
| `pacal-firmware-merged.bin` | 0x0 | `647f98bf72ca…` (erases NVS) |
| `pacal-firmware.elf` | | `d72f820df88a…` |

0.3.2 images: `/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/v0.3.2/`.

**Tenth build, 2026-12-02 (firmware 0.3.2, `0.3.2+db45548-dirty`):**
- Wi-Fi connect: event-driven attempts, fast retries, deauthentication
  before software restarts, PMF capable / SAE PWE both, time-to-connect
  logging;
- `set wifips none|min`, re-applied on every connect.

Same build script, no warnings. Host tests pass: rust-logic 28 (`wifips`
parsing added), proto 15, `firmware/tests/run.sh`. App image 1,422,464
bytes, image_info valid. Bootloader and partition table are byte-identical
to 0.2.2..0.3.1, so updating with the app alone is enough.

| file | offset | sha256 |
|---|---|---|
| `pacal-firmware.bin` | 0x10000 | `482b8e130a40…` |
| `bootloader.bin` | 0x0 | `c9a10920370a…` (same as 0.2.2) |
| `partitions.bin` | 0x8000 | `73c0b5c3e5fc…` (unchanged) |
| `pacal-firmware-merged.bin` | 0x0 | `119a1504c986…` (erases NVS) |
| `pacal-firmware.elf` | | `a21de4119175…` |

0.3.1 images: `/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/v0.3.1/`.

**Ninth build, 2026-12-02 (firmware 0.3.1, `0.3.1+db45548-dirty`):** adds
the BMP388 (temperature, pressure, boot reading; `env` in telemetry,
STATUS and the console) on top of 0.3.0. Same build script, no warnings.
Only the legacy I2C driver is linked (`i2c_driver_install`, no
`i2c_acquire_bus_handle`), so the legacy driver's conflict check passes at
boot. Host tests pass: rust-logic 28 (new: BMP388 NVM parsing, float vs
Bosch integer compensation, clamps, register settings, JSON null/float,
`env`), proto 15, `firmware/tests/run.sh`. App image 1,424,336 bytes,
image_info valid. Bootloader and partition table are byte-identical to
0.2.2..0.3.0.

| file | offset | sha256 |
|---|---|---|
| `pacal-firmware.bin` | 0x10000 | `2c0b2fb23fdf…` |
| `bootloader.bin` | 0x0 | `c9a10920370a…` (same as 0.2.2) |
| `partitions.bin` | 0x8000 | `73c0b5c3e5fc…` (unchanged) |
| `pacal-firmware-merged.bin` | 0x0 | `fadf4e7bf7f9…` (erases NVS) |
| `pacal-firmware.elf` | | `8c319fea8abd…` |

0.3.0 images: `/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/v0.3.0/`.

**Eighth build, 2026-12-02 (firmware 0.3.0, `0.3.0+db45548-dirty`):**
- WebSocket streaming uplink with acks, resend, reject, commands and a POST
  fallback;
- `set pktms` (default 20 ms) with adaptive encoding steps;
- ring slots sized by packet length;
- latency fields (`uplink_transport`, `ws_*`, `ring_age_ms`).

New dependency: `espressif/esp_websocket_client` 1.4.0 (ESP component
registry; downloaded at build time into the esp-idf-sys out dir;
`components_esp32s3.lock` belongs in the repo).

Same build script, no warnings. Host tests pass: rust-logic 24 (new: ring
ack/resend/reject, 480-frame packets, WebSocket message parsing, `pktms`),
proto 15, `firmware/tests/run.sh`. App image 1,404,288 bytes, image_info
valid. Bootloader and partition table are byte-identical to 0.2.2..0.2.5, so
updating with the app alone is enough (the app still fits the 3 MB factory
partition).

| file | offset | sha256 |
|---|---|---|
| `pacal-firmware.bin` | 0x10000 | `5e3c0dea3b4b…` |
| `bootloader.bin` | 0x0 | `c9a10920370a…` (same as 0.2.2) |
| `partitions.bin` | 0x8000 | `73c0b5c3e5fc…` (unchanged) |
| `pacal-firmware-merged.bin` | 0x0 | `a42c167dc4c6…` (erases NVS) |
| `pacal-firmware.elf` | | `d973492c5896…` |

0.2.5 images: `/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/v0.2.5/`.

**Seventh build, 2026-12-02 (firmware 0.2.5, `0.2.5+db45548-dirty`):**
- remote start/stop from the web app through the telemetry response
  (`cmd` / `cmd_ack` / `cmd_result`, see "Remote start/stop");
- console `start`/`stop` and remote commands share one code path.

Same build script, no warnings. Host tests pass: rust-logic 19 (3 new remote
tests, also run in debug with overflow checks), proto 15,
`firmware/tests/run.sh`. App image 1,376,816 bytes, image_info valid.
Bootloader and partition table are byte-identical to 0.2.2..0.2.4, so
updating with the app alone is enough.

| file | offset | sha256 |
|---|---|---|
| `pacal-firmware.bin` | 0x10000 | `79d61a1c05b3…` |
| `bootloader.bin` | 0x0 | `c9a10920370a…` (same as 0.2.2) |
| `partitions.bin` | 0x8000 | `73c0b5c3e5fc…` (unchanged) |
| `pacal-firmware-merged.bin` | 0x0 | `f80a56e98df4…` (erases NVS) |
| `pacal-firmware.elf` | | `0e8e2b79bb46…` |

0.2.4 images: `/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/v0.2.4/`.

**Sixth build, 2026-12-02 (firmware 0.2.4, `0.2.4+a123f24-dirty`):**

0.2.3 on the E7 on the Pi's USB-A port with `supply usb-default` streamed
continuously:
- epoch 0 for 95 s+, no DMA or queue overflows;
- queue_max <= 26/128, proc_load 65..70 %, proc_max ~11..13 ms;
- 10 packets/s at the server.

About a quarter of the in-capture CC checks failed attempt 1 on a single dip.

0.2.4 judges the in-capture check by the median of its 16 samples. It adds
`cc_med_mv` / `med_mv` and the `cc_outliers` counter. The gate and `/FAULT`
are unchanged (strict).

Same build script, no warnings. Host tests pass: rust-logic 16 (3 new CC
tests), proto 15, `firmware/tests/run.sh`. App image 1,370,992 bytes,
image_info valid. Bootloader and partition table are byte-identical to
0.2.2/0.2.3, so updating with the app alone is enough.

| file | offset | sha256 |
|---|---|---|
| `pacal-firmware.bin` | 0x10000 | `e3a91091cc14…` |
| `bootloader.bin` | 0x0 | `c9a10920370a…` (same as 0.2.2) |
| `partitions.bin` | 0x8000 | `73c0b5c3e5fc…` (unchanged) |
| `pacal-firmware-merged.bin` | 0x0 | `0bba058f2e33…` (erases NVS) |
| `pacal-firmware.elf` | | `4d5a7cb6ea51…` |

0.2.3 images: `/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/v0.2.3/`.

**Fifth build, 2026-12-02 (firmware 0.2.3, `0.2.3+a123f24-dirty`):** adds
the opt-in `supply` mode (usb-default: CC gate 150..1000 mV) for running on
the Pi's USB-A port. Same build script, no warnings. Host tests pass:
rust-logic 13, proto 15, `firmware/tests/run.sh`. image_info valid.
Bootloader and partition table are byte-identical to 0.2.2, so updating with
the app alone is enough.

| file | offset | sha256 |
|---|---|---|
| `pacal-firmware.bin` | 0x10000 | `9e994ebb3f6e…` |
| `bootloader.bin` | 0x0 | `c9a10920370a…` (same as 0.2.2) |
| `partitions.bin` | 0x8000 | `73c0b5c3e5fc…` (unchanged) |
| `pacal-firmware-merged.bin` | 0x0 | `7b79b1d63f2b…` (erases NVS) |
| `pacal-firmware.elf` | | `92eb69d54de7…` |

0.2.2 images: `/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/v0.2.2/`.

**Fourth build, 2026-12-02 (firmware 0.2.2, `0.2.2+a123f24-dirty`):**
- UART0 + USB-Serial-JTAG console, with input from both;
- the `bootloader` command;
- secrets masked as "(set, N chars)"; console errors don't echo possible
  secrets and stay out of telemetry;
- README corrections on the CC window.

The generated sdkconfig has `CONFIG_ESP_CONSOLE_UART_DEFAULT`, UART0 at
115200 and `CONFIG_ESP_CONSOLE_SECONDARY_USB_SERIAL_JTAG`. Built with
`/root/scratch/build-fw.sh`, no warnings. Host tests pass: rust-logic 13,
proto 15, and `firmware/tests/run.sh`. The app image is 1,365,392 bytes;
image_info: checksum and hash valid.

**The bootloader changed** (its console is now UART0 + USB). The partition
table did not.
- Writing the new `bootloader.bin` at 0x0 together with the app at 0x10000
  keeps NVS. Both are outside 0x9000..0xEFFF.
- With the app alone, the old bootloader keeps printing its own few lines to
  USB only. Everything else works the same.

| file | offset | sha256 |
|---|---|---|
| `pacal-firmware-merged.bin` | 0x0 | `4389a8b76400…` (erases NVS) |
| `bootloader.bin` | 0x0 | `c9a10920370a…` (new: UART console) |
| `partitions.bin` | 0x8000 | `73c0b5c3e5fc…` (unchanged) |
| `pacal-firmware.bin` | 0x10000 | `d20d29569521…` |
| `pacal-firmware.elf` | | `bb45cd9d3c3b…` |

0.2.1 images: `/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/v0.2.1/`.

**Third build, 2026-12-01 (firmware 0.2.1, `0.2.1+a123f24-dirty`):**

0.2.0 on the E7: the reader was fixed (read_gap_max_us ~2900, no DMA
overflows), but every epoch ended `queue_full`: proc_max_us 72.6 ms against
a 74 ms queue of 28 internal blocks, proc_load 55%.

0.2.1 changes:
- the queue is 128 PSRAM blocks;
- pipelined per-channel encoding;
- internal per-channel scratch;
- modulo-free halfband and a single-pass Rice coder (both bit-exact);
- the per-packet timing breakdown;
- the reader numbers and logs epochs, and re-checks `run` before starting.

Host benchmark (x86, 30 s of MEMS-like audio, per 100 ms packet):

| | halfband | coding | max single call |
|---|---|---|---|
| 0.2.0 | 326 us | 332 us (whole-packet build) | 296 us at p99.9 (the build block) |
| 0.2.1 | 194 us | 214 us encode + 37 us CRC/ring | 70 us at p99.9, 96 us max |

A 5-minute virtual-time soak used the 0.2.0 device spike for calibration:
72.6 ms on the E7 = x195 the host cost. It replays per-block costs against
blocks arriving every 2.67 ms. 0.2.0 overflows its 28-block queue, as on the
device. At x195, 0.2.1 peaks at 27/128 blocks with no overflow, max block
19 ms, load 79%; at x137, 14/128 and 55%. It overflows only at x293
(load 118%). The device load figure is the open question; `pkt_*_us` in
STATUS will show it.

Same toolchain and build command, no warnings. The calibration workspace
(server, sim) still compiles against the changed proto. Decoder and
packet format are unchanged; encoder and halfband output are bit-identical,
so the server needs no redeploy.

| file | offset | sha256 |
|---|---|---|
| `pacal-firmware-merged.bin` | 0x0 | `d2435e0b9281…` |
| `bootloader.bin` | 0x0 | `13cdc18f5910…` (unchanged) |
| `partitions.bin` | 0x8000 | `73c0b5c3e5fc…` (unchanged) |
| `pacal-firmware.bin` | 0x10000 | `8dc41c201093…` |
| `pacal-firmware.elf` | | `4b69b494f399…` |

0.2.0 images: `/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/v0.2.0/`.

**Second build, 2026-12-01 (firmware 0.2.0, `0.2.0+a123f24-dirty`):**
- capture split into reader and processor threads with the internal-RAM
  block queue;
- 32 DMA descriptors;
- STATUS timing fields;
- CC re-check with retries;
- uplink: 400 isolation and response-body logging;
- telemetry posts;
- Wi-Fi RAM storage, disconnect reasons and `scan`;
- the Rice encoder quotient cap (`calibration/proto`).

Built with the same toolchain as the first build (`ESP_IDF_TOOLS_INSTALL_DIR=custom:` pointing at the
existing ESP-IDF v5.5.1 install), `cargo build --release -j 2`: no
warnings. Peak VM memory use ~2.3 GB of 3.9.

Checks:
- `native_pdm_start` stores `dma_desc_num = 32` and `dma_frame_num = 512`
  (disassembly).
- `firmware/tests/run.sh` passes.
- Host tests pass:
  - `rust-logic`: 12 tests, including the device framing test (epochs cut
    short after 0..12 000 frames, batched as the uplink does, through
    `parse_all`), the 400-isolation, block-queue and telemetry-JSON tests;
  - `calibration/proto`: 13 tests, including the decoder regression.
- App image 1,336,368 bytes. esptool `image_info`: checksum and validation
  hash valid.
- Bootloader and partition table are byte-identical to the first build, so
  updating with the app alone is enough.

| file | offset | sha256 |
|---|---|---|
| `pacal-firmware-merged.bin` (bootloader + partitions + app) | 0x0 | `6c059e26d76d…` |
| `bootloader.bin` | 0x0 | `13cdc18f5910…` (unchanged) |
| `partitions.bin` (from `partitions.csv`) | 0x8000 | `73c0b5c3e5fc…` (unchanged) |
| `pacal-firmware.bin` | 0x10000 | `a302c06b98d2…` |
| `pacal-firmware.elf` | | `2c1b60cfdf2b…` |

The first build's images are kept in
`/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/v0.1.0-build1/`.

**First build:** built on the agent VM, 2026-12-01: espup 0.19.0 (Xtensa Rust toolchain
`esp`, rustc fork of 1.100), esp-idf-svc 0.54.2 / esp-idf-hal 0.48.0 /
esp-idf-sys 0.39.0, ESP-IDF v5.5.1 (xtensa-esp-elf GCC from IDF's own tool
install), `cargo build --release -j 2`. No warnings. Checked in the output:

- `native_pdm_start/read/stop` linked from the C component;
  `on_receive_overflow` placed in IRAM (0x4037xxxx);
- generated sdkconfig has octal PSRAM, USB Serial/JTAG console, 16 MB flash,
  240 MHz, `CONFIG_I2S_ISR_IRAM_SAFE`, CA bundle, 64 kB TCP buffers;
- app image 1,285,200 bytes (fits the 3 MB factory partition and the 1.5 MB
  built-in large-app table), esptool `image_info`: checksum and validation
  hash valid.

Images (not in the repo; also served by the app):

| file | offset | sha256 |
|---|---|---|
| `pacal-firmware-merged.bin` (bootloader + partitions + app) | 0x0 | `aa1daac7e976…` |
| `bootloader.bin` | 0x0 | `13cdc18f5910…` |
| `partitions.bin` (from `partitions.csv`) | 0x8000 | `73c0b5c3e5fc…` |
| `pacal-firmware.bin` | 0x10000 | `ff4a3f40d7e4…` |

Download the current images from `https://phasedarray-cal.east.colewinstanley.com/firmware/<file>`
(full sums in `/firmware/SHA256SUMS`) or `/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/`,
then e.g. `esptool.py --chip esp32s3 write_flash 0x10000 pacal-firmware.bin` (keeps
the settings) or `write_flash 0x0 pacal-firmware-merged.bin` (new board; erases them).

Gotcha found while building: embuild derives the cargo "workspace" from the
target dir, so with `CARGO_TARGET_DIR` outside the crate it silently ignored
`[package.metadata.esp-idf-sys]` (no extra component, no sdkconfig.defaults).
`.cargo/config.toml` now sets `CARGO_WORKSPACE_DIR` and
`ESP_IDF_SDKCONFIG_DEFAULTS` explicitly.
