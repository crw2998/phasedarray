# Printable long-05 fixture, revision 9

V9 prints the frame and all eight mic towers as **one part**. There are no tower screws, crossbar screws, printed keys or M2 nuts any more. The two board-clamp screws of each mic board thread straight into vertical Ø1.9 mm pilots in the tower seats. The frame itself was redesigned for stiffness per gram: deep members on direct load paths to the three stand rods, with no joint left at the centre line. Microphone positions, board poses and yaws are exactly v8's, and the verifier checks this against v8's own exported geometry.

This is a prototype print package. **It has not been printed.** Slicing, the G-code review and all CAD checks are done (numbers below); the printed fit, real stiffness and acoustic response still need a physical check. Previous revisions are preserved; v8 is untouched.

Use `optimized-fixture-v9-long-05-print-package.zip`, or the Bambu Studio plate files in `variants/long-05/output/bambu-studio/`. Print STLs at 100 % scale in millimetres. Do not print the assembled STEP or FCStd.

## What changed in v9

- **One printed frame with integral towers.** Each v8 tower (seats, posts, edge stops, rear bar, X-braces, station number, tie slots) is fused onto the frame, and its foot now runs down to the print bed. Nothing in a tower is printed in mid-air: every seat has a continuous column of material down to the bed. The bolt tabs, keys and receivers are gone.
- **Frame redesigned for stiffness per gram** (see *Stiffness and mass*). Members are 8 mm wide and 16 mm deep (v8: 8 mm deep), with their bottoms on the bed. The layout in plan (`frame_paths` in `parameters.json`):
  - a front beam and left and right rails at x = ±66 mm. There is no rear beam: the rails stop at their last attachment (the left rail at tower 7, the right at the cross-tie by tower 3). The rear ring corners in the first v9 layout lay outside the feet triangle and only duplicated the diagonals; removing them took 14 g off the slice and made the frame stiffer per gram (see *Stiffness and mass*);
  - a centre spine at x = −3 mm from the front beam into the rear rod boss;
  - two zig-zag diagonals from the rear rod (0, 84) to the front rods (±66, −84) that pass *through* the tower feet: right through towers 4, 3 and 1, left through tower 6. The tower feet are part of these members, so the tower loads go straight to the rods;
  - a cross-tie through towers 7, 6 and 2, the spine and tower 3, rail to rail;
  - tower 8, which would otherwise hang off the rail end, is tied in two ways: from its posts to the left diagonal (32 mm) and from its H4 post straight to the rear rod boss;
  - short stubs from the remaining posts (towers 2, 5, 7) to the nearest member.
  - Joints and ends are rounded (no V notches); the rod bosses are Ø16 mm and 16 mm deep.
- **Members are lowered only where they must be:**
  - to 8 mm (the v8 frame top) under the RJ45 bodies of the three low boards (stations 2, 3, 7), keeping v8's 0.4 mm clearance;
  - below z = −13.5 mm under the low boards' 20 mm straight RJ45 departures (the strict 6 mm cable capsule);
  - to the v8 foot top (12 mm) inside each tower's footprint, so the station number, tie slots and rear bridge work exactly as in v8.
- **The central flex is gone.** In v8 the two banks met the crossbars only at screws 41 and 55 mm from the centre line, so a load near the middle pulled the inner rail ends away from the crossbars (0.23 mm per 10 N in the beam model) and the two banks could shear past each other along the seam. In v9 there is no seam and no interface: the spine and both diagonals are continuous material from the middle of the frame to the rods.
- **M2 board screws thread into pilots; no nuts.** `m2_pilot_diameter_mm` = 1.9, from the 2026-11-30 PETG coupon (vertical through-holes in Ø6 posts, 8.5 mm tall, printed upright with 5 walls and 40 % infill): 1.9 is a snug fit with no cracking, and 1.8 doesn't take the screw. Do not go below 1.9. **This was measured in PETG; ABS needs its own coupon.**
  - Each pilot is vertical, printed in the same orientation as the coupon, and sits in a solid Ø6 mm column up to 1 mm below the seat. A 45° chamfer then narrows it to v8's Ø4 seat face, so the board contact is unchanged.
  - Thread engagement is 8.4 mm (8.2 mm net of the lead-in). The pilot runs 2 mm past the screw tip.
  - Every pilot bottom is 12 mm or more above the bed, so no first-layer (elephant-foot) layers fall in the threaded length.
  - The pilot opens upward and has no roof. The v8 nut side-passages, whose roofs printed as mid-air overhang walls and blocked the nuts, no longer exist.
  - A 45° lead-in from Ø1.9 to Ø2.4 at the seat keeps any tapping burr below the board.
- **No support material, and no roofs over narrow voids.** The only downward-facing surfaces on the frame are the four v8 tower features that printed well on v8 (the low towers' 16 mm rear bridge and the 2.4 mm edge-stop arms; the tall towers' X-braces are steeper than 45°). The controller-screw reliefs open onto the bed and end in 45° cones. The tie slots, probe bores and rod holes go straight through. See *Printability* for the G-code review.
- **Cables re-routed.** `route_harness.py` was rerun against the new frame (same 20 mm departures, 3.4 mm clearance and 20 mm slack). The longest screened route is still 141.54 mm (station 1). Station 2's lead now rises straight through the open bay next to tower 1 (100.05 mm, was 125.18). Station 5's lead got shorter (137.66, was 140.70). After the rear corners were removed it was rerun again: station 4's lead dropped to 132.4 mm (was 135.8); the others are unchanged.
- **Carrier and feet unchanged.** `controller-carrier.stl` and `bench-foot-print-three.stl` are byte-identical to v8's, so the printed v8 carrier and feet can be reused. All three rods now clamp the frame the same way: a washer and nut under and over a 16 mm boss.
- **Hardware: 55 pieces instead of 167, all from the 2026-11-25 order.** Nothing new to buy (see *Hardware*). The M2 nuts are no longer used.
- **Mic geometry unchanged, and tested.** The verifier opens v8's FCStd and compares every exported board: the acoustic port bore centre, the H3/H4 clamp-hole centres, every board vertex, the yaw, and all 28 pairwise port distances. The largest difference is 0.0 mm. It also keeps v8's checks: exact assessed nominal coordinates, the exported bore centre, and "microphone geometry unchanged from assessed layout".
- **Two optional trial pieces.** `station-1-trial-tower-test-only` (tall) and `station-3-trial-tower-test-only` (low) are cuts of the real frame around one tower. Use them to check seats, stops, pilots and bridges with real boards before the long print.

## One piece versus split

v9 is one piece. The frame with its towers measures 148 × 184 × 55.75 mm. On the P2S's 256 mm bed it sits at x 54–202 and y 36–220 mm, which leaves 36 mm or more on every side (the requirement is 8 mm).

| | One piece (chosen) | Split at the centre line (two halves + joint) |
|---|---|---|
| Print time | 5 h 30 min, one job (sliced) | About the same in total, as two jobs plus a joint |
| Failure risk | A late failure costs the whole 131 g job. Mitigated by the optional 1 h 24 min trial plate first | A failure costs half |
| Stiffness | No joints anywhere | The joint is exactly where v8 was weakest (see below); screws clamp plastic, which slips and opens |
| Central flex | Gone: there is no interface to open | Needs extra screws along the seam to fight it, and they bring back the slip plane |
| Warping | PETG on textured PEI at 70 °C. The part is an open grid of 8 mm wide members over a 148 × 184 footprint, with rounded corners and ends and no large flat areas | Shorter parts warp less, but the joint then has to pull them flat |
| Hardware | 55 pieces | More M3 screws, locknuts and washers (still within the packs) |

The split option only reduces the cost of a failed print. It gives up the stiffness and the central-flex fix that were the point of the change, so v9 is one piece. Print the trial plate first if you want to check the tower geometry and pilots before the long job.

## Stiffness and mass, v8 versus v9

**Method.** `stiffness_study.py` (NumPy/SciPy, no FreeCAD; output in `stiffness-study.json`) builds a 3D beam-frame finite-element model of each frame. It uses 12-DOF frame elements of about 6 mm with each member's real width and depth, and caps depths where the keep-outs lower them. It was checked against closed-form cantilever, simply supported and torsion cases to 0.01 %.
- **v8:** two ladder banks (8 × 8 mm rails, 10 × 8 slats, gap fills). The 12 × 5 mm crossbars are stacked on top and tied to the banks **only at the eight M3 screws**, as rigid links, which is generous to v8. The front rods clamp both layers; the rear rod clamps only the crossbar.
- **v9:** the one-piece layout from `parameters.json`, tower feet included.
- **Supports and material:** both frames are pinned at the three rods. E is 2050 MPa (Bambu PETG HF bending modulus, X-Y), ν = 0.38.
- **Two section bases.**
  - *Solid* is the full CAD rectangle.
  - *Printed* is how the slicer builds a solid-modelled bar: perimeter walls (3, or 5 in the towers), 1.0/0.6 mm top/bottom skins, and 15 % grid infill counted at a quarter of its volume fraction. That is a closed thin-walled box.
- **Mass** is from the real slices, PETG, same profile and per-part settings:
  - v8 rails + crossbars + 8 towers = 136.7 g (v8 plates 2–5, feet removed);
  - v9 one-piece frame = 131.2 g.
  - Full-solid CAD volumes: v8 186.2 cm³ (236 g), v9 159.4 cm³ (202 g).

**Load cases** (10 N):
- *Board press:* 10 N down, shared by the H1/H3/H4 seats of one station, as from the M2 clamp and handling. Stiffness is 10 N divided by the mean seat deflection.
- *Twist:* +5/−5 N at the two rear-most towers (tower 8 H4 down, tower 4 H3 up). The couple is reacted by the rods, which twists the frame about its long axis. (The first v9 layout loaded the rear ring corners here; with the corners gone, both frames are now loaded at the towers.)
- *Centre:* 10 N down at the centre seam. On v8 it is shared by the two inner rails at y = 0; on v9 it sits on the spine.

| Printed basis, PETG | v8 | v9 | v9/v8 | v9/v8 per gram |
|---|---|---|---|---|
| Board press, weakest station (8) | 6.8 N/mm | 21.8 N/mm | 3.2× | 3.4× |
| Board press, mean of 8 stations | 12.6 N/mm | 67.4 N/mm | 5.4× | 5.6× |
| Twist (tower 8 vs tower 4) | 0.24 N·m/° | 0.67 N·m/° | 2.8× | 2.9× |
| Centre load | 15.8 N/mm | 145.5 N/mm | 9.2× | 9.6× |
| Inner rail end opening from crossbar, per 10 N at the centre | 0.23 mm | none (one piece) | | |
| Mass, sliced | 136.7 g | 131.2 g | 0.96× | |

On the solid basis the ratios are 3.7× (weakest press), 6.0× (mean press), 3.2× (twist) and 10.2× (centre).

**Rear corners removed (2026-11-30, late).** The first v9 layout closed the frame with a rear beam and rear rail ends. Those corners lay outside the triangle of the three feet and duplicated the diagonals. Run through this model: removing them alone made tower 8 three times floppier (18.9 → 6.3 N/mm), because it then hung on the rail end. Tying tower 8 to the left diagonal and to the rear rod boss instead gave, against the cornered layout, 13 % less frame mass, the weakest tower +15 % (18.9 → 21.8 N/mm), mean press +42 %, centre +97 %, and twist −10 %. Towers 3 and 4 lost about 20 % each (now 24 and 35 N/mm) but stay above the weakest tower.

Where v8 was weak:
- its joints (the crossbars pivot about screws 41–55 mm from the centre);
- its shallow 8 mm sections;
- the long paths from the towers through slats to the rails.

v9 gets its stiffness from:
- depth: 16 mm instead of 8, which gives 8× the second moment for 2× the material;
- no joints;
- members that run straight from the towers to the rods;
- triangulating diagonals from the rear rod to the front rods for twist, with tower 8 tied into them.

The material removed was mostly v8's sixteen full-width slats and gap fills.

**Limits of the model.** It is a beam model: no local flexibility in the tower posts, the members joined at one node per intersection, and composite action of the different depths ignored (conservative for v9). A press load on v8 does open the joint, so the linear tie at the screws is a fair model; real stiffness also depends on the print. Use the numbers as a v8/v9 comparison, not as absolute predictions.

## Material: PETG (recommended) or ABS

| Bambu datasheet | PETG HF | ABS |
|---|---|---|
| Density | 1.28 g/cm³ (slicer Generic PETG 1.27) | 1.05 g/cm³ (slicer Generic ABS 1.04) |
| Bending modulus, X-Y | 2050 ± 120 MPa | 1880 ± 110 MPa |
| Tensile strength, X-Y | 34 MPa | 33 MPa |
| Heat deflection temperature, 0.45 MPa | 69 °C | 87 °C (84 °C at 1.8 MPa) |
| Vicat | 70 °C | 94 °C |

The values are from Bambu-brand datasheets, used because generic filament values vary by maker; the user's ABS brand is not known.
- **Stiffness per gram:** ABS is about 12 % better (E/ρ). The FE model of the same v9 frame in ABS gives 20.2 N/mm weakest press and 0.62 N·m/° twist. The ABS slice weighs 107.5 g and takes 5 h 11 min (PETG: 131.2 g, 5 h 30 min). So ABS is 7 % less stiff and 18 % lighter, which is +13 % per gram. Geometry has already bought 2–4×.
- **Creep and heat:** ABS holds its shape about 18 °C hotter. At room temperature both creep little at these loads: the M2 preload is small and spread over an 8 mm thread. That changes if the array sits in a hot car or in the sun.
- **Warping:** Bambu's own ABS datasheet says it "warps easily". It asks for glue on the plate and a 45–60 °C chamber. A 184 mm one-piece part with 16 mm deep members is the shape most likely to lift at the corners or split between layers. The P2S enclosure helps, but this is still the main risk. PETG prints this shape reliably on textured PEI.
- **Fits:** every fit figure for this printer is PETG: holes at true size, 0.15 elephant-foot, and the 1.9 mm M2 pilot (snug, no cracking; 1.8 refuses the screw). ABS behaves differently in a thread-forming joint, being stiffer to cut and more prone to cracking. **Before printing the frame in ABS, print an ABS pilot coupon** (1.8/1.9/2.0 in Ø6 posts, upright, 5 walls) **and a shrink check.** For the shrink check, measure the 132 mm rod-hole spacing and set the filament shrink if needed, because mic spacing scales with it. The trial-tower plate then checks seats and stops with a real board. v9 has no keys, so no key coupon is needed.
- **Profiles:** "Generic ABS @BBL P2S" and "Bambu ABS @BBL P2S" both exist in Bambu Studio 02.09.01.70. The ABS slice above used Generic ABS on textured PEI (90 °C bed, 270 °C nozzle).

**Recommendation: PETG.** It is proven on this printer, every fit is qualified in it, it is lower risk for a 6 h one-piece print, and it is already loaded. Switch to ABS only if the array must live above about 60 °C, and run the ABS coupons first. The design is the same for either: only `material`, `material_density_g_cm3` and, if a coupon says so, `m2_pilot_diameter_mm` change.

## Printing

Printer: Bambu Lab P2S, 0.4 mm nozzle, 0.20 mm Standard @BBL P2S, Generic PETG @BBL P2S, Textured PEI plate. No supports. The plate files carry geometry and per-part settings only, so select these presets.
- **Frame members, carrier and feet:** 3 walls, 15 % grid.
- **Towers:** 5 walls, 40 %. These are the settings the M2 pilot coupon was qualified with. In the one-piece frame, eight modifier volumes in `bambu-p2s-plate-2-array-frame-one-piece.3mf` apply them to every tower footprint; the toolpaths confirm 5 wall loops across every tower foot, and 3 per side on a frame member outside the towers (left rail).

Times and grams are from real slices (Bambu Studio 02.09.01.70 CLI, via the bambu-printer skill; the config is identical to the v8 slices, 612 keys). G-code: `/mnt/agent/scratch/phasedarray-v9-2026-11-30/`.

| Plate | Parts | Orientation | Time | PETG | Layers |
|---|---|---|---|---|---|
| 1 (optional, first) | trial towers: station 1 (tall) and station 3 (low), each on its frame base | frame bottom on the bed | 1 h 24 min | 17.7 g | 279 |
| 2 | **one-piece frame with towers 1–8** | frame bottom on the bed, towers up | **5 h 30 min** | **131.2 g** | 279 |
| 3 (only if needed) | controller carrier + 3 feet: identical to v8, so reuse the printed ones | as exported | 55 min | 19.8 g | 100 |

For comparison, plate 2 in Generic ABS slices to 5 h 11 min and 107.5 g.

### Printability (G-code review)

`check_gcode.py` walks the toolpaths of plate 2 (`output/slices/plate-2-petg-gcode-check.json`). A FreeCAD pass then tests what lies directly under every bridge and overhang extrusion (`output/slices/plate-2-petg-bridge-support.json`). `check_overhang_air.py` repeats that test from the G-code alone (`output/slices/plate-2-petg-overhang-air.json`): a bridge or overhang point counts as over air when no wall or skin of the layer below lies within 0.46 mm and no sparse infill within 3.2 mm. On the current slice: 2.3 mm of 10.5 m of bridge over air (two ~1 mm specks at member corners), and 1734.5 mm of overhang wall, all on the tower rear bars and edge-stop arms below. The previous slice gave 2.8 mm and 1734.8 mm.
- **M2 pilots (all 16):** within the Ø6 column, over the whole threaded length, there are no overhang-wall, bridge or sparse-infill paths. The hole recovered from the innermost wall path is 1.903–1.904 mm (nominal 1.9). The same holds on the trial plate (1.903/1.904).
- **"Bridge" extrusions (10.5 m since the rear corners were removed; 13.2 m before):** every millimetre has solid part material directly below it. These are the first top-skin layers over sparse infill (at 15.2 mm in the 16 mm members, 11.2 in feet and stubs, 7.2 and 9.8 under the keep-outs), not spans over air. **No bridge spans an internal cavity.**
- **"Overhang wall" over air (1.7 m),** only on v8 features that printed well on v8:
  - each tower's rear bar between its posts: about 156 mm per tower at the bar's first layer (v8's slice: 154 mm per tower);
  - the 2.4 mm edge-stop arms: about 61 mm per tower. v8 had 134 mm per tower at that height, because the nut-passage roofs, the failure, sat at the same layer. Those roofs are gone.
- **Nothing else** prints over air. The CAD screen agrees: the frame's only downward faces are those two features (print z 16.0/17.8 on the low towers, 48.0/49.8 on the tall ones).
- **Risks to watch:**
  - first-layer adhesion at the rounded front corners and the member ends of a 5.5 h PETG print;
  - stringing between the towers (trim it, as on v8);
  - the eight low-tower rear-bar first layers, the same as v8.
  - No brim was added by auto-brim.

## Hardware

Everything comes from the McMaster order of 2026-11-25: one pack of 100 of each fastener and one 300 mm rod. **No new parts.**

| Item | McMaster | v9 uses | v8 used | Ordered |
|---|---|---|---|---|
| M2×10 SHCS, 18-8 | 91292A833 | 16 (board clamps, into the pilots) | 16 | 100 |
| M2 hex nut | 91828A111 | **0** (not used) | 16 | 100 |
| M3×20 SHCS, 18-8 | 91292A123 | 3 (controller) | 27 | 100 |
| M3 nylon locknut | 93625A100 | 3 (controller) | 27 | 100 |
| M3 washer, DIN 125 | 93475A210 | 15 (3 controller + 4 per rod) | 63 | 100 |
| M3 hex nut | 91828A211 | 15 (5 per rod) | 15 | 100 |
| M3 rod, 300 mm, 316 | 94185A578 | 3 × 90 mm from one rod (27 mm left over) | 3 × 90 | 1 rod |

That is 55 rigid pieces (v8: 167), plus the existing zip ties and eight 150 mm Ethernet leads. `audit_bom.py` counts every fastener in the assembled FCStd and checks it against `hardware-shopping-list.csv` and the ordered pack sizes.

## Assembly

The step-by-step exploded view is in Thin ("Phased array chassis v9: exploded assembly").
1. **Frame.** Nothing to bolt. Trim stringing and check the 16 pilots are open. Optional: pre-tap each pilot by driving an M2×10 fully in and back out. When refitting, turn the screw backwards until it drops into the thread.
2. **Boards.** Place each board on its H1/H3/H4 seats, acoustic port up. Bias its rear edge (opposite the RJ45 mouth) against both rear stops, then its left edge beside H1/H3 against the side stop. Keep the bias and drive the two M2×10 into the pilots alternately. There are no washers and no nuts. Stop when the heads seat: the thread is in PETG and strips if forced. H2 is unused.
3. **Stand.**
   - Cut three 90 mm rods (85–95 mm works).
   - Put a nut in each foot pocket and thread a rod into each foot.
   - Clamp the controller carrier between nut + washer pairs, unchanged from v8.
   - Fit the controller with 3 × M3×20, heads on the board, with a washer and locknut on the carrier. The tips clear the frame; where a member passes over one, it rises into a Ø5 mm relief pocket.
4. **Frame onto the stand.** All three rods pass through 16 mm bosses in the frame. Clamp each boss with a washer and M3 nut below and above, and tighten gently.
5. **Cables.** Route along the cable plan; the longest screened route is 141.5 mm. Use zip ties only for gentle retention, through the two slots in each tower foot. Support each RJ45 jack when plugging. Never connect mic ports to Ethernet or PoE.

Check for rocking after the cables are in, record module serials and ports in `calibration-registration-template.csv`, and calibrate acoustically. Recalibrate after disassembly or impact.

## Verification and rebuilding

Run each step as a separate process, in this order. A single FreeCAD session can keep stale documents.

```
export ARRAY_LAYOUT=long-05 FREECAD_PYTHON_LIB=/usr/lib/freecad-python3/lib
for s in build_fixture make_guides verify_fixture audit_bom stiffness_study make_previews make_bambu_project package_fixture; do ./run-freecad.sh $s.py || break; done
```

- `route_harness.py` regenerates `inputs/underboard-cables.json`. Rerun it, then the steps above, whenever the frame changes.
- `check_gcode.py PLATE.gcode.3mf STL_STEM CENTRE_X CENTRE_Y OUT.json` reviews a slice.

Results at this revision:
- **Builder:** 124 checks pass. These cover:
  - solid, manifold print parts that fit the bed;
  - clearance from electronics, the antenna, the acoustic columns and the cables;
  - only the three seat contacts per board;
  - the M2 pilot not below 1.9 mm, and pilots at least 5 mm above the bed;
  - the station-number orientation;
  - short stubs.
- **Independent verifier (`verify_fixture.py`):** 1021 checks pass. It re-reads the STL, STEP and FCStd and adds:
  - per pilot: 8.18 mm thread engagement, a solid Ø6 column from the tip to 1 mm below the seat, the pilot open 1.5 mm or more below the tip, and solid material from the pilot down to the bed;
  - a continuous seat column to the bed under every seat;
  - 333 member-core samples along every frame path (246 at the full 16 mm);
  - the rod bosses;
  - the fastener envelopes;
  - the cables (all at most 145 mm);
  - the probe access;
  - **the v9-versus-v8 microphone test** (8 ports, 16 clamp holes, every board vertex, 8 yaws and 28 pairwise distances, all identical to 1e-6 mm; the largest difference found is 0.0 mm).
- **Checks removed from v8 because they no longer apply** (listed in `independent-readback-checks.json`, `removed_v8_checks`):
  - the tower and crossbar key/receiver checks;
  - the tower and crossbar M3 screw, washer and locknut envelopes and locking engagement;
  - M2 nut protrusion and side-passage insertion;
  - tower-pair separation;
  - "tower starts on frame" and "seat wall bears on bank" (replaced by the seat-column-to-bed check);
  - the v8 slat checks: brace joined to rail, beam core, support between brace ends (replaced by the member-core samples);
  - the 16-STL count.
- **`audit_bom.py`:** 55 pieces, within the ordered packs.

Requires FreeCAD 1.0+ Python modules (`FreeCAD`, `Part`, `Mesh`), NumPy, SciPy (stiffness study) and Pillow. `run-freecad.sh` accepts `FREECAD_PYTHON_LIB`, `FREECAD_SHARED_LIBS` and `FREECAD_PYTHON_BIN`. The acoustic geometry optimisation is not rerun.
