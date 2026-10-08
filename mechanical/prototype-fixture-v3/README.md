# Split-bank microphone fixture v3

Printable prototype for **split-irregular-banks-0047**, the split layout assessed in the call-localization study. The eight acoustic-opening coordinates, PCB yaws, controller location and channel assignments are preserved exactly. This does not alter the ordered E4 controller or D1 microphone boards. Keep v1/v2 separate; their mounts, coordinates and screw lengths are incompatible.

This version uses two flat bank frames, two crossbars, eight compact cartridges, eight height-specific spacers, eight cable anchors, a controller carrier and three bench feet. Metal pins locate interfaces; bolts clamp the faces. Each crossbar-to-bank joint has two pins and two bolts. Three metal stand rods carry the assembly. Parts are replaceable, but a broken frame/foot, loosened joint or warped print still invalidates calibration. Multiple fasteners reduce weak links; this is not a failure-proof structure.

**Status:** CAD and exported-file checks passed. Slicing, printed fit, stiffness, cable-boot qualification and acoustic characterization remain to be done. Start with the coupon and one station, not the complete print run.

## Files and quantities

STL and individual STEP files in `output/` are in **millimeters**, with their intended bed face at Z=0. Import at 100% scale. Do not print `assembly-reference.step` or the complete FreeCAD assembly as one object.

| File in `output/` | Quantity | Notes |
|---|---:|---|
| `bank-frame-left.stl`, `bank-frame-right.stl` | 1 each | Flat on bed; screw-head bosses point up |
| `crossbar-front.stl`, `crossbar-rear.stl` | 1 each | Flat on bed; front bar has two stand bosses |
| `microphone-cartridge-print-eight.stl` | 8 | Flat triangular base down; three support cones up |
| `station-N-tower.stl`, N=1–8 | 1 each | Unique height; do not substitute stations |
| `station-N-cable-anchor.stl`, N=1–8 | 1 each | Unique height; station 2 uses the other side of its plug |
| `controller-carrier.stl` | 1 | Flat rails down; three PCB support posts up |
| `bench-foot-print-three.stl` | 3 | Wide end down |
| `pin-fit-coupon-test-only.stl` | Test only | Two rows of blind sockets |

There are 24 distinct STLs: **32 installed printed pieces**, plus the test coupon. Keep two spare cartridges and one spare foot. `print-plan.csv` lists dimensions and quantities; `fastener-bom.csv` lists hardware. The largest part is 232 mm wide, within a conservative 240 mm part envelope. Allow room for brim/skirt in the slicer.

`prototype-fixture-v3.FCStd` is the colored FreeCAD assembly in operating pose, with reference electronics/hardware separate from printed parts. It contains generated Part solids; edit `parameters.json` and rebuild to change dimensions. `preview.html` is a standalone interactive viewer with an assembly/individual-print selector. The nominal coordinates and a blank installed-survey CSV are included.

## Printing and qualification

Starting assumptions: calibrated indoor PLA, 0.4 mm nozzle, 0.20 mm layers, 5–6 walls, 5 top/bottom layers and 35–50% infill. These are starting settings, not validated slicer profiles. PLA is unsuitable for a hot car or prolonged hot/sunny use; any material/profile change requires fresh dimensional qualification. Do not scale parts to fix holes: it also changes the array geometry.

1. Print the socket coupon first. Viewed from its top, with the 84 mm dimension horizontal, the **y=7 row** has Ø1.50, 1.55, 1.60, 1.65, 1.70, 1.75 mm holes, left to right. The **y=19 row** has Ø3.05, 3.10, 3.15, 3.20, 3.25, 3.30 mm holes. Locate the rows with the print-view selector; mark diameters before testing. Nominal pin sockets are 1.65 and 3.20 mm. Test the actual purchased pins; require gentle insertion, stable retention and fully seated mating faces.
2. Print one cartridge, the short station-5 tower and the tall station-3 tower. Check M2/M3 nut pockets and real board fit. The towers have upper triangular end rings with bridge spans approximately 14–22 mm. Inspect slicer preview carefully. Paint removable supports under upper rings if bridging fails. The shortest tower has only about 0.5 mm between end rings: **do not pack inaccessible supports into that gap**; qualify its bridge explicitly. Check that sagging bridges do not foul pin seating or screw bores.
3. Blind 3.2 mm pin sockets and bottom-open nut pockets also have small roofs. Prefer qualified bridging there; supports inside precision sockets or captive nut traps are difficult to remove. Anchors print upright from their broad bases. Flat bank frames, bars and carrier should need no broad-area support. Use localized supports only where the sliced toolpaths require them.
4. Print a bank and crossbar after those fits pass. Check flatness on a reference surface and full contact at every joint. Test the two-pin/two-bolt connection, then print the remaining parts. No sanding/drilling/adhesive/support removal around installed microphones.

`printability-screen.json` inventories downward CAD faces and bed areas. It is not a slicer result: projected roof bounds are not bridge spans, and no support volume has been calculated. The installed parts contain **220.95 cm³ of material if completely solid** (roughly 274 g at 1.24 g/cm³). Narrow rails/posts will be largely walls even with sparse infill. Obtain the actual filament and support estimate from Bambu Studio after arranging separate plates.

## Hardware

Use plain metal pins, not printed locating pegs. All quoted fastener lengths are measured under the head; use socket/button/pan heads, **not countersunk heads**. Modelled M3 head OD is at most 6 mm and height at most 3 mm. M2 clamp head and washer OD must be **at most 4 mm**, per the module drawing. Hardware substitutions require clearance and engagement checks.

| Hardware | Quantity | Purpose |
|---|---:|---|
| Ø1.5 × 6 mm smooth dowel pins | 16 + spares | PCB H1/H2 locators |
| Ø3 × 6 mm smooth dowel pins | 40 + spares | 4 per tower stack; 2 per crossbar interface |
| M2 ×10 mm screws | 16 | H3/H4 PCB clamps |
| M2 nuts, 4 mm AF, nominal 1.6 mm thick | 16 | Captive cartridge pockets |
| M2 washers, OD ≤4 mm, 0.5 mm thick | 16 | Component-side PCB clamps |
| M3 station screws | 24 | Three per station; lengths in table below |
| M3 anchor screws | 16 | Two per anchor; lengths in table below |
| M3 ordinary nuts, 5.5 mm AF, nominal 2.4 mm thick | 40 | Captive cartridge/anchor nuts |
| M3 ×20 mm screws | 8 | Two per crossbar-to-bank interface |
| M3 ×20 mm screws | 3 | Controller PCB, at H1/H2/H3 |
| M3 locknuts, height ≤4 mm | 11 | Crossbar and controller joints |
| M3 washers, OD ≤7 mm, 0.5 mm thick | 62 | 40 station/anchor head washers + 16 crossbar + 6 controller |
| M4 threaded rod, 125 mm long | 3 | Stand; cut/deburr away from electronics |
| M4 ordinary nuts, 7 mm AF, nominal 3.2 mm thick | 15 | 3 captive feet + 6 carrier + 6 upper crossbars |
| M4 washers, OD ≤9 mm, 0.5 mm thick | 12 | Both sides of carrier and upper crossbars |
| Zip ties, width ≤2.5 mm, thickness ≤1.3 mm | 16 + spares | Two independent ties per cable anchor |
| 150 mm straight-through Ethernet cables | 8 | User-ordered leads; fit/bend qualification required |

| Station / controller port | Tower height (mm) | 3 × station screw | 2 × anchor screw |
|---|---:|---|---|
| 1 / 4B | 21.8609 | M3 ×35 | M3 ×40 |
| 2 / 4A | 31.2496 | M3 ×45 | M3 ×50 |
| 3 / 3B | 37.0285 | M3 ×50 | M3 ×55 |
| 4 / 3A | 11.4757 | M3 ×25 | M3 ×30 |
| 5 / 2B | 8.4996 | M3 ×25 | M3 ×25 |
| 6 / 2A | 14.3463 | M3 ×30 | M3 ×35 |
| 7 / 1B | 36.2093 | M3 ×50 | M3 ×55 |
| 8 / 1A | 14.3084 | M3 ×30 | M3 ×35 |

Raised frame bosses make these standard lengths fit. **Use the specified 0.5 mm washers:** a thicker washer changes engagement and tips. Measure purchased hardware and confirm at least two complete threads beyond an ordinary nut, or beyond the locking element of a locknut. M2 ×8 mm is too short for this cartridge. M3 ×16 mm does not give enough controller locknut engagement; use ×20. Tighten gently and progressively; crushed plastic or a bowed PCB defeats metrology. Add witness marks and inspect after handling. Do not apply liquid threadlocker near MEMS/PCBs or to plastic without compatibility checks.

## Assembly and datums

1. Mark left/right bank and station numbers before assembly. Use `assembly-guide.svg` and the coordinate/channel CSV. Load captive M2 and M3 nuts into cartridges and anchors before installing boards. Fit pins and finish any retention adhesive completely away from electronics. Never force oversize pins through PCBs.
2. Join banks with front/rear crossbars. Each interface has one round pin receiver and one slot that relieves the second pin along X, plus two M3 bolts. Seat faces fully and tighten progressively. A pin that bottoms out early or raised print debris must not hold a joint apart.
3. With the bank underside facing up, install each station's tower and cartridge. Two pins register each interface. Fit the three correct-length screws from the bank's opposite side into the cartridge's captive nuts. Retain all nuts during manipulation. Check seating and screw protrusion **before** installing PCBs.
4. At each PCB, insert H1's round hole and H2's slot over the two Ø1.5 mm pins. The pin ends extend nominally 0.5 mm beyond the component face; the locator cones remain 0.5 mm clear of the acoustic face. Gently bias the board along its local +X and +Y to establish consistent contact, then alternately tighten H3/H4's M2 ×10 clamps. Do not bend the board. There are **three and only three support contacts:** annuli R1.5–2.5 at (4,30)/(26,30) and the Ø3 mm disk at (15,17), on the bare acoustic face.
5. Fit each matching cable anchor. Route two ties through its two inverted-U passages and around the lead. Leave plug release latches accessible. The anchors are separate strain relief, not microphone board supports. Route screened leads with 20 mm straight departures and loose bends. Do not pull on the boards or force rigid boots to follow idealized curves.
6. Fit the three M4 rods and feet. In the operating coordinate frame, rod bottoms are Z=−60, tops Z=65; foot bases Z=−65. Frame underside is Z=46, crossbar underside Z=52 and top Z=57. Clamp crossbars between nut/washer pairs, and the carrier between its own pairs. The carrier's flat base is Z=−19…−15; its three posts touch the controller acoustic/bottom face at Z=−24.3155. The controller component face points downward. Mount only H1/H2/H3; leave H4 unsupported. Secure USB/power leads without loading the stand or RF antenna region.
7. Survey the assembled aperture centers and board planes, then perform acoustic phase calibration. Preserve controller-port mapping. Record assembly ID, PCB serials, measured coordinates, uncertainty, temperature and phase-calibration ID in `assembled-survey-template.csv`. Repeat after disassembly, changed prints, a loose pin, significant heat exposure or impact.

Printed pins/faces and ordinary PCB NPTH tolerances do **not** give exact coordinates. The fabrication drawing allows hole-position ±0.075 mm, ordinary-hole size +0.13/−0.08 mm, and slot size ±0.20 mm. Ø1.5 mm pins deliberately allow insertion and leave appreciable clearance. Hand biasing is a reproducible assembly procedure, not a specified sub-0.1 mm accuracy guarantee. Printed layer heights also quantize the distinct Z spacings. For tighter repeatability use qualified bushes/post-machining or a measured CNC fixture. The PCB aperture, internal microphone port and frequency-dependent acoustic phase center are different references.

## What the checks establish—and what remains

The builder screens printed-part interference, all boards/connector/MEMS envelopes, conservative other-component envelopes, the expanded ESP32 antenna exclusion, three prescribed PCB contacts, unobstructed Ø3 mm vertical columns above all acoustic entries, and the reviewed harness envelopes (6 mm connector departures, 3 mm free lead). Every screened cable length is ≤120.58 mm, leaving ≥29.4 mm relative to the nominal 150 mm lead; that figure includes the searcher's 20 mm slack allowance. Actual length conventions, boots and bend radius still need checking.

The independent verifier reopens STL/STEP/FCStd files, checks mesh closure/print bounds, recovers exported acoustic-bore coordinates, verifies support contacts, metal-pin clearance, nominal screw/head/nut engagement, tie passages and stand-rod/fastener clearance from the cable paths. The reviewed PCB hashes and all packaged geometric inputs are recorded; stale parameters/builder/inputs are rejected.

These are **geometry checks**, not structural or acoustic qualification. The support frame sits above the microphone plane and can scatter sound or obstruct oblique directions even though vertical entry columns are open. The free-field array simulations did not model this fixture or the boards. Measure directional response with the fixture assembled, compare against a minimally supported arrangement, and recalibrate/revise the support geometry if it introduces direction-dependent errors. A lower, more open support or machined bracket may be a later improvement. Check rocking, flex, creep, cable loading and stability on the real assembly before trusting localization. Scope probes and connector latches must also be checked with actual tools; simplified solids do not model every component/test point.

## Rebuild

Requires FreeCAD's Python modules and Pillow for previews. With `FreeCAD`, `Part`, and `Mesh` available to Python:

```
python3 build_fixture.py
python3 verify_fixture.py
python3 make_previews.py
python3 make_guides.py
python3 package_fixture.py
```

Alternatively open `rebuild.FCMacro` in FreeCAD to regenerate geometry/checks; generate the browser/image previews separately with Pillow. Sources and reviewed input snapshots are included, so the package does not depend on older fixture revisions. Full local PCB files, when present, are checked against the reviewed hashes. When absent, rebuilding reports that it is using packaged reviewed dimensions rather than claiming a fresh PCB verification.
