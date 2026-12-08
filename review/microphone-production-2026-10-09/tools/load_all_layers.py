import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg
from collections import Counter
orig_dir, ok_dir, job = sys.argv[1:4]
print("== original KiCad Gerbers")
for f in sorted(os.listdir(orig_dir)):
    if f.endswith(('.drl', '.gbrjob')): continue
    t = time.time(); objs, info = cg.read_gerber(os.path.join(orig_dir, f)); g = cg.paint(objs)
    print(f"{f:34} {info['units']} {info['format']:14} objs={len(objs):5} {dict(Counter(o.kind for o in objs))} clear={sum(not o.dark for o in objs)} area={g.area:9.4f} bounds={[round(v,3) for v in g.bounds] if not g.is_empty else None} {time.time()-t:.1f}s")
print("== JLC CAM Gerbers (ok/)")
for f in sorted(os.listdir(ok_dir)):
    if f.endswith(('.ddw', '.tgz')): continue
    t = time.time(); objs, info = cg.read_gerber(os.path.join(ok_dir, f)); g = cg.paint(objs)
    print(f"{f:34} {info['units']} {info['format']:14} objs={len(objs):5} {dict(Counter(o.kind for o in objs))} clear={sum(not o.dark for o in objs)} area={g.area:9.4f} bounds={[round(v,3) for v in g.bounds] if not g.is_empty else None} {time.time()-t:.1f}s")
print("== ODB++ job")
for step in ('orig', 'net', 'edit', 'set'):
    for layer in ('tl', 'bl', 'ts', 'bs', 'to', 'bo', 'gtp', 'gbp', 'ko', 'drl', 'npth', 'sk', 'vcut', 'qrt', 'qrb'):
        t = time.time(); objs = cg.read_odb(job, step, layer); g = cg.paint([o for o in objs if o.kind != 'text'])
        print(f"{step:5} {layer:5} objs={len(objs):5} {dict(Counter(o.kind for o in objs))} clear={sum(not o.dark for o in objs)} area={g.area:9.4f} bounds={[round(v,3) for v in g.bounds] if not g.is_empty else None} {time.time()-t:.1f}s")
