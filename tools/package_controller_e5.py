#!/usr/bin/env python3
"""Freeze the corrected controller for user and fresh supplier engineering review."""
from pathlib import Path
import csv
import hashlib
import json
import shutil
import subprocess
import zipfile

import os
REVISION = os.environ.get('CONTROLLER_REVISION', 'E5')
assert REVISION in ('E5','E6','E7')
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT/(f'jlcpcb/{REVISION}-D1')
FILES = OUT/'controller'
REVIEW = ROOT/(f'review/controller-{REVISION}')
BOARD = ROOT/(f'cad/kicad9-pcb/controller-{REVISION}/mic-controller.kicad_pcb')

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def archive(folder,dest):
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED,compresslevel=7) as z:
        for path in sorted(folder.rglob('*')):
            if path.is_file():
                z.write(path,str(path.relative_to(folder)))
    with zipfile.ZipFile(dest) as z:
        assert z.testzip() is None

checks = json.loads((REVIEW/'independent-checks.json').read_text())
assert checks['board_sha256'] == digest(BOARD)
assert all(c['passed'] for c in checks['checks'])
for name,sha in checks['project_sha256'].items():
    assert digest(BOARD.parent/name) == sha
assert checks['verification_script_sha256'] == digest(ROOT/f"tools/verify_controller_{REVISION.lower()}.py")
assert json.loads((REVIEW/'export-comparison.json').read_text())['all_files_match']
gap = json.loads((REVIEW/'gerber-gap-check.json').read_text())
assert gap['passed'] and gap['sha256'] == digest(ROOT/gap['file'])
if REVISION in ('E6','E7'):
    assert gap['launch_copper_area_in_gap_mm2']==0 and gap['plotted_ground_bond_continuous']
if REVISION=='E7':
    width=json.loads((REVIEW/'usb-width-reference.json').read_text());assert width['passed'] and width['board_sha256']==digest(BOARD)
documents = json.loads((REVIEW/'impedance-document-check.json').read_text())
assert documents['all_csv_xlsx_cells_equal']
for name,sha in documents['file_sha256'].items():
    assert digest(FILES/'impedance'/name) == sha
previous = json.loads((ROOT/'review/jlc-placement/live-preview/review.json').read_text())['inputs']['controller']
for src,key in [('jlcpcb/E4-D1/controller/jlc-smt-bom.csv','source_bom'),
                ('review/jlc-placement/candidate/controller/jlc-smt-cpl.csv','candidate_cpl')]:
    source = ROOT/src
    assert digest(source) == previous[key]['sha256']
    if REVISION=='E7' and key=='candidate_cpl':
        placement=json.loads((REVIEW/'placement-delta.json').read_text())
        assert placement['passed'] and placement['source_board_sha256']==digest(BOARD)
        source=REVIEW/'jlc-smt-cpl.csv';assert digest(source)==placement['updated_cpl_sha256']
    shutil.copyfile(source,FILES/source.name)
assert len(list(csv.DictReader((FILES/'jlc-smt-cpl.csv').open()))) == 111
shutil.copyfile(ROOT/'jlcpcb/E4-D1/controller/PANELIZATION.md',FILES/'PANELIZATION.md')
shutil.copyfile(REVIEW/'drc.json',FILES/'official-drc.json')
text = (ROOT/'jlcpcb/E4-D1/controller/FABRICATION-AND-ASSEMBLY.md').read_text()
old = 'USB uses 0.20 mm traces with a weakly coupled main run at 1.27 mm normal center pitch.'
start = text.index(old)
end = text.index('\n\n',start)
text = text[:start]+(f'''USB uses 0.18288 mm (7.2 mil) top traces and 0.17526 mm (6.9 mil) bottom traces. The main top run has 1.27 mm normal center pitch and 1.08712 mm edge gap (42.8 mil); the representative bottom diagonals have 0.565685 mm normal pitch and 0.390425 mm edge gap (15.37108 mil). SD traces are 0.1524 mm (6 mil). These widths apply the prior engineering recommendation, with unchanged centerlines; the tiny spacing differences from 42.77 / 15.37 mil are reported for fresh calculation. A persistent F.Cu pour-only keepout removes ground between the main post-resistor USB traces and at least 0.50 mm outside their copper edges. Keep pads, explicit traces, ground vias and both internal reference planes. Short connector/protection, pad and via launches have variable spacing and are not uniform impedance-coupon geometry. Recalculate the actual {REVISION} Gerbers with the selected stackup, finished copper and mask. The four-row CSV/XLSX and map in `impedance/` request 90 ohm +/-10% USB and 50 ohm +/-10% SD with non-coplanar models (L1/L2 and L4/L3). Do not apply representative pair spacing globally to launches. Do not substitute stackup or edit geometry without explicit review.''') + text[end:]
if REVISION in ('E6','E7'):
    text += '\nE6 launch cleanup: excess pour from U1 toward R64/R65 is excluded. U1.2 retains an explicit 0.50 mm wide, 1.104 mm long connection to the existing GND via at (23.237,10.400) mm. Preserve this local ESD return and both inner GND planes. E5 remains archived.\n'
text = text.replace('No parts have been ordered.', 'No replacement controller order has been submitted.')
text = text.replace('E4', REVISION)
text = text.replace((f'../review/{REVISION}-CAPACITOR-DERATING.md'), '../review/E4-CAPACITOR-DERATING.md')
text = text.replace('The carrier is 90.00', 'Outside the main USB keepout, existing outer ground clearance remains at least 0.30 mm and is not a uniform coplanar reference. The carrier is 90.00',1)
text = text.replace('See `impedance-screen.json`, the calculation script and final path report for the actual assumptions.', (f'See `impedance/` and the {REVISION} review reports.'))
text = text.replace((f'The final routed {REVISION} copper is exported from the KiCad 9 board in the source project;'), (f'The final routed {REVISION} copper is exported from `cad/kicad9-pcb/controller-{REVISION}/mic-controller.kicad_pcb`;'))
(FILES/'FABRICATION-AND-ASSEMBLY.md').write_text(text)
(OUT/'review').mkdir(exist_ok=True)
for name in ['E4-CAPACITOR-DERATING.md','E4-DCK-FOOTPRINT.md']:
    shutil.copyfile(ROOT/'jlcpcb/E4-D1/review'/name,OUT/'review'/name)
shutil.copyfile(ROOT/'jlcpcb/E4-D1/PARTS-SOURCING.md',OUT/'PARTS-SOURCING.md')
for path in REVIEW.iterdir():
    if path.suffix in ['.json','.png','.md','.txt']:
        shutil.copyfile(path,OUT/'review'/path.name)
contacts = json.loads((REVIEW/'probe-audit.json').read_text())['contacts']
lines = [(f'# Controller {REVISION} probe contacts'),'',
         'Top-view coordinates in mm, X right and Y down. Test features have no fitted components or paste. Fine/solder-in probes and short local ground loops remain necessary; this table does not qualify probe-body clearance or loading.','',
         '| Contact | Net | X | Y | Diameter | Nearby GND | Distance mm |',
         '|---|---|---:|---:|---:|---|---:|']
for c in sorted(contacts,key=lambda c:int(c['ref'][2:])):
    x,y=c['at_mm'];near=c.get('nearest_ground_contact','—');dist=c.get('ground_distance_mm')
    lines.append(f"| {c['ref']} | {c['net']} | {x:.3f} | {y:.3f} | {min(c['size_mm']):.2f} | {near} | {dist:.3f} |" if dist is not None else
                 f"| {c['ref']} | {c['net']} | {x:.3f} | {y:.3f} | {min(c['size_mm']):.2f} | — | — |")
(FILES/'PROBE-CONTACTS.md').write_text('\n'.join(lines)+'\n')
(FILES/'PROBE-ACCESS.md').write_text('''# Probe access

Use low-capacitance high-resistance probes with the shortest available local ground return for fast PDM clock/data timing checks. Use the exact contacts in PROBE-CONTACTS.md. TP7, TP10-TP12 and TP14 have fine/solder-in access near package edges; a normal probe barrel is not qualified to fit there. TP20 is a 0.35 mm ground solder-in contact and must not be enlarged or drilled. Keep conductive probe bodies outside the ESP antenna exclusion during RF testing. The geometric contact/body audit is in the repository review; actual assembled tool access and electrical loading require bench qualification. Follow BENCH-ACCEPTANCE.md in the project release for measurement conditions.
''')
with (ROOT/'jlcpcb/E4-D1/HAND-SOLDER-AFTER-SMT.csv').open() as src, (OUT/'HAND-SOLDER-AFTER-SMT.csv').open('w',newline='') as dest:
    rows=csv.DictReader(src);writer=csv.DictWriter(dest,fieldnames=rows.fieldnames);writer.writeheader()
    writer.writerows(r for r in rows if r['Board']=='controller')
for layers,name in [('F.Fab,F.Silkscreen,Edge.Cuts','reference-assembly-reference.pdf'),
                    ('Edge.Cuts,Dwgs.User','mechanical.pdf')]:
    subprocess.run(['kicad-cli','pcb','export','pdf',str(BOARD),'--output',str(FILES/name),
                    '--layers',layers,'--mode-single','--black-and-white'],check=True,capture_output=True,text=True)
archive(FILES/'fabrication',FILES/'jlc-gerbers.zip')
release = {
    'revision':(f'Controller {REVISION} / unchanged microphone D1'),
    'status':'Corrected design for fresh impedance/DFM review; not approved for production',
    'previous_controller_order':'Cancelled by user; microphone order remains separate and unchanged',
    'new_controller_order_submitted':False,
    'source_board':str(BOARD.relative_to(ROOT)), 'source_board_sha256':digest(BOARD),
    'component_positions_and_pad_geometry':'Unchanged from reviewed E4',
    'SMT_placements':111,
    'CPL':'Reuses supplier-mapped, previously visually reviewed CPL; no new rotations/origin offsets',
    'remaining_gate':'Fresh JLCPCB calculation/coupon and final production/placement review',
    'geometry_checks':{'strict_DRC_violations':0,'unconnected_items':0,'main_top_USB_interpair_Gerber_copper_mm2':0},
    'file_sha256':{str(p.relative_to(OUT)):digest(p) for p in sorted(FILES.rglob('*')) if p.is_file()},
    'review_report_sha256':{str(p.relative_to(ROOT)):digest(p) for p in sorted(REVIEW.glob('*.json'))},
}
if REVISION in ('E6','E7'):
    release['geometry_checks'].update(USB_launch_excess_Gerber_copper_mm2=gap['launch_copper_area_in_gap_mm2'],plotted_ESD_ground_bond_continuous=gap['plotted_ground_bond_continuous'])
if REVISION=='E7':
    release['component_positions_and_pad_geometry']='F1 and D1 translated left 1 mm and down 1.5 mm; all other placements, rotations and local pad geometry preserved'
    release['CPL']='Previously reviewed supplier origins/rotations retained; F1/D1 translated in the CPL with board Y converted to supplier Y'
    release['geometry_checks'].update(full_width_USB_internal_reference_coverage=True,moved_signal_antipads_outside_3h=True)
(OUT/'release.json').write_text(json.dumps(release,indent=2)+'\n')
(OUT/'README.md').write_text((f'''# Controller {REVISION} replacement-order review package

The controller E4 order was cancelled. This package is **controller only**; the existing D1 microphone order is unchanged. E4 source and uploaded artifacts remain preserved. No replacement order has been submitted. {REVISION} geometry passes strict KiCad DRC and independent source/export/copper checks; fresh JLCPCB impedance calculations and final DFM/placement approval are still required.

Extract `{REVISION}-controller-review.zip`. For a replacement controller order use:

- `controller/jlc-gerbers.zip`: revised four-layer fabrication data, with separate plated and NPTH drills. Select JLC04161H-3313, 1.6 mm, documented copper weights, finish and assembly process.
- `controller/jlc-smt-bom.csv`: unchanged exact part selection.
- `controller/jlc-smt-cpl.csv`: **supplier-mapped** placements, matching the previously reviewed E4 origins/rotations. Do not substitute the historical raw CAD CPL.
- `controller/impedance/Required_impedance_control_{REVISION}.xlsx` (or matching CSV) and `impedance-map-{REVISION}.pdf`: fresh four-row impedance request. Attach to the fabrication impedance review, not just assembly notes.
- `controller/FABRICATION-AND-ASSEMBLY.md`, `PANELIZATION.md` and assembly drawing: process requirements. `HAND-SOLDER-AFTER-SMT.csv` covers local through-hole work; USB shield tabs also require the documented soldering/inspection operation.

USB widths: top 7.2 mil, bottom 6.9 mil. SD widths: 6 mil. Representative USB edge gaps are 42.8 / 15.37108 mil; centerlines and vias are unchanged. Top ground pour is excluded across the main post-resistor USB corridor and 0.50 mm beyond its outside edges. Internal reference planes remain unchanged. The attached geometry is for fresh 90 ohm USB / 50 ohm SD calculation, not a claimed final impedance result. Short launches and normal signal-via antipads remain local discontinuities for review.

Manual production-file and placement confirmation must remain enabled. Any further width/spacing/stackup changes must be reconciled into the source and regenerated exports before release. Current part stock, final quantities and price will be checked during the new order workflow.

Editable source: `cad/native/controller-{REVISION}/` and `cad/kicad9-pcb/controller-{REVISION}/` in the project repository. Review evidence: `review/controller-{REVISION}/`. Port 8334 is the public read-only PCB viewer; refresh and check its {REVISION} label. Hole, edge and component geometry is unchanged, so existing fixtures retain mechanical compatibility.
'''))
if REVISION in ('E6','E7'):
    with (OUT/'README.md').open('a') as notes:
        notes.write('\nE6 additionally trims the U1-to-R64/R65 pour and retains a short explicit 0.50 mm GND bond to the existing protection-ground via. E5 source and exports remain preserved.\n')
if REVISION=='E7':
    p=OUT/'README.md';text=p.read_text().replace('centerlines and vias are unchanged','USB/SD signal centerlines are unchanged; nearby EN and IO18 vias moved away from USB').replace('Internal reference planes remain unchanged','Internal reference planes have been refilled around the moved vias; full USB copper width is covered').replace('Hole, edge and component geometry is unchanged, so existing fixtures retain mechanical compatibility.','Board outline and mounting holes are unchanged. F1/D1 moved left 1 mm and down 1.5 mm; review their revised placement in the assembly preview. All other component placements and rotations are preserved.')
    text+='\nE7 includes the full pad-approach style audit, centered SC-70 routes, straight enable/supply buses, and removal of redundant branches and four unused vias. Read review/TRACE-STYLE.md. Supplier-mapped CPL updates F1/D1 translation, with all rotations and other placements preserved. Older E4/E5/E6 sources and ZIPs remain archived.\n';p.write_text(text)
    p=FILES/'FABRICATION-AND-ASSEMBLY.md';text=p.read_text();text+='\nE7 placement delta: F1/D1 left 1 mm, down 1.5 mm; updated supplier CPL included. EN/IO18 vias moved away from USB; inner GND planes refilled and full USB trace-width coverage checked in actual Gerbers. Signal centerlines/widths for USB and SD are preserved. Review revised F1/D1 placement and new impedance/CAM data before production.\n';p.write_text(text)
release['file_sha256']={str(p.relative_to(OUT)):digest(p) for p in sorted(FILES.rglob('*')) if p.is_file()}
(OUT/'release.json').write_text(json.dumps(release,indent=2)+'\n')
archive(OUT,ROOT/(f'jlcpcb/{REVISION}-controller-review.zip'))
print('Created',ROOT/(f'jlcpcb/{REVISION}-controller-review.zip'))
print('SHA256',digest(ROOT/(f'jlcpcb/{REVISION}-controller-review.zip')))
