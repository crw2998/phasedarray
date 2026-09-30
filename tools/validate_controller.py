#!/usr/bin/env python3
"""Snapshot and independently validate one finished controller candidate.

Usage: validate_controller.py a|b NATIVE_PCB PROJECT_DIRECTORY CPL_CSV
The project directory must contain the matching .kicad_pro and fp-lib-table.
Only used footprint definitions are copied into the audit snapshot.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from audit_board import parse, children, value

name = sys.argv[1]
assert name in ['a', 'b']
native, project, cpl = map(lambda x: Path(x).resolve(), sys.argv[2:5])
here = Path(__file__).resolve().parent
root = here.parent
target = here/'controller-final-validation'/name
target.mkdir(parents=True, exist_ok=True)
source = root/'inputs-corrected/out/mic-controller-revE1/mic-controller.net'
bom = source.with_suffix('.bom.tsv')
snapshot = target/'native.kicad_pcb'
check = target/'controller.kicad_pcb'
shutil.copy2(native, snapshot)
subprocess.run(['/root/workspace/kicad-rs/target/debug/nfc_pcb_compat',
                str(snapshot), str(check)], check=True, capture_output=True)
shutil.copy2(project/native.with_suffix('.kicad_pro').name, check.with_suffix('.kicad_pro'))
shutil.copy2(here/'fab-controller.kicad_dru', check.with_suffix('.kicad_dru'))

libs = {value(x, 'name'): value(x, 'uri')
        for x in children(parse(project/'fp-lib-table'), 'lib')}
used = set()
for f in children(parse(snapshot), 'footprint'):
    alias, footprint = f[1].split(':', 1)
    folder = Path(libs[alias].replace('${KIPRJMOD}', str(project)))
    dest = target/'project-libs'/(alias+'.pretty')
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(folder/(footprint+'.kicad_mod'), dest/(footprint+'.kicad_mod'))
    used.add(alias)
(target/'fp-lib-table').write_text('(fp_lib_table\n'+''.join(
    f' (lib (name {json.dumps(alias)}) (type "KiCad") '
    f'(uri "${{KIPRJMOD}}/project-libs/{alias}.pretty") (options "") '
    '(descr "Independently snapshotted production footprint"))\n'
    for alias in sorted(used))+')\n')

commands = {
    'source-audit.json': ['audit_board.py', str(source), str(snapshot), str(check)],
    'paths.json': ['measure_paths.py', str(check), str(here/'controller-paths.json')],
    'power-paths.json': ['measure_paths.py', str(check), str(here/'power-paths.json')],
    'assembly.json': ['audit_assembly.py', str(bom), str(snapshot), str(cpl)],
    'bom.json': ['audit_bom.py', str(bom), str(cpl.parent/'assembly-bom.csv')],
    'reference.json': ['audit_reference.py', str(check), str(here/'controller-paths.json')],
    'loaded-settings.json': ['loaded_settings.py', str(check)],
    'loaded-nets.json': ['audit_loaded_nets.py', str(check)],
    'placement.json': ['placement_audit.py', str(check)],
    'route-quality.json': ['route_quality.py', str(check)],
    'trace-loading.json': ['trace_loading.py', str(snapshot),
                         str(here/'module-final-validation'/name/'native.kicad_pcb')],
    'path-summary.json': ['summarize_paths.py', str(target/'paths.json'),
                         str(here/'module-final-validation'/name/'paths.json')],
}
for filename, command in commands.items():
    result = subprocess.run(['python3', str(here/command[0]), *command[1:]],
                            check=True, capture_output=True, text=True)
    json.loads(result.stdout)
    (target/filename).write_text(result.stdout)
result = subprocess.run(['kicad-cli', 'pcb', 'drc', str(check), '--output',
    str(target/'drc.json'), '--format', 'json'], capture_output=True, text=True)
(target/'drc.log').write_text(result.stdout+result.stderr)
result.check_returncode()
drc = json.loads((target/'drc.json').read_text())
print(json.dumps({'candidate': name, 'native': str(native),
    'sha256': hashlib.sha256(snapshot.read_bytes()).hexdigest(),
    'violations': len(drc.get('violations', [])),
    'unconnected': len(drc.get('unconnected_items', [])),
    'schematic_parity_items': len(drc.get('schematic_parity', [])),
    'review_directory': str(target)}, indent=2))
