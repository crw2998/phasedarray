# Oscilloscope access and measurement plan

Controller E3 / module D1 provide contacts for the external waveforms needed for prototype bring-up. The tables below come from the final independent PCB audit. Coordinates use the board's top-view frame, X right and Y down. Assembly maps identify the contact centers even where dense silk labels are displaced.

All signal contacts have exposed copper without paste or holes. New signal pads are Ø0.60 mm; TP20 is a distinct **Ø0.35 mm GND contact** between fixed ESP escapes. It needs a fine or solder-in tip. The package-body screen finds no covered test pads, but it does not establish probe-barrel fit or a full 3D clearance envelope.

## Measurement locations

### Controller

| Measurement | Contact | X/Y, mm | Exposed local GND / center spacing |
|---|---|---|---|
| General switched +5V; use C4 for the buck VIN HF waveform | TP1.1 | (37, 66) | TP26.1, 1.20 mm |
| General buck 3V3; use C6/C7 terminals for local HF ripple | TP2.1 | (59, 76) | TP25.1, 1.92 mm |
| General microphone 1V8 source | TP3.1 | (51, 91) | TP5.1, 3.00 mm |
| Switched microphone +5V | TP4.1 | (51, 86) | TP6.1, 3.00 mm |
| GPIO10 source CLOCK | TP7.1 | (41.6, 21.69) | TP17.1, 2.61 mm |
| Left fanout CLOCK at U35 input | TP8.1 | (33.05, 56) | TP18.1, 1.35 mm |
| Right fanout CLOCK at U39 input | TP9.1 | (58.025, 60) | TP19.1, 1.46 mm |
| ESP receiver DATA0 after its series resistor | TP10.1 | (35.1, 7.875) | TP20.1, 1.96 mm |
| ESP receiver DATA1 after its series resistor | TP11.1 | (35.1, 9.09) | TP21.1, 2.94 mm |
| ESP receiver DATA2 after its series resistor | TP12.1 | (35.1, 10.36) | TP21.1, 2.82 mm |
| ESP receiver DATA3 after its series resistor | TP13.1 | (34.8, 11.63) | TP21.1, 2.98 mm |
| Local ESP 3V3 | TP14.1 | (32.95, 7.03) | TP22.1, 1.66 mm |
| Local SD 3V3 | TP15.1 | (44.6, 26.4) | TP23.1, 2.25 mm |
| Local LDO 1V8 | TP16.1 | (47.5, 89.52) | TP24.1, 1.28 mm |
| Raw paired DATA 1 at translator; leave DNP resistor absent | R67.1 | (28.49, 34) | R67.2, 1.02 mm |
| Raw paired DATA 2 at translator; leave DNP resistor absent | R68.1 | (22.49, 61) | R68.2, 1.02 mm |
| Raw paired DATA 3 at translator; leave DNP resistor absent | R69.1 | (60.49, 33) | R69.2, 1.02 mm |
| Raw paired DATA 4 at translator; leave DNP resistor absent | R70.1 | (69.49, 50.6) | R70.2, 1.02 mm |

### Module

| Measurement | Contact | X/Y, mm | Exposed local GND / center spacing |
|---|---|---|---|
| Mic CLOCK, 1.55 mm from package land | TP1.1 | (10.95, 23.85) | TP5.1, 0.85 mm |
| Mic-side DATA, 1.55 mm from package land | TP2.1 | (10.95, 22.15) | TP5.1, 0.85 mm |
| Local microphone 1V8 rail | TP3.1 | (12.048, 18.15) | TP6.1, 1.25 mm |
| Cable-side DATA; populated R2 land, fine or solder-in tip | R2.2 | (8.99, 22.15) | TP5.1, 2.14 mm |

The raw DATA resistor signal/GND lands are existing unpopulated 0402 contacts, not added headers. Fitting R67–R70 changes circuit loading; leave them absent for these measurements. Both R2 ends on the module remain accessible. The old module DATA probe spur is removed, and TP1/TP2 sit outside the microphone body.

TP7, TP10–TP12 and TP14 are close to package edges and need fine or solder-in access. For DATA0, TP20 is the nearest small GND contact; C16.2 is an alternative exposed capacitor GND land. Use TP21 for the other ESP DATA contacts as indicated. Contact proximity is an access aid, not proof of sufficiently low loop inductance for every probe geometry.

For buck ripple, probe across the local C6/C7 terminals rather than using a long rail loop. C59's two terminals provide local raw-USB VBUS/GND access beside the ESD protector; C49 provides fused VBUS access at the input switch. For exact mic VDD at the package, C1/C2 and MK1 lands supplement TP3; TP3 is on the feed and is not a package-pin voltage guarantee. Slow power-enable, clock-disable and fault signals can use accessible component lands. SD CLK uses the R58 land; USB uses its existing series-link lands. The acoustic opening, microphone body, fixture datums and support patches remain clear.

## Probe loading

The full instrument attachment belongs in the node's load budget:

- Buffered CLOCK: **30 pF maximum** per complete branch.
- Raw paired DATA: **50 pF maximum** for both microphone/cable branches together.
- Translated DATA: **15 pF maximum** at each AXC B output, including the trace, receiver, contacts and probe.

These are component/timing qualifications, not guaranteed spare capacitance. A conventional 10× probe can add 8–12 pF; a low-capacitance active probe can be around 1 pF. A larger contact or an unloaded connector is also part of the circuit. New contacts cannot eliminate this constraint. Tektronix documents examples of 8 pF passive and ≤1 pF active probes and explains why short ground springs reduce measurement ringing. [Tektronix probe primer](https://www.tek.com/en/documents/whitepaper/abcs-probes-primer).

For the microphone's raw DATA, also check probe **DC input resistance**. A low-capacitance probe with a low resistance can violate the microphone's load assumption despite its excellent capacitance. Prefer ≥1 MΩ for this node and include the actual probe model's specifications in the measurement record. Do not attach a direct 50 Ω coax/scope input to the mic DATA or clock node and treat it as a noninvasive probe.

Use ordinary compensated 10× probes for general rail/state bring-up. Use a short ground spring or appropriate low-capacitance solder-in/differential tip for fast-edge acceptance. If the actual probe exceeds the remaining load allowance, that capture can help debugging but cannot establish unprobed timing compliance. Keysight explains that capacitive loading changes rise time and edge-to-edge timing as well as the measured circuit itself. [Keysight probe specifications](https://www.keysight.com/us/en/assets/3124-1574/application-notes/Understanding-Oscilloscope-Probe-Specifications.pdf).

Avoid probing every clock-tree endpoint at once. Multiple probes load the common GPIO driver. Similarly, two probes on a shared DATA bus both count against its combined limit. Record the population mask, harness, node, probe resistance/capacitance and simultaneous attachments with each result.

## Ground references and millivolt measurements

For a local waveform, use the signal's nearby ground contact. A remote alligator clip adds inductance and can create apparent overshoot or ringing. Exposed component lands can be suitable contacts; a nearby **tented via** is not an exposed ground contact.

The ground-offset allocation is only **10 mV**. Connecting one earth-referenced scope ground to controller GND and another to module GND adds a parallel connection around the cable return. That can suppress the offset being measured. Use a floating meter for DC ground/supply differences or a suitable differential probe for transients, with noise/offset/CMRR appropriate to a 10 mV measurement. A meter connected through USB may no longer be floating. Two ordinary scope channels with separate ground clips are not isolated differential inputs.

Simultaneous controller-to-module timing captures have the same grounding issue. Prefer measurements referenced locally on one board, or an appropriate differential arrangement when comparing the two ends. If using a floating power source to avoid an extra return connection, record the complete power/data grounding arrangement. Recheck critical behavior in the normal operating setup without the probes.

Keep measurement metal and cable routing outside the ESP antenna clearance when assessing RF or Wi-Fi-induced audio noise. A rail contact near the antenna can be useful for electrical bring-up while the probe changes the RF environment; those are separate qualifications. Support the microphone board on its prescribed fixture supports while probing so probe pressure does not bend the board or press on the microphone.

## What the scope cannot directly observe

An external clock pad does not expose the ESP's internal receive latch or its capture phase. External CLK/DATA measurements characterize available interface time. Establish sampling margin using actual clock-divider/register configuration and known-data/phase characterization, followed by recording integrity tests. A DMA callback GPIO marker is not a nanosecond-accurate sample-clock marker.

Also, DATA can retain a level while both microphones are high impedance, and overlapping drivers can output the same bit. A single DATA waveform does not prove a nonoverlap interval. Differential voltage across the existing per-module 33 Ω DATA resistor, combined with known/selected data conditions and the paired-bus waveform, can help identify branch current. Probe both resistor sides with sufficiently low loading; do not infer a new guaranteed hold interval from bus capacitance.

For small timing windows, compensate probes and deskew the channels/tips. Record bandwidth, sampling mode/rate and threshold definitions. A budget oscilloscope is useful for bring-up, but its analog bandwidth, probe response and channel skew may limit a conclusive ≥1 V/ns or few-nanosecond margin measurement. Passing an apparent 48–52% duty-cycle reading at an arbitrary 50% of the 3.3 V GPIO swing is insufficient: apply the receiver's relevant threshold and include the uncertainty.

The practical acceptance sequence remains: rails and controls; single-mic local CLOCK/DATA; paired bus; all eight/sparse populations; returned DATA at the ESP; concurrent RF/SD load; temperature and supply corners; then acoustic/position calibration. Scope access supports this sequence without making the measurements or performance guarantees disappear.
