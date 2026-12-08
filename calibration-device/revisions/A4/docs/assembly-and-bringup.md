# A4 assembly and first tests

A4 needs its own firmware; the earlier A2/nRF image does not apply. Complete the PCB, footprint and enclosure reviews before ordering. This document describes prototype qualification, not evidence that these measurements have already passed. A4 reuses exact component identities from controller/module inventory where suitable, with a few essential new precision and functional parts retained.

## Assembly

JLC places the bottom-face SMT parts. The reused HRO USB connector also has mechanical shell tabs; confirm the chosen assembly service solders them, or solder them after reflow before mechanical use. The protected FLYOUNG FLY.502728.390 battery (C5154896), PUI AS01508MR-6-R speaker, Semitec 103JT-025 external NTC and printed case are fitted separately.

U1’s 5.4 mm antenna overhang is intentional. Keep adjacent boards, panel features and assembly fixtures clear of the module envelope; do not shift the module inward to match the PCB outline. The custom USB footprint retains the HRO land origin but has a different footprint name. Check that any stock HRO fabrication-toolkit rules also match this custom name. Before ordering, check exported CPL origins and rotations against the supplier’s actual placement models. The CAD-review ZIP is not a PCBA order package.

1. Inspect U1 module joints, U2/U4 exposed-pad soldering, U3/L1, USB signal contacts and shell tabs and battery header. Check resistance between each supply and ground before connecting power.
2. The factory battery has tinned AWG28 leads and no plug. Terminate it after reflow using a genuine JST PHR-2 housing (C157955). Remove the tinned ends, re-strip to the contact drawing and crimp bare strands with the proper tooling; never crimp solder-tinned wire. Keep the two live leads separately insulated throughout. Measure jacket diameter before choosing SPH-002T-P0.5S (C111515, 0.9–1.5 mm insulation OD) or SPH-004T-P0.5S (C160351, 0.5–0.9 mm). AWG alone does not establish crimp compatibility. Check retention and finished lead reach against the case before mating. **J2 pin 1 is positive; pin 2 is ground.** Verify the actual finished plug polarity with a meter; never rely solely on wire color or housing appearance.
3. Bond the insulated NTC film against the battery pouch using the specified contact/tape arrangement in [battery/README.md](../battery/README.md). Do not crease the pouch or put a screw, PCB edge or solder joint against it. Route strain-relieved NTC leads to J3: pin 1=NTC node, pin 2=ground. Polarity of the thermistor itself is immaterial. Keep the sensor away from charger heat while maintaining direct cell contact.
4. Solder two short flexible wires from LS1 to the case-mounted speaker. Retain consistent polarity for acoustic phase. Neither wire connects to ground. Keep the rear acoustic chamber sealed; route the wires through the dedicated side feedthrough and seal around their jackets.
5. The pack envelope is at most 30.5×28×5.3 mm; use the A4 enclosure, not the A3 battery cavity. Fit the pouch without compression, sharp edges or pressure from the PCB. Leave the specified battery swelling/lead clearance and antenna clearance. Follow the matching enclosure interface and screw lengths.

## Probe points

All measurements use the indicated nearby board ground unless stated otherwise. The duplicate Value fields are hidden in the schematic to keep labels readable; the net beside each point identifies its function.

| Points | Function | Initial expectation |
|---|---|---|
| TP1 / TP5 | USB VBUS / ground | About 5 V with USB |
| TP2 / TP5 | Protected battery / ground | Within pack operating range, normally 3.65–4.2 V during the initial qualified operating window |
| TP3 / TP5 | VSYS / ground | Near battery without USB; near battery+225 mV with USB |
| TP4 / TP17 | 3.3 V / local ground |3.3 V when S1 ON and SYS above UVLO; near 0 V when OFF |
| TP6 / TP9 | NTC divider node / ground | About 0.1541×VBUS at 25 °C; verify actual network |
| TP7 / TP9 | CHG_N / ground | Low may mean charging **or suspended temperature fault** |
| TP8 / TP17 | Buck enable / ground | Low OFF or undervoltage; high ON with adequate SYS |
| TP10 / TP14 | MCU EN / ground | High after RC delay; RESET pulls low |
| TP11 / TP14 | BOOT / ground | High normally; BOOT button pulls low |
| TP12 / TP14 | UART TX / ground | Optional ROM/debug output |
| TP13 / TP14 | Charger PGOOD_N / ground | Low for valid USB input; high without it |
| TP16 / TP17 | Battery ADC / ground |battery/6, about 700 mV at 4.2 V |
| TP20 / TP24 | I2S BCLK / ground |1.536 MHz for 16-bit stereo 48 kHz |
| TP21 / TP24 | I2S LRCLK / ground |48 kHz, 50% duty cycle |
| TP22 / TP24 | I2S DIN / ground | Valid data only for fresh buffered playback |
| TP23 / TP24 | Amplifier SD_MODE / ground | Low during boot, OFF, underrun and disconnect |
| TP25 / TP26 | Speaker P / N | **Differential measurement only** |
| TP27 / TP28 | Amplifier VSYS / local ground | Check local supply ripple during audio |
| TP30 / TP32 | USB D+ / local ground | Probe only if needed; short low-capacitance connection |
| TP31 / TP32 | USB D− / local ground | Same; avoid long flying probe leads |

The battery can source substantial fault current; avoid slipping probe tips between adjacent connector/IC pads. Do not attach a grounded scope clip to TP25 or TP26. Use a differential probe or two matched channels grounded at TP28 and subtract them within each probe/scope's common-mode rating.

## Power and charger qualification

Start with S1 OFF, a current-limited 5 V source and no speaker playback. Check VBUS, battery polarity and VSYS. Temporarily use resistance substitution at J3 before fitting the cell-contact sensor: simulate nominal 25 °C, then open and short the sensor connection. Verify that open/short and both out-of-range temperatures inhibit **measured battery charge current**, not just an LED indication. Do not use a fixed resistor in the completed unit.

Sweep the NTC substitution resistance around the modeled cold/hot thresholds, then check the real sensor with a controlled temperature reference near 0 °C and 45 °C. Keep the cell itself within its permitted conditions. The model deliberately narrows the nominal window to roughly 8–32 °C, but TS input leakage and sensor thermal lag are not fully bounded by the paper calculation. Record actual stop/restart temperatures, USB voltage, charge current and sensor attachment.

Check the charge-current ceiling with a partially charged pack and a qualifying USB source. It should be around 303 mA when sufficient input current remains, and must stay below the modeled 335 mA tolerance ceiling and the pack's 390 mA charge maximum. Verify taper/termination, actual float voltage and default safety-timer behavior. U2's full tolerance range reaches 4.24 V, overlapping the low end of the pack's 4.23–4.35 V PCM trip range; obtain supplier compatibility confirmation and check that charging does not repeatedly trip/restart the protector. Nominal USB500 termination is about 30 mA versus the pack's 7.8 mA capacity-test termination, so do not assume the nominal 390 mAh is fully available. In default-current USB mode the system and charger share roughly 100 mA; the pack can supplement peaks, so net battery current can change direction.

Turn S1 ON; verify 3.3 V startup and noise before flashing. Ramp a bench battery substitute downward slowly and confirm UVLO near the selected G33 threshold, with restart delay. Check that S1 OFF mutes audio, stops 3.3 V and leaves charging active. Also measure the 3.3 V OFF-state voltage with USB inserted, since the CC ADC dividers can inject a few microamps.

## Flashing and transport

Use ESP-IDF with ESP32-C3 support and the exact module's flash/revision configuration. Native USB should enumerate when the system rail is on. For recovery, hold BOOT, tap RESET, release BOOT and flash over USB. Keep brownout and watchdog handling enabled. Begin with a diagnostic image that leaves AMP_EN and USB_500 low and reports calibrated battery/CC/PGOOD readings. The hardware contract is in [firmware-interface.md](firmware-interface.md).

Test CC readings with both plug orientations and USB-A-to-C, default-current USB-C,1.5A and 3A sources. Confirm GPIO4 remains low for default/ambiguous sources. Do not enable USB500 solely because USB enumerated or a serial port opened. Test attachment/removal while streaming; verify the input limit returns low on reset or source loss.

## Audio and battery-current qualification

Start with zero PCM and an external test load of 8 Ω in series with 68 µH, following ADI’s specified 8 Ω test arrangement. Rate the resistor and inductor for the measured current, including the switching ripple; a bare resistor does not reproduce the speaker inductance required for filterless operation. Verify mute at boot/reset and valid 48 kHz I2S clocks. Begin with the conservative 2900-count RMS /8800-count peak post-EQ limits. Check reconstructed differential baseband voltage, gain, DC and turn-on/off behavior before attaching the speaker. Never remove LRCLK while BCLK remains active; SD_MODE must go low before clocks stop.

Then test the actual speaker at low level. ADI's filterless-output guidance requires speaker series inductance above 10 uH. The selected PUI sheet does not guarantee that value. Measure its impedance/inductance and switching-current ripple with the actual short leads, and check coil/amp temperature; the baseband RMS limit alone does not bound carrier heating. Add output filtering or change the driver only if these measurements require it. Keep any added inductors within their saturation/current ratings.

Measure **battery-side** current with enough bandwidth to resolve RF and converter bursts. The FLYOUNG pack permits 390 mA maximum discharge and provides no higher pulse allowance; qualify ≤350 mA as the design target. Use the conditions and allocations in [circuit.md](circuit.md): true pack≥3.4 V, SYS≥3.2 V, regulated rail≤3.40 V, measured converter efficiency≥85%, runtime regulated-rail peak≤250 mA and direct-SYS load≤33 mA. Startup is a separate muted test with ≤270 mA regulated peak and ≤5 mA direct load. None of these are measured passes yet. Begin full RF calibration on a qualifying USB500 source, not from the cell; capture battery current even with USB because PowerPath can supplement peaks. Then qualify reduced-power battery boot, Wi-Fi RX plus ACK/retry traffic, BLE stream, association/reconnect, simultaneous playback, USB detach, cold/warm permitted conditions and low battery. Record pack, board BAT, SYS and 3.3 V together to locate path drop and confirm the 0.20 V budget. A failed peak/current/efficiency bound requires lower demand or revised hardware.

Calibrate the ADC against measured loaded pack voltage and test the initial 3.65 V indicated shutdown threshold during bursts. Include static error, noise, filtering and software response; verify true pack voltage remains at least 3.4 V until shutdown. Do not infer usable runtime from nominal 390 mAh: capacity is specified at 0.2C with a different termination threshold, and this early stop deliberately leaves energy unused.

While playing a bounded test signal, capture BUCK_EN(TP8), SD_MODE(TP23),3.3V(TP4) and the I2S clocks during S1 OFF and simulated UVLO. SD_MODE must fall into shutdown before the clocks become invalid. Check switch bounce and slow supply ramps; U7 uses Schmitt inputs. Confirm mute holds when the gate rail is off, rather than relying solely on its internal output state.

Exercise long live streams, fresh arbitrary sounds and spoken instructions at 1m. Test host disconnect, dropped/out-of-order/corrupt packets, underrun, MCU reset and low battery. Each must mute, clear buffers and require a fresh stream start rather than replaying stale audio. Measure 48 kHz clock accuracy, latency/jitter,3–10 kHz spectral output, clipping, supply-noise sidebands and case resonances. Confirm intelligible speech at 1m in the intended quiet-room environment before increasing output limits.

Primary sources: [BQ24072T](https://www.ti.com/lit/ds/symlink/bq24072t.pdf), [TPS631000](https://www.ti.com/lit/ds/symlink/tps631000.pdf), [TPS3839](https://www.ti.com/lit/ds/symlink/tps3839.pdf), [MAX98357A filterless output and shutdown](https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf), [PUI speaker](https://puiaudio.com/file/specs-AS01508MR-6-R.pdf).
