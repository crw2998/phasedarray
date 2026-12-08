# Module D1 — candidate B manufacturing notes

Prototype module: 30.00 × 34.00 mm, two layers, nominal 1.60 mm FR4, 1 oz copper each side, green solder mask, ENIG. Use the Gerbers and separate plated/NPTH Excellon files in `fabrication/`; the SVG drill maps are for inspection only. Minimum routed trace 0.15 mm, net clearance 0.15 mm; acoustic NPTH copper clearance 0.20 mm. In the full release, the native editable board is `native/module/mic-module.kicad_pcb`. `kicad9-pcb/module/mic-module.kicad_pcb` is its version-aware KiCad 9 conversion used for independent DRC and production plots.

The official KiCad 9 DRC report currently has zero violations and zero unrouted items. Source netlist comparison passes. The native kicad-rs checker falsely treats the custom hollow microphone ground ring as solid for two collision tests; this is why both the actual Gerbers and independent official DRC were examined. Do not lower clearance to zero to conceal those reports.

The microphone's manufacturer pattern was adapted locally for this fab: ground copper/mask annulus inner radius 0.60 mm, outer 1.04 mm, with a separate Ø0.80 mm unplated acoustic hole. Six ground stencil sectors retain outer radius 1.00 mm and move inner radius to 0.62 mm, preserving 0.02 mm radial margin. The four signal stencil openings and solder-mask-defined signal pads are unchanged. Nominal annulus sector area drops about 3.8%. This adaptation needs paste-process confirmation at the assembler, including the stencil thickness and transfer efficiency. Do not plate, tent, fill or obstruct the acoustic hole. No via is placed in a signal land or acoustic aperture.

Populate seven SMT parts on the top side: MK1, C1–C3 and R1–R3. `assembly-cpl.csv` uses the same top-left origin as the plots: X right, Y negated from KiCad board coordinates, counterclockwise rotation viewed from top. The microphone placement origin is its body center, not the acoustic aperture. Check the assembler's preview for MK1 pad 1 at the body's upper-left in this board orientation; the data-sheet pin map is 1DATA,2VDD,3CLOCK,4LR,5GND. All SMT sees one reflow cycle. Fiducials are Ø1 mm copper with Ø2 mm mask opening; they are copper features, not BOM parts. Test points are also unpopulated copper.

J1 is the exact RJHSE-5380 through-hole connector and is hand soldered after SMT. Its mouth faces the top board edge. Use a no-clean process compatible with the microphone; no board washing, solvent ingress, ultrasonic cleaning, compressed-air blasts, or vacuum pickup through the acoustic hole. Keep flux, dust and adhesive out of the aperture and microphone package. Do not substitute a different RJ45 family from appearance alone. These ports carry 1.8 V microphone signals; never connect Ethernet/PoE. Mate the internal shielded Cat 5e/6 harness with power off; cable length<0.20 m.

The BOM retains source manufacturer part numbers; unverified distributor-code cells are blank. BOM availability and the assembler's final orientation preview must be confirmed before ordering. No parts have been ordered. Panel rails and depanel support must not load the microphone body or locating features; use supported low-stress routing rather than snapping adjacent to MK1.

# Repeatable mounting and measurement

All dimensions below are millimeters in the top-view board coordinate system, +X right, +Y down, and +Z out of the bottom face. This is a right-handed frame. The bottom PCB face is the reference mounting face; the intended acoustic entry is on that face. Nominal board thickness is 1.60 mm with the fab's ±10% tolerance, so top-face or internal acoustic Z must not be inferred precisely from nominal thickness.

| Feature | Board coordinate / size | Function |
|---|---|---|
| Datum A / H1 | (4.00,25.00), Ø2.00 NPTH | Round planar locator; defines datum origin |
| Datum B / H2 | (26.00,25.00), 3.00 ×2.00 horizontal NPTH slot | Constrains rotation while relieving X overconstraint; 22.00 mm locator baseline |
| H3, H4 | (4.00,30.00), (26.00,30.00), Ø2.40 NPTH | M2 clamping only; maximum top head/washer Ø4.0 mm |
| PCB acoustic opening | (14.68,23.00), Ø0.80 NPTH | Relative to datum A: (+10.68,−2.00); nominal axis perpendicular to PCB |
| Microphone body center | (14.00,23.00) | Pick-and-place origin; distinct from opening |
| Support S1, S2 | H3/H4 centers; underside annular patches R1.50–2.50 | Insulating carrier support beneath clamp locations |
| Support S3 | (15.00,17.00); underside disk Ø3.00 | Third support; defines plane with S1/S2 |

Keep the three support patches clear of solder, adhesive and debris. The intended support surface is the as-built masked board underside; measure its actual installed plane if accuracy requires it. No bottom components are fitted. Use three rigid, coplanar insulating contacts and avoid an unintended fourth contact. Keep carrier material at least 1.50 mm radially away from the acoustic entry center on the bottom side; the carrier opening must remain at least Ø3.00 mm through its full nearby thickness. It must not form a touching gasket or cavity without renewed acoustic characterization. Connector mating force requires separate cable strain relief in the carrier.

These ordinary PCB holes are **not a precision dowel fit**. The cited fab allows hole position ±0.075 mm, ordinary through-hole size+0.13/−0.08 mm and NPTH-slot size ±0.20 mm. Insertion-safe pins must be chosen against actual minimum holes; for example Ø1.7 mm pins fit the nominal minimum dimensions but permit appreciable play. Do not call that arrangement an exact acoustic location. For tighter repeatability, post-machine/bush the board locator features or use a measured fixture and compliant/diamond second pin. The screw clearances never locate the board.

Measure each assembled module's transform relative to the datums and support plane; retain the serial number in the S/N field. The nominal PCB aperture, microphone internal acoustic port, package placement and acoustic phase center are different quantities. A later geometric survey plus acoustic calibration establishes the phase center used by localization. `mechanical.svg` makes the nominal fixture interface explicit without claiming that ordinary PCB fabrication meets an unset accuracy target.

Start with a 100 µm stencil using the supplied aperture layer without automatic global paste shrink. The assembler must review paste transfer and process settings, including the microphone annular sectors. Blank distributor-code cells are unverified; use the exact manufacturer part numbers for procurement review.

TP3 is placed directly on the existing top-layer 1.8 V feed at (12.048,18.15) mm; the separate bottom-layer supply test branch was removed. The module has six ordinary vias, including the local clock return stitch and the new local signal-ground tie. The two-layer ground fill includes normal pad clearances and signal crossings.

For JLCPCB standard PCBA, supplier-added process rails at least 5 mm wide and panel-global fiducials with at least 3.35 mm edge clearance including keepout are mandatory. Near-edge unit targets are local registration/metrology marks. Have the assembler review the panel drawing and supported routed depanelization; keep tools, tabs and bending loads away from the MEMS, module locating datums and acoustic opening. Preserve connector access and the underside acoustic clearance.


D1 keeps the microphone body, sound port, locating/clamping holes, support patches and optical targets fixed. R1 is at (9.70,24.36), rotation270°; its CLOCK land lies directly on the main conductor. R2 is at (9.50,22.15), rotation180°. Mic-side DATA is R2.1 at (10.01,22.15), cable-side DATA is R2.2 at (8.99,22.15). TP1/CLOCK and TP2/mic-side DATA are inline 0.60 mm no-paste contacts at (10.95,23.85) and (10.95,22.15). The old 3.68 mm DATA probe spur is removed. TP5/GND at (10.95,23.00) is 0.85 mm from each signal contact and has a direct local plane tie. TP6/GND at (10.80,18.15) is 1.248 mm from rail TP3. Both R2 ends can be observed with fine or solder-in tips using TP5.

Only the short annulus bridge from (14.96,21.91) to (14.68,22.19) is widened from 0.20 to 0.40 mm. The unbacked portion was about 0.230 mm, not the full multi-segment ground connection. No four-spoke requirement is imposed on this custom ring. Acoustic/mask/paste geometry and the single MEMS-safe reflow process remain as specified above. All ordinary via holes remain at least 0.20 mm nominal from exposed SMT/probe lands, with 0.075 mm position allowance reported separately.

Read `PROBE-CONTACTS.md` and the common `PROBE-ACCESS.md` for capacitance, high-resistance probing and differential ground-offset measurements. The new contacts do not make an 8–12 pF passive probe acceptable on every PDM node. Test-pad copper is excluded from assembly BOM/CPL. The drawing and assembly map reflect D1 positions.

The supplier ZIP contains fabrication and assembly data. Editable projects are in the full release; retain its `footprints/` and `symbols/` directories beside `native/` and `kicad9-pcb/`.
