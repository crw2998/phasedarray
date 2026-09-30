# Direct JLCPCB catalog matching — 2026-09-30 UTC

`check-jlc-catalog.py` queries the public catalog API used by JLCPCB's own parts page. Its response is saved as `catalog-check-2026-09-30.json`. This is public inventory only; it cannot see a customer's private parts library, pre-orders, Global Sourcing reservations or consigned stock. Counts can change before checkout.

| Ref(s) | Release MPN | JLC result | Assembly disposition |
|---|---|---|---|
| D1 | Littelfuse SMF5.0A | Exact Littelfuse SMF5.0A, SOD-123FL, **C151296**; 36,003 listed in public stock at the check | Code added to upload BOM. Verify unidirectional polarity: cathode/pad 1 to fused VBUS. |
| U32–U39 | TI SN74AUC1G125DBVR | Exact TI MPN, SOT-23-5, **C163715**; **4** listed in public stock at the check | Code added to upload BOM. One controller needs 8 before attrition. Obtain adequate quantity in JLC's parts library by pre-order/Global Sourcing/consignment, or wait for restock; confirm the stock is selectable in this PCBA order. Do not substitute the DCKR/SC-70-5 package. |
| C25, C49 | Samsung CL05A475MA5NUNC | **No exact public JLC catalog result** across stocked and other queried modes | Upload BOM remains blank at these two positions. Source the exact Samsung MPN through JLC's Global Sourcing/new-part process or consignment and verify it appears in the order's selected-parts list. Do not pay with either site unselected. |

JLC's catalog also lists Murata GRM155R61E475ME15D / C2858031 with the same nominal 4.7 µF, 25 V, X5R, ±20%, 0402 description. **It is a candidate, not an approved substitution.** The release's C25/C49 margin was calculated from Samsung's *part-specific typical DC-bias data*; a different capacitor needs its own bias, temperature, tolerance and aging review at the 5.479 V worst-case input before its BOM may be changed. The original Samsung MPN appears in the released schematic and source BOM.

JLC can auto-select a part by C-code, but the customer must still confirm manufacturer, exact MPN, package, orientation and quantity on the live order screen. The uploaded BOM deliberately retains the released MPN in a separate column for this comparison. None of the other inherited BOM C-codes were revalidated in this targeted matching pass.
