# A3 rechargeable calibration speaker

A3 uses an ESP32-C3, USB-C charging and a protected, removable 350 mAh pouch pack. It replaces A2's coin cell and nRF52832. A2 and its case are preserved.

The schematic, routed PCB and matching case have completed independent review. Rust and native KiCad report zero schematic or PCB errors and warnings, with zero open PCB connections. Project-local symbol and footprint libraries match the reviewed design. The case passes 2,994 live geometry checks against the final PCB. This is checked prototype CAD; supplier placement conventions and assembly-process acceptance remain to be reviewed before a PCBA order.

## Hardware

- ESP32-C3-MINI-1-N4: Wi-Fi, Bluetooth LE and native USB programming/debug.
- MAX98357A I2S amplifier and a case-mounted 15 mm PUI speaker.
- Adafruit 4237 protected LiPo pack, connected through JST-PH; no loose-cell assembly.
- BQ24072T power-path charger with a separately fitted cell-contact temperature sensor.
- TPS631000 3.3 V converter, system undervoltage cutoff and hardware amplifier mute.
- Four-layer 33 × 48 mm PCB with purchased SMT parts on the bottom side.

Live arbitrary audio is the intended use. This hardware revision does not include a working streaming receiver or sender. It requires custom Wi-Fi or Bluetooth LE software; ordinary Bluetooth Classic speaker pairing is unavailable. See [firmware-interface.md](docs/firmware-interface.md) for GPIO, clock, buffering and output-limit requirements.

## Files

- [CAD-review ZIP](calibration-source-A3-cad-review.zip), including source, checks and bare-PCB Gerbers/drills. This is not a PCBA order ZIP.
- [Root schematic](hardware/cal-source-a3.kicad_sch), [PCB](hardware/cal-source-a3.kicad_pcb) and [project](hardware/cal-source-a3.kicad_pro).
- [Circuit rationale](docs/circuit.md), [layout notes](docs/pcb-layout.md) and [assembly/bring-up](docs/assembly-and-bringup.md).
- [Exact component BOM](exports/bom.csv), [component cost study](cost/README.md) and [battery sourcing](battery/README.md).
- [Printable case](../../enclosure-A3/README.md), including native FreeCAD, STEP and STL files.
- [Independent integration review](review/PARENT-REVIEW.md) and machine-readable checks in `review/`.

The saved schematic and board are authoritative. Generator and layout scripts record how the design was developed; do not regenerate over an edited project. Fresh schematic generation uses new UUIDs and must be checked in a separate directory.

## Cost and qualification

The dated component model has 60 SMT placements and 30 distinct MPNs. For two units, components and Standard assembly services total about $67 per unit, with another $10.23 for the battery, temperature sensor and speaker. PCB fabrication, shipping, tax, the printed case and hand fitting are additional. This is a planning model, not an order quote. Economic assembly is cheaper but its published reflow profile requires explicit compatibility review with the ESP32 module.

Bench qualification remains necessary for battery current, charger temperature trips, controlled shutdown, USB, radio throughput, speaker inductance/PWM heating, sound level and frequency response in the closed case. The speaker's specified impedance does not establish the amplifier's required minimum coil inductance. Start with the documented conservative audio limiter and RF power settings.
