# D1 microphone production files: review of 2026-10-09

**Recommendation: do not confirm these production files.**

1. **Blocking, and in our own release, not a JLC change.** In the released D1 top copper the `Net-(J1-LR)` track overlaps the MK1 ground ring, so the microphone's LR select line is shorted to GND. JLC's files reproduce it faithfully. The controller ties LR to +1V8_MIC on its four "B" ports, so a D1 module plugged into one of them shorts the microphone supply rail. The fix needs new Gerbers.
2. **Three JLC CAM changes that need correcting**, to settle when the corrected files go in: V-cut on both long edges of every board, enlarged solder-mask openings on the four MK1 signal lands, and a 0.063 mm mask sliver left around the acoustic port.
3. **Placement and MEMS process acceptance could not be reviewed.** The supplied ZIP holds fabrication data only.

Everything else checked matches the release apart from routine CAM compensation: outline, scale, handedness, every hole and the locator slot, the acoustic opening, the bearing regions, paste, silkscreen and panel fiducials.

No confirmation, payment, cancellation, order change or supplier message was made. JLCONE was not opened; the files were supplied locally.

## What was reviewed

| Item | Detail |
|---|---|
| Supplier package | `supplier-final/jlc-production-files-Y3-6756809A.zip`, received as `mic-module-E4-D1-gerbers_Y3 (1).zip`, 1,420,469 bytes, SHA-256 `ac8a87dfd9b724eb0d0643f5233157ec3ae7c48d64d253b14069caf8e6a52cb1` |
| Order identity inside it | PO `6756809A_Y3`, file name `mic-module-E4-D1-gerbers_Y3`, assembly order flag set. As I read the field names, production-file confirmation is requested and **not yet given** (`productionFileFlag: 1`, `confirmFileStatus: 0`) |
| `ok/` | JLC's final CAM output, twelve Gerber-format layers from JLCCam Pro v3.5.2 for a 70 × 70 mm panel holding one unit |
| `ok/6756809a_y3.tgz` | The same job as ODB++ v6.1, with JLC's imported copy of our data (`orig`), the edited unit (`edit`) and the panel (`set`), including drill plating types and V-cut attributes |
| `ok/6756809a_y3.ddw` | A 7-Zip CAM job archive: the operator's command log (09:13 to 09:20 on 2026-10-09, log-local time), panel parameters and JLC's stored copy of each uploaded file |
| `YG/` | JLC's stored copy of the upload, and the order parameters `4te.json` |
| Baseline | The five files and SHA-256 values named in the brief. All five match. |
| Brief | `BRIEF.md`, copied from `/mnt/agent/scratch/microphone-production-review-brief.md`, SHA-256 `7baf669ce95ce9915248b24cb755f30e40eac8f98c6b32426cc5341292604ad1` |

Not in the package, so not reviewed: the PCBA part-placement and DFM result, the matched BOM, PCBA parameters, the assembly-remark attachment, the advanced-option disposition, quantities and the live order status. `4te.json` carries an `achieveTime` of 2026-10-11 14:17 UTC. The file does not say whether that is a delivery target or a confirmation deadline, so check the order page for an auto-confirm timer.

**The order holds exactly the released files.** All twelve entries of JLC's stored upload are byte-identical to `jlcpcb/E4-D1/module/jlc-gerbers.zip`. A fresh official KiCad 9.0.2 plot of the hash-pinned source board reproduces those Gerbers and drill files exactly, apart from date headers. JLC's import of them agrees with the release within 0.002 mm on every layer, and JLC's final Gerbers agree with their own ODB++ job within 0.005 mm.

## Verdicts

Coordinates are unit-board top view, X right, Y down, mm. Evidence files are in `evidence/`.

| Check | Verdict | Finding | Evidence |
|---|---|---|---|
| Order holds the released Gerbers | Pass | 12 of 12 entries byte-identical | `01`, `06`, `18` |
| Unit transform in the panel | Pass | One unit at panel (20.000, 18.000), no rotation, no mirror, no scaling; all 58 copper lands keep their centres within 0.52 µm | `06`, `13` |
| Copper nets | **Correction required (our design)** | `Net-(J1-LR)` and GND are one piece of copper at MK1, in the release and in JLC's data | `09`, `10`, `16`, `17`, figures 01, 02, 14 |
| Other copper edits by JLC | Pass | Etch compensation, V-cut pull-back, hole relief and seven small fills account for every difference; no track missing, no new short | `08`, figures 06, 07 |
| Acoustic opening (14.68, 23.00) | Pass | Non-plated, finished Ø0.80 with a Ø0.85 drill, position exact, absent from the via-plug layer, mask open both sides, no copper, paste or silk in it | `12`, `14`, figure 03 |
| Ground annulus copper | Pass with deviation | Outer edge kept; inner radius trimmed 0.600 to 0.625 mm to hold 0.20 mm from the Ø0.85 drill; 0.40 mm ground bridge intact | `12`, figure 04 |
| Mask around the acoustic opening | **Correction required (JLC, or design it in)** | Hole opening enlarged Ø0.80 to Ø1.054, leaving a 0.063 mm mask ring between it and the annulus opening; the release has 0.19 mm and the datasheet pattern 0.18 mm | `12`, `15`, figures 03, 04 |
| Mask on the four MK1 signal lands | **Correction required (JLC)** | Openings enlarged from 0.45 × 0.75 to 0.565 × 0.865 mm, so the lands are no longer mask-defined | `13`, figure 05 |
| Paste, six sectors R 0.62 to 1.00 | Pass for the copy JLC holds; stencil unverified | JLC's stored paste layer is unchanged within 0.002 mm. It is not part of the fabrication output, and the stencil is made by the assembly side | `07`, `12` |
| Datum A, H1 (4.00, 25.00) | Pass | Non-plated, finished Ø2.00, drill Ø2.05 | `14`, figure 10 |
| Datum B, H2 (26.00, 25.00) | Pass | Still a slot: 3.000 × 2.000 mm, horizontal, non-plated, now cut in the rout pass instead of the drill pass | `14` |
| Clamp holes H3, H4 | Pass | Non-plated, finished Ø2.40, drill Ø2.45 | `14` |
| Bottom bearing regions S1 to S3 | Pass | Copper and mask unchanged; fully masked; no bottom silkscreen | `14`, figure 12 |
| J1 footprint | Pass | Eight pins finished Ø0.89, two shell tabs Ø1.57, two pegs Ø3.25 non-plated, positions exact | `14` |
| Vias | Pass | Six, plated Ø0.30, covered both sides | `14` |
| Silkscreen | Pass | Top only clipped back from mask openings; pin-1 marker intact; nothing added; bottom empty | `15` |
| Panel rails and fiducials | Pass | Rails 20 mm and 16 mm; four fiducials Ø1.05 on both sides, 3.85 mm from the panel edge, asymmetric; unit fiducials FID1 to FID3 unchanged | `15`, figure 13 |
| Depaneling method | **Correction required (JLC)** | V-cut along both 34 mm edges of the unit; the release requires supported routing and forbids snapping | `03`, `15`, figure 13 |
| Board parameters | Pass | FR-4, two layers, 1.6 mm, 1 oz, ENIG, green mask, vias covered, per `4te.json` | `02` |
| Quantity, 10 fabricated and 8 assembled | Unverified | Not stated anywhere in the package | |
| Placement, seven parts | Unverified | No supplier placement data in the package. The baseline BOM and corrected CPL agree with the copper lands | `15` |
| MEMS process acceptance | Unverified | Nothing in the package records JLC accepting the stencil, handling, reflow or depaneling requirements | |

## 1. LR is shorted to ground in the released copper

![MK1 land pattern, released and final](evidence/figures/01-mk1-release-vs-final.png)

Three `Net-(J1-LR)` segments on F.Cu, 0.20 mm wide, run exactly 1.110 mm from the acoustic axis: (15.79, 12.087) to (15.79, 23.460), on to (15.140, 24.11), and on to (13.46, 24.11). Their copper edge is therefore at radius 1.010 mm. The ground ring, MK1 pad 5, is plotted from radius 0.60 to 1.04 mm. The track cuts 0.03 mm into the ring at three places, each about 0.46 mm long: (15.70, 23.00), (15.40, 23.72) and (14.68, 24.02).

- **It is in the source and in the Gerbers we uploaded.** The coordinates above come from `cad/kicad9-pcb/module/mic-module.kicad_pcb`. The released F.Cu Gerber shows three overlap patches of 8,235 µm² each.
- **It is one conductor.** A connectivity audit built only from copper geometry and plated holes puts J1.7 and MK1.4 in the same copper group as every GND pin, for the release and for JLC's final data. Removing only the ring pad from the released copper makes the short disappear. No other net is shorted or open.
- **JLC's CAM treats it as one conductor too.** It added "neck fill" copper in the notches where the track meets the ring, which bonds the three junctions into one 53,934 µm² joint.
- **The schematic does not intend it.** `Net-(J1-LR)` contains J1 pin 7 and MK1 pin 4 only.

**Why the clean DRC did not catch it.** Official KiCad 9.0.2 strict DRC on the released board still reports 0 violations; I reproduced that. The ring is drawn in the footprint as an unfilled circle with a 0.44 mm stroke, and the DRC measures clearance to it as a zero-width circle of radius 0.82 mm:

| Test stub edge, radius from the axis | True gap to the ring | KiCad 9.0.2 DRC |
|---|---|---|
| 0.90 mm | 0.14 mm inside the copper | Clearance violation, "actual 0.0800 mm" |
| 0.94 mm | 0.10 mm inside | Clearance violation, "actual 0.1200 mm" |
| 0.96 mm | 0.08 mm inside | Clearance violation, "actual 0.1400 mm" |
| 0.98 to 1.04 mm | 0.06 mm inside, to touching | No violation |
| 1.10 to 1.20 mm | 0.06 to 0.16 mm clear | No violation |

Each reported "actual" value is the stub edge radius minus 0.82. Stubs that sit 0.06 and 0.14 mm clear of the ring also pass, although they break the 0.15 mm rule. The released track edge at 1.01 mm reads as 0.19 mm of clearance and passes. In a scratch copy where the same ring is written as a filled polygon and no copper is moved, KiCad reports "Items shorting two nets (nets Net-(J1-LR) and GND)" for exactly the three released segments. The kicad-rs DRC likewise misses the short on the released board and reports it on the polygon copy. MK1 pad 5 is the only pad of this kind on the module, and the controller boards E4 to E7 contain no custom pads at all.

**What it would do.** On the E7 controller, pin 7 of each microphone port is wired straight to GND on ports 1A to 4A (J14, J16, J18, J20) and straight to +1V8_MIC on ports 1B to 4B (J15, J17, J19, J21). The A and B ports of a pair share one DATA line, and the microphone uses LR to choose which half of the clock cycle it drives. A D1 module in a B port would connect +1V8_MIC to GND through pin 7. Even with that pin isolated, both microphones of a pair would sit at LR = GND and drive DATA at the same time. At most four of the eight channels could work.

Do not expect JLC's bare-board electrical test to flag this. We supplied no netlist, so the test reference is extracted from these same Gerbers; the CAM job keeps such a copy as its `net` step. I see no practical rework: the junctions and the track to pad 4 lie under the microphone body, and JLC assembles the boards before delivery.

**What the fix needs.** These are for whoever revises the board; I did not change any design file.

- Move the three segments so the track's copper edge clears the ring's real outer radius of 1.04 mm by the 0.15 mm rule. For a 0.20 mm track that is a centre-line radius of at least 1.29 mm.
- Redraw MK1 pad 5 as a filled polygon ring so that DRC can see it, then rerun DRC.
- Before release, run `tools/net_connectivity.py` on the exported Gerbers. It does not depend on any DRC engine and must report no shorts.
- No component moves, so the BOM and the corrected CPL stay as they are.

## 2. The panel is V-cut on both long edges

![JLC panel](evidence/figures/13-panel-vcut.png)

JLC padded the single unit to 70 × 70 mm: 20 mm rails left and right with zero gap, and 16 mm rail pieces above and below behind 2 mm routed slots. The panel command in the CAM log has `"vcut": true`; the unit's left and right outline segments carry the `.vcut` attribute; the V-cut drawing labels score lines at X = 20.00 and 50.00 mm across the full panel height; and copper was pulled back from 0.20 to 0.40 mm along exactly those two edges. Nothing but the two V-cut webs holds the unit.

`PANELIZATION.md` requires supported routed depaneling and says not to snap assembled boards out of the panel. Our order remark asked for routed-slot panelization but did not forbid V-cut, and the rail note JLC's system appended to the order (pad the board to 70 mm) appears to have decided the rest. Nearest features to a score line: bearing regions S1 and S2 at 1.5 mm, the H2 slot at 2.5 mm, the C3 land at 2.8 mm with the capacitor's long axis perpendicular to the score line, H3 and H4 at 2.8 mm, H1 at 3.0 mm. The microphone body is 12 mm away.

One further question if any V-cut stays: the routed slots end exactly on the score lines, so a round cutter could leave a small remnant at each unit corner unless the slots overrun into the rails. The data does not show the cutter path.

The decision is yours. Either require routed slots with break-off tabs placed away from MK1, the datums, the bearing regions and the J1 edge, or accept V-cut on condition that JLC separates the boards by machine, supported, before delivery. Since new files are needed anyway, I would state "no V-cut" explicitly in the next submission.

## 3. The MK1 signal lands are no longer mask-defined

![Signal land mask openings](evidence/figures/05-mk1-signal-pad-mask.png)

The release gives pads 1 to 4 a 0.45 × 0.75 mm mask opening over a 0.55 × 0.85 mm copper land, as in Figure 13 of the Infineon datasheet, which states that its pad and stencil recommendations are based on solder-mask-defined pads. JLC's final top mask opens 0.565 × 0.865 mm at all four pads, the size of the compensated copper land. Every other mask opening over a land grew by only 0.020 to 0.024 mm.

The exposed land per pad rises from 0.338 to 0.468 mm², 38 % more, under an unchanged 0.40 × 0.65 mm paste aperture. Paste coverage of the signal lands falls from 66 % to 48 % while the ground ring is at 65 to 68 %, so the standoff balance the footprint was designed for shifts. The mask web between neighbouring signal openings narrows from 0.25 to 0.135 mm. The brief asks that this geometry be preserved, so JLC should be told to make these four openings as drawn.

## 4. Mask sliver and ring trim at the acoustic port

![Layer extents around the port](evidence/figures/03-port-radial-profile.png)

JLC drills the non-plated port at Ø0.85 for a Ø0.80 finished hole, and applies its usual margins around it: copper kept 0.20 mm from the drill, and the mask opened to Ø1.054 on both sides. Both protect the open hole, which is what the order remark asked for. Two side effects:

- **Mask web.** The mask ring between the hole opening and the ground-annulus opening shrinks from 0.19 mm to 0.063 mm. The datasheet pattern has mask there, from radius 0.40 to 0.58 mm, so this web is part of the recommended land and not decoration. 0.063 mm is below the project's own 0.10 mm minimum, and it is close to the 0.064 mm value used by the mask "neck fill" step in JLC's CAM log, which looks like their sliver limit. A ring that thin may not survive, and loose mask next to the port is a contamination risk. With JLC's Ø1.054 hole opening, a 0.10 mm web needs the annulus mask to start at radius 0.63 mm or more. Either ask JLC to reduce the hole's mask opening to about Ø0.95 for this one hole, or design the web in when the board is revised. If neither is possible, having the web removed is better than leaving a sliver.
- **Ring width.** The annulus inner radius goes from 0.600 to 0.625 mm, 6 % narrower. The paste sectors start at 0.620 mm, so the 0.02 mm paste margin the release describes is gone at the inner edge. Acceptable for a prototype in my view, but it should be a recorded decision or be designed in.

## Smaller observations

- **Hole sizes.** Non-plated holes are drilled 0.05 mm over nominal: H1 Ø2.05, H3 and H4 Ø2.45, the J1 pegs Ø3.30. Expect locator play on the loose side when choosing pins.
- **Datum B.** The H2 slot is now milled with the outline instead of drilled with the holes, so its position relative to H1 and the port follows routing tolerance. The release already treats slot size as ±0.20 mm and calls for a measured transform per module.
- **Import warnings.** JLC's importer logged "self-intersecting polygon" for F.Mask, F.Cu and B.Cu. I measured no geometric loss: the imported layers match the release within 0.002 mm.
- **Outline in the mask.** JLC traced the board outline and slot contour into both mask layers as a 0.15 mm line, so the mask stops 0.075 mm inside every edge. Copper stays at least 0.20 mm from the edge, so nothing is exposed.
- **Minimum copper gap.** 0.150 mm becomes 0.135 mm in the CAM data after compensation, between MK1 pads 3 and 4.

## Can fabrication and placement be approved separately?

- **Fabrication: no.** The released copper has the LR short, and the panel and mask items above need JLC's correction.
- **Placement: not reviewable from this package**, and not worth approving until the board is corrected. The earlier preorder preview review of 2026-10-01 still stands as the latest placement evidence. Baseline check repeated here: seven placements, all top side, J1 excluded; the six passives sit on their land midpoints with the right axis; the MK1 datum (13.870064, 23.0) at 90° reproduces the recorded supplier pad mapping.
- **Process acceptance: unverified.** JLC's PCB job keeps our paste layer unchanged, but nothing shows the assembly side accepting the 100 µm stencil without global shrink, the no-wash and no-vacuum handling, the reflow limits or supported depaneling. The proposed V-cut panel contradicts the last of these.
- **Payment and production: untouched.**

Draft supplier messages, in English and Chinese, are in `SUPPLIER-DRAFTS.md`. None was sent.

## How this was checked, and its limits

Geometry was read with readers written for this review from the format specifications: RS-274X, ODB++ features and Excellon. The Gerber reader agrees with the gerbonara library within 0.0002 mm on all 20 Gerber files. JLC's data was read twice, from the `ok/` Gerbers and from the ODB++ job, and the two agree. Official KiCad 9.0.2 was used only on scratch copies; no frozen release input was modified.

`tools/run_all.sh` regenerates every file in `evidence/` from the supplier ZIP and the repository. See `tools/README.md` for versions.

This is a review of data. It does not establish assembly accuracy, acoustic performance or timing margin, and it cannot see what JLC's assembly line will actually do with the stencil or the panel.
