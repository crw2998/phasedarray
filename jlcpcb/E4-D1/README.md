# JLCPCB fabrication and assembly review — controller E4 / microphone module D1

The subsequent [JLCONE review](../../review/jlc-placement/live-preview/REVIEW.md) passes the available preorder checks for both supplier-mapped CPLs. Download [E4-D1-placement-reviewed.zip](../E4-D1-placement-reviewed.zip) for the corrected uploads and evidence. Final production DFM/assembly-process acceptance remain required. The raw CPL files in this directory and old handoff ZIP remain preserved. The historical description below predates the live review.

This directory contains **two separate PCB+SMT assembly orders**, not one combined board. The source boards and Gerbers remain available for review, but the existing `jlc-smt-cpl.csv` files are raw CAD-origin exports and are **not approved for PCBA checkout**. Do not place either assembly order with the existing handoff ZIP. The [supplier-mapped candidate files](../../review/jlc-placement/candidate/) and [blocked candidate bundle](../../review/jlc-placement/JLC-placement-candidate-BLOCKED.zip) are for a fresh JLC placement preview only; their pin-1 and model-orientation checks are still pending. Read the [placement review](../../review/jlc-placement/PLACEMENT-REVIEW.md) and [candidate gate](../../review/jlc-placement/README-BLOCKED.md) before using any placement file. The through-hole connectors are listed in `HAND-SOLDER-AFTER-SMT.csv` for post-reflow work. A complete eight-channel array needs one controller and eight microphone modules.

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
3. Use only the candidate CPLs to create a new JLC placement preview. Compare each rendered component to the supplied `assembly-reference.pdf` for its board, especially MK1 pin 1, all IC pin-1 marks, diode/LED polarity, USB-C pin rows, and the microSD socket. Check the rendered placement against the numbered copper pads, not merely the CPL rotation number. Retain the preview evidence and clear the candidate gate before checkout.
4. Get written acceptance of the process-sensitive requirements in the order remark / engineering review. If their process cannot preserve the microphone aperture, stencil pattern, ESP paste windows, BMP388 standoff, board datums or required stackup, pause the order and revise the process or board.

The source release passed official strict DRC with zero violations and zero unconnected items on both boards. That verifies board geometry and connectivity, not supplier placement. The PCBA handoff is **blocked pending a fresh JLC placement preview and review of the candidate pin-1 checks**. The historical raw CPL files and outer handoff ZIP have not been replaced. No order has been placed.

JLC references: https://jlcpcb.com/help/article/how-do-i-place-a-pcba-order ; https://jlcpcb.com/help/article/bill-of-materials-for-pcb-assembly ; https://jlcpcb.com/help/article/pick-place-file-for-pcb-assembly ; https://jlcpcb.com/help/article/how-to-add-edge-rails-fiducials-for-pcb-assembly-order ; https://jlcpcb.com/impedance


E4 capacitor typical DC-bias screening, the cached TI DCK land-pattern review, and the BMP388 sourcing/performance/firmware delta are included in `review/` and `PARTS-SOURCING.md`. The BMP390 C5124834 was unavailable and the former D2 LED C72043 did not meet JLC MOQ/attrition needs; these substitutions are documented. Pressure sensing still needs application firmware: the repository contains no BMP3 driver. The raw controller CPL remains coordinate-identical to CAD origins; the separately named candidate applies supplier-pad rotations and offsets pending JLC preview. The regenerated assembly and mechanical PDFs show the E4 board geometry.
