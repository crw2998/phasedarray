# Mechanical references

Electronic bodies are dimensioned envelopes, not supplier STEP models. A3 remains unchanged.

- **FLYOUNG FLY.502728.390 / JLC C5154896**: `reference/FLYOUNG-FLY502728390-C5154896.pdf`, complete-pack drawing page 12, inspected visually. Maximum L/W/T 30.5/28/5.3 mm; AWG28 UL1571 leads 33 ± 5 mm, with 2 mm tinned ends. PCM across W, wires tangent from its corner. Exact wire centers/OD are unspecified. No factory plug or accessible NTC. [Exact JLC part](https://jlcpcb.com/partdetail/FLYOUNG-FLY_502728390/C5154896).
- **HRO TYPE-C-31-M-12 / JLC C165948**: `reference/HRO-TYPE-C-31-M-12-C165948.pdf`, visually inspected one-page manufacturer drawing. Body 8.94 × 7.35 mm nominal, 3.26 mm above mounting plane; use 3.36 mm maximum height. Four shell legs extend 1.0 mm below mounting plane (1.1 mm tolerance envelope), inside the 1.6 mm PCB; reserve F-side solder domes separately. The stock footprint adds a conservative flange outline. At the approved B270 pose (30.8,28.8), mouth is X34.45.
- **JST PH primary catalog**, `JST-PH-reference.pdf`: PHR-2 housing 6.35 × 5.8 × 4.5 mm. Page 1 SMT assembly: overall 9.6 mm versus header 7.6 mm, giving 2 mm rear protrusion. A4 checks 4.5 mm withdrawal and budgets 2 mm wire capture. Exact contact/tool selection follows actual wire OD; see A4 battery sourcing.
- **Semitec 103JT-025**: `reference/Semitec-103JT-025.pdf`, [primary JT sheet](https://www.semitec-global.com/uploads/2022/01/P9-JT-Thermistor.pdf). Film 25 ± 1 mm plus bare terminals 5 ± 1 mm, at most 0.5 mm thick. Keep bending at least 7 mm and fixation force at least 3 mm from its head.
- **ESP32-C3-MINI-1**: [Espressif datasheet](https://documentation.espressif.com/esp32-c3-mini-1_datasheet_en.html), 13.2 × 16.6 × 2.4 mm body. Existing PCB placement overhangs 5.4 mm. Compact polymer/quiet-part proximity remains an RF qualification tradeoff.
- **PUI AS01508MR-6-R**: [primary drawing](https://puiaudio.com/file/specs-AS01508MR-6-R.pdf), 15 mm diameter, 4.4 mm deep, 8 Ω. Rear-air proof subtracts a full maximum 15.2 × 4.6 mm cylinder rather than an undimensioned rear shoulder.

Foam, route coordinates, contact capture, print clearance and cavity margins are engineering allowances. The first purchased pack, crimped plug and print require physical inspection.
