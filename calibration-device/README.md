# Wireless acoustic calibration source

**A3** is the current redesign: an ESP32-C3 calibration speaker with Wi-Fi/Bluetooth LE, USB-C charging and a protected, removable 350 mAh LiPo pack. The PCB is 33 × 48 mm with SMT assembly on one face. Its three-piece printed case is approximately 41.3 × 62.1 × 26.6 mm and uses two ordinary M2 screws and nuts.

**This is prototype CAD.** A3 has passed PCB rule checks in both tools and the final PCB-to-case geometry checks. Supplier placement conventions and assembly-process acceptance still require review before a PCBA order. Streaming firmware and the host sender remain to be implemented. The intended live audio includes fresh arbitrary sounds and spoken instructions. Ordinary Bluetooth Classic speaker pairing is unavailable; use custom Wi-Fi or BLE software.

- [A3 electronics](revisions/A3/README.md): schematic, PCB, exact components, cost study, battery sourcing and qualification instructions.
- [A3 printed enclosure](enclosure-A3/README.md): FreeCAD, STEP, STL, ordinary hardware, battery fitting and assembly.
- [Preserved A2 electronics](revisions/A2/README.md) and [A2 enclosure](enclosure-A2/README.md): nRF52832/custom BLE, specified high-drain CR2032R, 33 × 40 mm board and 37 × 48.5 × 16.85 mm case.
- [A1 archive](revisions/A1/README.md) and [archive errata](revisions/A1/ERRATA.txt): piezo-source predecessor.

The A3 source uses a MAX98357A amplifier and a 15 mm dynamic speaker in an independent sealed chamber. Initial firmware must enforce the documented audio and radio limits. Closed-case speech at 1 m, 3–10 kHz output, radio streaming, battery current, charging and thermal behavior require physical qualification.

The A3 schematic/PCB viewer uses **port 8346**; its case preview uses **8347**. The preserved A2 viewers remain on 8344/8345. The separate [v7 long-05 microphone-array fixture](../mechanical/optimized-fixtures-v7/README.md) uses 8343. These scoped previews listen on 0.0.0.0; public gateway access depends on the port being open in the agent interface.

Use `revisions/A3/` for current electronics. The root `hardware`, `generator`, `docs`, `exports` and `review` directories preserve A1 work. Do not overwrite older revisions when editing A3.
