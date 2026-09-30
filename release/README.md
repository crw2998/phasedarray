# NFC array controller E3 / microphone module D1

This release incorporates the approved straightening of the controller's `+1V8_MIC` supply trace shown in `/tmp/2.png`. The former zigzag is replaced with a direct 45-degree connection and vertical run, at 0.4 mm width. Controller PCB and schematic revision labels are E3. The E2/D1 and E1/D releases are preserved. No manufacturing order has been placed.

- `manufacturing/controller-E3-D1-prototype.zip` and `module-E3-D1-prototype.zip` are the supplier packages: Gerbers, separate plated/NPTH drills, BOM, placements, assembly/mechanical drawings and process notes.
- `native/` contains matching kicad-rs schematic/PCB projects and schematic PDFs.
- `kicad9-pcb/` contains true converted PCB projects and strict rules. Keep `footprints/` and `symbols/` beside the projects. Do not substitute generic manufacturer footprints or downgrade schematic version headers.
- `review/REVIEW.md`, `RELEASE-GATES.json`, `PROBE-ACCESS.md` and `BENCH-ACCEPTANCE.md` describe the final checks and prototype measurements. Historical E2 checks are separately identified under `review/prior-E2-release/`.
- `release.json` identifies the checked board hashes; `SHA256.json` covers package contents.

One eight-channel array uses one 90 × 94 mm four-layer controller and eight 30 × 34 mm two-layer microphone modules. Component placement, vias, antenna clearance, microphone apertures, locating datums and assembly population are unchanged from E2/D1.

Ready for prototype fabrication on the specified stackup and assembly process. Supplier CAM/impedance/panel/assembly review and the documented bench qualification remain required. Preserve MEMS handling, ESP thermal-hole/paste geometry, BMP390 standoff/vent/support requirements and enclosure antenna clearance. The operating assumptions remain a regulated USB-C source advertising at least 1.5 A, a 0.85 A aggregate 3V3 allocation, and microphone harnesses shorter than 20 cm.

Package documentation correction 1 fixes supplier-note revision and editable-project paths. All CAD, source PDFs, BOM/CPL and production Gerber/drill bytes are unchanged from the initial E3 release.
