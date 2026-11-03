# Primary sources and package checks

The source links below describe the selected parts. Parts/footprints are selected for an engineering prototype; supplier stock, procurement minimums and an assembly house's supported inventory have not been reserved or quoted.

| Ref | Selection and footprint | Verification |
|---|---|---|
| U1 | Raytac MDBT42Q-512KV2, `RF_Module:Raytac_MDBT42Q` | [Module datasheet revision P](https://www.raytac.com/upload/download_files/38a8a4a0aff945d8484507d60058109b.pdf), 16×10×2.2 mm; all 41 pad numbers compared with module assignment. Supply pin 11, GND pins 1/12/24/39, DEC4=9, DCC=10, XL1/2=13/14, reset35, SWCLK36, SWDIO37. P0.11/12/13/14 are25/26/27/28 and used for LRCK/SCK/SDOUT/AUDIO_EN. P0.25=2 reads POWER_OK. High-speed pins avoid Raytac's low-frequency-only GPIO list. |
| U2 | TI TPS3839G25DBZR, SOT-23 | [TI datasheet](https://www.ti.com/lit/ds/symlink/tps3839.pdf), pin 1=GND,2=push-pull RESET/POWER_OK,3=VDD; threshold 2.325 V nominal. Not connected directly to programmer reset, avoiding push-pull contention. |
| U3 | TI SN74AUP1G04DCKR, SC-70-5 | [TI datasheet](https://www.ti.com/lit/ds/symlink/sn74aup1g04.pdf),1=NC,2=A,3=GND,4=Y,5=VCC. NC marked intentionally open. Supply 0.8–3.6 V. |
| U4 | TI DAC7311IDCKR, SC-70-6 | [TI datasheet revision D](https://www.ti.com/lit/ds/symlink/dac7311.pdf),1=SYNC,2=SCLK,3=DIN,4=AVDD/VREF,5=GND,6=VOUT;2.0–5.5 V. C14/C17 provide 100 nF||1 µF near the actual supply pin. |
| U5 | TI TLV9002SIDGSR, VSSOP-10 | [TI datasheet](https://www.ti.com/lit/ds/symlink/tlv9002.pdf),1=OUT1,2=IN1−,3=IN1+,4=V−,5=SHDN1,6=SHDN2,7=IN2+,8=IN2−,9=OUT2,10=V+. The schematic combines two opamp triangles into one package symbol, preserving one physical U5. |
| U6 | TI SN74AUP1G08DCKR, SC-70-5 | [TI datasheet](https://www.ti.com/lit/ds/symlink/sn74aup1g08.pdf),1=A,2=B,3=GND,4=Y,5=VCC. Hardware AUDIO_EN AND POWER_OK; both amp shutdown pins driven together. |
| Q1 | Diodes Inc DMP1045U-7, SOT-23 | [Datasheet](https://www.diodes.com/assets/Datasheets/DMP1045U.pdf),1=gate,2=source,3=drain. Drain faces the switched battery, source faces protected VDD, gate GND. The body diode permits initial forward startup and blocks reversed-cell conduction. |
| Y1 | Abracon ABS06-32.768KHZ-6-T, 2×1.2 mm | [Datasheet](https://abracon.com/Resonators/ABS06.pdf),6 pF load option,90 kΩ ESR maximum in standard temperature range. C7/C8=9 pF are an estimate allowing pin/trace parasitics; confirm startup and frequency on the assembled board. |
| L1/L2/C4 | Murata LQM18PN100MFRL / LQG15HS15NJ02D,10 µH/15 nH plus 1 µF | The exact topology follows Raytac's reference circuit page 30: DCC→10 µH→15 nH→DEC4, with external 1 µF to GND. Raytac explicitly requests all three despite also describing internal DEC4 capacitance. Check inductor ordering against the PDF drawing; the smaller15 nH part is nearest DEC4. |
| BT1 | MPD BC-2003, stock BC2003 footprint | [Primary drawing](https://www.batteryholders.com/uploads/parts/BC-2003/datasheets/BC-2003-datasheet.pdf): two positive clip pads 23.81 mm apart,2.60×5.56 mm; negative exposed PCB contact. Clip is25.4×9.53 mm,3.56 mm high; inserted cell 20 mm diameter. Negative contact must be nickel/gold plated: use ENIG finish. Both pad1 lands are positive; central pad2 GND. |
| S1 | C&K PCM12SMTR, `SW_SPDT_PCM12` | [Primary drawing](https://www.ckswitches.com/media/1424/pcm.pdf), SPDT terminals1–2 or2–3; the unused throw is intentionally open.Mechanical mounting pads/holes are not signal pins. Actuator needs access through the case. |
| BZ1 | Murata PKLCS1212E4001-R1, stock PKLCS1212E footprint | [Primary application guide page 20](https://go.murata.com/rs/382-MEZ-125/images/K12EU-1_APP%20GUIDE%20-%20PV%20Inverter.pdf?version=0),12×12×3 mm side-port passive piezo. Square-wave/A-weighted response is not a flat-sine or speech guarantee. [Scheduled EOL2027-09-30](https://www.murata.com/en-us/products/sound/sounder/eol). Capacitance19.5 nF is reference-only, not a guaranteed acceptance range in the public product sheet. |

C1/C2 are Murata GRM32ER60J107ME20L, 100 µF 6.3 V X5R 1210 parts. Their DC-bias effective capacitance must be checked against manufacturer curves or measured; the pulse budget deliberately uses 80 µF effective total instead of 200 µF nominal. Small signal RC filters use C0G capacitors. Voltage ratings in the BOM exceed the approximately 3.3 V maximum cell rail. C11's 1 µF is an AC coupling part, with a 1 MΩ discharge path across BZ1. The package codes 0402, 0603 and 1210 used here are EIA sizes; the footprint names also include metric dimensions.

## Documented footprint corrections

The stock Raytac footprint has a small RF keepout under the module that also forbids its own intended GPIO pads40/41. Both KiCad9 and kicad-rs report those two pad violations. The board instance permits pads only in that small internal exclusion; it still forbids tracks, vias and copper pours there. The separate antenna exclusion still forbids all copper on every layer. Pads40/41 remain unconnected.

The stock BC2003 curved courtyard develops 10–30 µm endpoint gaps when the current kicad-rs writer roundtrips/flips its arcs. A conservative closed 26.9×20.496 mm rectangular courtyard replaces those arcs in the instance. Copper pads, polarity and holder geometry are unchanged. `generator/finish_footprints.py` reproduces these corrections. This is not a clearance-rule waiver.

A board-wide antenna rule area adds all-layer clearance across x0–33 mm,y0–4.8 mm, including the space beyond the module's own keepout. The battery/holder begins around y 18.75 mm, and all signal/power vias remain below the antenna region. Enclosure metal must obey the same physical exclusion.

## Fabrication and assembly

Use a conventional four-layer stackup,1.6 mm nominal thickness, minimum 0.15 mm tracks/clearance, and standard plated through vias. No controlled impedance is requested: the fastest exposed logic clock is 1 MHz over short traces. In1 carries GND, In2 carries VDD plus limited signal routing; F/B ground pours connect through stitching vias. Plane continuity and no isolated copper are release checks. **ENIG is required for the cell contact.** Do not substitute HASL for that pad. Do not apply paste to the central battery contact, and fit the CR2032 only after assembly/cleaning. Preserve the sounder's side port and follow its cleaning/reflow precautions; do not wet-clean or immerse it unless Murata's approval specification permits that process.

There is no claim of RF modular certification for the complete final assembly/enclosure; follow Raytac's integration instructions and applicable product requirements if this progresses beyond a lab calibration accessory.

C17 uses active TDK [C1005X5R1E105K050BC](https://product.tdk.com/en/search/capacitor/ceramic/mlcc/info?part_no=C1005X5R1E105K050BC), 1 µF 25 V X5R 0402, replacing an obsolete initial Murata selection without a footprint change. DC-bias capacitance is still a qualification input.

One ordinary through via under C16 uses 0.46 mm copper / 0.20 mm drill (0.13 mm annular ring). It sits between the two SMT lands, outside their apertures, with front/back tenting; it does not require filled-via or HDI fabrication. Retain tenting and verify the assembly preview. Other through vias use 0.60 / 0.30 mm. The small-via clearance and mask geometry were independently checked in KiCad 9.0.2.

## Switch access and opposite-side clearance

S1 is fitted on the front, and the battery retainer is on the back of a 1.6 mm PCB. The official KiCad PCM12 STEP model and manufacturer drawing show locating posts extending only 0.5 mm below the switch seating plane. They therefore stop 1.1 mm above the rear board surface (0.94 mm even at 1.44 mm board thickness), so the projected overlap with the bottom retainer does not create a body collision. The stock switch model offset is zero. The final 270-degree orientation points the lever toward the board interior; an enclosure needs a top-access slot rather than assuming side-wall actuation.

S1 electrical states are terminals 1–2 closed = ON and terminals 2–3 closed = OFF. The actuator direction is not marked until confirmed against the selected manufacturer drawing or by continuity on the assembled switch.
