# Controller E6 replacement-order review package

**Follow-up finding: correction required before replacement-order submission.** The U5-EN via at (32.170, 14.550) mm and SPARE_IO18 via at (34.350, 16.800) mm have In1.Cu clearance voids overlapping the main USB_DN trace edge by approximately 0.04 mm. The previous centerline-only reference screen missed this; the actual exported In1.Cu Gerber confirms two uncovered edge regions totaling 0.0250913 mm². Zero DRC violations and unchanged planes do not clear this issue. Move these unrelated vias away from the pair and verify the full trace width plus surrounding return-path clearance before submitting. CAD and the archived E6 ZIP have not been changed by this follow-up. See `review/controller-E6/usb-reference-edge-followup.json` and its PNG overlay.

The controller E4 order was cancelled. This package is **controller only**; the existing D1 microphone order is unchanged. E4 source and uploaded artifacts remain preserved. No replacement order has been submitted. E6 geometry passes strict KiCad DRC and independent source/export/copper checks; fresh JLCPCB impedance calculations and final DFM/placement approval are still required.

Extract `E6-controller-review.zip`. For a replacement controller order use:

- `controller/jlc-gerbers.zip`: revised four-layer fabrication data, with separate plated and NPTH drills. Select JLC04161H-3313, 1.6 mm, documented copper weights, finish and assembly process.
- `controller/jlc-smt-bom.csv`: unchanged exact part selection.
- `controller/jlc-smt-cpl.csv`: **supplier-mapped** placements, matching the previously reviewed E4 origins/rotations. Do not substitute the historical raw CAD CPL.
- `controller/impedance/Required_impedance_control_E6.xlsx` (or matching CSV) and `impedance-map-E6.pdf`: fresh four-row impedance request. Attach to the fabrication impedance review, not just assembly notes.
- `controller/FABRICATION-AND-ASSEMBLY.md`, `PANELIZATION.md` and assembly drawing: process requirements. `HAND-SOLDER-AFTER-SMT.csv` covers local through-hole work; USB shield tabs also require the documented soldering/inspection operation.

USB widths: top 7.2 mil, bottom 6.9 mil. SD widths: 6 mil. Representative USB edge gaps are 42.8 / 15.37108 mil; centerlines and vias are unchanged. Top ground pour is excluded across the main post-resistor USB corridor and 0.50 mm beyond its outside edges. Internal reference planes remain unchanged. The attached geometry is for fresh 90 ohm USB / 50 ohm SD calculation, not a claimed final impedance result. Short launches and normal signal-via antipads remain local discontinuities for review.

Manual production-file and placement confirmation must remain enabled. Any further width/spacing/stackup changes must be reconciled into the source and regenerated exports before release. Current part stock, final quantities and price will be checked during the new order workflow.

Editable source: `cad/native/controller-E6/` and `cad/kicad9-pcb/controller-E6/` in the project repository. Review evidence: `review/controller-E6/`. Port 8334 is the public read-only PCB viewer; refresh and check its E6 label. Hole, edge and component geometry is unchanged, so existing fixtures retain mechanical compatibility.

E6 additionally trims the U1-to-R64/R65 pour and retains a short explicit 0.50 mm GND bond to the existing protection-ground via. E5 source and exports remain preserved.
