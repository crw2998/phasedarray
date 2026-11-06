"""Compare placed pad geometry against stock/primary-drawing library packages."""
from pathlib import Path
import math, sys, json, collections, os
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'generator'))
from sexpr import parse, child, children

board = parse((Path(os.environ.get('A3_BOARD', str(ROOT / 'hardware/cal-source-a3.kicad_pcb')))).read_text())
net = parse((ROOT / 'hardware/cal-source-a3.net').read_text())
source = {str(child(c, 'ref')[1]): str(child(c, 'footprint')[1])
          for c in children(child(net, 'components'), 'comp')}

def number(x): return round(float(x), 8)
def primitive_record(p, mirror=False):
    out=[]
    for v in (child(p,'primitives') or [])[1:]:
        assert v[0]=='gr_poly', ('Unhandled custom copper primitive',v[0])
        points=tuple((number(q[1]),number(-float(q[2])if mirror else q[2]))for q in children(child(v,'pts'),'xy'))
        out.append((str(v[0]),points,number(child(v,'width')[1]),str(child(v,'fill')[1])))
    return tuple(out)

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
    if str(p[2]) == 'np_thru_hole':
        # KiCad's F&B.Cu and *.Cu aliases both describe this unplated full-depth drill.
        layers = ['THRU_DRILL' if v in ('F&B.Cu', '*.Cu') else v for v in layers]
    if mirror:
        layers = [('B.'+v[2:] if v.startswith('F.') else 'F.'+v[2:] if v.startswith('B.') else v) for v in layers]
    return (str(p[1]), str(p[2]), shape, number(at[1]),
            number(-float(at[2]) if mirror else at[2]),
            tuple(number(v) for v in sz[1:]), round(pa, 8),
            tuple(str(v) for v in drill[1:]) if drill else (),
            number(ratio[1]) if ratio else None, tuple(sorted(layers)), primitive_record(p,mirror))

checked=[]; problems=[]
for f in children(board, 'footprint'):
    ref = next(str(v[2]) for v in children(f, 'property') if v[1]=='Reference')
    assert str(f[1]) == source[ref], ('Schematic/PCB footprint mismatch', ref, f[1], source[ref])
    lib, name = str(f[1]).split(':', 1)
    folder = ROOT/'hardware/CalSource.pretty' if lib=='CalSource' else Path('/usr/share/kicad/footprints')/(lib+'.pretty')
    original = parse((folder/(name+'.kicad_mod')).read_text())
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
                 'size and shape, including complete custom copper polygons','orientation','drill','corner radius',
                 'copper/mask/paste layers',
                 'schematic/PCB footprint identity'], 'problems':problems}
print(json.dumps(report,indent=2))
if problems: raise SystemExit(1)
