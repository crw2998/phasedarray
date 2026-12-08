# Printable optimized array fixtures, revision 6

This revision has separate **long-05** and **mass-04** fixtures. Long-05 is the preferred prototype because its three lower microphones and five upper microphones use almost two height levels. Mass-04 retains the earlier accuracy reference and its additional intermediate-height microphone. Both use the exact evaluated acoustic-aperture coordinates and PCB yaws. Tiny height differences are retained in CAD; they are not a claim about printer accuracy.

These are prototype print models. Exported geometry is checked, but received board fit, slicing, wind stiffness, cable bend/boot fit, and acoustic response still need physical qualification. Earlier fixture revisions are preserved. In particular, v5 used the original split-array layout; it was not a mass-04 fixture.

## Files

Each layout lives in `variants/<layout>/`. Its `output/` contains:

- Individual **STL and STEP parts**, already oriented with their intended bed face at Z=0, in millimeters. Import at 100% scale.
- `optimized-fixture-v6-<layout>.FCStd`: native FreeCAD assembly with printed parts, reference PCBs, jacks, microphone bodies, locating pins and stand rods. Generated Part solids are editable; changing parameters requires rebuilding.
- `assembly-reference.step`: assembled operating pose. Do not print the complete assembly as one object.
- `preview.html`: portable interactive assembly/individual-part viewer. PNG previews and `assembly-guide.svg` show orientation and station numbering.
- `print-plan.csv`, `fastener-bom.csv`, exact `nominal-microphone-coordinates.csv`, `survey-datums.csv`, and blank `assembled-survey-template.csv`.
- Builder, independent export-readback, and printability reports. Reports bind inputs, scripts and artifacts by SHA256.

The two ZIP packages contain common rebuild sources, the selected layout's inputs and all its checked exports. Set `ARRAY_LAYOUT` when rebuilding a mass-04-only package; the default is long-05.

An optional `serve_preview.py` hosts a layout selector and the two standalone previews. It serves only those viewer pages.

## Completed CAD checks

Both layouts passed exported-STL manifold/mesh checks, STEP/native readback, exact aperture-coordinate checks, component/electronics/cable interference, direct vertical seat support, frame joins, modeled fasteners, antenna exclusion, upward acoustic openings and fine-tip probe access. Long-05 passed 185 builder checks and 1257 independent checks; mass-04 passed 181 and 1250. This is CAD verification, not physical qualification.

| Layout | Installed full-solid volume | PLA mass if completely solid | Longest cable screen including 20 mm slack |
|---|---:|---:|---:|
| long-05 | 282.59 cm³ | 350.4 g | 143.71 mm |
| mass-04 | 280.80 cm³ | 348.2 g | 142.25 mm |

Actual material use and supports depend on slicing. Test the real longest lead: the screen leaves approximately 6.3 mm (long-05) and 7.8 mm (mass-04) beyond its assumed 20 mm slack allowance, relative to a nominal 150 mm cable.

`common-parts.json` compares the two exported print geometries. The crossbars, feet, controller carrier and station 1/3/4/6 towers are identical and reusable, as is the test coupon. Bank frames and the other four tower CAD models differ; near-identical height differences still require a measured assembly rather than assumptions about printed accuracy.

## Structure and orientation

Acoustic openings face **up**. MEMS packages and RJ45 jacks face **down**, on the other side of each microphone PCB. The frame and controller sit below the microphones. There is no overhead suspension frame.

Two bank frames, front/rear crossbars, eight station towers, a controller carrier and three feet form the assembly. Each primary support sits on a vertical wall over a transverse beam or its supporting rail. Every transverse beam joins an inner and outer longitudinal rail. Some beams run diagonally in the horizontal plane to leave openings for cables. They remain horizontal in Z and supported at both ends.

Each microphone PCB has three component-face seating annuli:

| Hole | PCB-local center, mm | Seat |
|---|---|---|
| H1 | 4,25 | R1.00–1.90 mm; primary round locator |
| H3 | 4,30 | R1.20–2.00 mm; M2 clamp |
| H4 | 26,30 | R1.20–2.00 mm; M2 clamp |

H2 at `(26,25)` supplies the secondary slotted locator. Its boss is relieved 0.5 mm below the component face, so it cannot create a fourth Z seating contact. Its short upper carrier clears neighboring lower boards; the three load-bearing contacts retain direct vertical supports. Station numbers are engraved into tower feet. Keep each layout's numbered parts together.

Each tower has two metal registration pins at its frame interface: a round receiver and a relieved slot. Two M3 bolts provide independent clamping. Crossbar joints also use locating pins and bolts. The design avoids using one printed snap, unsupported arm, or adhesive joint as the only means of retaining a microphone. It does not establish fault tolerance of a complete bank, controller, or stand.

The reviewed current hardware is **controller E7 and microphone D2**. `board-compatibility.json` records comparison of the reviewed E4/D1 interface dimensions with the current boards. Hole locations, microphone aperture, RJ45 mouths, module placements/courtyards, controller mounting holes, and ESP32 placement are unchanged. Conservative component-height and antenna envelopes remain in use; these are not detailed component STEP models.

Frame bottom/top: **Z −24/−16 mm**. Crossbars: **−16…−11 mm**. Controller bare/bottom face: **−38.3155 mm**, 3 mm higher than the study pose to improve cable room. Its carrier top is −33.5 mm. The independent verifier checks antenna clearance for fixtures, locating hardware and modeled fasteners in this new pose. No microphone position or yaw moved.

## Printing

There are 15 distinct STL files: 14 installed part types and one fit coupon. Installed quantities total **16 printed pieces**:

| STL | Quantity | Orientation |
|---|---:|---|
| `side-rail-left`, `side-rail-right` | One each | Flat frame on bed |
| `crossbar-front`, `crossbar-rear` | One each | Flat on bed |
| `station-1-vertical-tower` through `station-8-vertical-tower` | One each | Broad foot down; columns upright |
| `controller-carrier` | One | Flat rails on bed |
| `bench-foot-print-three` | Three | Wide end on bed |
| `pin-fit-coupon-test-only` | Test only | Flat base on bed |

All individual parts are checked against a conservative **240 mm envelope**. The largest crossbar is 232 mm long. Parts are separate prints to avoid a large unsupported assembly and permit replacement of a damaged tower or foot.

Start with a calibrated 0.4 mm nozzle, 0.20 mm layers, 5–6 walls and 35–50% infill. These are untested starting settings, not a machine profile. Use the same material/settings for coupons and final parts. PLA is suitable for an indoor fit prototype; outdoor heat, moisture, creep and wind require material/stiffness qualification. No slicer-derived mass, time or support-volume claim is made.

1. Print the fit coupon. Its first row, y=7, has Ø1.50,1.55,1.60,1.65,1.70,1.75 mm sockets along X. The second row, y=19, has Ø3.05,3.10,3.15,3.20,3.25,3.30 mm sockets. Match actual metal pins. Do not scale the complete model to correct fits.
2. Print a low tower (station 3), a high tower (station 1), and check against actual boards. Inspect the approximately 16 mm upper bridge between columns, short H2 carrier and nut-slot roofs in the slicer. Use local supports if needed; keep locating sockets, board seats and nut passages free of support debris.
3. Print one bank and crossbar. Verify flatness and pin seating on a reference surface. Reject a warped/rocking part rather than clamping it flat with a PCB.
4. Test the longest cable path using an actual ordered lead before printing the full batch. Check boot length, smooth bends, latch access and cable forces with the board secured.

## Hardware and assembly

The selected supplier parts and pack quantities are in [purchased-hardware/shopping-list.csv](purchased-hardware/shopping-list.csv). This option uses three ready-made 90 mm goBILDA rods, avoiding cuts; retain the original clamp heights and let the extra 5 mm protrude upward. A separate [hardware assembly](purchased-hardware/long-05/optimized-fixture-v6-long-05-purchased-hardware.FCStd) includes the downloaded goBILDA rod CAD and all rigid fasteners. **McMaster CAD downloads are pending account access**; the remaining hardware is explicitly labeled as dimensional proxies. See [the hardware notes](purchased-hardware/README.txt) and its readback report. Original print exports are preserved.

The complete quantities and dimensional limits are in `output/fastener-bom.csv`. Both layouts use the same schedule:

- 16 Ø1.5×6 mm PCB locator pins; 24 Ø3×6 mm structural locating pins. Buy spares.
- 16 M2×10 screws, AF4×1.6 mm nuts, and OD≤4×0.5 mm washers.
- 24 M3×20 screws for towers/crossbars, three M3×16 screws for the controller, 27 AF5.5 locknuts of height≤4 mm, and 54 OD≤7×0.5 mm washers.
- Three 85 mm M4 threaded rods, 15 AF7×3.2 mm nuts, and 12 OD≤9×0.5 mm washers.
- 16 small cable ties and eight nominal 150 mm straight-through Ethernet leads.

Use non-countersunk screws. Modeled M2 heads are OD≤4/height≤2 mm; M3 heads OD≤6/height≤3 mm. Verify the actual purchased hardware against these envelopes. The export verifier checks modeled shanks, heads, washers, nut insertion paths, locking engagement, pin clearance, hardware pairs and antenna/cable clearance.

1. Join the two bank frames with both crossbars. Crossbars sit on top of bank end tabs. Install locating pins and eight M3×20 bolts, with heads above and locknuts below.
2. Place each matching station tower on its two locating pins. Pins seat 3.5 mm into the frame and project 2.5 mm into the tower receiver. Fit the two M3×20 tower screws upward from below, with washers at both clamp faces and locknuts above the tower foot. Bolt offsets vary to clear neighboring towers; follow the part's holes.
3. Insert M2 nuts through the tower's side passages and install the PCB locators. Fit each numbered microphone PCB, H1 to the round locator and H2 to the slot. Seat H1/H3/H4, then tighten H3/H4 gently and alternately. Keep the MEMS body, other components and the acoustic face free of support contact. Support the jack when mating cables; do not transmit connector insertion force through the PCB.
4. Install the feet/rods and controller carrier. Carrier posts contact the controller's bare/bottom face; its components face down. Three controller mounting holes are used; H4 is left unsupported to maintain antenna clearance. Keep the antenna exclusion free of added brackets, ties and cables.
5. Route leads using `inputs/underboard-cables.json`. The drawings show centerlines rather than actual boots. Allow straight connector departures, smooth bends and slack. Use foot slots only for gentle retention; a tight tie must not bend or preload a board. Never connect microphone ports to Ethernet or PoE equipment.
6. Inspect seating, movement and cable loading. Add witness marks, record serials/port mapping, and survey the assembled apertures/board planes. Calibrate and test acoustic direction finding before comparing it with the free-field simulations.

## Position accuracy and remaining checks

The coordinate CSV defines **nominal CAD acoustic aperture centers**. Real PCB thickness, board warpage, hole clearance, pin bias, layer height, shrinkage and joint seating change them. Ø1.5 mm pins in nominal Ø2 mm PCB holes have significant clearance; they are registration aids, not a metrology certificate. Consistently seat/bias and measure the boards. If repeatability is inadequate, qualify closer-fit metal locators or a machined/bushed fixture using measured hole sizes. Never force an oversize pin into an assembled PCB.

Nominal PCB thickness is 1.60 mm; component-face support means thickness error changes aperture Z. Long-05's 0.00113 mm and 0.01 mm height differences are smaller than normal FDM accuracy. Mass-04's intermediate height remains 6.917294 mm. Preserve the source coordinates for comparison, but use **measured installed coordinates** in the actual beamformer. Do not imply those tiny CAD differences were physically reproduced. `survey-datums.csv` supplies PCB hole centers and structural pin datums to help reconstruct board planes; `assembled-survey-template.csv` records the measured result and uncertainty.

The frames have Ø2 mm probe-access openings beneath the low-board clock/data/ground/power contacts. The CAD checks do not prove cable bend radius, insertion/removal access with fingers, wind stiffness, plastic creep or directional acoustic response. Fine-tip clock/data/ground/power probe approaches are checked; complete probe bodies/hand access remain a physical test. The controller, neighboring boards and brackets can scatter sound even with unobstructed vertical microphone ports. Check calibrated directional response and re-survey after disassembly, cable changes, heat, impact or loosened joints.

## Rebuilding

Requires FreeCAD 1.0+ Python modules (`FreeCAD`, `Part`, `Mesh`), NumPy, and Pillow for previews. With these available:

```sh
export ARRAY_LAYOUT=long-05  # or mass-04
python3 route_harness.py
python3 build_fixture.py
python3 make_guides.py
python3 verify_fixture.py
python3 make_previews.py
python3 package_fixture.py
```

Run all stages with the same layout. Each variant has a `rebuild.FCMacro` that selects its layout automatically. The common FreeCAD macro selects a layout explicitly and rebuilds geometry/guides/readback; run preview/package generation afterward. The package includes reviewed hardware snapshots. If the PCB repository is present, the current E7/D2 boards are hash-checked; a standalone package records use of the packaged dimensions. Source geometry hashes and exact coordinate checks tie each fixture to its evaluated layout. No call optimization or localization evaluation was rerun for this mechanical revision.
