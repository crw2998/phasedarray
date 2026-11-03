# Primary sources, pin maps and footprint decisions

The BOM identifies selected electrical parts. It is not a reserved-stock list or an assembly-house component match. Check availability, lifecycle, exact ordering suffixes, assembly capability and substituted part specifications before purchasing. Test pads have no purchased component. BT1 is a holder; the cell is a separate hand-supplied item.

## Radio and clocks

**U1 — Raytac MDBT42Q-512KV2, nRF52832 module.** The [Raytac module specification](https://www.raytac.com/upload/download_files/38a8a4a0aff945d8484507d60058109b.pdf) controls module land geometry, supply/DC/DC connections and antenna exclusions. The stock `RF_Module:Raytac_MDBT42Q` footprint provides the 41-pad mapping. The module contains its RF crystal and matching; the external 32.768 kHz crystal serves the low-frequency clock, not audio sample timing. The [Nordic nRF52832 product specification](https://docs.nordicsemi.com/bundle/ps_nrf52832/page/keyfeatures_html5.html) controls I2S timing, GPIO, EasyDMA, clock requests, SAADC and electrical limits.

Module GND pads are 1, 12, 24 and 39. VDD is pad11, DEC4 pad9, DCC pad10, XL1 pad13, XL2 pad14. SWDCLK/SWDIO are pads36/37; pad35 is P0.21/RESET. The detailed signal mapping is in the firmware contract. Verify all stock pin mappings against the manufacturer drawing rather than relying on similar-looking module variants.

Two deliberate footprint-instance changes are important:

1. The small internal *top-layer no-ground-pad* exclusion keeps tracks, vias and pours out while allowing the module's intended GPIO landing pads. It is distinct from the main antenna exclusion. The manufacturer's recommended pad layout supports this interpretation.
2. Unused inner pads **40/P0.24 and 41/P0.23 have no F.Paste aperture**. Raytac Rev.P p6 warns that excess paste on these optional unused inner pads can lift the module. Their copper, mask and logical no-connect identities remain intact. The assembler must not add paste back to those pads.

The main antenna exclusion extends across the full board width at y=0..4.8 mm on every copper layer. Keep the battery, metal fasteners, wiring and enclosure features out of the antenna region too. The board keepout alone cannot enforce the surrounding three-dimensional environment.

**L1/L2/C4 — external DC/DC network.** LQM18PN100MFRL (10 µH), LQG15HS15NJ02D (15 nH) and GRM188R71C105KA12D (1 µF) follow the explicit Raytac reference network. The module also contains DEC4 capacitance; C4 was retained after reviewing the vendor reference rather than inferred from a generic bare-chip schematic. L1 uses 0603 inductor lands and L2 0402. C5/C6 provide local rail bulk and bypassing.

**Y1 — ABS06-32.768KHZ-6-T.** The [Abracon ABS06 specification](https://abracon.com/Resonators/ABS06.pdf) controls the 2.0 × 1.2 mm two-pad crystal. Two 9 pF C0G load capacitors give 4.5 pF series-equivalent load plus PCB/module stray capacitance. The intended 6 pF load therefore assumes about 1.5 pF stray; actual low-frequency clock accuracy requires qualification. Audio explicitly uses the radio module's HFXO-derived clock and does not rely on this load estimate.

## Power conversion and protection

**U3 — TPS63900DSKR.** The [TI data sheet](https://www.ti.com/lit/ds/symlink/tps63900.pdf) gives the configuration tables, current-limit behavior, large-capacitance startup support and DSK0010A land pattern. Local footprint `CalSource:WSON-10-1EP_TI_DSK` uses the manufacturer's example: 0.6 × 0.25 mm peripheral lands at x=±1.15 mm, y=−1, −0.5, 0, 0.5, 1 mm, and 1.2 × 2.0 mm ground EP. Stock segmented EP paste windows are retained; the approximate paste coverage is 65%. There are no open via-in-pad holes in the EP.

| TPS63900 pin | Connection |
|---:|---|
| 1 EN | protected/switched +BATT |
| 2 SEL | +BATT, HIGH selects VO2 |
| 3 CFG1 | 30.1 kΩ to GND |
| 4 CFG2 | 1.87 kΩ to GND |
| 5 CFG3 | 13.3 kΩ to GND |
| 6 VOUT | VDD, 3.2 V nominal |
| 7 LX2 | one end of L3 |
| 8 GND | GND |
| 9 LX1 | other end of L3 |
| 10 VIN | +BATT with immediate C18 bypass |
| 11 EP | soldered GND |

CFG resistors use 1% 0402 parts. SEL-high configuration gives the chosen 3.2 V/25 mA nominal operating point; the separate CFG3 table gives a safe 3.0 V fallback when SEL is low. The two output-voltage tables are not interchangeable.

**L3 — Coilcraft XFL4020-222MEC.** The [Coilcraft XFL4020 drawing and specifications](https://www.coilcraft.com/getmedia/50632d43-da1b-4cdb-8ab4-3029cab51df3/xfl4020.pdf) specify 2.2 µH ±20%, 3.5 A at the listed 20% inductance-drop criterion, 23.5 mΩ maximum DCR and 2.1 mm maximum height. Stock `Inductor_SMD:L_Coilcraft_XxL4020` matches this geometry; the actual pad centers are approximately ±1.185 mm. This is not a generic small chip inductor. Keep both LX connections short and local, with immediate ceramic VIN/VOUT bypasses and ground return.

**U2 — TPS3839L30DBZR.** The [TI supervisor data sheet](https://www.ti.com/lit/ds/symlink/tps3839.pdf) maps SOT-23 pin1=GND, pin2=active-low RESET/POWER_OK, pin3=VDD. The L30 variant has 2.63 V nominal threshold. Its push-pull signal drives both the MCU and the audio AND gate; no pullup is required. See the operating-window report for the exact threshold bounds and response-time limitation.

**Q1 — DMP1045U-7.** The [Diodes Incorporated data sheet](https://www.diodes.com/assets/Datasheets/DMP1045U.pdf) controls pin1=gate, pin2=source, pin3=drain. The switched battery feeds drain; source is protected +BATT; gate goes to GND. This provides reverse-cell protection. It is not a regulated current limiter or a cell charger.

**BT1 — MPD BC-2003.** The [MPD drawing](https://www.memoryprotectiondevices.com/datasheets/BC-2003.pdf) controls holder, coin position and insertion/latch clearance. Stock `Battery:BatteryHolder_MPD_BC2003_1x2032` is on the back. A kicad-rs round-trip arc-endpoint defect produced a microscopic gap in its curved courtyard; the instance replaces that courtyard with a conservative closed rectangle, 26.9 × 20.496 mm. Pad copper, polarity and body coordinates are unchanged. The negative cell-pressure contact has no paste; do not treat it as an ordinary SMT solder land.

**Cell — Murata CR2032R, supplied separately.** The [high-drain specification](https://www.murata.com/-/media/webrenewal/products/batteries/micro/cr/high-drain/ds-cr2032r-004-je_202307.ashx?la=en) and [Murata discharge comparison](https://www.murata.com/-/media/webrenewal/products/batteries/micro/cr/ds-cmp-002-je-cr2032-cr2450.ashx?la=en) support the selected pulse-capable chemistry/format. They do not guarantee the available capacity under our continuous streaming load. Never charge this primary cell. A standard CR2032 is not a qualified substitute.

**S1 — PCM12SMTR.** Use the exact stock `Button_Switch_SMD:SW_SPDT_PCM12` land pattern and manufacturer mechanical drawing. Schematic common pin2 connects to the cell; 1–2 closes the ON path, 2–3 leaves it OFF. PCB rotation is 270° at (3,35.3) mm so the actuator faces the outer edge. PCB footprint +Y and raw STEP model Y conventions differ; the enclosure review explicitly reflects STEP Y before transforming the rotation. Locating pegs project 0.5 mm into the 1.6 mm PCB and do not reach the underside holder. Do not infer the sliding ON direction from a rendered model without checking contact numbering.

## Digital amplifier

**U4 — MAX98360AEFB+T.** Use the A revision's standard I2S/fast-start behavior. The [MAX98360 data sheet](https://www.analog.com/media/en/technical-documentation/data-sheets/MAX98360A-MAX98360D.pdf), [outline 21-100376](https://mds.analog.com/api/public/content/21-100376.pdf) and [land pattern 90-100123](https://mds.analog.com/api/public/content/90-100123.pdf) define a 2 × 2 mm, 10-pin FC2QFN package, 0.5 mm pitch and 0.6 mm maximum height. It is **not** a generic symmetric QFN-10 and has no separate exposed pad. Local `CalSource:FC2QFN-10_2x2mm_P0.5mm` follows the asymmetric manufacturer land drawing.

Top-view coordinates, x right/y down, millimeters relative to package center:

| Pin | Function | Land center x,y | Land size x,y |
|---:|---|---|---|
| 1 | GND | −0.975, −0.500 | 0.750 × 0.250 |
| 2 | OUTN | −0.775, 0 | 1.150 × 0.250 |
| 3 | OUTP | −0.975, +0.500 | 0.750 × 0.250 |
| 4 | VDD | −0.250, +0.925 | 0.250 × 0.850 |
| 5 | GND | +0.250, +0.775 | 0.250 × 1.150 |
| 6 | EN | +0.975, +0.500 | 0.750 × 0.250 |
| 7 | GAIN_SLOT | +0.975, 0 | 0.750 × 0.250 |
| 8 | DAI2 / DIN | +0.975, −0.500 | 0.750 × 0.250 |
| 9 | DAI0 / BCLK | +0.250, −0.975 | 0.250 × 0.750 |
| 10 | DAI1 / LRCLK | −0.250, −0.975 | 0.250 × 0.750 |

R2 is 100 kΩ to GND, selecting −3 dB nominal gain. Both ground pins must be soldered. C13/C14 provide local 10 µF/100 nF supply bypassing. The driver sends a close PWM pair to external hand-solder lands, followed by short twisted speaker leads. The speaker is not an SMT assembly item.

**U5 — SN74AUP1G08DCKR.** The [TI data sheet](https://www.ti.com/lit/ds/symlink/sn74aup1g08.pdf) maps SC-70 pin1=A, pin2=B, pin3=GND, pin4=Y, pin5=VCC. AUDIO_EN and POWER_OK are ANDed into AMP_RUN. R1 pulls AUDIO_EN low during MCU reset. U5 does not implement a fault latch; firmware must clear and latch its request.

## Capacitors, resistors and speaker

| References | Selected MPN | Role / package |
|---|---|---|
| C1–C3 | GRM32ER60J107ME20L | 100 µF, 6.3 V, X5R, 1210 input buffer |
| C4 | GRM188R71C105KA12D | 1 µF, 16 V, X7R, 0603 DEC4 reference network |
| C5, C13, C18 | GRM188R60J106ME47D | 10 µF, 6.3 V, X5R, 0603 local bulk |
| C6, C14–C16 | GRM188R71C104KA01D | 100 nF, 16 V, X7R, 0603 local bypass |
| C7, C8 | GRM1555C1H9R0DA01D | 9 pF C0G, 0402 crystal load |
| C9 | GRM188R60J226MEA0D | 22 µF, 6.3 V, X5R, 0603 converter output ceramic |
| C10–C12 | 6TPE330MIL | 330 µF, 6.3 V polymer tantalum, polarized 7343 |
| C17 | GRM1885C1H103JA01D | 10 nF C0G, 0603 ADC filter |
| R1, R2, R7 | RC0603FR-07100KL | 100 kΩ, 1%, 0603 |
| R3 | RC0402FR-0730K1L | 30.1 kΩ, 1%, 0402 CFG1 |
| R4 | RC0402FR-071K87L | 1.87 kΩ, 1%, 0402 CFG2 |
| R5 | RC0402FR-0713K3L | 13.3 kΩ, 1%, 0402 CFG3 |
| R6 | RC0603FR-07200KL | 200 kΩ, 1%, 0603 ADC divider |

The Murata component lookup at [Murata SimSurfing](https://ds.murata.co.jp/simsurfing/index.html) supplies part-specific DC-bias/impedance data. Confirm effective capacitance rather than adding nominal MLCC values. The [Panasonic 6TPE330MIL page](https://na.industrial.panasonic.com/products/capacitors/polymer-capacitors/poscap-tantalum-polymer/series/13064/model/13140) specifies reservoir dimensions, ESR, tolerance and leakage. Stock `CP_EIA-7343-31_Kemet-D` provides compatible body/electrode geometry; the family label in that footprint name is not a request to purchase a different capacitor. Capacitor pin1 is positive. The selected body height is below the conservative 3.1 mm enclosure envelope.

**LS1 — PUI AS01508MR-6-R.** The [manufacturer drawing](https://puiaudio.com/file/specs-AS01508MR-6-R.pdf) specifies a 15 mm × 4.4 mm wire-connected dynamic speaker. `CalSource:AS01508MR_CaseMounted_2Wire` is a logical device and a pair of PCB wire lands; it is excluded from placement export. Its drawn speaker circle is an assembly reference, not an SMT body sitting on the PCB. Fit and seal the actual speaker into the printed front ledge, keep rear vents clear, and connect positive/negative according to the final assembly drawing. The case, gasket and speaker are separate procurement/assembly items.

Before ordering, reconcile the generated BOM's exact MPN strings against current manufacturer/distributor listings. Preserve polarity, dielectric/voltage, regulator configuration resistor values, package land geometry and the specified high-drain cell when considering substitutes.
