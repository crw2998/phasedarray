# A3 circuit and review basis

A3 replaces A2's coin-cell/nRF supply with a protected rechargeable pouch, USB-C PowerPath charging, ESP32-C3, 3.3 V buck-boost supply and a lower-cost MAX98357A amplifier. A2 remains unchanged for comparison. The hierarchy separates USB, charger, regulator, controller and audio. Native USB supports flashing and serial/JTAG debugging without an extra bridge.

The selected module is ESP32-C3-MINI-1-N4, retaining the exact stocked prototype part. Espressif now marks it NRND; N4X is the recommended same-footprint successor but was not found in the captured JLC catalog. Do not substitute an `-A` ExpressLink variant: its preprogrammed security settings can prevent the intended download workflow. Check chip-revision support before adopting N4X later.

## Rails and startup

USB VBUS enters the BQ24072TRGTR at pin 13. Its true PowerPath supplies `VSYS` independently of battery charging and lets the battery supplement input-limited peaks. This **T** part has voltage-based TS; the non-T BQ24072 is not equivalent. VSYS is roughly battery+225 mV with USB, up to about 4.425 V nominal, and follows the battery through its internal path without USB. BAT is the protected pack positive, not the raw pouch terminal. The charge LED is powered from VSYS so its current is included in the charger's system budget.

R1=2.94k 1% sets about 303 mA fast charge. With TI's 797–975 AΩ programming factor and resistor tolerance, the modeled range is 268–335 mA, below the selected 350 mAh pack's 350 mA maximum charge rating. Its maximum resistor value 2.9694k stays below the specified 3k programming limit. The charger's USB100 input setting and system load can reduce actual charge current. In USB500, nominal termination is 10% of the programmed current; in USB100 it is 3.3%. TD is grounded and TMR intentionally unconnected, retaining termination and default safety timers. DPPM/thermal regulation can delay termination and slow the timers.

EN2 is grounded; EN1 is GPIO4 with an external 100k pull-down. Reset therefore returns to approximately 100 mA input mode. Firmware can select USB500 only under the explicit source policy in [firmware-interface.md](firmware-interface.md). The external TS divider adds about 0.1–0.15 mA directly from VBUS beyond U2's own current limit; strict 100.000 mA total-port compliance has not been established. This is a much smaller default burden than starting in USB500. The board requests no USB-PD voltage.

TPS631000DRLR makes 3.3 V from VSYS. R10=560k and R16=100k give 0.5×(1+560/100)=3.300 V nominal. MODE is tied to VSYS for fixed PWM; the entire expected VSYS range lies inside MODE's 6 V absolute maximum and is above its high threshold. The selected 1 uH Murata DFE252012P-1R0M=P2 is a TI-listed reference inductor. C4 is 22 uF input; C5/C6 are two 22 uF output parts. The captured Samsung DC-bias curve, with initial/temperature allowances, leaves about 26.75 uF effective combined output at 3.3 V versus TI's 10.4 uF minimum. Typical bias curves, aging and real transients still require measurement; see [the component analysis](../cost/README.md).

TPS3839**G33** monitors VSYS. Its falling threshold is 3.003–3.126 V over the specified temperature range, about 3.08 V nominal. The K33 variant has a different threshold and is not a substitute. S1 selects the supervisor output through 4.7k, or ground, onto buck EN; its common has a 100k pull-down. The resistor prevents a hard supervisor-output short if contacts overlap. OFF stops 3.3 V and the MCU while leaving charging available. The supervisor delay/hysteresis is not a low-battery latch: firmware must stop earlier and avoid repeated boot near cutoff.

A3 has no battery-side electronic current limiter. The regulator's current capacity satisfies the MCU supply recommendation but does not authorize drawing that current from the 350 mAh pack. The pack is rated 525 mA continuous; its protector is a fault backstop, not a normal 3.0 V cutoff. Moderate RF power, conservative audio limits and measured battery-side peaks are required before expanding the operating envelope.

## Cell temperature

Adafruit 4237 has two wires and no factory thermistor. The separate Semitec 103JT-025 must be bonded against the pouch as specified in the [battery handoff](../battery/README.md). J3 is two solder pads for that external sensor, not a PCB temperature sensor.

The network follows TI's voltage-TS application: VBUS →39k →NTC node;30k and the 10k/B3435 NTC from node to ground;100k from node to TS for the required input protection. A sensor open drives a cold fault; a short drives a hot fault. A fixed substitute resistor must not be fitted in service.

The tolerance model gives cold trips 2.23–6.49 °C and hot trips 33.08–37.83 °C. Actual Semitec R/T data gives a worst modeled TS/VBUS of 0.26470 at 0 °C, above the chip's 0.255 cold maximum; at 45 °C it gives 0.09995 maximum, below the 0.120 hot minimum. The nominal trip temperatures are 4.41 °C and35.42 °C; the earlier warm cutoff adds about5.5 °C margin for cell/sensor thermal lag compared with the previous network. These are conditional paper checks, not an unconditional safety proof. TI does not bound TS input leakage; the 100k series resistor leaves roughly 832 nA source-leakage margin at the hot boundary and379 nA sink margin at the cold boundary. Thermal contact, curve interpolation, manufacturing spread and input leakage must be qualified with resistance substitution and a temperature reference. CHG can stay low while temperature suspends charging, so LED state does not prove charge current is flowing.

## USB and MCU

J1 is the all-SMT GCT USB4110-GF-A with separately grounded shield stakes. Both orientations' D contacts join before the 22 ohm series resistors. D1 is ProTek SRV05-4-P-T7: four protected channels for D+, D−, CC1 and CC2; REF is VBUS and pin 2 is ground. Its internal TVS provides VBUS transient clamping. It is specified at 5.0 V stand-off; leakage at 5.25 V is not explicitly bounded, so test high-end 5 V sources and preserve conservative CC detection margins. This is an ESD design, not a USB-PD overvoltage isolation stage.

Each CC has its own 5.1k 1% Rd. The separate 1M/470k ADC dividers and 10nF filters let firmware conservatively identify a higher-current Type-C source. A tiny ADC injection current is possible while 3.3 V is switched off with USB attached; the high-value top resistors limit it to a few microamps. Measure OFF-state 3.3 V and current during bringup.

C3 module pad numbers are not the bare SoC pad numbers. All 22 grounds, including EP49, connect to GND. Fourteen NC pads remain isolated. GPIO2/8/9 have 10k pull-ups; BOOT grounds GPIO9. EN has 10k/1 uF RC and RESET. GPIO18/19 are reserved for native USB; ADC1 pins 0/1/3 handle CC and battery, avoiding ADC2 limitations while Wi-Fi runs. PGOOD uses GPIO20; GPIO21 remains a UART TX probe point.

## Audio

MAX98357AETE+T accepts 48 kHz standard I2S without MCLK. Hardware selects LEFT through the driven SD_MODE input. R21=2k limits SD_MODE current if VSYS falls below the 3.3 V control level. R22 holds the MCU request low during reset; U7 gates it with BUCK_EN, and R24 holds SD_MODE low. The 100k gain resistor to VSYS sets 3 dB.

The amplifier is on VSYS, outside the 3.3 V converter, reducing converter audio loading. Both speaker terminals are bridge switching outputs: neither is ground. Initial firmware must enforce the conservative post-EQ sample limits in the firmware contract. Do not send full-scale audio merely because the amplifier can deliver watts; the small speaker and battery define the usable level. Disconnect or underrun must mute and discard stale buffers. Mute before stopping clocks; LRCLK loss with BCLK still running can produce a large DC output.

## Hardware shutdown gate

S1 OFF and UVLO can remove the MCU supply asynchronously while the amplifier remains on VSYS. Firmware cannot guarantee the last BCLK/LRCLK edges during that decay. U7 therefore gates the request with the physical buck enable before it reaches SD_MODE. TI SN74LVC1G97DBVR has Schmitt inputs, accepts BUCK_EN above its3.3V supply up to5.5V, and supports partial-power-down. A plain74LVC1G08 was rejected because its input-slew requirement does not cover a slowly changing enable/contact gap.

The configured function is explicit: **IN1 pin1 grounded; IN0 pin3=AMP_EN; IN2 pin6=BUCK_EN; Y pin4=GATE_OUT; GND pin2; VCC pin5=3.3V.** TI's Table1 then gives Y=AMP_EN AND BUCK_EN. C23 provides local100nF decoupling.

The amplifier's internal92–108k shutdown pull-down alone is insufficient against the gate's worst10uA power-off leakage. R24=4.7k1% at SD_MODE and R21=2k1% in series give these conservative steady-state bounds:

| Condition | SD_MODE bound | Required threshold |
|---|---:|---:|
| Gate high, VOH≥2.4V | ≥1.648V | >1.500V maximum LEFT threshold |
| Gate low, VOL≤0.1V | ≤69.67mV | <80mV minimum shutdown threshold |
| Gate unpowered, Ioff≤10uA | ≤45.47mV | <80mV minimum shutdown threshold |

The resistive high-state load is below1mA, within TI's16mA VOH test load; the low-state current is below16uA, within its100uA VOL test load. These bounds include both resistor tolerances and the internal pull-down range. Controlled OFF/UVLO now forces a hardware mute while the3.3V rail still holds up. Still scope the actual order and timing. This is not an unconditional guarantee during arbitrary rail faults or intervals where the gate supply is outside its operating specification; firmware mute-before-clocks remains required for ordinary stops.

## Layout requirements passed to routing

- Put the C3 antenna at/over the board edge per Espressif's module guidance. Preserve the full all-layer antenna keepout and clearance from the battery, speaker metal, wires and conductive hardware. Plastic is not permission to put copper beneath it.
- Place C11/C12 at module 3 V3 with short ground returns. Connect the module's ground pads and exposed center area to the ground plane. Keep EN/strap lines quiet.
- Keep U2 IN/BAT/OUT bypasses and ground/thermal-pad connections short. Use grounded thermal vias and enough copper for linear charger dissipation; keep that heat away from the battery-contact NTC.
- Keep U3, L1, C4, C5/C6 and their ground paths compact. Minimize LX copper; route feedback from the output capacitor through quiet ground, away from LX, antenna and amplifier outputs.
- Put D1 at J1 with a short, low-inductance ground return. Route USB as a short coupled pair over continuous ground, joining duplicate connector contacts locally. Series resistors belong toward the MCU; avoid test-pad stubs.
- Put C21/C22 at the amplifier supply, connect all grounds and its exposed pad, and keep the two speaker outputs short and together. Keep speaker wiring away from antenna and NTC/ADC/feedback nodes.
- Keep copper, mask and acoustic baffle geometry compatible with the case's front seal. All placed SMT is on the rear face. Speaker and NTC are hand wired; the cell plugs into J2.
- Group signal test pads with local ground: USB, controller, I2S, power/NTC and speaker. No grounded probe clip may be connected to a speaker terminal.

Primary sources: [C3 module](https://documentation.espressif.com/esp32-c3-mini-1_datasheet_en.html), [C3 SoC/pin/ADC tables](https://documentation.espressif.com/esp32-c3_datasheet_en.html), [BQ24072T](https://www.ti.com/lit/ds/symlink/bq24072t.pdf), [TPS631000](https://www.ti.com/lit/ds/symlink/tps631000.pdf), [TPS3839](https://www.ti.com/lit/ds/symlink/tps3839.pdf), [MAX98357A](https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf), [SN74LVC1G97](https://www.ti.com/lit/ds/symlink/sn74lvc1g97.pdf), [ProTek SRV05-4](https://protekdevices.com/wp-content/uploads/datasheets/srv05_4.pdf), [USB4110](https://gct.co/connector/usb4110), [Semitec JT](https://www.semitec-global.com/products/thermistor_jt/).
