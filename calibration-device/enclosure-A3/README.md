# A3 rechargeable calibration speaker enclosure

This is the new case for the ESP32-C3, USB-C and protected 350 mAh pouch-cell revision. The current packaging is **41.3 × 62.1 × 26.6 mm**. It has three printable parts: a back shell, a front cover with the speaker cup, and a flat rear cap. Two ordinary M2 × 10 screws and two M2 hex nuts close the case. The previous A2 enclosure remains unchanged.

**The case is bound to the final A3 PCB placement.** The print package includes native FreeCAD, STEP, three print-oriented STLs, the assembly guide and independent geometry checks. This is a prototype enclosure: print one fit-test set and complete the physical checks below before making a batch.

## What changed

The pouch sits behind the PCB in a smooth, loose cradle. Its connector and cable have a separate side channel; screws and printed edges do not press on the foil. The insulated film temperature sensor lies flat against the broad rear face of the cell. USB-C and the power switch are accessible on the right side. Small holes on the back admit a plastic pen/tool to RESET and BOOT; the cell does not cover those tool paths.

The speaker now has its own closed rear chamber. The PCB is no longer its acoustic baffle, so ordinary PCB vias under the speaker cannot create a front-to-rear leak. A separate, flat 1.2 mm cap prints without support. Three broad bayonet ears engage positive retaining ledges in the cover; RTV seals the joint but is not the sole mechanical retainer. The cap can be removed by cutting the seal and twisting it free after the cover is off the electronics.

The chamber has approximately 1.24 cm³ of nominal rear air. A conservative full 15.2 mm × 4.6 mm driver envelope, excluding front-grille air and allowing 40 mm³ for wire/sealant, leaves approximately 1.08 cm³. These are geometry estimates, not measured frequency response or sound level. Closed-case speech at 1 m, a 3–10 kHz sweep, leakage and buzz still require testing.

## Print files and settings

Print one each:

- `output/back-shell.stl` — flat outside back on the bed.
- `output/front-cover.stl` — flat grille face on the bed.
- `output/rear-cap.stl` — broad flat back on the bed.

Use PETG for the prototype, a 0.4 mm nozzle and 0.2 mm layers. Use four walls and six solid top/bottom layers. PLA is suitable for an indoor fit test; keep a charging battery away from hot cars or sun-heated cases. The total solid plastic volume is about 17.2 cm³, roughly 22 g PETG before slicer infill and support savings. Use the slicer for actual time/material.

The main walls, cup and cradle rise from flat faces. The front cover's three bayonet lips and the two antenna-end interlock lips have short overhangs. Inspect those small regions in the slicer and add local supports if necessary. Supports for the bayonet lips may start on the cover's inner floor; restricting support to the build plate can miss them. Keep support off the cup seal land and the speaker mounting ledge. The cap needs no support; its 0.2 mm-deep RTV groove leaves a continuous 1.0 mm back wall at the groove and 1.2 mm across the acoustic opening. Lightly flatten stringing on the sealing faces; do not thin the cap or round the cup land.

`output/calibration-source-A3-enclosure.FCStd` is the native FreeCAD assembly. `output/assembly-reference.step` includes the case, simplified bodies and hardware. The individual STEP files share their STL print orientation. Electronics bodies are conservative envelopes, not supplier CAD models.

## Additional hardware and materials

- Two M2 × 10 socket-head screws, head diameter ≤ 3.8 mm and head height ≤ 2 mm.
- Two ordinary M2 hex nuts, 4 mm across flats and approximately 1.6 mm thick. No heat-set inserts or precision hardware.
- One protected **Adafruit 4237** 350 mAh battery pack, with its factory JST-PH cable. Verify the board connector polarity before insertion; use the exact selected pack.
- One **Semitec 103JT-025** insulated film thermistor, with two fine flexible insulated extensions soldered to its bare terminals. It is hand-fitted to the cell, not reflowed.
- Four 3×3×1 mm pads plus one 31×4×1 mm front strip of soft, closed-cell foam to support the pack, plus a narrow cloth or polymer pull ribbon beneath it. The pads keep the sensor head clear of the rigid floor; the front strip biases the pack away from the PH header without rigid compression. Do not use a rigid spacer under the sensor head. Use non-adhesive cell-facing foam surfaces; bond the foam only to the shell.
- A small amount of electronics-safe neutral-cure RTV silicone for the cap groove, the speaker wire feedthrough, three front-rim retaining dabs and small optional PCB anti-rattle bonds. Cure it fully before enclosing the cell.
- Two flexible speaker leads, approximately 45 mm each, stranded AWG30 with jacket diameter ≤ 0.9 mm. Neither speaker output is ground.
- Thin polyimide tape for the sensor attachment and to secure the cell lead loop without pulling on the foil termination.

These use ordinary small fasteners and offcuts, with no precision locator parts. Battery and sensor sources are listed in `REFERENCE-SOURCES.md`; the repository has further sourcing details in `../revisions/A3/battery/`.

## Assembly

Complete all PCB hand-soldering outside the case, with the B-side facing up, USB disconnected and the battery unplugged. Keep the cell aside until the hot work is finished and cool. Complete the board's first-power checks with the assembly outside the case before closing it; the sequence here covers mechanical assembly.

1. Remove stringing and check all three printed parts. Dry-fit the rear cap without adhesive: hold its ears 30° counterclockwise from the three retaining ledges, insert it to the cup rim, then turn it clockwise 30° to the stop. It must turn with light finger force. Remove only printing burrs from the ear edges; preserve the seal groove. Check both case interlocks and screw fit. Before fitting the driver, temporarily tape over the empty grille and dry cap seam, then gently puff through the wire passage to find porous walls. Remove all test tape afterward.
2. Slide the two M2 nuts through the exterior side slots into the back-shell pockets, flat sides aligned with the slots. Their load-bearing roofs face the screw heads. Fit the four soft foam supports, front foam strip and loose pull ribbon. Keep the central sensor strip clear of foam and rigid ribs. Dry-fit the **unplugged** pack to identify its final orientation: gold-taped protection-circuit (PCM) edge left and the factory cable corner forward, nearest PH. The [selected-pack photo](reference/selected-pack-photo.jpg) and orientation guide show this arrangement. If a flip about the pack's long X axis is needed, do it now. Set the pack aside again and keep its factory tape and strain relief intact.
3. Solder the two flexible leads to the speaker before installing it. Leave the PCB ends free. Support the driver without touching its diaphragm, orient its rear contacts toward −X/left and mount its factory front-rim tape evenly on the cover's annular ledge. Add three small secondary RTV dabs around the outer front rim. Keep the annular rear vents and front mesh clear.
4. Route the speaker pair through the left feedthrough and seal around both jackets with RTV. Fill the cap's shallow annular groove with a continuous small bead, avoiding excess inside the chamber. Insert and lock the cap. Its ears provide mechanical retention while the seal cures. Remove excess from the outside seam and allow the manufacturer's full cure time, keeping the PCB lead ends free. Inspect the cured seam and wire seal. Once the driver is fitted, do not pressure-test or push its diaphragm.
5. Prepare the thermistor while it is **off the cell**. Solder two fine flexible extensions to its bare terminals, insulate each joint with a small piece of polyimide tape and keep the joints separate. Keep the sensor film away from the hot iron; parts over 150 °C can melt it. The insulated film is 25±1 mm long, followed by 5±1 mm bare terminals: allow up to 32 mm total. Leave it unattached until all PCB soldering is complete.
6. Place the PCB outside the case, **B-side up, S1 OFF, USB disconnected and battery unplugged**. Support the cured cover/speaker assembly alongside it without pulling the leads. Solder the speaker pair to LS1: **LS1.1/SPK+ is the upper land at (4, 33); LS1.2/SPK− is the lower land at (4, 35)**. Neither connects to ground. Solder the prepared thermistor extensions to J3. Keep the 45 mm speaker leads and thermistor extensions loose enough for service. Inspect and clean the joints as appropriate, then let everything cool and dry. All PCB hand-soldering is now finished.
7. Identify the pack's final rear-facing broad surface using the orientation chosen in step 2. Lay the sensor flat across that surface, with its sensing head near the right end and terminal extensions leaving the left channel. Attach it lightly with tape. Do not squeeze its head against the foil or bend within 7 mm of the head; avoid fixation force within 3 mm. This layout requires no bend in the film itself.
8. Place the still-unplugged cell on the four soft supports, sensor facing the rear shell floor. The pack must sit freely without pressure from a rib, screw or board. The 1 mm front foam strip keeps it toward the tail and away from the deeper PH header. Route the factory cable through the left channel without tension at its taped exit. A roughly 24 mm service loop suits 25 mm free leads; a shorter one-turn route is about 17 mm for 20 mm leads. The drawn coil is a flexible routing envelope, not a forming template. Check the actual purchased lot and plug mating; an older centre-exit pack needs a separate length check. Preserve the factory tape. Two light tape tabs may retain the insulated wrapper to the cradle without squeezing the cell.
9. Lower the prewired PCB onto its edge seats while keeping the speaker pair and sensor extensions in the left channel. The antenna points toward the plastic interlocks. Keep wires, screws and the metal cell outside its reserve. Check that no wire is pinched and that the PCB does not press on the cell. Optional tiny cured RTV anti-rattle bonds belong only at the bare edge-seat patches, clear of pads and test points. **With S1 still OFF and USB disconnected, verify the battery plug polarity and mate J2 last**, holding its housing rather than pulling the wires. There is no soldering after the cell is installed.
10. Close the cover without an iron. Keep a loose service loop in the left channel, lower the cover shifted 2 mm toward the screw end, slide it toward the antenna end and lower it onto its hard stops. Tighten the two M2 screws gently and alternately. The columns take the clamping load. Confirm full USB-C insertion and easy power-switch movement. Of the two aligned rear tool holes, RESET is nearer the case centre and BOOT nearer the USB side; the offset hole is the LED window. All 28 front test pads are exposed after removing the whole cover/cap/speaker assembly; see `output/probe-access.csv`. Follow electrical bring-up before normal playback, then check the closed case for speech level, sweep response, leakage and buzz.

## Service

Disconnect USB and switch OFF. Remove both screws, lift the cover evenly about 1.8 mm, slide it 2 mm toward the tail and lift clear. Keep the speaker/cap attached to the cover and avoid straining their service loop. Unplug the battery by its housing through the left service channel before lifting the PCB; do not spend the short cable slack on a large board lift. If needed, raise the pack and PCB together slightly before unplugging. Lift the pack using its ribbon. Never pull its wires, pry its foil with metal, or lever against the sensor head.

For driver service, first separate the cover from the electronics and battery. Cut the cap's perimeter RTV joint with a shallow blade kept parallel to the disk, turn the cap 30° counterclockwise and lift it away. Clean and renew the continuous seal before closing it again. Normal battery service does not require opening the acoustic chamber.

## Checks and remaining qualification

`verify_enclosure.py` reads the exported native/STEP/STL geometry independently. It checks manifold solids, file agreement, closed assembly clearances, the cap insertion/rotation/capture, case opening path, screw engagement and nut roofs, cell/NTC reserve, antenna separation, button tool paths and conservative rear-air volume. Final checks additionally compare every PCB pose and drill with the frozen source snapshot.

The compact plastic housing and nearby quiet MCU support parts do not preserve a literal 15 mm air space in every direction around the antenna. The actual radiator/copper keepout and 15 mm separation from the cell, cables and large metal parts are retained. This is a deliberate compact-prototype tradeoff; test RF range and live-audio throughput in the final case.

Physical fit remains necessary for the purchased battery's lead length/polarity and connector mating, printed bayonet fit, foam/RTV assembly, USB cable overmold, cell temperature/current, final speech level and frequency response. FDM walls and seals need an actual leak/buzz check. Streaming firmware and a sender remain to be implemented; battery runtime remains unmeasured.

Rebuild using FreeCAD's Python modules: run `build_enclosure.py`, `verify_enclosure.py` and `make_preview.py`. Use `--allow-provisional` only for an unfinished PCB interface; the normal final verifier rejects an unbound case. `sync_interface.py` binds the final PCB and mechanical placement map once ready. The repository release check uses `verify_enclosure.py --require-live`. A standalone extracted print package can instead check its hash-bound placement snapshot if the external PCB file is absent; its report explicitly says whether a live board was checked.
