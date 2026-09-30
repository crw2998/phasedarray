#!/usr/bin/env python3
"""Assemble the selected, independently validated prototype release.

Usage: build_release.py OUTPUT_DIRECTORY CONTROLLER_SHA256 MODULE_SHA256
Refuses stale snapshots, failing audit gates, and an existing output directory.
"""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import zipfile

from audit_board import parse, children, value

here = Path(__file__).resolve().parent
root = here.parent
hardware = root.parent
out = Path(sys.argv[1]).resolve()
expected = dict(zip(['controller', 'module'], sys.argv[2:4]))
assert len(expected) == 2 and not out.exists()

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def read(p):
    return json.loads(p.read_text())

def copy(p, q):
    q.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(p, q)

def archive(folder, destination):
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.rglob('*')):
            if p.is_file():
                z.write(p, str(p.relative_to(folder)))

def table(aliases, destination, prefix):
    destination.write_text('(fp_lib_table\n'+''.join(
        f' (lib (name {json.dumps(a)}) (type "KiCad") '
        f'(uri "${{KIPRJMOD}}/{prefix}/{a}.pretty") (options "") '
        '(descr "Reviewed production footprint cache"))\n'
        for a in sorted(aliases))+')\n')

boards = {
    'controller': root/'candidate-b/controller/mic-controller-E.kicad_pcb',
    'module': root/'candidate-b/module/mic-module-D.kicad_pcb',
}
audits = {
    k: here/(k+'-final-validation')/'b' for k in boards
}
summary = {'revision': 'controller E1 / module D', 'layout': 'B',
           'status': 'Ready for prototype fabrication on specified process',
           'boards': {}, 'order_placed': False}

for kind, native in boards.items():
    a = audits[kind]
    assert digest(native) == expected[kind] == digest(a/'native.kicad_pcb')
    drc = read(a/'drc.json')
    assert not drc['violations'] and not drc['unconnected_items']
    source = read(a/'source-audit.json')
    for key in ['source_pad_net_mismatches', 'missing_source_footprints',
                'source_footprint_id_mismatches', 'source_schematic_path_mismatches']:
        assert not source[key], (kind, key)
    for key in ['conversion_pad_map_equal', 'conversion_counts_equal',
                'conversion_placements_equal', 'conversion_geometry_equal',
                'conversion_mask_web_setting_equal']:
        assert source[key], (kind, key)
    assembly = read(a/'assembly.json')
    for key in ['duplicate_CPL_refs', 'missing_SMT_parts', 'unexpected_CPL_parts',
                'coordinate_rotation_layer_mismatches', 'DNP_CAD_metadata_mismatches']:
        assert not assembly[key], (kind, key)
    bom = read(a/'bom.json')
    for key in ['duplicate_designators', 'missing_part_rows',
                'unknown_designators', 'mismatches']:
        assert not bom[key], (kind, key)
    reference = read(a/'reference.json')
    for key in ['via_drill_intersects_paste', 'via_drill_intersects_SMT_copper']:
        assert not reference[key], (kind, key)
    assert not read(a/'loaded-nets.json')['loaded_net_changes']
    assert not read(a/'loaded-settings.json')['settings_below_minimum']
    exports = read(a/'export-comparison.json')
    assert exports['all_files_match']
    assert len(exports['files']) == (13 if kind == 'controller' else 11)
    summary['boards'][kind] = {
        'native_sha256': expected[kind],
        'KiCad9_sha256': digest(a/(kind+'.kicad_pcb')),
        'official_DRC_violations': 0, 'official_unconnected_items': 0,
        'verified_production_files': len(exports['files']),
        'SMT_placements': assembly['CPL_parts'],
    }

paths = read(audits['controller']/'path-summary.json')
for key in ['unresolved', 'PCB_direction_screen_exceeded',
            'SD_offsets_exceeding_1_27_mm', 'SD_paths_exceeding_50_8_mm']:
    assert not paths[key], key
quick = read(root/'candidate-b/controller/native-drc-quick-final.json')
assert quick['complete'] and quick['scope']['quick']
assert not quick['errors'] and not quick['warnings'] and not quick['unconnected']
assert set(quick['declared_offboard']) == {'J1', 'U5'}
preservation = read(here/'source-preservation-final.json')
assert not preservation['changed_or_missing']
out.mkdir(parents=True)

shutil.copytree(root/'candidate-b/project-libs', out/'footprints')
aliases = [p.stem for p in (out/'footprints').glob('*.pretty')]

for kind, native in boards.items():
    base = 'mic-controller' if kind == 'controller' else 'mic-module'
    src = (root/'inputs-corrected/out/mic-controller-revE1' if kind == 'controller'
           else root/'inputs/out/mic-module-revD')
    nd = out/'native'/kind
    shutil.copytree(src, nd)
    copy(native, nd/(base+'.kicad_pcb'))
    copy(native.with_suffix('.kicad_pro'), nd/(base+'.kicad_pro'))
    copy(here/('fab-'+kind+'.kicad_dru'), nd/(base+'.kicad_dru'))
    table(aliases, nd/'fp-lib-table', '../../footprints')
    # Embedded schematic symbols are retained, and library tables are portable.
    entries = []
    for lib in children(parse(src/'sym-lib-table'), 'lib'):
        alias, uri = value(lib, 'name'), value(lib, 'uri')
        if '${KIPRJMOD}' not in uri:
            copy(Path(uri), out/'symbols'/(alias+'.kicad_sym'))
            uri = '${KIPRJMOD}/../../symbols/'+alias+'.kicad_sym'
        entries.append(f' (lib (name {json.dumps(alias)}) (type "KiCad") '
                       f'(uri {json.dumps(uri)}) (options "") (descr ""))\n')
    (nd/'sym-lib-table').write_text('(sym_lib_table\n'+''.join(entries)+')\n')
    kd = out/'kicad9-pcb'/kind
    for suffix in ['.kicad_pcb', '.kicad_pro', '.kicad_dru']:
        copy(audits[kind]/(kind+suffix), kd/(base+suffix))
    table(aliases, kd/'fp-lib-table', '../../footprints')

    md = out/'manufacturing'/kind
    working = root/'candidate-b'/kind
    md.mkdir(parents=True)
    for p in (working/'fabrication').iterdir():
        if p.suffix in {'.gtl', '.gbl', '.g1', '.g2', '.gts', '.gbs', '.gtp',
                        '.gbp', '.gto', '.gbo', '.gm1', '.drl', '.gbrjob', '.svg'}:
            copy(p, md/'fabrication'/p.name)
    for name in ['FABRICATION-AND-ASSEMBLY.md', 'assembly-bom.csv',
                 'assembly-cpl.csv', 'assembly-reference.svg',
                 'assembly-reference.png', 'assembly-reference.pdf',
                 'assembly-reference-map.csv', 'mechanical.svg', 'mechanical.png']:
        p = working/name
        if p.exists():
            copy(p, md/name)
    copy(here/'PANELIZATION.md', md/'PANELIZATION.md')
    copy(audits[kind]/'drc.json', md/'official-drc.json')
    notes = md/'FABRICATION-AND-ASSEMBLY.md'
    text = notes.read_text()
    if kind == 'module':
        text = text.replace('`mic-module-D.kicad_pcb`',
                            '`native/module/mic-module.kicad_pcb` in the complete release')
        text = text.replace('`official-check/`', '`kicad9-pcb/module/` in the complete release')
    else:
        text = text.replace('The historical working board filename ends in E for the live viewer; the source association and manufacturing revision are E1.',
                            'The source association and manufacturing revision are E1. The complete release contains the native project under `native/controller/` and the converted PCB project under `kicad9-pcb/controller/`.')
    notes.write_text(text)
    if kind == 'controller':
        for name in ['ROUTING-REVIEW.md', 'impedance-screen.json',
                     'native-drc-quick-final.json']:
            copy(working/name, md/name)
        copy(root/'candidate-b/scripts/impedance_screen.py', md/'impedance_screen.py')
        copy(audits[kind]/'paths.json', md/'path-lengths.json')
        copy(audits[kind]/'power-paths.json', md/'power-paths.json')
    manifest = {str(p.relative_to(md)): digest(p)
                for p in sorted(md.rglob('*')) if p.is_file()}
    (md/'SHA256.json').write_text(json.dumps(manifest, indent=2)+'\n')
    archive(md, out/'manufacturing'/(kind+'-E1-D-prototype.zip'))

for name in ['REVIEW.md', 'DATASHEET-REQUIREMENTS.md', 'BENCH-ACCEPTANCE.md',
             'PANELIZATION.md', 'CAPACITOR-DERATING.md', 'VIEWERS.md',
             'viewer-update.json', 'source-preservation-final.json',
             'source-correction.json', 'capacitor-correction.json']:
    copy(here/name, out/'review'/name)
for kind, a in audits.items():
    rd = out/'review'/(kind+'-final-validation')/'b'
    for p in a.iterdir():
        if p.suffix in {'.json', '.log'}:
            copy(p, rd/p.name)
for p in (here/'datasheets').glob('*-characteristics.json'):
    copy(p, out/'review/datasheets'/p.name)
copy(root/'candidate-a/mic-controller/ANTENNA-ASSEMBLY-REVIEW.md',
     out/'candidate-a/mic-controller/ANTENNA-ASSEMBLY-REVIEW.md')
copy(here/'candidate-b-second-review.md', out/'review/candidate-b-second-review.md')

preserved = out/'preserved-source'
preserved.mkdir()
archive(root/'inputs', preserved/'original-E-D-inputs.zip')
copy(root/'source-manifest.json', preserved/'original-E-D-SHA256.json')
copy(here/'E1-before-capacitor-correction.tar.gz', preserved/'E1-before-capacitor-correction.tar.gz')

(out/'release.json').write_text(json.dumps(summary, indent=2)+'\n')
(out/'README.md').write_text('''# NFC array controller E1 / microphone module D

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
''')
manifest = {str(p.relative_to(out)): digest(p)
            for p in sorted(out.rglob('*')) if p.is_file()}
(out/'SHA256.json').write_text(json.dumps(manifest, indent=2)+'\n')
zip_path = out.with_suffix('.zip')
assert not zip_path.exists()
archive(out, zip_path)
print(json.dumps({'directory': str(out), 'archive': str(zip_path),
                  'files': len(manifest), 'sha256': digest(zip_path)}, indent=2))
