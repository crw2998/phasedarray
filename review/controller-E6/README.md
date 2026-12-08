# Controller E6: USB protection launch cleanup

**Follow-up finding: correction required before replacement-order submission.** The U5-EN via at (32.170, 14.550) mm and SPARE_IO18 via at (34.350, 16.800) mm have In1.Cu clearance voids overlapping the main USB_DN trace edge by approximately 0.04 mm. The previous centerline-only reference screen missed this; the actual exported In1.Cu Gerber confirms two uncovered edge regions totaling 0.0250913 mm². Zero DRC violations and unchanged planes do not clear this issue. Move these unrelated vias away from the pair and verify the full trace width plus surrounding return-path clearance before submitting. CAD and the archived E6 ZIP have not been changed by this follow-up. See `review/controller-E6/usb-reference-edge-followup.json` and its PNG overlay.

E6 preserves E5's proposed USB/SD widths and main USB pour keepout. It additionally removes excess F.Cu GND pour between U1 (USBLC6-2SC6) and the input pads of R64/R65. The schematic electrical circuit, all existing signal centerlines, component/pad/via geometry, board outline, mounting holes and antenna exclusions are unchanged. D1 microphones and their existing order are unchanged. E4/E5 source and exports are preserved.

U1 pin 2 retains a **direct 0.50 mm wide, 1.104 mm long F.Cu GND track** to the existing GND via at **(23.237, 10.400) mm**. The pour-only exclusion begins at X=22.850 mm, just beyond U1's ground pad, and joins the existing main-pair exclusion. Pads, explicit tracks and vias remain permitted. Both internal GND planes and the bottom GND pour are geometrically identical to E5. The protection device's ground pin and its short bond are intentional local launch discontinuities; removing them would compromise the ESD return. ST's USBLC6-2 datasheet §2.3 requires short pin-to-plane connections: https://www.st.com/resource/en/datasheet/usblc6-2.pdf.

The nearby ground via and both reference planes are retained. Grounded copper is not automatically impedance-neutral; the launch cleanup removes the unnecessary pour extension without making a uniform-impedance claim through protection/resistor pads.

## Review

Refresh the public read-only viewer on **port 8334** and check **Controller E6 review**, board SHA prefix **5e109b439c1f**. The top copper starts visible; inner and bottom copper can be enabled with the layer controls. Inspect U1 through R64/R65: the short ground bond ends at its via and the excess copper toward the resistors is absent. `usb-launch-gerber.png` independently plots this area from actual fabrication data; black is copper and white is clear.

## Verification

- Strict KiCad 9 DRC with controlled-width rules: **0 violations, 0 unconnected items**.
- Independent E5-to-E6 comparison: all old tracks and vias retained exactly; only one explicit GND bond added. Footprints, pad assignments, rotations, holes, stackup and all inner-plane geometry unchanged. Schematic electrical content preserved.
- Direct bond endpoints match U1.2 and the retained GND via. Geometric plane contact and full-board DRC both pass; these do not constitute an ESD bench qualification.
- Both persistent USB rule areas contain zero filled GND pour. Actual plotted Gerber checks show zero copper in the screened main-pair and excess-launch gaps and a continuous plotted ground bond at the declared width.
- All 13 production copper/mask/paste/silk/outline/drill exports match an independent export. Physical bottom copper, inner planes, masks, paste, bottom silk, outline and both drills match E5; only top copper and revision silk change.
- Source net/pad/footprint checks, copper-neck, drill/SMT/paste, signal-reference and probe-contact checks pass. Existing short launch/antipad reference discontinuities remain; no new internal-plane gaps were introduced.
- BOM and supplier-mapped CPL remain identical to the previously reviewed files, justified by unchanged components and placements. CSV/XLSX impedance table headers and cells match; location map and unsent request identify the E6 cleanup.

This is a replacement-controller **review package**, not production approval. Fresh JLCPCB impedance calculations/coupon geometry and final fabrication/placement approval remain required. No replacement order or message was submitted. Existing 90 ohm USB / 50 ohm SD targets and stackup request are unchanged.

## Reproduction

1. `tools/revise_controller_e6.py` builds E6 from the frozen E5 board and refuses to overwrite an existing E6 directory.
2. Run the generic source, reference, neck, probe and path audits plus strict KiCad DRC. The inherited E4 source netlist is valid because the schematic electrical content is independently verified unchanged; schematics use the newer kicad-rs file format, while official KiCad 9 handles the converted PCB.
3. Export Gerbers and separate PTH/NPTH drills, and run `tools/validate_exports.py`.
4. Run `tools/verify_controller_e6.py`.
5. Set `CONTROLLER_REVISION=E6` when running `tools/prepare_controller_e5_impedance.py`, `tools/verify_e5_fabrication.py` and `tools/package_controller_e5.py`. These tools default to historical E5; the explicit variable selects E6 outputs and hash gates.

Editable CAD: `cad/native/controller-E6/` and `cad/kicad9-pcb/controller-E6/`. Upload bundle: `jlcpcb/E6-controller-review.zip`; controller only. The existing printed fixtures remain mechanically compatible.
