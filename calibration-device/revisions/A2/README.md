# A2 live BLE acoustic calibration source

A2 replaces A1's resonant alarm piezo with a 15 mm dynamic speaker, a digital class-D amplifier and a buffered 3.2 V supply. It is intended to play arbitrary live audio, including spoken instructions at 1 m in a quiet room, from a custom BLE sender. Cached sounds remain optional. The array's microphone capture rate remains 48 kHz.

The electronics use one **Murata CR2032R high-drain cell**, a Raytac nRF52832 module, TPS63900 buck-boost converter, MAX98360A amplifier and PUI AS01508MR-6-R speaker. An ordinary CR2032 is not an interchangeable qualified supply. The PCB is 33 × 40 × 1.6 mm; the speaker is fitted into the matching printed enclosure and connected with two short wires.

This is prototype hardware CAD. The BLE firmware and host sender have **not** been implemented. Live-stream continuity, battery operating window and speech intelligibility in the finished enclosure require prototype qualification before this can be called a working calibration appliance. The speaker's manufacturer SPL measurement uses a large standard baffle; the compact case is a different acoustic condition.

The completed CAD review found zero electrical/copper errors and zero open connections in both kicad-rs and native KiCad 9.0.2. The full netlists and all placed pad geometries agree. [Parent review](review/PARENT-REVIEW.txt) documents checks and remaining warnings, including one small probe-label height warning. The matching enclosure passes 1,102 checks against the actual board poses and drills.

[Download the CAD review ZIP](calibration-source-A2-cad-review.zip). It includes source CAD, selected parts, calculations, drawings and a physically equivalent KiCad9 check copy. The enclosure print ZIP is separate under `../../enclosure-A2/`.

## Files

- [Root schematic](hardware/cal-source-a2.kicad_sch), with power, radio and audio child sheets.
- [Placed/routed PCB](hardware/cal-source-a2.kicad_pcb) and [project](hardware/cal-source-a2.kicad_pro). The final persisted PCB is the placement and routing authority.
- [Firmware and live-stream contract](docs/firmware-interface.md).
- [Power and acoustic operating window](docs/operating-window.md), with [calculated scenarios](docs/power-spl-scenarios.csv).
- [Primary sources and footprint decisions](docs/sources-and-footprints.md).
- [Assembly and qualification](docs/assembly-and-bringup.md).
- [Reproduction and validation](docs/reproduction.md).

Final check reports, renders and artifact hashes belong in `review/` and `exports/`. Read the final reports for the actual pass/fail state; this document does not substitute for them. The parent project retains A1 at `../A1/`, associated with commit `bda5de6`.

## Physical integration

The front-facing speaker and rear acoustic cup are centered at PCB coordinate **(15, 29) mm**. A front component-free, open-hole-free circle of diameter **22.4 mm** reserves the speaker, seal and case tolerance envelope. Masked traces can cross that region. The PCB itself forms the rear baffle; an air leak through an opening or inadequately sealed via can change the response.

Use the matching A2 enclosure and gasket instructions, rather than operating the loose speaker as the claimed speech configuration. The battery holder, cell and reservoirs are on the back. S1 at (3, 35.3) mm is rotated 270° so its actuator faces outward. The full-width antenna exclusion at the opposite end applies on every copper layer and to nearby metal in the assembled case.

Switch S1 **OFF between sessions**. The output reservoir's specified leakage is material even when the radio sleeps; long standby life is not established.
