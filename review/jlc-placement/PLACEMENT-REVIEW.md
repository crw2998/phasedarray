# JLC placement export review — blocked pending fresh DFM preview

The current upload CPL files are raw KiCad footprint-origin exports. A separate, supplier-mapped candidate now covers both boards, but the candidate is **not cleared for order** until a new JLC placement preview confirms the rendered model orientation and pin-1 marks on both the controller and microphone module.

The candidate files are [controller CPL](candidate/controller/jlc-smt-cpl.csv) and [module CPL](candidate/module/jlc-smt-cpl.csv), packaged with their inputs and audit data in [JLC-placement-candidate-BLOCKED.zip](JLC-placement-candidate-BLOCKED.zip). The [manifest](candidate/candidate-manifest.json) hashes the raw CPLs, board files, and BOMs. The [pin-1 coordinate table](candidate/pin1-checks.csv) compares numbered supplier pads to expected CAD-world pad centers. These numerical checks do not replace the required JLC preview.

## Root cause

The export path copied each footprint origin and rotation directly into CPL coordinates: the original helper at `nfc-mic-hardware/pcb-revE/candidate-b/scripts/assembly_exports.py:12` writes `at.x`, negated `at.y`, and raw `at.rotation`. Its companion `nfc-mic-hardware/pcb-revE/candidate-b/scripts/assembly_reference.py:48` already cautions that the footprint origin is not necessarily the package centroid. The current [`tools/audit_assembly.py`](../../tools/audit_assembly.py) checked only that raw coordinate convention and angle against CAD, which could pass while supplier package origins and rotation baselines differ.

The observed controller preview is consistent with that gap: U5's body is displaced by about 3.7 mm, U32–U39 appear rotated relative to their custom land patterns, several small ICs show orientation differences, and J1 appears offset. The screenshot is diagnostic evidence only; it cannot prove the correct pin-1 orientation of a replacement CPL.

## CAD geometry differential

Independent comparison of native/KiCad 9 sources, kicad-rs, and official KiCad rules out a current footprint parser or transform defect for these parts:

- Controller footprint origins, rotations, and 213 pad centers/orientations matched for 23 components (U* plus J1, J12, and J13).
- All 7 module SMT footprints and 28 pads matched, with angles compared modulo 360°.
- Controller F.Cu (3,995 primitives), F.Paste (2,630), F.Silkscreen (2,234), and 154 component-tagged F.Fab outline primitives matched official KiCad plots.

The reports are preserved in [controller footprint/pad differential](parent-kicad-differential-summary.json), [module footprint/pad differential](parent-module-differential.json), [plotted copper/paste/silkscreen differential](parent-plot-differential.json), and [package-outline differential](parent-package-outline-differential.json). These results do not validate the supplier's selected 3D model or CPL zero-angle convention. The TI-recommended DCK row spacing is documented in the [DCK land-pattern review](../../jlcpcb/E4-D1/review/E4-DCK-FOOTPRINT.md), which links the official TI package drawing.

## Supplier mapping and candidate values

Supplier pad centers, package identifiers, model origins, and model rotations come from the **JLCEDA/EasyEDA Official Library** ([JLCEDA](https://lceda.cn/), [EasyEDA](https://easyeda.com)). The public metadata endpoint was queried by LCSC code at `https://lceda.cn/api/products/{code}/components?version=6.4.19`; request headers, package UUIDs, source response hashes, normalized numbered pads, and 3D origin data are recorded in [`supplier-mappings.json`](supplier-mappings.json). The audit re-fits the recorded numbered pads against the exact CAD library footprint and fails if the code, footprint ID, pad geometry, fit translation, or residual changes.

The candidate rotation is the CAD footprint angle plus the supplier-to-CAD local pad rotation. The mapped local origin translation is rotated by the CAD footprint angle and applied to the board origin; JLC's negative-Y field is generated from that board coordinate. U32–U39 use their symmetric package head/body origin, not the spurious centroid offset from the custom 3-pad/2-pad land geometry.

The captured 3D model metadata also contains substantial model-origin offsets for C7519 (U1, +0.838/+0.965 mm) and C963430 (U31, −3.506/+1.213 mm), plus C2913202 (U5, −3.650 mm Y), C165948 (J1, +1.100 mm Y), and C5563886 (MK1, +0.125 mm Y). These values and each model `c_rotation` are preserved in the mapping data, but are not blindly added to CPL origins: the JLC pick/place datum may follow the package head, pads, or its assigned model. The fresh DFM preview must determine which baseline JLC actually uses and whether each body origin then lands correctly.

| Reference | Raw CPL (X, Y, rotation) | Candidate CPL (X, Y, rotation) | Mapping evidence and remaining check |
|---|---:|---:|---|
| U5 | (45, −8, 0°) | (45, −11.626731, 0°) | All 40 perimeter-pad centers fit at 0.013355 mm RMS. Pad 1 alone gives a +3.634953 mm local Y shift, 0.008223 mm from the all-pad fit. Supplier 3D body origin is −3.64998 mm from package head; the old preview's roughly 3.7 mm body offset agrees in sign and size. The candidate's pin-1 center is within 0.009 mm of CAD. |
| U32–U35 | CAD 180° | candidate 90° | Numbered-pad rotation is 270° relative to CAD; preserve package-head origin. The library's opposite pad-row spacing differs from the custom TI DCK recommended land pattern, leaving about 0.217 mm pin-1 center residual. The fresh DFM preview must show pin 1 on the correct CAD land. |
| U36–U39 | CAD 0° | candidate 270° | Same custom DCK mapping and residual as U32–U35; preview each orientation. |
| U1, U2 | CAD 180°, 0° | candidate 90°, 270° | Supplier numbered-pad rotations are 270°; verify model marker and pin 1. |
| U4, U25, U26 | CAD 0° | candidate 180° | Supplier numbered-pad rotation is 180°; verify polarity after rotation. |
| U31 | CAD 0° | candidate 270° | Supplier numbered-pad rotation is 270°; verify regulator pin 1 and package body. |
| U40, U41 | CAD 0° | candidate 270° | Supplier numbered-pad rotation is 270°; verify each pin-1 mark. |
| U42, U43 | CAD 180° | candidate 90° | Supplier numbered-pad rotation is 270°; verify each pin-1 mark. |
| U24 | CAD 0° | candidate 0° | BMP388 numbered-pad fit retains the CAD orientation and origin within 0.108 mm RMS; visual pin-1 check still required. |
| J1 USB-C | (13, −3.19, 180°) | (12.999968, −4.385913, 180°) | Signal-pad fit gives local offset (+0.000032, −1.195913) mm; at CAD 180° this moves the supplier origin about +1.195913 mm in board Y. A1/B1 pad checks are below 0.0002 mm. Verify the actual connector model and shield placement. |
| J12 microSD | (45, −38, 0°) | (44.924998, −37.825023, 0°) | Pins 1–8 fit; CD/shell aliases 9–10 are excluded. Verify socket pin numbering and body placement. |
| J13 | (69, −87, 0°) | (68.999746, −86.937766, 0°) | Four signal pads fit within 0.0003 mm; verify keyed body orientation. |
| MK1 microphone | (14, −23, 0°) | (13.870064, −23, 90°) | Pins 1–4 fit within 0.00002 mm; acoustic polygon pad 5 is excluded from origin fitting. Module preview is required to confirm pin 1 and acoustic-port orientation. |
| D1, D2 | unchanged | unchanged | Numbered-pad rotations are 0°; preserve their CAD locations and verify TVS/LED polarity markers in preview. |
| F1, L1, SW1, SW2 | unchanged | unchanged | F1 is an explicitly whitelisted nonpolar PTC; L1 and the switches are nonpolar. Confirm body outline/axis against the preview. |

All other C/R placements are two-pad, nonpolar ceramic capacitors or fixed resistors and retain their CAD position and axis. The generator rejects an unmapped non-passive reference rather than silently treating it as symmetric.

## Reproduction and release gate

Run `python3 tools/build_jlc_placement_candidate.py` to re-fit each mapped pad set, regenerate both complete candidate CPLs, emit pin-1 coordinates and source hashes, and rebuild the blocked candidate bundle. Negative checks in `python3 tests/test_jlc_placement_candidate.py` cover altered supplier codes, changed CAD library IDs, missing IC mappings, stale pad geometry, and rotated local-to-board origin translation.

The outer [`jlcpcb/E4-D1-handoff.zip`](../../jlcpcb/E4-D1-handoff.zip) remains byte-for-byte unchanged and is now historical raw-origin data (SHA-256 `b5f334569299c3d77c8c74cdd14440424cecb625d1206072b8fa348777b43286`). The published controller/module CPLs are unchanged. For a new, unsubmitted preview, use the existing Gerbers and BOMs and replace only the CPL with these candidates. Release remains blocked until fresh JLC previews for both boards confirm all component pin-1 marks, origins, orientations, and body-to-pad alignment, including the DCK library/land-pattern discrepancy and MK1. Preserve those preview results with the release before changing the gate.
