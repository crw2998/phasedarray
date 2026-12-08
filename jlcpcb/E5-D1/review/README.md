# Controller E5: corrected impedance geometry

The user cancelled only the E4 controller order following JLCPCB's engineering response. E5 is the replacement controller design for review. The D1 microphone source and order are unchanged. No replacement order or production approval has been submitted by this work.

## Changes

- USB tracks on F.Cu: 0.18288 mm (7.2 mil), previously 0.20 mm.
- USB tracks on B.Cu: 0.17526 mm (6.9 mil), previously 0.20 mm.
- SD CMD/data/clock tracks on both outer layers: 0.1524 mm (6 mil), previously 0.18 mm. SD_CD is outside controlled-impedance scope.
- Persistent **F.Cu pour-only keepout** spans the main USB path from R64/R65 to U5, including 0.50 mm beyond the outside copper edges. It removes the intervening ground pour without deleting pads, explicit ground connections, vias or either internal reference plane.
- Width-specific DRC rules and routing presets prevent silently reverting controlled traces to the old widths. Schematic revision/date and PCB revision silk identify E5; electrical schematic nodes are unchanged.

All components, pad geometry, track centerlines, vias, board outline, mounting holes, antenna/card keepouts and internal GND polygons are unchanged. No turns or signal vias were added. The existing printed-fixture geometry remains mechanically compatible; its frozen E4 input hash is historical evidence, not an E5 electrical signoff.

Narrowing the traces with unchanged centerlines gives top main pair edge gap **1.08712 mm / 42.8 mil** and representative bottom pair edge gap **0.390425 mm / 15.37108 mil**. These differ from JLCPCB's proposed 42.77 / 15.37 mil gaps by only 0.03 / 0.00108 mil. We retained the centerlines and reported the actual gaps in the new table rather than making sub-micron route edits. A fresh supplier calculation is required.

## Review in the viewer

Port **8334**, bound to `0.0.0.0`, serves a read-only E5 snapshot using the installed kicad-rs browser/WASM viewer. Refresh the page and check the **Controller E5 review** label and board SHA prefix **374acf1254b5**. The root opens with F.Cu displayed and other copper layers hidden so the internal planes do not visually obscure the removed top pour. Use the layer panel to inspect B.Cu or either GND plane. Inspect the upper-left-to-center diagonal pair from **R64/R65 to the left side of U5**.

`actual-gerber-top.png` independently plots the exported top copper. Black is copper, white is clear. `pcb-viewer-preview.png` is a kicad-rs rendered reference. The new impedance map is in `jlcpcb/E5-D1/controller/impedance/`.

## Verification and limits

- Official KiCad 9 strict DRC, including the revised width rules: **0 violations, 0 unconnected items**.
- Source netlist/pad assignments match, native and KiCad 9 board copies agree, schematic electrical content and all component/via/mechanical geometry remain unchanged.
- Independent filled-polygon comparison confirms both internal GND planes are geometrically identical to E4. The main post-resistor USB centerlines have continuous internal reference coverage. Existing short launches and normal signal-via antipads elsewhere remain local discontinuities; the reference screen is not a field solver.
- The persistent USB corridor contains **zero poured GND copper**. Independent parsing of the actual exported Gerber confirms **zero copper** in the screened interpair gap of the main diagonal.
- Fresh fabrication data matches an independent re-export of all 13 copper/mask/paste/silk/outline/drill files. Via-drill/SMT/paste and copper-neck checks pass. Clock/data/rail probe contacts retain their previous geometry and local ground access.
- CSV and original-format XLSX impedance tables have identical headers and data cells. They describe four representative non-coplanar geometries, with USB 90 ohm +/-10% and SD 50 ohm +/-10%, referencing L2/L3 on JLC04161H-3313. Launch exceptions are identified separately.
- The BOM and **supplier-mapped** CPL are byte-identical to the previously reviewed E4 parts and placements. Their reuse is supported by unchanged footprint geometry. The fresh order still needs final supplier placement/DFM confirmation.

E5 is ready for user review and **fresh supplier engineering review**, not production release. JLCPCB must recalculate actual finished copper/mask geometry, propose/confirm coupons and accept the final files. Prototype electrical, RF, thermal, timing and acoustic qualification remain required.

## Files and reproduction

Editable source is in `cad/native/controller-E5/` and `cad/kicad9-pcb/controller-E5/`. Earlier E4 source and supplier ZIPs are preserved. `jlcpcb/E5-controller-review.zip` contains the controller manufacturing data, corrected supplier placement file, fresh impedance documents and review evidence; it contains no microphone-order replacement.

Scripts require official KiCad 9 `pcbnew`, Shapely, Gerbonara and CairoSVG:

1. `tools/revise_controller_e5.py` builds E5 from the frozen E4 hash and refuses to overwrite an existing E5 directory.
2. Run strict `kicad-cli pcb drc`, `tools/audit_board.py`, `tools/audit_reference.py`, `tools/audit_necks.py`, `tools/audit_probe_contacts.py` and `tools/measure_paths.py`; the reviewed queries are retained in `path-queries.json`.
3. Export copper/mask/paste/silk/outline Gerbers and separate PTH/NPTH drills with official KiCad. `tools/validate_exports.py` independently re-exports them for comparison.
4. Run `tools/prepare_controller_e5_impedance.py`, `tools/verify_controller_e5.py`, `tools/verify_e5_fabrication.py`, then `tools/package_controller_e5.py`.

The public viewer can be started with `python3 tools/serve_pcb_review.py --host 0.0.0.0 --port 8334`; use `--assets` if the installed kicad-rs browser build lives elsewhere. The server exposes the chosen board and compiled viewer assets, rather than the project directory.
