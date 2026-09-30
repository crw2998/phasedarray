JLCPCB E4/D1 SMT component estimate
Checked UTC: 2026-09-30T15:57:25.858916+00:00

2 controllers: USD 56.1584
2 microphone modules: USD 9.2862
16 microphone modules: USD 60.0946
2 complete arrays (2 controllers + 16 modules): USD 116.2530

Parts are grouped by exact JLC code within each separate PCB order.
Charge quantity = max(PCB assembly quantity * placements + attrition, minimum assembly quantity).
This reproduces the supplied C1525 screenshot: max(2*28+10,20)=66.
It also gives 5 green LEDs for 2 controllers: max(2+2,5)=5.
Uses public componentPrices tiers at the calculated charge quantity. Private-library purchase prices are retained separately in pricing.json but are not used.
All exact MPNs matched and all current quantities fit public available stock.

Excluded: bare PCBs, assembly labor, feeder/setup fees, stencil, hand-solder parts and labor, shipping, tax.
This is an unauthenticated public-catalog estimate, not a checkout quote, inventory reservation or order.
No existing private inventory or coupons are assumed. Inventory and prices can change.

Reproduce from repository root:
python3 tools/price_jlc_bom.py --controller-qty 2 --module-qty 2 --out jlcpcb/pricing-2026-09-30
