# Controller E7 manufacturing clarification, 12 October 2026

Jasper's email of 10 October identifies three unresolved process/service
questions, rather than reporting a controller circuit error: ESP stencil
apertures, requested assembly work, and a DFM Confirmation Service order.

Recommended reply: `reply-draft.txt`, with
`E7-manufacturing-clarification.zip` attached. Nothing has been sent,
purchased, paid, or approved for production by this task.

## ESP stencil

Provide the actual E7 pattern rather than accepting unspecified standard
apertures. The central land is continuous 3.90 mm square copper but its paste
has nine 0.90 mm square windows, 1.40 mm pitch and 0.50 mm webs. This differs
from the separated copper lands in the manufacturer's recommended drawing.
The requested paste covers 47.93% of the continuous land. Engineering should
confirm the printing/reflow process, or propose a dimensioned alternative.
The drawing is a record of submitted geometry, not proof of solder transfer,
module standoff, voiding or thermal performance.

The order's Special Stencil option is No. A nonstandard aperture pattern may
require changing that option or adding a fee; ask JLC rather than assuming
the existing selection purchases every requested service. No controller
stencil thickness was frozen. The microphone's 100 um stencil request does
not automatically apply to this board.

The twelve 0.20 mm ESP thermal holes appear as pad-41 plated holes in the
PTH drill file. The PCB order requests epoxy-filled/capped vias; explicitly
confirm that treatment includes these holes. The existing top mask opening
is continuous over the EP, and the bottom mask has no opening there.

The PDF and CSV were generated from the frozen E7 PCB and checked against
the actual F.Paste/F.Mask/B.Mask Gerbers. The board SHA-256 remains
`364307e33fc007aa36418acc8b6bf958a1db51c36a82d9edc0e1bad65df0c681`.
No PCB, BOM, CPL, Gerber or order setting was changed.

## Assembly scope

Five fabricated controller PCBs, two top-side SMT assemblies, three bare
spares. Each assembly uses the existing 111-reference SMT BOM/CPL. Request
completion and inspection of J1's four USB shield-tab joints after reflow;
those slots deliberately have no stencil paste. Confirm the service and
price rather than leaving unsoldered mechanical joints.

The eight RJ45 sockets J14-J21 and GPIO header J3 remain excluded and are
installed locally. No programming or board-level functional testing is
requested. Preserve no-wash/no-coating, sensor-vent, supported depaneling,
MSL/reflow and manual-approval requirements. The BMP388 50 um solder-height
target is an existing project process request, not the manufacturer's
20 um minimum; ask whether meeting/measuring it requires a paid service.

## DFM service

We recommend obtaining the DFM Confirmation Service Jasper explicitly
requested. Do not assume the existing Confirm Parts Placement selection is
the same service, or that an online DFM geometry checker purchases it.
If not already included, request a link/instructions and quote for adding
it to the existing order. The final DFM files still need manual review;
purchasing confirmation service is not itself approval of the files.

Inspection of JLCONE is documented by the saved screenshots and
`jlcone-inspection.json`. The live PCBA parameters show Confirm Parts
Placement = Yes. Assembly and advanced-option review remain pending.
No separate DFM Confirmation purchasing control was found in Add-On
Services (which lists Stamped Documents), the controller order details,
or the Standard PCBA demo form. The demo help says JLC engineers correct
placement and polarity and email the customer for confirmation; its popup
contains Do not confirm automatically. This is a close match to Jasper's
description, not proof the email refers to exactly the same service.
The demonstration was never submitted or saved to the cart. No fee for
a separate DFM service was established.

## Reference documents

- [Espressif ESP32-S3-WROOM-1 datasheet](https://documentation.espressif.com/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf),
  v1.8: peripheral schematic note on excess EP solder paste; recommended
  land pattern and single-reflow/MSL handling.
- [JLCPCB SMT workflow](https://jlcpcb.com/help/article/smt-service-lead-time-overview):
  special-remark feasibility review and subsequent engineering data
  preparation are distinct stages. Public documentation consulted here did
  not establish a separate DFM Confirmation purchasing link or price.

The supplier clarification ZIP contains three existing Gerber layers for
reference only. It is not a complete or replacement PCB fabrication set.
