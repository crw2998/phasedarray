# Capacitor bias review

Reviewed September 29, 2026 using Samsung's embedded typical characteristic data. The extracted chart data are retained under `datasheets/`. The estimates below are engineering screens, not guaranteed limits: multiplying a typical bias curve by initial tolerance and the dielectric's temperature allowance does not establish a production corner model or include aging.

| Position | Selected part | Operating bias | Typical capacitance | Tolerance/temperature screen |
|---|---|---|---|---|
| C25, C49, former | CL05A105KA5NQNC, 1 µF, 25 V, X5R, ±10%, 0402 | 5.00 V | 0.391 µF | 0.299 µF |
| C25, C49, release | CL05A475MA5NUNC, 4.7 µF, 25 V, X5R, ±20%, 0402 | 5.00 V | 1.707 µF | 1.161 µF |
| C25, C49, release | Same | 5.479 V | 1.550 µF | 1.054 µF |
| C10, unchanged | CL05A225MQ5NSNC, 2.2 µF, 6.3 V, X5R, ±20%, 0402 | 1.782–1.892 V | 1.513–1.457 µF | 1.029–0.990 µF |

Screens use nominal capacitance × typical retained fraction × 0.90 or 0.80 initial tolerance × 0.85 temperature factor. The larger C25/C49 part fits the existing 0402 lands; its maximum height is covered by the general component clearance. No routing or source-net changes are needed. The replacement is in mass production in the manufacturer catalog; exact distributor sourcing remains a procurement check.

The [TPS7A20 Rev H](https://www.ti.com/lit/ds/symlink/tps7a20.pdf), Table 5.3 footnotes, specifies 0.47 µF minimum effective output capacitance and 200 µF maximum for stability. It recommends at least 0.47 µF effective input capacitance to limit effects of source impedance. Its main table lists 1 µF nominal; earlier shorthand of 1 µF effective was conservative. C10 retains useful local margin without relying on attached microphone modules. The distributed rail capacitance remains well below 200 µF.

C49 is exposed to USB VBUS through F1. E2 also adds C59, a local 100 nF bypass on the raw VBUS side at the USBLC6 ESD protector. A conservative no-bias screen is 4.7 × 1.20 × 1.15 + 0.10 × 1.10 × 1.15 = **6.61 µF**, below the design's 10 µF pre-switch allocation. C25 is behind the switched supply. Verify startup and transient response with the intended cable, supply and microphone populations.

Manufacturer characteristic pages: [former 1 µF part](https://product.samsungsem.com/mlcc/CL05A105KA5NQN.do), [replacement 4.7 µF part](https://product.samsungsem.com/mlcc/CL05A475MA5NUN.do), [local 2.2 µF output part](https://product.samsungsem.com/mlcc/CL05A225MQ5NSN.do). All graphs identify their data as typical; the DC-bias measurement uses 1 kHz, 1 Vrms. Small-signal operating capacitance and transient behavior remain prototype checks.
