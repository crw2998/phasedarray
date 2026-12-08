#!/usr/bin/env python3
"""Export PCB connectivity with an explicit audit of schematic-only battery BT1.

kicad-rs currently omits BT1's nodes but keeps its component metadata despite
(on_board no). Native KiCad9 excludes both. Preserve the raw export and remove
only this independently checked non-PCB metadata from the PCB-facing netlist.
"""
from pathlib import Path
import argparse,json,subprocess
from sexpr import parse,dump,child,children
ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hardware',type=Path,default=ROOT/'hardware');p.add_argument('--report',type=Path,default=ROOT/'review/pcb-netlist-export.json');p.add_argument('--cli',default='/root/workspace/kicad-rs-target/debug/kicad-cli-rs');a=p.parse_args();hw=a.hardware
excluded={}
for f in hw.glob('*.kicad_sch'):
 d=parse(f.read_text())
 for s in children(d,'symbol'):
  props={str(p[1]):str(p[2]) for p in children(s,'property')};r=props.get('Reference','')
  ob=child(s,'on_board')
  if ob and ob[1]=='no':excluded[r]=dict(properties=props,symbol=s,sheet=f.name)
assert set(excluded)=={'BT1'},('Review new non-PCB parts explicitly',list(excluded))
b=excluded['BT1'];s=b['symbol'];props=b['properties']
assert child(s,'in_bom')[1]=='yes' and child(s,'in_pos_files')[1]=='no'
assert props['Footprint']=='' and props['MPN']=='FLY.502728.390' and props['LCSC']=='C5154896'
# The diagram must contain real wires to the unchanged board connector.
d=parse((hw/b['sheet']).read_text());edges={}
for w in children(d,'wire'):
 pts=children(child(w,'pts'),'xy');u,v=[tuple(float(x) for x in q[1:3]) for q in pts];edges.setdefault(u,set()).add(v);edges.setdefault(v,set()).add(u)
def reachable(start):
 todo=[start];seen=set()
 while todo:
  u=todo.pop()
  if u in seen:continue
  seen.add(u);todo.extend(edges.get(u,set())-seen)
 return seen
assert (60.96,55.88) in reachable((25.4,55.88)),'Pack positive must reach J2 pin1'
assert (60.96,58.42) in reachable((25.4,63.5)),'Pack negative must reach J2 pin2'
assert (60.96,58.42) not in reachable((25.4,55.88)),'Pack leads must remain distinct'
raw=hw/'cal-source-a4.rs-raw.net';out=hw/'cal-source-a4.net'
subprocess.run([a.cli,'sch','export','netlist','-o',str(raw),str(hw/'cal-source-a4.kicad_sch')],check=True)
doc=parse(raw.read_text());comps=child(doc,'components');rawrefs={str(child(c,'ref')[1]) for c in children(comps,'comp')}
ns=children(child(doc,'nets'),'net');nodes=[(str(child(n,'ref')[1]),str(child(n,'pin')[1])) for net in ns for n in children(net,'node')]
assert len(rawrefs)==96 and 'BT1' in rawrefs
assert not any(r in excluded for r,p in nodes),'Unexpected offboard nodes require a new reviewed export policy'
comps[:]=[x for x in comps if not(isinstance(x,list) and x and x[0]=='comp' and str(child(x,'ref')[1]) in excluded)]
assert len(children(comps,'comp'))==95 and len(nodes)==274 and len(ns)==66
out.write_text(dump(doc)+'\n')
r=dict(passed=True,raw_components=96,pcb_components=95,pcb_nodes=274,net_partitions=66,
 excluded_non_pcb_refs=['BT1'],battery_in_procurement_bom=True,battery_has_no_pcb_footprint=True,
 explicit_pack_to_J2_wires_checked=True,raw_export=raw.name,pcb_export=out.name,
 normalization='Remove only offboard BT1 component metadata; nodes/partitions untouched')
a.report.parent.mkdir(parents=True,exist_ok=True);a.report.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
