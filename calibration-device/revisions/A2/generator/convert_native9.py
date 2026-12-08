#!/usr/bin/env python3
"""Create a disposable KiCad9 check copy without changing the native kicad-rs project."""
import argparse,importlib.util,json,re,shutil,subprocess,sys
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--kicad-rs-root',default='/root/workspace/kicad-rs');a=p.parse_args()
root=Path(__file__).resolve().parents[1];out=root/'review/native9';out.mkdir(exist_ok=True)
script=Path(a.kicad_rs_root)/'harness/gui-parity/boards/downgrade-board.py'
spec=importlib.util.spec_from_file_location('downgrade',script);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
src=root/'hardware/cal-source-a2.kicad_pcb';dst=out/src.name
subprocess.run([sys.executable,str(script),str(src),str(dst)],check=True)
s=dst.read_text()
for key in ['spec_frequency','dielectric_model','knockout']:s=m.drop_block(s,key)
s=s.replace('(setup', '(setup (tenting front back)', 1)
dst.write_text(s)
from sexpr import A,parse,dump,child,children
DROP_SCH={'in_pos_files','duplicate_pin_numbers_are_jumpers','show_name','do_not_autoplace','net_chain'}
def downgrade_sch(node):
 if not isinstance(node,list):return
 node[:]=[x for x in node if not (isinstance(x,list) and x and x[0] in DROP_SCH)]
 if node and node[0]=='body_style':node[0]=A('convert')
 if node and node[0]=='power' and len(node)>1:node[:]=[A('power')]
 if node and node[0]=='property':
  hi=child(node,'hide')
  if hi:
   node.remove(hi);ef=child(node,'effects')
   if ef is None:ef=[A('effects')];node.append(ef)
   ef.append(hi)
 for x in node:downgrade_sch(x)
for f in (root/'hardware').glob('*'):
 if f.suffix in ['.kicad_sch','.kicad_sym']:
  doc=parse(f.read_text());version=child(doc,'version');version[1]=A('20250114' if f.suffix=='.kicad_sch' else '20241209');downgrade_sch(doc);(out/f.name).write_text(dump(doc)+'\n')
 elif f.name in ['sym-lib-table','fp-lib-table'] or f.suffix in ['.kicad_pro','.kicad_dru']:shutil.copyfile(f,out/f.name)
shutil.copytree(root/'hardware/CalSource.pretty',out/'CalSource.pretty',dirs_exist_ok=True)
# Verify transformations preserve board connectivity and physical coordinates.
from sexpr import parse,child,children
original=parse(src.read_text());converted=parse(dst.read_text())
def physical(b):
 netids={v[1]:v[2] for v in children(b,'net') if len(v)>2};items=[]
 def name(n):return n[-1] if len(n)>2 else netids.get(n[1],n[1])
 for f in children(b,'footprint'):
  rf=next(v[2] for v in children(f,'property') if v[1]=='Reference')
  items.append(('footprint',str(rf),str(child(f,'at')),str(child(f,'layer'))))
  for pad in children(f,'pad'):
   net=child(pad,'net');items.append(('pad',str(rf),str(pad[1]),str(child(pad,'at')),str([v for v in pad if not isinstance(v,list) or v[0] not in ['net','uuid','tenting']]),str(name(net) if net else '')))
 for key in ['segment','arc','via']:
  for t in children(b,key):
   net=child(t,'net');items.append((key,str([v for v in t if not isinstance(v,list) or v[0] not in ['net','tenting']]),str(name(net) if net else '')))
 for z in children(b,'zone'):
  net=child(z,'net')
  geom=[v for v in z if not isinstance(v,list) or v[0] not in ['net','net_name','filled_areas_thickness','uuid']]
  items.append(('zone',str(geom),str(name(net) if net else '')))
 return sorted(items)
x,y=physical(original),physical(converted);assert x==y,'Physical copper/connectivity changed during compatibility conversion'
(out/'equivalence.json').write_text(json.dumps(dict(equal=True,compared_items=len(x),transformations=['version9','numbered nets','drop unsupported tenting/covering/plugging/capping/filling/jumpers','drop knockout/spec_frequency/dielectric_model']),indent=2)+'\n')
print('PASS: KiCad9 copy preserves',len(x),'footprint/pad/track/via records')
