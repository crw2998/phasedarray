# Wireless acoustic calibration source

**A4** is the current prototype design: an ESP32-C3 calibration speaker with custom Wi-Fi/Bluetooth LE streaming, USB-C charging and JLC's protected FLYOUNG 390 mAh pouch battery. The PCB is 33 × 48 mm with SMT assembly on one face. Its three-piece printed case is 43.7 × 65.1 × 26.6 mm, about 24 g PETG, and uses two ordinary M2 screws and nuts.

A4 matches 17 of its 29 SMT part types to the manufactured E7/D2 boards, covering 52 of 65 placements. Both ERC/DRC engines report zero errors and warnings; PCB connectivity, footprints, filled reference copper and case fit are checked. Supplier placement/assembly acceptance, streaming firmware and physical electrical/RF/acoustic qualification remain pending. Ordinary Bluetooth Classic speaker pairing is unavailable; use custom Wi-Fi or BLE software.

- [A4 electronics and CAD package](revisions/A4/README.md): exact components, inventory reuse, cost, battery sourcing, schematics/PCB and qualification instructions.
- [A4 printable enclosure](enclosure-A4/README.md): FreeCAD/STEP/STL, ordinary hardware, battery preparation and assembly.
- [Preserved A3 electronics](revisions/A3/README.md) and [A3 enclosure](enclosure-A3/README.md): earlier ESP32 design with a separately sourced 350 mAh pack.
- [Preserved A2 electronics](revisions/A2/README.md) and [A2 enclosure](enclosure-A2/README.md): nRF52832/custom BLE and a specified high-drain CR2032R.
- [A1 archive](revisions/A1/README.md) and [archive errata](revisions/A1/ERRATA.txt): piezo predecessor.

The A4 PCB/schematic viewer uses **8348** and its case preview uses **8349**, listening on 0.0.0.0. Preserved A3 viewers use 8346/8347 and A2 uses 8344/8345. The separate [v7 long-05 microphone-array fixture](../mechanical/optimized-fixtures-v7/README.md) uses 8343.

The 390 mA battery requires the documented radio/audio limits and prototype measurements. Speech at 1 m and 3–10 kHz calibration output are design objectives, not measured results. Supplier CPL conventions and manual battery/PH/NTC/speaker/shell-tab processing must be reviewed before an assembly order.

Use `revisions/A4/` for current electronics. The root `hardware`, `generator`, `docs`, `exports` and `review` directories preserve A1 work. Keep older revisions intact.
