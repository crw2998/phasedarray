# NFC array controller E1 / microphone module D

Selected layout: B. Ready for prototype fabrication using the documented stackup and assembly process. No manufacturing order has been placed.

- `manufacturing/controller-E1-D-prototype.zip` and `module-E1-D-prototype.zip`: supplier packages with production Gerbers, separate plated/NPTH drills, BOM, placement coordinates, assembly drawings and process notes. The controller is 90 × 94 mm, four layers; each module is 30 × 34 mm, two layers. An eight-channel array uses one controller and eight modules.
- `native/controller/` and `native/module/`: matching kicad-rs schematic and PCB sources. Controller root is `mic-controller.kicad_sch`; module root is `mic-module.kicad_sch`. Each folder includes its schematic PDF. Native schematics require a matching kicad-rs build; they have not been converted to KiCad 9.
- `kicad9-pcb/`: editable KiCad 9 PCB projects with exact footprint cache and fabrication rules. These contain PCB CAD only. Conversion preserves reviewed board geometry and source associations.
- `footprints/` and `symbols/`: portable libraries. These must remain alongside the project directories; updating footprints from generic installed libraries can undo the reviewed corrections.
- `review/REVIEW.md`: candidate selection, corrections and deviations. `review/BENCH-ACCEPTANCE.md` specifies prototype electrical, RF and acoustic measurements. `release.json` identifies the validated PCB hashes; `SHA256.json` covers the package.
- `preserved-source/`: original E/D inputs and the E1 source preceding the capacitor correction.

Official strict DRC reports have zero violations and zero unconnected items. Independent source, BOM, placement, geometry, via/paste, loaded-net and final-export checks pass. Controller native quick copper/connectivity checking passes; a full native pass is not claimed. Module native DRC retains two documented annulus false positives verified through physical geometry and official exports.

Supplier CAM, the specified coated-impedance calculation/coupons, handling rails/global fiducials and assembly-preview review precede an order. The antenna requires measured final-assembly clearance of at least 15 mm; a straight USB plug/strain relief at most 14 mm wide is preferred. MEMS handling and measured solder standoff requirements travel with the assembly files.

Prototype operation assumes a USB-C source advertising at least 1.5 A, the stated 0.85 A maximum 3.3 V load allocation, and internal microphone harnesses shorter than 20 cm. Timing, total bus loading, GPIO slew, thermal performance and acoustic phase centers remain unmeasured. Precision mounting uses documented locators/supports and later metrology; ordinary PCB hole tolerances do not establish exact microphone positions.
