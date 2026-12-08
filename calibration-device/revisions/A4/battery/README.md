# A4 JLC-sourced rechargeable pack

Use **FLYOUNG FLY.502728.390, JLC C5154896**: a factory-protected 3.7 V / 390 mAh pouch pack with two UL1571 AWG28 leads, tinned at their ends. The datasheet supplies the complete protected-pack dimensions and a separate cell drawing. A4 uses the complete pack, not a bare cell with the same size code. A3's Adafruit pack and files remain preserved in A3.

The cell is a **post-reflow wired assembly item, schematic BT1, with no PCB footprint**. J2 remains the genuine JST PH header on the controller PCB. A factory-fitted PH receptacle makes the battery removable for service. This requires explicit manual-processing instructions and a quote; catalog availability does not by itself confirm that JLC has accepted the harness operation. No battery, parts or order have been purchased or reserved.

## Electrical envelope

The primary source is the [FLYOUNG specification](FLY-502728-390-C5154896.pdf), document FLY-502728-A0, supplied through JLC. Its table uses “mAh” in the current rows; the stated C-rates on the 390 mAh cell imply the currents below.

| Parameter | Manufacturer specification / A4 use |
|---|---|
| Capacity | 390 mAh nominal, 380 mAh minimum at the stated 0.2C test |
| Voltage | 3.7 V nominal, 4.2 V charge CV, 3.0 V discharge endpoint |
| Maximum charging current | 1C = **390 mA** |
| Maximum discharge current | 1C = **390 mA**; no higher pulse rating published |
| Operating temperature | Charge 0–45°C; discharge −20–55°C |
| Protector | DW01 + 8205; protection-board overcurrent trip 2–5 A does not increase the cell's 390 mA rating |
| Accessible thermistor | None specified; the two power leads do not provide external NTC sensing |
| Pack resistance | ≤220 mΩ is listed; no guaranteed maximum DC transient-sag curve is supplied |

The retained BQ24072TRGTR charger and 2.94 kΩ±1% ISET give about 303 mA nominal and 335 mA at the modeled maximum, below the pack's 390 mA charge limit. USB100 startup and system load can reduce actual charge current. The final voltage-TS network uses 49.9 kΩ from VBUS, 100 kΩ parallel to the external Semitec 103JT-025, and 100 kΩ series protection into TS. Modeled cold trips are 6.19–9.14°C and hot trips 30.17–34.30°C (nominal 7.68/32.20°C); see [the corner model](../review/ts-window.json). This intentionally restricts charging to a narrower room-temperature window. Open/short inhibition, unbounded chip TS leakage, thermistor curve error, contact and thermal lag still require physical qualification.

A4's initial battery-side operating target is **350 mA**, below the 390 mA absolute operating limit for this pack. That target is not an independent hardware current limiter. Radio startup/calibration, receiving while audio plays, transmit acknowledgments, low state of charge, reset and USB transitions require current measurements. Initially stop at **3.65 V indicated battery** using the final 1M/(100k+100k) ADC divider (1:6 ratio, calibrated ADC1 at 0 dB). Verify that ADC error, noise, filter lag and droop preserve true loaded pack voltage ≥3.4 V; the indicated stop is not a guaranteed true-voltage cutoff. Retain the independent SYS undervoltage backup. Firmware/PHY limits and the model are detailed in the circuit and power-window documents; do not turn typical MCU current plots into guaranteed peak limits. If a measured mode exceeds the cell rating it must be restricted or redesigned before use.

## Complete mechanical envelope

Use page12, not only the nominal part name or the bare-cell drawing:

- Maximum pack **L30.5 × W28.0 × T5.3 mm**, including the PCM and taped termination.
- Factory leads **33±5 mm**, AWG28 UL1571, ends tinned for 2.0 mm. There is **no supplied JST plug** in this specification.
- The complete-pack drawing places the PCM along the W edge and the two leads at a corner. The case agent inspected this drawing visually; do not reuse the Adafruit pack's wire-exit photo.
- A4 requires at least **25 mm prepared free lead length** after removing all solder-wicked material and qualifying the crimp. This is an assembly acceptance requirement, not a manufacturer-guaranteed finished harness length. Measure the actual lot. Reject or obtain a suitable factory lead variant if preparation leaves insufficient service length.
- The final `enclosure-A4/interface.json` and verified model define the cradle, film-NTC allowance, connector pocket and service path. `battery-interface.json` is an electrical/material handoff, with initial cavity suggestions clearly marked as such.

Support the pouch on smooth insulating material without rigid compression. Keep it clear of solder joints, screw tips, heat sources and the antenna region. Strain relief belongs on the insulated leads and case, not on the foil/PCM joint. Swelling or damage requires replacement; case clearance is not permission to run a deformed pack.

## Removable connector and exact materials

The connector is JST **PH**, matching J2 **S2B-PH-SM4-TB(LF)(SN)**. Do not substitute an arbitrary “2 mm battery connector.”

| Material | JLC code | Selection requirement |
|---|---|---|
| JST PHR-2 housing, one | C157955 | Correct keyed two-position PH housing |
| JST SPH-002T-P0.5S contacts, two | C111515 | AWG30–24 and insulation OD **0.9–1.5 mm** |
| Alternative JST SPH-004T-P0.5S contacts, two | C160351 | AWG32–28 and insulation OD **0.5–0.9 mm**, used instead of C111515 |

AWG28 alone does not prove the insulation barrel fits. The pack specification does not state wire OD. Measure incoming wire OD, verify conductor construction and qualify the exact wire/contact/tool combination using JST's instructions. If OD is 0.9 mm either listed contact may fit its dimensional range; use the one covered by the approved crimp process. Select only one contact variant per harness. The housing and case envelope stay the same.

Prepare one battery lead at a time with the other insulated. Remove the solder-tinned end and any wicked solder, then strip and crimp fresh wire with the proper JST tooling. Do not crimp onto solder-tinned strands or add solder after crimping. Inspect conductor and insulation barrels, terminal retention and the manufacturer's required crimp height/pull result. Cutting and stripping must not load the cell's foil joint. This is factory harness work, not PCB reflow.

JST's primary specifications are available through its [PH series page](https://www.jst-mfg.com/product/index.php?lang=2&series=199) and [crimping precautions](https://www.jst-mfg.com/precaution/eP-Crimp.pdf). Local housing/contact manufacturer PDFs are archived alongside this file. See [assembly instructions](BATTERY-ASSEMBLY.txt) for polarity and acceptance checks.

## Polarity, temperature sensor and service

The pack red lead is BAT+ and black is GND. Assign the plug so that, when keyed and mated, **red reaches J2.1/BAT+ and black reaches J2.2/GND**. Trace the actual contacts to PCB pads/nets rather than relying on a generic left/right view. Check the unmated pack with a meter, then verify the completed harness polarity against an unpowered PCB before insertion. Mate J2 only after soldering is complete and cool, with S1 OFF and USB disconnected. J1 is now the reused HRO TYPE-C-31-M-12; its four plated through-hole shell tabs require selective/hand soldering in addition to the SMT signal contacts. Confirm that operation and its charge in the assembly quote; do it before fitting the cell.

Retain the separately fitted **Semitec 103JT-025**, 10 kΩ±1%, B25/85=3435K±1%. Its insulated film is ≤0.5 mm thick. Attach the sensing tip to the broad pouch face with thin tape and strain-relieve the leads, without squeezing the cell or bending the sensing head. Solder extensions off the cell and allow hot work to cool before fitting it. An exact JLC search found no stocked `103JT-025`; retain the specified separately sourced sensor unless another part is independently qualified. Do not replace it with a fixed resistor or a PCB ambient sensor.

For service, unplug J2 through the intended access channel before lifting the PCB. Do not pull the battery out by its wires. A factory PH termination is the preferred interface; a spliced pigtail is not the baseline design.

## Procurement status and remaining qualifications

The fresh API snapshot shows 11 battery pieces available, with $1.5241 at quantity1 and $1.4259 from10, fixed attrition0. The selected listing is **Standard Only**. The 2- and10-unit scenarios have modeled stock coverage; a100-unit scenario needs89 additional batteries. This is neither reserved stock nor a supply promise. The public parts library is for PCBA orders and does not offer separate shipment of these stock components.

See [the cost model](../cost/README.md) for procurement allowances and the distinction between known material cost and unquoted crimp/manual processing. Before ordering, confirm factory acceptance of post-reflow battery handling, contact selection and crimp inspection, sensor attachment if requested, four USB through-hole shell joints, battery transport documents/shipping and all processing charges. These are normal quote/first-sample qualifications, not evidence that the design cannot be manufactured.

Contact OD note: the archived PH catalog for C157955 specifies 0.9–1.5 mm for SPH-002T-P0.5S. A newer JST web catalog reports 0.8–1.5 mm. Use the conservative archived range until the supplier qualifies its exact wire/contact/tool combination; the SPH-004 variant covers 0.5–0.9 mm.

Final electrical/material handoff is bound to source BOM SHA256 `77b63f3a02666fb2f2e700850912333bf37efb6f5163621431ed428665ae214b`; the final enclosure interface and board checks are maintained by their respective owners.
