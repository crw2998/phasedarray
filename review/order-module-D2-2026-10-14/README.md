# Microphone D2 order — 2026-10-14

Status: order **W2026101503097481** submitted and paid on 2026-10-14 after the customer explicitly authorized proceeding to payment. Charged **$193.95**. Supplier status observed: **Paid**. Manufacturing/placement approvals remain manual; no production files approved. JLCONE closed after payment. See `order-state.json` and `screenshots/payment-success.png` / `screenshots/paid-order-summary.png`.

Scope: 10 fabricated boards, eight top-side Standard PCBA assemblies, two bare spares. Seven SMT references per board. Customer installs J1 RJ45. Two layers, 1.6 mm FR4 TG135, 1 oz copper, green mask / white silk, ENIG 1 µin. No controlled impedance.

The corrected D2 source and 12 fabrication entries remain unchanged from the verified release in `jlcpcb/module-D2`. The new-order ZIP replaces obsolete cancelled-order wording with current fabrication and assembly requirements. Its PCB upload preceded a packet regeneration: manufacturing entry bytes are unchanged, but ZIP timestamps may differ. Verify the supplier-held archive after submission before recording its uploaded archive hash.

Uploads: `mic-module-D2-new-order-gerbers.zip` for PCB; exact BOM and supplier-corrected CPL; `mic-module-D2-stencil.zip` for user-specified stencil; `mic-module-D2-assembly-instructions.zip` attached to the assembly remark. The dedicated stencil uses the frozen F.Paste artwork. Both PCB production-file and PCBA placement confirmation are manual, with automatic confirmation disabled. Review before payment was initially prepared; after explicit payment authorization the order used Pay Directly. This was a single card payment, not authorization for recurring or automatic future payments.

Initial checkout quote was $186.21 ($105.22 merchandise, $36.63 DHL DDP, $36.84 customs duty, $7.52 duty/tax disbursement). Listed advanced options add $1.65 custom stencil and $4.30 depaneling, excluded from checkout; about $192.16 before review adjustments. The actual card payment added $12.29 sales tax, applied a $3.37 automatic JLCONE discount, and adjusted customs/disbursement to $43.18; the final charge was $193.95. Coupons were listed unavailable (the $20 PCB coupon requires >$500). The $5.95 listed advanced fees remain excluded/pending review; MEMS processing may incur further charges after engineering review.

All seven exact MPNs and JLC codes matched. Supplier purchasing quote: eight microphones, 20 of each passive, $35.12 total components. The downloaded workbook header says ten assemblies, but the MK1 count and JLCONE PCBA/cart quantity are eight. See matched BOM verification and UI evidence.

All seven placements inspected individually against the board. MK1 pin 1, body alignment, and acoustic offset are consistent with the supplier-corrected CPL. No UI overrides. Screenshot file names in this directory use the actual selected component; initial captures were remapped because preview rendering lagged the row selection.

Pending engineering acceptance: supported routed depaneling / no V-cut, mask-defined signal openings, >=0.10 mm acoustic-hole mask web, proposed ~0.95 mm hole-mask opening, custom 100 µm stencil, MEMS no-clean/reflow/handling process, and final acoustic alignment. Submission for review does not approve any CAM edits or manufacturing. Inspect returned production panel/CAM and final DFM before manual release.

Supplier-held archive download/comparison remains pending: the order-detail page stalled after payment. Retrieve it during production-file review and compare all uncompressed fabrication entries with the frozen D2 release. Uploaded input evidence and hashes are retained here. Do not mistake the original quote or preparation status for the final paid order state.
