# Direct JLCPCB catalog matching — E4-D1, checked 2026-09-30 UTC

The sourcing decision uses exact manufacturer MPN, package and electrical description. Catalog stock may change and is only a public snapshot; verify each selected part and total quantity on the live order screen before payment.

| Ref(s) | Exact release MPN | JLC code / catalog match | Assembly note |
|---|---|---|---|
| D1 | Littelfuse SMF5.0A | C151296 | Exact Littelfuse SOD-123FL; retain unidirectional polarity, cathode/pad 1 to fused VBUS. |
| U32–U39 | TI SN74AUC1G125DCKR | C2675511; SC-70-5 (DCK); public stock snapshot 1,564; least patch quantity 5; loss 0 | Exact TI part; eight required per controller before attrition. Verify the exact TI listing is selectable in PCBA. Do not select similarly named third-party `-TP` substitute. |
| C25, C49 | Samsung CL05A475MO5NUNC | C318563; 0402, 4.7 µF, 16 V, X5R ±20%; public stock snapshot 1,097,557 | Exact Samsung part. Part-specific typical DC-bias data and conservative screen are in `review/E4-CAPACITOR-DERATING.md`. |

C25/C49 operate in the documented normal input envelope up to 5.479 V, below the replacement part's 16 V rating. The TVS and transient limitations remain as described in the fabrication notes; the 16 V rating does not qualify operation under arbitrary input surges. The same nominal capacitance and tolerance preserve the prior USB maximum-capacitance screen (6.61 µF total including C59).
