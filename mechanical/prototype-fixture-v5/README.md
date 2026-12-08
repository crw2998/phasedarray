# Split-array fixture v5: vertical supports on braces supported at both ends

V5 replaces v4's long microphone-support arms. Every microphone board now sits on vertical support columns directly over transverse beams. Each beam spans an inner and outer longitudinal rail; both rails join end crossbars. Taller station towers have diagonal bracing. There are no separate side risers or long arms carrying a board out from a side riser.

**The eight acoustic aperture coordinates, PCB yaws and channel mapping are unchanged.** The controller is lowered **17 mm** to clear the new frame and its hardware, including the expanded antenna exclusion. Acoustic openings face upward; microphone packages and RJ45 bodies face downward. Vertical order is microphones, their packages/jacks, supported frame, controller, then feet/table.

**Status:** checked prototype CAD, not a wind-qualified structure. Printed joints, plastic creep, rail bending, cables and the supporting table can still move. Supporting each beam at both ends removes an avoidable flex mechanism; it does not establish a vibration-free assembly. Keep v4 and earlier parts separate from this revision.

## Files and printing

All individual STL/STEP files in `output/` use millimeters, 100% scale, and the intended bed face at Z=0. Native `prototype-fixture-v5.FCStd` and `assembly-reference.step` show the assembled operating pose; do not print them as one object.

| Individual export | Installed quantity | Orientation |
|---|---:|---|
| `side-rail-left.stl`, `side-rail-right.stl` | 1 each | Flat frame down |
| `crossbar-front.stl`, `crossbar-rear.stl` | 1 each | Flat down |
| `station-N-vertical-tower.stl`, N=1–8 | 1 each | Broad foot down, columns upright |
| `controller-carrier.stl` | 1 | Flat rails down |
| `bench-foot-print-three.stl` | 3 | Wide end down |
| `pin-fit-coupon-test-only.stl` | Test only | Flat base down |

There are **15 distinct STLs and 16 installed printed pieces**, plus the coupon. Largest width is232 mm; the configured part envelope is240 mm. Mark each station number before assembly; feet/bolt placements vary to clear neighboring towers. Do not interchange towers or use v4's screw schedule.

Full-solid installed volume is approximately **287.98 cm³**, or **357 g of PLA at1.24 g/cm³**. This is more material than v4's172.12 cm³: the two complete rail frames and supported transverse beams account for much of the increase. Actual infill/support consumption and print time must come from the slicer; no support-volume estimate is claimed.

Starting print settings: calibrated indoor PLA,0.4 mm nozzle,0.20 mm layers,5–6 walls,5 top/bottom layers and35–50% infill. These are starting assumptions, not a tested printer profile. Outdoor sun/heat, material changes and sustained loads require new creep/stiffness checks. Do not scale prints to fix fit; that changes the array coordinates.

1. Print the fit coupon first. The y=7 row contains Ø1.50,1.55,1.60,1.65,1.70,1.75 mm sockets from left to right along its84 mm length. The y=19 row contains Ø3.05,3.10,3.15,3.20,3.25,3.30. Nominal PCB locator sockets areØ1.65; structural registration sockets areØ3.20. Test actual purchased pins.
2. Print station3's short tower and one taller tower. The rear upper crosspiece has an approximately16 mm clear span between its columns. Qualify its bridge and the small nut-slot roofs in the slicer; use localized removable supports if necessary. Keep support/debris out of the locating sockets and side-entry nut passages. Tall towers' diagonal braces are already in their upright print pose.
3. Print one bank frame and a crossbar. Inspect flatness and joint seating against a reference surface before printing the full set. Reject rocking/warped frames rather than forcing them flat with the PCB. Keep a spare foot and tower.

`printability-screen.json` records CAD downward faces and bed contact. Face bounds are not a slicer's unsupported spans. Print accuracy, layer quantization, bridge quality and actual contact seating require physical checks.

## Support and registration

Each station has three component-face contacts around existing NPTH holes, as in v4:

- H1 `(4,25)`: annulus R1.00–1.90 mm, with the primary round PCB locator.
- H3 `(4,30)` and H4 `(26,30)`: annuli R1.20–2.00 mm, held by M2 clamps.
- H2 `(26,25)`: secondary slotted PCB locator; its boss stops0.5 mm below the component face and is not a fourth contact.

The paired vertical walls beneath H1/H3 and H2/H4 bear directly on the tower foot, which sits on the supported transverse beams. The rear upper crosspiece also has a support at each end. Short mounting lugs attach the tower feet to the frame; these do not carry a microphone at the end of a long arm.

Actual component courtyards, including the microphone and jack, are recorded in `inputs/module-component-courtyards.json` and checked against the supports. Inspect the received support lands for solder/debris, component encroachment, copper/mask height and warpage. No printed support may load a component or touch the acoustic face or MEMS package. Do not force a board that cannot seat cleanly.

Nominal PCB thickness is1.60 mm. Because the contacts are on the component face, actual thickness affects aperture Z. Survey actual thickness, installed aperture coordinates and board planes; qualify shims or revised supports if needed. The PCB opening, internal microphone port and frequency-dependent phase center are distinct references. Ordinary PCB hole/pin fits and printed dimensions do not establish exact phase-center positions.

Two Ø3 mm pins locate each tower foot to its frame, with one round receiver and one local-X slotted receiver. The frame crossbar joints also use a primary round/secondary slotted receiver. Seat each interface consistently before tightening. Do not allow pin floors, warped faces or debris to hold joints apart.

## Hardware and assembly

| Hardware | Quantity |
|---|---:|
| Ø1.5×6 mm PCB locator pins | 16 + spares |
| Ø3×6 mm structural registration pins | 24 + spares |
| M2×10 screws, nuts AF4×1.6, washers OD≤4×0.5 | 16 each |
| M3×20 screws | 24:16 towers,8 crossbar joints |
| M3×16 screws | 3 controller mounts |
| M3 locknuts AF5.5,height≤4 | 27 |
| M3 washers OD≤7,thickness0.5 | 54 |
| M4 threaded rods,85 mm long | 3 |
| M4 ordinary nuts AF7,height3.2 | 15 |
| M4 washers OD≤9,thickness0.5 | 12 |
| Zip ties width≤2.5,thickness≤1.3 | 16 + spares |
| Nominal150 mm straight-through Ethernet leads | 8 |

Use non-countersunk screws. Modeled M3 heads are OD≤6,height≤3; M2 heads OD≤4,height≤2. Lengths are measured under the head. Verify actual hardware dimensions, full locking-element engagement and at least two complete threads past each nut. Cut/deburr rods away from electronics.

1. Assemble the two bank frames and end crossbars with eight registration pins and eight M3×20 bolts. Crossbars sit on the bank ends; bolt heads face up and locknuts are underneath. The small relief at the rear inner-rail corners clears the rear stand washer; its bearing seat is the rear crossbar.
2. Fit two Ø3×6 pins for each tower, fixed3.5 mm deep in the frame and projecting2.5 mm into its receivers. Seat each matching numbered tower. Insert its two M3×20 screws **upward from below the frame**, with washers under their heads. Washers and locknuts sit above the tower foot. Install/tighten these before the controller blocks access. Some neighboring feet use offset bolt lugs; follow the actual holes, not a copied spacing.
3. Load M2 nuts sideways into each tower's upper pockets. Fit both Ø1.5×6 PCB locator pins; apply any retention material and fully cure it before bringing in electronics. H1 receives the round locator and H2 the slot. Gently bias each board along its local+X/+Y and alternately tighten H3/H4. M2 heads/washers sit on the upward acoustic face. Do not bow the board or create a fourth support contact.
4. Fit the three feet and stand rods. Operating Z coordinates: bench−90; foot tops−70; rods−85…0; bank frame−23…−15; crossbars−15…−10. Front rods pass through both bank ends and front crossbar; the rear rod clamps the rear crossbar. Nut/washer pairs clamp each frame stack above and below. The controller carrier spans−39.5…−36.5, with its posts contacting the controller's bare/bottom face atZ−41.3155. Components face down. Controller H1/H2/H3 are supported; H4 remains unsupported. Clamp the carrier separately and keep the expanded antenna region clear.
5. Route the leads using `inputs/underboard-cables.json`. Connector departures stay straight for20 mm; bends must remain smooth and leave the boards unloaded. Two slots in each tower foot provide gentle retention points. A tie is not a qualified rigid strain clamp. Hold the lead in its neutral position; use a suitable soft spacer/clip if needed rather than pulling it against the foot. Support the jack by hand during mating, with power off. Never connect these microphone ports to Ethernet or PoE.
6. Check rocking, tower/rail flex, joint movement and cable loading, then add witness marks. Survey apertures/board planes and retain serials/channel mapping in `assembled-survey-template.csv`. Perform acoustic calibration and directional tests. Re-survey after maintenance, impact, heat, changed prints or loose joints.

The revised longest cable screen is **143.76 mm including20 mm slack**. The modeled physical path is therefore123.76 mm, leaving26.24 mm against a nominal150 mm lead for the allotted slack and extra tolerance. Only6.24 mm remains beyond that20 mm slack allowance. This is a geometric screen, not validation of the purchased lead's effective length, boot size, minimum bend radius or stiffness. **Test the longest route with a real lead before committing to the full print batch.** Longer leads or a revised controller/frame pose may be needed if its boots/bends use more room.

## Verification and physical limits

The builder checks reviewed PCB hashes, valid/manifold single-part exports, print bounds, fixture/electronics/cable interference, component-face contacts, acoustic-entry columns and antenna exclusion. Independent readback reopens STL/STEP/FCStd, recovers actual aperture coordinates, checks component courtyards, continuous vertical support walls and both transverse-beam ends, fasteners/locking engagement, nut insertion, all hardware pairs and antenna/cable clearance.

Clock/data/ground/rail contacts retain a modeled0.6 mm-diameter,20 mm-long fine-tip approach from below, clear of printed parts. Complete probe bodies, hand space and electrical loading remain unqualified. With the frame underneath, a probe may need to approach through a frame opening or at an angle; do not assume the entire probe assembly follows the modeled fine-tip cylinder.

Wind/vibration resistance is not established by collision checks. Test the assembled structure under gentle lateral loading and representative airflow, including real cables and the intended stand. Check for permanent movement, ringing, joint slip and repeatable return to measured coordinates. The whole rail frame and supporting table remain possible flex sources. A machined/bushed bracket remains an option if printed stiffness or repeatability is inadequate.

The free-field simulation did not include boards, connectors or fixture scattering. Moving support below the microphones removes the overhead lattice, but neighboring stations and hardware can still affect oblique sound. Measure directional response and recalibrate/revise if necessary. These files are for a prototype, not production-qualified mechanics.

## Rebuild

Requires FreeCAD Python; previews additionally use Pillow and NumPy. Cable regeneration also uses NumPy. `inputs/assessed-split-irregular-banks-0047.json` retains the original study; `inputs/operating-pose.json` records the unchanged mic coordinates and lowered controller.

```
python3 build_fixture.py
python3 make_guides.py
python3 verify_fixture.py
python3 make_previews.py
python3 package_fixture.py
```

To regenerate routes, run `route_harness.py` first, then the full pipeline. Its fixed endpoints already account for the lowered controller. `rebuild.FCMacro` rebuilds geometry, guides and readback from FreeCAD; generate previews/package afterward. Local reviewed PCBs are hash-checked when available; otherwise the report says packaged dimensions were used. Reports and the package manifest bind sources/inputs/artifacts by hash.
