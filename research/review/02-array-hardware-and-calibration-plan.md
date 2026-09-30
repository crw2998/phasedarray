# A manufacturable 24-microphone array for accurate sky direction

**FPGA reference design · 18 September 2026; scope updated 20 September 2026.** The primary output is azimuth and elevation with calibrated uncertainty; range is secondary. This reference architecture uses manufactured microphone PCBs, one acquisition PCB and a mechanically registered frame. Printed joints and covers with PVC or other structural members are compatible with this architecture. Coordinates, dimensions, PCB layout and mechanical assembly remain undecided.

**Current shortlist.** The [three hardware options](#review=05-three-hardware-options.md) document records FPGA acquisition, 16-channel XMOS nodes with distributed TDOA expansion, and an eight-channel ESP32-S3 instrument. It supersedes the single preferred architecture and mandatory host/clock assumptions in this earlier proposal. The detailed microphone, environmental and calibration requirements below remain applicable.

**FPGA reference architecture.** Develop a shared-clock, 24-channel PCB system. Use Infineon IM73D122 digital MEMS microphones as the first manufacturing candidate, with central FPGA decimation and capture. Compare a small prototype against bare Primo EM272Z1 capsules before committing all channels: the electret option has lower specified self-noise and can also use custom PCBs without XLR. Longer baselines remain candidates for improving direction; the literature does not impose a one-metre aperture cap.

The [processing and camera plan](#review=03-processing-and-camera-plan.md) covers atmospheric estimation, direction, tracking and optical acquisition. The [turbulence reassessment](#review=04-turbulence-and-aperture-reassessment.md) explains the revised evidence. **Specified** values are manufacturer claims, **estimates** are calculations and **targets** are unvalidated acceptance criteria.

## 1. Architecture and rationale

The earlier Clippy/OctoPre/Digiface proposal was an integration strategy using complete commercial equipment. Balanced XLR, phantom power and ADAT are not requirements of acoustic localization. Manufacturing permits a common timing architecture and smaller electronics with fewer external boxes. The engineering work moves into PCB design, firmware, signal integrity, weather protection and calibration.

One mechanical instrument can contain multiple boards. A concrete electrical partition for development is **six four-channel microphone modules plus one central board**; this specifies channel accounting, not microphone coordinates or a selected geometry. The physical partition may change to smaller boards or separate microphone daughterboards if the geometry study favours distributing all 24 positions more freely. Four channels per electrical module must not become an accidental requirement for tight acoustic clusters.

Every microphone shares one physical sampling-clock source. The central board receives all channels, retains a continuous sample index and records GNSS timing events. A single USB connection carries audio and metadata to the recording computer. Local power regulation and differential inter-board signalling allow separated boards without a rack of microphone preamplifiers. The frame and cable harness are designed after the useful aperture and vertical extent have been selected.

A flat PCB can estimate an upper-hemisphere bearing when sound speed is fixed and other assumptions hold. It has poor elevation conditioning in some directions and cannot identify the full three-dimensional slowness vector when c is also unknown. Placing multiple small boards at different heights permits a better-conditioned three-dimensional array. PCB mounting accuracy helps within a board; assembled coordinates and orientation still require measurement.

## 2. Plan P: digital MEMS and central processing

### 2.1 Concrete parts

| Quantity | Part or ordering configuration | Role |
|---|---|---|
| **24** | **Infineon IM73D122V01XTMA1**, JLCPCB **C5563886** | PDM microphone candidate, 73 dBA specified SNR at 3.072 MHz. Listed for JLCPCB SMT assembly. Component ingress rating does not certify the finished instrument. [[infineon-2026-im73d122]] [[jlcpcb-2026-im73d122]] |
| **1** | **Lattice LFE5U-25F-6BG256I**, ECP5 FPGA | Capture, equal decimation filters, sample counters, timing-event capture and USB framing. Industrial temperature variant; logic, memory and I/O fit require synthesis and pin planning. [[lattice-2026-ecp5]] |
| **1** | **FTDI FT601Q-B-R**, JLCPCB **C4748669** | USB 3 FIFO bridge between FPGA and host. Use FT601; FTDI currently labels FT600Q-B NRND. This is a custom bulk-data device, not an assumed plug-and-play USB Audio device. [[ftdi-2026-ft601]] [[jlcpcb-2026-ft601]] |
| **1** | **SiTime SiT5356**, factory configuration **24.576 MHz, 3.3 V LVCMOS, ±0.1 ppm temperature stability**, industrial temperature option | Stable master oscillator. The complete configured ordering code and availability require supplier confirmation; initial error and aging remain separate from temperature stability. [[sitime-2026-sit5356]] |
| **As required by module count** | **TI CDCLVC1106PWR** | Buffered local clock fanout. This is a board-level LVCMOS buffer, not a cable line driver. [[ti-2026-cdclvc1106]] |
| **As required by link count** | **TI SN65LVDS31DR** drivers and **SN65LVDS32BDR** receivers | Differential clock/data links between boards, with termination and grounding designed for the chosen harness. [[ti-2026-lvds-links]] |
| **1 timing receiver** | **u-blox EVK-F9T-20** initially | PPS and valid UTC labels for hardware timestamp capture. A later PCB can integrate the corresponding timing module after RF/power/antenna design; the evaluation kit remains an external module for the first prototype. [[ublox-2026-f9t]] |
| **1 host and SSD** | **Raspberry Pi 5, 8 GB**, **Samsung T7 Shield 2 TB** | Record the custom stream and run initial processing. FTDI publishes Linux ARM drivers; continuous operation on the selected OS/driver must be qualified. Host cooling is kept acoustically separated. [[raspberrypi-2026-pi5]] [[samsung-2026-t7-shield]] [[ftdi-2026-d3xx]] |

The 24-channel baseline stays below the 25-microphone limit. A 25th channel is possible after I/O and transport accounting; it is not required. FPGA configuration storage, regulated rails, USB support components, protection, connectors and passives are necessary schematic items. This is a component-level architecture rather than a fabrication-ready BOM or a stock reservation.

### 2.2 Clock and data path

The FPGA divides the 24.576 MHz oscillator by eight to generate **3.072 MHz PDM** and uses a common decimation factor of 64 for **48 kHz PCM**. All channels use identical filter coefficients, arithmetic and output epoch. The planned filter chain includes anti-alias filtering and compensation for decimator passband droop; a simple unqualified CIC alone is insufficient for a phase-sensitive 2–10 kHz system.

The initial link design uses **one PDM data lane per microphone, with identical L/R selection**, avoiding mixed edge conventions. With six four-channel modules, each link carries an outgoing clock and four returning data lanes; provision for a returned local clock permits source-synchronous capture. Differential signalling is used across the frame. Raw PDM, I²S and I²C pins are not treated as arbitrary-length cable interfaces.

Receiver timing must include clock propagation to the module, microphone data-valid delay, return propagation and input setup/hold margin. A returned clock helps capture the bits reliably; it does not itself remove the acoustic time offset caused by unequal clock paths. Branch epoch alignment, integer bit slips and stable path delays require explicit qualification. The permitted harness length follows that analysis and testing, not an assumed PDM cable length. The microphone requires a 48–52% clock duty cycle above 3 MHz; verify it at the microphone. [[infineon-2026-im73d122]]

If two microphones later share a PDM lane, the receiver must demultiplex the opposite output edges explicitly. Half a 3.072 MHz period is approximately 0.163 µs, but the output-edge convention alone does not prove that exact acoustic sampling offset. Measure the complete relative response before applying a correction.

All decimation is centralized in the preferred design. There are no independently scheduled per-board audio resamplers. USB uses a separate transport clock and an asynchronous FIFO; USB packet timing never defines the sample time. Each block includes an acquisition epoch, first sample index, count, channel map, status and integrity check. An overflow is recorded as a gap, never hidden by duplicating samples. FPGA memory allocation must provide a documented buffering interval; finite buffers do not guarantee immunity to host stalls.

**Estimated data rates:** 24 × 3.072 Mbit/s = **73.728 Mbit/s** of raw PDM, or **9.216 MB/s** when bit-packed. The ordinary output is 24 × 48,000 × 4 = **4.608 MB/s** in 32-bit containers. Packed 24-bit PCM requires **3.456 MB/s** or **12.44 GB/h**; 32-bit storage requires **16.59 GB/h**, about **199 GB per 12 hours**. Brief raw-PDM captures are useful for diagnosing decimation and transport; continuous PDM archival is optional. A 24-bit output word does not imply 24 useful bits of microphone resolution.

## 3. Plan E: lower-noise electrets on custom boards

| Quantity | Part | Role |
|---|---|---|
| **24** | **Primo EM272Z1 bare capsules** | The same capsule family as the original complete microphones, without XLR or phantom-power packaging. Specified SNR is 80 dBA, corresponding to approximately 14 dBA equivalent self-noise. Capsule attachment is a separate assembly operation. [[primo-2026-em272z1]] |
| **6** | **TI OPA1654AIPWR**, quad FET-input amplifiers | One low-noise gain/buffer channel per capsule. Operate from a suitable supply, at least 4.5 V; a 3.3 V rail alone is insufficient. Gain, bias filtering, headroom and integrated input noise require circuit design. [[ti-2026-opa1654]] |
| **6** | **TI PCM1865DBT**, four-channel audio ADCs | 24 conversion channels with fixed analog gain and identical filter settings. Shared master/bit/frame clocks and coordinated initialization. Six TDM data outputs feed the central FPGA; differential inter-board transport is used when conversion boards are separated. [[ti-2026-pcm1865]] |
| **Shared blocks** | FPGA, FT601, oscillator, GNSS, sensors and host from Plan P | Change the FPGA input stage to TDM capture; the calibrated PCM and downstream processing interfaces are unchanged. |

The ADCs can use their SPI control interface with separate chip selects; six devices cannot simply share the two available I²C addresses. Common MCLK/BCLK/LRCLK and documented clock-divider settings replace free-running board clocks. Serial TDM slot order is not sequential acoustic sampling. Startup conversion/filter offsets between chips remain measurements, not assumptions. A distributed common test signal injected during calibration checks every ADC path; no permanently dedicated audio reference channel is required in this architecture.

The external amplifier preserves the capsule's noise advantage by placing useful gain before ADC input noise. The PCM1865 headline 110 dB specification describes a particular differential-input condition; single-ended and high-gain figures differ. The actual complete circuit must be evaluated with its source impedance, bias resistor noise and selected gain. A design target is electronic input noise at least 10 dB below capsule noise in the retained call band. No assembled noise figure is claimed from component specifications alone. [[ti-2026-pcm1865]]

Plan E has more analog design and manual capsule work, but remains a compact PCB system. A failed MEMS noise qualification therefore does not force a return to XLR.

### Microphone selection criterion

The nominal self-noise comparison is **21 dBA for IM73D122 versus 14 dBA for EM272Z1**, a 7 dB difference calculated from their SNR specifications. These are A-weighted quantities, not a measured difference across the bird-call band. With the same channel count, both architectures obtain similar ideal independent-noise averaging benefits; adding 24 MEMS channels does not erase their noise disadvantage relative to 24 electrets. [[infineon-2026-im73d122]] [[primo-2026-em272z1]]

Plan P is preferred for assembly and centralized digital processing **if** its measured noise supports the required localization recall. The first prototype compares noise spectra, weak-call delay precision and calibrated phase drift between a few channels of each type, with final port and weather protection. Plan E becomes the preferred sensor path if microphone noise materially limits call detection or angular precision. Geometry and low-SNR performance, not package size alone, decide the production variant.

## 4. Clock accuracy, relative delay and UTC

| Quantity | Control in the PCB system |
|---|---|
| Relative sampling rate | One physical oscillator and distributed sampling clock for every channel |
| Relative channel delay/phase | Controlled digital epochs plus measured microphone, filter, converter and branch response |
| Absolute sample rate | Stable oscillator and frequency estimation against GNSS PPS |
| UTC epoch | FPGA latches master-clock and audio sample counters on PPS, with receiver validity and second labels |
| Short-term jitter | Clock/fanout design, power integrity and electrical verification |
| Camera exposure time | Capture a camera trigger/exposure event in the same counter domain where the camera provides it; independently validate exposure latency |

At 24.576 MHz, one counter tick is **40.7 ns**. This is timestamp quantization, not a claim of equivalent UTC or acoustic accuracy. PPS input synchronization, metastability handling, pulse correction data, cable delay and label association belong in the error budget. A fixed integer pipeline delay can be measured. Fit **t(n) = a + bn** for each continuous segment, retaining uncertainty and filter latency. A common 10 ppm rate error gives 36 ms drift per hour but only 0.029 µs scaling error for a 1 m acoustic delay at 343 m/s. Relative channel calibration normally matters more for a single-array bearing.

The baseline oscillator remains free-running and is measured against PPS. A later slow discipline loop can tune a suitable SiT5356 configuration, with logged control and no phase jumps during a call. GNSS PPS is not itself an audio clock. Absolute frequency stability and camera epoch accuracy remain distinct from channel alignment. A fitted sound speed can absorb some common scale error but cannot diagnose channel-specific delays or arbitrary wind deflection.

Digital MEMS still contain separate ADCs. Sharing PDM clock removes independent sample-rate drift but does not establish identical internal startup phase, acoustic group delay or temperature response. Use one part revision and mode, discard startup/filter settling data, and repeat acoustic phase checks over power cycles and temperature. Store the complete regularized response **Hᵢ(f)**, including polarity, gain and integer/fractional delay; apply it in steering or calibrated filtering. Preserve raw PCM, firmware/filter versions and all calibration identities.

## 5. Environmental sensors and mechanics

Retain **three Sensirion SHT45** devices and **one Bosch BMP390**. Two SHT45 devices measure shielded ambient air and one monitors electronics conditions. Use **TI TCA9548A** address multiplexing for a local I²C bus, with the **Raspberry Pi Pico 2** as the initial logger. Breakouts Adafruit 5665, 4816 and 2717 remain convenient for qualification; equivalent bare sensors can move onto the custom boards. Remote environmental boards require suitable buffered/differential communications or a local logger. [[sensirion-2026-sht45]] [[bosch-2026-bmp390]] [[adafruit-2026-tca9548a]] [[raspberrypi-2026-pico2]]

Log temperature, RH and pressure around 1 Hz with UTC, validity and heater state. Ambient sensors require ventilation and radiation shielding, particularly during daytime imaging. Electronics heat and direct sunlight must not set the air-temperature estimate. Surface measurements constrain a local sound-speed/absorption prior; they do not measure wind or temperature through the full migration column. The processing plan uses external profiles and/or an identifiable fitted c with uncertainty.

PVC members and printed joints are plausible prototype structure. Nominal member length does not determine the acoustic-centre coordinates: joint seating, board mounting, thermal expansion, creep and wind deflection all contribute. Survey the assembled instrument, retain keyed mechanical registration and validate after reassembly. PCB coordinates should refer to microphone acoustic ports, not only mounting-hole centres. PVC is an option pending measured stability; no stiffness or thermal accuracy is assumed.

Printed parts can provide mounting features, strain relief and weather covers. They should not introduce uncontrolled tubes, cavities, resonances or a large reflecting baffle around the microphones. Rain protection and wind protection are acoustically characterized as installed. A component ingress rating is not a finished-enclosure rating, and droplets can alter the acoustic response even without damage.

## 6. Calibration and geometry requirements

1. **Digital/electrical verification.** Known test patterns at receiver inputs verify channel identity, bit alignment, identical decimation and gap accounting. Sweep the clock/data capture margin and test the selected harness. For Plan E, additionally inject one characterized broadband electrical signal through every analog path. PDM input patterns do not test the microphone's internal ADC or acoustic response.
2. **Complete-path calibration.** A repeatable acoustic source and reference measure microphone, ADC, protection and filter response across useful frequencies. Test cold/warm starts and temperatures. Initial targets are ≤2 µs residual relative electronic timing and ≤5 µs equivalent full-channel mismatch in useful bands; measured larger uncertainties replace these targets when necessary.
3. **Geometry and orientation.** Survey positions independently, then fit limited corrections from several known three-dimensional source positions with survey priors. Fix one delay reference and the coordinate frame. A single speaker position cannot distinguish microphone displacement from channel delay. Use spherical propagation for nearby calibration sources and include elevated positions.
4. **Independent validation.** Hold out source positions and flyovers from calibration. Measure angular errors and localization recall, including weak calls and failures. Begin propagation tests with a compact source on quiet suspension; rotor sound and local flow complicate drone tests. Record daytime and nighttime conditions.

Geometry selection compares three-dimensional candidate arrays at the same microphone count, with shorter and longer baselines, plausible mechanical uncertainty, competing sources and realistic call bandwidths. Longer pairs are assessed by their contribution to validated angular information over call-duration windows. They are not excluded because of the aircraft processing-radius result. Coherent wavefront tilt can bias a bearing even when a correlation peak remains strong. [[stepanian-2016-nfc-3d]] [[ostashev-2021-vertical-coherence]]

For a well-conditioned baseline near broadside, **δθ ≈ c δτ/B**. Illustrative sensitivities at c = 343 m/s are:

| Error term | B = 0.2 m | B = 1 m | B = 3 m |
|---|---:|---:|---:|
| 5 µs relative delay | 0.49° | 0.098° | 0.033° |
| 5 mm projected position error | 1.43° | 0.286° | 0.095° |

These are not chosen dimensions or full-array predictions. They show why shrinking the whole array onto a small PCB may sacrifice precision even when electronics are excellent. A nonplanar frame allows aperture and manufacturability to be considered separately. Geometry conditioning, atmospheric bias and ambiguous peaks still require the full estimator and ground truth.

## 7. Manufacturing and development sequence

JLCPCB lists the exact IM73D122 and FT601 parts above. A listing confirms a sourcing/assembly route, not available stock or a completed quote. Other parts may use its public library, global sourcing or consignment. Industrial FPGA grade, configured oscillator, assembly quantities and every footprint require confirmation when the BOM is frozen. [[jlcpcb-2026-sourcing]]

The microphone manufacturer's footprint, acoustic-port, reflow and cleaning restrictions govern its PCB and assembly process. The central board requires a competent FPGA power/configuration design and USB routing. Printed mechanics do not replace those electrical tasks. Schematic review, firmware resource estimates and prototype measurements precede a full board order. The former US$7,000–11,000 rack allowance is not a PCB cost estimate; no custom-unit price is established without a BOM and assembly quote.

The development sequence is: (1) compare a few MEMS and electret channels; (2) qualify one separated module link, clock/PPS capture and host recording; (3) implement and verify all 24 synchronous channels; (4) select the geometry from angular information and representative acoustic data; (5) manufacture and calibrate the complete instrument; (6) validate optical cueing. Initial FPGA capacity and host throughput are plausible engineering selections, not demonstrated implementation results.

## 8. Commercial reference option

The prior **24 Clippy XLR EM272Z1 + four Scarlett OctoPre + RME Digiface USB + MUTEC MC3+** system remains an optional ready-made comparison platform. It is no longer the recommended build. Its recorded electrical markers are replaced in the PCB baseline by hardware counters and PPS-event records, supplemented by actual channel calibration. Shared timing, low microphone noise and stable geometry remain the requirements; XLR connectors and rack equipment are optional implementation choices.
