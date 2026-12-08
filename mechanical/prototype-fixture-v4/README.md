# Split-array fixture v4: support underneath

V4 replaces the overhead support arrangement in v3. **Acoustic PCB openings face upward; the microphone packages and RJ45 bodies face downward.** The eight nominal aperture coordinates, board yaws, controller position and channel mapping are unchanged from `split-irregular-banks-0047`. The controller remains below the microphones, between their mounts and the lower bank frame.

Two low side-rail banks and two crossbars carry eight outboard risers. Each riser supports a cradle whose arms pass below the RJ45 body. Three small contacts hold the board at component-free mounting-hole neighborhoods. There is no shared overhead frame and no raised cable-anchor platform. Small metal locator-pin tips and M2 clamp heads still project above the acoustic face.

**Status:** printable prototype geometry, subject to physical qualification. CAD checks establish fit, not acoustic transparency, stiffness, accurate printed dimensions or real cable-bend compliance. V1–V3 are preserved; do not mix their mounts or screw schedules with v4.

## Print files

All individual STL/STEP exports are in millimeters, at 100% scale, with the intended bed face at Z=0. `prototype-fixture-v4.FCStd` and `assembly-reference.step` show the operating assembly and must not be printed as a single object. Electronics and some metal hardware are simplified references; ordinary screws/nuts are omitted from the assembly preview but checked by the independent verifier.

| File in `output/` | Installed quantity | Print orientation |
|---|---:|---|
| `side-rail-left.stl`, `side-rail-right.stl` | 1 each | Flat on bed |
| `crossbar-front.stl`, `crossbar-rear.stl` | 1 each | Flat on bed |
| `station-N-cradle.stl`, N=1–8 | 1 each | Long lower arms flat on bed; PCB support posts upward |
| `station-N-side-riser.stl`, N=1–8 | 1 each | **Lying on its flat side**, already oriented in the STL |
| `controller-carrier.stl` | 1 | Flat rails down; three PCB contacts upward |
| `bench-foot-print-three.stl` | 3 | Wide end down |
| `pin-fit-coupon-test-only.stl` | Test only | Flat base down |

There are **23 distinct STLs, 24 installed printed pieces**, plus the coupon. Keep a spare cradle and foot. The largest part is 232 mm wide; the configured part envelope is 240 mm, leaving room on the user's larger printer bed. Check brim/skirt placement in the slicer. Every station's cradle and riser is specific to that station; mark numbers before assembly.

The full-solid installed volume is **172.12 cm³**, about **22% less than v3's 220.95 cm³**. At 1.24 g/cm³ this is approximately 213 g of PLA if completely solid. Infill, supports and spares change the actual quantity; obtain it from the sliced plates. No slicer support-volume estimate has been made.

## Print qualification

Starting assumptions: calibrated indoor PLA, 0.4 mm nozzle, 0.20 mm layers, 5–6 walls, 5 top/bottom layers, 35–50% infill. These are starting settings, not a tested printer profile. Do not scale models to fix sockets, because that changes the array geometry. Heat, creep and any material/profile substitution require new dimensional and mechanical checks.

1. Print the fit coupon first. With its 84 mm dimension horizontal, the y=7 row has Ø1.50, 1.55, 1.60, 1.65, 1.70 and 1.75 mm sockets, left to right. The y=19 row has Ø3.05, 3.10, 3.15, 3.20, 3.25 and 3.30 mm sockets. Nominal sockets are Ø1.65 for PCB pins and Ø3.20 for structural registration. Check the purchased pins, not just a nominal diameter.
2. The risers print on their sides, so their registration and mounting bores are horizontal. **A coupon printed with vertical holes does not qualify horizontal-hole fit.** For a second test, place the same coupon on its 84×7 mm edge, 26 mm tall, with a brim; align the horizontal hole direction with that of the riser. Also test an actual riser before the full batch. Check pin insertion, socket floors and fully seated faces; oval or sagging holes must not lift a joint.
3. Print station 3's cradle and riser, and one taller riser. Cradles have a small elevated rear shelf joining the two mounting posts. Inspect the sliced toolpaths and use localized removable supports under that shelf if bridging/cantilevering is poor. Keep supports out of locating sockets, long bores and side-entry nut slots. Qualify the small nut-slot roofs explicitly. Risers' broad side faces are flat on the bed; their diagonal braces do not require suspended upper-ring bridges.
4. Print a side rail and crossbar next. Check flatness against a reference surface and qualify the two-pin/two-bolt joint. Only then print the remaining parts. Remove supports, deburr and complete pin retention before installing electronics.

`printability-screen.json` lists flat-bed contact areas and elevated downward CAD faces. It is not a slicer result: face bounds are not unsupported bridge spans. Layer quantization and print shrink affect the nominal Z spacings. As-built positions require measurement.

## Changed board mounting interface

V4 intentionally replaces v3's acoustic-face contact scheme. Its **three contacts are on the component face**, around existing NPTH holes:

- H1 `(4,25)`: annulus R1.00–1.90 mm; also the round planar locator.
- H3 `(4,30)` and H4 `(26,30)`: annuli R1.20–2.00 mm; M2 clamps.
- H2 `(26,25)` remains the slotted planar locator, with its printed boss 0.5 mm clear of the component face. It is not a fourth support.

The reviewed PCB component courtyards clear these supports. `inputs/module-component-courtyards.json` records those rectangles and the reviewed module hash; the verifier checks all eight components, including the MEMS and RJ45, with conservative height envelopes. Before assembly, inspect the **received** support lands for solder, debris, component encroachment and flatness. Copper/mask heights and PCB warpage are not represented by courtyard checks. If the three lands cannot seat cleanly without loading a component, do not force this mount; revise the contact arrangement or use a qualified machined fixture.

The acoustic opening remains unobstructed, and no printed support touches the acoustic face or MEMS package. Support height assumes a **1.60 mm PCB**. Board-thickness tolerance therefore affects acoustic Z; measure actual thickness and installed aperture positions. The nominal geometry is not a precision guarantee. Use qualified shims or revised support heights if necessary, then re-survey. The PCB aperture, internal microphone port and frequency-dependent phase center remain different references.

Fine clock/data, ground and rail contacts remain open to a 0.6 mm-diameter, 20 mm-long modeled probe-tip approach from below. This screen checks printed fixture clearance only; it does not qualify a complete probe body, hand clearance, solder joints or probe electrical loading. Follow the board's existing low-capacitance probing guidance.

## Hardware and assembly

Use smooth metal locating pins. Screws are socket/button/pan heads, not countersunk. Modeled M3 head OD ≤6 mm, height ≤3 mm; M2 head/washer OD ≤4 mm, head height ≤2 mm. Lengths are measured under the head.

| Hardware | Quantity |
|---|---:|
| Ø1.5×6 mm PCB locator pins | 16 + spares |
| Ø3×6 mm registration pins | 40 + spares |
| M2×10 screws; M2 nuts AF4, height1.6; M2 washers OD≤4, thickness0.5 | 16 each |
| M3 station screws | 16, two per station; lengths below |
| M3×20 crossbar screws | 8 |
| M3×16 controller screws | 3 |
| M3 locknuts AF5.5, height≤4 | 27 |
| M3 washers OD≤7, thickness0.5 | 54 |
| M4 threaded rods, **60 mm long** | 3 |
| M4 ordinary nuts AF7, height3.2 | 15 |
| M4 washers OD≤9, thickness0.5 | 12 |
| Zip ties width≤2.5, thickness≤1.3 | 16 + spares |
| Nominal150 mm straight-through Ethernet leads | 8 |

| Station / port | Riser height mm | Two M3 station screws |
|---|---:|---|
| 1 / 4B | 37.1391 | ×55 |
| 2 / 4A | 27.7504 | ×45 |
| 3 / 3B | 21.9715 | ×40 |
| 4 / 3A | 47.5243 | ×65 |
| 5 / 2B | 50.5004 | ×70 |
| 6 / 2A | 44.6537 | ×65 |
| 7 / 1B | 22.7907 | ×40 |
| 8 / 1A | 44.6916 | ×65 |

Raised seats at the cradle ends make standard screw lengths fit. Use the specified thin washers and verify actual hardware dimensions, full engagement through each locking element, and at least two complete threads beyond it. No captive M3 nuts are needed in the cradles. The controller carrier is thinner/lower than v3, so its specified screw length is now ×16. Do not copy v3's screw schedule.

1. Fit the frame/crossbar joints: one round receiver and one slotted receiver, with two pins and two M3 bolts per interface. Assemble each matching station riser and cradle with two pins at each interface and two long M3 screws through the cradle, riser and bank. Bias interfaces consistently, seat faces fully and tighten progressively with modest torque. Pin floors, debris or warped faces must not hold parts apart. Locknuts are accessible below the bank.
2. Load M2 nuts sideways into each cradle's rear pockets. Fit both Ø1.5 mm pins, retaining them only with fully cured material applied before bringing in boards. Position H1's round hole and H2's slot over the pins; gently bias each PCB along its local +X and +Y and alternately tighten H3/H4. Heads and washers sit on the **upward acoustic face**. The three printed contacts seat against the downward component face. Do not bow the PCB or let it touch another support.
3. Fit feet and M4 stand rods. Operating coordinates: bench Z=−73; rod bottoms Z=−68, tops Z=−8; bank Z=−47…−41; crossbars Z=−41…−36. Front rods pass through **both bank end tabs and front crossbar**, clamped by nut/washer pairs above and below that whole stack. The rear rod clamps only the rear crossbar. The controller carrier base is Z=−22.5…−19.5, with its posts touching the controller acoustic/bottom face at Z=−24.3155; components face down. Only H1/H2/H3 have supports; H4 remains unsupported. Clamp the carrier with its own nut/washer pairs. Keep the expanded antenna region clear.
4. Use `inputs/underboard-cables.json` as the nominal route guide. Connector departures remain straight for20 mm; the free portion has small collision-screened bends. Route leads without loading the boards. Two slots in each cradle's lower outboard crosspiece provide **gentle cable-retention anchors**, replacing the raised platforms. Keep the lead in its neutral shape while fitting ties; do not crank it down against the crosspiece or distort the plug. Add a suitable soft spacer/strain-relief clip if the actual boot/lead cannot be retained neutrally. The ties are not a qualified rigid cable clamp. Support the RJ45 body by hand during mating, with power off.
5. Check frame rocking, post flex, cable loading and joint seating. Add witness marks. Survey installed aperture centers and board planes, retain PCB serials/channel mapping, and perform acoustic calibration. Re-survey after maintenance, impact, heat exposure, changed prints or loose pins. Never connect these microphone ports to Ethernet or PoE.

Ordinary PCB holes are not precision dowel fits: the cited fab permits hole-position ±0.075 mm, ordinary-hole size +0.13/−0.08 mm, slot size ±0.20 mm and nominal board-thickness variation. Hand biasing and metal pins aid consistent assembly but do not establish exact phase-center coordinates. `assembled-survey-template.csv` includes actual PCB thickness and measured coordinates. A CNC/bushed fixture remains an option if printed stiffness or repeatability is inadequate.

## Verification and remaining work

The builder verifies reviewed PCB hashes; single-solid/manifold exports; print envelopes; fixture/electronics/cable interference; the expanded antenna exclusion; three component-face contacts; zero printed acoustic-face contact; and Ø3 mm vertical acoustic-entry clearance. The independent verifier reopens STL/STEP/FCStd, recovers actual exported acoustic-bore positions, checks component courtyards, contacts, pins, fastener/nut engagement and insertion paths, tether slots, fine-tip fixture access and cable clearance around all modeled hardware. Input, source and artifact hashes reject stale results.

All eight revised cable screens remain ≤124.67 mm **including** 20 mm straight departures at both connectors and20 mm slack. This leaves ≥25.33 mm against a nominal150 mm lead. It is a geometric length allowance, not a vendor-length or bend-radius qualification. Actual boot dimensions, smooth bends, tie fit and cable stiffness still require a real lead test.

Moving structure below the boards removes the avoidable overhead lattice; it does not prove the assembly is acoustically transparent. Boards, connectors, higher neighboring stations and local hardware can still scatter sound or obstruct oblique directions. The free-field array simulation did not include this hardware. Measure directional response after assembly and revise/calibrate if it introduces significant bias. Structural flex, creep, print accuracy and real probe access also need physical checks. These are prototype files, not a production-qualified mechanical design.

## Rebuild

Requires FreeCAD Python modules; previews additionally use Pillow. `route_harness.py` optionally uses NumPy to regenerate routes, but existing reviewed routes are packaged.

```
python3 build_fixture.py
python3 make_guides.py
python3 verify_fixture.py
python3 make_previews.py
python3 package_fixture.py
```

To regenerate cable paths, run `route_harness.py` first, then repeat the complete pipeline. Keep the original source route report separate from the v4 output. `rebuild.FCMacro` rebuilds geometry, guides and readback checks from FreeCAD; run preview/package generation afterward. Local PCB files are checked when available; otherwise rebuilding reports use of packaged reviewed dimensions instead of claiming a fresh PCB verification.
