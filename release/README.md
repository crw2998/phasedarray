# NFC array controller E2 / microphone module D1

Superseding prototype revision of selected layout B. The preserved E1/D package remains unchanged. No manufacturing order has been placed.

- `manufacturing/controller-E2-D1-prototype.zip` and `module-E2-D1-prototype.zip` contain production Gerbers, separate plated/NPTH drills, BOM, placements, assembly drawings and process notes. One eight-channel array uses one 90 × 94 mm four-layer controller and eight 30 × 34 mm two-layer modules.
- `native/controller/` and `native/module/` contain matching kicad-rs schematic and PCB projects, with schematic PDFs. Open `mic-controller.kicad_sch` or `mic-module.kicad_sch`. These native schematics require the compatible kicad-rs build; their version headers were not changed to impersonate KiCad 9 files.
- `kicad9-pcb/` contains editable KiCad 9 PCB projects, exact used-footprint caches and strict fabrication rules. Keep `footprints/` and `symbols/` beside the projects. Generic footprint updates can undo reviewed manufacturer-pattern corrections.
- `review/REVIEW.md` explains the accepted Fable findings, corrections and remaining qualifications. `review/PROBE-ACCESS.md` identifies scope access and measurement limitations. `review/BENCH-ACCEPTANCE.md` specifies the prototype tests. Final source, connectivity, tolerance, placement and export evidence is included under `review/`.
- `release.json` identifies the independently audited boards; `SHA256.json` covers package contents.

This revision improves ordinary-via clearance from exposed lands, power copper and fused-TVS topology. It adds local, unpasted probe contacts and short ground access, removes the module DATA probe spur, and streamlines the SD clock tuning. Fixture datums, acoustic aperture, microphone placement and antenna rule areas are preserved.

Both boards pass strict official DRC with zero violations and zero unconnected items. Schematic ERC, source/BOM/placement comparisons and independent production-file comparisons pass. Native ground-island checks find no stranded pads on either board. Controller native quick checking terminated before producing a report, so no native quick or full-DRC pass is claimed for E2. The module checker has previously documented custom-annulus false positives; its retained annulus is checked against actual copper and official exports.

Fabrication uses the specified stackup and assembly process. Supplier CAM, coated-impedance calculation/coupons, panel rails/global fiducials and assembly orientation/process review precede an order. Preserve MEMS handling, the microphone aperture, measured BMP390 solder standoff, ESP paste windows and the final antenna clearance.

Prototype operation assumes a regulated USB-C source advertising at least 1.5 A, the documented 0.85 A aggregate 3V3 allocation, and internal microphone harnesses shorter than 20 cm. The added contacts allow practical debugging; they do not establish timing, probe-load, thermal, RF or acoustic performance. Sparse microphone population is supported by the architecture but still needs target-firmware validation. Mounting provides repeatable datum references and later metrology, not an unmeasured guarantee of exact acoustic phase-center positions.
