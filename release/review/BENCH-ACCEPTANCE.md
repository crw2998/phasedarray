# Prototype acceptance measurements

Applies to controller E3 and microphone module D1. Passing PCB design-rule checks establishes fabrication geometry and connectivity. The following measurements establish the operating envelope of an assembled array. Intended supply, ambient temperature, harness construction, SD card and enclosure must be recorded with results.

## Power and assembly

- Inspect D1 before power: SMF5.0A cathode band/pad 1 to VBUS_FUSED (after F1), anode/pad 2 to GND. R67–R70 remain unpopulated. Inspect USB shield-slot soldering, microphone stencil transfer and unobstructed 0.80 mm acoustic apertures.
- Use the schematic's USB-C source requirement: at least 1.5 A advertised current. Verify the IO9 CC-sense thresholds in both connector orientations before enabling RF and microphone power; an ordinary USB-A host connection does not meet this assumption. Start with microphone power and CLOCK disabled. Verify the 3.3 V rail, boot/reset operation and USB enumeration, then enable the common 1.8 V rail. Check restart, discharge and power sequencing with the intended populated-port masks.
- Measure 1.8 V supply drop and ground offset at the farthest modules. The conditional logic-level calculation allocates at most 10 mV to each quantity. Check mic DATA high/low levels and translator thresholds during operation; nominal-table margins are only 71/78 mV.
- Load the controller within its documented prototype power allocation. Record regulator/inductor temperatures and rail droop during simultaneous RF and SD-write activity. The selected one-ounce layout is not qualified for 2 A output by the regulator's part rating alone. Any load exported through J3/J13 requires a new system load check.

## PDM interface

| Quantity | Acceptance basis |
|---|---|
| Capture configuration | I2S0 master, four DATA inputs, eight hardware slots, nominal 48 kHz, 16-bit PCM; firmware selects populated ports |
| Harness | Each cable shorter than 0.20 m; internal straight shielded Cat5e/6; connect with power off |
| Buffered CLOCK load | At most 30 pF for each complete branch, including PCB, connector, cable, mic and probe |
| Raw DATA load | At most 50 pF for the entire paired bus, including both cable/module branches and probe |
| Translated DATA load | At most 15 pF on each AXC B output, including ESP/module input and probe |
| Microphone CLOCK | 3.072 MHz nominal; 48–52% duty above 3 MHz; rise/fall at most 13 ns |
| AUC input waveform | Qualify at least 1 V/ns at the relevant thresholds; the actual 3.3 V GPIO waveform differs from the 1.8 V timing-table stimulus |
| Source pulse allocation | Period at least 320 ns; half-period at least 153.6 ns; deviation from half-period at most 3.34 ns at the AUC timing threshold |
| Complete setup/hold | Determine ESP capture phase and requirements experimentally; the model's 37.32 ns setup and 3.00 ns hold are available time before those unverified requirements |
| Shared-bus handoff | Confirm that one mic releases DATA before the opposite-phase mic drives it; nominal calculated nonoverlap is 3.86 ns after allocated clock skew |

The length of a cable alone does not establish its capacitance. A paired DATA bus can contain almost 0.40 m of cable. PCB trace-loading estimates omit lumped pads, vias, packages and connectors and are not maximum-capacitance guarantees. The [ESP32-S3 datasheet](https://documentation.espressif.com/esp32_s3_datasheet_en.pdf) gives 2 pF typical pin capacitance without a maximum; this does not establish the full module input load. Probe loading counts against the totals. Pulse distortion, ringing, supply noise and threshold crossings must be observed at the actual receiving pins, with measurement bandwidth and uncertainty recorded.

Repeat capture checks with one microphone, odd populations, one populated A/B pair, sparse pairs and all eight microphones. Verify channel identity, phase relationships, sample rate and sustained 768 kB/s PCM delivery. DMA/recording overflows invalidate a recording. The reviewed microphone timing table uses nominal 1.8 V/25 °C conditions; successful nominal operation does not qualify temperature corners.

## Mechanical and acoustic calibration

Each assembled module requires a permanent ID associated with its measured transform. The documented round locator, relieved second locator and three support patches define the nominal fixture interface. Ordinary PCB hole tolerances and clearance pins do not establish a precision fit. A machined/bushed or measured carrier can be added without using clamping screws as locators.

Record the installed support plane and measured acoustic-aperture coordinates relative to the fixture datums. Include board flatness, locator play and remounting repeatability in the uncertainty estimate. Package placement and the internal acoustic phase center need separate consideration; a geometric survey of the PCB opening alone does not determine acoustic phase center. Acoustic calibration must use the final carrier opening, cable strain relief and enclosure because nearby cavities and surfaces can change the response.

An absolute positioning tolerance has not been specified. The release therefore supports precise location and subsequent measurement without claiming a certified spatial accuracy.

Use the contact map and grounding/probe-loading procedure in `PROBE-ACCESS.md`. New signal contacts do not increase the allowable electrical loading. TVS/fuse fault-energy coordination and sustained overvoltage immunity remain unqualified; the relocated D1 does not establish protection of every downstream absolute maximum.
