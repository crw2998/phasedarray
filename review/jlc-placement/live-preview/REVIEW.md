# JLCONE placement preview — controller E4 / microphone D1

Reviewed 30 September–1 October 2026 in the signed-in JLCONE desktop. Both boards used the exact existing Gerbers/BOMs and the supplier-mapped candidate CPLs. No individual component was moved or rotated in JLCONE, no CAD geometry changed, and no order was placed.

**Result: the supplier-mapped CPLs pass the available preorder visual checks.** This is a preorder reference preview, not JLCPCB's final production placement/DFM approval. The viewer states that final DFM becomes available in Order History 4–6 hours after placing an order. Its images cannot expose every underside LGA contact. Retain explicit production-file and placement confirmation, disable automatic confirmation, and review that final result before production.

The machine-readable [review record](review.json) binds this assessment to the source boards, BOMs, Gerbers, candidate CPLs and screenshots by SHA-256. The older blocked candidate manifest is historical numerical mapping evidence; this record supplies the subsequent live review.

## Controller

JLCONE matched all 111 SMT placements. These checks agree with the numbered-pad mapping and CAD assembly reference:

| Parts | Live preview result | Evidence |
|---|---|---|
| U5 ESP32 | Corrected Y origin places the body and perimeter leads on the footprint; pin 1 agrees. Antenna projects into/beyond the north notch. | `controller-U5.png` |
| U32–U35 | 90° CPL: three leads on the right, two on the left; pin-1 indicator at lower right agrees with the CAD triangle. | `controller-left-U32-U34.png`, `controller-U35-close.png` |
| U36–U39 | 270° CPL: three leads left, two right; pin-1 indicator upper left agrees. Leads overlap the custom DCK lands. The supplier land-center residual is not a placement shift to apply. | `controller-right-interface.png` |
| U1, U2, U31 | 90°, 270°, 270° respectively; lead rows/body and pin-1 indicators agree. | `controller-U1.png`, `controller-U2-U4.png`, `controller-U31.png` |
| U4, U25, U26 | 180° CPL; bodies and pin-1 indicators agree. | `controller-U2-U4.png`, `controller-U25.png`, `controller-U26.png` |
| U40–U43 | 270°, 270°, 90°, 90° respectively; lead rows and pin-1 indicators agree. | individual U40–U43 screenshots |
| U24 BMP388 | Body and upper-right vendor pin-1 indicator agree with CAD pad 1/F.Fab chamfer. The LGA underside is hidden; its numbered-pad mapping supplies the numerical check. | `controller-U24.png` |
| D1, D2 | D1 cathode right; D2 cathode left, agreeing with CAD pad 1 and silk polarity marks. | individual D1/D2 screenshots |
| J1 USB-C | Corrected Y origin aligns the signal row/body. Shield tabs remain a separate soldering operation. | `controller-J1.png` |
| J12 microSD, J13 JST | Corrected small origin offsets align bodies/contacts; openings/keyed orientation agree. | individual J12/J13 screenshots |
| F1, L1, SW1/SW2, C/R | F1 body fits; nonpolar component axes/body alignment agree in the overview. Not every controller passive has an individual close-up. | `controller-F1.png`, `controller-overview-candidate.png` |

R67, the 100 kΩ optional PAIR1_DATA pulldown near/above SW1, is explicitly DNP and excluded from the SMT BOM/CPL. Its unpopulated pads are intentional.

## Microphone module

All seven SMT parts matched the exact BOM: MK1, C1–C3, R1–R3. Each passive was inspected individually; its body/end terminations overlap the appropriate two lands. J1 is intentionally absent from SMT and is hand soldered later.

MK1 uses C5563886 / IM73D122V01XTMA1, CPL `(13.870064 mm, −23 mm, 90°)`. Its body fits the CAD outline and the supplier pin-1 indicator is at the CAD upper-left marker. Pins 1–4 already fit the CAD numbered pads to approximately 0.00002 mm in the mapping audit. That is a numerical coordinate fit, not achievable assembly accuracy.

The supplier's four ground-sector center points imply a ring center of `(14.680070, 23.000127)` mm after the candidate transform. This agrees with the CAD acoustic opening `(14.68, 23)` mm. Infineon's package drawing places the acoustic axis 0.68 mm from the body center toward the ground-ring end. This is an inferred ring/port geometry cross-check; the opaque top model does not independently display the physical underside port. The bottom Gerber preview shows the opening as an unobstructed hole. See `module-MK1-3D.png`, `module-MK1-2D.png`, and `module-bottom-acoustic-hole.png`.

JLCPCB explicitly flags MK1: processing is difficult and it will be reviewed after ordering; advanced options may incur additional fees. See `module-process-warning.png`. Before production, obtain acceptance of the custom annular paste sectors/100 µm stencil without automatic shrink, open NPTH, MEMS-safe no-clean processing, and supported routed depaneling described in the supplied fabrication notes.

## Quantities and prices

| Draft | Bare PCB quantity | Assembled quantity | Displayed estimate |
|---|---:|---:|---:|
| Controller, earlier preview settings | 5 | 2 | $181.31 |
| Controller, revised fabrication settings | 5 | 2 | $271.55 |
| Microphone preview | 5 | 2 | $75.80 |

These exclude shipping and some advanced/process-review charges. The microphone quote is a two-board preview, **not** a complete eight-module array order. One complete array needs one controller and eight microphone modules; revise the actual order quantities accordingly.

The earlier controller price used HASL rather than documented ENIG, no specified stackup, and a 0.3 mm minimum-hole setting. The draft now selects ENIG, JLC04161H-3313, impedance control, and the 0.2 mm minimum-hole option. That option automatically adds TG155/4-wire testing and a small-via premium; confirm whether JLC's price category applies to the actual hole/land dimensions. The inherited epoxy-filled/capped choice also remains priced and needs process/cost confirmation against the masked ESP thermal-via requirements. No extra service is proven mandatory merely because the quote UI includes it.

The revised controller estimate separates $119.37 fabrication and $152.18 PCBA. The microphone estimate separates $20.25 fabrication and $55.55 PCBA; depaneling is shown separately at $2.32. Module draft settings include ENIG, Standard top SMT, supplier-added rails/fiducials, no board washing/coating, depaneling, production-file/placement confirmation with automatic confirmation disabled.

## Remaining production checks

- Final supplier placement/DFM review, exact selected packages, panel drawing, acoustic hole and antenna notch/clearances. The preorder preview alone cannot verify hidden solder joints or actual installed package polarity.
- Controller stackup/impedance coupon acceptance: 90 Ω ±10% USB and 50 Ω ±10% SD. Do not approve silently altered routing/widths. Confirm the actual via-processing classification and required thermal-pad treatment.
- MEMS and pressure-sensor assembly handling, stencil transfer/standoff, and manual USB shield soldering as specified in each board's fabrication notes.
- Prototype electrical/timing/thermal/RF testing and measured microphone geometry remain necessary; this placement review does not resolve those qualifications.

Use the new `E4-D1-placement-reviewed.zip` for the corrected upload files. Preserve the old raw-CPL handoff and blocked candidate ZIP as historical artifacts. No checkout/payment or supplier correspondence was performed.
