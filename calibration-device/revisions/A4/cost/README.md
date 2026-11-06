# A4 component cost — 2026-11-06

A4's authoritative [BOM](../exports/bom.csv) contains **68 items: 65 SMT placements with 29 distinct MPNs, plus BT1 battery, J3 cell thermistor and LS1 speaker**. All SMT parts are on B.Cu. The [audit](bom-audit.json) matches every SMT manufacturer part and C-code to saved 2026-11-06 read-only JLC API responses in `catalog-live-2026-11-06/` and binds the BOM and responses by SHA256. The older `catalog-2026-11-06/` folder is inherited research, not the input to the A4 price model.

The cell is **FLYOUNG FLY.502728.390 / C5154896**, a protected 390 mAh pack with two factory-tinned leads. It is fitted after reflow and is not an SMT placement. The exact stocked mating material is **JST PHR-2 / C157955**, plus two **SPH-002T-P0.5S / C111515** contacts, subject to the actual wire's insulation diameter. The thin-wire alternative is **SPH-004T-P0.5S / C160351**. Select one contact type, not both. Details and primary drawings are in [battery](../battery/README.md).

## Current catalog and procurement

| Item | C-code | Unit price at small quantity | Available in snapshot | Public assembly minimum / fixed loss |
|---|---|---:|---:|---:|
| FLY.502728.390 battery | C5154896 | $1.5241; $1.4259 from 10 | 11 | 0 / 0 |
| PHR-2 housing | C157955 | $0.0135 | 184,989 | 20 / 10 |
| SPH-002T-P0.5S contact | C111515 | $0.0086 | 1,635,607 | 2 / 5 |
| SPH-004T-P0.5S alternative | C160351 | $0.0156 | 79,601 | 20 / 10 |

The API reports private-purchase minimum 1 for these items and different presale-purchase minimums. They are not substituted for the assembly-stock quantities. The cell's zero fixed-loss field does not guarantee a final order's charged quantity. The housing/contact assembly allowances are used conservatively for costing; the factory must confirm how it charges parts consumed during manual harness processing. No stock is reserved.

The selected battery's public listing is **Standard Only**. A4 with the battery included therefore has no demonstrated Economic assembly eligibility. One-sided SMT does not override this part-specific restriction. See [JLC battery listing](https://jlcpcb.com/partdetail/FLYOUNG-FLY_502728390/C5154896). A catalog label such as “SMT Assembly” on a loose connector housing likewise does not imply that it is a placed/soldered PCB component.

## Modeled costs

These are saved-catalog calculations, **not a supplier quote**. The unknown crimp/secondary-processing charge remains unknown, rather than being assigned zero.

| Devices | SMT components each | Components + modeled Standard SMT services | Post-reflow battery + PH material each | Subtotal including separate NTC/speaker | Stock status |
|---:|---:|---:|---:|---:|---|
| 2 | $12.86 | $66.01 | $1.70 | **$71.99** | Snapshot stock covers modeled quantities |
| 10 | $9.31 | $21.80 | $1.47 | **$26.67** | Snapshot stock covers modeled quantities |
| 100 | $6.90 | $9.57 | $1.46 | **$13.67** | Projection only: battery is 89 pieces short |

Using the thin-wire contact alternative increases the two-device material budget by about $0.12/device. It does not change the PCB/header/case interface. The prepared factory harness contains only about $0.03 of fitted JST material before allowances. Correct factory crimping, inspection and engineering labor need a separate quote.

Compared with A3's $5.95 prototype pack, the selected battery and added PH materials save about **$4.25/device at two**, before manual-process/shipping differences. Fixed Standard setup, feeder and fixture charges still dominate a two-board batch. This is not a claim of a $4.25 reduction in the final delivered order price.

The SMT service model uses the [published JLC fee schedule](https://jlcpcb.com/help/article/pcb-assembly-price): $25.56 setup, $8.21 stencil, $1.53 for each of the 29 SMT feeder types ($44.37/batch), quantity-dependent fixture allowance and a budget for three X-ray packages per board. It budgets 270 joints/board (an allowance, not an exact pad count) at $0.0016/joint, subject to the published $0.48/board minimum, plus $0.45 placement confirmation and a $0.50 batch packing allowance. The actual panel, X-ray and packing decisions can differ. Conditional handling ($0–14.93/batch) and optional stencil/fixture storage ($0–9.86/batch) are recorded separately and are not charged unconditionally.

BT1 and its plug/contact materials are **not assigned SMT feeder charges** in this model. Their manual handling/engineering charge is unquoted. J1 has SMT signal contacts and **four plated through-hole shell tabs**; the model does not assume the tabs reflow. Their selective/hand soldering and inspection must be quoted and completed before battery fitting. The inventory ECO raises placements from 60 to 65 while reducing distinct SMT types from 30 to 29. The modeled per-board SMT joint charge remains at its $0.48 minimum; feeder budget drops $1.53/batch. Actual joint and manual-process charges remain subject to the factory quote. The API quantity allowance is `max(usage + fixed loss + modeled extra reel loss, assembly minimum)`; it is an estimate for stock assembly, not a universal private-inventory purchasing formula.

The separate sensor/speaker prices retain the same-day A3 sourcing estimates: Semitec 103JT-025 $0.67/$0.635/$0.503 and PUI AS01508MR-6-R $3.61/$2.755/$2.1356 at 2/10/100. An exact `103JT-025` JLC search returned no stock match. These parts can be separately fitted or supplied through an agreed procurement/consignment process. The model includes their material cost but excludes their shipping, attachment and soldering labor.

**Additional costs:** PCB fabrication/panelization, manual crimp, USB through-hole shell soldering and secondary processing/engineering, conditional fees, lithium-battery shipping, tax, printed case, wire/tape and final hand fitting. Battery transport acceptance/documents and the factory's actual ESP32 reflow profile must be checked with the quote. The battery never enters reflow. Standard service selection itself does not establish process compatibility.

## Reproduction

```sh
python3 calibration-device/revisions/A4/cost/query_catalog.py \
  --bom calibration-device/revisions/A4/exports/bom.csv \
  --workers 1 --delay 1 C5154896 C157955 C111515 C160351 103JT-025
python3 calibration-device/revisions/A4/cost/build_cost_model.py
python3 calibration-device/revisions/A4/cost/check_capacitor_window.py
```

The query tool performs public catalog reads only. It records raw responses and throttles requests; retry any 429 response gently. The model requires the final checked BOM (currently 68 references), exact C-code/MPN identity, a blank PCB footprint for BT1, and the three explicit hand-fitted references. It writes `selected-parts.json/csv`, `procurement-extras.json`, `cost-estimates.json` and `bom-audit.json`. Stock shortages stay visible in each scenario; a price tier alone is never treated as proof of supply.

## Approved inventory-reuse ECO

The [final comparison](inventory-reuse-audit.json) matches literal manufacturer part number **and** C-code against the manufactured E7 controller and D2 microphone BOMs, whose SHA256s are recorded. It finds **17 reused types / 12 new types**, with **52 of 65 SMT placements** sharing those exact identities. The initial A4 shared 1 of 30 SMT types. Private account quantities and credits are unverified; reuse does not itself waive Standard feeder/setup fees. Some reused parts cost more in the public catalog.

`inventory-reuse-proposals.json/csv` is **historical pre-ECO evidence**, not the final approved parts list. Its provisional totals and rejected alternatives must not be used for ordering. `selected-parts.json/csv`, this table and `inventory-reuse-audit.json` are regenerated from the final source BOM. In particular, the final design keeps single 0603 **2.94k C22909** and **560k C23203** resistors rather than the considered multi-resistor replacements. XKB reset/boot switches stay because the old controller switch has insufficient available stock and substantially higher public cost.

The retained new functional types are the PH header, 1 µH inductor, the two precision 0603 values above, power slide switch, XKB button, ESP32-C3 module, charger, buck/boost, I2S amplifier, supervisor and mute logic. Reusing the controller's ESP32-S3 would require a larger and more power-hungry architecture. Offboard battery, sensor, speaker and PH harness material are additional procurement identities, outside the 29 SMT types.

Package/rating choices are real ECOs, not metadata swaps: the shared bypass and 1 µF capacitors and most resistors use **0402** footprints; the seven 22 µF capacitors use **0805**. The retained ISET and feedback-top resistors remain 0603. C31/C32 are **4.7 nF / 100 V C115052** in 0603. USB series C25092 is **22 Ω ±5%**, as annotated. J1 is the controller's HRO C165948, with its actual through-hole shell footprint and a revised case interface. Approved capacitor checks retain manufacturer DC-bias curves in `datasheets/`: the screened 4.7 µF + 1 µF charger input totals about **1.36 µF** at the high-input corner; each 22 µF 0805 screens about **7.19 µF** at the **4.51 V SYS corner** (4.24 V maximum battery regulation + 270 mV maximum OUT offset), and the two amp-input capacitors total about **14.37 µF**. The two regulated output capacitors screen about **17.87 µF** combined at the **3.40 V rail ceiling**. See the [reproducible calculation](capacitor-window.json), generated by `check_capacitor_window.py`. Earlier 4.425 V / 3.3 V points in the curve extracts are nominal comparison data, not these final corner bounds. These are design screens using typical curves with tolerance/temperature/aging allowances, not guaranteed capacitor production minima; final transient qualification remains necessary.

The final battery handoff retains **303 mA nominal / 335 mA modeled maximum charge**, a 49.9k/100k/100k TS network (modeled cold 6.19–9.14°C, hot 30.17–34.30°C) and ADC dividers of **1:6**. The archived PH catalog uses the conservative **0.9–1.5 mm** OD range for C111515; actual wire/tool qualification decides the contact variant.

Final source BOM SHA256: `77b63f3a02666fb2f2e700850912333bf37efb6f5163621431ed428665ae214b`.
