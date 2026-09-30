# E4 DCK package and land pattern review

U32–U39 use Texas Instruments SN74AUC1G125DCKR, DCK / SC-70-5, replacing DBVR / SOT-23-5. The released footprint is cached in `cad/footprints/Package_TO_SOT_SMD.pretty/TI_SN74AUC1G125_DCK.kicad_mod`; it is based on the installed SOT-353 geometry with the pads adjusted to the TI DCK recommended land pattern.

The official TI DCK0005A drawing is [MPDS025 Rev. K](https://www.ti.com/lit/pdf/mpds025), page 2. Its recommended pattern gives pads 0.95 × 0.40 mm and the 2.2 mm horizontal callout is the center-to-center spacing of the two pad rows, so their X centers are ±1.10 mm. The north/south pad rows are centered at Y=±0.65 mm. All eight instances use identical pad geometry and relative pad orientation; U32–U35 are placed 180° so pin numbering stays aligned with the schematic and copper routes.

JLCPCB's public catalog listed exact TI SN74AUC1G125DCKR as C2675511 with 1,564 public stock, least patch quantity 5, and loss number 0 at the 2026-09-30 snapshot. The design requires eight placements per controller; confirm the exact TI manufacturer and selectable quantity at checkout. Do not choose a similarly named third-party `SN74AUC1G125DCKR-TP`.
