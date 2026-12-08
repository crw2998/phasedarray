# Printable long-05 fixture, revision 9

V9 prints the frame and all eight mic towers as **one part**. There are no tower screws, crossbar screws, printed keys or M2 nuts any more. The two board-clamp screws of each mic board thread straight into vertical Ø1.9 mm pilots in the tower seats. The frame itself was redesigned for stiffness per gram: deep members on direct load paths to the three stand rods, with no joint left at the centre line. Microphone positions, board poses and yaws are exactly v8's, and the verifier checks this against v8's own exported geometry.

**Status (1 Dec, late).** Cole printed the frame from commit da116f5 on 1 Dec and is assembling it. Both PCBs turned out to be mirrored in the CAD (v8 included). This package is now the **corrected design for future prints**: real board handedness, real controller port labels, a new controller carrier, and the real mic ports on the assessed positions. The printed da116f5 frame, with two hand trims, is described under *As built*. Its coordinates are in `output/as-built-microphone-coordinates.csv`. The printed fit, real stiffness and acoustic response still need a physical check. Previous revisions are preserved; v8 is untouched.

Use `optimized-fixture-v9-long-05-print-package.zip`, or the Bambu Studio plate files in `variants/long-05/output/bambu-studio/`. Print STLs at 100 % scale in millimetres. Do not print the assembled STEP or FCStd.

## Handedness fix (1 Dec): real boards, new carrier, real port labels

**Both PCBs were mirror images in the CAD, in v8 and in v9 up to da116f5.** KiCad draws a board from its front (component) side, with x to the right and y down. The CAD put those coordinates straight into a frame that it then turned component side down, without mirroring. Seen from above, a board mounted component side down shows its back, so its drawing appears mirrored. It was found on 1 Dec, as Cole's printed frame (da116f5) was being assembled, and confirmed from the KiCad files.

- **Controller E7** (90 × 94 mm). Relative to the board centre (x right, y rear, antenna edge at the rear), KiCad (kx, ky) is at (45 − kx, 47 − ky). The CAD had used (kx − 45, 47 − ky).
  - Holes: H1 (41, 42), H2 (−40.5, 42), H3 (20, −42), H4 (−15.5, −42). The CAD had (−41, 42), (40.5, 42), (−20, −42), and H4 at (15.5, −42), which it left unused.
  - The ports swap sides: J14–J17 = **1A, 1B, 2A, 2B on the right**, J18–J21 = **3A, 3B, 4A, 4B on the left**. The labels come from the schematic (`cad/native/controller-E7/ports.kicad_sch`, symbol values MIC 1A…4B) and agree with the PCB nets (pin 1 CLK_<port>; pin 7 LR: GND on A ports, +1V8 on B). The jacks are physically where the CAD had them (within 0.12 mm); only the labels move: 1A↔3A, 1B↔3B, 2A↔4A, 2B↔4B.
  - USB-C (J1) is at the rear edge, x +32 (the CAD implied −32). The antenna is centred, so its keep-out is unchanged.
- **Mic board D2** (30 × 34 mm). In the *seat frame* (the board seen from its acoustic face, the frame the towers are built in), KiCad (kx, ky) is at (30 − kx, ky).
  - The holes are symmetric about x = 15, so a real board drops onto the printed seats with H1↔H2 and H3↔H4 swapped. The seats (4, 25), (4, 30) and (26, 30) carry the real **H2 slot, H4 and H3**. The two M2 screws go through H4 and H3; **H1 is unused** (the CAD said H2).
  - The acoustic port, MK1's 0.8 mm NPTH at KiCad (14.68, 23.0), is at seat (15.32, 23): 0.64 mm from where the CAD put it.
  - The RJ45 body sits 4.88 mm further along the board's seat-frame x (KiCad 4.3–20.8 becomes 9.2–25.7). The cable's module end moves with it.
  - The probe pads TP1–TP6 move the same way (5.9–8.4 mm).

### Station → controller port (plug table)

| Station | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|---|---|
| **Plug into (real label)** | **2B** | **2A** | **1B** | **1A** | **4B** | **4A** | **3B** | **3A** |
| Old (mirrored) label, same jack | 4B | 4A | 3B | 3A | 2B | 2A | 1B | 1A |

Each station uses the same physical jack it always had, so every cable route is the same within 0.12 mm at the controller. `station_controller_ports` in `parameters.json` holds the plan; the builder, the routes, both coordinate CSVs and the calibration app use it. The routes were rerun from the real cable ends. Each station's screened length changed by 1.5 mm or less, because the module end moves with the real jack; the longest is station 1 at 142.0 mm (was 141.5), within the 145 mm limit.

### As built and for future prints

**As built** is Cole's frame, printed from da116f5, with the real boards on it. `output/as-built-microphone-coordinates.csv` lists these positions; `check_as_built.py` (`output/as-built-check.json`) re-checks the da116f5 frame from git against the real boards.
- Every acoustic port sits **0.64 mm** from its assessed position, along its own board (seat-frame +x). z is unchanged, and pairwise distances change by up to 1.16 mm. The CSV gives the offset per station. **This file is the calibration app's nominal prior** (`calibration/data/nominal-microphone-coordinates-long-05.csv` is a copy).
- **Two hand trims on the printed frame:**
  - **Station 7:** the real jack's lower corner overlapped the outer 1.8 mm of the left-rail top (x −70 to −68.2, y 19.7–22.2; 6.4–14 mm below the component face; 31 mm³). Cole cut that corner off.
  - **Station 2:** the real plug (12 × 8 mm about the mouth) ran into the right diagonal between towers 3 and 1, 10–22 mm out from the jack, over a 4.4 mm strip (112 mm³). The departure notch there had been cut for the mirrored jack, and the real one is 4.9 mm further toward tower 1. Cole widened the notch on that side.
  - Every other station's real jack and plug clears the printed frame (closest: station 7's plug, 14 mm).
- Seats: all three touch the real board at every station. The (4, 25) seat now lands on the H2 slot (6.2 mm² of contact against 8.2 for the round H1 the CAD assumed); H3 and H4 get 8.05 mm² each. Nothing on the real component face lies under any seat. The nearest items, from the KiCad file, are:
  - H3 seat: TP4 pad 3.8 mm outside the contact patch, R1 5.0 mm;
  - H2-slot seat: fiducial FID2 5.6 mm, the J1 courtyard 7.1 mm;
  - H4 seat: FID3 7.0 mm.
- The probe bores under the low boards (2, 3, 7) sit under the mirrored pad positions, 5.9–8.4 mm from the real test pads. They don't line up for probing from below.
- Controller: use the **new carrier**. Its four seats are on the real holes, and every M3×20 axis clears the printed frame. The nearest frame material is 9.0, 2.6, 12.7 and 6.6 mm from the H1–H4 axes, with each tip at z −19.9.

**For future prints (this build):** the CAD now models both boards with their real handedness and places each real port **exactly on its assessed position**. The towers move 0.64 mm along their boards, and the seats, pilots and stops move with them.
- The low boards' jack keep-outs, cable-departure notches and probe bores are cut from the real jack and pads. The station 2 and 7 trims are built in, and the builder checks every station's real jack body and a 12 × 8 × 25 mm plug body against the frame.
- The controller relief pockets sit on the real H1–H4 axes.
- Why move the seats rather than keep the as-built offsets:
  - the assessed coordinates are what the acoustic optimisation evaluated;
  - the move costs nothing in hardware;
  - it keeps "ports identical to v8 and the assessed layout" true for the design.
- The cost: a reprinted frame has different nominal coordinates from Cole's frame. Calibrate with `nominal-microphone-coordinates.csv` for a new frame and with `as-built-microphone-coordinates.csv` for the da116f5 one.

### Controller carrier (new, print it)

`controller-carrier.stl`. The v8/v9 carrier had mirrored holes, and its third seat landed on bare board 4.5 mm from H4.
- **Heights unchanged:** carrier top z −33.5, board back face −38.3155, and the same rod nut stacks. The gap between the carrier's upper rod nut and the frame's lower nut is 3.7 mm.
- **Contact:** only four **Ø6 annular seats** touch the board, on the Ø6.4 copper hole pads (about 19 mm² each). The 3.0 mm plate stays **1.82 mm** off the back face everywhere else.
- **Plan:** no plastic lies over any through-hole field. The clearances are:
  - RJ45 pin, shield and peg columns 0.83 mm, with the side bars at x ±44 outboard of them;
  - USB-C shell legs 0.22 mm;
  - the J3 header 14.6 mm.
  The front bar runs along the front edge at y −46.5. The rear arms run at x ±44, outboard of the USB-C plug. An 18 × 30 mm grip zone behind the USB-C is empty.
- **Screws:** all four holes take M3×20 SHCS, head on the component face. The stack is board 1.6 + seat and plate 4.8155 + washer 0.5 + nylon locknut 4, which leaves 9.08 mm of thread past the nut. The tip is at z −19.92, as before.
- **Printing:** it prints flat with the carrier top on the bed and the seats up, with no supports and no roofs. P2S, PETG, 3 walls, 15 %: 29 min, 9.5 g, 24 layers. The G-code is in `/mnt/agent/scratch/phasedarray-v9-2026-11-30/carrier-fix/`; `check_overhang_air.py` finds 0 mm over air.
- `check_carrier.py` re-runs the carrier checks against the exported frame (49 checks).

## What changed in v9

- **One printed frame with integral towers.** Each v8 tower (seats, posts, edge stops, rear bar, X-braces, station number, tie slots) is fused onto the frame, and its foot now runs down to the print bed. Nothing in a tower is printed in mid-air: every seat has a continuous column of material down to the bed. The bolt tabs, keys and receivers are gone.
- **Frame redesigned for stiffness per gram** (see *Stiffness and mass*). Members are 8 mm wide and 16 mm deep (v8: 8 mm deep), with their bottoms on the bed. The layout in plan (`frame_paths` in `parameters.json`):
  - a front beam and a left rail at x = −66 mm. There is no rear beam and no right rail:
    - the rear ring corners of the first v9 layout lay outside the feet triangle and only duplicated the diagonals (removed 30 Nov);
    - the right rail ran from the front-right rod up the outside of tower 1 and turned in along the cross-tie to tower 3: a loop around a tower that already sits on the right diagonal (removed 1 Dec; it cost 9.2 g, see *Stiffness and mass*);
  - a centre spine at x = −3 mm from the front beam into the rear rod boss;
  - two zig-zag diagonals from the rear rod (0, 84) to the front rods (±66, −84) that pass *through* the tower feet: right through towers 4, 3 and 1, left through tower 6. The tower feet are part of these members, so the tower loads go straight to the rods;
  - a cross-tie from the left rail through towers 7, 6 and 2 and the spine to tower 3, where it ends on the right diagonal;
  - towers 7 and 8 tied together: the left rail's end turns in through tower 7's H4 post and runs on to tower 8's H3 post (`t7_t8`), and tower 8's H4 post is tied straight to the rear rod boss (`t8_boss`). This replaced the 30 Nov tie from tower 8 to the left diagonal;
  - short stubs from the remaining posts (towers 2 and 5) to the spine.
  - Joints and ends are rounded (no V notches); the rod bosses are Ø16 mm and 16 mm deep.
- **Members are lowered only at the three low boards (stations 2, 3, 7), where they must be:**
  - to 8 mm (the v8 frame top) under their RJ45 bodies, keeping v8's 0.4 mm clearance;
  - below z = −13.5 mm (10.5 mm deep) under their 20 mm straight RJ45 departures (the strict 6 mm cable capsule);
  - to the v8 foot top (12 mm) inside the low towers' footprints. Their M2 pilots end at that level, and the zip ties come up through the tie slots and pass over the foot under the rear bridge, which sits 4 mm above it.
  - The five tall towers (1, 4, 5, 6, 8; `tower_feet_full_depth_stations`) have their foot top at 16 mm, level with the members, so members run through them at full depth. The engraved station number sits on that top, the tie slots run the full 16 mm, and the X-braces still start 1 mm above the foot. Until 1 Dec every tower's foot stayed at 12 mm and cut the members down with it; see *Why the members used to dip at the towers*.
  - The foot's round ends are r 4.25 mm (v8: 4.2) so that the post boxes' corners, 4.24 mm out, lie inside them. Otherwise they leave 0.04 mm slivers on the foot top, which on the tall towers is now the members' top face too.
- **The central flex is gone.** In v8 the two banks met the crossbars only at screws 41 and 55 mm from the centre line, so a load near the middle pulled the inner rail ends away from the crossbars (0.23 mm per 10 N in the beam model) and the two banks could shear past each other along the seam. In v9 there is no seam and no interface: the spine and both diagonals are continuous material from the middle of the frame to the rods.
- **M2 board screws thread into pilots; no nuts.** `m2_pilot_diameter_mm` = 1.9, from the 2026-11-30 PETG coupon (vertical through-holes in Ø6 posts, 8.5 mm tall, printed upright with 5 walls and 40 % infill): 1.9 is a snug fit with no cracking, and 1.8 doesn't take the screw. Do not go below 1.9. **This was measured in PETG; ABS needs its own coupon.**
  - Each pilot is vertical, printed in the same orientation as the coupon, and sits in a solid Ø6 mm column up to 1 mm below the seat. A 45° chamfer then narrows it to v8's Ø4 seat face, so the board contact is unchanged.
  - Thread engagement is 8.4 mm (8.2 mm net of the lead-in). The pilot runs 2 mm past the screw tip.
  - Every pilot bottom is 12 mm or more above the bed, so no first-layer (elephant-foot) layers fall in the threaded length.
  - The pilot opens upward and has no roof. The v8 nut side-passages, whose roofs printed as mid-air overhang walls and blocked the nuts, no longer exist.
  - A 45° lead-in from Ø1.9 to Ø2.4 at the seat keeps any tapping burr below the board.
- **No support material, and no roofs over narrow voids.** The only downward-facing surfaces on the frame are the four v8 tower features that printed well on v8 (the low towers' 16 mm rear bridge and the 2.4 mm edge-stop arms; the tall towers' X-braces are steeper than 45°). The controller-screw reliefs open onto the bed and end in 45° cones. The tie slots, probe bores and rod holes go straight through. See *Printability* for the G-code review.
- **Cables re-routed** (1 Dec, late: again from the real jack mouths and the real port labels; longest 142.0 mm, station 1, see *Handedness fix*). `route_harness.py` was rerun against the new frame (same 20 mm departures, 3.4 mm clearance and 20 mm slack). Before the handedness fix the longest screened route was 141.54 mm (station 1). Station 2's lead now rises straight through the open bay next to tower 1 (100.05 mm, was 125.18). Station 5's lead got shorter (137.66, was 140.70). After the rear corners were removed it was rerun again: station 4's lead dropped to 132.4 mm (was 135.8); the others are unchanged. Rerun on 1 Dec after the tower 7–8 tie and the right-rail removal: no route changed.
- **New controller carrier, feet unchanged.** The carrier is new (1 Dec, late) for the real controller: four seats on H1–H4, see *Handedness fix*. `bench-foot-print-three.stl` is byte-identical to v8's, so the printed feet can be reused. All three rods clamp the frame the same way: a washer and nut under and over a 16 mm boss.
- **Hardware: 58 pieces instead of 167, all from the 2026-11-25 order** (55 until 1 Dec; the real controller takes a fourth M3×20, locknut and washer). Nothing new to buy (see *Hardware*). The M2 nuts are no longer used.
- **Mic geometry tested against v8** (changed 1 Dec, see *Verification*). The verifier opens v8's FCStd and compares every exported board.
  - The acoustic port bore centres, the yaws and all 28 pairwise port distances are identical to v8 and to the assessed layout (largest difference 0.0 mm).
  - Every board vertex and clamp-hole centre is v8's moved by exactly the 0.64 mm seat shift along the board.
  - It also checks the as-built CSV against v8: each port is v8's plus 0.64 mm along its board, and the board outline is identical.
- **Two optional trial pieces.** `station-1-trial-tower-test-only` (tall) and `station-3-trial-tower-test-only` (low) are cuts of the real frame around one tower. Use them to check seats, stops, pilots and bridges with real boards before the long print.

## One piece versus split

v9 is one piece. The frame with its towers measures 148 × 184 × 55.75 mm. On the P2S's 256 mm bed it sits at x 54–202 and y 36–220 mm, which leaves 36 mm or more on every side (the requirement is 8 mm).

| | One piece (chosen) | Split at the centre line (two halves + joint) |
|---|---|---|
| Print time | 5 h 20 min, one job (sliced) | About the same in total, as two jobs plus a joint |
| Failure risk | A late failure costs the whole 125 g job. Mitigated by the optional 1 h 20 min trial plate first | A failure costs half |
| Stiffness | No joints anywhere | The joint is exactly where v8 was weakest (see below); screws clamp plastic, which slips and opens |
| Central flex | Gone: there is no interface to open | Needs extra screws along the seam to fight it, and they bring back the slip plane |
| Warping | PETG on textured PEI at 70 °C. The part is an open grid of 8 mm wide members over a 148 × 184 footprint, with rounded corners and ends and no large flat areas | Shorter parts warp less, but the joint then has to pull them flat |
| Hardware | 58 pieces | More M3 screws, locknuts and washers (still within the packs) |

The split option only reduces the cost of a failed print. It gives up the stiffness and the central-flex fix that were the point of the change, so v9 is one piece. Print the trial plate first if you want to check the tower geometry and pilots before the long job.

## Stiffness and mass, v8 versus v9

**Method.** `stiffness_study.py` (NumPy/SciPy, no FreeCAD; output in `stiffness-study.json`) builds a 3D beam-frame finite-element model of each frame. It uses 12-DOF frame elements of about 6 mm with each member's real width and depth, and caps depths where the keep-outs lower them. It was checked against closed-form cantilever, simply supported and torsion cases to 0.01 %.
- **v8:** two ladder banks (8 × 8 mm rails, 10 × 8 slats, gap fills). The 12 × 5 mm crossbars are stacked on top and tied to the banks **only at the eight M3 screws**, as rigid links, which is generous to v8. The front rods clamp both layers; the rear rod clamps only the crossbar.
- **v9:** the one-piece layout from `parameters.json`, tower feet included. A tower foot bar that lies along a member is the same material and is counted once. Elements inside a tower footprint use the tower print settings (5 walls, 40 %), as the slicer's modifier volumes do.
- **Joints:** points closer than 0.25 mm, or within 0.25 mm of another member, are one joint, and every solve checks its residual (it stops on a relative residual above 1e-6). See *Correction* below for why.
- **Supports and material:** both frames are pinned at the three rods. E is 2050 MPa (Bambu PETG HF bending modulus, X-Y), ν = 0.38.
- **Two section bases.**
  - *Solid* is the full CAD rectangle.
  - *Printed* is how the slicer builds a solid-modelled bar: perimeter walls (3, or 5 in the towers), 1.0/0.6 mm top/bottom skins, and 15 % grid infill counted at a quarter of its volume fraction. That is a closed thin-walled box.
- **Mass** is from the real slices, PETG, same profile and per-part settings:
  - v8 rails + crossbars + 8 towers = 136.7 g (v8 plates 2–5, feet removed);
  - v9 one-piece frame = 125.0 g.
  - Full-solid CAD volumes: v8 186.2 cm³ (236 g), v9 149.1 cm³ (189 g).

**Load cases** (10 N):
- *Board press:* 10 N down, shared by the H1/H3/H4 seats of one station, as from the M2 clamp and handling. Stiffness is 10 N divided by the mean seat deflection.
- *Twist:* +5/−5 N at the two rear-most towers (tower 8 H4 down, tower 4 H3 up). The couple is reacted by the rods, which twists the frame about its long axis.
- *Centre:* 10 N down at the centre seam. On v8 it is shared by the two inner rails at y = 0; on v9 it sits on the spine.

| Printed basis, PETG | v8 | v9 | v9/v8 | v9/v8 per gram |
|---|---|---|---|---|
| Board press, weakest station (8) | 6.8 N/mm | 19.8 N/mm | 2.9× | 3.2× |
| Board press, mean of 8 stations | 12.6 N/mm | 45.7 N/mm | 3.6× | 4.0× |
| Twist (tower 8 vs tower 4) | 0.24 N·m/° | 0.69 N·m/° | 2.8× | 3.1× |
| Centre load | 15.8 N/mm | 71.0 N/mm | 4.5× | 4.9× |
| Inner rail end opening from crossbar, per 10 N at the centre | 0.23 mm | none (one piece) | | |
| Mass, sliced | 136.7 g | 125.0 g | 0.91× | |

On the solid basis the ratios are 3.2× (weakest press), 3.9× (mean press), 3.2× (twist) and 4.7× (centre).

**Correction (1 Dec).** The stiffness figures published with the 30 Nov layout (commit cb07399: weakest tower 21.8 N/mm, mean 67.4, twist 0.67 N·m/°, centre 145.5, "+97 % at the centre" from the tower 8 ties, and up to 9.6× v8 per gram) were **wrong**. That layout's tower 8 tie ended at a coordinate rounded to 0.001 mm, 0.00004 mm off the left diagonal. The model joined the two with a beam 0.00004 mm long, whose bending stiffness made the stiffness matrix singular (condition number 1.6e21; the solution missed the applied load by 2.5 times its size). The model now merges such joints and checks every solve. The first v9 layout (f49093c) had no such element, and its published figures were close (weakest 18.9 N/mm); the small differences below come from counting the tower feet once. The v8 model was well conditioned and is unchanged.

All v9 layouts, corrected, in the same model (printed basis, PETG, twist through towers 8 and 4):

| Board press, N/mm | v8 | v9 first layout, ring with rear corners (f49093c) | v9 rear corners removed, tower 8 tied to the diagonal (cb07399) | **v9 now** |
|---|---|---|---|---|
| Tower 1 | 21.0 | 47.4 | 39.1 | **40.2** |
| Tower 2 | 8.8 | 66.1 | 54.7 | **63.3** |
| Tower 3 | 9.6 | 28.2 | 21.7 | **22.2** |
| Tower 4 | 10.1 | 38.9 | 30.8 | **35.2** |
| Tower 5 | 21.5 | 80.4 | 75.3 | **88.1** |
| Tower 6 | 14.5 | 61.0 | 47.4 | **71.8** |
| Tower 7 | 8.1 | 23.6 | 15.0 | **25.2** |
| Tower 8 | 6.8 | 17.9 | 12.6 | **19.8** |
| Mean | 12.6 | 45.5 | 37.1 | **45.7** |
| Twist, N·m/° | 0.243 | 0.684 | 0.529 | **0.688** |
| Centre, N/mm | 15.8 | 73.0 | 57.8 | **71.0** |
| Beam-model mass, g | 111.3 | 121.0 | 104.2 | **100.9** |
| Sliced PETG, g | 136.7 | 145.6 | 131.2 | **125.0** |

- Removing the rear corners on 30 Nov made every tower weaker (weakest −30 %, twist −23 %, centre −21 %) for 10 % less PETG. The tower 8 tie to the left diagonal helped tower 8 only (7.2 → 12.6 N/mm without and with it); the gains credited to it elsewhere were the artifact.
- The current layout is stiffer than cb07399 at every tower (weakest +57 %, mean +23 %, twist +30 %, centre +23 %) with 5 % less PETG.
- Against the first layout it has the weakest tower +11 %, the same mean and twist, centre −3 %, towers 1, 3 and 4 down 10–21 % and tower 2 down 4 %, with 14 % less PETG.

**What changed on 1 Dec, one step at a time** (same model; sliced plate 2 for each variant, `slice-report.json` `variant_slices_2026_12_01`):
- *Tower 7–8 tie instead of tower 8 to the left diagonal* (on the cb07399 layout): tower 8 12.6 → 17.1 N/mm, tower 7 15.0 → 22.0, tower 6 47.4 → 58.6, twist +16 %, centre +13 %, and 1 g lighter in the model. Joining the left rail's end, tower 7's H4 post and tower 8's H3 post makes the left rail, towers 7 and 8 and the tie to the rear boss one continuous path from the front-left rod to the rear rod. Ending at tower 8's H1 instead, or bending the rail straight into tower 8 and leaving tower 7 on its stub, came within 3 %.
- *Members at full depth through the tall towers' feet:* see the next section. Weakest +22 %, mean +18 %, twist +20 %, centre +13 %, for +3.2 g.
- *Right rail and the cross-tie end around tower 1 removed:* −9.2 g and −17 min of printing (plate 2 sliced with it: 134.2 g, 5 h 37 min). Tower 1 drops from 47.8 to 40.2 N/mm (−16 %), tower 3 −9 %, tower 4 −7 %, the others −1 to −5 %; twist −6 %, centre −3 %. Per gram the frame gets slightly stiffer (weakest +3 %, mean +2 %, centre +4 %). Tower 1 still sits on the right diagonal between tower 3 and the front-right rod and stays twice as stiff as the weakest tower. The cross-tie now ends at tower 3's H4 post on the right diagonal.

### Why the members used to dip at the towers

Until 1 Dec every member was cut down to 12 mm inside every tower's footprint (the 32.5 × 14.5 mm rectangle under its posts), 272 mm of member length in all. The cut was there only to keep v8's tower-foot top at 12 mm, so that the tower features worked exactly as on v8:
- the engraved station number on the foot top;
- the two zip-tie slots through the foot. The tie comes up one slot, crosses the foot top and goes down the other;
- on the low towers, the rear bridge 4 mm above the foot, under which that tie passes, and the M2 pilots, which end at 12 mm.

On the **tall towers** (1, 4, 5, 6, 8) none of this needs the 12 mm level: their seats, pilots and rear bar are 30 mm or more above it, and the X-braces still leave at least 4.9 mm over the tie slots (v8: 5.5 mm). So their feet now rise to 16 mm with the members, the station number is engraved on the new top, and the tie slots run the full depth. On the **low towers** (2, 3, 7) the cut stays. A full-depth member there would close the tie passage under the rear bridge and fill the bottom of the pilots. The other low-board caps (RJ45 bodies, cable departures, 23 mm of member) are physical clearances.

Cole's question was whether all members could sit at the height they had under the tall towers (12 mm) without losing stiffness. They can't. Bending stiffness grows roughly with the square to the cube of the depth, while the mass grows less than linearly (the walls and skins stay the same), so a shallower frame is weaker and also weaker per gram. Same layout, sliced plate 2 for each:

| Same 1 Dec layout | All members 12 mm | Tall-tower caps kept (12 mm feet) | **Chosen: tall feet at 16 mm** |
|---|---|---|---|
| Sliced PETG | 108.8 g, 4 h 48 min | 121.7 g, 5 h 13 min | **125.0 g, 5 h 20 min** |
| Weakest press (tower 8) | 11.7 N/mm (−41 %) | 16.2 (−18 %) | **19.8** |
| Mean press | 26.4 (−42 %) | 38.6 (−15 %) | **45.7** |
| Twist | 0.437 N·m/° (−37 %) | 0.573 (−17 %) | **0.688** |
| Centre | 40.7 N/mm (−43 %) | 63.0 (−11 %) | **71.0** |
| Per sliced gram vs chosen | −27 to −34 % | −9 to −16 % | |

Raising the low towers' feet too would add about 5 g (beam model) for a further +6 % (weakest), +10 % (mean), +10 % (twist) and +15 % (centre), with tower 3 +23 %. That needs a new zip-tie path and deeper pilots on the low towers, so it is not done.

Where v8 was weak:
- its joints (the crossbars pivot about screws 41–55 mm from the centre);
- its shallow 8 mm sections;
- the long paths from the towers through slats to the rails.

v9 gets its stiffness from:
- depth: 16 mm instead of 8, which gives 8× the second moment for 2× the material;
- no joints;
- members that run straight from the towers to the rods;
- triangulating diagonals from the rear rod to the front rods for twist, with towers 7 and 8 tied between the left rail and the rear rod.

The material removed was mostly v8's sixteen full-width slats and gap fills.

**Limits of the model.** It is a beam model: no local flexibility in the tower posts, the members joined at one node per intersection, and composite action of the different depths ignored (conservative for v9). The rods are pinned with free rotation. A press load on v8 does open the joint, so the linear tie at the screws is a fair model; real stiffness also depends on the print. Use the numbers as comparisons between frames, not as absolute predictions.

## Material: PETG (recommended) or ABS

| Bambu datasheet | PETG HF | ABS |
|---|---|---|
| Density | 1.28 g/cm³ (slicer Generic PETG 1.27) | 1.05 g/cm³ (slicer Generic ABS 1.04) |
| Bending modulus, X-Y | 2050 ± 120 MPa | 1880 ± 110 MPa |
| Tensile strength, X-Y | 34 MPa | 33 MPa |
| Heat deflection temperature, 0.45 MPa | 69 °C | 87 °C (84 °C at 1.8 MPa) |
| Vicat | 70 °C | 94 °C |

The values are from Bambu-brand datasheets, used because generic filament values vary by maker; the user's ABS brand is not known.
- **Stiffness per gram:** ABS is about 12 % better (E/ρ). The FE model of the same v9 frame in ABS gives 18.4 N/mm weakest press and 0.64 N·m/° twist (PETG: 19.8 and 0.69). The ABS slice weighs 102.3 g and takes 5 h 2 min (PETG: 125.0 g, 5 h 20 min). So ABS is 7 % less stiff and 18 % lighter, which is +13 % per gram. Geometry has already bought 2–4×.
- **Creep and heat:** ABS holds its shape about 18 °C hotter. At room temperature both creep little at these loads: the M2 preload is small and spread over an 8 mm thread. That changes if the array sits in a hot car or in the sun.
- **Warping:** Bambu's own ABS datasheet says it "warps easily". It asks for glue on the plate and a 45–60 °C chamber. A 184 mm one-piece part with 16 mm deep members is the shape most likely to lift at the corners or split between layers. The P2S enclosure helps, but this is still the main risk. PETG prints this shape reliably on textured PEI.
- **Fits:** every fit figure for this printer is PETG: holes at true size, 0.15 elephant-foot, and the 1.9 mm M2 pilot (snug, no cracking; 1.8 refuses the screw). ABS behaves differently in a thread-forming joint, being stiffer to cut and more prone to cracking. **Before printing the frame in ABS, print an ABS pilot coupon** (1.8/1.9/2.0 in Ø6 posts, upright, 5 walls) **and a shrink check.** For the shrink check, measure the 132 mm rod-hole spacing and set the filament shrink if needed, because mic spacing scales with it. The trial-tower plate then checks seats and stops with a real board. v9 has no keys, so no key coupon is needed.
- **Profiles:** "Generic ABS @BBL P2S" and "Bambu ABS @BBL P2S" both exist in Bambu Studio 02.09.01.70. The ABS slice above used Generic ABS on textured PEI (90 °C bed, 270 °C nozzle).

**Recommendation: PETG.** It is proven on this printer, every fit is qualified in it, it is lower risk for a 5.3 h one-piece print, and it is already loaded. Switch to ABS only if the array must live above about 60 °C, and run the ABS coupons first. The design is the same for either: only `material`, `material_density_g_cm3` and, if a coupon says so, `m2_pilot_diameter_mm` change.

## Printing

Printer: Bambu Lab P2S, 0.4 mm nozzle, 0.20 mm Standard @BBL P2S, Generic PETG @BBL P2S, Textured PEI plate. No supports. The plate files carry geometry and per-part settings only, so select these presets.
- **Frame members, carrier and feet:** 3 walls, 15 % grid.
- **Towers:** 5 walls, 40 %. These are the settings the M2 pilot coupon was qualified with. In the one-piece frame, eight modifier volumes in `bambu-p2s-plate-2-array-frame-one-piece.3mf` apply them to every tower footprint; the toolpaths confirm 5 wall loops across every tower foot, and 3 per side on a frame member outside the towers (left rail).

Times and grams are from real slices (Bambu Studio 02.09.01.70 CLI, via the bambu-printer skill; the config is identical to the v8 slices, 612 keys). G-code: `/mnt/agent/scratch/phasedarray-v9-2026-11-30/`.

| Plate | Parts | Orientation | Time | PETG | Layers |
|---|---|---|---|---|---|
| 1 (optional, first) | trial towers: station 1 (tall) and station 3 (low), each on its frame base | frame bottom on the bed | 1 h 20 min | 16.1 g | 279 |
| 2 | **one-piece frame with towers 1–8** | frame bottom on the bed, towers up | **5 h 20 min** | **125.0 g** | 279 |
| 3 | **new controller carrier** (1 Dec, real board) + 3 feet (feet identical to v8; reuse the printed ones). Carrier alone: 29 min, 9.5 g, 24 layers (`carrier-fix/` G-code) | as exported (carrier top face down) | | | |

For comparison, plate 2 in Generic ABS slices to 5 h 2 min and 102.3 g. The 30 Nov slices are kept in `pre-t7t8-2026-12-01/` and `pre-corner-trim/` in the G-code folder.

### Printability (G-code review)

`check_gcode.py` walks the toolpaths of plate 2 (`output/slices/plate-2-petg-gcode-check.json`). A FreeCAD pass then tested what lies directly under every bridge and overhang extrusion of the first v9 layout's slice (`output/slices/plate-2-petg-bridge-support.json`). `check_overhang_air.py` repeats that test from the G-code alone (`output/slices/plate-2-petg-overhang-air.json`): a bridge or overhang point counts as over air when no wall or skin of the layer below lies within 0.46 mm and no sparse infill within 3.2 mm. On the current slice (1 Dec): 2.3 mm of 9.4 m of bridge over air (two ~1 mm specks at member corners), and 1734.5 mm of overhang wall, all on the tower rear bars and edge-stop arms below. The 30 Nov slices gave 2.3 mm and 1734.5 mm (rear corners removed) and 2.8 mm and 1734.8 mm (first layout).
- **M2 pilots (all 16):** within the Ø6 column, over the whole threaded length, there are no overhang-wall, bridge or sparse-infill paths. The hole recovered from the innermost wall path is 1.905–1.906 mm (nominal 1.9). The same holds on the trial plate (1.903/1.904).
- **"Bridge" extrusions (9.4 m now; 10.5 m and 13.2 m in the 30 Nov slices):** apart from the two specks, every millimetre has solid part material directly below it. These are the first top-skin layers over sparse infill (at 15.2 mm in the 16 mm members and the tall towers' feet, 11.2 in the low towers' feet and the stubs to them, 7.2 and 9.8 under the keep-outs), not spans over air. **No bridge spans an internal cavity.**
- **"Overhang wall" over air (1.7 m),** only on v8 features that printed well on v8:
  - each tower's rear bar between its posts: about 156 mm per tower at the bar's first layer (v8's slice: 154 mm per tower);
  - the 2.4 mm edge-stop arms: about 61 mm per tower. v8 had 134 mm per tower at that height, because the nut-passage roofs, the failure, sat at the same layer. Those roofs are gone.
- **Nothing else** prints over air. The CAD screen agrees: the frame's only downward faces are those two features (print z 16.0/17.8 on the low towers, 48.0/49.8 on the tall ones).
- **Risks to watch:**
  - first-layer adhesion at the rounded front corners and the member ends of a 5.3 h PETG print;
  - stringing between the towers (trim it, as on v8);
  - the eight rear-bar first layers, the same as v8.
  - No brim was added by auto-brim.

## Hardware

Everything comes from the McMaster order of 2026-11-25: one pack of 100 of each fastener and one 300 mm rod. **No new parts.**

| Item | McMaster | v9 uses | v8 used | Ordered |
|---|---|---|---|---|
| M2×10 SHCS, 18-8 | 91292A833 | 16 (board clamps, into the pilots) | 16 | 100 |
| M2 hex nut | 91828A111 | **0** (not used) | 16 | 100 |
| M3×20 SHCS, 18-8 | 91292A123 | 4 (controller H1–H4; 3 until 1 Dec) | 27 | 100 |
| M3 nylon locknut | 93625A100 | 4 (controller) | 27 | 100 |
| M3 washer, DIN 125 | 93475A210 | 16 (4 controller + 4 per rod) | 63 | 100 |
| M3 hex nut | 91828A211 | 15 (5 per rod) | 15 | 100 |
| M3 rod, 300 mm, 316 | 94185A578 | 3 × 90 mm from one rod (27 mm left over) | 3 × 90 | 1 rod |

That is 58 rigid pieces (v8: 167; v9 until 1 Dec: 55), plus the existing zip ties and eight 150 mm Ethernet leads. `audit_bom.py` counts every fastener in the assembled FCStd and checks it against `hardware-shopping-list.csv` and the ordered pack sizes.

## Assembly

The step-by-step exploded view is in Thin ("Phased array chassis v9: exploded assembly").
1. **Frame.** Nothing to bolt. Trim stringing and check the 16 pilots are open. Optional: pre-tap each pilot by driving an M2×10 fully in and back out. When refitting, turn the screw backwards until it drops into the thread.
2. **Boards.** Place each board on its three seats, acoustic port up: they sit under its H2 slot, H3 and H4. Bias its rear edge (opposite the RJ45 mouth) against both rear stops, then the edge beside H2 and H4 against the side stop. Keep the bias and drive the two M2×10 through H3 and H4 into the pilots, alternately. There are no washers and no nuts. Stop when the heads seat: the thread is in PETG and strips if forced. H1 is unused.
3. **Stand.**
   - Cut three 90 mm rods (85–95 mm works).
   - Put a nut in each foot pocket and thread a rod into each foot.
   - Clamp the **new** controller carrier between nut + washer pairs, at the same heights as before.
   - Fit the controller, components down and antenna edge at the rear, with 4 × M3×20 through H1–H4. The heads go on the board, with a washer and locknut on the carrier. Only the four Ø6 seats touch the board. The tips clear the frame; where a member passes over one, it rises into a Ø5 mm relief pocket.
4. **Frame onto the stand.** All three rods pass through 16 mm bosses in the frame. Clamp each boss with a washer and M3 nut below and above, and tighten gently.
5. **Cables.** Plug station 1→2B, 2→2A, 3→1B, 4→1A, 5→4B, 6→4A, 7→3B, 8→3A (real labels: 1A–2B on the controller's right edge, 3A–4B on its left). Route along the cable plan; the longest screened route is 142.0 mm. Use zip ties only for gentle retention, through the two slots in each tower foot. Support each RJ45 jack when plugging. Never connect mic ports to Ethernet or PoE.

Check for rocking after the cables are in, record module serials and ports in `calibration-registration-template.csv`, and calibrate acoustically. Recalibrate after disassembly or impact.

## Verification and rebuilding

Run each step as a separate process, in this order. A single FreeCAD session can keep stale documents.

```
export ARRAY_LAYOUT=long-05 FREECAD_PYTHON_LIB=/usr/lib/freecad-python3/lib
for s in build_fixture make_guides verify_fixture audit_bom stiffness_study make_previews make_bambu_project package_fixture; do ./run-freecad.sh $s.py || break; done
```

- `route_harness.py` writes `inputs/connector-endpoints.json` (cable ends of the real boards, from `station_controller_ports`) and regenerates `inputs/underboard-cables.json`. Rerun it, then the steps above, whenever the frame, the boards or the plug plan change. The builder stops if either file is stale.
- `check_carrier.py [OUTDIR]` builds the carrier alone and checks it against the real controller and the exported frame. `check_as_built.py` checks Cole's printed da116f5 frame (read from git) against the real boards and writes `output/as-built-check.json`.
- `check_gcode.py PLATE.gcode.3mf STL_STEM CENTRE_X CENTRE_Y OUT.json` reviews a slice; `python3 -I check_overhang_air.py PLATE.gcode.3mf OUT.json` finds bridge and overhang extrusion over air.

Results at this revision:
- **Builder:** 190 checks pass (123 before the handedness fix). The 67 new ones are:
  - real port and seat-shift algebra, the plug plan, and current cable-end files;
  - four controller screws on the real holes;
  - carrier contact only on the hole pads, the plate gap, through-hole fields, USB-C and RJ45 plug envelopes;
  - every station's real jack body and 12 × 8 × 25 mm plug body clear of the frame;
  - every real port on its assessed position;
  - the as-built offsets;
  - all three seats touching the real component face.

  Together with the older ones they cover:
  - solid, manifold print parts that fit the bed;
  - clearance from electronics, the antenna, the acoustic columns and the cables;
  - only the three seat contacts per board;
  - the M2 pilot not below 1.9 mm, and pilots at least 5 mm above the bed;
  - the station-number orientation;
  - short stubs.
- **Independent verifier (`verify_fixture.py`):** 1240 checks pass (992 before the handedness fix). It restates the real-board algebra independently:
  - D2 seat frame (30 − kx, ky);
  - E7 (45 − kx, 47 − ky);
  - the controller port sides;
  - the four controller holes;
  - carrier contact only on the hole pads;
  - each seat clear of every real component courtyard (192 checks);
  - courtyards, jack keep-outs, probe pads and the module cable mouths, all mirrored.

  It re-reads the STL, STEP and FCStd and adds:
  - per pilot: 8.18 mm thread engagement, a solid Ø6 column from the tip to 1 mm below the seat, the pilot open 1.5 mm or more below the tip, and solid material from the pilot down to the bed;
  - a continuous seat column to the bed under every seat;
  - 255 member-core samples along every frame path (215 at the full 16 mm), with each tower's foot level (16 mm for the tall towers, 12 mm for the low ones) checked under its station number;
  - the rod bosses;
  - the fastener envelopes;
  - the cables (all at most 145 mm);
  - the probe access;
  - **the v9-versus-v8 microphone test, changed 1 Dec.** v8 and v9 to da116f5 modelled each board mirrored, with the mirrored port (seat 14.68, 23) on the assessed position. This build models the real board and puts its real port (seat 15.32, 23) there. So the test now checks:
    - the 8 acoustic ports, 8 yaws and 28 pairwise distances are identical to v8 and to the assessed layout (largest difference 0.0 mm);
    - every board outline vertex and both clamp holes equal v8's plus exactly the seat shift, 0.64 mm along the board's −x. The outline is symmetric, so the mirrored board maps onto itself; the clamp holes swap identity (H3↔H4);
    - **as built**, each port in `as-built-microphone-coordinates.csv` equals v8's plus 0.64 mm along the board's +x (the same z), and the as-built board outline equals v8's exactly (same seats). The largest as-built change of a pairwise distance is 1.16 mm.
  - **the channel mapping, deliberately changed.** Until 1 Dec the verifier required each station's controller port to equal the label in the evaluated coordinate CSV (`analysis/noisy-surface-long-refine/results/long-05-coordinates.csv`, still hash-checked). Those labels came from the mirrored controller. The check now requires:
    - each station to use the same physical jack the evaluation routed to, i.e. the evaluated label relabelled 1A↔3A, 1B↔3B, 2A↔4A, 2B↔4B;
    - each mirrored-CAD mouth and its real counterpart to be within 0.12 mm.

    The evaluated coordinates and yaws are still required exactly.
- **Checks removed from v8 because they no longer apply** (listed in `independent-readback-checks.json`, `removed_v8_checks`):
  - the tower and crossbar key/receiver checks;
  - the tower and crossbar M3 screw, washer and locknut envelopes and locking engagement;
  - M2 nut protrusion and side-passage insertion;
  - tower-pair separation;
  - "tower starts on frame" and "seat wall bears on bank" (replaced by the seat-column-to-bed check);
  - the v8 slat checks: brace joined to rail, beam core, support between brace ends (replaced by the member-core samples);
  - the 16-STL count.
- **`audit_bom.py`:** 58 pieces, within the ordered packs.
- **Stiffness after the handedness fix** (`stiffness_study.py`, PETG printed basis). The towers moved 0.64 mm, and the station 2 cable notch on the right diagonal moved toward tower 1. Tower 1 is 38.1 N/mm (was 40.2, −5 %) and the centre 69.6 N/mm (was 71.0, −2 %). Every other tower, the weakest (19.9, was 19.8), the mean (45.4, was 45.7) and twist (0.690, was 0.688) are within 1 %.
- **Slice of the future-print frame** (plate 2, P2S, PETG, same settings): 5 h 20 min, 124.8 g, 279 layers (da116f5: 125.0 g). The config is identical to the da116f5 slice (612 keys). `check_overhang_air.py`: 0.5 mm of 9.4 m of bridge over air and 1734.8 mm of overhang wall, on the same features as before (da116f5: 2.3 and 1734.5). G-code: `/mnt/agent/scratch/phasedarray-v9-2026-11-30/future-print-2026-12-01/` (not for the current build; Cole's frame is printed).

Requires FreeCAD 1.0+ Python modules (`FreeCAD`, `Part`, `Mesh`), NumPy, SciPy (stiffness study) and Pillow. `run-freecad.sh` accepts `FREECAD_PYTHON_LIB`, `FREECAD_SHARED_LIBS` and `FREECAD_PYTHON_BIN`. The acoustic geometry optimisation is not rerun.
