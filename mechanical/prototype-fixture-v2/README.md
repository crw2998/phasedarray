# Eight-microphone prototype fixture v2

This revision makes the small, damage-prone features replaceable and puts every printable part in an explicit print orientation. Keep v1 as a reference; do not mix its frame, mounts or fastener lengths with v2.

The **eight microphone coordinates and channel assignments are unchanged**: 180 mm horizontal aperture, alternating 20 mm heights. The main frame remains one 220 mm print. Each microphone uses the same removable cartridge. Four cartridges sit on separate 20 mm risers. Cable anchors, alignment keys, controller spacers and bench feet are separate prints. The PCB locating pins are metal, not thin printed posts.

This is a repairable indoor prototype, not a failure-proof fixture. The main frame is still a shared structural part. A crack, warped frame, loose joint, moving locator, or failed cable anchor requires inspection and repair before trusting coordinates. New joints add uncertainty; measure the installed microphones and re-survey after reassembly.

## What to print

All STL files use millimeters, already oriented with their intended bed face at **Z=0**. Do not print the assembled STEP or the complete FCStd document as one object.

| STL in `output/` | Installed quantity | Suggested spares | Bed orientation / purpose |
|---|---:|---:|---|
| `main-frame.stl` | 1 | — | Flat ring and rails on bed; no tall integral microphone posts |
| `microphone-cartridge-print-eight.stl` | 8 | 2 | Flat underside down; short PCB supports and open screw guides upward |
| `height-riser-print-four.stl` | 4 | 1 | Flat bottom down; linked vertical posts and larger key wells upward |
| `alignment-key-print-24-plus-spares.stl` | 24 | 8 | Wide flange down; short shaft upward |
| `cable-anchor-low-print-four.stl` | 4 | 1 | Wide rectangular base down |
| `cable-anchor-high-print-four.stl` | 4 | 1 | Wide rectangular base down |
| `controller-tray.stl` | 1 | — | Flat underside down; PCB supports upward |
| `controller-spacer-print-three.stl` | 3 | 1 | Upright |
| `bench-foot-print-three.stl` | 3 | 1 | Wide end down |
| `locator-fit-coupon.stl` | Test only | — | Flat base down; six blind pin sockets and fit checks |
| `station-fit-base-test-only.stl` | Test only | — | Flat base down; test a real cartridge and two keys before the main frame |

The **interactive preview has a View selector**: assembled operating pose, or any individual STL in its print pose. The printable parts are not laid out as one bed job. Print the main frame separately and arrange small parts on additional plates without scaling. Keep one spare set of keys and at least one spare cartridge before assembling electronics.

## Printing and fit qualification

Assumptions: indoor PLA, 0.4 mm nozzle, 0.20 mm layers. Start with a normal calibrated material profile, 5–6 walls, 5 top/bottom layers and 35–50% infill. Small keys and narrow supports will largely be walls regardless of the infill setting. These are starting settings, not a validated printer recipe. Do not scale STLs to adjust fits: that changes microphone coordinates.

1. Print the socket coupon, two keys, one cartridge and the station test base first. Coupon sockets **1–6 are 1.45, 1.50, 1.55, 1.60, 1.65 and 1.70 mm**. They have the same 2.1 mm floor height as the cartridge's pin sockets. Test the actual purchased metal pins, several PCB locator holes/slots, and M2 nut fit.
2. Select a socket that accepts the pin gently. The nominal cartridge socket is 1.65 mm. A snug socket may retain a pin directly; otherwise retain it with a very small amount of suitable epoxy, applied and fully cured with **no electronics present**. Keep epoxy below the PCB support plane. Verify the pins do not rock or pull out. The pin must seat at the socket floor. Do not hammer a pin into a cartridge or force a PCB onto it.
3. Test the cartridge on the station test base using the two keys and three M3 fasteners. All mating faces must seat fully. The keys must not hold the faces apart; their flanges sit 0.2 mm below the mating plane nominally (1.6 mm flange, 1.8 mm recess). Test a riser stack too before committing to four risers. Tune `key_diameter_mm`, `key_socket_diameter_mm` and, if necessary, the flange-well allowance in the generator. Do not file the mating plane or selectively shorten PCB supports.
4. The main frame, keys and cable anchors have no intended elevated bridge roofs. The riser's key towers widen gradually. The controller tray has one small local overhang. The cartridge and coupon contain small underside nut-pocket roofs; one cartridge key receiver also has a small roof under its seating wall. Inspect these in the slicer. Use localized painted support if necessary, rather than filling every opening. Support residue must be removed from nut wells and locating features with no electronics nearby.
5. Avoid support contact on the three PCB support tops, locator sockets, key wells, and joint mating faces. First-layer flare can affect bottom-facing nut pockets and cartridge edges: tune compensation with the test prints instead of sanding an assembled station.
6. Use the slicer to check the complete frame footprint including any brim against the P2S profile. It remains 220 mm across nominally, within the advertised 256 mm bed. Let it cool before removal. Inspect for warp and confirm all three PCB support tops on each cartridge are coplanar.

`printability-screen.json` reports elevated downward-facing CAD surfaces, including pocket roofs. It is a geometric screen, not a Bambu Studio toolpath check. `print-plan.json` lists quantities and full-solid CAD volumes; it excludes supports, brim, spares and actual infill. Obtain filament and time estimates from your final slices. Installed full-solid CAD volume is approximately 259.5 cm³ versus 174.7 cm³ for v1, about 49% more; these are not filament-use estimates. This revision trades additional plastic and assembly hardware for replaceable mounts and anchors, rather than claiming less total material than v1.

## Locating and clamping

Each PCB is supported only on its original three allowed bottom-face areas: annuli around H3/H4 at (4,30)/(26,30), and the Ø3 mm disk at (15,17). The acoustic opening at (14.68,23) has an open R1.5 mm exclusion through the fixture. No locating-pin shoulder touches the PCB underside.

Use **sixteen smooth Ø1.5 × 6 mm metal dowel pins** in the cartridges. A [commercial example from WDS](https://www.wdscomponents.com/en-gb/1-5mm-x-6mm-steel-precision-dowel-pin) specifies these dimensions; equivalent clean, smooth-ended pins are suitable after fit testing. Check received length, diameter, ends and condition. They project nominally 2.6 mm above a shoulder that is 0.5 mm below the PCB face. The end is therefore about 0.5 mm above a nominal 1.6 mm PCB's component face. H1 remains the round locator and H2 the slot along board X. The deliberate clearance allows safe insertion; metal pins do not make PCB-hole tolerances disappear.

Each cartridge is held to the frame with three M3 fasteners arranged in a triangle, outside the PCB outline. A low station has two captive flanged keys between frame and cartridge. A high station has two keys between frame and riser and two between riser and cartridge. Round/slot receivers relieve relative expansion along the second locator's X direction. Keys aid registration; **bolt friction and fully seated faces carry the assembly load**. The flange wells and shaft receivers have clearance, so this is not a zero-clearance kinematic coupling.

Seat each interface consistently: in the print-oriented station axes, gently bias the upper part toward +X and +Y before tightening its three bolts progressively. Preserve that seating direction after maintenance. For a high station, seat and snug the riser on the lower keys, then seat the cartridge on the upper keys and finish tightening the stack. There are no separate lower-riser fasteners: keep the riser seated while tightening. Verify no rocking or visible gaps. Tighten before installing a PCB; do not use a PCB as a lever or let it bow.

The PCB retains its two light edge-seating screws and two M2 vertical clamps. Open-top guides and nut wells replace horizontal bore roofs. Place the guide nuts and screws with the board absent. Use smooth/blunt ends, light contact at board edges, then alternate the two vertical clamps. These screws establish consistent locator contact and are not position-adjustment screws. Keep heads/washers within the module's **Ø4.0 mm maximum** envelope.

## Hardware

| Hardware | Quantity | Use |
|---|---:|---|
| Ø1.5 × 6 mm smooth metal dowel pins | 16, plus spares | Two PCB locators per cartridge |
| M2 ×8 mm screws, head OD ≤4 mm | 16 | PCB vertical clamps, same length at all eight stations |
| M2 ×8 mm smooth/blunt-end screws | 8 | Left-edge seating |
| M2 ×10 mm smooth/blunt-end screws | 8 | Rear-edge seating |
| M2 nuts, 4 mm across flats | 32 | PCB clamps and seating screws |
| M2 jam nuts | 16 optional | Retain edge-seating settings |
| M3 ×16 mm screws | 28 | 12 low-station mounting screws and 16 cable-anchor screws |
| M3 ×35 mm screws | 12 | High-station mounting stacks |
| M3 locknuts, height ≤4.0 mm | 40 | Exposed station and anchor joints |
| M3 washers, OD ≤7 mm, thickness ≤0.5 mm | 80 | One under each joint screw head and exposed locknut |
| M3 ×60 mm screws | 3 | Frame / controller spacer / tray / captured foot nut |
| M3 ×16 mm screws | 3 | Controller PCB |
| Ordinary M3 nuts | 6 | Three foot traps, three controller fasteners |
| M3 washers | Up to 12 | Controller/carrier hardware; verify stack |
| Zip ties, width ≤2.5 mm, thickness ≤1.3 mm | 16, plus spares | Two independent ties per cable anchor |

These lengths assume the modeled stack, the stated thin washers and locknut height. The high stack is 29 mm before washers/nut: a 35 mm screw must fully engage the locking element and leave at least two complete M3 threads visible beyond it. **Measure the received hardware.** Use a longer screw if engagement is insufficient and check the protruding end remains clear. The low-stack fasteners also project beyond the frame underside. Nuts and washers are accessible from beneath the suspended frame; the main frame has no captive nut roofs for these joints. Use modest hand torque, inspect for crushed plastic, and place witness marks on tightened hardware.

## Assembly

1. Complete all printing, deburring and pin retention before bringing in PCBs. No drilling, sanding, adhesive application or support removal near microphone openings.
2. Fit frame keys from its upper face. Put risers at stations **2,4,6,8** and cartridges directly on the frame at **1,3,5,7**. Add the second pair of keys on each riser. The keys are captured by the next clamped part; they require no glue and can be replaced after unbolting that station.
3. Seat the parts consistently and tighten their three M3 joints. Verify the keys do not prevent broad face contact. Insert each cartridge's two M2 clamp nuts from beneath **before bolting it down**; they are inaccessible through the assembled frame. The station test base must qualify these pockets first.
4. Mount and lightly seat the microphone PCBs, then tighten the M2 clamps without bowing boards. Mark each module serial number, station and frame identity.
5. Install low cable anchors at odd stations and high anchors at even stations, with two M3 bolts each. Each anchor has **two pairs of vertical tie slots**. The matching open-top grooves in the main frame form the return paths under the anchor. Lay the two ties into those grooves before bolting down the anchor; the ratchet heads remain above it. Do not assume a blind vertical slot alone is a usable tie loop.
6. Connect the short straight-through cables and secure two relaxed ties around each cable/boot. Leave latch access and a slack service loop. Actual cable boots and bend radius need a fit check. Both rails connect each anchor platform back to the frame; a failed tie can be replaced independently. A cracked anchor still requires replacement.
7. Install the v2 controller tray, its three spacers and three bench feet. The support locations are at 22.5°, 157.5° and 292.5°, between microphone stations; the three feet surround the array center. Do not substitute the v1 tray or its mounting-hole positions. Mount the controller at H1/H2/H3 only. H4 has no hard support. Do not route cables or metal through the antenna notch. The retained carrier clears the same conservative antenna envelope, and a straight USB plug/strain relief must be ≤14 mm wide in its access corridor.
8. Invert the complete assembly for operation: acoustic openings face up, component faces down. Stand it on the three feet and confirm actual connectors, controller components and fasteners clear the bench. The main frame and its PCB support posts are on the acoustic side; their effect on response requires calibration.

The assembly CAD uses the print-oriented frame coordinates. The CSV and default browser view use operating coordinates. In v2, the print-oriented seat heights are 12/32 mm; the operating acoustic-opening coordinates remain 20/0 mm, exactly as in v1. The controller is 2 mm closer to the microphone planes in operating coordinates than in v1. No electronics or PCB files change.

## Measurement and maintenance

The nominal CSV is a design reference, not metrology. Survey each installed acoustic opening and board plane, with uncertainty and temperature, using the provided survey CSV. Keep that survey separate from acoustic delay/phase calibration. The effective microphone phase center is not established by the exterior PCB opening alone.

No sub-0.1 mm repeatability, printed stiffness or thermal stability is claimed. PCB hole/slot tolerances, dowel clearance, retained-pin location, printed mating faces, warpage, clamp force, cable loading and the additional high-station joint all contribute. Record positions before/after cable handling and a recording session. Set an acceptable motion budget before relying on localization accuracy.

Replace a damaged cartridge, key, riser or cable anchor without reprinting the main frame. Remove the affected PCB before replacing or repairing its printed parts. After any locator/joint work, re-seat, inspect the hardware, re-survey and re-calibrate the affected channels. Recheck witness marks and pin retention periodically. PLA creep and temperature changes remain relevant, and a machined reference structure may still be needed if measured stability is inadequate.

## Rebuilding and verification

Edit `parameters.json`, then run `rebuild.FCMacro` in FreeCAD 1.0+ with the script and parameters beside it. The FCStd contains editable Part solids, rather than a live parametric feature tree; editing displayed metadata alone does not regenerate geometry. Source-board hashes are checked when the PCB repository is present. Standalone rebuilding records the reviewed hashes when those boards are unavailable.

`build_fixture.py` validates solids, STL manifoldness and self-intersections, print bounds, assembly interference, PCB contacts, acoustic and connector clearance, MEMS clearance, antenna clearance and approximate cable reach. It checks unchanged operating coordinates against v1 when v1 is available. `verify_fixture.py` independently reopens the native/STEP/STL exports, checks fastener paths and tie channels, and writes the printability screen. These checks cover CAD, not physical print performance. Bambu Studio slicing, coupon fit, stiffness/motion testing, installed metrology and acoustic/RF qualification remain necessary.

Run `make_previews.py` to rebuild standalone HTML/PNG views. Run `package_fixture.py` after verification to create a ZIP with source, CAD, individual print files, coordinates, reports and a SHA-256 manifest.
