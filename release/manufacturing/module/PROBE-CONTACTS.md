# Module D1 probe contacts

Coordinates are millimetres, top view, +X right and +Y down. These are exposed copper contacts without paste or fitted components. The assembly map identifies exact origins; nearby printed references occupy available clear silk and may be displaced from their pad.

| Contact | Net / purpose | Centre X, Y | Diameter | Nearby ground | Centre spacing |
|---|---|---|---|---|---|
| TP1 | /MIC_CLK / MIC_CLK | 10.950, 23.850 | 0.60 | TP5.1 | 0.850 mm |
| TP2 | /MIC_DATA / MIC_DATA | 10.950, 22.150 | 0.60 | TP5.1 | 0.850 mm |
| TP3 | +1V8_MIC / +1V8_MIC | 12.048, 18.150 | 1.00 | TP6.1 | 1.248 mm |
| TP4 | GND | 6.000, 24.000 | 1.00 | — | — |
| TP5 | GND | 10.950, 23.000 | 0.60 | — | — |
| TP6 | GND | 10.800, 18.150 | 0.60 | — | — |

All signal contacts have an exposed ground contact within 3 mm. Ordinary ground vias are tented; they are not probe contacts. PCB body-hull screening shows no contact overlap with a package, but probe-barrel/fillet access still requires a fine tip and fitted-board inspection.

TP1/CLOCK and TP2/mic-side DATA lie on existing main conductors, 1.55 mm west of MK1 signal land centres and 1.05 mm west of the fixed package body. The old 3.68 mm DATA probe spur is removed. The R1 pulldown now lands on the clock mainline.

R2.1 (mic side) is at (10.01,22.15); R2.2 (cable side) is at (8.99,22.15). Use TP2 for the mic-side voltage and the exposed R2.2 solder land for cable-side voltage. Ground TP5 is 1.267 mm from R2.1 and 2.136 mm from R2.2. A fine or solder-in tip is required at the populated resistor. Comparing both sides supports branch-current/handoff observations; a single DATA node does not independently show which driver is high impedance.

TP3/TP6 is a general module rail pair; TP3 is about 4.16 mm from MK1.2. For local capacitor ripple, use the C1/C2 positive and negative solder lands with a short fine-tip loop: each capacitor has its own adjacent GND land. Do not use the remote TP4 clip lead for fast DATA or rail acceptance. The microphone body, sound port, underside support patches and fixture datums remain fixed.

Use the common `PROBE-ACCESS.md` plan. Complete branch budgets remain 30 pF CLOCK, 50 pF shared raw DATA, and 15 pF translated DATA, including traces, pads, IC/module/cable capacitance and all attached probes. The trace-only screen excludes pad/via/connector/harness and instrument loading. A 0.6 mm controller contact has a simple parallel-plate screen near 0.10 pF over the adjacent plane before fringing; this is not a guaranteed upper bound. Reserve 0.5 pF per added signal contact as unverified bookkeeping and measure the complete attachment. Module TP1/TP2 replace larger original contacts and remove routed spur copper.

Use low-capacitance active/solder-in probes for PDM and verify raw DATA input resistance, preferably ≥1 MΩ. An 8–12 pF passive probe can exceed the translated budget; small pads do not remove that restriction. Record population, harness, simultaneous probes and instrument R/C. Retain the 33 Ω/drive settings for measured bench tuning.

Use a floating DMM for DC controller/module ground offset, or a suitable differential probe for transients. Two ordinary earth-referenced scope grounds can parallel the cable return and alter a 10 mV offset. Source-clock/remote-DATA simultaneous timing measurements need the same grounding care. An external receiver contact does not reveal ESP internal capture phase; characterize it with firmware/known-pattern testing.

