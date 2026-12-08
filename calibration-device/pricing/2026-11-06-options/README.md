# Cost-optimization options — 6 November 2026

These are architecture and sourcing options, not implemented changes to A2. The current PCB, schematic and case remain the reviewed A2 version. No component substitution or new operating window has been qualified.

## One-sided component assembly

Putting automatically assembled components on one face is a useful first cost reduction. The PCB may retain four copper layers. [JLC's current service limits](https://jlcpcb.com/capabilities/pcb-assembly-capabilities) permit one-sided Economic assembly and require Standard for both sides. Economic eligibility also depends on actual selected parts and process requirements. Its quantity limit is 50 units.

[Published fees](https://jlcpcb.com/help/article/pcb-assembly-price): Standard setup/stencil falls from $51.12+$16.42 for both sides to $25.56+$8.21 for one. That alone saves $33.77 per batch. Economic setup/stencil is $8.18+$1.53, with $3.07 loading per Extended part rather than $1.53 for all Standard parts; an all-Extended BOM can consume much of the apparent saving. Use eligible Basic/Preferred parts where electrically appropriate. Economic handling also avoids Standard's minimum panel dimensions and some fixture costs. Never assume that one-sided placement alone guarantees Economic eligibility.

The existing case uses the front of the PCB as a sealed acoustic baffle, so the 22.4 mm circle cannot simply be filled with moved components. Its battery and large reservoirs currently occupy the back. A one-sided assembly revision requires a new placement/case study and could need modestly more footprint. A first-prototype option is to fit the large battery clip by hand; that would need an explicit local assembly plan.

## Current public catalog observations

JLC's public component API returned these USD prices. JSON snapshots retain the matched manufacturer names, stock and price tiers.

| Item | Single-piece price | Price at quantity 100 | Implication |
|---|---:|---:|---|
| ESP32-C3-MINI-1-N4, C2838502 | 3.0515 | 2.1331 | Candidate radio/MCU for a revised power architecture |
| ESP32-C3-WROOM-02-N4, C2934560 | 3.3118 | 2.4376 | Alternative module format |
| ESP32-C6-MINI-1-N4, C5736265 | 4.0927 | 2.9926 | More costly than C3; no demonstrated need here |
| ESP32-S3-MINI-1-N8, C2913206 | 4.7377 | 3.3658 | Larger system resources than the speaker currently needs |
| Current MAX98360AEFB+T, C4988888 | 6.9346 | 4.8523 | Cost driver |
| Candidate MAX98357AETE+T, C910544 | 1.3097 | 0.8742 | About $5.62 reduction singly; requires new footprint/control/gain/audio-clock review |
| Current XFL4020-222MEC, C122469 | 4.1238 | 3.3478 | Cost driver |
| Candidate Bourns SRN4018-2R2M, C913207 | 0.3522 | 0.2811 | About $3.77 reduction singly; different land pattern; verify converter ripple/saturation/losses |
| Current 6TPE330MIL, C134173 | 1.5143 | 0.9004 | Three parts; bulk buffering cannot be deleted without a new transient/power analysis |

The inductor result also contained a differently named NRSE4018 part; its price is not attributed to Bourns. API keyword matches are not automatically approved substitutes. TI's [TPS63900 datasheet](https://www.ti.com/lit/ds/symlink/tps63900.pdf) permits other inductors selected for actual peak current and recommends 20% saturation margin; XFL4020 is one reference option. The [Bourns data](https://www.bourns.com/docs/product-datasheets/srn4018.pdf) gives 3 A saturation and 44 mΩ maximum DCR for SRN4018-2R2M. The [MAX98357 documentation](https://www.analog.com/en/products/MAX98357A.html) confirms the relevant I2S amplifier family; complete electrical compatibility has not been established. None is a drop-in footprint substitution.

## ESP32 tradeoff

ESP32-C3 has enough processing, memory, I2S/DMA and Wi-Fi/BLE capability for the intended custom live audio transport. It also reuses the ESP-IDF/esptool workflow used by the array. Its module is 13.2 × 16.6 × 2.4 mm, compared with the existing Raytac module's nominal 10 × 16 × 2.2 mm. [Espressif's module datasheet](https://documentation.espressif.com/esp32-c3-mini-1_datasheet_en.html) specifies 3.0–3.6 V and recommends an external supply capable of 0.5 A; that is source capacity, not continuous consumption.

The [C3 chip data](https://documentation.espressif.com/esp32-c3_datasheet_en.html) lists typical CPU-running modem-sleep consumption 17 mA at 80 MHz and 23 mA at 160 MHz with peripheral clocks disabled. Firmware can lower average consumption, but these figures are already above A2's 3–8 mA MCU/radio allocation before adding audio/radio events. [Espressif's BLE power-save example](https://github.com/espressif/esp-idf/blob/master/examples/bluetooth/nimble/power_save/README.md) is not a continuous-I2S streaming power measurement. Its sleeping averages cannot be substituted for this application's active load.

One CR2032R with A2's converter with a 25 mA input limit converter is therefore an unattractive ESP32 choice without measured contrary evidence. Two coin cells would require a fresh power topology and energy/transient analysis. A small protected LiPo with an appropriate regulator/charger, or USB power for bench use, is a more plausible ESP32 direction if the user relaxes the coin-cell constraint. The current regulator/supervisor and3.2 V droop envelope cannot simply be reused: the ESP module's 3.0 V minimum is higher than the current 2.63 V hardware gate.

## Cost targets for the proposed ESP32 direction

With one-sided assembly, catalog-first sourcing, a cheaper qualified amplifier/power network and a small LiPo/USB power architecture, reasonable planning targets for the assembled PCB are **$40–80 each for two**, **$15–25 at ten**, and **$10–15 at one hundred**. These are targets for a redesigned BOM/layout, not quotes or demonstrated build costs. They exclude shipping/tax, speaker, battery, printed enclosure, final assembly and firmware tools. Allow roughly $8–15 in additional device materials for a small rechargeable-cell version; actual cell/charger/mechanical selection remains open. The one-hundred-unit scenario uses Standard assembly rather than assuming Economic service above its quantity limit.

Changing the radio alone saves only a few dollars. The larger opportunities are the amplifier, inductor, one-sided assembly, eliminating procurement-only parts and—if a different battery is accepted—simplifying the unusually constrained coin-cell power and reservoir network. Preserve live arbitrary audio and the 1 m speech requirement throughout optimization. This cost direction requires a revised power budget and physical acoustic acceptance.
