# Assembly and prototype qualification

Use the final PCB, BOM, placement/assembly drawings and matching A2 case together. The case-mounted speaker is hand-fitted and hand-wired. Firmware and the sender still need implementation; the sequence below describes their required bring-up behavior.

## Procurement and assembly notes

- Purchase one **Murata CR2032R** high-drain cell separately. BT1's MPN `BC-2003` buys the holder, not the battery. The cell must be removed during soldering/rework and must never be charged.
- Solder U3's exposed ground pad and both U4 ground pins. U4 uses the exact asymmetric MAX98360 FC2QFN land pattern, not a generic QFN substitute. Inspect these fine-pitch packages for bridges and incomplete joints.
- Keep U1 pads40/41 **without stencil paste**, as specified by Raytac for unused inner GPIO lands. Do not have a stencil tool or assembler automatically add apertures to all unused pads.
- C10–C12 are polarized polymer reservoirs: verify pin1/positive. BT1, Q1 and the regulator configuration resistor values also require polarity/value checks. The holder's negative pressure contact is not a pasted SMT land.
- All local supply ceramics remain necessary even with the large reservoirs. Do not remove them to simplify hand assembly. C9/C18 and the inductor connections form the converter's local high-current loops.
- Supply the printed enclosure, closed-cell gasket, enclosure hardware and speaker separately according to the mechanical package. The driver is hand-fitted into the front ledge; its PCB footprint is a pair of wire terminals, not a machine-placed speaker body.

The source's small PCB does not have mounting holes inside the acoustic area. The case captures it. Do not drill service or mounting holes through the baffle circle. The printed cup/gasket uses the PCB as an airtight rear wall. Seal an unavoidable leak according to the mechanical instructions; a tented via should not be presumed hermetic without checking it.

## Mechanical assembly

Use the A2 enclosure revision bound to the final `review/mechanical-placements.json` PCB hash. The speaker/cup center is (15,29) mm. The 22.4 mm front keepout includes print and PCB float allowances. A compressed closed-cell gasket seals cup-to-PCB, while the speaker's front tape/ledge and a suitable perimeter seal prevent front-to-back leakage. Keep the rear speaker vents and the approximately 3 mm rear clearance unobstructed. Follow the case's gasket dimensions and seal instructions rather than filling the cavity with adhesive.

Run two short flexible **twisted** leads from the speaker to the final positive/negative PCB wire lands. Pass them through the cup's wire opening and seal that opening with the specified neutral-cure silicone or removable sealing material. Keep the wires away from the antenna, actuator and sealing surface. Avoid tugging on the speaker's fine lead attachment. Verify polarity from the final PCB assembly drawing: a rendering's apparent upper/lower pad order is not a polarity rule.

S1 is rotated 270° to face outward. The schematic ON connection is pins1–2; pins2–3 is OFF. Confirm actual switch state with continuity before inserting a cell. The 0.5 mm locating-post depth fits within the 1.6 mm board; it does not reach the back holder. Respect battery insertion/latch clearance in the lower shell. Leave access to SWD and the important probes by removing the shell for bench work.

## Unpowered inspection

With the cell removed and reservoir discharged, inspect the board and measure resistance between raw cell and GND, protected +BATT and GND, and VDD and GND. Large capacitors can create a changing meter reading; distinguish charging from a persistent short. Verify S1 continuity, battery polarity, Q1 orientation, reservoir polarity, correct CFG resistor values and SEL tied HIGH. Check that the speaker's DCR meets the provisional 6 Ω minimum used in the power model; recalculate limits or reject the part if it does not.

The cell and a bench supply must not be connected simultaneously. Remove the cell before bench powering. Target-powered SWD VREF only senses target voltage; do not let the debugger power or backcharge the primary cell.

## Initial electrical bring-up

1. Begin on a current-limited bench supply at the battery input with no cell installed and AUDIO_EN held low. Verify reverse-protection orientation and switch behavior. Use a current limit that allows reservoir startup while remaining appropriate for the board; record startup current and charge time rather than assuming immediate regulation.
2. Confirm protected/switched +BATT at TP11, regulated VDD near 3.2 V at TP1 and GND at TP2. Check that the regulator never selects 4.0 V. Confirm POWER_OK/TP10 behavior while slowly reducing the input, and observe VDD during fast load steps.
3. Flash a minimal target-powered SWD test. Configure P0.21 reset if used, verify raw-cell ADC scaling against a meter, and leave AUDIO_EN low. Establish a BLE connection without sound and measure actual idle/active current.
4. Start the HFXO and hardware I2S with zero PCM. Verify 1 MHz BCLK/TP6, 31.25 kHz LRCK/TP7, standard-I2S framing and SDOUT/TP13. Confirm no spurious AMP_RUN/TP14 during boot, reset or disconnected state. Assert AUDIO_EN/TP15 intentionally only after valid clocks and stable rail.
5. Play a low-level known waveform through the fitted speaker, then characterize differential baseband gain. Check output polarity, clipping, broadband spectrum and idle noise with BLE active. Raise toward the 250 mVrms/750 mV peak envelope only after calibration of the limiter and actual load.
6. Qualify the actual CR2032R with the bench supply removed. Record loaded raw-cell voltage, converter input current and regulated-rail droop during live BLE audio, including radio/audio peak coincidences. Repeat with representative partly discharged cells and relevant temperature conditions. Choose accepted loaded-cell and energy limits from these measurements.

TP8/TP9 are driven PWM speaker nodes. Use differential probing or two GND-referenced channels with mathematical subtraction and baseband filtering. An earth-ground clip on either speaker terminal shorts a bridge output. Check the scope's common-mode/range limits and bandwidth before connecting it.

## Required functional acceptance

Demonstrate all of the following in the final acoustic case:

- Live, arbitrary sound changes during a connected BLE stream, without first uploading the complete sound. Verify sustained throughput, decoder load, DMA continuity and stated latency.
- Clearly intelligible spoken instructions at **1 m in a quiet room**. Measure sound level and document speaker orientation, room/background and speech content. The large-baffle manufacturer sensitivity alone does not pass this test.
- 3–10 kHz sweeps/tones recorded by the array, with usable SNR and known spectral response. Inspect the 6–7 kHz dip, source distortion, resampler/codec artifacts and any spurs rather than assessing speech quality alone.
- Stable VDD and a qualified cell operating window at the permitted RMS/peak output, using measured MCU/radio power. Inspect radio-on silence as well as audio peaks.
- Clean stop/flush, deliberate restart, buffer starvation, disconnect/reconnect, reset and low-cell/brownout behavior. Hardware POWER_OK must gate audio; firmware must latch a fault until explicit restart. Neither recovered power nor reconnect may resume an old sound.

If 1 m speech or the power window fails, adjust the cavity/grille and level allocation based on measurements. If needed, revise speaker or supply hardware. Do not declare the requirement met by replacing live playback with cached-only playback or by substituting an unqualified ordinary coin cell.

Switch S1 OFF between sessions. The reservoir's maximum specified leakage is about 0.624 mA total, so radio sleep current alone does not predict standby life.
