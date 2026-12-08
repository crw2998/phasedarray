# E7 controller final fabrication CAM review — 16 October 2026

Recommendation: the downloaded fabrication artwork has no identified electrical or mechanical blocker. Keep supplier confirmation pending until the separate placement/DFM review is complete. The final plug artwork explicitly selects all twelve ESP thermal holes, so their treatment is not a fresh approval blocker. No production confirmation was performed. No source board, BOM, CPL or fabrication release was changed.

## Provenance and methods

Reviewed `../supplier/controller-production-Y4.zip` for controller Y4-6756809A, PCBA SMT026100864536, parent W2026100905412200. ZIP and nested ODB TGZ were extracted with member-path and link checks. The supplier's two archived input ZIPs are byte-identical to one another; the 16 fabrication entries compared with `jlcpcb/E7-D1/controller/fabrication` match exactly. See `supplier-input-comparison.json` and `supplier-order-parameters.json` for hashes and supplier parameters.

Reused the independent RS-274X, ODB++ and Excellon geometry readers from `review/microphone-production-2026-10-09/tools/camgeo.py`, with Shapely 2.2.0. Gerber geometry is interpreted and painted according to polarity; unsupported geometry constructs fail. Final Gerber panel coordinates are translated (-5,-94) mm; ODB edit coordinates (0,-94) mm, to match submitted top-left / negative-Y coordinates. Unit dimensions are 90 × 94 mm; panel is 100 × 94 mm with 5 mm side rails and one unit. This is not a claim that all process decisions are represented in Gerbers.

## Electrical connectivity

`connectivity.json` contains independent connectivity results for submitted Gerbers, final CAM Gerbers and final ODB edit artwork. All three pass: 683 pad/layer observations, 87 populated nets, zero pads without copper, zero open nets, zero shorts. Source X2 attributes provide pin-to-net intent; actual connections derive from painted copper islands on all four layers joined only through plated-hole barrels. This does not depend on KiCad's DRC or its pad-shape interpretation.

Top and bottom copper have the same island counts before/after CAM (241 / 134). Each final internal plane is one connected island. Source internal layers additionally contain isolated unused plated-pad lands; CAM removes these while retaining the connected ground plane. Routine CAM edits include enlarged tooling traces/pads, removed unused internal lands, enlarged clearances, edge pullback, mask expansion and silk clipping. Gerber-versus-ODB geometric area differences are small (0.03–0.32 mm² per copper layer) and the two representations yield identical connectivity. Exact numeric differences are retained in `layer-comparison.json` rather than hidden by a byte-equality claim.

## USB, SD and impedance

The four-layer order is correct: tl / l2 / l3 / bl. Supplier JSON explicitly retains the submitted finished widths/spacings and ±10% targets:

| Region | Finished width / spacing | Target | Supplier calculated |
|---|---|---|---|
| Top USB, L1 over L2 | 7.2 / 42.8 mil | 90 Ω differential | 90.49 Ω |
| Bottom USB, L4 over L3 | 6.9 / 15.37 mil | 90 Ω differential | 89.67 Ω |
| Top SD, L1 over L2 | 6 mil | 50 Ω single ended | 49.73 Ω |
| Bottom SD, L4 over L3 | 6 mil | 50 Ω single ended | 49.73 Ω |

Models are coated microstrip / edge-coupled coated microstrip, not coplanar. The actual CAM tooling widths are about 1.48 mil larger than nominal (top USB ~0.22057 mm, bottom USB ~0.21295 mm, SD ~0.19009 mm). This is consistent with etch compensation; the finished-geometry impedance table is unchanged. Do not feed the compensated tooling dimensions into a calculator and infer that the intended finished impedance was changed.

All six top USB_DP / USB_DN track segments, including their diagonal main run and launches, remain directly above L2 ground: no centerline or 0.10 mm-wide reference strip leaves the plane. The old problematic nearby-via interruption is absent here. Seven probes between the main parallel diagonals contain no intervening top copper in either input or final CAM (`USB-between-pair-probes.json`). The long-run intended ground-pour exclusion remains visibly intact (`usb-comparison.png`).

The bottom USB runs and SD routes have local reference-plane antipads at layer transitions / other isolated via clearances; this is not an entirely uninterrupted plane beneath every millimeter of every route. `impedance-track-measurements.json` exposes these rather than suppressing them. Main uniform runs and short launches must not be represented as an exact full-route field-solved impedance. Both final ground layers remain continuous overall; no plane split is introduced.

The proprietary `.ddw` job includes strings `3313 RC57% 4.2mil` twice, `NP-155F`, `1.3mm H/HOZ 含铜`, and outer `1oz`. These suggest symmetric ~0.10668 mm outer dielectrics around a 1.3 mm half-ounce-copper core. This association is an inference from serialized records, not a fully decoded stackup drawing. The ODB stackups directory is empty. Supplier calculated impedances above are explicit data, not our independently reconstructed material model. Actual production impedance still depends on the manufacturer's stackup/process and testing.

## Mechanics and drill data

All 502 source holes/slots have matching CAM features; maximum coordinate discrepancy is 0.000204 mm (export rounding). Finished sizes and plating classifications match for all ordinary component holes, NPTHs, four 3.2 mm mounting holes and four USB shield slots. The antenna edge notch remains in the unit profile. USB slots retain 0.6 mm finished width and original 0.8 / 1.1 mm centerline lengths.

The 32 × 0.5 mm source plated stitching holes around mounting pads use CAM tool 24, with 0.65 mm physical drill and an invalid negative finished-size metadata field. This is consistent with a 0.15 mm plating allowance, but the final 0.5 mm finish cannot be proved from that field. These are grounding/stitching holes, not connector-fit or precision locating holes; this metadata ambiguity is not a reason on its own to reject the design. See corrected direct-tool-number mapping in `holes.json`, `drill-finish-unknown.json`, and `drill-fixup.py`; no apparent 0.6 mm substitution should be inferred by selecting an unrelated tool with a similar drill size.

## ESP exposed pad, masks, paste, sensor

All twelve 0.20 mm ESP U5 thermal holes remain present and are classified as vias. Their bottom mask stays closed. The continuous top EP mask opening grows from 3.900 to approximately 3.925 mm square; it is not converted into isolated PCB copper/mask lands. The order JSON says resin plugged vias (`过孔塞树脂`), and prior order UI records specify **Epoxy Filled & Capped**. A focused follow-up verified **all twelve U5 thermal-hole coordinates in both the final ODB `sk` via-plug layer and its corresponding CAM Gerber** (356 total selected via features). JLC's [official service definition](https://jlcpcb.com/help/article/pcb-via-covering) explicitly describes this service as resin filling followed by copper plating. These facts together establish the intended filled/capped process for these particular holes; no additional supplier hold is warranted on this point. Physical process quality remains normal supplier QC, as with other manufacturing specifications. See `thermal-via-plug-selection.json` and `plug-check.py`.

The ODB `gtp` layer contains nine ~0.9 mm square U5 central paste windows: 7.290 mm² total, ~47.93% of the 3.9 mm EP area. This is a reasonable divided pattern, not a solid flooded aperture. Under the current October 12 V2 clarification, JLC may select its own suitable ESP stencil and paste process; we should not reject their process merely for differing from these imported reference windows. ODB `gtp` is not proof that this is the actual final stencil manufacturing artwork or its thickness.

U24 BMP388 retains ten isolated peripheral paste deposits, empty center, and full copper-pad mask exposure on all ten pins. No source pad is missing. Package-side vent protection, no-wash, solder height and reflow suitability are assembly-process requirements, not provable from Gerbers. Placement/polarity requires its own review.

Four J1 USB ground-pad edges have very small local CAM reshaping (roughly 0.001 mm² each inside a pad inset); the pads remain fully connected and no lost pin is detected. J1 shield slots exist, but completion of their solder joints after reflow cannot be established from PCB artwork. This remains a scope check against the October 12 V2 assembly clarification.

## Limits and action

No circuit/placement revision is recommended on the basis of this CAM review. Before a later approval: complete all-component placement review, resolve any supplier DFM exceptions and confirm J1 shield-tab solder service. ESP thermal-via filled/capped selection has been checked and requires no fresh clarification. Do not conflate controller requirements with the microphone order's former stencil/panelization requests. CAM approval is not functional validation; timing, USB/SD signal integrity, power and sensors still require prototype measurements.

Reproduce with workspace UV cache and Shapely: `uv run --offline --no-project --with shapely python review/controller-final-2026-10-16/cam/audit.py`, then `detail.py`, `drill-fixup.py`, and `paste-check.py`. The fixup is required because generic diameter matching cannot disambiguate different tool numbers of the same drill diameter. `detail.py` also uses the system Pillow package. No audit process is intended to remain running after completion.
