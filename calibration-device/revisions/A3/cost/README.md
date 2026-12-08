# A3 component cost and qualification handoff — 2026-11-06

This audit matches the frozen A3 schematic BOM in `../exports/bom.csv`: **60 SMT placements, 30 distinct SMT MPNs, and two hand-fitted items**. Every SMT MPN and JLC C-code matches the saved catalog exactly. All 60 SMT placements are on the bottom face. `bom-audit.json` records the source SHA-256, counts and match result. Costs are estimates, **not a factory quote or production approval**; PCB fabrication, process acceptance and final assembly review remain open. A2 is unchanged.

## Exact selections and files

`selected-parts.json` and `selected-parts.csv` contain schematic references and quantities, exact manufacturer names, MPNs, JLC C-codes, package/footprint, available/reserved stock, assembly minimum, fixed attrition, reel quantity, public assembly-price tiers, and Basic/Preferred flags. `build_cost_model.py` reads quantities directly from the authoritative BOM and matches public API snapshots in `catalog-2026-11-06/`; it fails on any exact MPN/code mismatch or insufficient quoted stock. `query_catalog.py` performs read-only searches. The saved catalog evidence includes the final shutdown-gate and temperature-divider selections. Keyword matches from a different manufacturer are never treated as the same approved part.

The main component choices are:

| Function | Part | JLC | USD each at 1 / 10 / 100 |
|---|---|---|---|
| MCU/radio | ESP32-C3-MINI-1-N4 | C2838502 | 3.0515 / 2.6865 / 2.1331 |
| Audio | MAX98357AETE+T | C910544 | 1.3097 / 1.1444 / 0.8742 |
| Charger/power path | BQ24072TRGTR, voltage-based TS | C129319 | 2.2641 / 1.9138 / 1.4685 |
| 3.3 V buck-boost | TPS631000DRLR | C5219190 | 0.4813 / 0.3700 / 0.2669 |
| SYS undervoltage supervisor | TPS3839G33DBZR | C485802 | 0.4044 / 0.3160 / 0.2292 |
| 1 µH regulator inductor | DFE252012P-1R0M=P2 | C882955 | 0.1192 / 0.1192 / 0.0970 |
| USB-C, all SMT including shell | USB4110-GF-A | C5143397 | 1.3981 / 1.1345 / 0.8251 |
| Genuine JST-PH battery header | S2B-PH-SM4-TB(LF)(SN) | C295747 | 0.2265 / 0.2265 / 0.1805 |

N4X returned no public JLC catalog match. N4 is the available prototype module; the current Espressif datasheet marks it NRND. Do not substitute N4-A ExpressLink firmware modules. Recheck N4X availability for subsequent production; verify mechanical/pin compatibility before changing the BOM.

Useful common-value choices reduce feeder fees: 560 kΩ / 100 kΩ TPS feedback; 39.0 kΩ / 30.0 kΩ TS network; Basic 10 nF C57112, green 0805 LED C2297, 100 nF C14663, 1 µF C15849, 10 µF C15850 and 22 µF C12891. ISET is **2.94 kΩ 1% C22909**, not 3.00 kΩ 1%: the latter's high tolerance exceeds the charger's 3 kΩ limit. R2 uses the common 4.7 kΩ value and must remain fitted: TI says an open ILIM pin disables all charging, and startup checks ILIM for a short even in USB modes. EN2 remains low for USB100/USB500 operation, so R2 does not set the active input-current limit.

The frozen BOM includes MK-12C02-G025 C778186 SMT slide switch; two Basic TS-1187A-B-A-B C318884 buttons; one Basic KT-0805G C2297 charging LED; and ProTek SRV05-4-P-T7 C85364 Preferred 4-line USB/CC ESD array with internal VBUS TVS. The array has 5 V stand-off and 5 pF maximum line capacitance. Its specified leakage is given at 5 V; verify the intended maximum USB supply and CC classification margin during circuit review. ST USBLC6-4SC6 C111212 provides a 5.25 V leakage specification and is an alternative, at one additional Economic feeder fee. It is not included in this final BOM estimate. An additional external VBUS TVS, if required by review, would change the BOM and estimate. Neither a TVS nor charger OVP authorizes USB-PD negotiation.

## Charger and battery decisions

Use the selected protected Adafruit 4237 350 mAh pack and a separate Semitec 103JT-025 thermistor physically coupled to its pouch. The pack has no factory NTC. See the battery sourcing notes for the exact pack and connector polarity check. Do not substitute a fixed resistor for the temperature sensor.

BQ24072TRGTR supports PowerPath, independent system/charge current and battery supplementation. Configure approximately **303 mA fast charge** with 2.94 kΩ; factor and resistor limits give approximately 268–335 mA, below the pack's 350 mA maximum. The T variant specifies 300–1500 mA programmed fast charge; 100 mA resistor programming is not qualified. USB input starts in USB100. Firmware may select USB500 only after valid source advertisement/enumeration. Input limiting and system demand reduce actual charge current. Termination is nominally 10% of programmed current in USB500 and 3.3% in USB100; timers slow or termination suspends when power-management loops limit current. Keep safety timers and termination enabled. Do not retain older notes describing a fixed 100 mA battery charge setting.

Temperature network: VBUS → 39.0 kΩ → NTC node; node → 30.0 kΩ → GND; 103JT-025 in parallel with 30.0 kΩ; node → 100 kΩ → TS. This follows TI's voltage-based TS arrangement, including the protective series resistor. Nominal actual-R/T model trip temperatures are 4.41 °C and35.42 °C. Enumerating 1% resistor/R25/B tolerances and full IC thresholds gives cold **2.23–6.49 °C**, hot **33.08–37.83 °C**. Using the actual Semitec R/T values at 0 °C and log interpolation at 45 °C gives TS/VBUS 0.26470 minimum at 0 °C (>0.255 cold maximum), and 0.09995 maximum at 45 °C (<0.120 hot minimum). NTC open causes a cold fault; NTC short causes a hot fault.

These calculations **do not establish an unconditional safety guarantee**. TI does not specify a maximum TS input leakage; the 100 kΩ series resistor makes leakage relevant. The hot-boundary source-leakage remaining budget is roughly832 nA; the cold-boundary sink-leakage allowance is379 nA at 4.35 V including node source impedance. The R/T interpolation, typical curve, thermal attachment lag and long-term drift also need qualification. Bench-test charge inhibition with resistance substitution and a controlled temperature reference before charging unattended. A3 has no direct firmware readback of the cell temperature; qualification relies on the hardware charger and physically attached sensor. The reproduction script `../generator/check_ts_window.py` records all corner assumptions and leakage allowances in `../review/ts-window.json`. The earlier warm cutoff adds about5.5 °C of thermal-lag margin for charging in a quiet room. The rejected non-T BQ24072/BQ24074 direct 10 kΩ TS arrangement naturally permits about 0–50 °C; BQ25185 likewise does not automatically solve this pack's 45 °C limit.

## Regulator qualification

TPS631000 supplies 3.3 V across the selected battery/SYS range. TI's reference inductor DFE252012P-1R0M=P2 is 1 µH, 4.3 A saturation, 42 mΩ and 2.5 × 2.0 × 1.2 mm. At 500 mA output, 2.7 V input, 90% efficiency, 0.8 µH and 2.2 MHz, boost steady-state peak current is about 0.82 A; even a 1.5 A output stress estimate remains below its 4.3 A rating with 20% allowance. Switching limit/startup behavior still require measurement. The battery's 525 mA continuous rating, wiring resistance, radio peaks and amplifier output limit, rather than the regulator's headline current rating, constrain whole-device operation. Keep the audio amplifier on SYS and use a limiter; the cheap regulator does not create extra battery capability.

The regulator needs at least 4.2 µF effective input and 10.4 µF effective output for 3.3 V. The captured Samsung primary curve for **CL31A226KAHNNNE, 22 µF / 25 V X5R 1206, Basic C12891** gives typical 17.49 µF at 3.3 V, 14.86 µF at 4.425 V. Applying -10% initial and -15% temperature allowances gives 13.38 and 11.37 µF respectively. One therefore clears either minimum under that model; two output capacitors improve transient reserve. The final BOM contains six of these capacitors: C2/C3 at charger BAT/SYS, C4 at regulator input, C5/C6 at regulator output and C21 at the amplifier. Its five100 nF bypasses, two 1 µF, one 10 µF and two 10 nF parts are priced at their actual quantities. The DC-bias curves are typical, not guaranteed statistical lower bounds; aging and board measurements remain required. The raw page and extracted curve are in `datasheets/`.

The hardware shutdown circuit uses TI SN74LVC1G97DBVR C128411, one extra100nF C23 and one4.7k SD pull-down R24; R21 changes to Basic2k C22975. The gate's Schmitt inputs avoid adding an input-slew qualification on BUCK_EN. All are included in the authoritative BOM and estimates below.

## Cost allowance

The audited schematic BOM has **30 distinct SMT MPNs, 60 placements and11 fee-bearing Extended types**; Basic/Preferred status is from the API snapshot. All selections have sufficient snapshot assembly stock for the 100-unit scenario including modeled minimums/attrition. Stock is not reserved. `cost-estimates.json` itemizes required and charged quantities, including API assembly minimums and fixed attrition. Private-inventory purchase minimums are retained for reference but are not substituted for assembly stock pricing. If a final PCB change alters the BOM, regenerate the audit and review any intentional count changes.

The modeled public assembly quantity is `max(usage + API fixed attrition + modeled additional reel attrition, API assembly minimum)`. This is an estimate against the public assembly catalog, not a universal JLC quantity rule or final quote. Private-inventory purchases can apply procurement minimums and attrition differently; a private purchase form's automatically filled quantity must be checked directly. No private purchase, inventory reservation, cart or supplier order was created.

| Assembled units | Service | Components each incl minimums/attrition | Components + modeled service each | Assembled-PCB planning range |
|---:|---|---:|---:|---:|
| 2 | Economic, conditional | $13.40 | $40.46 | $45–65 |
| 2 | Standard, single face | $13.40 | $66.99 | $75–100 |
| 10 | Economic, conditional | $9.61 | $16.82 | $19–25 |
| 10 | Standard, single face | $9.61 | $22.13 | $25–35 |
| 100 | Standard, single face | $7.24 | $9.84 | $11–15 |

Service estimates use published setup/stencil/feeder fees, a **250-joint per board allowance** and an X-ray budget for three hidden-termination packages per board. The latter counts are explicit costing allowances pending the factory's actual process. Standard includes two fixture units ($16.42 batch) at 2/10 and five ($41.04) at 100; actual panel/fixture decisions may differ. Standard's conditional handling fee is kept separate as $0–14.93 per batch, rather than charged unconditionally. Subtotals exclude PCB fab/panelization, conditional handling, shipping/tax, printed case, wiring/tape, final hand assembly and firmware. The assembled-PCB ranges allow for fabrication/panelization and uncertainty but are not quotes.

Separately sourced device materials are explicit in the JSON and are not SMT placements:

| Item | Per device at 2 units | At 10 | At 100 |
|---|---:|---:|---:|
| Adafruit 4237 protected 350 mAh pack, factory JST-PH lead | $5.95 | $5.36 | $4.76 |
| Semitec 103JT-025 external thermistor, schematic J3 | $0.67 | $0.635 | $0.503 |
| PUI AS01508MR-6-R speaker, schematic LS1 | $3.61 | $2.755 | $2.1356 |
| Total separate materials | **$10.23** | **$8.75** | **$7.3986** |

These purchase tiers come from the battery/sourcing research, exclude their separate shipping/tax and do not include the labor or tape/wires to bond the NTC to the pouch. The battery itself is external to the schematic's two hand-fitted BOM line items. The PCB's genuine JST-PH socket is included in JLC component cost; the pack's mating lead is supplied with the battery. Do not add a second paid battery connector cable without a mechanical reason.

See [battery sourcing](../battery/README.md) and [its source table](../battery/sourcing.csv) for the selected protected pack and external thermistor. Speaker pricing is the existing project sourcing estimate; reconfirm it with the separate component supplier when ordering.

Economic is **conditional** on actual package/board/process eligibility and is limited to 50 units. One-sided SMT avoids double-sided placement cost, but does not guarantee Economic acceptance. Espressif recommends one reflow at 235–250 °C peak; JLC publishes a generic Economic profile of 255±5 °C. Obtain process compatibility confirmation. **Standard also needs confirmation of its actual profile; choosing it is not itself proof of compatibility.** Its 2/10 comparisons above show the cost fallback without assuming the process is already approved. The final design uses all-SMT USB4110 rather than USB4105's through-hole shell stakes; verify case support for insertion forces. Hand assembly remains for the wired speaker, protected cell and external thermistor.

## Primary references

- [BQ24072T datasheet](https://www.ti.com/lit/ds/symlink/bq24072t.pdf): charger, TS divider, electrical limits and layout.
- [TPS631000 datasheet](https://www.ti.com/lit/ds/symlink/tps631000.pdf): inductor, capacitance, output divider and placement.
- [Samsung capacitor characteristics](https://product.samsungsem.com/mlcc/CL31A226KAHNNN.do): captured original graph.
- [Semitec JT thermistor](https://www.semitec-global.com/uploads/2022/01/P9-JT-Thermistor.pdf): exact sensor R/T and physical handling.
- [GCT USB4110](https://gct.co/connector/usb4110): 16 contacts, all-SMT shell stakes, 20,000 mating cycles, drawing.
- [ProTek SRV05-4](https://protekdevices.com/wp-content/uploads/datasheets/srv05_4.pdf), [ST USBLC6-4](https://www.st.com/resource/en/datasheet/usblc6-4.pdf): USB/CC protection alternatives.
- [Espressif C3 MINI module](https://www.espressif.com/documentation/esp32-c3-mini-1_datasheet_en.pdf), [MAX98357](https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf): module/process and amplifier constraints, to be reviewed in final schematic.
- [JLC assembly prices](https://jlcpcb.com/help/article/pcb-assembly-price), [assembly capabilities](https://jlcpcb.com/capabilities/pcb-assembly-capabilities): current service assumptions.
