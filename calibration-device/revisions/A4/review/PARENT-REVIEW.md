# A4 independent integration review

The reviewed prototype PCB is SHA256 `e0d8cfe03349d48329ad107184ae1a56eef000d57e7be99f2e7fc30bf7020826`. This review covers the circuit, exact procurement identities, schematic presentation, PCB geometry and manufacturing exports, and its matching printable enclosure. Supplier PCBA acceptance, streaming firmware and physical performance remain separate gates.

## Circuit and inventory

The final BOM contains 65 SMT placements across 29 exact part identities, plus the separately fitted battery, thermistor and speaker. Literal manufacturer-number and JLC-code comparison confirms 17 shared SMT types and 52 shared placements against the manufactured E7/D2 BOMs. We retained single 2.94k ISET and 560k feedback resistors rather than introducing fragile composite precision networks. The new functional ICs address this device's different power and audio requirements.

Independent pin/topology checks and a fresh generator run reproduce all 95 physical components, 274 logical pin nodes and 66 complete net partitions. The offboard BT1 battery is explicitly wired to J2, present in procurement and excluded from PCB/position files. Its archived datasheet link resolves correctly. The two stale shutdown/temperature checker entry points were corrected to assert actual source values and topology; deliberate stale-value and broken-topology controls are rejected.

Paper calculations support a conditional operating window: charge current 268.4–335.0 mA, ADC divider maximum 718.5 mV at 4.24 V, and the documented guarded shutdown/temperature limits. The capacitor screen uses SYS 4.51 V and rail 3.40 V corners, not nominal voltages; all selected capacitors pass that engineering screen. Manufacturer bias curves are typical, so these are not measured or guaranteed population bounds. The pack's 390 mA limit, charger/PCM voltage compatibility, RF startup and audio allocations require the stated prototype tests. No firmware has been implemented.

## Schematics and libraries

All six native PDF pages were inspected. They use A3 landscape with content inside the page and clear of the title block. BT1 fields are beside the battery, sourcing metadata is hidden, hierarchical ports terminate at real circuit nodes, and U7/R21/SD follows an actual left-to-right wire path. The final regulator note states the real 10.4 µF effective output-capacitance requirement rather than a drafting instruction.

Both fresh and frozen schematics pass native and Rust ERC with zero violations. Native comparison checks all 95 PCB footprints against their libraries. J1/U1 pad-drift controls and an isolated symbol-pin-length control demonstrate that real library drift is detected. These deliberate failures occur only in temporary negative controls; no warning is accepted on the actual design.

Global rules, existing classes and warning exclusions remain unchanged from A3. One explicitly reviewed CC1 FineSignal class selects a 0.46 mm through via with a 0.20 mm drill and 0.15 mm clearance/track width, within unchanged fabrication minima. This is recorded exactly in the library-consistency check; arbitrary rule changes are rejected.

The HRO connector was checked against its primary drawing and the manufactured footprint. The installed system-library version had stale signal/slot geometry. The project uses the correct land centers and 0.6 × 1.4 / 0.6 × 1.7 mm shell slots. Four duplicate corner ground lands have rounded ends to clear the 0.65 mm locators; centers and full nominal envelopes are preserved. The courtyard follows the actual new row, rather than the stale system outline.

## PCB and style

Independent native readback matches all 301 physical pads, 190 Reference/Value visibility states and 681 copper items. The complete native-compatible physical AST contains 881 records matching the source, including drills, custom shapes, filled copper, stackup and tenting. The separately loaded native board has zero DRC violations and zero opens.

The final board has 567 segments and 114 vias, compared with 711 segments and 113 vias before this five-component ECO. Aggregate track length fell from 1260.856 to 1194.759 mm. Exact/reversed duplicates and zero-length segments are both zero. These are geometry metrics, not signal propagation measurements.

The review removed duplicate copper, the live C1 supply triangle, stale VBUS tails/via, the PGOOD probe loop and grid staircases. It rebuilt the USB-C sense fanout with short pad-axis launches and deliberate layer changes, and removed the power-feed cage that trapped C7's ground. C7 now has its own short plane return rather than sharing a thin feedback-sense return. Converter supply/sense approaches were aligned; short direct non-45° connections between offset lands were retained where they avoid extra bends. Four actual copper layers and actual silkscreen were inspected, distinguishing hidden-reference overlays from manufactured artwork.

Placement density is intentionally functional: radio/support parts at the antenna end, USB/charging in the middle and converter/audio below, with front acoustic/probe space reserved. Uniformly spreading the components would lengthen local loops. No broad repacking is warranted for this prototype. The remaining longer clock/control branches are identified in the layout report; the review does not claim a mathematically minimum routing solution.

TP6/TP9 moved beside the NTC circuit; TP27 moved beside TP28 and the amplifier capacitor. The old long probe spurs and their superseded vias were removed. These pairs now serve the measurements their labels promise. High-frequency regulator/module checks still belong at the local bypass capacitors. The case verifies access with the cover removed.

All 97 GND pads belong to one filled connected region. Every via is tented on both outer faces. Exact plated-drill-to-paste checking includes same-net apertures and all four USB shell slots: minimum gap is 0.221231 mm, with at least 0.13 mm annulus. Actual native filled-ground checks cover 4,920 samples under the USB main tracks and a wider ±0.7662 mm normal band, with no missing reference copper. Connector/ESD/resistor launches remain short nonuniform sections; this is a USB full-speed prototype, not an impedance certificate.

## Enclosure and release scope

The matching three-part PETG enclosure is 43.7 × 65.1 × 26.6 mm and uses ordinary M2 hardware. Its final live check binds every PCB pose, pad and drill, including the moved probes and the primary C1 maximum body dimensions of 1.20 × 0.70 × 0.70 mm. The four front-side USB shell solder domes are included. Printed STL topology/volume checks remain valid because the final printed meshes are byte-identical to the independently checked meshes. The case's separate rear cap seals the speaker chamber independently of PCB vias.

The release audit additionally requires a nonprovisional live case pass, matching exported hashes, browser/download checks, verified archive payloads and a manufacturing manifest tied to this exact board. Older pre-inventory checks are historical evidence, not current approvals.

Before a PCBA order, verify supplier CPL conventions/placement preview and acceptance of shell-tab soldering, PH crimping and manual battery/NTC/speaker operations. Confirm battery charging compatibility and shipping/process arrangements. Then implement the receiver/sender and perform the documented electrical, thermal, RF, acoustic and mechanical tests. Bare-PCB files and a CAD review archive do not constitute these approvals.
