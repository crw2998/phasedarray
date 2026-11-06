# A4 independent PCB style review — working board

## Final parent follow-up — 2026-11-06

The finished board is `e0d8cfe03349d48329ad107184ae1a56eef000d57e7be99f2e7fc30bf7020826`. Root independently inspected the actual copper/silkscreen, then the refreshed In2 geometry after the final staircase cleanup. The required findings below are closed: stale VBUS copper and C1 loop removed, NTC probes local, amplifier supply probe local, and CC1 completed with deliberate local escapes. The source has zero duplicate/zero-length records and passes both DRC engines with zero violations/opens. The matching case passes 3,781 live checks, including probe access. The earlier snapshot/findings are retained below as the audit trail, not as unresolved final defects. See [STYLE-FIXES.md](STYLE-FIXES.md) and [PARENT-REVIEW.md](PARENT-REVIEW.md) for final disposition and limits.

**Status: provisional; not a manufacturing or final style pass.** Read-only review of the 95-footprint routing copy, captured on 2026-11-06 at SHA256 `f2755fe1403357090bde2ead8d2bc955ce825169c71e2f04e25e0bdc17a08a1a`. This snapshot contains 621 segments and 108 vias. CC1 and three ground groups were still unfinished; the routing agent was already relocating the NTC probe pair. Later routing changes require a fresh check.

Source: `/root/workspace/.calibration-routing-a4/cal-source-a4.kicad_pcb`. Independent snapshot and B/F/In1 copper renders: `/root/workspace/.calibration-style-independent-a4/`. No PCB, footprint, placement, rule, or layout documentation was edited by this reviewer.

## Changes required before promotion

| Finding | Evidence in this snapshot | Requested disposition |
|---|---|---|
| Stale VBUS via and copper tail | `pcbr clean --dangling --pad-stubs --dry-run` proposes removing **one via and six tracks**, with no writes. The orphan via is `(25.9,31.2)`. Its In2 chain is `(26.1,25.2) → (26.6,25.7) → (26.6,30.4) → (26.0,31.0) → (25.9,31.1) → (25.9,31.2)`, about 6.50 mm. A separate In2 stub remains from `(21.0,28.0)` to `(21.0,28.4)`. | Remove these unused items after reconciling the current VBUS edit. They are real leftover copper, not ground stitching or a live supply branch. Repeat the dry-run after refill and final routing. |
| Redundant live VBUS triangle at C1 | C1.1 `(18.28,29.7)` reaches `(18.75,28.4)` through `(18.75,29.23)`, and separately reaches `(19.58,28.4)` directly. The top edge connects `(18.75,28.4)` to `(19.60033,28.4)`. This closes a same-net loop. A 0.020 mm segment and 0.30/0.35 mm width transitions occur at the upper junction. | Keep one sensible C1 feed and remove the redundant path; consolidate the tiny junction remnants. A dangling-copper sweep will not remove a live cycle. Review this together with the local CC1/VBUS work. |
| TP27/TP28 are not the documented local amplifier supply pair | TP27(VSYS) is `(26.4,18.0)`, while TP28(GND) is `(15.2,44.8)`: about **29.1 mm apart**. TP27 is also roughly 26 mm from U4. The assembly instructions call them amplifier VSYS/local ground. | Prefer moving TP27 beside the lower amplifier probe group and sourcing it from C21/C8's local supply. Confirm case/keepout legality. Alternatively retain TP27 as a global SYS point and explicitly require probing C22/C21 with nearby ground for local amplifier ripple. The present claim should not survive unchanged. |
| NTC probe spur is still long in the reviewed copy | NTC_NODE has 53.11 mm of track and four vias; the distant front-grid probe is a large part of that routing. | The approved TP6/TP9 move is the appropriate fix. After moving the pads, remove the complete superseded spur/vias, and move the separate front-silk numeric labels `6` and `9` too. Check that no old labels point to empty cells. |

Finishing CC1 and the remaining ground connectivity is an electrical completion gate, regardless of how tidy the working render looks.

## Small, worthwhile cleanup

The AMP_SD branch has an overlapping final entry: `(13.0,38.325) → U4.4(12.75,38.575)` is also contained in the R24 branch `(13.615,37.71) → (12.75,38.575)`. Truncate the latter at `(13.0,38.325)` to create one clear junction and pad entry. This removes about 0.354 mm of duplicate centerline without moving a via or changing electrical behavior.

Do not generalize this into removing every multi-branch supply connection. For example, the two C4-positive branches feed U3 VIN and MODE separately; they are not another copy of the C1 loop. Small necks at fine IC pins and wider power trunks have a purpose. No blanket width-unification or via-count reduction is justified.

## Placement, pad entries and probing

The functional placement remains compact and understandable: radio/support parts at the antenna end, charger and USB in the middle, converter and amplifier below. The one-face assembly and reserved front acoustic area explain the uneven component density. There is no benefit in packing components into the acoustic or antenna space merely to make density uniform.

Most pad entries are short and appropriate to the available corridors. The mirrored CC ADC resistor banks use repeated diagonal connections between neighboring vertical parts. They are visually busier than a fresh placement could be, but regular and understandable; rotating the banks now is not necessary to obtain a sound prototype. Likewise, the short gate-output route is good: GATE_OUT is about 2.53 mm with no vias. Keep it local.

The front I2S probe group has ground 2.2–6.6 mm from its signal pads; the USB probe group and lower differential-output group also have nearby ground. These are usable with short probe ground connections. The long top-grid AMP_SD probe branch (31.8 mm total net, four vias) is a secondary optimization, not a reason to disturb the completed low-impedance shutdown circuit. Module- and converter-local high-frequency supply checks should still be made at their bypass capacitors, not inferred from remote DC rail pads.

The dense gray `TPxx` text in `pcbr render --refs` is **not actual overlapping silkscreen**: the original footprint references are hidden. The board uses separate, compact numeric `gr_text` labels. Review the real silk layers without ghosted hidden references, especially after moving test pads. Preserve enough clearance for the USB shell-tab soldering tool, battery connector insertion and power switch.

## CC1 escape recommendation

The current trap is real. A 0.10 mm occupancy-grid query for the 0.46/0.20 mm CC1 via found **no legal via center** in `(21.5,26.5)–(24.5,29.5)`. The In1 USB-reference keepout ends at approximately `x22.5/y27.4`; it must remain intact.

A local power-route adjustment is preferable to a long CC1 escape around unrelated circuits. The natural topology is a short B escape from D1.4 `(22.3625,28.25)` toward a body-side via near `(23.5,28.25)`, then an internal route to a short J1.A5 escape and a northward branch serving R31/R33. That candidate via is **not presently legal**: the B VBUS wrap, In2 VBUS diagonal and In1 +3V3 spine must first be reconciled. Remove the proven stale VBUS tail, then adjust the local live power paths and rerun the occupancy/clearance checks. A small local dogleg outside the USB-reference corridor is reasonable; do not narrow a power path or pierce that reference corridor to force the ideal coordinate.

CC1 is a low-frequency control/sense net. A modest legal detour is acceptable if the local escape cannot be made cleanly. The objective is a simple connected tree with few layer transitions, not a claimed minimum-length route at the expense of USB reference integrity.

## Final acceptance check

After the finishing edits: refill all layers; confirm zero opens and clean native/Rust DRC; repeat the dangling/pad-stub dry-run; verify exact PCB/netlist membership; inspect actual copper and actual silk at the new hash; check moved probe labels and case placement data. The findings above constrain that final promotion. This working-board review does not assert those checks have passed.
