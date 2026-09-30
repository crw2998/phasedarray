#!/usr/bin/env python3
"""Package the frozen, independently validated E2/D1 prototype revision.

Usage: build_e2_d1_release.py WORKING_REVISION PARENT_AUDIT OUTPUT_DIRECTORY
Existing output directories are refused. Earlier releases are never changed.
"""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import zipfile
from audit_board import parse, children, value

here = Path(__file__).resolve().parent
working, audit, out = map(lambda p: Path(p).resolve(), sys.argv[1:4])
assert not out.exists() and not out.with_suffix('.zip').exists()

def read(p): return json.loads(p.read_text())
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def copy(p, q):
    q.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(p, q)
def archive(folder, dest):
    with zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.rglob('*')):
            if p.is_file(): z.write(p, str(p.relative_to(folder)))
def table(aliases, dest):
    dest.write_text('(fp_lib_table\n'+''.join(
        f' (lib (name {json.dumps(a)}) (type "KiCad") '
        f'(uri "${{KIPRJMOD}}/../../footprints/{a}.pretty") '
        '(options "") (descr "Reviewed exact production footprint"))\n'
        for a in sorted(aliases))+')\n')

snapshots = read(audit/'snapshot.json')
paths = read(audit/'path-summary.json')
for key in ['unresolved', 'PCB_direction_screen_exceeded',
            'SD_offsets_exceeding_1_27_mm', 'SD_paths_exceeding_50_8_mm']:
    assert not paths[key], key
preservation = read(audit/'preservation.json')
assert not preservation['changed_or_missing']
assert read(audit/'RELEASE-GATES.json')['passed']
source_hashes = read(audit/'schematic-validation/source-SHA256.json')
for name, expected in source_hashes.items():
    assert digest(working/name) == expected, ('source changed after ERC/PDF audit', name)
summary = {'revision': 'controller E2 / module D1', 'selected_layout': 'B',
           'status': 'Ready for prototype fabrication on specified process',
           'boards': {}, 'order_placed': False}
for kind in ['controller', 'module']:
    a = audit/kind
    assert digest(Path(snapshots[kind]['native'])) == snapshots[kind]['native_sha256']
    assert digest(a/'native.kicad_pcb') == snapshots[kind]['native_sha256']
    drc = read(a/'drc.json')
    assert not drc['violations'] and not drc['unconnected_items']
    source = read(a/'source-audit.json')
    for key in ['source_pad_net_mismatches', 'missing_source_footprints',
                'source_footprint_id_mismatches', 'source_schematic_path_mismatches']:
        assert not source[key], (kind, key)
    board_features = {'FID1','FID2','FID3'} | ({'H1','H2','H3','H4'} if kind=='module' else set())
    assert set(source['extra_footprints']) == board_features, (kind, 'board-only features')
    for key in ['conversion_pad_map_equal', 'conversion_counts_equal',
                'conversion_placements_equal', 'conversion_geometry_equal',
                'conversion_mask_web_setting_equal']:
        assert source[key], (kind, key)
    for name, keys in {
        'assembly.json': ['duplicate_CPL_refs', 'missing_SMT_parts', 'unexpected_CPL_parts',
                         'coordinate_rotation_layer_mismatches', 'DNP_CAD_metadata_mismatches'],
        'bom.json': ['duplicate_designators', 'missing_part_rows', 'unknown_designators', 'mismatches'],
        'reference.json': ['via_drill_intersects_paste', 'via_drill_intersects_SMT_copper'],
        'loaded-nets.json': ['loaded_net_changes'],
        'loaded-settings.json': ['settings_below_minimum'],
        'probe-access.json': ['signals_with_ground_farther_than_3mm',
                              'contacts_overlapping_component_body_screen'],
        'necks.json': ['narrow_join_review'],
    }.items():
        report = read(a/name)
        for key in keys: assert not report[key], (kind, name, key)
    margin = read(a/'via-land-margin.json')
    assert not [r for r in margin['ordinary_via_land_below_target']
                if r['nominal_gap_mm'] < .199], (kind, 'via margin')
    exports = read(a/'export-comparison.json')
    assert exports['all_files_match'] and len(exports['files']) == (13 if kind=='controller' else 11)
    summary['boards'][kind] = {'native_sha256': snapshots[kind]['native_sha256'],
        'KiCad9_sha256': digest(a/(kind+'.kicad_pcb')),
        'official_DRC_violations': 0, 'official_unconnected_items': 0,
        'verified_production_files': len(exports['files']),
        'SMT_placements': read(a/'assembly.json')['CPL_parts']}

out.mkdir()
aliases = set()
for kind in ['controller', 'module']:
    for lib in (audit/kind/'project-libs').glob('*.pretty'):
        aliases.add(lib.stem)
        for p in lib.glob('*.kicad_mod'):
            dest = out/'footprints'/lib.name/p.name
            if dest.exists(): assert dest.read_bytes() == p.read_bytes(), dest
            else: copy(p, dest)

for kind, stem in [('controller', 'mic-controller-E2'), ('module', 'mic-module-D1')]:
    project, a = working/kind, audit/kind
    base = 'mic-'+kind
    nd = out/'native'/kind
    nd.mkdir(parents=True)
    for p in project.iterdir():
        if p.suffix in {'.kicad_sch', '.kicad_sym', '.pdf', '.net', '.tsv'}:
            copy(p, nd/p.name)
    copy(a/'native.kicad_pcb', nd/(base+'.kicad_pcb'))
    copy(project/(stem+'.kicad_pro'), nd/(base+'.kicad_pro'))
    copy(a/(kind+'.kicad_dru'), nd/(base+'.kicad_dru'))
    table(aliases, nd/'fp-lib-table')
    entries = []
    for lib in children(parse(project/'sym-lib-table'), 'lib'):
        alias, uri = value(lib, 'name'), value(lib, 'uri')
        origin = Path(uri.replace('${KIPRJMOD}', str(project)))
        if '${KIPRJMOD}' not in uri or not (nd/origin.name).exists():
            copy(origin, out/'symbols'/(alias+'.kicad_sym'))
            uri = '${KIPRJMOD}/../../symbols/'+alias+'.kicad_sym'
        else:
            uri = '${KIPRJMOD}/'+origin.name
        entries.append(f' (lib (name {json.dumps(alias)}) (type "KiCad") '
                       f'(uri {json.dumps(uri)}) (options "") (descr ""))\n')
    (nd/'sym-lib-table').write_text('(sym_lib_table\n'+''.join(entries)+')\n')
    kd = out/'kicad9-pcb'/kind
    for suffix in ['.kicad_pcb', '.kicad_pro', '.kicad_dru']:
        copy(a/(kind+suffix), kd/(base+suffix))
    table(aliases, kd/'fp-lib-table')
    md = out/'manufacturing'/kind
    md.mkdir(parents=True)
    for p in (project/'fabrication').iterdir():
        if p.suffix in {'.gtl', '.gbl', '.g1', '.g2', '.gts', '.gbs', '.gtp', '.gbp',
                        '.gto', '.gbo', '.gm1', '.drl', '.gbrjob', '.svg'}:
            copy(p, md/'fabrication'/p.name)
    for name in ['FABRICATION-AND-ASSEMBLY.md', 'assembly-bom.csv', 'assembly-cpl.csv',
                 'assembly-reference.svg', 'assembly-reference.png', 'assembly-reference.pdf',
                 'assembly-reference-map.csv', 'PROBE-CONTACTS.md', 'mechanical.svg', 'mechanical.png', 'mechanical.pdf']:
        if name != 'mechanical.png' or (project/name).exists():
            copy(project/name, md/name)
    copy(here/'PANELIZATION.md', md/'PANELIZATION.md')
    copy(here/'PROBE-ACCESS.md', md/'PROBE-ACCESS.md')
    copy(project/'ROUTING-REVIEW.md', md/'ROUTING-REVIEW.md')
    for pattern in ['gerber-*.png', 'gerber-*.json', '*-routing.png',
                    'via-change-list.json', 'bypass-return-changes.json',
                    'signal-via-return-distances.json']:
        for p in project.glob(pattern): copy(p, md/p.name)
    copy(a/'drc.json', md/'official-drc.json')
    copy(a/'probe-access.json', md/'probe-access.json')
    copy(a/'paths.json', md/'path-lengths.json')
    if kind == 'controller':
        copy(a/'power-paths.json', md/'power-paths.json')
        for name in ['impedance_screen.py', 'impedance-screen.json']:
            copy(here.parent/'release-E1-D-2026-09-29/manufacturing/controller'/name, md/name)
    manifest = {str(p.relative_to(md)): digest(p) for p in sorted(md.rglob('*')) if p.is_file()}
    (md/'SHA256.json').write_text(json.dumps(manifest, indent=2)+'\n')
    archive(md, out/'manufacturing'/(kind+'-E2-D1-prototype.zip'))
    rd = out/'review'/(kind+'-validation')
    for p in a.iterdir():
        if p.suffix in {'.json', '.log'}: copy(p, rd/p.name)

for name in ['PROBE-ACCESS.md', 'DATASHEET-REQUIREMENTS.md', 'PANELIZATION.md',
             'CAPACITOR-DERATING.md', 'VIEWERS.md', 'viewer-update.json']:
    copy(here/name, out/'review'/name)
for name in ['BENCH-ACCEPTANCE.md', 'REVIEW.md', 'RELEASE-GATES.json', 'preservation.json',
             'snapshot.json', 'path-summary.json', 'trace-loading.json', 'changes.json']:
    copy(audit/name, out/'review'/name)
for p in (audit/'schematic-validation').rglob('*.json'):
    copy(p, out/'review/schematic-validation'/p.relative_to(audit/'schematic-validation'))
for name in ['R58-current.svg', 'R58-current.png', 'J12-CLK-copper.json']:
    copy(audit/name, out/'review/clock-routing'/name)
for p in (here/'datasheets').glob('*-characteristics.json'):
    copy(p, out/'review/datasheets'/p.name)
for p in (here/'datasheets').glob('*.png'):
    copy(p, out/'review/datasheets'/p.name)
for name in ['validate_e2_d1.py', 'audit_e2_changes.py', 'audit_probe_contacts.py',
             'export_complete_schematic_pdf.py', 'E2-power-paths.json']:
    copy(here/name, out/'review/revision-audit-methods'/name)
for name in ['report.md', 'VERIFICATION.md']:
    copy(here/'fable-5.1-review'/name, out/'review/prior-E1-D-fable-review'/name)
for name in ['IMPLEMENTATION-AND-VALIDATION.md', 'FROZEN-SOURCE-AND-MANUFACTURING-HASHES.json']:
    copy(working/name, out/'review/implementation'/name)
(out/'release.json').write_text(json.dumps(summary, indent=2)+'\n')
copy(audit/'RELEASE-README.md', out/'README.md')
manifest = {str(p.relative_to(out)): digest(p) for p in sorted(out.rglob('*')) if p.is_file()}
(out/'SHA256.json').write_text(json.dumps(manifest, indent=2)+'\n')
archive(out, out.with_suffix('.zip'))
print(json.dumps({'directory': str(out), 'archive': str(out.with_suffix('.zip')),
                  'files': len(manifest), 'sha256': digest(out.with_suffix('.zip'))}, indent=2))
