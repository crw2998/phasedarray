#!/usr/bin/env python3
"""Bind the final check reports and exported previews to explicit CAD hashes."""
import collections
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
review = root / 'review'


def load(name):
    return json.loads((review / name).read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def erc_violations(report):
    return [v for sheet in report['sheets'] for v in sheet.get('violations', [])]


report = load('verification-summary.json')
drc, native_drc = load('drc-rs.json'), load('drc-native.json')
erc, native_erc = erc_violations(load('erc-rs.json')), erc_violations(load('erc-native.json'))
report['board_sha256'] = sha(root / 'hardware/cal-source-a1.kicad_pcb')
report['rust_drc'] = {k: drc[k] for k in ('errors', 'warnings', 'unconnected')}
report['rust_erc'] = dict(errors=sum(v['severity'] == 'error' for v in erc),
                          warnings=sum(v['severity'] == 'warning' for v in erc))
report['native_drc'] = dict(errors=sum(v['severity'] == 'error' for v in native_drc['violations']),
                            unconnected=len(native_drc['unconnected_items']),
                            warning_types=dict(collections.Counter(v['type'] for v in native_drc['violations'] if v['severity'] == 'warning')))
report['native_erc'] = dict(errors=sum(v['severity'] == 'error' for v in native_erc),
                            warning_types=dict(collections.Counter(v['type'] for v in native_erc if v['severity'] == 'warning')))
report['native_netcheck'] = load('native-netcheck.json')
report['copper_conversion'] = load('native9/equivalence.json')
assert all(v == 0 for v in report['rust_drc'].values())
assert all(v == 0 for v in report['rust_erc'].values())
assert report['native_drc']['errors'] == report['native_drc']['unconnected'] == 0
assert report['native_erc']['errors'] == 0
assert report['native_netcheck']['ok'] and report['copper_conversion']['equal']
(review / 'verification-summary.json').write_text(json.dumps(report, indent=2) + '\n')
cad = sorted((root / 'hardware').glob('*.kicad_pcb')) + sorted((root / 'hardware').glob('*.kicad_sch'))
(review / 'final-cad-sha256.txt').write_text(''.join(sha(p)+'  '+str(p.relative_to(root))+'\n' for p in cad))
files = sorted([p for p in (root / 'hardware').iterdir() if p.is_file() and not p.name.endswith(('pcbr-lock', 'lck'))]
               + [p for p in (root / 'exports').iterdir() if p.is_file()])
(review / 'artifact-sha256.txt').write_text(''.join(sha(p)+'  '+str(p.relative_to(root))+'\n' for p in files))
print(json.dumps(report, indent=2))
