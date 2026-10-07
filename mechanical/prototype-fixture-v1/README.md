# Eight-microphone prototype fixture v1

Printable fixture for controller E4 and microphone module D1. The default has eight upward-facing PCB acoustic openings on a **180 mm diameter circle**, with alternate stations **20 mm apart vertically**. This is an initial compact geometry for prototype work, not an optimized localization array. The project review plans do not select microphone coordinates. PLA and a 0.4 mm nozzle are assumed for an indoor prototype; filament choice was not confirmed when this revision was generated.

The microphone frame is one print, nominally 220 mm across. It establishes all eight station positions without joints between microphone mounts. A separate three-point controller carrier hangs behind the acoustic plane, on three 42 mm spacers. Three 30 mm bench feet extend behind the controller and keep its downward-facing components clear of a flat surface. Every print fits within a 240 × 240 mm working square, leaving margin inside the [P2S's advertised 256 × 256 × 256 mm build volume](https://blog.bambulab.com/the-icon-redefined-meet-the-p2s-a-completely-reengineered-version-of-the-ultra-productive-p1-series/). The geometry checks do not certify Bambu Studio's exact usable/excluded bed regions; confirm the sliced footprint before printing.

## Files

- `output/prototype-fixture-v1.FCStd`: native FreeCAD assembly, with separate printable parts and simplified electronics references.
- `output/array-frame.stl`: print one.
- `output/controller-tray.stl`: print one.
- `output/controller-spacer-print-three.stl`: print three identical copies.
- `output/bench-foot-print-three.stl`: print three identical copies, wide end on the bed.
- `output/locator-fit-coupon.stl`: print and test this first.
- Individual STEP files: editable solid geometry for other CAD tools.
- `output/prototype-assembly-reference.step`: assembled geometry with reference electronics. **Do not send the assembly STEP to the slicer**; its electronics are not printable parts.
- `output/nominal-microphone-coordinates.csv`: nominal PCB acoustic-opening positions and A/B datums, millimeters, in the operating coordinate frame.
- `output/assembled-survey-template.csv`: fill with measured positions after assembly. Blank cells are deliberate; nominal positions are not measurements.
- `output/validation.json`: geometry/export checks, dimensions, source-board hashes.
- `output/cable-routing-screen.json`: approximate short-harness reach calculation, not a cable bend or plug-fit qualification.
- `output/preview.html`: standalone interactive assembly viewer; drag to orbit and scroll to zoom. No server or internet connection required.
- `parameters.json`, `build_fixture.py`, `rebuild.FCMacro`: rebuildable source. Edit the JSON, then run the macro in FreeCAD 1.0 or newer. The Part solids can be edited directly, but changing the displayed input metadata alone does **not** regenerate them. Keep the macro, script and parameters together.
- `package_fixture.py`: regenerate the download ZIP after rebuilding; its manifest records every included file's SHA-256.

The portable package can rebuild without the PCB repository. When the corresponding source PCBs are available alongside it in the repository, the generator checks their hashes and refuses a changed source snapshot pending mechanical review. Otherwise it records the expected reviewed hashes. Optional browser/PNG previews are rebuilt automatically when Pillow is available; the CAD and print files do not require Pillow.

The separate fit coupon is hidden in the FCStd; toggle `Fit coupon` to see it to the right of the assembly. Reference boards and connector envelopes are simplified clearance aids, not exact component STEP models. The generated file includes optional native visibility/color metadata; its geometry was reopened and checked headlessly, while the browser/PNG previews were used for the visual review.

## How the boards locate

Each D1 board has H1 at (4,25), a Ø2 mm round locator, and H2 at (26,25), a 3 × 2 mm slot along board X. The fixture uses short **Ø1.70 mm printed locating pins** by default. The slot relieves the second locator along X. H3/H4 at (4,30)/(26,30) are Ø2.40 mm clearance holes for M2 clamps; screw shanks do not define XY position.

Two light edge-seating screws bias each PCB against its locators: one approaches the left PCB edge near local Y=28, the other the rear edge near X=15. Use smooth/blunt screw ends and only light contact. They establish consistent seating while the vertical clamps are tightened; they are not intended to bend the board or adjust microphone coordinates. Optional external jam nuts can retain their settings. Always measure after tightening or reassembly.

Only the three prescribed bottom-face support regions contact the PCB: the two annuli at H3/H4 (R1.50–2.50 mm) and the Ø3 mm disk at (15,17). Locator shoulders stop 0.5 mm short of the PCB underside. The support-plane coordinate follows the **masked bottom PCB face**, not nominal board thickness. Thus thickness variation does not directly set the exterior PCB opening's Z coordinate.

The frame leaves the acoustic entry at (14.68,23) open, with at least the required R1.50 mm exclusion through the fixture. It provides an open skeletal window and no contacting gasket or sealed chamber. Frame scattering and installed frequency/phase response still require acoustic calibration. Do not infer the microphone's internal acoustic phase center from the PCB opening alone.

## Print and fit first

1. Print the fit coupon with the filament, nozzle and settings intended for the full frame. Its numbered pin pairs are: **1=1.60, 2=1.65, 3=1.70, 4=1.75, 5=1.80, 6=1.85 mm**. The coupon also includes the proposed M2 nut traps and clearance holes.
2. With a finished module unpowered, find a pair that enters both locator features gently, without bending the PCB or forcing a pin. Test several modules, not just one. Ø1.70 mm is an initial insertion-safe nominal choice, not a precision dowel fit. Pins above Ø1.70 mm are coupon experiments; the script intentionally refuses ≥1.80 mm because the documented minimum slot dimension can be 1.80 mm. Do not force a larger pin into a smaller slot.
3. If the printed diameter differs materially from nominal or the M2 nuts will not seat, adjust `parameters.json` and rebuild. Do not scale the entire STL to tune pin fits: that changes the array coordinates and locator spacing.
4. Print the frame flat on its broad ring/rail face, support posts and pins upwards. Print the controller tray flat, its PCB posts upwards. Print each spacer upright and each bench foot wide end down. The STL geometry is already in these orientations. In Bambu Studio, arrange/center each part without scaling.
5. Starting settings: 0.20 mm layers, 6 walls, 5 top/bottom layers, 50% gyroid infill, supports off. Use the normal material profile and conservative outer-wall speeds. A brim can be added outside the frame if required. Small nut-pocket roofs and side bores need a slicer bridge review. These are starting settings, not validated print recipes.
6. Inspect the sliced support rings, narrow pins, tie slots and horizontal seating-screw holes. Ensure they remain present and continuous. Check that the print's full footprint including any brim is allowed by the printer profile.
7. Remove burrs from fit features off the electronics. Check that each set of three support tops is coplanar and that the frame is not warped. Reprint a warped part; do not force a PCB to conform. Do not sand one support in isolation without measuring the resulting installed plane.

## Additional hardware

For the default heights:

| Item | Quantity | Use |
|---|---:|---|
| M2 ×12 mm socket-head screws, head OD ≤4.0 mm | 8 | Stations 1,3,5,7: print-seat Z=10 mm; operating port Z=20 mm |
| M2 ×35 mm socket-head screws, head OD ≤4.0 mm | 8 | Stations 2,4,6,8: print-seat Z=30 mm; operating port Z=0 mm |
| M2 ×8 mm smooth/blunt-end screws | 8 | Side edge seating |
| M2 ×10 mm smooth/blunt-end screws | 8 | Rear edge seating |
| M2 hex nuts, ordinary 4 mm across flats | 32 | 16 vertical clamp traps, 16 edge-screw traps |
| Additional M2 jam nuts | 16 optional | Retain the lightly set edge-screw positions |
| M3 ×60 mm screws | 3 | Frame / 42 mm spacers / tray / captured nuts in bench feet |
| M3 ×16 mm screws | 3 | Controller PCB to its three rigid supports |
| M3 nuts and washers | 6 nuts, up to 12 washers | Carrier and controller fasteners |
| Small zip ties, width ≤2.5 mm | 8, plus spares | Microphone harness strain relief |
| Fine permanent marker | 1 | Module serials and assembly identity |

Verify the received screws, nut thickness, head diameters and engagement before installing boards. The 35 mm microphone screws project below the frame; the operating frame is suspended, so those tips are not intended as bench feet. Do not substitute larger washers at microphone clamps: the module drawing limits the head/washer envelope to Ø4.0 mm. If fastener lengths or heights change, recheck the stack; the list applies to the default revision only.

## Assembly and orientation

1. Solder and inspect all omitted connectors before mounting. Keep flux, drilling debris, dust, adhesives and cleaning liquid away from the microphone openings. All fixture trimming and fit adjustment happens separately from the electronics.
2. Insert the clamp nuts from the underside of the frame and the seating-screw nuts from the outside of their walls. If a trap is too tight, adjust/reprint instead of hammering a nut into the structure. Start the seating screws but keep their ends clear of the PCB edges.
3. Place each module with its connector facing inward, using the round/slot pins. The module's component side faces away from the printed supports. Seat gently using the two edge screws, then tighten the two vertical clamps alternately, just enough to prevent movement. No PCB bowing or MEMS-package loading is acceptable. Check that the locator shoulders remain clear and only the three intended support pads bear on the underside.
4. Insert three M3 nuts into the tray-facing pockets of the bench feet. Attach the controller tray to the frame with the three spacers, using the long M3 screws to engage those foot nuts. The wide ends of the feet point away from the tray, behind the electronics. The controller mounts at H1, H2 and H3 only; H4 intentionally has no rigid support. This follows the PCB's three-point mounting recommendation and avoids forcing four arbitrary heights onto the pressure-sensor PCB. Do not add a hard fourth standoff without a coplanarity review.
5. Fit the eight short straight-through microphone cables, with power off. Dress and tie them to their separate anchors, leaving relaxed service loops at the sockets. The tie anchors must carry external cable pull; do not tighten ties until they crush a cable or preload its connector. The anchor is initially 5 mm below the approximate socket centerline; verify the actual boot geometry, latch access and minimum bend radius of the chosen cable. Its height can be changed through `cable_anchor_top_above_seat_mm` after measuring the cable. The approximate reach screen accommodates a 15.24 cm harness but is not a guarantee for its actual plugs.
6. **Invert the complete assembly for operation.** The module component faces then point down and the acoustic entries point up. The controller is below/behind the acoustic plane. The FCStd and STLs use the print-oriented coordinates; the CSV and browser preview use the operating orientation.
7. Keep the USB plug and cable in the controller's western corridor. Use the existing requirement for a straight Type-C plug/strain relief no wider than 14 mm. The printed carrier avoids a conservative antenna envelope expanded by 15 mm, but actual connectors, cables, screws and any added enclosure must also preserve antenna clearance. Do not route a cable across the antenna notch. Leave the microSD access and pressure-sensor vent accessible; this prototype is not a weatherproof enclosure.
8. Stand the inverted assembly on its three bench feet. Confirm the received controller's tallest components, cables and screw ends remain clear of the bench; the model uses a conservative 14 mm controller component-height screen. Avoid bending the carrier with tripod loads or unsupported cantilevers. There is no certified tripod or outdoor mount in this revision.

## Positions: what is known and what must be measured

In the operating frame, +Z points toward the listening hemisphere; +X and +Y form a right-handed coordinate system. The origin is the circle center in the lower acoustic-opening plane. Nominal ports are listed in `nominal-microphone-coordinates.csv`; the array has 180 mm maximum horizontal aperture and 20 mm vertical extent. The fixture's station numbers identify physical seats. Connect cables according to the CSV, and verify the firmware's DMA-channel mapping experimentally.

The printed geometry, ordinary PCB hole tolerances and pin clearance do **not** establish exact positions. The PCB supplier allows hole position ±0.075 mm, ordinary through-hole size +0.13/−0.08 mm and NPTH slot size ±0.20 mm. Printed fit, seating, layer height, warpage, cable loading and temperature add further uncertainty. No sub-0.1 mm repeatability or stability is claimed.

Measure the mounted PCB openings and board planes, assign each module a serial number, and populate the survey CSV with measured XYZ, uncertainty, method and temperature. A calibrated optical measurement or suitable coordinate-measurement setup is preferable to assigning nominal STL coordinates. Record the frame identity and assembly date. Do not drill, ream or bush assembled boards near the MEMS merely to improve fit; that requires a separate contamination/stress process.

Then calibrate channel delay/phase using known sound-source positions. The exterior PCB opening and the effective acoustic phase center are different quantities. Keep the geometric survey and acoustic calibration records separate. Recheck both after removing a module, retightening, changing cable dressing, a drop, or a substantial temperature change.

The feet are useful for electrical bring-up on a bench. A nearby tabletop produces acoustic reflections; use an appropriate open acoustic test arrangement when characterizing localization or installed phase response.

For a simple movement test, record each port's position before and after ordinary cable handling and a recording session. Set an acceptable displacement/uncertainty based on the localization budget; it has not yet been specified. If this printed frame cannot meet that target, use its measured station layout as the basis for a machined carrier or improved bush/locator design. PLA creep and thermal dimensional changes are not eliminated by using one print.

## Verification status

The generator checks solid validity, one connected solid per print, closed/manifold STL exports without self-intersections, the printer-envelope allowance, the prescribed microphone support contacts, locator/PCB interference, acoustic exclusions, conservative microphone connector envelopes, controller-carrier interference, the expanded antenna envelope, and nominal cable reach. It records the source PCB hashes so a later hardware change can be recognized.

These checks cover model geometry and export. Physical fit, printed stiffness/warpage, position stability, actual plug envelopes, sensor access, RF behavior and acoustic response remain bench checks. The array geometry is a prototype choice rather than a validated angular-accuracy optimization.
