# JLCPCB upload handoff — controller E4 / microphone module D1

This directory contains **two separate PCB+SMT assembly orders**, not one combined board. Unzip the outer handoff bundle first. For each order, upload only that board's `jlc-gerbers.zip` to the PCB Gerber field, then `jlc-smt-bom.csv` and `jlc-smt-cpl.csv` to the assembly BOM and CPL fields. The files here are for a top-side SMT population; the through-hole connectors are in `HAND-SOLDER-AFTER-SMT.csv` for post-reflow work. A complete eight-channel array needs one controller and eight microphone modules.

## Controller order

- 90 × 94 mm, 4 copper layers, 1.60 mm, FR-4, green mask, ENIG, 1 oz outer / 0.5 oz inner copper.
- Select JLC04161H-3313 controlled-impedance stackup. Request 90 Ω ±10% USB differential and 50 Ω ±10% SD single-ended, with supplier confirmation against the supplied 0.20/0.18 mm traces. Do not silently use a different stackup or edit trace widths.
- The north antenna notch and separate PTH/NPTH drill files must appear in the preview. Keep the antenna notch and connector edges free of panel tabs/rails.
- Use Standard/Advanced PCBA, top-side SMT. Request process rails and panel fiducials outside the unit outline. Preserve 15 mm antenna clearance to the finished enclosure and cables.
- J1 USB-C signal pads reflow, but its four shield slots have **no paste**. Ask JLC to quote hand-soldering and inspection of all four shield tabs after reflow. If JLC cannot do that operation, receive the SMT-assembled PCB and hand-solder/inspect those tabs locally before using the connector. The eight RJ45 sockets and J3 pin header are likewise left unpopulated for hand soldering unless JLC separately accepts a manual assembly quote.
- Follow `controller/FABRICATION-AND-ASSEMBLY.md` for ESP thermal-pad/paste handling, BMP388 clearance/standoff/vent, and the 0.85 A prototype power allocation.

## Microphone module order

- 30 × 34 mm, 2 copper layers, 1.60 mm, FR-4, 1 oz copper, green mask, ENIG. Standard/Advanced top-side SMT; seven SMT placements per board.
- Confirm the **Ø0.80 mm unplated acoustic hole** is separate from the PTH holes and stays open. The microphone's hollow copper/mask annulus and six paste sectors are deliberate; request assembly review of the 100 µm stencil/paste transfer. No automatic global paste shrink, wash, solvent, ultrasonic cleaning, compressed-air blast, or vacuum pickup through the port.
- Ask JLC to add ≥5 mm temporary assembly rails and panel fiducials outside the unit outline, with supported routed depanelization away from MK1, the acoustic opening, locating holes and underside supports. Confirm whether rails arrive attached and how/when they are removed; fixture datums must survive.
- The RJ45 jack is not in the SMT upload BOM/CPL; hand solder it after reflow unless JLC separately accepts manual assembly. Protect the microphone from flux/cleaning ingress.
- Follow `module/FABRICATION-AND-ASSEMBLY.md` and `module/mechanical.pdf` for exact acoustic/fixture geometry and mounting limitations.

## Required order-preview checks

1. Verify board dimensions, layer count, notch, edge cuts, and **both PTH and NPTH drill sets** on each board. The SVG drill maps are inspection references only; the Gerber ZIP contains the actual drill files.
2. Confirm all SMT designators in the BOM were selected with the exact MPN, footprint and orientation. `PARTS-TO-MATCH.csv` is header-only; all SMT sites have JLC codes. C25/C49 are Samsung CL05A475MO5NUNC / C318563, U32–U39 are TI SN74AUC1G125DCKR / C2675511 (eight per controller), D2 is Venkel CTL0603FGR3T / C5579781, and U24 is Bosch BMP388 / C779278. `PARTS-SOURCING.md` records the exact MPNs, catalog attributes and 2026-09-30 public-stock snapshots. The 2026-09-30 snapshot shows D2 stock 1,620 (1,619 available, least patch 5, loss 2), BMP388 stock 5,878 (5,698 available, no patch/loss), and the exact eight-buffer quantity available. Inventory can change, so confirm all exact MPNs and counts before paying. Do not leave an intended SMT site unpopulated.
3. Compare JLC's placement preview to the supplied `assembly-reference.pdf` for each board, especially MK1 pin 1 and the TVS polarity. Check its rendered rotation convention, not merely the CPL number.
4. Get written acceptance of the process-sensitive requirements in the order remark / engineering review. If their process cannot preserve the microphone aperture, stencil pattern, ESP paste windows, BMP388 standoff, board datums or required stackup, pause the order and revise the process or board.

The source release passed official strict DRC with zero violations and zero unconnected items on both boards. This package is **prepared for upload**, not a JLC-accepted quote or a guarantee of part availability, panel geometry, assembly yield, impedance or prototype electrical performance. Supplier CAM/assembly review and bench validation are still required. No order has been placed.

JLC references: https://jlcpcb.com/help/article/how-do-i-place-a-pcba-order ; https://jlcpcb.com/help/article/bill-of-materials-for-pcb-assembly ; https://jlcpcb.com/help/article/pick-place-file-for-pcb-assembly ; https://jlcpcb.com/help/article/how-to-add-edge-rails-fiducials-for-pcb-assembly-order ; https://jlcpcb.com/impedance


E4 capacitor typical DC-bias screening, the cached TI DCK land-pattern review, and the BMP388 sourcing/performance/firmware delta are included in `review/` and `PARTS-SOURCING.md`. The BMP390 C5124834 was unavailable and the former D2 LED C72043 did not meet JLC MOQ/attrition needs; these substitutions are documented. Pressure sensing still needs application firmware: the repository contains no BMP3 driver. The final controller CPL remains coordinate-identical; the regenerated assembly and mechanical PDFs show the E4 board geometry.
