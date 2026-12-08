# Current final placement numerical review

Current supplier data contains exactly111 unique, mounted, top-side references, all with the uploaded JLC component codes. No missing or extra placements. A common panel translation of(4.999990, 93.999812)mm removes the global coordinate-frame difference.

## Changes requiring interpretation

| Ref | Uploaded → final rotation | Package change | Assessment |
|---|---|---|---|
| J1 | 180° → 180° | no | Y shift0.254087mm; needs mechanical-fit confirmation |
| C2 | -90° → 270° | no | unchanged modulo360 |
| C10 | -90° → 270° | no | unchanged modulo360 |
| U4 | 180° → 270° | yes | accepted package-coordinate baseline correction: BR package replaced by known BL package; final pin1 remains upper-left |
| R56 | -90° → 270° | no | unchanged modulo360 |
| R57 | -90° → 270° | no | unchanged modulo360 |
| R53 | -90° → 270° | no | unchanged modulo360 |
| U25 | 180° → 270° | yes | accepted package-coordinate baseline correction: BR package replaced by known BL package; final pin1 remains upper-left |
| D1 | 180° → 180° | yes | Cathode remains right; accepted from exact new package pad1/silk geometry |
| R54 | -90° → 270° | no | unchanged modulo360 |
| R55 | -90° → 270° | no | unchanged modulo360 |
| R59 | -90° → 270° | no | unchanged modulo360 |
| U26 | 180° → 270° | yes | accepted package-coordinate baseline correction: BR package replaced by known BL package; final pin1 remains upper-left |

U4/U25/U26 package changed from BR orientation to the exact BL package already used by U1. The additional90° compensates that supplier coordinate baseline: final pin1 remains upper-left, within0.0116mm of CAD pin1. This is a correct representation change. C2/C10/R53–R57/R59 simply normalize−90° to270°. `isRevised` is not an error verdict and does not list every change: D1 package and J1 center changes are not flagged.

D1’s replacement library package has pad1 and cathode band at localleft, so final180° correctly puts cathode right on VBUS_FUSED. Exact code remains C151296/SMF5.0A.

## J1 mechanical question

J1 retains its package UUID but moves0.254087mm south/inward relative to the uploaded CPL after removing the panel translation. Current inferred package head is(12.99999,4.64000)mm. Public package locating holes predict peg centers nearY5.845611mm versus source NPTHY5.790000mm, a radial mismatch around0.0565mm including~0.0099mm X. The datasheet nominalØ0.5mm peg in sourceØ0.6mm hole gives0.05mm radial clearance. However, current supplier CAM lists0.60mm finished metadata with an actual0.65mm NON_PLATED drill tool: nominal clearance against that tool is0.075mm, larger than the~0.0565mm modeled mismatch. This is not evidence of a definite mechanical collision. It also does not guarantee seating after hole/peg/placement tolerances. Supplier library lands/holes are a model, not guaranteed physical component datums.

The shift improves shell-slot and peg agreement relative to the uploaded CPL: old supplier peg prediction was~0.1985mm north of the holes. Accordingly, do not ask them to restore the old CPL without checking actual physical peg/shell geometry. Request supplier confirmation of final datum/centering against both locating pegs and all four shell slots; adjust if required. Ideal centering against the current public package peg model alone would use headY4.584389mm, but that is diagnostic, not an instruction to change machine data blindly.

## Provenance and limits

The live engineering metadata says `data_modify_time=2026-10-15 16:03:27.469`, the same second as the saved Doris corrected-image header `[20261015160327125]`, with matching order IDs. This supports the earlier full visual review as evidence for the current loaded engineering revision. It is not an image/data cryptographic binding. Current exported top PCB image still lacks actual component textures.

Public package geometry source: **JLCEDA/EasyEDA Official Library**, https://lceda.cn/ and https://easyeda.com/. Exact public responses and package UUIDs are preserved alongside this report.

No supplier order data, design or approvals changed.
