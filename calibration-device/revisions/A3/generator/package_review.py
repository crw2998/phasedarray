#!/usr/bin/env python3
"""Archive the checked A3 prototype CAD and evidence; not a PCBA order ZIP."""
from pathlib import Path
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]
audit = json.loads((ROOT / 'review/parent-audit.json').read_text())
assert audit['status'] == 'pass', 'Integration review is incomplete'
assert audit['rust_drc_errors'] == audit['native_drc_errors'] == 0
assert audit['rust_drc_warnings'] == audit['native_drc_warnings'] == 0
assert audit['rust_erc_errors'] == audit['native_erc_errors'] == 0
assert audit['rust_erc_warnings'] == audit['native_erc_warnings'] == 0
assert audit['unconnected'] == 0
assert audit['case_bound'], 'Case must be checked against the finished PCB'
for name, expected in audit['source_sha256'].items():
    path = ROOT / name
    assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, f'Stale review: {name}'
for name, expected in audit['report_sha256'].items():
    path = ROOT / 'review' / name
    assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, f'Stale report: {name}'

paths = [ROOT / 'README.md', ROOT / '.gitignore']
for directory in ['hardware', 'generator', 'docs', 'exports', 'review', 'layout', 'battery', 'cost', 'manufacturing']:
    for path in (ROOT / directory).rglob('*'):
        rel = path.relative_to(ROOT)
        if not path.is_file() or any(part in ['__pycache__', '.history', 'target'] or part.endswith('.history') for part in rel.parts):
            continue
        if path.suffix in ['.pyc', '.lck', '.kicad_prl', '.FCBak', '.tmp']:
            continue
        if path.name in ['package-check.json', '.pcbr-lock']:
            continue
        paths.append(path)
paths = sorted(set(paths))
manifest = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
output = ROOT / 'calibration-source-A3-cad-review.zip'
temporary = output.with_suffix('.zip.tmp')
with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
    for path in paths:
        archive.write(path, str(path.relative_to(ROOT)))
    archive.writestr('SHA256SUMS', ''.join(f'{digest}  {name}\n' for name, digest in manifest.items()))
with zipfile.ZipFile(temporary) as archive:
    for name, digest in manifest.items():
        assert hashlib.sha256(archive.read(name)).hexdigest() == digest, name
temporary.replace(output)
report = {
    'status': 'pass', 'zip': output.name, 'files': len(paths) + 1,
    'verified_payload_members': len(manifest), 'bytes': output.stat().st_size,
    'sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
    'purpose': 'prototype CAD review; firmware and physical qualification pending; not a PCBA order ZIP',
}
(ROOT / 'review/package-check.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
