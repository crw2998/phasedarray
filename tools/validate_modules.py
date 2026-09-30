#!/usr/bin/env python3
"""Snapshot both finished module candidates and independently audit each copy."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

here = Path(__file__).resolve().parent
root = here.parent
out = here / 'module-final-validation'
converter = '/root/workspace/kicad-rs/target/debug/nfc_pcb_compat'
source = root / 'inputs/out/mic-module-revD/mic-module.net'
bom = source.with_suffix('.bom.tsv')
configs = {
    'a': (root/'candidate-a/mic-module/mic-module.kicad_pcb',
          root/'candidate-a/mic-module/editable',
          root/'candidate-a/mic-module/manufacturing/smt-cpl.csv'),
    'b': (root/'candidate-b/module/mic-module-D.kicad_pcb',
          root/'candidate-b/module',
          root/'candidate-b/module/assembly-cpl.csv'),
}
summary = {}
for name, (native, project, cpl) in configs.items():
    target = out/name
    target.mkdir(parents=True, exist_ok=True)
    snapshot = target/'native.kicad_pcb'
    shutil.copy2(native, snapshot)
    check = target/'module.kicad_pcb'
    subprocess.run([converter, str(snapshot), str(check)], check=True, capture_output=True)
    pro = json.loads((project/native.with_suffix('.kicad_pro').name).read_text())
    pro['board']['design_settings']['rules'].update({
        'min_copper_edge_clearance': .20, 'min_silk_clearance': .15,
        'min_text_height': 1.0, 'min_text_thickness': .15,
        'min_hole_to_hole': .20, 'solder_mask_min_width': .10,
        'solder_mask_to_copper_clearance': .09,
    })
    check.with_suffix('.kicad_pro').write_text(json.dumps(pro, indent=2)+'\n')
    shutil.copy2(here/'fab-module.kicad_dru', check.with_suffix('.kicad_dru'))
    table = (project/'fp-lib-table').read_text()
    if name == 'a':
        shutil.copytree(project/'footprints.pretty', target/'footprints.pretty', dirs_exist_ok=True)
    else:
        shutil.copytree(root/'candidate-b/project-libs', target/'project-libs', dirs_exist_ok=True)
        table = table.replace('${KIPRJMOD}/../project-libs', '${KIPRJMOD}/project-libs')
    (target/'fp-lib-table').write_text(table)
    commands = {
        'source-audit.json': ['python3', str(here/'audit_board.py'), str(source), str(snapshot), str(check)],
        'paths.json': ['python3', str(here/'measure_paths.py'), str(check), str(here/'module-paths.json')],
        'assembly.json': ['python3', str(here/'audit_assembly.py'), str(bom), str(snapshot), str(cpl)],
        'bom.json': ['python3', str(here/'audit_bom.py'), str(bom), str(cpl.parent/'assembly-bom.csv')],
        'reference.json': ['python3', str(here/'audit_reference.py'), str(check), str(here/'module-paths.json')],
        'loaded-settings.json': ['python3', str(here/'loaded_settings.py'), str(check)],
        'loaded-nets.json': ['python3', str(here/'audit_loaded_nets.py'), str(check)],
    }
    for filename, command in commands.items():
        result = subprocess.run(command, check=True, capture_output=True, text=True)
        json.loads(result.stdout)
        (target/filename).write_text(result.stdout)
    result = subprocess.run(['kicad-cli', 'pcb', 'drc', str(check), '--output', str(target/'drc.json'), '--format', 'json'], capture_output=True, text=True)
    (target/'drc.log').write_text(result.stdout+result.stderr)
    result.check_returncode()
    drc = json.loads((target/'drc.json').read_text())
    audit = json.loads((target/'source-audit.json').read_text())
    summary[name] = {'native_source': str(native), 'sha256': hashlib.sha256(snapshot.read_bytes()).hexdigest(),
        'violations': len(drc.get('violations', [])), 'unconnected': len(drc.get('unconnected_items', [])),
        'mismatches': {k:v for k,v in audit.items() if 'mismatch' in k or 'equal' in k}}
(out/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
print(json.dumps(summary, indent=2))
