# JLCPCB public catalog lookup record

The read-only JLCPCB public stock-search API was queried on 2026-09-30 UTC. Exact archived responses are in `catalog-check-2026-09-30.json`; `check-jlc-catalog.py` refreshes selected and rejected candidates. API inventory is not reserved stock and can change before an order is placed.

| Part | JLC | Stock | Least patch | Loss | Result |
|---|---:|---:|---:|---:|---|
| Venkel CTL0603FGR3T | C5579781 | 1,620 (1,619 available) | 5 | 2 | Selected D2 green LED; 0603, marked cathode orientation matches the unchanged pad 1 cathode / pad 2 anode footprint. |
| Bosch BMP388 | C779278 | 5,878 (5,698 available) | 0 | 0 | Selected U24 pressure sensor; exact Bosch MPN, BMP390-compatible package/pin map, no copper change. |
| Everlight 19-217/GHC-YR1S2/3T | C72043 | 1 | 20 | 6 | Rejected: stock below one-placement quantity after JLC's listed MOQ/loss requirements. |
| BMP390 | C5124834 | no stock-search result | — | — | Rejected: unavailable in this snapshot. |

Other exact parts retained: TI SN74AUC1G125DCKR is C2675511 (stock 1,564; least patch 5; loss 0), Samsung CL05A475MO5NUNC is C318563 (stock 1,068,539), and Littelfuse SMF5.0A is C151296 (stock 35,866). See `PARTS-SOURCING.md` for package, electrical, firmware and qualification notes.
