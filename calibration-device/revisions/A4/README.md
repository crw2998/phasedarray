# A4 rechargeable calibration speaker

A4 is the prototype design using JLC's protected **FLYOUNG FLY.502728.390 / C5154896** 390 mAh pouch battery, an ESP32-C3, USB-C charging and a 15 mm dynamic speaker. It supports the intended custom Wi-Fi/Bluetooth LE streaming architecture; streaming firmware and the host sender are not yet implemented.

The PCB is **33 × 48 × 1.6 mm**, four layers, with SMT parts on one face. The matching three-piece case is **43.7 × 65.1 × 26.6 mm**, about **24 g PETG**, and uses two ordinary M2 screws and nuts. A3 remains preserved.

## Parts and cost

**17 of 29 SMT part types match the manufactured E7 controller/D2 microphone BOMs**, covering **52 of 65 SMT placements**. This includes the USB-C connector, ESD array, green LED and most resistors/capacitors. The two essential precision resistor values and new functional ICs are retained. The comparison checks exact manufacturer numbers and JLC codes; it does not claim an account inventory balance.

The model estimates approximately **$71.99 / $26.67 / $13.67 each at 2 / 10 / 100 devices**, including SMT components, modeled Standard assembly services, battery/PH materials and separately sourced speaker/NTC. These are not delivered quotes: PCB fabrication, manual crimp/shell soldering/NTC/speaker/case work, shipping and tax are excluded. The saved stock snapshot covers prototype quantities but not 100 batteries. See [cost and inventory evidence](cost/README.md).

## Review and files

- [Schematic PDF](exports/schematic-inventory-review.pdf) and [source project](hardware/cal-source-a4.kicad_sch).
- [PCB](hardware/cal-source-a4.kicad_pcb), [layout/footprint details](docs/pcb-layout.md), [style corrections](review/STYLE-FIXES.md) and [independent integration review](review/PARENT-REVIEW.md).
- [CAD review ZIP](calibration-source-A4-cad-review.zip): electronics, sourcing, calculations, checks and bare-PCB fabrication files.
- [Printable enclosure, materials and assembly](../../enclosure-A4/README.md).
- [Battery and PH termination](battery/README.md), [electrical bring-up](docs/assembly-and-bringup.md) and [firmware contract](docs/firmware-interface.md).

The final schematic passes both ERC engines with zero errors/warnings. The final PCB passes Rust and native KiCad DRC with zero errors/warnings/opens, exact pad/net/library checks, actual filled USB reference checks and drill-to-paste checks. No warning waivers are used. The checked source board hash is recorded in `review/parent-audit.json` and the fabrication manifest.

The PCB/schematic viewer uses **port 8348**; the enclosure preview uses **8349**. Both listen on 0.0.0.0. The preserved A3 viewers remain on 8346/8347.

## Before ordering or use

This is **prototype CAD, not a supplier-approved PCBA order package**. Supplier placement origins/rotations, the assembled preview and the manual battery/crimp/NTC/shell-tab process still require review. The factory battery has tinned wires, not a JST plug; the completed harness must use qualified PH contacts, bare-strand crimps and verified polarity. Never put the cell through reflow or board cleaning.

The 390 mA pack requires the documented restricted radio/audio operating window. Unrestricted high-power Wi-Fi is outside it. First full RF calibration requires a qualifying USB source, and battery operation, charging compatibility, shutdown, ADC accuracy, thermal behavior, USB/RF operation and speech/3–10 kHz output must be measured. No functioning firmware or physical test pass is claimed. Read [the independent paper review](cost/final-paper-review.md) before increasing any operating limits.
