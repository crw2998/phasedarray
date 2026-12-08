# Controller E7 review

E7 fixes the USB reference-plane edge problem and includes a board-wide trace style cleanup. E4/E5/E6 and the D1 microphone board remain preserved. This is a replacement-controller review package; no new order has been submitted.

EN moved from (32.170,14.550) to (32.250,13.900) mm. IO18 moved from (34.350,16.800) to (34.350,16.000) mm. Their actual inner-plane antipads now sit 0.474786 / 0.524787 mm outside the USB copper edges, exceeding the 3h geometry guard of 0.2982 mm. Both CAD and exported In1/In2 copper cover the full post-resistor USB width, with zero uncovered area. This supplements the earlier centerline-only screen and is not an impedance-solver signoff.

F1 and D1 moved left 1.0 mm and down 1.5 mm. Their power routing and D1 ground vias followed, with short centered connections and proper clearances. The supplier-mapped CPL translates those two parts and preserves all other 109 placement rows and every rotation. Board outline, mounting holes and other component placements are unchanged.

Read [TRACE-STYLE.md](TRACE-STYLE.md) for the complete style audit. The viewer on port 8334 serves the E7 snapshot; refresh and check the E7 label. [Manufacturing review bundle](../../jlcpcb/E7-D1/README.md) contains newly exported Gerbers, drills, mapped BOM/CPL, and matching four-row impedance XLSX/CSV/map.

Remaining production gates are fresh JLCPCB impedance/coupon calculation, CAM/DFM and revised F1/D1 placement preview approval. Bench timing, power, USB/SD and acoustic qualification still require the prototype. The D1 microphone order is unchanged.
