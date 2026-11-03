Purchased hardware for fixture v6 (preferred layout: long-05)
Selected 2026-11-03 against output/fastener-bom.csv and printed pocket limits.

shopping-list.csv is for ONE eight-microphone fixture. The installed quantity
is individual pieces; order_packs_or_each is the quantity to enter when the
supplier sells packs. Prices, delivery dates and live stock were not quoted.
All threads are metric coarse: M2x0.4, M3x0.5, M4x0.7, right hand.

No-cut stand rods
-----------------
Use three goBILDA 2808-0004-0090 rods (90 mm); buy two packs of two.
An exact 85 mm McMaster rod was not found. The original 85 mm rod length
is not a microphone-spacing dimension. The clamp nuts set the heights of
the frame and controller. Retain their original positions and let the extra
5 mm extend upward. Do not change microphone positions to absorb rod length.
The added upper sections were checked against both exported FreeCAD assemblies
and do not intersect their modeled printed parts, boards or components.
CAD does not qualify scattering, physical boot fit or a real printed assembly.
Do not buy the earlier proposed 300 mm rod if you want to avoid cutting.

Small hardware details
----------------------
M2 heads must fit OD<=4 mm and height<=2 mm; M3 heads OD<=6 and height<=3.
M2 ordinary nuts are 4 mm AF and 1.6 mm tall. Taller locknuts will not fit.
The M2 washers are explicitly POLYCARBONATE: OD4 mm fits the narrow PCB
clamp locations. Common OD4.5/5 mm M2 metal washers exceed the CAD limit.
The M3/M4 washers selected are 0.5-0.6 mm thick, close to the nominal 0.5 mm
model. Allow for actual thickness when setting clamp nuts; verify screw
protrusion through locknuts during assembly. Tighten into plastic gently.
The dowels are solid precision pins, not split/spring/grooved pins. They
are alloy steel, so keep them dry. Qualify the printer with the fit coupon.

For an indoor prototype, ordinary PLA is the starting material. Use the
existing long-05 print package: 0.4 mm nozzle, 0.20 mm layers, 5-6 walls,
35-50% infill as initial settings. Print coupon, station 3 and station 1
first, and test the longest actual cable before the remaining batch.
Print each rail/crossbar/tower/carrier once and the bench foot THREE times.
Acoustic holes face up; jacks, microphone bodies and controller face down.

Tools: 1.5 mm and 2.5 mm hex keys; 4, 5.5 and 7 mm nut tools; flush cutters
for cable ties. Use existing tools if available. No rod-cutting tool needed.

Position accuracy remains a physical measurement task. In particular,
1.5 mm PCB locator pins have clearance in the nominal 2 mm holes. Survey
the assembled acoustic apertures and use measured coordinates in the
beamformer. Neither FDM geometry nor supplier CAD establishes exact positions.

Supplier CAD
------------
cad/2808-0004-0090.step is downloaded from goBILDA's product CAD ZIP.
long-05/ contains the new hardware assembly (FCStd, STEP and preview.html).
It includes all 226 rigid purchased pieces. The actual goBILDA rod solids
are preserved in FCStd/STEP; their web-preview silhouettes are simplified.
All 11 remaining rigid part types are explicitly labeled DIMENSIONAL PROXY.
The original print STLs and assembly exports are preserved.

McMaster's interactive site currently asks for account login from this VM;
its CAD downloads have not yet been retrieved. CAD status/provenance must
remain explicit; dimensional proxy geometry is not supplier CAD.

Readback verification: 46 checks passed, including counts against the BOM,
retained print/PCB poses, validity, part-to-fixture/electronics clearance,
rod-to-cable clearance, and antenna exclusion. The old whole-board controller
component proxy falsely fills mounting neighborhoods; those three locations
were checked against actual E7 courtyard/pad bounds before locally relieving
that proxy for clearance checks. The closest component bound is 3.578 mm
from H1 center versus a 3.0 mm washer radius. See readback-verification.json.

Build overlay: run build_assembly.py with FreeCAD Python modules and
--allow-proxies. Without that flag, missing supplier models are an error.
models.json records supplier provenance, SHA256 and canonical transforms.
Each newly retrieved supplier model needs its own orientation and fit audit.
Run verify_assembly.py after rebuilding. Do not print reference hardware.
The web preview server serves only preview HTML, not the shopping files.

mcmaster-quick-order.tsv lists part number and NUMBER OF PACKS, not pieces.
Check the displayed pack size when ordering. The goBILDA rods are separate.

Catalog evidence for selections (retrieved 2026-11-03)
----------------------------------------------------
M2 screw: https://www.mcmaster.com/products/92200A692/
M3 screws: https://www.mcmaster.com/products/armor-coated-socket-head-cap-screws/
M2/M4 nuts: https://www.mcmaster.com/products/hex-nuts/specifications-met~din-934/
M3 locknuts: https://www.mcmaster.com/products/nuts/nut-type~locknut/thread-size~m3
M2 washer: https://www.mcmaster.com/products/polycarbonate-discs/
M3/M4 washers: https://www.mcmaster.com/products/tooling-component-washers/
Pins: https://www.mcmaster.com/products/91595A020/
3 mm pins: https://www.mcmaster.com/products/dowel-pins/diameter~3-mm/
Ties: https://www.mcmaster.com/products/cable-ties/length~4/
Rod: https://www.gobilda.com/2808-series-stainless-steel-threaded-rod-m4-x-0-7mm-90mm-length-2-pack/
