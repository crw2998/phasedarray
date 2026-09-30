#!/usr/bin/env python3
"""Independently export a reviewed KiCad board and compare production files."""
import json
from pathlib import Path
import subprocess
import sys
from compare_gerbers import compare

board, provided = map(Path, sys.argv[1:3])
out = board.parent / 'independent-fabrication'
out.mkdir(exist_ok=True)
layers = ['F.Cu', 'B.Cu', 'F.Mask', 'B.Mask', 'F.Paste', 'B.Paste',
          'F.Silkscreen', 'B.Silkscreen', 'Edge.Cuts']
import pcbnew
if pcbnew.LoadBoard(str(board)).GetCopperLayerCount() == 4:
    layers[1:1] = ['In1.Cu', 'In2.Cu']
commands = [
    ['kicad-cli', 'pcb', 'export', 'gerbers', str(board), '--output', str(out)+'/',
     '--layers', ','.join(layers)],
    ['kicad-cli', 'pcb', 'export', 'drill', str(board), '--output', str(out)+'/',
     '--excellon-separate-th'],
]
for cmd in commands:
    subprocess.run(cmd, check=True, capture_output=True, text=True)
rows = []
for path in sorted(out.iterdir()):
    if path.suffix not in {'.gtl', '.gbl', '.g1', '.g2', '.gts', '.gbs', '.gtp',
                           '.gbp', '.gto', '.gbo', '.gm1', '.drl'}:
        continue
    suffix = path.name[len(board.stem):]
    matches = list(provided.glob('*'+suffix))
    if len(matches) != 1:
        raise RuntimeError(f'Expected one supplied match for {suffix}: {matches}')
    rows.append(compare(matches[0], path))
result = {'board': str(board), 'files': rows,
          'all_files_match': all(r['primitive_multiset_equal'] for r in rows)}
(board.parent/'export-comparison.json').write_text(json.dumps(result, indent=2)+'\n')
print(json.dumps(result, indent=2))
