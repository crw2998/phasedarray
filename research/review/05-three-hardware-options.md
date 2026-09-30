# Three hardware options: FPGA, 16-channel XMOS nodes, and eight-channel ESP32-S3

**Current architecture shortlist · 20 September 2026.** Three manufacturing candidates are retained: an FPGA acquisition board, a 16-channel XMOS acquisition node that can be replicated at separate locations, and an ESP32-S3 instrument with eight synchronized microphone channels. Azimuth and elevation accuracy remain the primary objectives; range is secondary. This shortlist supersedes the single preferred acquisition architecture in the [earlier hardware proposal](#review=02-array-hardware-and-calibration-plan.md). That proposal remains the reference for microphone alternatives, environmental sensing, calibration and the detailed FPGA design.

The initial instrument remains within **25 microphones in total**. A 16-channel XMOS board can be partially populated: 16 + 8 or 8 + 8 + 8 channels are possible accounting examples within this limit. Multiple fully populated 16-channel nodes are a later expansion beyond the initial limit. These counts do not select microphone coordinates, node spacing or an assembly.

## 1. Comparison

| Option | Initial capacity and expansion | Acquisition and transport | Principal purpose | Remaining qualification |
|---|---|---|---|---|
| **1. FPGA** | Start with 8; design toward 24, with a possible 25th after resource accounting | Common-clock PDM capture; equal decimation; USB to a Linux host or buffered quad SPI to a wireless MCU | Flexible channel count, explicit sample counters and timing-event capture | FPGA resources, cable timing, decimation, power and sustained transport |
| **2. XMOS** | Up to 16 channels per node; additional nodes at surveyed locations | Local synchronous PDM capture and decimation; USB or a designed digital link; shared or independently referenced timing between nodes | A modular path from one direction-finding array to distributed TDOA and bearing fusion | A complete 16-channel firmware configuration, inter-node time mapping and range observability |
| **3. ESP32-S3** | 5–8 channels during prototyping; 8-channel target | Direct PDM into the MCU; local microSD and Wi-Fi. Dedicated PDM conversion with TDM is a fallback within this option | Minimum component count for an autonomous recording prototype | Quiet-call performance, filter response, channel alignment and concurrent storage/network throughput |

These are proposed architectures. Manufacturer interface support is documented; assembled acoustic performance and complete-system throughput have not been demonstrated. Software development effort is not used to exclude an option. Selection depends on manufacturability, electrical limits, measured signal quality and sustained operation.

## 2. Option 1: FPGA acquisition

**Signal path:** microphone boards → FPGA capture and decimation → indexed PCM blocks → host or wireless MCU.

### Parts and interfaces

- **Lattice LFE5U-25F-7BG256I**, ECP5 in a 256-ball package, is the current controller candidate. JLCPCB lists **C1550762**, Standard PCBA with X-ray inspection. The speed-grade choice updates the earlier -6 part candidate; pin planning and synthesis remain required. [[jlcpcb-2026-ecp5-7i]] [[lattice-2026-ecp5]]
- **Infineon IM73D122V01XTMA1** PDM microphones remain the common sensor candidate, subject to the earlier comparison against bare EM272Z1 electrets. Start with eight populated channels and qualify expansion to 24. [[infineon-2026-im73d122]]
- **FTDI FT601Q-B-R** provides the USB route to a Raspberry Pi 5 or other Linux computer. A wireless Compute Module 5 on a custom carrier is the integrated host candidate. The FT601 uses a bulk-data recorder, not an assumed USB Audio driver. [[ftdi-2026-ft601]] [[ftdi-2026-d3xx]] [[raspberrypi-2026-cm5]]
- **Quad SPI to an ESP32 module** is the alternative for an embedded recorder/relay. This variant omits the FT601. The FPGA retains a FIFO while the ESP32 reads blocks using DMA; transport clock phase does not determine acquisition time. [[espressif-2026-s3-spi]]
- The common clock, differential links, GNSS input and environmental parts follow §5 below.

At 48 kHz, 24 channels in 32-bit containers produce **4.608 MB/s**. A proposed four-data-line SPI link clocked at 40 MHz has **20 MB/s theoretical payload capacity**, before transaction overhead. This is a sizing calculation, not a throughput measurement. The FPGA FIFO and MCU buffers must cover measured service pauses, and storage/Wi-Fi must sustain the selected recording policy. Raw 24-channel PDM at 3.072 MHz is **9.216 MB/s**; host decimation is an optional diagnostic configuration, with a larger transport burden.

The FPGA records an epoch ID, first sample index, channel map, sample count, timing events, overflow flags and an integrity check. Equal filter coefficients and output epochs preserve relative channel timing. Receiver bit alignment and microphone acoustic delays are independently calibrated. FPGA fabric is particularly useful when many microphone links and hardware timing inputs need simultaneous treatment.

Reference implementations include [LimeSDR Mini v2](https://github.com/myriadrf/LimeSDR-Mini-v2_GW) for an ECP5/FT601 transport design and [Tiliqua](https://github.com/apfaudio/tiliqua) for ECP5 audio and USB. Neither is a validated implementation of this microphone array; their channel counts and interfaces require separate review.

## 3. Option 2: 16-channel XMOS node with distributed expansion

**Signal path:** up to 16 microphones → one XMOS acquisition chip → locally indexed PCM → recorder/network → central direction and TDOA processing.

### Node components and firmware

The controller candidate is **XMOS XU316-1024-TQ128-I24**, a 128-pin TQFP part with 78 GPIOs. JLCPCB lists **C6938291**; listing does not establish available inventory. The larger package leaves more port choices for microphones, clocks, timing inputs and transport than the previously considered 60-pin part. A pin/port allocation and power design are required before a PCB is released. [[xmos-2026-xu316-tq128]] [[jlcpcb-2026-xu316-tq128]]

“16-channel XMOS” describes the configured microphone acquisition node. XU316 is a programmable processor, not a fixed 16-input ADC. XMOS **lib_mic_array v7.1.0** documents 1–16 PDM microphones and reference filtering from 3.072 MHz PDM to 48 kHz PCM. Sixteen DDR microphones on an eight-bit input port are a concrete starting configuration; each shared line carries opposite-edge microphone outputs. [[xmos-2026-mic-array-v7]]

The default library wrapper is not a complete 16-channel recorder. Parallel decimation across hardware threads, port allocation, buffering, transport and PPS capture must be integrated and benchmarked. The library's parallel-decimator example is a starting point. All channels retain the same effective filter response and output epoch. [[xmos-2026-mic-array-integration]]

USB Audio Class 2 to a Pi is the first host interface candidate, with a companion metadata channel tied to the acquisition sample index. USB frame arrival timestamps cannot supply this association. A custom bulk or SPI transport is also possible. TDM is useful for a suitable receiver, but a 16-channel stream cannot be assumed to fit an ESP32-S3's native TDM limits; a complete port, rate and slot-width budget is required. XMOS's supplied USB/PDM integration requires extension and validation for this configuration. [[xmos-2026-usb-pdm]]

The node requires its processor reference clock, boot storage, regulated rails and debugging connection, plus a separately specified audio-clock path. The processor reference and the 24.576 MHz audio reference are distinct design functions. Each node may record locally or forward audio; sample numbers and timing metadata survive either path. At 48 kHz and 32-bit storage, one fully populated node produces **3.072 MB/s**, or **11.06 GB/hour**.

### Expansion to separate locations

Each additional XMOS chip belongs to a complete acquisition node with its own surveyed microphone coordinates, orientation, calibration and epoch identity. Cross-node processing supports two complementary measurements:

1. **Local bearings:** each node estimates arrival direction from its own synchronized channels. Bearing fusion can help range even when cross-node waveform correlation is weak.
2. **Cross-node TDOA:** recordings of the same emission are compared after their sample clocks have been mapped to a common timebase. A range solution combines these delays with surveyed geometry, propagation uncertainty and, where useful, local bearings. [[verreycken-2021-batloc]] [[freeland-haynes-2026-gps-audiomoth-localization]]

#### Preferred first timing experiment: a cabled common reference

A common audio reference and a defined epoch/start marker are distributed to all nodes through designed differential links. Each receiver uses that reference to derive its microphone clock and decimation schedule. Known cable and receiver delays are measured; synchronization includes clock-divider and filter startup phase. A shared frequency alone does not identify which sample represents the same epoch at different nodes. Data can then travel over an independent packet link without changing sample timing.

Native xCONNECT, PDM or TDM pins are not assumed to be long-distance cable interfaces. Link electronics and achievable separation follow an electrical design; no node spacing or cable length is selected here.

#### Later timing experiment: independent nodes with GNSS references

Each node can instead use a local audio oscillator and a GNSS timing receiver. The acquisition firmware must associate PPS with both a hardware time reference and the audio sample sequence. A processor-timer timestamp alone is insufficient unless its relationship to the audio clock is measured. Receiver second labels, antenna/cable delays, pulse corrections where available, decimator latency, outages and timing uncertainty are retained.

For node k, a local model **t = aₖ + bₖn**, or a piecewise extension, maps sample n to reference time. Cross-node delay analysis either uses these nonidentical time grids or resamples each node consistently onto a common grid. Corrections are shared by every channel within a node, with filter latency recorded. PPS every second does not by itself phase-lock the intervening audio samples; Wi-Fi packet timestamps or NTP do not replace acquisition timing. The library's GPS-synchronized recorder work motivates this approach, but its reported performance is not transferred to XMOS hardware without measurement. [[openacousticdevices-2025-gps-sync]]

For scale, **1 µs corresponds to 0.343 mm of acoustic path difference** at 343 m/s. Position and range errors can be much larger because of geometry and atmosphere. Two single arrival-time measurements provide one range-difference surface, not a unique 3D position. Additional independent delays, useful local bearings or explicit priors are needed; the actual geometry must be tested for observability and ambiguities. No range-accuracy claim follows from chip count or PPS specifications.

## 4. Option 3: ESP32-S3 with eight synchronized channels

**Primary signal path:** eight PDM microphones → ESP32-S3 → local microSD, with Wi-Fi for data and control.

The module candidate is **ESP32-S3-WROOM-1-N16R8**, with 16 MB flash and 8 MB PSRAM. A module keeps the processor, memory and radio implementation together on the manufactured carrier. Firmware, DMA memory and network buffers consume part of the available memory. [[espressif-2026-s3-wroom]]

The direct acquisition configuration uses **four PDM data lines with two microphones per line**, one shared clock and the I2S0 receive path. Espressif documents eight-microphone reception and hardware PDM-to-PCM conversion. Its hardware PCM output is 16 bits. Raw PDM capture followed by software filtering is a separate candidate; packing PDM into 16-bit words does not limit the resulting PCM to 16-bit precision. [[espressif-2026-s3-i2s]]

Synchronization is a qualification requirement: common clocking, consistent edge demultiplexing, known channel order and decimation epochs, plus complete-path delay calibration over power cycles and temperature. Noise and filter response must be measured with weak call signals. Hardware 16-bit output is accepted only if measured noise, headroom and direction performance meet the prototype requirements. Software decimation must also meet a measured compute budget.

### Dedicated converter fallback within the ESP32-S3 option

**TI PCMD3180IRTWR** can provide the eight-channel PDM conversion, outputting two four-channel TDM streams with shared bit/frame clocks into the S3's two I²S receivers. This accommodates 24-bit samples in 32-bit slots; each line has a calculated **6.144 MHz** bit clock at 48 kHz. The converter permits per-channel output-line and slot assignment. S3 documentation limits each TDM interface to four 32-bit slots. [[ti-2026-pcmd3180]] [[espressif-2026-s3-i2s]]

The two DMA streams need a controlled start and verified common sample epoch. This fallback adds a converter and an audio reference but avoids writing a software PDM decimator. It remains option 3, not a fourth architecture. Its benefit is judged by measured audio quality and timing, not programming time.

### Recording and limits

At 48 kHz, eight channels generate **0.768 MB/s / 2.76 GB/hour** as 16-bit PCM, or **1.536 MB/s / 5.53 GB/hour** in 32-bit containers. Recording uses an SD interface with a pin/peripheral budget separate from microphone capture. DMA uses memory supported by the peripheral, with transfer to larger buffers as appropriate; PSRAM capacity does not automatically imply direct DMA compatibility.

The first acceptance run combines all eight channels, SD recording, timing/environment logging and active Wi-Fi. Lost blocks and restarts open a new epoch or explicitly mark a gap. Bluetooth serves configuration/status; multichannel raw recording uses storage or Wi-Fi. Local detection and limited direction processing are candidates; the full localization/camera workload may run on a separate computer.

Absolute time is a separate qualification from within-node synchronization. A PPS capture peripheral is useful only with a validated association to the microphone sample count; DMA interrupt arrival times are not precise acoustic timestamps. Distributed S3 operation is not the initial rangefinding path. Option 2 carries that expansion programme.

## 5. Shared clocks, sensors and manufacturing requirements

- **Microphones:** IM73D122V01XTMA1 is the common PDM candidate. The EM272Z1 comparison remains relevant if microphone noise limits usable calls. Identical clocks do not eliminate differences between internal microphone ADCs. [[infineon-2026-im73d122]]
- **Clock reference:** FPGA/XMOS and external-converter variants can begin with a qualified **24.576 MHz oscillator**, divided to 3.072 MHz PDM and 48 kHz PCM. The earlier SiT5356 and F9T evaluation kit are precision/timing development options, not mandatory purchases for every prototype. Direct S3 PDM initially uses its supported peripheral clock generation; achieved rate and drift are measured. A nominally accurate clock does not replace channel calibration.
- **Clock distribution:** CDCLVC1106 provides local fanout; SN65LVDS31/SN65LVDS32 are candidate cable drivers/receivers. Setup/hold margin, returned-clock handling where needed, propagation delay and microphone clock duty cycle remain measured requirements. [[ti-2026-cdclvc1106]] [[ti-2026-lvds-links]]
- **Environment:** retain shielded ambient **SHT45 temperature/RH** and **BMP390 pressure** sensing, with an additional electronics-temperature record. The original three-SHT45/one-BMP390 arrangement remains suitable for one instrument. Separate field nodes need local ambient records. SHT45 address duplication can use TCA9548A. [[sensirion-2026-sht45]] [[bosch-2026-bmp390]] [[adafruit-2026-tca9548a]]
- **Manufacture:** JLCPCB assembly, plug-in processor/radio modules where suitable, printed mounting/protection parts and separated microphone PCBs remain the intended route. Supplier stock, module variants and the complete BOM require confirmation before ordering. No XLR infrastructure is required. PCB geometry and nominal PVC lengths do not replace a survey of assembled acoustic centres.
- **Calibration:** known digital/electrical signals establish data integrity; acoustic calibration establishes each complete channel response. Repeated starts, temperature changes and independent elevated sources test stability. Initial ≤2 µs electronic and ≤5 µs full-channel residual-delay targets remain provisional; distributed timing receives a separate measured error budget.
- **Propagation:** longer baselines remain candidates. Useful short-call delay information and independent angular truth determine their weight. Local weather sensors do not measure wind at migration altitude; external profiles and an identifiable fitted c remain uncertain model inputs. [[nfc-2026-turbulence-reassessment]]

## 6. Processing contract and prototype sequence

All three options produce the same logical dataset: original samples, channel/node identity, continuous sample indices and explicit gaps, calibration/filter versions, environmental records, and a time map with uncertainty when absolute or cross-node timing is required. A 32-bit container does not imply 32 useful acoustic bits. The [processing and camera plan](#review=03-processing-and-camera-plan.md) operates on this dataset independently of transport.

1. **Eight-channel qualification:** compare S3 direct PDM with a dedicated converter or XMOS reference using the same microphone type and controlled acoustic sources. Measure weak-call delay precision, noise, phase repeatability and recording continuity.
2. **Sixteen-channel XMOS qualification:** validate the complete parallel-decimation, transport and timing configuration at 48 kHz. Archive reproducible firmware/filter versions and test patterns.
3. **Distributed XMOS experiment:** begin with a shared cabled clock/epoch, partially populated nodes and surveyed source positions. Measure cross-node delay bias and compare local bearings, bearing fusion and joint TDOA solutions. Qualify GNSS-referenced independent clocks subsequently.
4. **FPGA expansion:** qualify 24-channel capture and the selected USB or quad-SPI recorder when the channel count, timing interfaces or measured limitations justify this path.

The common pipeline is calibration → call proposals → delay/sky likelihood → atmospheric uncertainty → tracking → exposure-time camera region. Distributed processing adds event association, cross-node clock correction and joint TDOA/bearing inference. Range is reported only when supported by geometry and data; each valid local bearing remains usable when cross-node correlation or range fails.
