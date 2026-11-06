# A3 battery selection — 2026-11-06

Use **Adafruit 4237**, the factory-protected **PKCELL LP552530 3.7 V / 350 mAh** pack with a short, factory-installed **2-pin JST-PH** cable. Order the Adafruit SKU, not an arbitrary cell sharing the LP552530 size code. No purchase was made.

This is a separately purchased, wired pack fitted after PCB assembly. It is not a JLCPCB SMT item. Its published discharge rating supports a deliberately limited ESP32/audio product. It does not authorize arbitrary full-power speaker output or 500 mA of regulated output at every battery voltage.

## Purchasing

Prices checked 2026-11-06, USD, excluding tax and shipping. Stock changes; recheck before ordering.

| Item / supplier | One | Ten, each | 100, each | Availability observed |
|---|---:|---:|---:|---|
| Adafruit 4237, direct | $5.95 | $5.36 | $4.76 | In stock; count not exposed |
| DigiKey 1528-4237-ND | $5.95 | No volume break exposed | No volume break exposed | 1,078 units on opened page; 4-week standard lead time |
| Semitec 103JT-025, Mouser, proposed external NTC | $0.67 | $0.635 | $0.503 | 58,103 on product search result; 55,474 on series result |

Order links: [Adafruit 4237](https://www.adafruit.com/product/4237), [DigiKey 4237](https://www.digikey.com/en/products/detail/adafruit-industries-llc/4237/10244663), [Mouser 103JT-025](https://www.mouser.com/en/ProductDetail/Semitec/103JT-025?qs=wgO0AD0o1vsYGiFsnctQfQ%3D%3D).

Adafruit's current US shipping page lists UPS Ground and warns lithium batteries can exclude air services. DigiKey explicitly restricts this pack to ground shipment; Mouser lists the pack as USA-only. A Brooklyn delivery is compatible with domestic ground service; shipping price, arrival date, and checkout limits were not quoted. No delivery promise is inferred from a search result. [Adafruit shipping](https://www.adafruit.com/shipping_locations).

At quantities 1 / 10 / 100 the proposed pack plus thin-film NTC costs **$6.62 / $6.00 / $5.26 per unit**, before tape, wire, labor, or freight. The final integrated charger uses the listed 10 kΩ / 3435 K NTC. Final board BOM and purchasing review still apply.

## Electrical limits from the manufacturer's specification

Primary source: PKCELL *Li-Polymer Battery Technology Specification, LIPO 552530 350mAh 3.7V*, valid date 2019-03-15; supplied by Adafruit with SKU 4237. Archived as `adafruit-4237-PKCELL-LP552530.pdf`.

| Parameter | Published value / design implication |
|---|---|
| Capacity | 350 mAh typical, 332 mAh minimum under specified standard test |
| Voltage | 3.7 V nominal; charge CV 4.2 V; specified discharge endpoint 3.0 V |
| Continuous discharge | **525 mA maximum (1.5C)** |
| Pulse discharge | **No separate higher pulse allowance published. Use the same 525 mA ceiling for every pulse.** A pulse below this ceiling does not require a new higher-current exception. |
| Charge | 350 mA maximum; standard 175 mA CC then 4.2 V CV; about 3.5 mA final current in the standard-charge definition |
| A3 charge setting | Final integrated charger: BQ24072TRGTR, 2.94 kΩ±1% ISET, nominal 303 mA fast charge; worst-case 335 mA remains below the pack's 350 mA maximum. USB input defaults to 100 mA, so actual charging is limited by the available input after system load until a 500 mA source/configuration is authorized. A charger may terminate earlier than the capacity-test endpoint, with modest capacity loss. |
| Pack temperature | Charge 0–45°C; discharge −20–60°C |
| Protection | R5478N101CD plus 8205 dual MOSFET; 4.25±0.05 V overcharge; 2.5±0.5 V overdischarge; 2–5 A overcurrent detection; ≤7 µA protector supply |

The protector's several-ampere trip threshold is **not** the permissible discharge current. Software and the supply design must keep actual battery current within the cell's 525 mA limit, and cease operation before the cell reaches 3.0 V under load. The parent integration now includes a TPS3839G33 SYS monitor with falling threshold3.003–3.126 V, backing an approximately3.3 V software stop; validate the final battery-to-SYS drop and shutdown behavior. This higher software threshold retains regulator and radio margin. The product page's simplified “3.0 V cutoff” is less conservative than the explicit protector tolerance in the PDF; do not use it as the operational cutoff guarantee.

The source rating and the load budget are different. A 500 mA-capable 3.3 V buck-boost can draw more than 500 mA from a low battery; add the amplifier and other loads separately. For example, 350 mA at 3.3 V requires 453 mA from a 3.0 V source at an assumed 85% efficiency, before audio. That example is a calculation, not a claimed converter efficiency or measured radio trace. Firmware TX-power/audio limits, loaded low-voltage cutoff, and measured coincident radio/audio peaks must close this budget. Do not assume average current or capacity proves pulse-current margin. The pack is selected with a **500 mA battery-side design ceiling**, leaving 25 mA below the published maximum; this is a requirement, not a completed system validation.

The sheet does not supply a guaranteed DC resistance, a pulse voltage-sag curve, or a maximum-current versus temperature curve. Prototype verification must include low state of charge, radio transmitting while audio plays, charger transitions, brownout behavior, and the intended temperature range. This does not block CAD using the selected envelope; it remains an electrical release condition.

## Mechanical envelope frozen for case work

Use the **drawing maxima**, which include the protection board and taped termination, rather than the product-page nominal 32.5×25×5 mm:

- Pack maximum: **32.5 mm length × 25.5 mm width × 5.7 mm thickness**.
- Two UL1007 AWG26 wires; length **25±5 mm** before plug, per manufacturer drawing. The present product revision tapes the cable sideways at the pack top to protect the joint. The untaped straight-lead picture is not a routing requirement.
- Factory plug: genuine **JST PHR-2**, 2.0 mm contact pitch. Typical housing envelope from the PH series drawing is 5.8×4.5×6.85 mm (width × thickness × insertion-axis length); the mating header and service access must be modeled independently.
- Case allocation: **34×27×7.5 mm clear battery cavity**, plus an adjacent **8×8×6 mm clear wire/plug pocket**. The plug pocket excludes the separately modeled PCB header. Reserve at least **3 mm wire bend radius** and a withdrawal/service path. These clearances and bend radius are A3 engineering allowances, not manufacturer-guaranteed limits.
- The cavity gives 1.5 mm total lateral clearance in each axis over the new-pack maximum, and 1.8 mm thickness clearance. Budget up to 0.5 mm for a film NTC plus about 0.1–0.2 mm tape; leave the remaining thickness free, with no rigid compression. No published allowable lifetime swelling is supplied. Swelling or deformation is a replacement condition; do not treat the cavity as permission to operate a swollen cell.

Locate the pack behind the PCB away from the ESP antenna clearance volume. Separate it from solder joints and copper with a smooth insulating barrier; avoid screw tips, sharp edges, hot regulator/charger contact, or standoffs bearing on the foil. Retain it with a removable broad insulating strap or light adhesive to a flat cradle, not a rigid squeezing lid or tight clip. Capture wires in their own channel for strain relief while keeping the solder/foil termination unloaded. Provide battery disconnection before soldering or servicing.

## Connector and polarity

The exact 4237 pack uses **red = positive**, **black = negative**. The PKCELL drawing shows the label-readable broad face with leads extending up: red on the left, black on the right. Its PHR-2 note says “reverse plug.” The attached photo documents the real keyed plug, rather than a generic two-pin drawing.

Adafruit's official guide defines its JST-PH jack as **pin 1 = power, pin 2 = ground**. A3's intended electrical assignment is therefore **J_BAT.1 = BAT+ and J_BAT.2 = GND**, contingent on correlating the actual selected header's physical circuit numbering and footprint. Do not infer polarity from the word JST, an arbitrary left/right perspective, or a footprint's rotation. [Official Adafruit guide, page15](https://cdn-learn.adafruit.com/downloads/pdf/circuit-playground-lesson-number-0.pdf).

For an unambiguous physical assembly check, trace the red wire to its actual plug contact, mate it to the unpowered PCB header, and confirm continuity from that contact to **BAT+**, and black to **GND**. Before first insertion, measure the unplugged pack: red meter probe on the red-wire contact and black probe on the black-wire contact must read a **positive** approximately 3–4.2 V. The PCB silkscreen should mark `+` beside the pad/contact that actually mates with red. Header pad-number verification is a schematic/layout integration requirement; the pack sourcing agent did not alter the header footprint.

See `adafruit-4237-PKCELL-LP552530.page8.png` and `adafruit-4237-photo.jpg`. These are the authoritative visual orientation references currently archived, not an invented mating-face view.

## Cell-temperature sensing

There is **no internal NTC** in this pack. A PCB ambient thermistor, fixed TS resistor, MCU die temperature, or charger die thermal shutdown does not directly measure the pouch. The feasible compact implementation is a separate insulated film NTC taped to the center of the broad cell face, with two insulated leads to the charger TS circuit. Use mechanically retained thermal contact and lead strain relief; an unplugged or shorted sensor must stop charging. Keep the thermistor assembly separable from the power connector so that the pack remains factory-wired.

The proposed sensor is **Semitec 103JT-025**: 10 kΩ±1%, B25/85=3435 K±1%, 25±1 mm insulated film plus 5±1 mm bare termination (32 mm maximum overall), 3.6±0.5 mm width, ≤0.5 mm thick. Its primary manufacturer sheet explicitly lists battery applications. It must not be squeezed against the pouch. Keep bends at least 7 mm from the sensing head, fix at least 3 mm away, and only bend the specified leads once through90°. Solder extensions with the sensor off the cell; avoid heating its film. Tape provides contact, not pressure; the case must have a clearance pocket over it. [Semitec product page](https://www.semitec-global.com/products/thermistor_jt/), [manufacturer PDF](https://www.semitec-global.com/uploads/2022/01/P9-JT-Thermistor.pdf).

**Final integration reported by the parent:** BQ24072TRGTR (the **T** variant) plus Semitec103JT-025 with a39.0 kΩ /30.0 kΩ /100 kΩ TS network, guarded to a nominal approximately4–35°C charging window for room use. The narrower warm limit adds allowance for sensor attachment lag and temperature gradients. The device may keep running from USB when temperature inhibits charging. The tolerance calculation is in [the component review](../cost/README.md). It predicts cold trips at 2.23–6.49°C and hot trips at 33.08–37.83°C. TI does not bound TS input leakage; charge inhibition, sensor attachment and open/short behavior still require bench verification. This is a calculated operating window, not completed thermal qualification. Earlier non-T BQ2407x circuits extending to50°C were rejected for this pack. This battery sourcing report does not substitute a fixed resistor or assume all BQ2407x variants share the same TS behavior.

## Rejected alternatives / substitution policy

The investigated stock250–350 mAh native-NTC packs often specify only1C continuous, below the intended peak budget; no selected one had a verified higher pulse allowance. They were not promoted to approved substitutes merely because they have NTC. Adafruit2750 has the same published525 mA current capability but different shape and long cable, and is not a mechanical drop-in. No alternate pack is approved. This prevents silent connector, protection, dimension, or current-rating substitutions.

## Sources and remaining integration checks

- [4237 current product listing and prices](https://www.adafruit.com/product/4237).
- [PKCELL selected pack specification](https://cdn-shop.adafruit.com/product-files/4237/4237_ds_LP552530%20350mAh%203.7V.pdf). The Adafruit link containing literal`+` fails; the actual filename uses spaces (`%20`).
- [DigiKey selected pack and ground-only shipping](https://www.digikey.com/en/products/detail/adafruit-industries-llc/4237/10244663).
- [JST PH series manufacturer drawing](https://www.jst-mfg.com/product/pdf/eng/ePH.pdf), for actual header/plug matching. The exact PH-series web drawing was inspected. `JST-PH-connector.pdf` archives a JST KR/PHN family catalog including the same normal/reverse PH SMT headers on page5, retrieved from https://xonstorage.z8.web.core.windows.net/pdf/jst_phnr03h_xonjuly20_20_link.pdf; it is not the full current PH catalog. The current PH catalog shows the PHR-2 housing dimensions on page3.
- NTC and shipping links above.

Before electrical/assembly release: retain the final T-variant charger threshold calculation, verify chosen header pad numbers against physical plug orientation, demonstrate actual battery current≤500 mA including transients, validate the integrated SYS undervoltage shutdown and approximately3.3 V software stop, and verify pack/plug/NTC fit against one purchased sample. These are bounded engineering checks, not an assertion that an assembled prototype already exists.
