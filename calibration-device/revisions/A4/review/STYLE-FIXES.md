# A4 style review closure

Reviewed final board SHA `e0d8cfe03349d48329ad107184ae1a56eef000d57e7be99f2e7fc30bf7020826` and the six-sheet `exports/schematic-inventory-review.pdf`. `style-final/review-inputs.json` binds the actual review inputs. The earlier `STYLE-REVIEW.md` records the initial findings, before the inventory ECO and page corrections.

## Schematic review

All six rendered sheets were reread. The original A4 paper clipping is fixed by correctly sized A3 sheets. Symbols, notes and title blocks fit the page. BT1's reference/value sit beside the battery and its explicit J2 wiring; procurement fields and URLs are hidden. U7, R21 and the amplifier SD input now read left to right with real wires. Hierarchical labels sit on the circuit nodes rather than isolated duplicate port stubs. The charger input capacitors C1/C7 and amplifier bulk capacitors C21/C8 are drawn as parallel local groups. There are no overlapping values or exposed supplier URLs in the final render.

The sheets intentionally retain space between functional groups and a separate test-pad column. Tighter packing would not improve the signal flow. See `style-final/schematic-all-pages.png`; the PDF remains the legible source for individual sheets.

## PCB changes

- Replaced the imported 0603/1206 lands with the approved 0402/0805 parts and rerouted their actual land positions. Added C7/C8 and the three ADC bottom-series resistors. The new HRO USB launches use its verified primary/manufactured land pattern, including four plated shell slots.
- Removed the redundant PGOOD probe loop and its large detour near the USB shell. Reused the existing three PGOOD vias.
- Removed exact/reversed duplicates, collinear overlapping records, zero-length copper and obsolete probe tails. The final metric gate independently requires zero duplicate and zero-length segments because DRC does not catch them. A retried CC1 route had introduced coincident copper; the final sweep removed 17 records, including 13 exact duplicates, before the last fill and native checks.
- Simplified the BOOT, USB_500, AMP_EN, AMP_SD and final CC1 grid paths with clearance-guarded axis/45-degree shortcuts. The final VSYS feed below C4 is three clean segments rather than nine small grid steps.
- Replaced the long shallow output-sense route with a straight spine and a 45-degree departure. C4's VIN/MODE branches now share a clean axis/45-degree start. Local hot-loop and ADC filter connections were preserved.
- Moved R2 beside ILIM, removing its long route and two vias. ILIM remains fitted; it must not be left open.
- Moved TP6 and TP9 beside the NTC circuit and TP27 beside the amplifier supply/TP28 ground. Numeric silkscreen labels move with the physical pads. TP27's former probe via and tail are removed while R7 remains supplied.
- Gave C7 its own short plane return. A new off-paste gate-supply via and inner-layer link remove the old B.Cu power loop that boxed in C7. The bypass current does not share R16's feedback-ground lead.

## Before and after

These are complete net totals, including test-pad branches, taken from the initial 90-footprint checkpoint and final 95-footprint board. The inventory ECO adds five parts and three nets, so the overall length is context rather than a routing score.

| Item | Before | Final |
|---|---:|---:|
| Copper segments | 711 | 567 |
| Total trace centerline | 1260.856 mm | 1194.759 mm |
| Through vias | 113 | 114 |
| Exact/reversed duplicate segments | 5 | 0 |
| Zero-length segments | 1 | 0 |
| PGOOD copper / vias | 70.753 mm / 3 | 48.862 mm / 3 |
| ILIM copper / vias | 15.418 mm / 2 | 1.549 mm / 0 |
| NTC_NODE copper / vias | 34.879 mm / 1 | 15.077 mm / 1 |
| AMP_SD copper / vias | 45.475 mm / 3 | 31.450 mm / 4 |
| USB_500 segments | 30 | 24 |

The AMP_SD extra via is a deliberate bridge around the gate-supply/clock escape constraints. It replaces a much longer route. BCLK's existing 54.744 mm network and five vias remain: earlier attempts to remove its MCU-side detour created longer routes in the neighboring clock/header escape. The amplifier-side BCLK section is on In1.Cu. At the intended 1.536 MHz, retaining this route is preferable to forcing an electrically worse crossing for appearance.

Short direct slants remain where they keep a local bypass/filter connection short or avoid an extra bend. The corrected long shallow sense spine and visible grid staircases were the actual style problems. Component density follows the antenna exclusion, connector access, converter loops, test-pad access and battery/case envelopes; components were not spread out merely to make density uniform.

## Final evidence

`style-final/` includes all four routing-layer views and close-ups of the converter pad approaches, HRO/ESD launches, local amplifier probes and corrected supply feed. Routing previews omit filled pour polygons only to expose tracks; actual reference copper is independently checked from the filled native board.

Rust and native KiCad 9.0.2 DRC both report zero errors, warnings and opens. All 95 footprint pad geometries and all 274 logical nodes in 66 net partitions match the final libraries/netlist. All 97 GND pads belong to one filled connected region with no islands. The exact drill/paste check passes for 114 vias and four plated shell slots, with a minimum 0.221231 mm gap and 0.13 mm annulus. All vias are tented on both faces. All 4,920 mandatory USB reference samples and the wider diagnostic band have continuous In1.Cu ground.

No unresolved style finding requires a physical change before the prototype. Supplier-specific assembly origins/rotations and the assembled preview still require review when preparing a future PCBA order; the exported fabrication package contains bare-board files only.
