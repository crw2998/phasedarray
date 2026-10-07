"""Verify reviewed PCB snapshots and derive controller mouth positions from footprints."""
from pathlib import Path
import hashlib, json, math, sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
from audit_board import parse, children, child
path=Path(__file__).with_name('hardware_constraints.json')
data=json.loads(path.read_text())
for name,rel in [('controller','cad/kicad9-pcb/controller-E4/mic-controller.kicad_pcb'),('module','cad/kicad9-pcb/module/mic-module.kicad_pcb')]:
    actual=hashlib.sha256((ROOT/rel).read_bytes()).hexdigest()
    assert actual==data['source_board_sha256'][name],(name,'PCB changed; review hardware constraints')
board=parse(ROOT/'cad/kicad9-pcb/controller-E4/mic-controller.kicad_pcb')
ports={};outward={}
for fp in children(board,'footprint'):
    if fp[1]!='Connector_RJ:RJ45_Amphenol_RJHSE5380':continue
    props={p[1]:p[2] for p in children(fp,'property')}
    at=list(map(float,child(fp,'at')[1:]));x,y=at[:2];angle=at[2] if len(at)>2 else 0
    assert angle in (-90,90),('unexpected connector rotation',props['Reference'],angle)
    label=props['Value'].removeprefix('MIC ')
    t=math.radians(angle)
    # KiCad rotations use drawing Y down; local front edge is y=-8.
    mx=x+math.cos(t)*3.56+math.sin(t)*(-8)
    my=y-math.sin(t)*3.56+math.cos(t)*(-8)
    ports[label]=[round(mx-45,6),round(-(my-47),6)]
    outward[label]=[1 if angle==-90 else -1,0]
assert set(ports)=={'1A','1B','2A','2B','3A','3B','4A','4B'}
data['controller']['port_mouths_xy']=dict(sorted(ports.items()))
data['controller']['port_departure_directions_xy']=dict(sorted(outward.items()))
path.write_text(json.dumps(data,indent=2)+'\n')
print(json.dumps(ports,indent=2))
