# Phased array microphone hardware

**Current controller revision: [E6](review/controller-E6/README.md), for fresh impedance review after cancellation of the E4 controller order.** E6 also trims the USB protection-to-resistor ground pour while retaining a direct ESD ground bond. The D1 microphone boards and their separate order are unchanged. The corrected PCB viewer is on port 8334. E4/E5 source and supplier files remain preserved; use the [E6 controller review package](jlcpcb/E6-D1/README.md) for replacement-controller review.

The `cad/` directory holds editable controller and microphone-module projects. Revision tags `E1-D`, `E2-D1`, and `E3-D1` preserve the evolution; `main` is the reviewed E3/D1 prototype source. The source is native to [kicad-rs](https://github.com/cole-winstanley/kicad-rs). `cad/kicad9-pcb/` also contains converted KiCad 9 PCB projects. Keep `cad/footprints/` and `cad/symbols/` beside `cad/native/` so the project library tables resolve.

One eight-channel array uses one four-layer 90 × 94 mm controller and eight two-layer 30 × 34 mm microphone boards. The D1 microphone module has fixed precision mounting and acoustic datums. See `release/README.md`, the fabrication notes, and the review gates before ordering. Supplier CAM and assembly review plus bench qualification remain necessary.

The complete E3/D1 prototype manufacturing archive is stored at `/mnt/agent/research/nfc-array-localization/review/hardware-E3-D1-2026-09-30/release-E3-D1-2026-09-30-doc1.zip` (SHA-256 `df1bf01bae29dc82aed4de5ebd687901132b8ea7ad9c616fb132107482c57b26`). Generated Gerbers, drills, PDFs, and placement files live in that archive; this Git repository tracks the editable source, firmware, review documents, and reproducibility scripts.

`jlcpcb/E3-D1-handoff.zip` is the two-order JLCPCB upload bundle. Unzip it before uploading; use each board's own `jlc-gerbers.zip`, SMT BOM, and CPL. Read `jlcpcb/E3-D1/README.md` and resolve its part-matching/process-review items before checkout.

`firmware/` is the ESP32-S3 native four-DATA-line capture implementation and its host-side tests. On-target timing and full-array capture still require prototype validation.

`mechanical/prototype-fixture-v2/` contains the current FreeCAD prototype fixture for eight D1 modules and the E4 controller, with replaceable microphone cartridges, risers, cable anchors and keys. V1 remains in `mechanical/prototype-fixture-v1/` for reference. Print the v2 test coupon and station test base first; nominal CAD coordinates do not replace an assembled position survey.

[`analysis/narrowband-array/`](analysis/narrowband-array/README.md) provides a NumPy-only 3–10 kHz narrowband competing-lobe harness, analytical tests, and explicit population, frequency-bin and steering-search convergence checks. [`analysis/geometry-search/`](analysis/geometry-search/README.md) compares alternative acoustic-port geometries using the ordered boards and conservative 150 mm cable constraints. These are ideal upper-hemisphere assessments; the candidate coordinates still require a new fixture design, assembled metrology and acoustic qualification.
