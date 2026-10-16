# Controller E7 baseline for final supplier review

Read-only baseline. This is not approval of supplier files. Board SHA-256: `364307e33fc007aa36418acc8b6bf958a1db51c36a82d9edc0e1bad65df0c681`.

The frozen BOM/CPL contains 111 top-side SMT references. All capacitors are nonpolar MLCCs; all resistors are nonpolar. F1, L1 and SW1/SW2 are nonpolar but their body/terminal axes must match.

Coordinates below use CAD X right, Y down. CPL Y has the opposite sign. CPL angles include supplier package conventions; compare physical pin numbers, not raw CAD angle.

| Ref | Exact MPN | JLC | Expected top-view polarity/pin 1 | CPL angle |
|---|---|---|---|---:|
| D1 | SMF5.0A | C151296 | cathode/pad 1 right; VBUS_FUSED | 180° |
| D2 | CTL0603FGR3T | C5579781 | cathode/pad 1 left; GND | 0° |
| U1 | USBLC6-2SC6 | C7519 | lower-right | 90° |
| U2 | AP63203WU-7 | C780769 | upper-left | 270° |
| U4 | TPS2553DBVR | C55266 | upper-left | 180° |
| U5 | ESP32-S3-WROOM-1-N16R8 | C2913202 | upper-left perimeter; antenna north | 0° |
| U24 | BMP388 | C779278 | upper-right | 0° |
| U25 | SRV05-4.TCT | C13612 | upper-left | 180° |
| U26 | TPS22918DBVR | C131941 | upper-left | 180° |
| U31 | TPS7A2018PDBVR | C963430 | upper-left | 270° |
| U32 | SN74AUC1G125DCKR | C2675511 | lower-right; three leads on right | 90° |
| U33 | SN74AUC1G125DCKR | C2675511 | lower-right; three leads on right | 90° |
| U34 | SN74AUC1G125DCKR | C2675511 | lower-right; three leads on right | 90° |
| U35 | SN74AUC1G125DCKR | C2675511 | lower-right; three leads on right | 90° |
| U36 | SN74AUC1G125DCKR | C2675511 | upper-left; three leads on left | 270° |
| U37 | SN74AUC1G125DCKR | C2675511 | upper-left; three leads on left | 270° |
| U38 | SN74AUC1G125DCKR | C2675511 | upper-left; three leads on left | 270° |
| U39 | SN74AUC1G125DCKR | C2675511 | upper-left; three leads on left | 270° |
| U40 | SN74AXC1T45DBVR | C2677376 | upper-left | 270° |
| U41 | SN74AXC1T45DBVR | C2677376 | upper-left | 270° |
| U42 | SN74AXC1T45DBVR | C2677376 | lower-right | 90° |
| U43 | SN74AXC1T45DBVR | C2677376 | lower-right | 90° |
| J1 | TYPE-C-31-M-12 | C165948 | opening north; signal row south/rear | 180° |
| J12 | DM3AT-SF-PEJM5 | C114218 | card opening south; pin 1 at right end of north signal row | 0° |
| J13 | SM04B-SRSS-TB(LF)(SN) | C160404 | cable opening south; pin 1 left end of north signal row | 0° |

## Assembly scope

- Two top-side assemblies from five fabricated PCBs; three bare spares.
- J3 and J14–J21 are excluded and soldered locally. J1 is included in SMT, but all four shield-tab plated-slot joints require a separate solder/inspection operation after reflow.
- R67–R70 are explicitly DNP. Test pads, fiducials and mounting features are unpopulated PCB features.
- No firmware programming or board functional testing requested.

## Manufacturing checks to retain

- Exact E7 F1/D1 locations: F1 (25,18.5), D1 (25.05,22.5) mm. D1 cathode right is on fused VBUS, anode left on GND. Do not reuse E4 positions.
- U5 supplier origin is shifted from CAD footprint origin: CPL (45,-11.626731), 0°. Match perimeter lands and north antenna, not CAD origin (45,8).
- U32–U39 are exact TI DCKR/SC-70-5, not the old DBVR/SOT-23-5. Supplier pad-center differences from custom TI-recommended land pattern are not offsets to add.
- U24 BMP388 is confirmed in Oct15 supplier image: upper-right pin 1; physical vent is not a generic polarity dot. Preserve lid/vent clearance, no wash/coating, appropriate pickup and pressure-sensor solder standoff. Bosch minimum20µm; project target50µm is stricter and needs supplier acceptance rather than assuming stencil guarantees it.
- Use ordered four-layer JLC04161H-3313 stackup; both inner layers GND; maintain antenna notch/keepout, connector/access cutouts and bottom coverage of ESP thermal holes.
- Confirm twelve Ø0.20mm ESP plated thermal holes are included in filled/capped treatment. Hidden solder joints cannot be verified by placement images.
- Fresh engineering impedance results for E7: 90Ω±10% USB and 50Ω±10% SD using non-coplanar outer-layer microstrip against adjacent inner GND. Representative widths/gaps do not apply globally to launches. Compare supplied CAM with exact uploaded geometry and obtain explicit review of any changes.
- Supported depaneling, proper handling rails/fiducials, ESD packaging, no liquid board cleaning/coating, unobstructed BMP388 vent, ESP moisture/reflow handling.

## Prior-review limits and stale text

- September/October1 preorder review used E4, not current E7 final CAM; it is historical orientation evidence only. Not every controller passive had its own close-up.
- Old placement review calls out R67 alone; current E7 excludes all four R67–R70.
- Oct12 V2 explicitly supersedes exact U5 paste-window preservation and allows JLC datasheet/process-based stencil design. Old E7 release prose still says preserve nine windows; do not reimpose it. Continuous3.9mm copper land and actual thermal-hole geometry still matter to stencil process.
- The exact100µm microphone stencil request does not apply to controller.
- Prior records had not established whether requested DFM Confirmation Service was separately purchased or whether USB shield soldering/BMP388 target measurement were accepted/included. Check current order/messages.
- Supplier final panel geometry, final aperture design, actual standoff and solder quality were never verified by the preorder model. Placement/DFM review cannot qualify electrical timing, thermal/RF behavior or assembled dimensional accuracy.

No supplier files or design data were changed. No approval or supplier message was sent.
