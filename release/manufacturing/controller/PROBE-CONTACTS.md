# Controller E3 probe contacts

Coordinates are millimetres, top view, +X right and +Y down. These are exposed copper contacts without paste or fitted components. The assembly map identifies exact origins; nearby printed references occupy available clear silk and may be displaced from their pad.

| Contact | Net / purpose | Centre X, Y | Diameter | Nearby ground | Centre spacing |
|---|---|---|---|---|---|
| TP1 | +5V / +5V | 37.000, 66.000 | 1.00 | TP26.1 | 1.200 mm |
| TP2 | +3V3 / +3V3 | 59.000, 76.000 | 1.00 | TP25.1 | 1.924 mm |
| TP3 | +1V8_MIC / +1V8_MIC | 51.000, 91.000 | 1.00 | TP5.1 | 3.000 mm |
| TP4 | +5V_MIC / +5V_MIC | 51.000, 86.000 | 1.00 | TP6.1 | 3.000 mm |
| TP5 | GND | 54.000, 91.000 | 1.00 | — | — |
| TP6 | GND | 54.000, 86.000 | 1.00 | — | — |
| TP7 | /ESP32-S3 MCU/PDM_CLK / CLK_SRC | 41.600, 21.690 | 0.60 | TP17.1 | 2.610 mm |
| TP8 | /ESP32-S3 MCU/PDM_CLK / CLK_FAR_L | 33.050, 56.000 | 0.60 | TP18.1 | 1.350 mm |
| TP9 | /ESP32-S3 MCU/PDM_CLK / CLK_FAR_R | 58.025, 60.000 | 0.60 | TP19.1 | 1.463 mm |
| TP10 | /ESP32-S3 MCU/PDM_D0 / ESP_D0 | 35.100, 7.875 | 0.60 | TP20.1 | 1.963 mm |
| TP11 | /ESP32-S3 MCU/PDM_D1 / ESP_D1 | 35.100, 9.090 | 0.60 | TP21.1 | 2.944 mm |
| TP12 | /ESP32-S3 MCU/PDM_D2 / ESP_D2 | 35.100, 10.360 | 0.60 | TP21.1 | 2.823 mm |
| TP13 | /ESP32-S3 MCU/PDM_D3 / ESP_D3 | 34.800, 11.630 | 0.60 | TP21.1 | 2.984 mm |
| TP14 | +3V3 / ESP_3V3 | 32.950, 7.030 | 0.60 | TP22.1 | 1.662 mm |
| TP15 | +3V3 / SD_3V3 | 44.600, 26.400 | 0.60 | TP23.1 | 2.247 mm |
| TP16 | +1V8_MIC / 1V8_LOCAL | 47.500, 89.520 | 0.60 | TP24.1 | 1.280 mm |
| TP17 | GND | 41.600, 24.300 | 0.60 | — | — |
| TP18 | GND | 34.400, 56.000 | 0.60 | — | — |
| TP19 | GND | 57.600, 61.400 | 0.60 | — | — |
| TP20 | GND | 35.200, 5.915 | 0.35 | — | — |
| TP21 | GND | 32.300, 10.000 | 0.60 | — | — |
| TP22 | GND | 31.600, 8.000 | 0.60 | — | — |
| TP23 | GND | 45.800, 24.500 | 0.60 | — | — |
| TP24 | GND | 47.500, 90.800 | 0.60 | — | — |
| TP25 | GND | 60.750, 76.800 | 0.60 | — | — |
| TP26 | GND | 35.800, 66.000 | 0.60 | — | — |

All signal contacts have an exposed ground contact within 3 mm. Ordinary ground vias are tented; they are not probe contacts. PCB body-hull screening shows no contact overlap with a package, but probe-barrel/fillet access still requires a fine tip and fitted-board inspection.

TP7 is inline on the GPIO10 source-clock conductor, without an added signal stub. TP8 is inline near U35.2. TP9 is a short branch from U39.2: 0.8375 mm between centres; the IC land and contact copper cover most of that distance. TP10–TP13 are on the receiver nets **after** the 33 Ω series resistors R34/R35/R21/R14. D0–D2 transitions moved west of ESP solder lands. D3 retains its legal east-of-land transition at (37.525,11.63); the contact extends the receiving land west, leaving approximately 0.4 mm conductor beyond both exposed land/contact copper.

TP7 pad edge is approximately 0.44 mm from the ESP body. TP10–TP12 pad edges are about 0.40 mm from that body; TP14 is approximately 0.31 mm from C16. TP20 is a 0.35 mm GND solder-in contact with about 0.425 mm pad-edge-to-ESP-body clearance. Use fine/solder-in tips at these points. C16.2 is another exposed GND option for D0, about 2.85 mm from TP10, with capacitor-body access constraints. Keep probe-barrel metal out of the antenna keepout during RF qualification.

TP14 represents the ESP load branch near U5.2; TP15 is on the SD load branch above the socket; TP16 is at the local 1V8 regulator/capacitor branch. TP2/TP25 remains a general buck-area 3V3 pair. TP1/TP26 is the general switched 5V pair; use C4 terminals for the actual buck input bypass waveform. TP3/TP5 and TP4/TP6 are general/source rail pairs, not every load pin.

| Raw DATA pair | Existing contact | Translator target |
|---|---|---|
| raw_pair1 | R67.1 at [28.49, 34.0] | U40.3 |
| raw_pair2 | R68.1 at [22.49, 61.0] | U41.3 |
| raw_pair3 | R69.1 at [60.49, 33.0] | U42.3 |
| raw_pair4 | R70.1 at [69.49, 50.6] | U43.3 |

The DNP R67–R70 signal/GND lands support raw DATA measurements without another branch. Leave these parts unpopulated during the baseline waveform qualification. CTRL/FAULT/OE can be observed at the accessible original component/header lands listed in the common probe plan.

Use the common `PROBE-ACCESS.md` plan. Complete branch budgets remain 30 pF CLOCK, 50 pF shared raw DATA, and 15 pF translated DATA, including traces, pads, IC/module/cable capacitance and all attached probes. The trace-only screen excludes pad/via/connector/harness and instrument loading. A 0.6 mm controller contact has a simple parallel-plate screen near 0.10 pF over the adjacent plane before fringing; this is not a guaranteed upper bound. Reserve 0.5 pF per added signal contact as unverified bookkeeping and measure the complete attachment. Module TP1/TP2 replace larger original contacts and remove routed spur copper.

Use low-capacitance active/solder-in probes for PDM and verify raw DATA input resistance, preferably ≥1 MΩ. An 8–12 pF passive probe can exceed the translated budget; small pads do not remove that restriction. Record population, harness, simultaneous probes and instrument R/C. Retain the 33 Ω/drive settings for measured bench tuning.

Use a floating DMM for DC controller/module ground offset, or a suitable differential probe for transients. Two ordinary earth-referenced scope grounds can parallel the cable return and alter a 10 mV offset. Source-clock/remote-DATA simultaneous timing measurements need the same grounding care. An external receiver contact does not reveal ESP internal capture phase; characterize it with firmware/known-pattern testing.

