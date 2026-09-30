# Assembly panel requirements

The supplied Gerbers describe individual finished boards. For JLCPCB standard assembly, the fabricator must add at least 5 mm handling rails and three asymmetric panel fiducials. Use 1 mm copper targets with 2 mm mask openings and the supplier's required 3.35 mm edge clearance, including the clearance area. Unit-board targets close to an edge serve as local optical references; they do not replace compliant panel targets. [JLCPCB assembly guidance, updated September 9, 2026](https://jlcpcb.com/help/article/how-to-add-edge-rails-fiducials-for-pcb-assembly-order)

The panel drawing must retain the unit outlines, separate NPTH acoustic apertures, locator dimensions, support patches and component coordinates. Do not scale or mirror the unit data. Repeat the unit placement file using the panel transforms and verify microphone pin 1 and sound-port alignment in the assembly preview.

Use supported routed depanelization. Do not put breakaway tabs at the microphone, locator holes/slot, bearing regions, pressure sensor or ESP antenna edge. Do not snap the assembled microphone boards out of an unsupported panel. Panel support and cutting must avoid bending the MEMS region, producing debris in acoustic ports or leaving burrs on fixture datums. Protect acoustic openings during cutting and remove the protection before use.

Reflow SMT before manually fitting the RJ45 connectors and completing the specified through-hole joints. Temporary rails must be removed before RF and acoustic qualification; copper on a temporary rail is not permitted to remain beside the ESP antenna in service. Retain at least 15 mm antenna clearance from the final carrier, enclosure metal and cables as specified in the placement notes.

Supplier CAM and assembly-orientation review precede an order. No panel drawing, supplier approval or order has been obtained in this work.
