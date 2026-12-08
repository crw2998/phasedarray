# Independent A4 hardware paper review — 2026-11-06

## Root disposition after corrections

The stale shutdown/temperature entry points and BT1 datasheet link identified below are now corrected. Current/fresh ERC and complete 95/274/66 memberships pass; metadata-source and five deliberate source/topology negative controls verify the fixes. The corrected capacitor screen is also self-contained in this revision's archived curve files. The original findings remain as the independent audit trail. Physical and supplier qualifications below remain open.

The guarded prototype operating window is defensible on paper. I found no additional pin assignment, net topology or exact-part/package mismatch in the reviewed schematic and procurement BOM. This does **not** qualify the battery-only radio/audio modes, charging compatibility, finished PCB, enclosure or firmware. No firmware has been implemented.

Scope: final hierarchical schematic and board-facing netlist, the independently generated `.calibration-a4-style-repro` schematic/netlist, procurement BOM, primary manufacturer ratings, calculation sources, firmware contract, cost and battery instructions. Placement/routing and case were in progress and were deliberately not approved or bound to old PCB hashes.

BOM SHA256: `77b63f3a02666fb2f2e700850912333bf37efb6f5163621431ed428665ae214b`.

## Concrete findings

1. **Medium — stale verification entry points.** `generator/check_amp_shutdown.py` still calculates the former R21=2k/R24=4.7k network. `review/check_temperature_window.py` still selects 39k/30k rather than the final 49.9k/100k network. They can write apparently passing reports for values absent from the source schematic. The current `generator/check_inventory_window.py` and `generator/check_ts_window.py` use the correct values. Update, remove or explicitly archive the old entry points and make active calculations reject source-value mismatches. Reported to root; these files were not edited by this reviewer.
2. **Low — broken BT1 datasheet link.** BT1 points to `${KIPRJMOD}/../battery/C5154896.pdf`; the archived source is `battery/FLY-502728-390-C5154896.pdf`. Exact MPN and procurement identity are correct, but opening that schematic link fails. Reported to root for its schematic owner.
3. **Low — nominal voltages were used as capacitor corner points; corrected in this review with root authorization.** BQ24072T permits BAT4.24V plus OUT tracking offset270mV, so use SYS4.51V, and use the qualified rail ceiling3.40V instead of nominal3.3V. Added `cost/check_capacitor_window.py` / `capacitor-window.json`, and corrected the narrowly related statements in `docs/circuit.md` and `cost/README.md`. All capacitor screens still pass; no substitution is required. Prior nominal curve points remain useful comparison data.

## Independent checks performed

I read the calculation code rather than relying on saved PASS flags, and recomputed these quantities separately without importing the existing checker modules:

| Check | Independent result | Practical limit |
|---|---:|---|
| ISET2.94k,1%, TI factor797–975AΩ |268.40–334.98mA; nominal302.72mA |Below pack390mA; maximum resistor2969.4Ω is below TI3kΩ programming limit |
| Buck560k/100k,1%, VFB495–505mV |3.21211–3.39013V static |Within C3 operating range; transients must stay within the modeled3.40V ceiling |
| Battery/CC divider1M/(100k+100k) |Ratio0.163907–0.169463;718.52mV max at4.24V |Below calibrated ATTEN0 upper range750mV |
| ADC static estimate at3.65V |About121.24mV battery-referred including ±10mV ADC term |Retained160mV allowance is not a measured RF/latency bound |
| Final TS network with R25/B/resistor/threshold corners |Cold6.187–9.142°C; hot30.175–34.297°C |Narrow room-temperature charging; leakage/curve/attachment/lag remain conditional |
| SD_MODE high / low / power-off leakage |1.62744V /68.742mV /21.772mV |Above1.5V LEFT threshold; below80mV shutdown threshold at the stated valid supply conditions |
| Battery current at3.2VSYS,3.4Vrail,85% efficiency |345.5mA runtime;342.5mA muted startup |Conditional allocations250mA+33mA /270mA+5mA, not measured chip maxima |
| Unrestricted350mA rail plus33mA directSYS |470.5mA |Not permitted from this390mA pack |

Primary checks included the exact BQ24072**T** voltage-TS variant, its pin table, USB100/500 truth table, termination/timer options, float voltage and PowerPath drop; TPS631000 capacitance requirements and FB limits; TPS3839**G33** thresholds; MAX98357AETE+T pinout, channel thresholds, shutdown/leakage arrangement and filterless speaker requirement; and TI SN74LVC1G97DBVR pinout and truth table. IN1 grounded makes the actual IN0=AMP_EN / IN2=BUCK_EN wiring an AND. Both speaker terminals remain bridge outputs, never ground.

The actual library pin positions and real wires independently connect BT1 positive to J2.1 and negative to J2.2, with the two paths distinct. BT1 is BOM-included, excluded from PCB and position files, and has no footprint. All67 physical procurement references match the schematic netlist's MPN, value and footprint; sourcing C-codes present in the schematic also agree. Some original functional symbols keep only MPN and obtain their C-code from the checked BOM mapping. The raw kicad-rs offboard metadata normalization is explicit, rather than silently treating its96-component export as a complete physical netlist. Fresh and frozen physical netlists each contain95 components,274 nodes and66 net partitions.

## Corrected capacitor screen

`capacitor-window.json` binds the current BOM and archived primary curve files by SHA256. Its corrected results are:

| Circuit | Screened effective capacitance | Screen criterion |
|---|---:|---:|
| Charger IN, C1+C7 at5.479V |1.36085µF |1µF |
| Charger BAT/OUT bypass or buck input, one22µF at4.51V |7.18712µF |4.7µF charger engineering screen /4.2µF TI buck minimum |
| Buck output, two22µF at3.40V |17.87045µF |10.4µF TI minimum |
| Amplifier bulk, C8+C21 at4.51V |14.37425µF |10µF ADI application guidance |

These values multiply typical DC-bias curves by initial tolerance, temperature and extra aging allowances. They are engineering screens, not guaranteed population minima. C1+C7 upper nominal tolerance remains6.74µF before small parasitics, within the10µF attachment allocation. The seven22µF parts are actual0805 footprints; bypass/1µF and shared resistors are0402, the essential2.94k/560k remain0603, CC filters are4.7nF100V0603 and USB22Ω resistors are correctly annotated±5%.

## Procurement and manual harness

The independently reconstructed comparison against the **manufactured** E7 controller and D2 microphone BOMs confirms **17 reused /12 new SMT identities**, covering **52 of65 SMT placements**. Each match requires both literal MPN and C-code, not value alone. The29-type SMT list,68-reference procurement list and saved API exact-code identities agree. Historical proposal files are explicitly labeled pre-ECO. No account inventory balance or waived feeder fee is claimed.

| Exact reused MPN | C-code | Placements/device |
|---|---|---:|
| CL05A475MO5NUNC | C318563 | 1 |
| CL21A226MAQNNNE | C45783 | 7 |
| CL05A105KA5NQNC | C52923 | 2 |
| CL05B104KO5NNNC | C1525 | 5 |
| CL21A106KAYNNNE | C15850 | 1 |
| CC0603KRX7R0BB472 | C115052 | 2 |
| SRV05-4.TCT | C13612 | 1 |
| CTL0603FGR3T | C5579781 | 1 |
| TYPE-C-31-M-12 | C165948 | 1 |
| 0402WGF2201TCE | C25879 | 2 |
| 0402WGF1002TCE | C25744 | 6 |
| 0402WGF4992TCE | C25897 | 1 |
| 0402WGF1003TCE | C25741 | 13 |
| 0402WGF1001TCE | C11702 | 2 |
| 0402WGF1004TCE | C26083 | 3 |
| 0402WGF5101TCE | C25905 | 2 |
| 0402WGF220JTCE | C25092 | 2 |

Post-reflow procurement correctly includes the protected FLYOUNG pack, a genuine PHR-2 housing and two qualified contacts without SMT feeder placement claims. C111515/SPH-002T-P0.5S uses conservative insulation OD0.9–1.5mm, AWG30–24; C160351/SPH-004T-P0.5S is the alternative for OD0.5–0.9mm, AWG32–28. The cell's AWG28 designation alone does not choose a contact. Instructions require measuring OD, cutting/restripping past all tinned/wicked strands, qualified tooling/inspection, correct keyed pin-to-pad polarity and checking finished lead reach. No arbitrary connector or crimp-on-tin shortcut is authorized. The battery enters no hot/cleaning process and is mated last; four HRO through-hole shell joints are explicitly separate manual work.

The model transparently excludes unquoted manual crimp, shell soldering, NTC/speaker/case fitting, fabrication, shipping and tax. Public snapshots support modeled2/10 quantities;100 is short89 batteries. Stock is not reserved, and Standard-only battery status does not prove factory acceptance of its manual processing. Modeled subtotals of71.99/26.67/13.67USD per device at2/10/100 are not delivered-device quotes.

## Remaining physical and supplier qualifications

- **Charge compatibility is not closed:** the charger permits4.16–4.24V while the cell specifies4.2V and its protector may trip from4.23V. Existing documents correctly require supplier compatibility confirmation and real charge/termination measurement; early protector cycling and unavailable rated capacity remain possible. The protector is not the normal charging controller.
- The pack permits390mA discharge, with no higher pulse allowance. Current/voltage/efficiency allocations require battery-side burst measurements during boot, full and reduced PHY calibration, RX with ACK/retries/reconnects, audio, USB transitions and low battery. No firmware setting independently enforces a current limit.
- Firmware contract correctly distinguishes pre-start PHY10dBm configuration from runtime`esp_wifi_set_max_tx_power(8)`2dBm after Wi-Fi start, and requires first full calibration on a qualified USB500 source with amp muted. Local ESP-IDFv5.5.1 Kconfig/API/PHY data support those semantics. GPIO4 and GPIO10 are driven low without`gpio_reset_pin()` pull-ups; C3 reset-pin tables do not show a default GPIO4 weak pull-up. Actual image startup behavior remains untested.
- Thermal contact, NTC open/short and true charge-current inhibition must be tested. TS input leakage has no TI maximum; the model's approximately1.58µA sink/1.33µA source allowances are requirements, not measured guarantees.
- ADC calibration/high source impedance, RF noise, analog/software lag and droop must preserve true loaded battery≥3.4V before the initial3.65V indicated stop. SYS UVLO is a backup, not a battery fuel gauge or reboot latch.
- Verify mute timing on OFF/UVLO/slow ramps, amp gain and carrier current, and actual speaker inductance>10µH or add qualified output filtering. Neither baseband RMS limits nor a generic speaker label establish carrier heating or speech loudness.
- Confirm factory crimp and USB shell processing, transport documents, sample plug/wire fit and contact retention. Final PCB placement/routing, supplier placement conventions, antenna/case/acoustic clearances and manufacturing exports remain separate approvals.

Primary sources re-read for this review include the archived FLYOUNG14-page specification, JST PH contact catalog, Semitec JT sheet and TI/ADI PDFs; current primary [Samsung C318563 dimensions](https://product.samsungsem.com/mlcc/CL05A475MO5NUN.do), [C3 datasheet](https://documentation.espressif.com/esp32-c3_datasheet_en.html) and [TI gate datasheet](https://www.ti.com/lit/ds/symlink/sn74lvc1g97.pdf) corroborate the package, ADC/reset and logic details. C318563's actual primary L/W/T tolerances are1.00±0.20/0.50±0.20/0.50±0.20mm; the case owner was informed of its0.70mm maximum height.
