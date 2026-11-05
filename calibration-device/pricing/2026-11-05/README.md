# A2 calibration speaker cost estimate — 5 November 2026

Budget **$120–180 per assembled PCB for two units**, **$45–60 at ten**, or **$25–35 at one hundred**. These are planning ranges, not JLCPCB checkout quotes. They exclude shipping, taxes/duties, the speaker and cell, printed case, final hand assembly and firmware/debugging tools. A further **$8–12 per device in local materials** is a reasonable prototype allowance for the speaker, cell, printed plastic, gasket and ordinary fasteners; buying full packs/tubes can cost more initially.

The design is 33 × 40 mm, four layers, 1.6 mm FR4 with ENIG, and 37 SMT placements on both sides. Both sides require Standard PCBA under the current published service rules. A panel/carrier and rails are also needed to meet Standard handling dimensions; that preparation is included only as a budget allowance, not a verified panel design or supplier quote.

## Current BOM evidence

The public JLCPCB component API returned exact matches for **20 of 25 distinct SMT part numbers**, representing 32 of 37 placements. The matched portion costs **$47.21 for two boards** ($23.60 each), **$175.98 for ten** ($17.60 each) and **$1,423.93 for one hundred** ($14.24 each), using returned assembly minimums, attrition and public price tiers. These totals omit five unmatched parts and are not complete BOM prices.

The unmatched exact MPNs are MDBT42Q-512KV2, BC-2003, ABS06-32.768KHZ-6-T, LQM18PN100MFRL and GRM188R71C105KA12D. The exact 22 µF capacitor and 30.1 kΩ resistor have insufficient currently available assembly stock. A hundred-unit run additionally exceeds reported MAX98360AEFB+T and 6TPE330MIL availability. No substitution has been approved or made by this pricing exercise.

Small-quantity public JLC prices for important matched items are $6.9273 for the MAX98360AEFB+T amplifier, $4.1195 for XFL4020-222MEC, and $1.5127 each for the three 6TPE330MIL reservoir capacitors. The API snapshot in catalog.json records codes, prices, stock, minimums and loss allowances.

External references show that missing parts are sourceable, but do not establish JLC's procurement price. [Raytac's DigiKey Marketplace listing](https://www.digikey.com/en/products/detail/raytac/MDBT42Q-512KV2/13677592) shows the module at $4.95, with separate marketplace shipping. [The selected crystal](https://www.digikey.com/en/products/detail/abracon-llc/ABS06-32-768KHZ-6-T/5054659) is $1.65 singly and $1.431 at ten. [The battery clip](https://www.digikey.com/en/products/detail/mpd-memory-protection-devices/BC-2003/4580938) is $0.59 singly. These are reference prices, not confirmed consignment or global-sourcing offers.

For the local materials allowance, [the PUI speaker](https://www.digikey.com/en/products/detail/pui-audio-inc/AS01508MR-6-R/6007727) is $3.61 singly and $2.755 at ten. [Mouser's CR2032R listing](https://www.mouser.com/en/ProductDetail/Murata-Electronics/CR2032R?qs=l7cgNqFNU1gPSYrDKNEo%252BQ%3D%3D) shows $1.04 singly. Case geometry and material quantities are documented in ../../enclosure-A2/README.md. These allowances exclude shipping and purchase-pack overhead.

## Fees and assumptions

[JLCPCB's published assembly fees](https://jlcpcb.com/help/article/pcb-assembly-price) list $51.12 double-sided Standard setup, $16.42 double-sided stencil, $1.53 per distinct feeder and $16.42 of rigid-board fixtures for a small run. Counting all 25 distinct SMT part numbers and $0.45 placement confirmation gives about **$122.66 per batch before parts, board fabrication, soldering, X-ray and sourcing**. Some actual feeder accounting can differ by side or packaging. The estimate does not assume that every optional or conditional published fee applies.

The calculated ranges add explicit allowances for unmatched components, ENIG fabrication/panel preparation, procurement handling, X-ray and assembly. estimate.json records every assumption. They presume small-quantity sourcing without forced full-reel purchases. The one-hundred-unit range presumes replenishment or alternate sourcing and is not presently stock-backed.

No files were uploaded and no order, reservation, purchase or supplier message was created. This exercise changes no CAD. The current design viewer is pcbui on port 8344: all four schematic sheets and the routed KiCad board are served. A2 manufacturing Gerbers and supplier-mapped production BOM/CPL have not yet been released.
