# A3 independent integration review

Status: schematic, routed PCB and final enclosure integration reviewed. The checked prototype CAD and bare-PCB fabrication exports are complete. Supplier CPL conventions, assembly-process acceptance, firmware and physical qualification remain; this record is not PCBA production approval.

The five assigned work areas were schematic, component cost, placement/routing, battery sourcing and enclosure design. The parent reviewed the interfaces and requested corrections before routing.

## Circuit and component decisions

- ESP32-C3-MINI-1-N4 supplies Wi-Fi and Bluetooth LE, native USB and 48 kHz I2S. The current catalog selection is NRND; N4X had no exact JLC stock match. Ordinary Bluetooth Classic speaker pairing is not supported. Firmware and the live sender are not implemented by this hardware revision.
- BQ24072TRGTR provides the system power path and charging. The **T** suffix matters: its voltage-based TS input permits the chosen guarded temperature network. The non-T charger's direct 10 kΩ arrangement was rejected because it allows charging to about 50°C, above the pack's 45°C limit.
- R2/ILIM remains fitted even though EN2 fixes operation to USB100/USB500: TI specifies that an open ILIM pin disables charging, and startup includes a short-circuit test. It is not a DNP cost-saving option.
- ISET is 2.94 kΩ, 1%, giving about 303 mA nominal and 335 mA at the calculated maximum. The resistor stays within the charger's permitted programming range. USB input starts at approximately 100 mA; firmware may enable USB500 only after valid source classification or configuration.
- Semitec 103JT-025 is attached to the pouch, with 39.0 kΩ / 30.0 kΩ / 100 kΩ TS components. The tolerance model predicts cold trips at 2.23–6.49°C and hot trips at 33.08–37.83°C. TI does not bound TS input leakage; resistance substitution, actual thermal contact and fault behavior still require bench qualification. This limitation is retained explicitly.
- TPS631000 supplies 3.3 V, with the manufacturer's DFE252012P-1R0M=P2 inductor and fixed PWM mode. The selected 22 µF / 25 V 1206 capacitors were checked against the supplier's DC-bias curve. The curve is typical, so aging and transient measurements remain part of qualification.
- TPS3839**G33** monitors SYS at 3.003–3.126 V. K33 is a different, lower threshold and was rejected. Software must stop earlier, around 3.3 V battery, and latch that state to avoid repeated resets on voltage rebound.
- The exact Adafruit 4237 pack is protected, 350 mAh and rated 525 mA continuous. No higher pulse rating is assumed. A 500 mA battery-side design ceiling, moderate RF power and a post-EQ audio limiter require physical verification; the regulator's output rating does not prove the cell-current budget.
- MAX98357AETE+T uses T1633+4. The parent obtained ADI land drawing **90-0031** from its official document API: EP **1.23 × 1.23 mm**, peripheral lands **0.80 × 0.30 mm**, 0.50 mm pitch and opposite-row center spacing 2.85 mm. The initially proposed generic 1.6 mm EP footprint was rejected.
- Initial 16-bit output limits are RMS 2900 counts and peak 8800 counts after resampling/EQ. Including 3.6 dB gain and 1% DAC error gives about 244 mVrms / 739 mV peak. Actual output, carrier ripple and speaker inductance must be measured. ADI requires series speaker inductance above 10 µH for filterless operation; that is not guaranteed by the selected driver's nominal 8 Ω impedance.

## Schematic review

The parent visually reviewed all six sheets and requested horizontal sheet titles, longer power stubs, removal of duplicate test-point text and stacked-pin artwork, and clearer pull-up labels. Date and revision fields were added. All electrical pins were retained.

The schematic agent reported 75 explicit circuit checks, complete Rust/native net-partition agreement and 90 components / 264 nodes / 63 partitions after the hardware-mute addition. There are 60 SMT placements with 30 exact MPN/JLC matches, plus separate speaker and thermistor fitting. Both native KiCad and Rust ERC now report zero errors and warnings. All 22 resolved symbol definitions are stored in six project-local libraries, with exact cache/library equality. This corrects the earlier 169 native symbol-library mismatch warnings without changing any schematic sheet, instance, UUID, pin or wire. Fresh generation also writes these libraries.

## PCB and enclosure integration decisions

The board is nominally 33 × 48 × 1.6 mm, four copper layers, with SMT assembly on B.Cu. An independent sealed speaker cup and flat printed rear cap replace the PCB baffle used in A2. This permits ordinary tented vias below the cup and avoids expensive filled vias. The cap has a sealed perimeter and positive mechanical retention.

Place the module antenna beyond the board edge and enforce its actual all-layer keepout. Keep the battery, USB shell, fasteners, test pads and harness away from the antenna. Nearby quiet module bypass/RC parts follow the manufacturer's reference practice; this does not claim 15 mm clearance to every small PCB component. The compact polymer housing is closer than the literal 15 mm air-space recommendation. This practical size tradeoff is explicit; end-product radio performance still requires testing.

The parent added a SN74LVC1G97 Schmitt-input gate configured as AND, so BUCK_EN going low forces amplifier mute before the MCU rail decays. Its partial-power-down leakage, output voltage and slow enable edges were checked; a 2 kΩ series resistor and 4.7 kΩ SD pull-down retain an off state even at the specified gate leakage. Firmware still must mute before stopping I2S. This is not a claim of protection against every uncontrolled supply fault. The firmware contract also distinguishes hardware reset from ESP-IDF’s `gpio_reset_pin()`, which enables a pull-up: GPIO4/10 must be driven explicitly low with pull-ups disabled during initialization and teardown.

The parent requested ADC filters close to the MCU, short regulator loops and a continuous ground reference beneath the USB pair. The bring-up instructions were corrected to use ADI’s 8 Ω + 68 µH series test load; a bare resistor is inappropriate for qualifying the filterless output. Case checks must use actual PCB placement and pad coordinates, not nominal placeholder bodies. The selected pack’s product photo shows its factory-taped wires exiting at a corner. Orient that corner toward the connector. The case models both the nominal 25 mm cable and the 20 mm short end of its tolerance without an extension. A pack revision with a central cable exit must be checked separately; preserve the factory tape and strain relief.

## Final PCB verification

The canonical board SHA-256 is `b3fc221e9456d449a818e42696b794627fd458413fd4c3f9182eb1ac268cf4d2`. The compatible native KiCad copy is `51423101bbd634217f85c1eee310a9ca6e33e65c64f5629a58d9350582a5f0b2`. [pcb-validation.json](pcb-validation.json) binds the layout reports and fabrication manifest to these files.

- Rust full DRC and native KiCad 9.0.2: zero errors, warnings and open connections, with library checks enabled.
- The earlier J1/U1 mismatch warnings are resolved in the project footprint libraries and generator. Both now include the reviewed solid ground connections, matching USB NPTH layers and module outline-silk removal. U1's library antenna rule area explicitly names the board's four copper layers, matching the placed rule area. Board-level U1/pin-1 markings remain. The reviewed PCB file is byte-identical to the prior checked revision; pad geometry, mask/paste margins, copper and actual antenna exclusion are unchanged. [footprint-overrides.json](footprint-overrides.json) now verifies equality and accepts no mismatch warnings.
- All 90 footprints pass complete pad/custom-polygon checks. The PCB matches all 264 logical schematic nodes and 63 net partitions. Native in-memory readback independently matches 291 physical pads, 824 copper items and all 180 Reference/Value visibility states. The complete physical AST also matches after explicit compatibility normalization; active process flags are not silently discarded.
- Every one of the 113 via drills is checked against actual paste apertures, including same-net and paste-only polygons. Minimum drill-to-paste gap is 0.20 mm; minimum annulus is 0.13 mm. All vias are tented on both faces. There are four NPTH locating holes.
- Filled ground forms one connected region with all 95 ground pads; no stranded pads or copper islands remain. All small ground connections that needed solid pours have explicit settings.
- Native filled-copper sampling finds ground under all 4,920 sampled points across the coupled USB main traces, and across the wider ±0.7662 mm band. This checks actual filled copper, beyond merely checking rule-area boundaries. Connector/resistor/ESD launches remain short nonuniform sections.
- Full planar MCU-to-connector paths are DP 41.968/44.278 mm and DN 41.732/39.422 mm for the A/B contacts, with two series via sites per line. Worst launch skew is about 4.86 mm; this is a geometry estimate, not a propagation-delay measurement. The strictly coupled portions are 24.140/24.488 mm. The USB planning model and complete path method are retained in the USB reports.

The style pass accepted 73 clearance-guarded chain simplifications and removed four unnecessary signal vias. A longer clock branch remains because shorter trials conflicted with the connector, temperature-sensor routing and reference plane. ADC filters face their MCU pins, probe groups have local ground pads, and speaker output probe stubs are short.

Independent native checking caught three via-annulus overlaps with the USB keepout that this kicad-rs version missed. These vias were moved or removed without reducing the rule area. A separate failing tool fixture is preserved outside the hardware package. The final reference sampling also caught and corrected a short ground pullback caused by a neighboring BUCK_EN trace. Neither clean DRC alone nor visual inspection was treated as sufficient evidence.

## Final case and deliverables

The case is bound to the same final PCB hash, all 90 poses and 117 drills. Its 2,994 live checks pass with zero failures, including native/STEP/STL agreement, component and battery clearance, cap retention, case opening, fasteners and probe access. The parent separately read all three binary STLs: they are closed, consistently wound meshes with positive volume and no degenerate triangles. Total solid plastic is 17.2366 cm³.

The three printed parts use two ordinary M2 × 10 screws and nuts. The final assembly instructions solder LS1/J3 outside the case before fitting the cell, mate the battery last with power OFF, and unplug it before lifting the PCB during service. The selected pack’s corner-exit cable and sensor are represented explicitly; an older cable-exit revision needs a fit check.

The enclosure print ZIP includes native FreeCAD, STEP, STL, source and assembly/service guidance. The electronics CAD-review ZIP includes the exact BOM, source, proof reports and native-exported bare-PCB fabrication files. All archive payload hashes are verified. No supplier-verified CPL or PCBA order is included. In particular, check any stock USB4110 export rule against the custom footprint name, preserve the intended module overhang/panel clearance and verify the supplier’s assembled preview.

Streaming firmware and a sender still need implementation. Physical tests remain for charger/NTC thresholds, cell current, shutdown sequencing, USB, radio performance, speaker inductance/carrier heating, closed-case sound level and calibration response. The compact antenna housing tradeoff and the supplier reflow-profile question remain explicit; neither is certified by these CAD checks.

## Library warning cleanup

The final native and Rust ERC/DRC reports all contain zero errors and warnings, with no open PCB connections. The six symbol libraries and the J1/U1 footprint definitions are synchronized with the reviewed design. No warning exclusions or rule severities were changed. Native KiCad's footprint comparator independently accepts all 90 footprints. Negative controls detect changed pad geometry on J1/U1 and produce 30 symbol-library warnings after a temporary resistor-library pin change. Fresh schematic generation also passes native and Rust ERC, with all 264 pin nodes and 63 net partitions preserved. All ten custom footprints reproduce byte-for-byte from the updated footprint generator.

The immutable-file check compares against commit `4bc4232`: the six schematic sheets, PCB, project rules, frozen netlist, BOM, fabrication files and case ZIP are byte-identical. Only the project libraries, generation/checking scripts, evidence and documentation change. See [library-consistency.json](library-consistency.json) and its reproducible checker. The review packager now requires zero ERC/DRC warning counts and validates report hashes as well as source hashes.

## Sources

- [Espressif module](https://documentation.espressif.com/esp32-c3-mini-1_datasheet_en.html) and [layout guidelines](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32c3/pcb-layout-design.html).
- [BQ24072T](https://www.ti.com/lit/ds/symlink/bq24072t.pdf), [TPS631000](https://www.ti.com/lit/ds/symlink/tps631000.pdf), [TPS3839](https://www.ti.com/lit/ds/symlink/tps3839.pdf).
- [MAX98357A](https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf) and [exact ADI 90-0031 land drawing](https://mds.analog.com/api/public/content/90-0031.pdf).
- Exact pack, temperature sensor, capacitor curves and dated catalog evidence are retained in the battery and cost directories.
