# Review the D1 microphone production files in JLCONE

Prepared 2026-10-09 for a delegated agent. This is a review handoff, not a completed review of the newly available supplier files.

## Objective and scope

Inspect JLCPCB's **actual final fabrication and assembly files** for the existing D1 microphone order against the released board and supplier-corrected placement data. Download the review files, identify any CAM changes, check the microphone acoustic aperture and orientation, and give the user an evidence-backed approval recommendation or a concrete list of corrections.

This assignment authorizes inspection, downloads, comparison, and a review report. **Do not click a production-file/placement confirmation, pay, cancel, change the order, or send supplier messages unless the user separately authorizes that action.** Draft any necessary supplier questions. Keep fabrication approval, placement approval, process acceptance, payment, and production status separate in the report.

The controller was revised separately to E7. Do not apply the controller's impedance table or four-layer stackup to these two-layer microphone boards. Do not act on replacement controller order `W2026100905412200`.

## Locate the right order and baseline

Historical evidence in `/tmp/jlc-order-update-oct5.png` shows:

| Item | Identifier / expected scope |
|---|---|
| Original combined order | `W2026100304598090` |
| Microphone PCB item | **`Y3-6756809A`** |
| Microphone assembly item | **`SMT026100263352`** (history may show an additional/truncated suffix) |
| Uploaded fabrication name | `mic-module-E4-D1-gerbers_Y3` |
| Quantity | **10 fabricated, 8 assembled**; two leftover bare boards |
| Individual board | **30 × 34 mm**, two layers, D1 |

These IDs and quantities are historical, not a claim about today's status. Refresh the account. The user canceled only the controller portion and says microphone production files are ready for review. Find the surviving microphone items by their IDs/shape/quantity even if the parent order or grouping changed. A status labeled “Approved” may describe JLC's engineering review rather than the customer's final production approval.

Project checkout: `/root/workspace/phasedarray` (currently a symlink to `/tmp/phasedarray-git`). Branch last used: `e4-controller-dckr`; private remote: `colewinstanley.com:/git/phasedarray.git`. Read `/mnt/agent/context/git-repos.md` if a fresh clone is needed. Preserve other agents' work and do not regenerate or overwrite frozen release inputs merely to perform this review.

Relevant files, relative to the project root:

| Purpose | Path |
|---|---|
| Official KiCad-compatible D1 source | `cad/kicad9-pcb/module/mic-module.kicad_pcb` |
| Native editable source | `cad/native/module/mic-module.kicad_pcb` |
| Original fabrication ZIP | `jlcpcb/E4-D1/module/jlc-gerbers.zip` |
| SMT BOM | `jlcpcb/E4-D1/module/jlc-smt-bom.csv` |
| **Supplier-corrected CPL** | **`review/jlc-placement/candidate/module/jlc-smt-cpl.csv`** |
| Packaged reviewed upload | `jlcpcb/E4-D1-placement-reviewed.zip`, `E4-D1-placement-reviewed/module/` entries |
| Assembly/mechanical drawings | `jlcpcb/E4-D1/module/reference-assembly-reference.pdf`, `mechanical.pdf` |
| Process and panel requirements | `jlcpcb/E4-D1/module/FABRICATION-AND-ASSEMBLY.md`, `PANELIZATION.md` |
| Previous live preview and screenshots | `review/jlc-placement/live-preview/REVIEW.md`, `module-*.png`, `review.json` |
| Supplier numbered-pad mapping | `review/jlc-placement/supplier-mappings.json`, entry `reference_mappings.MK1` |
| Independent geometry comparison | `review/jlc-placement/parent-module-differential.json` |
| Microphone datasheet | `/root/workspace/nfc-mic-hardware/datasheets/IM73D122V01XTMA1.pdf` |

**Important export trap:** `jlcpcb/E4-D1/module/jlc-smt-cpl.csv` is the historical raw export, with MK1 `(14, -23, 0°)`. It is not the supplier-corrected placement baseline. Some older README/manifest text says “blocked” or “no order obtained”; use the dated live review to interpret those historical statements. Confirm which files the actual order holds by downloading them, not by trusting filenames.

Known SHA-256 values, verified locally while preparing this brief:

```text
c93cde10f9fc0dfc9647c74d383bb54ede736c36f1c77c758b87a24aac60e962  cad/kicad9-pcb/module/mic-module.kicad_pcb
26fc16b704ba31f360e2d5b490d88a7e26e9cf38b4dfba503f50c085ec82bf41  cad/native/module/mic-module.kicad_pcb
2be69ebe4fc83515ebe7776261c5a8c61a6777904d68a83961de7f54255096eb  jlcpcb/E4-D1/module/jlc-gerbers.zip
ac52423cbd30ac50589a7a7a6be060954d835002bc141540d662dd86f8e2cf49  jlcpcb/E4-D1/module/jlc-smt-bom.csv
57319ed42f1b0829f81cefaaa5848d158d4e1e86941d25e791cc367f9bad5131  review/jlc-placement/candidate/module/jlc-smt-cpl.csv
```

## JLCONE workflow

1. Read the current environment context and inspect available desktop/computer-use tools. JLCONE was deliberately closed after the E7 order to save memory. Reuse an existing desktop/session if present, or launch the installed application using the current environment's supported method. Do not install another copy unnecessarily. The previous session was signed in; request login only if it is now actually required. Do not read payment-card files.
2. Open **Order History → PCB/PCBA/Stencil** (or All Orders). Locate the microphone PCB and PCBA items above. Record their current IDs, statuses, quantity, date, filename, and any review deadlines or automatic-confirmation controls. Identify whether the pending request concerns fabrication, placement, or both.
3. Open the order's **production-file confirmation / final fabrication files** entry. Labels and placement can change; inspect the current interface. Download the **supplier's final files**, not only the original uploaded Gerber ZIP. The order-details “Gerber file” download can be the original upload; retain it too, but label it accordingly. If the GUI offers only screenshots/PDFs, save those and explicitly state what cannot be compared numerically.
4. Open the PCBA item's final **DFM / parts placement / placement confirmation** entry. In the earlier interface, **Product Details** opened tabs named **PCBA Parameters**, **Bill of Material**, and **Part Placement**. The final confirmation/DFM link may be elsewhere on the item. Check both; the old quoting wizard's **Component Placements** view is a preorder reference preview, not the final approval artifact.
5. Use top-view **2D** with copper pads visible to compare placement and pin 1. Inspect the bottom fabrication view for the acoustic hole and supports. Use 3D only as supporting evidence; an opaque LGA model hides the underside contacts and port. Account for a bottom view's mirroring before comparing coordinates.
6. Inspect **PCBA Parameters** and open the **Assembly remark** attachment, rather than reading its truncated tooltip. Verify the submitted process notes and JLC's advanced-option disposition. Save any specific supplier response accepting or altering the microphone stencil/handling requirements.
7. Record findings and remaining uncertainties. If files pass, recommend approval of the exact reviewed file set; do not press confirmation under this assignment. If they fail, leave pending approval intact and prepare a precise correction request.
8. Close JLCONE and its application children when done, as the user requested. Leave shared desktop services and other agents' terminals alone.

Desktop hints are optional, environment-specific aids: `/tmp/vncdrive_e7.py` was a slower-typing RFB helper; `/tmp/vncdrive.py` typed too quickly for some native dialogs. Neither is a required interface. In native GTK save/open dialogs, full-path entry worked; wait for the dialog and typed text before committing. Re-inspect screenshots after dependent actions; options move controls. Current ports, process IDs, display numbers, and tools must be discovered rather than assumed.

The earlier PCBA viewer exhausted memory. Software rendering recovered it, with JLCONE launched using `--no-sandbox --disable-gpu --enable-unsafe-swiftshader --disable-dev-shm-usage` in that specific VM. These are historical recovery flags, not a default installation recipe. Prefer current supported settings. A blank canvas, a “cannot render 3D” warning, placeholder boxes, or a loading overlay is **not** evidence that placement is correct. Close unused application tabs and check memory/disk before repeatedly loading models. Do not kill another agent's job or rebuild kicad-rs merely to view a production package.

## Fabrication comparison

Extract original and final packages into separate review directories. Inventory files and hashes; identify top/bottom copper, mask, paste, outline, and plated/nonplated drills. Equal ZIP hashes prove an exact copy, but different ZIP bytes may reflect metadata alone. Compare entry bytes and, where CAM changed files, actual rendered geometry.

Supplier panel rails, fiducials, panel transforms and manufacturing compensation can legitimately change the package. Find the rigid translation/rotation for each unit before comparing it with the 30 × 34 mm baseline. Each instance must preserve scale, handedness, board geometry and component-to-port registration. Do not confuse a bottom-layer display mirror with a mirrored unit in fabrication. For non-identical copper, separate expected compensation from missing tracks, copper shorts, unexpected ground-ring changes, or altered clearances.

Existing helpers include `tools/compare_gerbers.py` and `tools/render_gerber.py`. Inspect dependencies before using them. The former compares primitive multisets and explicitly does **not** prove equivalence of arbitrary dark/clear overpainting order. Different panel transforms or compensation need alignment and region-aware geometry comparison; a raw mismatch is not automatically a defect. Review final rendered copper, including polarity, as well as drill data. `tools/validate_modules.py` is an older candidate workflow with historical paths; do not run it blindly against the current release. Existing zero-violation DRC applies to the released source, not automatically to changed supplier CAM files.

### Critical geometry and mechanics

The table uses **unit-board top-view coordinates**, X right, Y down, in millimeters. Transform into panel coordinates when necessary.

| Feature | Expected geometry / check |
|---|---|
| Finished unit | 30.00 × 34.00 mm; two layers; nominal 1.60 mm FR4; 1 oz copper per side; ENIG, green mask |
| Acoustic opening | **(14.68, 23.00), Ø0.80 NPTH**; separate unplated drill; no plating, fill, tenting, solder, copper disk, or obstruction |
| Acoustic ground copper/mask annulus | Inner radius **0.60 mm**, outer **1.04 mm**; preserve the actual hollow exported geometry, electrical ground connection and clearance to the Ø0.80 hole |
| Ground paste pattern | **Six sectors**, inner radius **0.62 mm**, outer **1.00 mm**; no paste in the sound opening or conversion to a solid disk; compare the actual F.Paste data |
| Four signal pads/apertures | Preserve source SMD-pad and paste geometry, without an unreviewed global paste shrink |
| Datum A / H1 | (4.00, 25.00), Ø2.00 NPTH |
| Datum B / H2 | (26.00, 25.00), horizontal **3.00 × 2.00 NPTH slot**; ensure slot routing survives CAM, not substituted by an ordinary round hole |
| Clamp H3/H4 | (4.00, 30.00), (26.00, 30.00), Ø2.40 NPTH |
| Bottom support patches | H3/H4 underside annular patches R1.50–2.50; third support disk Ø3.00 at (15.00, 17.00); no bottom components or protruding solder/rail burrs at bearing regions |
| Connector footprint | J1 RJHSE-5380, hand fitted later; retain PTH sizes/spacing, shell holes, mounting features and mouth toward top edge |
| Ordinary vias | Six in the D1 source; distinguish these plated vias from NPTH acoustic/locator/clamp features |

Inspect all layers near MK1 and the acoustic hole at useful magnification. Check the narrow annular ground bridge remains connected and that mask/paste compensation has not closed the hole. Source custom pads include unnumbered graphical/paste features; do not count them as extra mounted components.

Mechanical precision matters for localization. Verify the **relative positions** of aperture, round locator and relief slot, not just the outline. Ordinary PCB hole tolerances do not guarantee an exact microphone phase center; factory aperture/package placement, fixture survey and acoustic calibration remain distinct. Reject scaling/mirroring or unexplained datum changes, but do not invent a micron-level tolerance the order never specified.

Panelization: supplier-added rails should be at least 5 mm, with three asymmetric global fiducials and the specified edge clearance. Preserve the unit's local optical targets. Review routing/tab positions, cutter access and support; tabs, burrs and bending loads must not damage the microphone, acoustic hole, locator slot or support areas. Supported routed depaneling was requested, with removal of boards/rails before delivery. If only V-scoring or unsupported snapping is proposed, flag it for supplier clarification. Controller-specific antenna instructions in shared panel notes do not apply to this module.

## Assembly and orientation checks

There are **seven SMT placements per board**: MK1, C1–C3, R1–R3. Eight assemblies need eight of each placement; procurement quantities may be larger due to attrition. **J1 is intentionally excluded from SMT** and will be hand soldered. Fiducials, mounting holes, support features and test contacts are not missing BOM parts. No bottom components are populated.

| Ref | Exact part / supplier code | Corrected CPL X, Y, rotation; Top |
|---|---|---|
| C1 | 100 nF, CL05B104KO5NNNC / C1525 | 12.9, -20.2, 90° |
| C2 | 1 µF, CL05A105KA5NQNC / C52923 | 14.4, -20.2, 90° |
| C3 | 4.7 nF, CC0603KRX7R0BB472 / C115052 | 4.0, -19.5, 0° |
| MK1 | **IM73D122V01XTMA1 / C5563886** | **13.870064, -23.0, 90°** |
| R1 | 100 kΩ, 0402WGF1003TCE / C25741 | 9.7, -24.36, 270° |
| R2 | 33 Ω, 0402WGF330JTCE / C25105 | 9.5, -22.15, 180° |
| R3 | 1 MΩ, 0402WGF1004TCE / C26083 | 4.0, -21.0, 0° |

CPL Y is negated from the KiCad board coordinates. **MK1's supplier pick/place datum is not the CAD body center** `(14,23)` and is not the acoustic opening `(14.68,23)`. The corrected translation/rotation is intentional; do not apply it twice or restore the raw export. Supplier-final coordinates can use a different panel origin or angle convention, so verify physical numbered-pad alignment after accounting for that convention.

MK1 pin map is **1 DATA, 2 VDD, 3 CLOCK, 4 LR, 5 GND**. Released CAD signal-pad centers are:

| Pin | Unit-board position (mm) |
|---|---|
| 1 | (12.50, 22.15) |
| 2 | (13.20, 22.15) |
| 3 | (12.50, 23.85) |
| 4 | (13.20, 23.85) |

Pin 1 should agree with the CAD **upper-left** marker in the unit top view. Ground is the hollow ring at the sound-port end. Check the supplier's exact package and pin numbering, not just a similarly shaped rectangle or text orientation. The prior numerical fit matches numbered pins 1–4; pin 5's polygon was excluded from the origin fit. That fit is a coordinate check, not a claim of physical assembly accuracy.

The package's acoustic axis is offset **0.68 mm to the right of the CAD body center** in this orientation. The previous mapped supplier ring center was approximately `(14.680070, 23.000127)`, agreeing numerically with the PCB aperture. The opaque top model cannot prove the hidden physical port is aligned. Check numbered pads plus package-drawing geometry, bottom fabrication hole and supplier placement data. If the final model/library geometry disagrees, obtain the supplier's actual placement datum and package orientation; do not guess an offset from a 3D picture.

Review each passive's package size, body center, axis and both end contacts against copper. All these C/R parts are nonpolar; 180° rotations alone are not electrical defects. Check every repeated panel unit after panel transforms; correctness of one instance does not establish the others.

## MEMS process acceptance

The assembler previously flagged MK1 as difficult to process and subject to advanced-option review. An “advanced review finished” label alone does not show which custom requirements were accepted. Inspect its disposition and any correspondence.

The release requests a **100 µm stencil**, supplied custom annular sectors without automatic global shrink, and paste-transfer/process review. This is a project process choice needing assembler acceptance; do not imply that the datasheet alone mandates our exact stencil thickness. The datasheet allows footprint adaptations for fabrication rules and recommends a Ø0.80 mm PCB sound port; see sections 5 and 7, including Figures 13/15 and Table 10.

Check explicitly:

- No board washing, solvent ingress, ultrasonic cleaning or air blasts into the acoustic port. Use an appropriate no-clean assembly process.
- No vacuum pickup through, or nozzle contact with, the acoustic aperture; avoid excessive placement force.
- Keep particles, flux and adhesive out of the port. Protect it during cutting/system assembly with a suitable temporary method and remove protection before use; no permanent sealing tape or blocked aperture on delivery.
- A supported reflow profile compatible with the microphone, solder paste and other parts. Table 10 gives lead-free peak 260°C +0/-5°C, time above 217°C 60–150 s, and other ramp/dwell limits; read the full table rather than substituting a generic profile. The release plans one SMT reflow cycle. Datasheet reliability qualification mentions three cycles, which is not permission to silently add assembly/rework cycles.
- Supported low-stress depaneling, with no force or cutting debris at MK1 or locating features; top-only assembly and no populated underside.

If stencil/port/handling acceptance is absent from accessible production files, report it as **unverified process acceptance**, not as an observed fabrication defect. Provide the precise question and attachment needed to resolve it. Do not claim that the prototype's functional timing or acoustic performance has been verified by a manufacturing review.

## Evidence and final deliverable

Use a dated folder such as `review/microphone-production-2026-10-09/` in the project. Keep downloaded original uploads, supplier final files, extraction directories, screenshots and comparisons distinctly labeled. Record file hashes and screenshot associations before making a recommendation.

At minimum save: current order/item identity and status; final top/bottom fabrication overview; closeups of acoustic hole and paste ring; panel/depaneled outline and locator slot; MK1 pin-1/port alignment evidence; all six passive placements; BOM part matches; process parameters and advanced-review/remark details.

Write a concise report with **pass / correction required / unverified** for each critical check, exact affected layer/unit/coordinate, and the matching evidence. State whether fabrication and placement can be recommended independently, and list any supplier questions. Record explicitly that no confirmation/payment/production release was performed. If authorized later, approve only the exact reviewed file set and preserve the confirmation evidence.

Save the report and evidence in git and the private remote when appropriate, without committing session cookies, authentication links/tokens or card data. Close JLCONE at the end. The completed handoff should let the user decide on production approval without repeating the inspection.

## Temporary-storage caveat discovered during this handoff

The current s3fs mount stages files in `/tmp` and reserves 10% free space there. If `/mnt/agent` returns ENOSPC while the root disk has room, check `/tmp` usage. Delete disposable temporary outputs safely; do not wipe `/tmp` wholesale because the active project checkout is currently `/tmp/phasedarray-git` and other agents may be running jobs there. Keep final review evidence in the project/private remote or persistent storage.
