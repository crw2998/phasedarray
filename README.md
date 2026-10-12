# Phased array microphone hardware

**Current controller revision: [E7](review/controller-E7/README.md), for fresh impedance review after cancellation of the E4 controller order.** E7 moves the two unrelated signal vias away from USB and verifies full trace-width ground reference coverage in CAD and actual Gerbers. F1/D1 moved left and down, with updated supplier-mapped placement coordinates. The revision includes the [full trace style cleanup](review/controller-E7/TRACE-STYLE.md). The public PCB viewer on port 8334 serves E7. E4/E5/E6 source and supplier files remain preserved; use the [E7 controller review package](jlcpcb/E7-D1/README.md). The D1 microphone board and its separate order are unchanged.

The earlier E6 centerline-only screen missed approximately 0.04 mm of clearance-void overlap at the USB_DN edge. The archived E6 source and ZIP retain that finding for traceability; E7 corrects it and adds a full-width reference guard to the release checks.

The `cad/` directory holds editable controller and microphone-module projects. Revision tags `E1-D`, `E2-D1`, and `E3-D1` preserve the evolution; `main` is the reviewed E3/D1 prototype source. The source is native to [kicad-rs](https://github.com/cole-winstanley/kicad-rs). `cad/kicad9-pcb/` also contains converted KiCad 9 PCB projects. Keep `cad/footprints/` and `cad/symbols/` beside `cad/native/` so the project library tables resolve.

One eight-channel array uses one four-layer 90 × 94 mm controller and eight two-layer 30 × 34 mm microphone boards. The D1 microphone module has fixed precision mounting and acoustic datums. See `release/README.md`, the fabrication notes, and the review gates before ordering. Supplier CAM and assembly review plus bench qualification remain necessary.

The complete E3/D1 prototype manufacturing archive is stored at `/mnt/agent/research/nfc-array-localization/review/hardware-E3-D1-2026-09-30/release-E3-D1-2026-09-30-doc1.zip` (SHA-256 `df1bf01bae29dc82aed4de5ebd687901132b8ea7ad9c616fb132107482c57b26`). Generated Gerbers, drills, PDFs, and placement files live in that archive; this Git repository tracks the editable source, firmware, review documents, and reproducibility scripts.

`jlcpcb/E3-D1-handoff.zip` is the two-order JLCPCB upload bundle. Unzip it before uploading; use each board's own `jlc-gerbers.zip`, SMT BOM, and CPL. Read `jlcpcb/E3-D1/README.md` and resolve its part-matching/process-review items before checkout.

`firmware/` is the ESP32-S3 native four-DATA-line capture implementation and its host-side tests. On-target timing and full-array capture still require prototype validation.

[`mechanical/optimized-fixtures-v6/`](mechanical/optimized-fixtures-v6/README.md) contains printable FreeCAD/STL/STEP fixtures for the optimized long-05 and mass-04 arrays using the current E7 controller and D2 microphones. Vertical towers sit on braces supported at both ends, with metal registration pins, cable routes and probe access. Each layout has a print package and assembly/survey instructions. Earlier fixture versions remain for reference; print the fit coupon and a test tower first, then measure the assembled aperture positions.

[`analysis/narrowband-array/`](analysis/narrowband-array/README.md) provides a NumPy-only 3–10 kHz narrowband competing-lobe harness, analytical tests, and explicit population, frequency-bin and steering-search convergence checks. [`analysis/geometry-search/`](analysis/geometry-search/README.md) compares alternative acoustic-port geometries using the ordered boards and conservative 150 mm cable constraints. These are ideal upper-hemisphere assessments; the long-05 and mass-04 coordinates now have v6 fixture CAD, while assembled metrology and acoustic qualification remain necessary.
