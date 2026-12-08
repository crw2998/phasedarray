#!/usr/bin/env python3
"""Prepare a fresh D2 microphone order from frozen, verified manufacturing data."""
from pathlib import Path
import hashlib,json,shutil,zipfile

ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'review/order-module-D2-2026-10-14'
SOURCE=ROOT/'jlcpcb/module-D2'

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    release=json.loads((SOURCE/'SHA256.json').read_text())
    assert sha(ROOT/release['source_board'])==release['board_sha256']
    for name,want in release['files'].items():assert sha(SOURCE/name)==want,name
    checks=json.loads((ROOT/'review/module-D2/independent-checks.json').read_text())
    assert checks['all_checks_passed'] and checks['board_sha256']==release['board_sha256']
    OUT.mkdir(exist_ok=True);(OUT/'screenshots').mkdir(exist_ok=True)
    fab='''NEW ORDER: MICROPHONE MODULE D2
Unit board 30.00 x 34.00 mm, two layers, 1.60 mm FR4, 1 oz copper each side,
green solder mask, white top silkscreen, ENIG. No controlled impedance.
This is a fresh order. Do not reuse the cancelled D1 CAM or D1 copper.
Fabricate 10 individual boards; assemble 8 on the TOP only; deliver 2 bare.

FABRICATION / PANELIZATION REQUIREMENTS
1. No V-cut. Use supported routed depaneling. Add suitable process rails and
   asymmetric global fiducials outside the unit outline. Return the panel
   drawing for manual review. Preserve the 30 x 34 mm finished unit geometry.
   Keep tabs/cutting loads clear of the microphone, acoustic opening, locators,
   bearing/support regions and connector edge. Do not hand-snap near the MEMS.
2. Keep the acoustic hole at CAD top-view (14.68,23.00) mm finished diameter
   0.80 mm, NON-PLATED, open and unobstructed. Never fill, plug or tent it.
   Ordinary vias are tented; the acoustic hole and mechanical NPTHs are not vias.
3. Make the four MK1 signal-pad solder-mask openings as drawn: 0.45 x 0.75 mm
   over 0.55 x 0.85 mm copper lands. Do not enlarge openings to match copper.
4. Preserve a solder-mask web at least 0.10 mm wide between the acoustic-hole
   opening and the hollow ground-annulus opening. Previous automatic hole-mask
   compensation left a 0.063 mm sliver; that result is not acceptable.
   An approximately 0.95 mm final hole-mask opening is proposed for engineering
   review. Return your proposed dimensions/CAM and any conflict before making.
5. Retain the hollow ground ring and supplied paste geometry. No unreviewed
   copper/mask/drill edits. Preserve datum H1 at (4,25), diameter 2.00 NPTH;
   H2 at (26,25), horizontal 3.00 x 2.00 NPTH slot; H3/H4 at (4,30)/(26,30),
   diameter 2.40 NPTH. Preserve the underside support patches shown in the PDF.
6. Remove supplier order marking from unit boards. No bottom silkscreen or
   components. Temporary process-rail identification/fiducials are permitted.
7. Supplier-added unit-to-panel transforms must preserve scale, handedness,
   hole coordinates and the acoustic-axis location. Return final production
   files for manual customer confirmation; no automatic production approval.

ASSEMBLY SCOPE is detailed in ASSEMBLY-REQUIREMENTS.txt. All data in this ZIP
uses the corrected D2 top LR routing. Original D1 manufacturing data is retired.
'''
    asm='''MICROPHONE MODULE D2: TOP-SIDE STANDARD PCBA, EIGHT ASSEMBLIES
Populate only MK1, C1-C3 and R1-R3, seven SMT references per unit / 56 total.
Use the attached BOM and supplier-corrected CPL without applying extra generic
rotation/origin corrections. No bottom components. J1 RJ45 (RJHSE-5380) is
excluded and will be installed by the customer after SMT.

MK1 = Infineon IM73D122V01XTMA1, JLC C5563886. Supplier CPL: X=13.870064 mm,
Y=-23.000000 mm, rotation=90 degrees, TOP. This supplier datum differs from
the CAD body-center datum (14,23) and acoustic axis (14.68,23). Do not replace
it with the raw CAD coordinate. Compare actual numbered pads and acoustic
hole alignment in the final DFM files. Pad 1 marker is upper-left in CAD top
view. Pins: 1 DATA, 2 VDD, 3 CLOCK, 4 LR, 5 GND.

MEMS PROCESS REQUESTS FOR ENGINEERING ACCEPTANCE
- Start with a 100 um stencil and the supplied microphone paste apertures:
  four 0.40 x 0.65 mm signal windows and six separate ground-ring sectors.
  No automatic global reduction or merging of ring sectors. Confirm stencil
  thickness/aperture transfer and quote special-stencil charges before release.
- Use a no-clean process. No board washing, solvent ingress, ultrasonic
  cleaning, conformal coating, underfill or compressed-air blasts after MEMS
  placement. Keep flux, adhesive, solder balls, dust and debris out of the port.
- No vacuum pickup through, pressing on or permanently covering the acoustic
  opening. Keep the bottom sound port open. Protect the port during cutting
  and remove temporary protection before delivery/use; describe your method.
- One lead-free SMT reflow. Stay within the microphone datasheet limits:
  peak <=260 C; 60-150 s above 217 C, with specified ramp/dwell limits.
- Depanel before delivery with the panel properly supported and low-stress
  routing/cutting, not manual snapping. Preserve locators and support patches.
- No firmware programming or functional test is requested. Use normal assembly
  inspection and ESD packaging; boards will be inspected/calibrated after delivery.

REVIEW / APPROVAL
Confirm Parts Placement / final DFM review must be enabled, with automatic
confirmation DISABLED. PCB production-file confirmation is also required.
Return final CAM/panel/placement data and process acceptance before production.
Quote extra process charges separately. No payment or manufacturing release
is authorized merely by submission of these instructions.
'''
    (OUT/'FABRICATION-REQUIREMENTS.txt').write_text(fab)
    (OUT/'ASSEMBLY-REQUIREMENTS.txt').write_text(asm)
    for name in ['jlc-smt-bom.csv','jlc-smt-cpl.csv','mechanical.pdf','reference-assembly-reference.pdf']:
        shutil.copyfile(SOURCE/name,OUT/name)
    raw=SOURCE/'mic-module-D2-gerbers.zip'
    gerber=OUT/'mic-module-D2-new-order-gerbers.zip'
    with zipfile.ZipFile(raw) as previous,zipfile.ZipFile(gerber,'w',zipfile.ZIP_DEFLATED) as new:
        names=[n for n in previous.namelist() if n!='REPLACEMENT-NOTES.txt']
        assert len(names)==12
        for name in names:new.writestr(name,previous.read(name))
        for name in ['FABRICATION-REQUIREMENTS.txt','ASSEMBLY-REQUIREMENTS.txt','mechanical.pdf']:
            new.write(OUT/name,name)
    assembly=OUT/'mic-module-D2-assembly-instructions.zip'
    with zipfile.ZipFile(assembly,'w',zipfile.ZIP_DEFLATED) as z:
        for name in ['FABRICATION-REQUIREMENTS.txt','ASSEMBLY-REQUIREMENTS.txt','mechanical.pdf',
                     'reference-assembly-reference.pdf','jlc-smt-bom.csv','jlc-smt-cpl.csv']:
            z.write(OUT/name,name)
        z.write(SOURCE/'fabrication/mic-module-F_Paste.gtp','mic-module-D2-F_Paste.gtp')
    for path in [gerber,assembly]:
        with zipfile.ZipFile(path) as z:assert z.testzip() is None
    stencil=OUT/'mic-module-D2-stencil.zip'
    with zipfile.ZipFile(stencil,'w',zipfile.ZIP_DEFLATED) as z:
        z.write(SOURCE/'fabrication/mic-module-F_Paste.gtp','mic-module-D2-F_Paste.gtp')
        z.writestr('STENCIL-REQUEST.txt','Microphone D2 top-side user-specified stencil.\n'
            'Requested thickness 0.10 mm (100 um), subject to assembler process acceptance.\n'
            'Preserve the supplied apertures: four 0.40 x 0.65 mm microphone signal windows\n'
            'and six separate ground-ring sectors. No global shrink or sector merging.\n'
            'No paste on acoustic/mechanical holes, fiducials, test contacts or the excluded RJ45.\n'
            'Use the original board coordinate system; do not rotate, mirror or rescale apertures.\n')
    with zipfile.ZipFile(raw) as a,zipfile.ZipFile(gerber) as b:
        assert all(a.read(n)==b.read(n) for n in names)
    record={'date_utc':'2026-10-14','revision':'Microphone D2','fabricated_qty':10,'assembled_qty':8,
            'source_board_sha256':release['board_sha256'],'manufacturing_entries_identical_to_verified_D2':True,
            'order_submitted':False,'paid':False,'production_approved':False,
            'files':{p.name:sha(p) for p in OUT.iterdir() if p.is_file() and p.name!='preparation.json'}}
    (OUT/'preparation.json').write_text(json.dumps(record,indent=2)+'\n')
    print(json.dumps({'gerbers':str(gerber),'assembly_instructions':str(assembly),
                      'D2_fabrication_entries_identical':True},indent=2))

if __name__=='__main__':main()
