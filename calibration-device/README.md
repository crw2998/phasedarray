# Wireless acoustic calibration source

The current design is **A2**, a compact custom-BLE speaker for live calibration sounds and spoken instructions. It uses one specified high-drain **Murata CR2032R**, a Raytac/nRF52832 radio module, a buffered 3.2 V supply, MAX98360 digital class-D amplifier and a 15 mm PUI dynamic speaker.

**This is prototype CAD.** Firmware and the host streaming application are specified, not implemented. Clear speech at 1 m, uninterrupted streaming and battery performance must be verified with the assembled device and its final enclosure. The hardware design supports live playback; cached clips are optional.

- [A2 electronics](revisions/A2/README.md): hierarchy, PCB, selected parts, calculations, review and software interface.
- [A2 printed enclosure](enclosure-A2/README.md): print files, seals, ordinary fasteners and assembly.
- [A1 archive](revisions/A1/README.md) and [archive errata](revisions/A1/ERRATA.txt): preserved piezo-source predecessor.

The A2 PCB is **33 × 40 mm**, with a replaceable coin cell and reservoir capacitors on the back. Its two-piece enclosure measures **37 × 48.5 × 16.85 mm** and closes with two ordinary M2 screws and nuts. The case includes a sealed rear chamber and an open front grille. It is part of the acoustic design.

The BLE link requires a small custom controller application. Audio is resampled to the device's hardware-clocked 31,250 samples/s; the microphone array continues capturing at 48 kHz. The proposed baseline transport is paced ADPCM with buffered I2S playback. Ordinary Bluetooth-speaker pairing and Wi-Fi are not provided.

Use the specified high-drain cell for qualification; generic CR2032 interchangeability and a fixed runtime are not established. Switch S1 off between sessions. The low-voltage supervisor gates the amplifier independently of firmware; deliberate restart and output-power limits remain software requirements. Keep the primary cell disconnected during soldering or external bench powering.

The current schematic/PCB viewer uses **port 8344**; the enclosure preview uses **8345**. Both are read-only views bound to 0.0.0.0. The separate low-cost microphone-array fixture is [v7 long-05](../mechanical/optimized-fixtures-v7/README.md), previewed on **8343**.

The root `hardware`, `generator`, `docs`, `exports` and `review` directories preserve A1 work. Use `revisions/A2/` for active electronics. The A1 archive erratum corrects an earlier interpretation of the switch actuator direction; its CAD is unchanged.
