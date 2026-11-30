# Printable long-05 fixture, revision 8

V8 is v7 with the frame narrowed to the mic towers. In v7 the outer side rails sat at x = ±108 mm, but the outermost station tower and its bolt bosses end at about ±62 mm, so roughly 40 mm on each side carried nothing but the two front stand rods. V8 moves the outer rails to x = ±66 mm (`brace_outer_x_mm`), and everything that was positioned relative to them moves with them. Microphone positions, board yaws, tower seats and stops, PCB seats/stops, controller pose and the hardware list are unchanged. Previous revisions are preserved. This is a prototype print package: printed fit, stiffness, cable boots, slicing and acoustic performance still need a physical check.

Use `optimized-fixture-v8-long-05-print-package.zip`. Print individual STLs in `variants/long-05/output/` at 100% scale in millimeters. Do not print the assembled STEP or FCStd as one object. The native FreeCAD file and assembly STEP include nominal fasteners for understanding assembly; threads and electronics bodies are simplified.

## What changed in v8

- **Outer rails at ±66 mm instead of ±108 mm.** The frame is 140 mm wide instead of 224 mm. Its 180 mm depth is unchanged; the front and rear crossbars already sit just outside the towers in Y. The outermost tower bolt boss reaches |x| = 62.3 mm, so the 8 mm outer rail (62–70 mm) still lies under every tower foot. Each transverse beam still runs rail to rail.
- **Dependent positions move with the rail.** These are now derived from `brace_outer_x_mm` in `build_fixture.py`, `verify_fixture.py` and `make_guides.py`, instead of hard-coded: crossbar clamp screws at ±(outer − 25) and ±(outer − 11) mm, i.e. ±41 and ±55 mm (v7: ±83 and ±97); crossbar keys at ±34 and ±49 mm (v7: ±76 and ±91); front stand rods and feet at (±66, −84) mm (v7: ±108); the rear crossbar ends at ±55 mm; the controller carrier's front arms reach the new rod positions.
- **Re-routed cables.** In v7 the leads rose through the frame between x ≈ 63 and 95 mm, where the new outer rail now sits. `route_harness.py` was rerun against the narrower frame (same 20 mm departures, 3.4 mm screening clearance and 20 mm slack). Several leads now drop outside the outer rail instead of threading between beams. The longest screened route is 141.54 mm (v7: 143.71 mm). Connector mouths and departures are unchanged.
- **Straight controller-carrier arms.** v7 bent each front arm of the carrier at half the rod x. With the rods at ±66 mm that elbow fell inboard of the carrier corner, which made an 80° dogleg with a sharp V notch at the bend. Each arm now runs straight from the carrier corner to its rod boss. Every carrier joint also has a bar-width round, so no bend leaves a notch.
- **Station numbers no longer mirrored.** The seven-segment number engraved in each tower foot was a mirror image in v7. It now reads correctly from above: upright when seen from the side with the two rear edge stops (opposite the RJ45 mouth). The builder checks the stroke layout.
- **Tidier frame layout.** The angled slats and odd screw spurs were hand-tuned in v6 and v7, partly to open gaps for cable drops in the old wide frame. After v8 moved the cables outside the narrower rails, most of those tweaks no longer did anything. Now:
  - Every slat runs square to the rails, one under each tower post (`beam_slope_by_station` all 0).
  - Every tower uses the same foot, with its two M3 screws on short tabs 7 mm beyond the posts. Three screws would clash in that spot (station 4: controller antenna keep-out; station 5: front crossbar; station 8: tower 7), so they sit directly on their own slat instead: under the board for stations 4 and 5, behind it for station 8. Fit those towers before their boards.
  - Slots narrower than 8 mm between slats are printed solid (`min_frame_opening_mm`); no cable fits through them.
  - Cables were rerouted. Station 2's lead now passes outside the right rail (125.2 mm, was 100.1 mm); the longest is still 141.54 mm.
  - Diagonal braces were considered and left out. Each bank is one printed piece with slats 10–35 mm apart, so racking is already small; vertical sag depends on the 8 mm frame depth, not on diagonals in plan.
- **Two screw sizes, one M3 length, all McMaster stainless.** The mic boards' 2.4 mm holes need M2 and the controller's 3.2 mm holes need M3; nothing else forces a size, so the rest of the fixture now uses those two.
  - The stand rods are M3 instead of M4, with plain M3 nuts and the same M3 washers as the joints. Cut three 90 mm pieces from one 300 mm 316 stainless rod (McMaster 94185A578). The rod holes in the feet, carrier, crossbars and front rail tabs shrink to suit.
  - The three controller screws are M3×20 like the other 24 M3 screws, instead of M3×14. Their extra 6 mm rises into a Ø5 mm relief through the side rail above each one.
  - M3 rods are about three times springier sideways than M4. In practice the feet slide on the bench before the rods take much load, and they carry only the fixture's weight, with over 100× margin against buckling.
  - Seven hardware items instead of nine, all from McMaster (`hardware-shopping-list.csv`, `mcmaster-quick-order.tsv`): 18-8 stainless screws, nuts and washers, and a 316 stainless rod, since McMaster lists no 18-8 M3 rod.
- **Less material.** The printed set is 212.67 cm³ full-solid (about 264 g PLA), down from 283.88 cm³ (about 352 g). The largest part is the 182 mm controller carrier; the front crossbar is now 148 mm (v7: 232 mm).
- **Unchanged:** the towers' seats, walls and stops (only their number marks and screw tabs changed), PCB seats and edge stops, mic aperture coordinates and yaws, controller pose and antenna exclusion, Z heights, and the hardware count (167 pieces).
- **Trade-offs to know about.**
  - The outermost boards (stations 1, 3, 7 and 8) overhang the outer rail by up to about 17 mm. They always overhung their towers by that much; the frame used to extend under them.
  - The RJ45 leads still need their 20 mm straight departure outward from each board, so the overall envelope including cables is still about 208 mm wide.
  - The front feet are closer together. The stand's tip margin about the front–rear foot lines drops from about 45 mm to about 31 mm, measured from the frame center in plan. That is fine on a bench; don't hang weight off one side.

## What changed in v7 (still applies)

- All 40 purchased locating dowels are removed. Frame keys are 5 mm wide and 1.8 mm high, with 5.15 mm receivers (from the P2S/PETG fit coupon) and 0.4 mm clearance above their tops. The keys locate; the flat joint faces carry the load and two screws clamp each joint.
- Every PCB seats at the original three component-face contacts. Two broad stops touch its rear edge; a third touches its left edge. The opposite edges remain open. Two M2 screws clamp it; there are no tiny printed pins or snap latches.
- All 16 special small M2 washers are removed. M2 socket heads bear directly on the bare acoustic face at H3/H4. Ordinary M3 DIN 125 washers replace specialty choices.
- Three 90 mm M3 stand rods are cut from one 300 mm stainless threaded rod, leaving 27 mm over. Keep the specified frame/controller heights; their extra 5 mm extends upward.
  - Run a nut onto the rod past each cut mark before cutting, then back it off over the cut to clean the thread, and lightly chamfer each end. Any length from 85 to 95 mm works.

The array's acoustic openings face up. Microphone bodies and RJ45 sockets face down. The supporting frame and controller sit underneath; nothing is suspended above the microphones.

## Printing

Use plain PLA for the first indoor prototype, with a calibrated 0.4 mm nozzle and 0.20 mm layers. Settings differ by part. **Towers:** 5 walls and 40% infill. They set the mic positions and take the RJ45 plug-in force. **Rails, crossbars, carrier and feet:** 3 walls and 15% infill. Their loads are small, and 3 walls already make the 8 mm frame members nearly solid at the edges. Print each coupon with the settings of the parts it tests: the key-receiver coupon like the towers, and the key-male coupon like the frame. Use the same filament for coupons and final parts. Hot/outdoor use needs separate material and creep qualification. The full-solid equivalent is 211.79 cm³, about 263 g of PLA at 1.24 g/cm³ (about 270 g of PETG at 1.27 g/cm³). Actual filament use depends on infill and supports; this is not a slicer estimate.

### Bambu Studio (P2S)

`variants/long-05/output/bambu-studio/` has one Bambu Studio project per print plate. Each is already laid out for a 256 × 256 mm bed and named in print order:

| File | Contents |
|---|---|
| `bambu-p2s-plate-1-fit-coupons.3mf` | key-receiver and key-male coupons |
| `bambu-p2s-plate-2-trial-towers.3mf` | towers 1 (high) and 3 (low) |
| `bambu-p2s-plate-3-left-rail-front-crossbar.3mf` | left rail and front crossbar, to test a keyed joint |
| `bambu-p2s-plate-4-right-rail-rear-crossbar-feet.3mf` | right rail, rear crossbar and the 3 feet |
| `bambu-p2s-plate-5-towers-2-4-5-6-7-8.3mf` | the remaining six towers |
| `bambu-p2s-plate-6-controller-carrier.3mf` | controller carrier |

1. In Bambu Studio, select printer **Bambu Lab P2S 0.4 nozzle**, filament **Bambu PLA Basic** (or your PLA) and process **0.20mm Standard @BBL P2S**.
2. Then open a plate file. The files carry geometry, part names and the per-part wall and infill overrides above, but no printer or filament presets, so your selected presets apply. Bambu Studio shows a notice like "load geometry data only"; that is expected. If a project is already open, choose to open it as a new project.
3. Check that each part shows its override in the object list: towers 5 walls / 40%, everything else 3 walls / 15%. Leave supports off. The tower overhangs are short bridges (longest about 16 mm). Look at the sliced preview of the trial towers before printing the rest.

`make_bambu_project.py` regenerates these files from the STLs. `bambu-plates.json` records the layout, the overrides and the source STL hashes. The format follows Bambu Studio's own 3MF writer (v02.09.01.70 source). The files were checked by re-parsing them and by slicing every plate in PrusaSlicer 2.9.2 on a 256 mm bed. They were not opened in Bambu Studio itself here.

### Print order

1. Print the separate **key-male** and **key-receiver** coupons. They are two independent prints: no sawing or snipping required. Receiver labels give the modeled bore diameters, set by `registration_coupon_diameters_mm` (now 4.95, 5.00, 5.05, 5.10, 5.15 and 5.20). The first ladder, 5.2–5.6, was loose throughout on a Bambu P2S in PETG (2026-11-28). The slicer reproduced the bores exactly, and that printer holds holes close to true size, so the allowance for undersized holes was too large. On the P2S in PETG, the 5.00 key fits freely in 5.15. It needs force in 5.10 and 5.05 (2026-11-29), so the assembly uses 5.15 mm. The key should enter by hand without forcing. If needed, set `registration_receiver_diameter_mm` in `variants/long-05/parameters.json` to the coupon’s best fit and rebuild. Do not scale the whole array.
2. Print station 3 (low) and station 1 (high). Check the real boards, screw/nut access, rear bridge, edge-stop arms and cable latch. Local supports may be needed under the approximately 16 mm rear bridge, side nut-slot roofs and short 2.4 mm stop-arm overhangs. Keep support debris off seating surfaces and out of nut pockets.
3. Print one bank and crossbar and test a keyed joint. Reject a warped or rocking part. Keys must not bottom out before the flat faces meet.
4. Try the longest actual 150 mm Ethernet lead before the complete batch. The screened route is 141.54 mm including 20 mm slack; actual boots and bends can consume the remaining length.

There are 167 rigid hardware pieces and 16 installed printed pieces: left/right banks, front/rear crossbars, eight numbered towers, one controller carrier and **three** bench feet. Two optional coupon STLs bring the number of unique STL files to 16. Maximum part span is 182 mm, within the 240 mm CAD print screen and the P2S build plate.

## Hardware and cost

`hardware-shopping-list.csv` lists the hardware with McMaster part numbers, required quantities, pack sizes, prices and links. `mcmaster-quick-order.tsv` gives one line per part: one pack each (mostly 100 pieces) and one 300 mm rod. Screws, nuts and washers are 18-8 stainless, and the rod is 316 stainless. All threads are right-hand metric coarse: M2×0.4 and M3×0.5.

| Item | McMaster | Used | Pack price |
|---|---|---|---|
| M2×10 socket head screw, DIN 912 | 91292A833 | 16 | $7.57 |
| M2 hex nut, DIN 934 | 91828A111 | 16 | $7.41 |
| M3×20 socket head screw, DIN 912 | 91292A123 | 27 | $9.69 |
| M3 nylon-insert locknut, DIN 985 | 93625A100 | 27 | $6.94 |
| M3 washer, DIN 125 | 93475A210 | 63 | $2.89 |
| M3 hex nut, DIN 934 | 91828A211 | 15 | $5.68 |
| M3 threaded rod, 300 mm, 316 | 94185A578 | 1 rod → 3 × 90 mm | $8.33 |

The McMaster order of 25 Nov 2026 cost **$48.51** for these seven lines (one pack of 100 of each fastener and one rod), or $63.78 with $10.07 shipping and $5.20 tax. The packs leave plenty of spares, except the rod. Allow about $2 for cable ties if needed. None of this covers filament, tools or the Ethernet leads already owned. No precision dowels or specialty small washers are needed.

Stainless nuts on stainless threads can gall (seize) if spun fast or tightened hard. Run them on by hand or slowly, and tighten gently; these joints clamp plastic and need little torque.

Tools: 1.5 mm and 2.5 mm hex keys, 4 and 5.5 mm nut tools, a hacksaw or rotary cutter for the rod, and cable-tie cutters. Screws retain the assembly; printed keys are not a substitute for tightening the joints. Tighten gently against plastic, without distorting the boards. Standard hardware dimensions and nominal engagement are checked in CAD; inspect actual thread protrusion when assembling.

## Assembly

1. Key the two banks and both crossbars together. Crossbars sit on top of the bank end tabs. Use eight M3×20 screws, with heads above and locknuts below; one M3 washer at each clamp face.
2. Fit each numbered tower to its pair of printed keys. Use two M3×20 screws upward from below, washers at both faces and locknuts above. Check that each foot sits flat before tightening.
3. Insert the M2 nuts through the tower's side passages. Place the PCB on H1/H3/H4 seats. Gently bias the board's **rear edge (opposite the RJ45 mouth) against both rear stops**, then its **left edge beside H1/H3 against the side stop**. Keep that bias while tightening the two M2×10 clamps alternately. No washers are used on these two screws. H2 is unused and supplies no fourth Z support.
4. PCB outline and hole tolerances can differ. This is an open three-datum arrangement, not a tight four-sided pocket. If the real board cannot reach all three stops with the M2 screws inserted loosely, remove burrs and check the two trial towers before printing more. Do not bend a board or force screws to pull it into position. Small stop-face relief can be tuned in the model after this trial; acoustic calibration handles the remaining small coordinate differences.
5. Fit feet, rods and controller carrier. Carrier posts touch the controller's bare/bottom face; its components face down. Three controller screws are M3×20, the same as every other M3 screw, with heads directly against the ground mounting annuli and a washer only on the carrier/locknut side. No head-side washers are used. About 9 mm of thread stands above each locknut; the tips rise into Ø5 mm reliefs in the side rails and stay at least 3 mm below the rail top. The fourth mounting location remains unused to protect antenna clearance. Rod nuts set the stand and carrier heights; do not move microphone coordinates to accommodate rod length.
6. Route leads along the supplied cable plan. Support the RJ45 jack when plugging/unplugging. Leave smooth bends and slack; use cable ties only for gentle retention at the tower feet. Keep cables and added hardware clear of the ESP32 antenna exclusion. Never connect microphone ports to Ethernet or PoE.

Check for rocking or movement after cable insertion. Mark hardware and record module serials/ports with `calibration-registration-template.csv`. Recheck fasteners after the first assembly has settled.

## Calibration and position expectations

The coordinate CSV gives nominal CAD aperture centers, not a claim of exact printed positions. Proposed starting goals are roughly 0.5–1 mm placement error and less than 0.2 mm movement after clamping; these have not been certified on a real print. Acoustic calibration is intended to estimate effective microphone positions and channel delays from sweeps played at multiple stationary, initially unknown speaker locations. That calibration solver and procedure are separate software work; this print package does not claim they are already implemented.

A manual survey of every microphone is **not required by this design**. `optional-check-datums.csv` is provided only for inspection or troubleshooting. Fit the boards firmly, calibrate acoustically, save the geometry/profile and validate with additional recordings. Recalibrate after moving boards, disassembly, impact or loosening. The original sub-layer 0.001 mm/0.01 mm height differences remain in CAD for traceability; a printer is not expected to reproduce them.

## Verification and rebuilding

The builder checks solid/manifold print geometry, component/PCB interference, three seating contacts, antenna exclusion and cable paths. The separate verifier reopens exported STL, STEP and FCStd files; checks actual aperture coordinates, printed keys/receivers, edge stops, supported load paths, hardware engagement and clearances, fine-tip probe access, cables and upward acoustic openings. Actual printed fit, stiffness and acoustic response remain physical checks.

Requires FreeCAD 1.0+ Python modules (`FreeCAD`, `Part`, `Mesh`), NumPy and Pillow. Run `rebuild.FCMacro` in a suitable FreeCAD installation, or run these scripts with its Python modules available:

```
python3 build_fixture.py
python3 make_guides.py
python3 verify_fixture.py
python3 audit_bom.py
python3 make_previews.py
python3 make_bambu_project.py
python3 package_fixture.py
```

The included `run-freecad.sh` optionally accepts `FREECAD_PYTHON_LIB`, `FREECAD_SHARED_LIBS` and `FREECAD_PYTHON_BIN` for a headless installation. Sources, inputs and exported artifacts are bound by hashes in the reports and ZIP manifest. The acoustic geometry optimization is not rerun in this revision.
