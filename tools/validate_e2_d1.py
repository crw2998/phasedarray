#!/usr/bin/env python3
"""Freeze and independently audit the E2/D1 revision, preserving prior reviews.

Usage: validate_e2_d1.py WORKING_REVISION NEW_REVIEW_DIRECTORY
Run only after the implementation agent freezes CAD, sources and exports.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from audit_board import parse, children, value

here = Path(__file__).resolve().parent
working, target = map(lambda p: Path(p).resolve(), sys.argv[1:3])
assert not target.exists(), target
target.mkdir(parents=True)
boards = {}

def run_json(output, script, *args):
    result = subprocess.run(['python3', str(script), *map(str, args)],
                            check=True, capture_output=True, text=True)
    json.loads(result.stdout)
    output.write_text(result.stdout)

for kind, stem in [('controller', 'mic-controller-E2'), ('module', 'mic-module-D1')]:
    project = working/kind
    native = project/(stem+'.kicad_pcb')
    source = project/('mic-'+kind+'.net')
    bom = project/('mic-'+kind+'.bom.tsv')
    audit = target/kind
    audit.mkdir()
    snapshot, check = audit/'native.kicad_pcb', audit/(kind+'.kicad_pcb')
    shutil.copy2(native, snapshot)
    shutil.copy2(source, audit/'source.net')
    shutil.copy2(bom, audit/'source.bom.tsv')
    result = subprocess.run(['/root/workspace/kicad-rs/target/debug/nfc_pcb_compat',
                             str(snapshot), str(check)],
                            check=True, capture_output=True, text=True)
    (audit/'conversion.log').write_text(result.stdout+result.stderr)
    shutil.copy2(native.with_suffix('.kicad_pro'), check.with_suffix('.kicad_pro'))
    shutil.copy2(here/('fab-'+kind+'.kicad_dru'), check.with_suffix('.kicad_dru'))
    libs = {value(x, 'name'): value(x, 'uri')
            for x in children(parse(project/'fp-lib-table'), 'lib')}
    aliases = set()
    for footprint in children(parse(snapshot), 'footprint'):
        alias, name = footprint[1].split(':', 1)
        library = Path(libs[alias].replace('${KIPRJMOD}', str(project)))
        dest = audit/'project-libs'/(alias+'.pretty')
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(library/(name+'.kicad_mod'), dest/(name+'.kicad_mod'))
        aliases.add(alias)
    (audit/'fp-lib-table').write_text('(fp_lib_table\n'+''.join(
        f' (lib (name {json.dumps(alias)}) (type "KiCad") '
        f'(uri "${{KIPRJMOD}}/project-libs/{alias}.pretty") '
        '(options "") (descr "Independent revision snapshot"))\n'
        for alias in sorted(aliases))+')\n')
    commands = {
        'source-audit.json': ['audit_board.py', source, snapshot, check],
        'paths.json': ['measure_paths.py', check, here/(kind+'-paths.json')],
        'assembly.json': ['audit_assembly.py', bom, snapshot, project/'assembly-cpl.csv'],
        'bom.json': ['audit_bom.py', bom, project/'assembly-bom.csv'],
        'reference.json': ['audit_reference.py', check, here/(kind+'-paths.json')],
        'loaded-settings.json': ['loaded_settings.py', check],
        'loaded-nets.json': ['audit_loaded_nets.py', check],
        'route-quality.json': ['route_quality.py', check],
        'necks.json': ['audit_necks.py', check],
        'probe-access.json': ['audit_probe_contacts.py', check, kind],
    }
    if kind == 'controller':
        commands['power-paths.json'] = ['measure_paths.py', check, here/'E2-power-paths.json']
        commands['placement.json'] = ['placement_audit.py', check]
    for filename, command in commands.items():
        run_json(audit/filename, here/command[0], *command[1:])
    run_json(audit/'via-land-margin.json', working/'scripts/audit_via_lands.py', check)
    result = subprocess.run(['kicad-cli', 'pcb', 'drc', str(check), '--output',
                              str(audit/'drc.json'), '--format', 'json'],
                             capture_output=True, text=True)
    (audit/'drc.log').write_text(result.stdout+result.stderr)
    result.check_returncode()
    run_json(audit/'export-comparison.json', here/'validate_exports.py',
             check, project/'fabrication')
    drc = json.loads((audit/'drc.json').read_text())
    boards[kind] = {'native_sha256': hashlib.sha256(snapshot.read_bytes()).hexdigest(),
                    'native': str(native), 'check': str(check),
                    'official_violations': len(drc['violations']),
                    'official_unconnected': len(drc['unconnected_items'])}

run_json(target/'trace-loading.json', here/'trace_loading.py',
         target/'controller/native.kicad_pcb', target/'module/native.kicad_pcb')
run_json(target/'path-summary.json', here/'summarize_paths.py',
         target/'controller/paths.json', target/'module/paths.json')
run_json(target/'changes.json', here/'audit_e2_changes.py', working)
(target/'snapshot.json').write_text(json.dumps(boards, indent=2)+'\n')
print(json.dumps({'review': str(target), 'boards': boards}, indent=2))
