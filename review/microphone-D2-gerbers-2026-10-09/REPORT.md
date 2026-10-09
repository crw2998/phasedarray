# D2 microphone Gerbers: review of 2026-10-09

**Verdict: the D2 Gerbers are adequate. The LR-to-ground short is gone, and nothing else on the board changed in a way that matters. `jlcpcb/module-D2/mic-module-D2-gerbers.zip` can replace the D1 files on order Y3-6756809A.**

Two things the archive does not do by itself:

1. **JLC will not read `REPLACEMENT-NOTES.txt`.** Its ordering instructions say that descriptions and statements inside the uploaded ZIP are disregarded and the board is made from the Gerber files only. The requirements have to be typed into the PCB Remark field (and repeated to support when the replacement is requested). A short remark, in Chinese and English, is in `PCB-REMARK-DRAFT.md`. Nothing was sent.
2. **Mask, paste, drill and outline are identical to D1, so expect the three CAM problems from the D1 review to come back unless the remark prevents them:** V-cut on the long edges, enlarged mask openings on the four MK1 signal lands, and the 0.063 mm mask sliver at the acoustic port. The new production files need the same check before they are confirmed.

Nothing in `cad/`, `jlcpcb/` or `review/module-D2/` was modified by this review. No upload, order change, payment or supplier message was made.

## What was reviewed

| Item | Detail |
|---|---|
| Upload archive | `jlcpcb/module-D2/mic-module-D2-gerbers.zip`, 49,179 bytes, SHA-256 `bd1d28437f2c6bd379fa25879683e03a2f6ac56304d29cd4c5e02b7d980ac00c`, 13 members |
| Source board | `cad/kicad9-pcb/module-D2/mic-module.kicad_pcb`, SHA-256 `ded1b596aab767d13a2dfcb709a50b6cf72007a70df2baf36b0dca63fd5db723` |
| Commit | `c2cfd7c` "Fix microphone LR ground-ring short in preserved D2 revision" |
| Baseline | The D1 upload `jlcpcb/E4-D1/module/jlc-gerbers.zip`, which JLC's stored copy matched byte for byte in the D1 review |

The checks below were run with the readers and audit written for the D1 review, not with the D2 author's verifier, and they repeat the result with official KiCad 9.0.2. `tools/run_all.sh` reproduces every file in `evidence/`.

## Results

Coordinates are top view, X right, Y down, mm.

| Check | Result | Evidence |
|---|---|---|
| Archive matches the repository | Pass. All eleven Gerber and drill members are byte-identical to `fabrication/`; every hash in `SHA256.json` matches | `00` |
| Gerbers match the source board | Pass. A fresh KiCad 9.0.2 plot of the D2 board reproduces all eleven files exactly, apart from date headers | `05` |
| Files that should not have changed | Pass. Bottom copper, both masks, both pastes, both silkscreens, outline and both drill files have every data line identical to D1 | `00` |
| Short between `Net-(J1-LR)` and GND | **Fixed.** Copper connectivity built from the Gerber images and plated holes gives seven nets, no shorts, no opens. The same audit on D1 reports the short | `01` |
| Margin of that result | No short appears until every copper edge is grown by 76 µm, where the board's 0.15 mm gaps close. No net opens until every edge is thinned by 76 µm, where the 0.15 mm clock track disappears. D1 behaves the same apart from its short | `01` |
| LR track to the ground ring | 0.305 mm in the plotted copper (KiCad measures 0.300 mm on the exact ring); about 0.29 mm after JLC's line compensation. The rule is 0.15 mm | `03`, `11`, `12` |
| LR copper to everything else | No pair of nets is closer than 0.15 mm. The smallest gaps are the same three 0.150 mm gaps as in D1: MK1 pads 1 and 2, MK1 pads 3 and 4, and C2 pad 1 to the ground track that feeds the ring. LR track to ground pour 0.2005 mm | `02`, `03` |
| Mask and paste over the new route | The LR track is under mask everywhere outside its own two pads; 0.30 mm from the ring's mask opening and 0.34 mm from the nearest paste aperture | `03` |
| Copper outside the reroute | Pads and all other tracks identical to D1. The ground pour was refilled; see below | `04` |
| Official KiCad DRC | 0 violations, 0 unconnected items | `12` |
| DRC with the ring made visible | With MK1 pad 5 rewritten as a filled polygon in a scratch copy: no electrical violation. A probe rule reads back 0.3000 mm for the three ring-side LR segments | `12` |
| Zone fill is current | Refilling a scratch copy with KiCad's filler reproduces the released top copper exactly. Bottom copper keeps D1's stored fill, text-identical in the board file | `07` |
| Schematic intent | Schematic unchanged from D1. All 32 schematic pins carry the same net in the copper Gerbers; `Net-(J1-LR)` is J1 pin 7 and MK1 pin 4 only | `06` |
| BOM and CPL in the D2 folder | BOM identical to D1's. CPL identical to the supplier-corrected file from the placement review (MK1 at 13.870064, −23, 90°); the six passives sit on their footprint origins. No component moved | `09` |

## The change itself

![MK1 top copper, D1 and D2](evidence/figures/01-mk1-top-copper-D1-vs-D2.png)

Three LR segments were replaced by six. From (15.79, 21.40) the track now steps out to X = 16.12, runs down to Y = 23.60, crosses on a diagonal to Y = 24.44, runs left to X = 13.79 and enters MK1 pad 4 on a diagonal to its centre. Its centre line is 1.44 mm from the acoustic axis where D1 had 1.11 mm, so the copper edge is at 1.34 mm against the ring's 1.04 mm outer edge. The vertical run lies just outside the right edge of the microphone body outline (body edge at X = 16.00, copper from 16.02 to 16.22) and the bottom run straddles the lower body edge at Y = 24.50. All of it is under mask, as the D1 route under the body was.

## What else differs from D1

![Top copper difference map](evidence/figures/02-top-copper-difference-map.png)

D2's front ground pour was refilled by KiCad 9.0.2, so its outline differs from D1 over the whole board, not only at the reroute. None of it is a problem:

- **Around the reroute.** The pour follows the new track at 0.2005 mm, and a tapered tongue of ground pour now runs down between the track and the ring, ending at about (15.7, 22.2). It is 0.20 mm from the track and 0.21 mm from the ring.
- **Below TP4.** The ground test point at (6.0, 24.0) gains a fourth thermal spoke, 0.278 mm² of copper at X 5.13–5.87, Y 24.13–24.86. It stays 0.2005 mm from locator hole H1, as the rest of the pour does (`figures/03`).
- **Everywhere else.** Pour edges moved by at most 0.040 mm, and some rounded pour corners became pointed. Five such tips taper below 0.10 mm (`figures/04`). They are dead ends of the ground pour, under mask and at least 3.4 mm from the acoustic port; if etching shortens them nothing changes.

The remaining differences are documentation, not data:

- The ring pad is still drawn as a stroked circle, so KiCad's track-to-ring clearance check is still blind to it (`12`, last block). `review/module-D2/README.md` records this and makes the Gerber audit a release check. That is sufficient for this release.
- `jlcpcb/module-D2/FABRICATION-AND-ASSEMBLY.md` is a verbatim copy of the D1 document and still describes D1. It is not in the upload.
- The silkscreen still reads "NFC MIC D" with no revision digit. That only matters if D1 boards are ever built.

## What has to go with the upload

- **The remark, not the notes file.** JLC's "Instructions for ordering" (updated 2026-09-09) says statements in the ZIP are disregarded. The D1 order remark asked for the open NPTH, the locating holes, the ring pad and routed-slot panelization; it did not forbid V-cut and did not mention the mask-defined pads or the port mask ring.
- **V-cut.** The same page says that when JLC panelizes, it basically uses V-cut. Say "no V-cut" outright.
- **MK1 signal-land mask openings.** JLC's article on solder-mask-defined pads (updated 2025-04-24) says its CAM will enlarge such openings unless told, and gives two safeguards: name the component in the PCB Remark, and choose "Confirm Production File". The same article asks for at least 0.076 mm of mask over the copper on every side. This footprint has 0.05 mm, so JLC may query it or decline. The footprint cannot simply be changed to match: where two pads of a pair face each other, the datasheet's 0.45 mm openings at 0.70 mm pitch leave 0.25 mm between openings, and JLC's own minimum between SMD pads on different nets is 0.15 mm, which is what the 0.05 mm overlap leaves. Reaching 0.076 mm there needs either a 0.098 mm copper gap or openings narrowed to 0.40 mm, the width of the stencil aperture. Neither would stop the default enlargement, and larger copper would make an enlarged land larger still. If they decline, the choice is between accepting copper-defined 0.55 × 0.85 mm lands, as in the D1 production file, and shrinking the copper lands to the datasheet's 0.45 × 0.75 mm so the solderable area no longer depends on the mask.
- **Mask ring at the port.** With identical data JLC's default margins will again leave 0.063 mm. Either the remark gets them to reduce the hole's mask opening to about Ø0.95, or the web is designed into the footprint (ring mask opening starting at radius 0.63 mm or more). D2 chose the remark route.
- **Upload preview.** I could not test how JLC's uploader treats the extra `.txt` member. The layer preview after upload should show two copper layers and both drill files; if it does not, re-upload without the notes file.

## Upload archive with plain-language notes

Added later at the user's request: `jlcpcb/module-D2-upload/mic-module-D2-upload.zip` (SHA-256 `261609a41dfdbe757e97eae709298d7917a750a3e0f1dde97f304a1d0195c85d`). Its twelve fabrication members are byte-identical to the archive reviewed above; only the notes file differs, and the connectivity audit run on its extracted files gives the same result (`14`). `JLC-NOTE-1000.txt` in the same folder is the 956-character text for JLC's rejection box. Nothing was uploaded or sent.

## Not verified

- How JLC will process D2. That needs the new production files.
- JLC's placement and DFM result for this order, stencil and MEMS process acceptance, quantities and the live order status. The latest placement evidence is still the preorder preview review of 2026-10-01.
- Whether the PCB Remark field has a length limit that would truncate the draft.

## Sources

- JLCPCB, "Instructions for ordering": https://jlcpcb.com/help/article/instructions-for-ordering
- JLCPCB, "How to order boards with solder mask defined pads": https://jlcpcb.com/help/article/how-to-order-boards-with-solder-mask-defined-pads
- JLCPCB, PCB capabilities (SMD pad to pad clearance, different nets: 0.15 mm): https://jlcpcb.com/capabilities/pcb-capabilities
- D1 findings: `review/microphone-production-2026-10-09/REPORT.md`
