#!/usr/bin/env python3
"""Freeze verified D2 replacement Gerbers and the unchanged supplier assembly data."""
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT/'jlcpcb/module-D2'
REVIEW = ROOT/'review/module-D2'

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    board = ROOT/'cad/kicad9-pcb/module-D2/mic-module.kicad_pcb'
    checks = json.loads((REVIEW/'independent-checks.json').read_text())
    assert checks['all_checks_passed'] and checks['board_sha256'] == sha(board)
    assembly = {
        'jlc-smt-bom.csv': ('jlcpcb/E4-D1/module/jlc-smt-bom.csv',
                           'ac52423cbd30ac50589a7a7a6be060954d835002bc141540d662dd86f8e2cf49'),
        'jlc-smt-cpl.csv': ('review/jlc-placement/candidate/module/jlc-smt-cpl.csv',
                           '57319ed42f1b0829f81cefaaa5848d158d4e1e86941d25e791cc367f9bad5131'),
    }
    for name, (source, expected) in assembly.items():
        assert sha(ROOT/source) == expected
        shutil.copyfile(ROOT/source, OUT/name)
    for name in ['FABRICATION-AND-ASSEMBLY.md', 'PANELIZATION.md',
                 'reference-assembly-reference.pdf', 'mechanical.pdf']:
        shutil.copyfile(ROOT/'jlcpcb/E4-D1/module'/name, OUT/name)
    notes = '''MICROPHONE D2: REPLACEMENT FABRICATION DATA FOR Y3-6756809A

Replace the complete previous microphone Gerber/drill set with this archive.
Do not combine D1 top copper with D2 data or use the earlier approved CAM.
Regenerate the production files and return them for customer review.

D2 corrects a source-design LR-to-ground short around MK1. The top LR route
is now separated from the actual ground annulus. Component positions, pad
geometry, outline, drills, mask and paste are unchanged. The existing seven-
part SMT BOM and supplier-corrected placement file remain valid; MK1 stays
at X=13.870064 mm, Y=-23.000000 mm, rotation=90 degrees, top side.

This is a routing correction, not approval of the previous CAM/process edits.
The following issues from the D1 production review still need resolution:
1. No V-cut: use supported routed depaneling and return the panel drawing.
   Keep tabs/cutting forces clear of MEMS, acoustic port, locator holes,
   underside support patches and connector. Preserve process rails/fiducials.
2. Preserve MK1 signal-pad solder-mask-defined openings as uploaded:
   four openings 0.45 x 0.75 mm over 0.55 x 0.85 mm copper. Do not enlarge
   them to the copper land dimensions. Preserve the supplied paste apertures.
3. Do not leave the previous 0.063 mm annular solder-mask sliver beside the
   acoustic hole. Return an engineered mask opening proposal preserving a
   web at least 0.10 mm wide and keeping the port unobstructed. A roughly
   0.95 mm final hole-mask opening was suggested for engineering review;
   this archive does not silently implement or approve that CAM change.
4. Confirm the custom MEMS paste/100 um stencil, no wash/coating, no vacuum
   pickup through the port, and supported depaneling requirements before
   release. The acoustic hole is finished diameter 0.80 mm, NON-PLATED.

No payment or production release is authorized by this replacement archive.
'''
    (OUT/'REPLACEMENT-NOTES.txt').write_text(notes)
    target = OUT/'mic-module-D2-gerbers.zip'
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for p in sorted((OUT/'fabrication').iterdir()):
            name = p.name.replace('mic-module-', 'mic-module-D2-', 1)
            data = p.read_bytes()
            if p.suffix == '.gbrjob':
                # Keep the job's file references consistent with archive names.
                data = data.replace(b'mic-module-', b'mic-module-D2-')
                json.loads(data)
            archive.writestr(name, data)
        archive.write(OUT/'REPLACEMENT-NOTES.txt', 'REPLACEMENT-NOTES.txt')
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None and len(archive.namelist()) == 13
    manifest = {'revision': 'Microphone D2', 'source_board': str(board.relative_to(ROOT)),
                'board_sha256': sha(board), 'gerber_zip_sha256': sha(target),
                'original_D1_preserved': True, 'BOM_and_supplier_CPL_unchanged': True,
                'supplier_order': 'Y3-6756809A', 'uploaded': False,
                'all_checks_passed': True,
                'files': {str(p.relative_to(OUT)): sha(p) for p in sorted(OUT.rglob('*'))
                          if p.is_file() and p.name != 'SHA256.json'}}
    (OUT/'SHA256.json').write_text(json.dumps(manifest, indent=2)+'\n')
    print(json.dumps({'zip': str(target), 'size_bytes': target.stat().st_size,
                      'sha256': sha(target), 'entries': 13}, indent=2))

if __name__ == '__main__': main()
