#!/usr/bin/env python3
"""Preserve D1 and create D2: move LR outside the real MK1 ground annulus."""
import hashlib
import json
import math
import re
from pathlib import Path
import shutil
import pcbnew

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / 'cad/kicad9-pcb/module/mic-module.kicad_pcb'
EXPECTED = 'c93cde10f9fc0dfc9647c74d383bb54ede736c36f1c77c758b87a24aac60e962'
REVIEW = ROOT / 'review/module-D2'
DEST = ROOT / 'cad/kicad9-pcb/module-D2'
UPDATES = {
    '301ea052-9ea5-4aed-84d5-49f5a79248a5': ((15.79, 12.086925), (15.79, 21.4)),
    '133c80c2-25ab-40e6-a241-27cd18de0c18': ((16.12, 23.596468), (15.276468, 24.44)),
    'ef5a3f87-3f51-470c-ae17-01c53c1e8878': ((15.276468, 24.44), (13.79, 24.44)),
}
ADDITIONS = [
    ((15.79, 21.4), (16.12, 21.73)),
    ((16.12, 21.73), (16.12, 23.596468)),
    ((13.79, 24.44), (13.2, 23.85)),
]

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def vec(xy): return pcbnew.VECTOR2I(*(round(v * 1e6) for v in xy))
def describe(t):
    return {'uuid': t.m_Uuid.AsString(), 'net': t.GetNetname(),
            'start_mm': pcbnew.ToMM(t.GetStart()), 'end_mm': pcbnew.ToMM(t.GetEnd()),
            'width_mm': pcbnew.ToMM(t.GetWidth()), 'layer': t.GetLayerName()}

def minimal_text(original, saved, changes):
    # Saving with KiCad expands implicit font defaults and refilling both layers
    # slightly re-polygonises the unaffected back pour. Keep every original block
    # except the declared LR edits and the newly filled front zone.
    pattern = re.compile(r'^\t\((\w+)\n.*?^\t\)\n', re.M | re.S)
    blocks = list(pattern.finditer(saved))
    keyed = {re.search(r'\(uuid "([^"]+)"\)', m[0])[1]: m[0]
             for m in blocks if m[1] in ('segment', 'zone')}
    changed = {c['before']['uuid'] for c in changes['changed_tracks']}
    text = original
    for match in pattern.finditer(original):
        if match[1] not in ('segment', 'zone'): continue
        uid = re.search(r'\(uuid "([^"]+)"\)', match[0])[1]
        if uid in changed:
            text = text.replace(match[0], keyed[uid], 1)
        elif match[1] == 'zone' and '(layer "F.Cu")' in match[0]:
            fill = '\t\t(filled_polygon\n'
            # Preserve zone configuration and outline too; replace fill only.
            front = match[0][:match[0].index(fill)]
            filled = keyed[uid][keyed[uid].index(fill):]
            text = text.replace(match[0], front + filled, 1)
    added = ''.join(keyed[c['uuid']] for c in changes['added_tracks'])
    where = text.index('\t(zone\n')
    return text[:where] + added + text[where:]

def polygon_check_copy(target):
    # Diagnostic only: expose the circle-stroke DRC blind spot without changing
    # the production footprint, mask, paste or physical ring land pattern.
    text = target.read_text()
    old = ('\t\t\t\t(gr_circle\n\t\t\t\t\t(center 0 0.81)\n'
           '\t\t\t\t\t(end 0.82 0.81)\n\t\t\t\t\t(width 0.44)\n'
           '\t\t\t\t\t(fill no)\n\t\t\t\t)\n')
    assert text.count(old) == 1
    n = 256
    pts = [(r * math.cos(sign * 2 * math.pi * i / n),
            .81 + r * math.sin(sign * 2 * math.pi * i / n))
           for r, sign in [(1.04, 1), (.60, -1)] for i in range(n + 1)]
    poly = ('\t\t\t\t(gr_poly\n\t\t\t\t\t(pts\n\t\t\t\t\t\t'
            + ' '.join(f'(xy {x:.6f} {y:.6f})' for x, y in pts)
            + '\n\t\t\t\t\t)\n\t\t\t\t\t(width 0)\n'
            '\t\t\t\t\t(fill yes)\n\t\t\t\t)\n')
    diagnostic = REVIEW / 'polygon-ring-check'
    diagnostic.mkdir()
    for name in ['mic-module.kicad_pro', 'mic-module.kicad_dru', 'fp-lib-table']:
        shutil.copyfile(DEST / name, diagnostic / name)
    table = diagnostic / 'fp-lib-table'
    table.write_text(table.read_text().replace('${KIPRJMOD}/../../footprints',
                                              '${KIPRJMOD}/../../../cad/footprints'))
    (diagnostic / target.name).write_text(text.replace(old, poly))

def main():
    assert sha(BASE) == EXPECTED
    assert not DEST.exists() and not REVIEW.exists()
    shutil.copytree(BASE.parent, DEST)
    REVIEW.mkdir(parents=True)
    board = pcbnew.LoadBoard(str(BASE))
    tracks = {t.m_Uuid.AsString(): t for t in board.GetTracks()}
    changes = {'revision': 'Microphone D2, LR routing correction only',
               'baseline_board_sha256': EXPECTED, 'changed_tracks': [], 'added_tracks': []}
    for uid, (start, end) in UPDATES.items():
        track = tracks[uid]
        assert track.GetNetname() == 'Net-(J1-LR)'
        before = describe(track)
        track.SetStart(vec(start)); track.SetEnd(vec(end))
        changes['changed_tracks'].append({'before': before, 'after': describe(track)})
    net = tracks[next(iter(UPDATES))].GetNetCode()
    for start, end in ADDITIONS:
        track = pcbnew.PCB_TRACK(board)
        track.SetStart(vec(start)); track.SetEnd(vec(end))
        track.SetWidth(pcbnew.FromMM(.2)); track.SetLayer(pcbnew.F_Cu)
        track.SetNetCode(net); track.SetLocked(True); board.Add(track)
        changes['added_tracks'].append(describe(track))
    board.BuildConnectivity()
    assert pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    target = DEST / BASE.name
    pcbnew.SaveBoard(str(target), board)
    target.write_text(minimal_text(BASE.read_text(), target.read_text(), changes))
    # SaveBoard also expands the loaded .kicad_pro defaults. Keep the release's
    # exact rule configuration; no design-rule changes are part of D2.
    shutil.copyfile(BASE.with_suffix('.kicad_pro'), target.with_suffix('.kicad_pro'))
    changes['board_sha256'] = sha(target)
    (REVIEW / 'design-changes.json').write_text(json.dumps(changes, indent=2) + '\n')
    native = ROOT / 'cad/native/module-D2'
    assert not native.exists()
    shutil.copytree(ROOT / 'cad/native/module', native)
    # Use the identical, refilled compatible PCB in both source representations.
    shutil.copyfile(target, native / target.name)
    polygon_check_copy(target)
    print(json.dumps(changes, indent=2))

if __name__ == '__main__': main()
