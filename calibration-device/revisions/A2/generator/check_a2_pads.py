"""Compare placed pad geometry against stock/primary-drawing library packages."""
from pathlib import Path
import math, sys, json, collections
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'generator'))
from sexpr import parse, child, children

board = parse((ROOT / 'hardware/cal-source-a2.kicad_pcb').read_text())
net = parse((ROOT / 'hardware/cal-source-a2.net').read_text())
source = {str(child(c, 'ref')[1]): str(child(c, 'footprint')[1])
          for c in children(child(net, 'components'), 'comp')}

def number(x): return round(float(x), 8)
def pad_record(p, mirror=False, angle=0):
    at = child(p, 'at'); sz = child(p, 'size'); drill = child(p, 'drill')
    pa = float(at[3]) if len(at)>3 else 0
    if mirror: pa = -pa
    pa = (angle + pa) % 180
    shape = str(p[3])
    if shape == 'circle': pa = 0
    # A nonsquare rectangular/oval land's orientation matters. Symmetric shapes repeat at180°.
    if sz and abs(float(sz[1])-float(sz[2])) < 1e-8: pa %= 90
    ratio = child(p, 'roundrect_rratio')
    layers = [str(v) for v in child(p, 'layers')[1:]]
    if mirror:
        layers = [('B.'+v[2:] if v.startswith('F.') else 'F.'+v[2:] if v.startswith('B.') else v) for v in layers]
    return (str(p[1]), str(p[2]), shape, number(at[1]),
            number(-float(at[2]) if mirror else at[2]),
            tuple(number(v) for v in sz[1:]), round(pa, 8),
            tuple(str(v) for v in drill[1:]) if drill else (),
            number(ratio[1]) if ratio else None, tuple(sorted(layers)))

checked=[]; problems=[]
for f in children(board, 'footprint'):
    ref = next(str(v[2]) for v in children(f, 'property') if v[1]=='Reference')
    assert str(f[1]) == source[ref], ('Schematic/PCB footprint mismatch', ref, f[1], source[ref])
    lib, name = str(f[1]).split(':', 1)
    folder = ROOT/'hardware/CalSource.pretty' if lib=='CalSource' else Path('/usr/share/kicad/footprints')/(lib+'.pretty')
    original = parse((folder/(name+'.kicad_mod')).read_text())
    if ref == 'U1':
        for pd in children(original, 'pad'):
            if str(pd[1]) in ['40', '41']:
                ly = child(pd, 'layers')
                ly[:] = [v for v in ly if v != 'F.Paste']
    fp_at = child(f, 'at'); angle = float(fp_at[3]) if len(fp_at)>3 else 0
    back = child(f, 'layer')[1] == 'B.Cu'
    actual = collections.Counter(pad_record(p) for p in children(f, 'pad'))
    expected = collections.Counter(pad_record(p, back, angle) for p in children(original, 'pad'))
    if actual != expected:
        problems.append({'ref':ref,'missing':list((expected-actual).elements()),
                         'unexpected':list((actual-expected).elements())})
    checked.append(ref)
report={'passed':not problems,'footprints_checked':len(checked),
        'scope':['all numbered and mechanical/paste-only pads','relative centers',
                 'size and shape','orientation','drill','corner radius',
                 'copper/mask/paste layers with documented RF no-paste exception',
                 'schematic/PCB footprint identity'], 'problems':problems}
print(json.dumps(report,indent=2))
if problems: raise SystemExit(1)
