# Controller E7 replacement-order review package

The controller E4 order was cancelled. This package is **controller only**; the existing D1 microphone order is unchanged. E4 source and uploaded artifacts remain preserved. No replacement order has been submitted. E7 geometry passes strict KiCad DRC and independent source/export/copper checks; fresh JLCPCB impedance calculations and final DFM/placement approval are still required.

Extract `E7-controller-review.zip`. For a replacement controller order use:

- `controller/jlc-gerbers.zip`: revised four-layer fabrication data, with separate plated and NPTH drills. Select JLC04161H-3313, 1.6 mm, documented copper weights, finish and assembly process.
- `controller/jlc-smt-bom.csv`: unchanged exact part selection.
- `controller/jlc-smt-cpl.csv`: **supplier-mapped** placements, matching the previously reviewed E4 origins/rotations. Do not substitute the historical raw CAD CPL.
- `controller/impedance/Required_impedance_control_E7.xlsx` (or matching CSV) and `impedance-map-E7.pdf`: fresh four-row impedance request. Attach to the fabrication impedance review, not just assembly notes.
- `controller/FABRICATION-AND-ASSEMBLY.md`, `PANELIZATION.md` and assembly drawing: process requirements. `HAND-SOLDER-AFTER-SMT.csv` covers local through-hole work; USB shield tabs also require the documented soldering/inspection operation.

USB widths: top 7.2 mil, bottom 6.9 mil. SD widths: 6 mil. Representative USB edge gaps are 42.8 / 15.37108 mil; USB/SD signal centerlines are unchanged; nearby EN and IO18 vias moved away from USB. Top ground pour is excluded across the main post-resistor USB corridor and 0.50 mm beyond its outside edges. Internal reference planes have been refilled around the moved vias; full USB copper width is covered. The attached geometry is for fresh 90 ohm USB / 50 ohm SD calculation, not a claimed final impedance result. Short launches and normal signal-via antipads remain local discontinuities for review.

Manual production-file and placement confirmation must remain enabled. Any further width/spacing/stackup changes must be reconciled into the source and regenerated exports before release. Current part stock, final quantities and price will be checked during the new order workflow.

Editable source: `cad/native/controller-E7/` and `cad/kicad9-pcb/controller-E7/` in the project repository. Review evidence: `review/controller-E7/`. Port 8334 is the public read-only PCB viewer; refresh and check its E7 label. Board outline and mounting holes are unchanged. F1/D1 moved left 1 mm and down 1.5 mm; review their revised placement in the assembly preview. All other component placements and rotations are preserved.

E6 additionally trims the U1-to-R64/R65 pour and retains a short explicit 0.50 mm GND bond to the existing protection-ground via. E5 source and exports remain preserved.

E7 includes the full pad-approach style audit, centered SC-70 routes, straight enable/supply buses, and removal of redundant branches and four unused vias. Read review/TRACE-STYLE.md. Supplier-mapped CPL updates F1/D1 translation, with all rotations and other placements preserved. Older E4/E5/E6 sources and ZIPs remain archived.
