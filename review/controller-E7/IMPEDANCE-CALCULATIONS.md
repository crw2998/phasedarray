# E7 nominal impedance calculations

The supplier email attachments are in `jlcpcb/E7-impedance-email.zip`: the
original-format JLCPCB spreadsheet, matching CSV, A–D location-map PDF, and an
unsent review request. They apply to the controller only. The microphone order
is unchanged. The spreadsheet contains requested targets, not calculated or
measured results.

Rechecked against E7 board SHA256
`364307e33fc007aa36418acc8b6bf958a1db51c36a82d9edc0e1bad65df0c681`.
The CSV and XLSX headers and all cells match. Widths match the actual board;
the exported top USB gap has no excess ground pour. All pair spacings below
are edge-to-edge, measured perpendicular to the traces.

| Map | Signal / reference | Width, mil | Pair gap, mil | Requested impedance | Nominal analytical estimate |
| --- | --- | ---: | ---: | --- | ---: |
| A | Top USB, L1 / L2 GND | 7.2 | 42.8 | 90 Ω ±10% | 97.60 Ω differential |
| B | Bottom USB, L4 / L3 GND | 6.9 | 15.37108 | 90 Ω ±10% | 97.41 Ω differential |
| C | Top SD, L1 / L2 GND | 6.0 | N/A | 50 Ω ±10% | 53.67 Ω single-ended |
| D | Bottom SD, L4 / L3 GND | 6.0 | N/A | 50 Ω ±10% | 53.67 Ω single-ended |

These uniform-section estimates fall within the nominal 81–99 Ω USB and
45–55 Ω SD bands, toward their upper ends. That does not establish tolerance
margin or predict the final manufactured impedance. No probabilities or
manufacturing-corner guarantees are inferred.

## What was calculated

`tools/screen_controller_e7_impedance.py` is a standalone, reproducible
analytical calculation. It reads the E7 supplier CSV and checks its board hash
against the geometry report. Numerical inputs use the nominal JLC04161H-3313
stackup: outer dielectric height 0.0994 mm, copper thickness 0.035 mm, and
dielectric constant 4.1. The script first reproduces the archived calculation
for the original 0.20 mm USB and 0.18 mm SD widths, then evaluates E7.

Single lines use Hammerstad/Jensen with finite copper thickness. Top USB uses
twice the isolated-line impedance because the edge-gap/height ratio is 10.94,
outside the Kirschning/Jansen coupled formula's published upper limit of 10;
residual coupling is omitted. Bottom USB uses the zero-thickness odd-mode
equations with effective conductor width, keeping the center pitch fixed.
This is a finite-thickness approximation, not a validated coupled-line solver.
A separate coupling-ratio approximation gives 97.65 Ω for bottom USB; agreement
between those approximations is not a bound on their error. The isolated-line
limit for bottom USB is 99.85 Ω and should not be substituted for its coupled
estimate.

The calculation omits solder mask, conductor trapezoid/etch effects, nearby
same-layer copper, launches, pads, vias, frequency dispersion and manufacturing
tolerances. JLCPCB publishes mask dimensions of 1.2 mil above the substrate,
0.6 mil above the trace and 1.2 mil between traces, with dielectric constant
3.8. Those parameters are recorded in the JSON but **not modeled**. The CAD
mask-thickness entry alone is not a supplier coating specification.

The revised widths came from the previous JLCPCB engineering recommendation.
Our analytical calculation is independent of their impedance result; it is
not an independent coated-geometry field-solver confirmation of that result.
The earlier 92.91 Ω USB / 49.22 Ω SD figures concerned the old widths and
must not be used to approve E7.

## Supplier confirmation required

Ask JLCPCB to calculate E7 using its actual finished copper, etched conductor
shape and solder-mask model, confirm each of rows A–D, and provide proposed
coupon geometry/results. Short connector/protection, resistor, pad and via
transitions have varying spacing and are separately identified on the map.
The representative pair spacing is not an instruction to alter every launch.
Confirm any further geometry or stackup edits before production.

The PCB and previously frozen manufacturing ZIP have not changed during this
calculation update. This is supplemental review evidence, not production
approval or a new submitted order.

References:

- [JLCPCB controlled-impedance stackup and mask parameters](https://jlcpcb.com/impedance)
- [Qucs single-microstrip equations](https://qucs.sourceforge.net/tech/node75.html)
- [Qucs coupled-microstrip equations and validity ranges](https://qucs.sourceforge.net/tech/node77.html)
