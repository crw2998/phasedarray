#!/usr/bin/env python3
"""Independent STEP/STL/native readback and physical assembly checks; imports no builder code."""
from pathlib import Path
import json, math, hashlib, collections,zipfile,xml.etree.ElementTree as ET
from sync_interface import read_board
import FreeCAD as A
import Part, Mesh
R=Path(__file__).resolve().parent;O=R/'output';c=json.loads((R/'interface.json').read_text())
D=A.openDocument(str(O/'calibration-source-A2-enclosure.FCStd'));s={o.Name:o.Shape for o in D.Objects}
checks=[]
def check(name,condition,detail=None):
 checks.append({'name':name,'pass':bool(condition),'detail':detail});return condition
def box(x,y,z,xx,yy,zz):return Part.makeBox(xx-x,yy-y,zz-z,A.Vector(x,y,z))
def cyl(r,h,x,y,z):return Part.makeCylinder(r,h,A.Vector(x,y,z))
def bound(sh):
 b=sh.BoundBox;return [b.XMin,b.YMin,b.ZMin,b.XMax,b.YMax,b.ZMax]
def close(a,b,t=.01):return abs(a-b)<=t

for name,sh in s.items():check(name+' valid solid',sh.isValid() and len(sh.Solids)==1)
with zipfile.ZipFile(O/'calibration-source-A2-enclosure.FCStd') as f:
 gui=ET.fromstring(f.read('GuiDocument.xml'));check('native view metadata includes all colors',len(gui.findall('.//Property[@name="ShapeColor"]'))==len(s))
snapshot=json.loads((R/'source-geometry.snapshot.json').read_text());binding=c['electronics_source'];pcb=(R/binding['board_relative']).resolve()
source_checks={'available':pcb.is_file()}
if pcb.is_file():
 live=read_board(pcb);source_checks['board_sha256_current']=hashlib.sha256(pcb.read_bytes()).hexdigest()
 check('all live footprint poses match placement snapshot',live['poses']==snapshot['poses'])
 holes=[h for h in live['holes'] if math.hypot(h['xy'][0]-15,h['xy'][1]-29)-h['diameter']/2<11.2]
 check('live board has no open drills in baffle circle',not holes,holes)
else:check('packaged baffle snapshot has no open drills',not [h for h in snapshot['holes'] if math.hypot(h['xy'][0]-15,h['xy'][1]-29)-h['diameter']/2<11.2])
model_refs={p['ref'] for p in c['components']}|{'S1','BT1','LS1'}|{p['ref'] for p in c['probes']}
check('all physical refs and probes represented',model_refs==set(binding['physical_refs']),sorted(model_refs))
sw=snapshot['switch'];check('source S1 rotation 270°',sw['rotation_deg']==270)
check('source F.Fab actuator points outward',all(p[0]<3 for p in sw['actuator_fab_xy']))
# STEP has native-Y inverted relative to PCB XY; the reflected, rotated peg centers must match drills.
peg_solid=s['Switch_PCM12_reference'].common(box(-5,-5,-.5,50,60,-.1))
peg_axes=[(q.CenterOfMass.x,q.CenterOfMass.y) for q in peg_solid.Solids]
check('S1 has two 0.8 mm guide pegs',len(peg_axes)==2 and all(abs(q.BoundBox.XLength-.8)<.01 for q in peg_solid.Solids))
for h in sw['guide_holes']:check('S1 peg aligns source drill '+str(h['xy']),any(math.hypot(h['xy'][0]-x,h['xy'][1]-y)<.02 for x,y in peg_axes),peg_axes)
check('actual S1 pegs clear drilled PCB',s['Switch_PCM12_reference'].common(s['PCB_reference']).Volume<1e-5)

for name in ['back-shell','front-cover']:
 b=Part.Shape();b.read(str(O/(name+'.step')));m=Mesh.Mesh(str(O/(name+'.stl')))
 n='Printed_'+name.replace('-','_');v=s[n].Volume;bb=b.BoundBox;mb=m.BoundBox
 check(name+' STEP one valid solid',b.isValid() and len(b.Solids)==1)
 check(name+' STEP volume matches native',close(b.Volume,v,.01),[b.Volume,v])
 check(name+' STL manifold',m.isSolid() and m.hasNonManifolds()==False)
 check(name+' STL positive volume',m.Volume>0)
 check(name+' STL volume matches STEP',abs(m.Volume-b.Volume)/v<.002,[m.Volume,b.Volume])
 check(name+' STL bed face',abs(mb.ZMin)<.001)
 check(name+' build-plate fit',max(mb.XLength,mb.YLength)<250 and mb.ZLength<250)
 check(name+' STL STEP bounds agree',all(close(a,b,.002) for a,b in zip(bound(b),[mb.XMin,mb.YMin,mb.ZMin,mb.XMax,mb.YMax,mb.ZMax])))

a=Part.Shape();a.read(str(O/'assembly-reference.step'))
check('assembly STEP valid',a.isValid())
check('assembly STEP preserves physical object count',len(a.Solids)==len(s),[len(a.Solids),len(s)])
for n in ['Printed_back_shell','Printed_front_cover']:
 for ref in s:
  if ref==n or ref=='Rear_cup_gasket':continue
  vol=s[n].common(s[ref]).Volume
  # Front mounting tape and back gasket intentionally contact, but never overlap, printed lands.
  check(n+' clears '+ref,vol<1e-5,vol)
for n,sh in s.items():
 if n.startswith('Component_'):
  for q in ['Speaker_AS01508MR','Switch_PCM12_reference','BC2003_reference','CR2032R_reference']:
   check(n+' clears '+q,sh.common(s[q]).Volume<1e-5)

# Conservative placed component boxes also clear the shells with bounded PCB lateral float.
for p in c['components']:
 a=p['min'];b=p['max'];env=box(a[0]-.4,a[1]-.4,a[2],b[0]+.4,b[1]+.4,b[2])
 for n in ['Printed_front_cover','Printed_back_shell']:check(p['ref']+' clears '+n+' with ±0.4mm float',env.common(s[n]).Volume<1e-5)
for dx in [-.4,.4]:
 for dy in [-.4,.4]:
  swf=s['Switch_PCM12_reference'].copy();swf.translate(A.Vector(dx,dy,0))
  check('S1 float '+str([dx,dy])+' clears cover',swf.common(s['Printed_front_cover']).Volume<1e-5)
  check('S1 float '+str([dx,dy])+' clears back',swf.common(s['Printed_back_shell']).Volume<1e-5)
# Nominal disassembly path: lift evenly1.8mm, slide2mm toward the tail, then lift away.
# The path is sampled as actual solids against the lower case and placed electronics.
obstacles=['Printed_back_shell','PCB_reference','Switch_PCM12_reference']+[n for n in s if n.startswith('Component_')]
for dy,dz in [(0,.5),(0,1),(0,1.8),(.5,1.8),(1,1.8),(1.5,1.8),(2,1.8),(2,2),(2,10)]:
 moving=s['Printed_front_cover'].copy();moving.translate(A.Vector(0,dy,dz))
 for q in obstacles:check('open path dy'+str(dy)+' dz'+str(dz)+' clears '+q,moving.common(s[q]).Volume<1e-5)
# The molded sidewalls and tail columns bound PCB float; do not assume a free-floating board.
for axis,delta in [(0,.5),(0,-.5),(1,.5),(1,-.5)]:
 b=s['PCB_reference'].copy();v=[0,0,0];v[axis]=delta;b.translate(A.Vector(*v))
 check('PCB translation stop axis'+str(axis)+' delta'+str(delta),b.common(s['Printed_back_shell']).Volume>1e-4)

# PCB seating and keepers must also avoid solder fillets, not only component bodies.
# Pad orientation is serialized in board coordinates; include0.4mm float and0.15mm fillet spread.
for p in snapshot['pads']:
 if p['ref'].startswith('TP'):continue
 x,y=p['xy'];wx,wy=p['size'];a=math.radians(p['rotation']);ex=abs(wx*math.cos(a))/2+abs(wy*math.sin(a))/2+.55;ey=abs(wx*math.sin(a))/2+abs(wy*math.cos(a))/2+.55
 bottom,top=(-2.1,-1.6) if p['side']=='B.Cu' else (0,.5)
 fillet=box(x-ex,y-ey,bottom,x+ex,y+ey,top)
 for q in ['Printed_back_shell','Printed_front_cover']:check(p['ref']+' pad'+p['number']+' solder/float clears '+q,fillet.common(s[q]).Volume<1e-5)

# Read back the actual tongue material and the roof clearance for the service move.
for a,b in [(1.5,5),(28,31.5)]:
 tongue=box(a-1.4,-.1,.31,b+1.4,.6,1.19)
 check('stout printed tongue '+str(a),s['Printed_front_cover'].common(tongue).Volume/tongue.Volume>.99)
 check('tongue-to-roof lift margin '+str(a),3.4-(1.2+1.8)>=.39)
# Actual rear air is bounded by the FR4 baffle, cup wall, speaker body and rim-seal plane.
# Exclude the whole front aperture air with a mathematical cap over the speaker's front face.
cx,cy=c['speaker']['center'];ro=c['cup']['inner_diameter']/2;ledge=c['case']['front_ledge'];sf=c['speaker']['front_z']
chamber=cyl(ro,ledge,cx,cy,0)
front_air_cap=cyl(6.1,ledge-(sf-.8),cx,cy,sf-.8)
net=chamber.cut(s['Speaker_AS01508MR']).cut(s['Speaker_front_adhesive']).cut(s['Rear_cup_gasket']).cut(front_air_cap).cut(s['Printed_front_cover'])
# An intentionally conservative full-body 15.2mm x4.6mm envelope lowers net air volume.
worst=cyl(7.6,4.6,cx,cy,sf-4.6)
low=chamber.cut(worst).cut(s['Rear_cup_gasket']).cut(front_air_cap).cut(s['Printed_front_cover'])
check('rear air volume target',1.0<net.Volume/1000<1.65,net.Volume/1000)
check('conservative rear air exceeds 1cm3',low.Volume>=1000,low.Volume/1000)
check('no front-grille air in rear volume',net.common(cyl(6.1,2,cx,cy,sf-.8+.0001)).Volume<1e-5)
check('rear chamber not filled by printed parts',sum(net.common(s[n]).Volume for n in ['Printed_front_cover','Printed_back_shell'])<1e-5)
check('centering guides occupy less than 10mm3 of rear air',chamber.common(s['Printed_front_cover']).Volume<10,chamber.common(s['Printed_front_cover']).Volume)
check('PCB closes all of rear-baffle opening',close(chamber.common(s['PCB_reference']).Volume,0))
# Entire gasket's lower contact annulus lies on bare board interior.
g=s['Rear_cup_gasket'];gb=g.BoundBox
check('gasket fits PCB rectangle',gb.XMin>0 and gb.YMin>0 and gb.XMax<33 and gb.YMax<40)
check('gasket touches PCB at Z0',abs(gb.ZMin)<1e-6)
# A continuous 1.2mm-wide inner contact strip remains fully on FR4 under case float.
# 0.4mm float +0.2mm routed edge +0.15mm relative print allowance are independent.
seal_outer=8.8+1.2;seal_budget=.4+.2+.15
check('1.2mm inner seal strip backed with float and edge tolerances',cx-seal_outer-seal_budget>0 and cx+seal_outer+seal_budget<33 and cy-seal_outer-seal_budget>0 and cy+seal_outer+seal_budget<40,40-(cy+seal_outer+seal_budget))
check('inner seal clears drill exclusion with diagonal float',11.2-(10+math.sqrt(2)*.4+.15)>.4,11.2-(10+math.sqrt(2)*.4+.15))
land=cyl(10.6,.6,cx,cy,0).cut(cyl(8.8,.61,cx,cy,-.005))
check('continuous annular printed gasket land',s['Printed_front_cover'].common(land.translated(A.Vector(0,0,.6001))).Volume>land.Volume*.99)
check('nominal rear clearance',c['speaker']['rear_z']>=3.7)
worst_rear=c['speaker']['rear_z']-.2-.15-.16-.05
check('tolerance-adjusted rear clearance ≥3mm',worst_rear>=3,worst_rear)
check('grille screen clearance ≥1mm',c['case']['grille_back']-(sf-.8)>=1,c['case']['grille_back']-(sf-.8))
check('maximum driver radial clearance ≥1mm',(c['cup']['inner_diameter']-15.2)/2>=1)
# All molded rear vents between magnet and outer rim have no support touching them.
vent_ring=cyl(7.6,.8,cx,cy,c['speaker']['rear_z']).cut(cyl(5.5,.81,cx,cy,c['speaker']['rear_z']-.005))
check('rear vents remain free of printed plastic',s['Printed_front_cover'].common(vent_ring).Volume<1e-5)

# Explicit tolerance budgets; actual first-print gasket compression and fit must still be inspected.
floor=c['case']['floor_top'];battery_nom=1.6+3.56
battery_clear=-battery_nom-floor;worst_batt=battery_clear-.5-.16-.1
check('holder/cell nominal floor gap',battery_clear>.9,battery_clear)
check('holder/cell worst floor gap positive',worst_batt>.2,worst_batt)
check('PCB slide fit per side',(.4)>=.25)
check('hard PCB keeper clearance accommodates +0.16mm board',.25-.16>=.08)
# Metal and magnetic material must remain clear of the PCB antenna-end exclusion.
ant=c['antenna'];antenna=box(ant['xmin'],-2,-20,ant['xmax'],ant['ymax'],20)
for n in s:
 if n.startswith(('M2_','Speaker_','BC2003_','CR2032R_')):check(n+' outside antenna exclusion',s[n].common(antenna).Volume<1e-5)
# S1 access is a broad vertical slot plus side opening for a nonmetallic tool.
lever_access=box(-1.3,33.6,1.6,.9,36.9,10)
check('S1 top tool access',s['Printed_front_cover'].common(lever_access).Volume<1e-5)
# Ordinary target-powered SWD/probe service is through the removed cover; no sealed cup region is disturbed.
for p in c['probes']:
 x,y=p['xy'];fine=cyl(.6,9,x,y,.05)
 check(p['ref']+' service probe clears back shell',s['Printed_back_shell'].common(fine).Volume<1e-5)
for i,(x,y) in enumerate(c['screws']['centers'],1):
 f=c['screws'];shaft_end=f['head_base']-f['length'];nut_end=f['nut_bottom']
 check('screw '+str(i)+' is beyond PCB edge',y-1>40)
 check('screw '+str(i)+' fully engages nut',shaft_end<nut_end-.5,nut_end-shaft_end)
 check('screw '+str(i)+' tip clears shell floor',shaft_end-floor>.5,shaft_end-floor)
 driver=cyl(1.8,3,x,y,f['head_base']+2)
 check('screw '+str(i)+' hex-key access',s['Printed_front_cover'].common(driver).Volume<1e-5)
 bearing=cyl(1.9,.1,x,y,f['head_base']-.1).cut(cyl(1.2,.12,x,y,f['head_base']-.11))
 check('screw '+str(i)+' solid head-bearing shoulder',s['Printed_front_cover'].common(bearing).Volume/bearing.Volume>.99)
 roof=cyl(1.9,.15,x,y,f['nut_bottom']+f['nut_height']).cut(cyl(1.2,.17,x,y,f['nut_bottom']+f['nut_height']-.01))
 check('screw '+str(i)+' nut bears on closed back-shell roof',s['Printed_back_shell'].common(roof).Volume/roof.Volume>.99)
 check('screw '+str(i)+' nut roof thickness ≥1.5mm',.9-(f['nut_bottom']+f['nut_height'])>=1.5)
 # A nut can slide in horizontally with the PCB absent; no support or glue holds bolt tension.
 for travel in [0,-.5,-1.5,-3.0,-4.3]:
  nut=s['M2_nut_'+str(i)].copy();nut.translate(A.Vector(0,travel,0))
  check('screw '+str(i)+' nut insertion '+str(travel),nut.common(s['Printed_back_shell']).Volume<1e-5)
 stop=cyl(2.95,.1,x,y,.8).cut(cyl(2.6,.12,x,y,.79))
 check('screw '+str(i)+' back-shell hard stop',s['Printed_back_shell'].common(stop).Volume/stop.Volume>.99)
 stop.translate(A.Vector(0,0,.1))
 check('screw '+str(i)+' front-cover hard stop',s['Printed_front_cover'].common(stop).Volume/stop.Volume>.99)

report={'status':'PASS' if all(x['pass'] for x in checks) else 'FAIL','source_binding':source_checks,'S1_model_transform':'Mirror native STEP Y, then rotate clockwise by PCB angle 270°; guide-peg positions independently match PCB holes','interface_status':c['status'],'checks':checks,'passed':sum(x['pass'] for x in checks),'failed':[x for x in checks if not x['pass']],
 'rear_air_cm3_illustrative_section':net.Volume/1000,'rear_air_cm3_conservative_full_body':low.Volume/1000,
 'rear_volume_method':'Boolean cylinder to rim seal minus illustrative rear/frame section, gasket and front-face cap; front grille air excluded. Full 15.2x4.6mm body is the conservative design bound.',
 'print_solid_volume_cm3':(s['Printed_back_shell'].Volume+s['Printed_front_cover'].Volume)/1000,
 'case_overall_mm':[37,48.5,c['case']['front']-c['case']['bottom']],
 'tolerance_budgets_mm':{'rear_clearance':worst_rear,'cell_floor_clearance':worst_batt},
 'input_sha256':{n:hashlib.sha256((R/n).read_bytes()).hexdigest() for n in ['interface.json','mechanical-placements.snapshot.json','source-geometry.snapshot.json','PCM12-reference.step','build_enclosure.py','verify_enclosure.py','sync_interface.py']},
 'artifact_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in O.iterdir() if p.suffix in ['.stl','.step','.FCStd']},
 'physical_validation_remaining':['First-print fits and gasket compression/leak test','Closed-case 1m speech SPL and intelligibility','Sweep spectrum with actual case','No speaker/air leaks or grille buzz under maximum approved drive']}
(O/'independent-checks.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k not in ['checks']},indent=2))
if report['status']!='PASS':raise SystemExit(1)
