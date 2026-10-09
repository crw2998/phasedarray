# Microphone D2: LR routing correction

D1 contains a real LR-to-GND short at the microphone ground annulus. D2 moves
the three ring-adjacent LR segments out and adds three short 45-degree/vertical
segments to maintain continuity. No component, pad, via or mechanical feature
moves. D1 and its uploaded files are preserved as historical evidence.

Upload `jlcpcb/module-D2/mic-module-D2-gerbers.zip` as the **complete replacement
microphone fabrication set** for order Y3-6756809A. It contains nine plotted
layers, separate PTH/NPTH drill files, a consistent Gerber job and replacement
instructions. It contains no controller data. The matching PCB is
`cad/kicad9-pcb/module-D2/mic-module.kicad_pcb`; the identical PCB plus unchanged
schematic are in `cad/native/module-D2/`. The existing `NFC MIC D` silk marking
is preserved. D2 is identified by the source directory and upload archive.

The BOM and **supplier-corrected** CPL in `jlcpcb/module-D2/` are byte-identical
to the reviewed assembly inputs. No placement adjustment is needed. In
particular, do not replace the corrected MK1 placement with the old raw CPL.

## Verification

- Official KiCad 9.0.2 strict DRC: zero violations and zero unconnected items.
- Diagnostic PCB with the ground ring redrawn as a full-width polygon: zero
  electrical/mechanical violations and zero unconnected items. Its one warning
  is the intentional difference from the production footprint library.
- Ordered Gerber copper geometry and plated-hole connectivity: seven nets,
  no shorts, no open nets and no pads without copper. The same audit identifies
  the original D1 LR/GND short, providing a regression control.
- An additional copper-dilation screen representing JLC's prior +0.015 mm
  conductor-width compensation also has no shorts or opens. This is a screen,
  not acceptance of unseen replacement CAM data.
- Second independent Gerber reader agrees within 0.0002 mm and independently
  separates MK1 LR and ground copper.
- Rerouted track-to-ring gap is 0.305008 mm in the plotted copper. The minimum
  for all LR copper, including the unchanged LR component pad, is 0.240923 mm.
- The ten unaffected production layers/drill files are geometrically identical
  to D1: bottom copper, both masks, both pastes, both silkscreens, outline and
  both drill files. Only front copper changes (LR routing and its zone refill).
- Exact footprint source blocks, all placements/pad nets, vias, layer setup,
  project rules and schematic are preserved. The acoustic opening and mounting
  datums are unchanged.

`independent-checks.json` and the two DRC reports provide the results;
`design-changes.json` lists every edited/added track. `top-copper-detail.png`
renders the corrected plotted copper. `tools/revise_module_d2.py`,
`tools/verify_module_d2.py` and `tools/package_module_d2.py` reproduce the work.
The verifier requires pcbnew, shapely and gerbonara and uses the independent
reader in `review/microphone-production-2026-10-09/tools/camgeo.py`.

The production ring remains the exact original stroked-circle footprint to
preserve copper/mask/paste geometry. Its DRC blind spot therefore still exists
for future edits. The exported-copper audit and diagnostic polygon check are
mandatory release checks for this footprint; ordinary DRC alone is inadequate.

## Supplier review still required

This replacement fixes the source copper short. It does not approve the D1 CAM
changes or release production. `REPLACEMENT-NOTES.txt` explicitly calls out:

- V-cut versus the required supported routed depaneling;
- preserving the four microphone solder-mask-defined signal openings;
- resolving the thin annular mask sliver left by hole-mask compensation;
- confirming custom paste/stencil and MEMS handling requirements.

See `review/microphone-production-2026-10-09/REPORT.md` for the original findings.
Request new production files and recheck them against D2 before confirmation.
No supplier message, upload, payment or production approval was performed here.
