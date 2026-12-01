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
  readings all lie in the 380..1000 mV bench window and /FAULT is high (the
  same check as `bringup/capture`). While capturing, CC is re-checked every
  5 s (16 samples) and streaming stops if it leaves the window; /FAULT is
  checked by the C driver on every read. Power defaults off at boot; streaming
  starts only on `start`, a short BOOT press, or `set autostart 1`.
- **Signal path:** `native_pdm_read` (128 frames per DMA descriptor) ->
  shared `pacal-proto` halfband 48 -> 24 kHz -> 100 ms packets, lossless
  Rice coding -> 4 MB PSRAM ring (100 slots, 10 s) -> uploader. All of that
  logic is in `../rust-logic` (`pacal-fw-logic`) and `calibration/proto`, and
  is host-tested; the simulator runs the same code.
- **Tasks:** capture on core 1 (priority 20); uploader (priority 10), Wi-Fi +
  SNTP (8) and the console/BOOT/CC loop on core 0.
- **Timing metadata:** per packet the frame counter (monotonic within a
  capture epoch), `esp_timer` us and SNTP unix us at the DMA read that
  completed it, a SYNCED flag, cumulative dropped frames (ring full, packet
  marked GAP_BEFORE), DMA-overflow restarts (new epoch, EPOCH_START).
- **Bandwidth:** 24 kHz x 8 x 16 bit = 3.07 Mbit/s raw, ~0.75 Mbit/s after
  coding in simulation (real noise floors compress less). Requests carry up
  to 1.6 s of packets on a keep-alive TLS connection; a batch is freed only
  after HTTP 200 and retried otherwise.

## Provisioning (runtime, never in the repo)

Open the USB serial console (`espflash monitor`, 115200 is nominal on USB
Serial/JTAG) and type:

```
set ssid <Wi-Fi name>          (spaces allowed)
set pass <Wi-Fi password>      (8..64 chars; 'clear pass' for open networks)
set token <device token>       (web app -> Device tokens -> Create token)
set url https://phasedarray-cal.east.colewinstanley.com/api/ingest   (default; only to change it)
set portmap 0,1,2,3,4,5,6,7    (DMA slot of ports 1A,1B,2A,2B,3A,3B,4A,4B once measured)
set decim 2                    (2 = 24 kHz stream, default; 1 = 48 kHz)
set autostart 0|1
reboot
show | status | start | stop | clear <key> | erase | help
```

Values are stored in NVS namespace `pacal`; `show` prints the password and
token masked (length and last 4 characters). Lines starting `PACAL` are the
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
Expected boot output: `PACAL READY ... mic power and clocks off`, the PSRAM
size, `CC ADC calibrated`, the configuration, then Wi-Fi/SNTP lines.

## Not verified on hardware

Everything here is built and host-tested, not run on an E7: Wi-Fi/TLS
throughput while PDM DMA runs, absence of DMA overflows under network load,
the CC re-check during capture, PSRAM ring behaviour, SNTP stamps, actual
compression on real mic noise, current draw with Wi-Fi on the bench USB
source (~440 mV CC = default USB power), and the DMA port mapping.

## Build record
Built on the agent VM, 2026-12-01: espup 0.19.0 (Xtensa Rust toolchain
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

Download from `https://phasedarray-cal.east.colewinstanley.com/firmware/<file>`
(full sums in `/firmware/SHA256SUMS`) or `/mnt/agent/scratch/phasedarray-calibration-2026-12-01/firmware-images/`,
then e.g. `esptool.py --chip esp32s3 write_flash 0x0 pacal-firmware-merged.bin`.

Gotcha found while building: embuild derives the cargo "workspace" from the
target dir, so with `CARGO_TARGET_DIR` outside the crate it silently ignored
`[package.metadata.esp-idf-sys]` (no extra component, no sdkconfig.defaults).
`.cargo/config.toml` now sets `CARGO_WORKSPACE_DIR` and
`ESP_IDF_SDKCONFIG_DEFAULTS` explicitly.
