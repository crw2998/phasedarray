# A4 rechargeable calibration speaker enclosure

This case fits the protected **FLYOUNG FLY.502728.390, JLC C5154896**, 390 mAh pack. It preserves A3's independent speaker chamber and two-screw construction. Outside size is **43.7 × 65.1 × 26.6 mm**. Three printed parts use about **18.5 cm³ / 24 g PETG** before slicer savings.

**Bound to the final A4 PCB:** all 95 footprints and 122 drills match the frozen source, and the independent native/STEP/STL and assembly checks pass. This is a prototype print package: make one fit-test set and complete the physical checks below before making a batch. A3 remains separate.

## Print files and materials

Print one each of `output/back-shell.stl`, `output/front-cover.stl` and `output/rear-cap.stl`. They already sit flat at Z0: outside back down, grille down and flat cap back down respectively. In Bambu Studio, import them as separate objects and use Arrange; their print origins are not assembly positions. Use PETG, a 0.4 mm nozzle, 0.2 mm layers, four walls and six top/bottom layers. PLA is suitable for an indoor fit test.

Inspect the three short cap-retaining lips and two antenna-end interlock lips in the slicer. Add local support if needed; bayonet support may start on the cover's inner floor. The cap needs no support. Its seal groove preserves a 1.0 mm wall, with 1.2 mm across the acoustic opening. Keep support off the seal land and inspect the nut-pocket roof bridges.

Native CAD is `output/calibration-source-A4-enclosure.FCStd`. `output/assembly-reference.step` includes conservative electronic bodies and hardware. Individual STEP files share their STL print orientations. Print one fit-test set before making a batch.

Additional items:

- Two M2 × 10 socket-head screws, heads at most 3.8 mm diameter and 2 mm high; two ordinary M2 hex nuts, 4 mm across flats and about 1.6 mm thick.
- The exact protected FLYOUNG pack. Its factory termination is **two tinned wires, not a plug**.
- One genuine JST PHR-2 housing and two contacts qualified for the actual wire/tool. SPH-002T-P0.5S is the baseline; SPH-004T-P0.5S is the thin-insulation alternative. Select one variant using the measured wire OD, current manufacturer specification and qualified tooling. The case reserves up to 1.5 mm jacket OD.
- One Semitec 103JT-025 film thermistor and two fine flexible insulated extensions about 40 mm long (jacket OD at most 0.5 mm), fitted after reflow.
- Four 3 × 3 × 1 mm soft closed-cell foam supports, one 25.5 × 4 × 1 mm front strip and a loose pull ribbon. Bond foam only to the shell; leave its cell-facing surface non-adhesive.
- Neutral-cure electronics-safe RTV, polyimide tape, and two stranded AWG30 speaker leads about 45 mm long with jacket OD at most 0.9 mm.

No precision hardware or heat-set inserts are needed. Exact battery/connector sources and assembly gates are in `../revisions/A4/battery/`.

## Battery preparation

The complete-pack drawing is page 12 of [the saved FLYOUNG specification](reference/FLYOUNG-FLY502728390-C5154896.pdf), inspected visually. Maximum L × W × T is 30.5 × 28 × 5.3 mm, including PCM and tape. Both wires leave a corner tangentially along the PCM edge. This case rotates/flips that pose so **L runs across X, W along Y, PCM left and cable corner forward**. The free leads initially point toward −Y. Keep factory tape and foil strain relief intact.

Exact exit centers and insulation OD are not dimensioned. CAD uses an engineering route with up to 1.5 mm jackets, a straight section at the pack and 2.5 mm main bends. Required path to the mated housing is approximately 20.24 / 20.44 mm. Allowing another 2 mm of wire inside each contact remains below the **25 mm minimum prepared length**.

Termination is an explicit **post-reflow crimping operation**. Keep the other terminal insulated while preparing each live lead. Cut past all tin and solder wicking, strip fresh conductor to the contact/tool specification, then crimp with qualified tooling. Do not crimp onto tin. Aim for 25–26 mm from pack wire emergence to prepared conductor end, before crimping; never shorten below 25 mm. Reject a lot that cannot meet length, OD, crimp or fit requirements.

The JST primary SMT side-entry drawing gives 9.6 mm mated overall length versus 7.6 mm header length: the housing rear protrudes about 2 mm beyond the header mouth. A4 uses this mated wire-entry position and checks 4.5 mm withdrawal. Verify actual mating and **red to J2 pin 1/BAT+, black to pin 2/GND** before connecting.

## Assembly

Finish all soldering off-case with USB and battery disconnected. Keep the pack aside until hot work is complete, cool and clean. No cell or foil-tab soldering is required.

1. Remove printing burrs. Dry-fit the cap: insert its ears 30° counterclockwise from the ledges and turn clockwise 30° to the stop, with light finger force. Check interlocks and screws. Before installing the driver, temporarily tape the empty grille and cap seam and gently puff through the wire passage to find porous walls. Remove test tape afterward.
2. Slide the M2 nuts into the exterior side slots. Fit foam supports, front strip and pull ribbon, keeping the ribbon clear of the sensor strip. Leave the left/front lead notch open. Dry-fit the unplugged pack to identify PCM-left, cable-corner-forward orientation, then set it aside.
3. Solder the two speaker leads before installing the driver. Leave PCB ends free. Orient rear contacts left/−X, seat its factory front-rim tape on the cover ledge and add three small outer-rim RTV dabs. Keep mesh, rear vents and diaphragm clear.
4. Seal the paired speaker jackets in the left feedthrough. Put a continuous small RTV bead in the cap groove, insert and lock it, remove outside excess and cure fully. Its ears retain it independently of RTV. Once fitted, do not pressure-test or push the diaphragm.
5. Prepare and insulate the thermistor extensions while the film is off the cell. Reserve its full 25 ± 1 mm film and 5 ± 1 mm bare terminals, up to 32 mm total. Keep the film away from the iron; do not bend within 7 mm or apply fixation force within 3 mm of its head.
6. With PCB outside the case, B-side up, S1 OFF, USB and battery disconnected, solder LS1 and J3. LS1.1/SPK+ is the upper land (4,33); LS1.2/SPK− is lower (4,35). Neither speaker wire is ground. Keep HRO shell solder on F.Cu within the 0.8 mm dome allowance used by the case check; inspect/rework it off-case if needed. Support the cured cover alongside without pulling leads. Inspect, clean and cool everything before fitting the cell.
7. Prepare and qualify the PH termination above and check polarity unplugged. Choose the pack's final orientation before taping the sensor flat across its rear-facing broad surface, head near the right end and extensions leaving left. Preserve factory wrapper/tape.
8. Put the unplugged cell on the four supports, sensor toward the rear floor. The front foam biases it away from PH without hard compression. Route the free wires in the front/left channel without force at their factory exit. The preview is a routing allowance, not a forming or cutting jig. Confirm actual lot, crimp, mating and slack fit. If needed, two light removable tape tabs can retain the outer insulation to the cradle without squeezing the cell; keep them clear of the sensor and factory seals.
9. Lower the prewired PCB onto its FR4 seats, with speaker/NTC extensions in the left channel. Keep antenna reserve free of wires and metal. The PCB must not press on the cell. With S1 OFF and USB disconnected, check polarity again and **mate J2 last by its housing**. No soldering follows cell installation.
10. Keep the speaker service loop loose. Lower the cover shifted 2 mm toward the screws, slide toward the antenna and lower onto hard stops. Tighten screws gently and alternately. Check USB insertion and switch travel. RESET is nearer the case centre, BOOT nearer USB; the offset hole is the LED window. Follow electrical bring-up before playback.

## Service and remaining qualification

Disconnect USB and switch OFF. Remove screws, lift the cover about 1.8 mm, slide 2 mm toward the tail and lift clear; speaker and sealed cap stay with it. Unplug PH through the left channel **before lifting PCB**. If access requires it, raise pack and PCB slightly together first. The NTC is still bonded to the cell and wired to J3. Support the PCB and lift it with the pack using the ribbon; do not pull either by the sensor leads. Outside the shell, gently release the sensor tape before separating the battery. Avoid levering its foil or sensor head.

Battery service does not open the acoustic chamber. For driver service, separate the cover from electronics and cell, cut the cap's RTV perimeter with a shallow blade parallel to it, and turn 30° counterclockwise. Renew its seal.

The independent verifier reads native/STEP/STL exports and checks agreement, solids, cap capture/service, board extraction, nut roofs, pack/NTC reserve, housing withdrawal and prepared-lead budget. Final release matches all PCB poses, pads and drills. The separate cap prevents acoustic leaks through PCB vias and retains over 1 cm³ conservative rear air.

The compact polymer and nearby quiet parts do not preserve a literal 15 mm air space around every side of the antenna. Actual radiator copper keepout and separation from pack, cables and large metal are retained. RF qualification remains necessary.

Physical gates remain: actual pack exit/OD, qualified crimp and mating, print/cap/seal fit, USB overmold, charging temperature/sensor contact, current, RF throughput, speech at 1 m, 3–10 kHz response, leaks and buzz. Streaming firmware/sender are not implemented; runtime is unmeasured.

Rebuild using FreeCAD Python: `build_enclosure.py`, `verify_enclosure.py`, `make_preview.py` and `make_guides.py`. `--allow-provisional` is only for unfinished placement. Final `sync_interface.py --final` and `verify_enclosure.py --require-live` gate the print package. An extracted archive can check its hash-bound snapshot without an external PCB; its report states whether a live board was checked.
