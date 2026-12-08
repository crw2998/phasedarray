Calibration streaming firmware (Rust, links this component via FFI): [`rust-stream/`](rust-stream/README.md), host-tested logic in [`rust-logic/`](rust-logic/).

# Native PDM acquisition component

Controller diagnostics are in `../bringup/controller/` (see its `README.txt`). That separate ESP-IDF application checks PSRAM, USB CC sensing and BMP388 identity. Microphone power defaults off; stage 2 adds a guarded 60-second rail test requested with BOOT. Clocks remain disabled and PDM capture is not yet integrated.

Five-second capture followed by a CRC-verified eight-channel microSD WAV save is in `../bringup/sd_capture/` (see its `README.txt`). That image writes after acquisition stops; simultaneous acquisition and SD writing remain separate work.

The concurrent bench image is in `../bringup/stream/`: it reads Wi-Fi/HTTPS settings from SD, captures through a bounded PSRAM queue, and writes SD and streams to a password-protected receiver in parallel. Its `README.txt` describes the 60-second end-to-end test and comparison tool; target-build and host/public-receiver checks are documented in `VALIDATION.txt`. Concurrent hardware throughput remains a bench measurement.

Target ESP32-S3; API reference is ESP-IDF v5.5.1. Copy this directory as a component in the application. The component has now been target-built with ESP-IDF v5.5.1 in `../bringup/capture/`. Its hardware capture behavior remains to be verified on the prototype. That application provides short PSRAM recordings, raw DMA-slot diagnostics, and a `uv` Python tool to download CRC-verified WAVs over USB after acquisition stops.

`native_pdm_start(port_mask, dma_index_by_port, usb_supply_qualified)` always captures all eight slots at 48 kHz, 16 bits, 64x decimation, with `bclk_div=16`. Firmware discards channels not selected by `port_mask`, so any of the 255 nonempty subsets uses the same electrical clock configuration. The application must call `native_pdm_read` continuously and provision the recorder for 768 kB/s input, regardless of selected channel count. The component registers its own `on_recv_q_ovf` callback before capture begins. A latched receive-queue overflow causes `NATIVE_PDM_ERR_DROPPED_FRAME`, stops capture, and returns no frames from that read. Startup and shutdown also surface this error. Reject the current recording and restart explicitly; downstream recorder/storage overflow remains the application’s responsibility.

For the pinned IDF version, `dma_frame_num=512` gives 2048-byte descriptors (128 complete eight-slot sample frames): the PDM driver sizes DMA using two slots even when all four DATA lines are selected. There are 32 descriptors (64 KB internal DMA RAM, about 85 ms of audio at 48 kHz). The first E7 run with Wi-Fi active overflowed every epoch with 8 descriptors (about 21 ms), 2026-12-01. The PDM clock configuration is unchanged.

The physical port mask uses bits 0..7 for 1A, 1B, 2A, 2B, 3A, 3B, 4A, 4B. Pass a measured permutation of DMA sample indexes for those ports; the interface validates that it is a complete 0..7 permutation. The IDF slot-mask enum numbers put RIGHT before LEFT; enum bit number alone is not proof of DMA word order. Perform a single-populated-port stimulus test for each connector and record the mapping. Unpopulated microphone half-slots are invalid data and may contain noise or filter state.

`usb_supply_qualified` must come from the existing board's USB-C CC/current policy. The component deliberately does not guess the connected source capability. Startup enables the power rail, checks fault, starts the common clock, and drains 100 ms before returning. GPIO12 high disables clocks; each microphone CLOCK has a 100k pulldown. Shutdown also pulls TPS7A20 EN low so its active discharge operates.

Reference: [Espressif multi-line PDM example](https://github.com/espressif/esp-idf/blob/master/examples/peripherals/i2s/i2s_basic/i2s_pdm/main/i2s_pdm_rx.c),[pinned v5.5.1 API](https://github.com/espressif/esp-idf/blob/v5.5.1/components/esp_driver_i2s/include/driver/i2s_pdm.h),[slot definitions](https://github.com/espressif/esp-idf/blob/v5.5.1/components/hal/include/hal/i2s_types.h).

Host behavior check: `bash firmware/tests/run.sh` from this revision directory compiles the actual component source against mock IDF interfaces. It checks all 255 microphone masks, channel/frame ordering, partial reads, and overflow during startup, reading and shutdown. It does not validate ESP ABI, target compilation, ISR placement or electrical timing.


Pressure sensing is not implemented in this component. The E4 controller BOM now selects BMP388 (JLC C779278); this repository has no BMP390 or BMP388 I²C initialization/readout driver. Application firmware must use the Bosch BMP3 API family, identify CHIP_ID 0x50 for BMP388 (0x60 for BMP390), apply the appropriate sensor setup/calibration and validate pressure readings before using the sensor. The hardware connects the sensor at I²C address 0x77.
