# A4 circuit and review basis

A4 adapts the reviewed A3 rechargeable ESP32-C3 design to the JLC-stocked FLYOUNG FLY.502728.390 protected 390 mAh pouch (C5154896). A3 and A2 remain unchanged. USB-C PowerPath charging, the 3.3 V buck-boost supply and MAX98357A amplifier are retained. The hierarchy separates USB, charger, regulator, controller and audio. Native USB supports flashing and serial/JTAG debugging without an extra bridge.

The selected module is ESP32-C3-MINI-1-N4, retaining the exact stocked prototype part. Espressif now marks it NRND; N4X is the recommended same-footprint successor but was not found in the captured JLC catalog. Do not substitute an `-A` ExpressLink variant: its preprogrammed security settings can prevent the intended download workflow. Check chip-revision support before adopting N4X later.

## Rails and startup

USB VBUS enters the BQ24072TRGTR at pin 13. Its true PowerPath supplies `VSYS` independently of battery charging and lets the battery supplement input-limited peaks. This **T** part has voltage-based TS; the non-T BQ24072 is not equivalent. VSYS is roughly battery+225 mV with USB, up to about 4.425 V nominal, and follows the battery through its internal path without USB. BAT is the protected pack positive, not the raw pouch terminal. The charge LED is powered from VSYS so its current is included in the charger's system budget.

R1=2.94k 1% sets about 303 mA fast charge. With TI's 797–975 AΩ programming factor and resistor tolerance, the modeled range is 268–335 mA, below the selected 390 mAh pack's 390 mA maximum charge rating. Its maximum resistor value 2.9694k stays below the specified 3k programming limit. The charger's USB100 input setting and system load can reduce actual charge current. In USB500, nominal termination is 10% of the programmed current; in USB100 it is 3.3%. TD is grounded and TMR intentionally unconnected, retaining termination and default safety timers. DPPM/thermal regulation can delay termination and slow the timers.

EN2 is grounded; EN1 is GPIO4 with an external 100k pull-down. Reset therefore returns to approximately 100 mA input mode. Firmware can select USB500 only under the explicit source policy in [firmware-interface.md](firmware-interface.md). The external TS divider adds about 0.1–0.15 mA directly from VBUS beyond U2's own current limit; strict 100.000 mA total-port compliance has not been established. This is a much smaller default burden than starting in USB500. The board requests no USB-PD voltage.

TPS631000DRLR makes 3.3 V from VSYS. R10=560k and R16=100k give 0.5×(1+560/100)=3.300 V nominal. MODE is tied to VSYS for fixed PWM; the entire expected VSYS range lies inside MODE's 6 V absolute maximum and is above its high threshold. The selected 1 uH Murata DFE252012P-1R0M=P2 is a TI-listed reference inductor. C4 is 22 uF input; C5/C6 are two 22 uF output parts. The reused CL21A226MAQNNNE 0805 parts replace the larger A3 capacitors. The captured Samsung DC-bias curve, with −20% initial, −15% temperature and an added 10% aging allowance, gives about 17.87 uF combined output at the qualified 3.40 V rail ceiling versus TI's 10.4 uF minimum. Use 4.51 V as the SYS capacitor corner: TI's 4.24 V maximum battery regulation plus its 270 mV maximum OUT tracking offset, rather than nominal 4.425 V. Each 22 uF part then retains about 7.19 uF; C8 parallels C21 at the amplifier to provide about 14.37 uF modeled bulk bypass. The reproducible [capacitor-window calculation](../cost/capacitor-window.json) binds these checks to the current BOM and archived curves. Typical bias curves, aging and real transients still require measurement; see [the component analysis](../cost/README.md).

TPS3839**G33** monitors VSYS. Its falling threshold is 3.003–3.126 V over the specified temperature range, about 3.08 V nominal. The K33 variant has a different threshold and is not a substitute. S1 selects the supervisor output through 10k, or ground, onto buck EN; its common has a 100k pull-down. The resistor prevents a hard supervisor-output short if contacts overlap. OFF stops 3.3 V and the MCU while leaving charging available. The supervisor delay/hysteresis is not a low-battery latch: firmware must stop earlier and avoid repeated boot near cutoff.

A4 has no battery-side electronic current limiter. The protected pack permits at most 390 mA discharge, with no separately qualified pulse allowance. Its PCM's ampere-scale fault trip is not a usable operating-current rating, and its 2.30–2.60 V undervoltage trip is below the cell's 3.0 V discharge cutoff. Retain the regulator's ≥500 mA supply capability for MCU transients; constrain operating modes to the pack rather than deliberately weakening the supply. The initial battery-current target is 350 mA, with scope qualification required before battery-only radio use.

BT1 is a real offboard, BOM-included battery symbol with explicit wires to J2 pin 1 (+BATT) and pin 2 (GND). It has no PCB footprint or position-file entry. J2 remains the serviceable SMT PH header. The factory pack has 33±5 mm AWG28 tinned leads, not a PH plug. Remove the tinned ends and fit a genuine JST PHR-2 housing and correctly qualified PH contacts after reflow; never crimp tinned strands. Contact selection depends on measured insulation diameter, as detailed in the assembly instructions.

The charger's specified 4.16–4.24 V float range must be checked against the pack's nominal 4.2 V charge specification and 4.23–4.35 V PCM overcharge-trip range. Early protector trips or charge cycling are possible at tolerance extremes; obtain supplier compatibility confirmation and measure actual charge voltage/termination. The USB500 termination current is nominally about 30 mA, while the pack's capacity-test termination is 7.8 mA. Consequently, rated 390 mAh usable capacity and runtime are not established by the schematic.

## Conditional battery operating window

This is a defined qualification window, not a guaranteed PVT current bound from typical radio plots. The parent current model budgets true loaded battery voltage ≥3.4 V, total battery-to-SYS drop ≤0.20 V, SYS ≥3.2 V, regulated rail ≤3.40 V and conversion efficiency ≥85%. The voltage/drop/efficiency bounds must be measured at the actual load, temperature and state of charge. TPS631000's 495–505 mV feedback specification and 1% 560k/100k divider give a static maximum of 3.39013 V; the remaining margin to 3.40 V does not establish a transient-overshoot bound. BQ24072T specifies at most 100 mV BAT-to-OUT drop at 1 A and VBAT>3 V; the extra drop allowance includes the pack wiring, contacts and dynamic effects rather than assuming the typical FET resistance is universal.

At the worst qualified SYS and rail limits, the battery-current calculation is `I_BAT = 3.40×I_3V3/(3.2×0.85) + I_SYS_DIRECT`:

| Mode to qualify | 3.3 V peak allocation | Direct SYS allocation | Modeled battery current |
|---|---:|---:|---:|
| Runtime radio/audio concurrency | 250 mA | 33 mA | 345.5 mA |
| Startup at reduced PHY power, amp muted | 270 mA | 5 mA | 342.5 mA |
| Unrestricted 350 mA rail stress, amp muted | 350 mA | 5 mA | 442.5 mA: outside pack rating |

The full 350 mA rail stress with 33 mA direct load would be 470.5 mA. Hardware can supply this demand; the battery cannot be authorized to. A 2 dBm runtime Wi-Fi cap, 10 dBm PHY-initialization cap and conservative audio limiting make the lower modes plausible, but neither datasheet typical currents nor those settings guarantee the allocated peaks. First full RF calibration requires a qualified USB500 source with the amp muted. RX streaming includes ACK transmissions, retries and reconnects; all need current captures. The 33 mA direct allocation includes amplifier carrier/quiescent current and other SYS loads, not just baseband speaker power.

Firmware initially stops at 3.65 V indicated battery. Qualification must demonstrate that ADC/divider error, noise, filter lag and transient droop cannot allow true loaded pack voltage below 3.4 V before shutdown; an estimated 0.16 V static ADC/divider allowance alone is not that demonstration. This early stop sacrifices capacity to preserve the modeled current margin. If current, voltage, efficiency or acoustic requirements do not fit the window, lower demand or revise the power source; do not relabel typical values as guaranteed maxima.

## Cell temperature

FLY.502728.390 has two wires and no factory thermistor. The separate Semitec 103JT-025 must be bonded against the pouch as specified in the [battery handoff](../battery/README.md). J3 is two solder pads for that external sensor, not a PCB temperature sensor.

The network follows TI's voltage-TS application: VBUS →49.9k →NTC node;100k and the 10k/B3435 NTC from node to ground;100k from node to TS for the required input protection. A sensor open drives a cold fault; a short drives a hot fault. A fixed substitute resistor must not be fitted in service.

The exact-inventory network narrows room-temperature charging further: modeled cold trips 6.19–9.14 °C and hot trips 30.17–34.30 °C, nominally 7.68/32.20 °C. At the pack's 0 °C boundary, worst modeled TS/VBUS is 0.29705, above the chip's 0.255 cold maximum; at 45 °C it is at most 0.08787, below the 0.120 hot minimum. The 100k protection resistor leaves conditional leakage allowances about 1.58 uA sink at cold and 1.33 uA source at hot. TI does not provide a maximum TS leakage; these are qualification requirements, not guaranteed measured leakage. The model uses primary Semitec R/T interpolation plus specified R25/B tolerances and resistor/threshold corners. Thermal attachment, unbounded curve error and lag require resistance substitution and real-cell temperature tests. This intentionally trades cool/hot charging availability for reuse and guard margin. CHG can remain low during a temperature suspension, so LED state does not prove charge current is flowing.

## USB and MCU

J1 reuses the controller's HRO TYPE-C-31-M-12 (C165948), with signal contacts assembled by SMT and mechanical shell tabs in plated holes. Its body and footprint differ from A3's GCT part; the local footprint, USB launch and case opening must be reviewed against the HRO drawing. D1 reuses Semtech SRV05-4.TCT (C13612), not a same-name part from another maker: pins 1/3/4/6 protect D+/D−/CC1/CC2, pin 5 is VBUS and pin 2 ground. The internal TVS provides VBUS transient clamping. Its 5 V stand-off and unbounded 5.25 V leakage still require checking high-end 5 V sources and conservative CC detection. This is ESD protection, not USB-PD overvoltage isolation.

C1=4.7 uF plus C7=1 uF reuse stocked 0402 parts at VBUS. Positive nominal tolerances total 6.74 uF, below the 10 uF USB attachment-capacitance limit before the small parasitic/filter contribution. Their screened effective sum is about 1.36 uF at the high input-voltage corner, including tolerance, temperature and aging allowances. Qualify actual input transients and startup. C13 uses the stocked 0402 1 uF; its reduced effective capacitance leaves a modeled EN RC time about 5 ms, still subject to power-up/reset tests.

Each CC has its own 5.1k 1% Rd. The separate 1M/(100k+100k) ADC dividers and 4.7nF filters let firmware conservatively identify a higher-current Type-C source. A tiny ADC injection current is possible while 3.3 V is switched off with USB attached; the high-value top resistors limit it to a few microamps. Measure OFF-state 3.3 V and current during bringup.

C3 module pad numbers are not the bare SoC pad numbers. All 22 grounds, including EP49, connect to GND. Fourteen NC pads remain isolated. GPIO2/8/9 have 10k pull-ups; BOOT grounds GPIO9. EN has 10k/1 uF RC and RESET. GPIO18/19 are reserved for native USB; ADC1 pins 0/1/3 handle CC and battery, avoiding ADC2 limitations while Wi-Fi runs. PGOOD uses GPIO20; GPIO21 remains a UART TX probe point.

## Audio

MAX98357AETE+T accepts 48 kHz standard I2S without MCLK. Hardware selects LEFT through the driven SD_MODE input. R21=1k limits SD_MODE current if VSYS falls below the 3.3 V control level. R22 holds the MCU request low during reset; U7 gates it with BUCK_EN, and R24 holds SD_MODE low. The 100k gain resistor to VSYS sets 3 dB.

The amplifier is on VSYS, outside the 3.3 V converter, reducing converter audio loading. Both speaker terminals are bridge switching outputs: neither is ground. Initial firmware must enforce the conservative post-EQ sample limits in the firmware contract. Do not send full-scale audio merely because the amplifier can deliver watts; the small speaker and battery define the usable level. Disconnect or underrun must mute and discard stale buffers. Mute before stopping clocks; LRCLK loss with BCLK still running can produce a large DC output.

## Hardware shutdown gate

S1 OFF and UVLO can remove the MCU supply asynchronously while the amplifier remains on VSYS. Firmware cannot guarantee the last BCLK/LRCLK edges during that decay. U7 therefore gates the request with the physical buck enable before it reaches SD_MODE. TI SN74LVC1G97DBVR has Schmitt inputs, accepts BUCK_EN above its3.3V supply up to5.5V, and supports partial-power-down. A plain74LVC1G08 was rejected because its input-slew requirement does not cover a slowly changing enable/contact gap.

The configured function is explicit: **IN1 pin1 grounded; IN0 pin3=AMP_EN; IN2 pin6=BUCK_EN; Y pin4=GATE_OUT; GND pin2; VCC pin5=3.3V.** TI's Table1 then gives Y=AMP_EN AND BUCK_EN. C23 provides local100nF decoupling.

The amplifier's internal92–108k shutdown pull-down alone is insufficient against the gate's worst10uA power-off leakage. R24=2.2k1% at SD_MODE and R21=1k1% in series give these conservative steady-state bounds:

| Condition | SD_MODE bound | Required threshold |
|---|---:|---:|
| Gate high, VOH≥2.4V | ≥1.627V | >1.500V maximum LEFT threshold |
| Gate low, VOL≤0.1V | ≤68.75mV | <80mV minimum shutdown threshold |
| Gate unpowered, Ioff≤10uA | ≤21.78mV | <80mV minimum shutdown threshold |

The resistive high-state load is below1.5mA, within TI's16mA VOH test load; the low-state current is below33uA, within its100uA VOL test load. These bounds include both resistor tolerances and the internal pull-down range. Controlled OFF/UVLO now forces a hardware mute while the3.3V rail still holds up. Still scope the actual order and timing. This is not an unconditional guarantee during arbitrary rail faults or intervals where the gate supply is outside its operating specification; firmware mute-before-clocks remains required for ordinary stops.

## Inventory reuse decisions

The charge-setting 2.94k and feedback 560k resistors remain new exact values. Synthesizing ISET adds charge-critical failure paths; lowering the nominal rail to 3.25 V through a shared-value network loses useful MCU droop headroom. These two precision types justify keeping the simpler reviewed circuits. The noncritical ILIM resistor is 2.2k, within its programming range; with EN2 grounded it does not alter the USB100/500 selections. R7=1k drives the reused green LED; brightness remains a prototype check. R8=10k still isolates the supervisor if switch contacts overlap; worst VOH/divider/leakage calculation gives BUCK_EN about 2.32 V minimum near the lowest UVLO threshold. Schmitt transition thresholds are specified at discrete supply points, so slow-ramp enable/mute behavior remains a measurement requirement rather than a claimed interpolated PVT bound.

R21/R24 retain LEFT/shutdown margins despite reusing 1k/2.2k. At the qualified supply floor the SD divider is below SYS+0.3 V even when driven high; abnormal clamp current bounded only by a 3.40 V gate rail and 990 ohm resistor would be under 3.44 mA versus the amplifier's 20 mA absolute input-current limit. That observation does not certify all fault sequencing or clamp voltage. ADI's approximately 2k series recommendation remains relevant if future changes remove the pulldown or lower SYS. Scope OFF/UVLO before accepting the revised parts.

All three ADCs use 1M top and two series 100k lower resistors: nominal ratio 1/6, independent 1% corners 0.163907–0.169463. At 4.24 V pack voltage the highest ADC input is 718.53 mV, inside C3's calibrated 0 dB 750 mV range. Calibrated ±10 mV ADC error becomes ±60 mV referred to the pack; divider error adds roughly 61 mV at 3.65 V. Retain the prior 0.16 V static guard until measured. The 4.7nF CC filters have nominal 0.783 ms time constant; the 100nF battery filter is 16.67 ms. Noise, source impedance and RF-active behavior still need qualification. USB series resistors are now 22 ohm ±5% (20.9–23.1 ohm): the nominal value is within Espressif's 22/33 ohm guidance, but USB operation in both orientations is still a required physical test.

## Layout requirements passed to routing

- Put the C3 antenna at/over the board edge per Espressif's module guidance. Preserve the full all-layer antenna keepout and clearance from the battery, speaker metal, wires and conductive hardware. Plastic is not permission to put copper beneath it.
- Place C11/C12 at module 3 V3 with short ground returns. Connect the module's ground pads and exposed center area to the ground plane. Keep EN/strap lines quiet.
- Keep U2 IN/BAT/OUT bypasses and ground/thermal-pad connections short. Use grounded thermal vias and enough copper for linear charger dissipation; keep that heat away from the battery-contact NTC.
- Keep U3, L1, C4, C5/C6 and their ground paths compact. Minimize LX copper; route feedback from the output capacitor through quiet ground, away from LX, antenna and amplifier outputs.
- Put D1 at J1 with a short, low-inductance ground return. Route USB as a short coupled pair over continuous ground, joining duplicate connector contacts locally. Series resistors belong toward the MCU; avoid test-pad stubs.
- Put C21/C22 at the amplifier supply, connect all grounds and its exposed pad, and keep the two speaker outputs short and together. Keep speaker wiring away from antenna and NTC/ADC/feedback nodes.
- Keep copper, mask and acoustic baffle geometry compatible with the case's front seal. All placed SMT is on the rear face. Speaker and NTC are hand wired; the cell plugs into J2.
- Group signal test pads with local ground: USB, controller, I2S, power/NTC and speaker. No grounded probe clip may be connected to a speaker terminal.

Primary sources: [C3 module](https://documentation.espressif.com/esp32-c3-mini-1_datasheet_en.html), [C3 SoC/pin/ADC tables](https://documentation.espressif.com/esp32-c3_datasheet_en.html), [BQ24072T](https://www.ti.com/lit/ds/symlink/bq24072t.pdf), [TPS631000](https://www.ti.com/lit/ds/symlink/tps631000.pdf), [TPS3839](https://www.ti.com/lit/ds/symlink/tps3839.pdf), [MAX98357A](https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf), [SN74LVC1G97](https://www.ti.com/lit/ds/symlink/sn74lvc1g97.pdf), [Semtech SRV05-4](https://www.semtech.com/uploads/documents/srv05-4.pdf), [HRO TYPE-C-31-M-12](https://www.lcsc.com/datasheet/C165948.pdf), [Espressif USB guidance](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32c3/schematic-checklist.html), [Semitec JT](https://www.semitec-global.com/products/thermistor_jt/).
