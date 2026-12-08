#!/usr/bin/env python3
"""Independent exported-solid, assembly, clearance and service-path checks."""
from pathlib import Path
import json,math,sys,hashlib,zipfile,xml.etree.ElementTree as ET
import FreeCAD as A
import Part,Mesh
R=Path(__file__).resolve().parent;O=R/'output';c=json.loads((R/'interface.json').read_text());k=c['case'];q=c['cup'];sp=c['speaker'];bat=c['battery'];f=c['screws'];V=A.Vector
D=A.openDocument(str(O/'calibration-source-A4-enclosure.FCStd'));s={o.Name:o.Shape for o in D.Objects};checks=[]
def check(name,condition,detail=None):checks.append({'name':name,'pass':bool(condition),'detail':detail})
def box(x,y,z,xx,yy,zz):return Part.makeBox(xx-x,yy-y,zz-z,V(x,y,z))
def cyl(r,h,x,y,z):return Part.makeCylinder(r,h,V(x,y,z))
def bounds(sh):
 b=sh.BoundBox;return[b.XMin,b.YMin,b.ZMin,b.XMax,b.YMax,b.ZMax]
def near(a,b,t=.01):return abs(a-b)<=t
cx,cy=sp['center']
# Prove an interior box empty against the exported back shell once, then use set
# containment to avoid repeating expensive booleans for every tiny pad inside it.
# This is a geometric proof, not a waiver based on the builder's intentions.
back_shell=s['Printed_back_shell'];clear_region=box(1.01,0,-5.3,31.99,48,30)
clear_proof=back_shell.common(clear_region).Volume<1e-9
check('verified empty interior region for accelerated intersections',clear_proof)
stats={'exact_booleans':0,'disjoint_bounds':0,'proven_empty_region':0}
def inside_clear(sh):
 b=sh.BoundBox
 return b.XMin>=1.010001 and b.XMax<=31.989999 and b.YMin>=.000001 and b.YMax<=47.999999 and b.ZMin>=-5.299999 and b.ZMax<=29.999999
def overlap(a,b):
 aa=a.BoundBox;bb=b.BoundBox
 if aa.XMax<bb.XMin or bb.XMax<aa.XMin or aa.YMax<bb.YMin or bb.YMax<aa.YMin or aa.ZMax<bb.ZMin or bb.ZMax<aa.ZMin:
  stats['disjoint_bounds']+=1;return 0.0
 if clear_proof and((a is back_shell and inside_clear(b))or(b is back_shell and inside_clear(a))):
  stats['proven_empty_region']+=1;return 0.0
 stats['exact_booleans']+=1;return a.common(b).Volume
print('Checking exported A4 solids and file hashes...',flush=True)
for n,sh in s.items():check(n+' native valid single solid',sh.isValid()and len(sh.Solids)==1)
with zipfile.ZipFile(O/'calibration-source-A4-enclosure.FCStd')as z:
 root=ET.fromstring(z.read('GuiDocument.xml'));check('native GUI colors preserved',len(root.findall('.//Property[@name="ShapeColor"]'))==len(s))
for slug in ['back-shell','front-cover','rear-cap']:
 sh=Part.Shape();sh.read(str(O/(slug+'.step')));m=Mesh.Mesh(str(O/(slug+'.stl')));native=s['Printed_'+slug.replace('-','_')];bb=sh.BoundBox;mb=m.BoundBox
 check(slug+' STEP valid single solid',sh.isValid()and len(sh.Solids)==1)
 check(slug+' STEP/native volume',near(sh.Volume,native.Volume))
 check(slug+' manifold STL',m.isSolid()and not m.hasNonManifolds())
 check(slug+' positive mesh volume',m.Volume>0)
 check(slug+' STL/STEP volume error <0.2%',abs(m.Volume-sh.Volume)/sh.Volume<.002,[m.Volume,sh.Volume])
 check(slug+' flat bed at Z0',abs(mb.ZMin)<.001)
 check(slug+' fits250mm build area',max(mb.XLength,mb.YLength,mb.ZLength)<250)
 check(slug+' bounds agree',all(near(x,y,.01)for x,y in zip(bounds(sh),[mb.XMin,mb.YMin,mb.ZMin,mb.XMax,mb.YMax,mb.ZMax])))
a=Part.Shape();a.read(str(O/'assembly-reference.step'));check('assembly STEP valid',a.isValid());check('assembly STEP all solids',len(a.Solids)==len(s),[len(a.Solids),len(s)])
remaining=list(a.Solids)
for name,sh in s.items():
 hits=[v for v in remaining if abs(v.Volume-sh.Volume)<.01 and all(near(x,y,.001)for x,y in zip(bounds(v),bounds(sh)))]
 check(name+' assembly STEP position/volume agrees',len(hits)==1,len(hits))
 if len(hits)==1:remaining.remove(hits[0])
check('no unmatched assembly STEP solids',not remaining,len(remaining))
manifest=json.loads((O/'build-manifest.json').read_text())
for name,sha in manifest['inputs'].items():check('build input hash '+name,hashlib.sha256((R/name).read_bytes()).hexdigest()==sha)
for name,sha in manifest['outputs'].items():check('CAD output hash '+name,hashlib.sha256((O/name).read_bytes()).hexdigest()==sha)
c1bb=s['Component_C1'].BoundBox
check('C1 native envelope covers Samsung primary max1.20x0.70x0.70',sorted([c1bb.XLength,c1bb.YLength])[0]>=.7-1e-8 and sorted([c1bb.XLength,c1bb.YLength])[1]>=1.2-1e-8 and c1bb.ZLength>=.7-1e-8,[c1bb.XLength,c1bb.YLength,c1bb.ZLength])
print('Checking assembly intersections...',flush=True)
printed=['Printed_back_shell','Printed_front_cover','Printed_rear_cap']
for name in printed:
 for other in s:
  if other==name:continue
  vol=overlap(s[name],s[other])
  check(name+' clears '+other,vol<1e-5,vol)
# Cup rear disk cannot leak through PCB via holes: it is a separate uninterrupted barrier.
barrier=cyl(8.8,q['cap_thickness'],cx,cy,q['cap_back'])
check('rear disk continuous across full chamber',s['Printed_rear_cap'].common(barrier).Volume>barrier.Volume*.999)
check('rear disk is at least1.2mm thick inside chamber',near(q['cap_thickness'],1.2))
check('RTV groove retains≥1mm back wall',q['cap_thickness']-.2>=1)
check('cap-to-PCB worst clearance≥0.2mm',q['cap_back']-.35-.1>=.2,q['cap_back']-.35-.1)
check('clip-to-PCB worst clearance≥0.2mm',q['lip_bottom']-.35-.1>=.2,q['lip_bottom']-.35-.1)
check('bayonet lips are four0.2mm layers',q['lip_top']-q['lip_bottom']>=.8-1e-8)
check('bayonet slot nominal insertion clearance≥0.25mm',q['cap_back']-q['lip_top']>=.25-1e-8)
# Cap enters between the clips at30° CCW, then rotates to its closed position.
for dz in [-3,-2,-1,-.5,0]:
 moving=s['Printed_rear_cap'].copy();moving.rotate(V(cx,cy,0),V(0,0,1),q['entry_rotation']);moving.translate(V(0,0,dz))
 check('cap insertion z'+str(dz)+' clears cover',moving.common(s['Printed_front_cover']).Volume<1e-5)
for angle in range(-30,1,3):
 moving=s['Printed_rear_cap'].copy();moving.rotate(V(cx,cy,0),V(0,0,1),angle)
 check('cap rotation '+str(angle)+' clears cover',moving.common(s['Printed_front_cover']).Volume<1e-5)
# Axial extraction is blocked by three separate lips even if the RTV loses adhesion.
for angle in q['clip_angles']:
 ear=s['Printed_rear_cap'].common(cyl(q['ear_outer']+.1,q['cap_thickness'],cx,cy,q['cap_back']))
 moved=s['Printed_rear_cap'].copy();moved.translate(V(0,0,-.5));hit=moved.common(s['Printed_front_cover'])
 # Check each lip separately by its quadrant-local box, not only total collision.
 x=cx+12*math.cos(math.radians(angle));y=cy+12*math.sin(math.radians(angle));region=box(x-3,y-3,0,x+3,y+3,2)
 check('retaining lip '+str(angle)+' blocks unrotated removal',hit.common(region).Volume>.05,hit.common(region).Volume)
print('Checking cap and case service paths...',flush=True)
# Whole cover lifts then slides out of its two antenna-end hooks; speaker/cap stay with it.
obstacles=['Printed_back_shell','PCB_reference','Battery_FLYOUNG502728390']+[n for n in s if n.startswith('Component_')]
for dy,dz in [(0,.5),(0,1),(0,1.8),(.5,1.8),(1,1.8),(2,1.8),(2,4),(2,15)]:
 moving=s['Printed_front_cover'].copy();moving.translate(V(0,dy,dz))
 for n in obstacles:check('cover service '+str([dy,dz])+' clears '+n,overlap(moving,s[n])<1e-5)
# With the cover removed and battery unplugged, the complete PCB lifts vertically from its seats.
for dz in [.5,1,2,3,4,5,6,10]:
 for name in ['PCB_reference']+[n for n in s if n.startswith('Component_')]:
  sh=s[name].copy();sh.translate(V(0,0,dz));check(name+' PCB removal lift'+str(dz),overlap(sh,s['Printed_back_shell'])<1e-5)
for dx,dy in [(-.3,0),(.3,0),(0,-.3),(0,.3)]:
 sh=s['PCB_reference'].copy();sh.translate(V(dx,dy,0));check('FR4 positive stop '+str([dx,dy]),overlap(sh,s['Printed_back_shell'])>1e-5)
# Actual chamber air excludes all front-facing air and a maximum-size cylindrical driver.
chamber=cyl(q['inner_diameter']/2,k['front_ledge']-q['cap_front'],cx,cy,q['cap_front'])
frontair=cyl(6.1,.8,cx,cy,sp['front_z']-.8)
net=chamber.cut(s['Speaker_AS01508MR']).cut(s['Speaker_front_adhesive']).cut(s['Printed_front_cover']).cut(frontair)
worst=cyl(sp['diameter_max']/2,sp['depth_max'],cx,cy,sp['front_z']-sp['depth_max'])
low=chamber.cut(worst).cut(s['Printed_front_cover']).cut(frontair)
check('nominal rear air exceeds1cm3',net.Volume>1000,net.Volume/1000)
check('conservative rear air with40mm3 wires exceeds1cm3',low.Volume-40>1000,(low.Volume-40)/1000)
check('front grille air excluded',net.common(cyl(6.1,2,cx,cy,sp['front_z']-.8+.0001)).Volume<1e-5)
vent=cyl(7.6,.8,cx,cy,sp['rear_z']).cut(cyl(5.5,.81,cx,cy,sp['rear_z']-.005))
check('rear vents clear of printed plastic',sum(s[n].common(vent).Volume for n in printed)<1e-5)
rear_gap=sp['front_z']-sp['depth_max']-q['cap_front']-.15-.1-.1
check('worst rear clearance≥3mm',rear_gap>=3,rear_gap)
check('radial rear-vent passage≥1mm',(q['inner_diameter']-sp['diameter_max'])/2>=1)
check('grille clearance≥1mm',k['grille_back']-(sp['front_z']-.8)>=1)
# Case never squeezes pouch, full film sensor or cable housing.
cellbox=s['Battery_FLYOUNG502728390'];cavity=box(*bat['cavity_min'],*bat['cavity_max'])
check('battery clear allocation≥32×30×7.5',all((b-a)>=v-1e-8 for a,b,v in zip(bat['cavity_min'],bat['cavity_max'],[32,30,7.5])))
check('battery cavity has no printed intrusion',sum(s[n].common(cavity).Volume for n in printed)<1e-5)
check('battery pack dimensions exactmaximum',all(near(v,expected)for v,expected in zip([cellbox.BoundBox.XLength,cellbox.BoundBox.YLength,cellbox.BoundBox.ZLength],bat['pack_max'])))
check('NTC film modeled full25mm plus bare5mm',near(s['NTC_film_103JT025'].BoundBox.XLength,25)and near(s['NTC_terminal_A'].BoundBox.XLength,5))
check('NTC sensor lies flat without forced bend',s['NTC_film_103JT025'].BoundBox.ZLength<=.5+1e-8)
check('NTC head has no rigid floor pressure',s['NTC_film_103JT025'].BoundBox.ZMin-k['floor_top']>=.49)
nt=c['ntc'];hx,ny,nz=nt['head_center'];ntc_max=box(hx-nt['total_length_max'],ny-nt['film_width_max']/2,nz-.25,hx,ny+nt['film_width_max']/2,nz+.25)
check('full32mm NTC film and terminal envelope clears printed cradle',sum(s[n].common(ntc_max).Volume for n in printed)<1e-5)
for p in c['components']:
 envs=[box(v['min'][0]-.25,v['min'][1]-.25,v['min'][2]-.1,v['max'][0]+.25,v['max'][1]+.25,v['max'][2])for v in p.get('sub_envelopes',[p])];env=envs[0]
 for v in envs[1:]:env=env.fuse(v)
 for n in printed+['Battery_FLYOUNG502728390']:check(p['ref']+' worst envelope clears '+n,overlap(env,s[n])<1e-5)
# Battery routes are read back from the exported tubes, not inferred from a drawing.
# Circular swept-tube volume independently gives centerline length before the crimp capture.
rwire=bat['wire_diameter_max']/2
for color in ['red','black']:
 lead=s['Battery_lead_'+color];length=lead.Volume/(math.pi*rwire*rwire)
 check(color+' battery lead plus2mm contact capture fits25mm minimum',length+bat['routing']['contact_capture_allowance']<=bat['lead_minimum_length']-.5,[length,bat['routing']['contact_capture_allowance'],bat['lead_minimum_length']])
 check(color+' wire jacket reserved through1.5mm OD',near(2*rwire,1.5))
check('battery jackets remain separated',s['Battery_lead_red'].distToShape(s['Battery_lead_black'])[0]>=.25,s['Battery_lead_red'].distToShape(s['Battery_lead_black'])[0])
for label in ['A','B']:
 for part in c['components']:
  if part['ref']!='J3':check('NTC extension'+label+' clears component '+part['ref'],overlap(s['NTC_extension_'+label],s['Component_'+part['ref']])<1e-5)
check('drawing-based lead exit is forward tangential',bat['lead_exit_direction']==[0,-1,0])
for dx in [-.5,-1,-2,-3,-4,-4.5]:
 plug=s['battery_plug_reference'].copy();plug.translate(V(dx,0,0))
 check('PH housing withdrawal'+str(dx)+' clears shell',overlap(plug,s['Printed_back_shell'])<1e-5)
# If a housing tool needs room, pack and PCB may rise slightly together without using wire slack.
for dz in [.5,1,2,5,10,15]:
 for name in ['Battery_FLYOUNG502728390','PCB_reference','NTC_film_103JT025','NTC_terminal_A','NTC_terminal_B']+[v for v in s if v.startswith(('Component_','Battery_lead_','NTC_extension_'))]:
  moving=s[name].copy();moving.translate(V(0,0,dz));check(name+' combined service lift'+str(dz),overlap(moving,s['Printed_back_shell'])<1e-5)
print('Checking pads, probes and component envelopes...',flush=True)
# Solder/pad envelopes, including lateral board float, must also clear printed seats.
if(R/'source-geometry.snapshot.json').is_file():
 snapshot=json.loads((R/'source-geometry.snapshot.json').read_text())
 for p in snapshot['pads']:
  x,y=p['xy'];wx,wy=p['size'];a=math.radians(p['rotation']);extra=.25+(.0 if p['ref'].startswith('TP')else.15)
  ex=abs(wx*math.cos(a))/2+abs(wy*math.sin(a))/2+extra;ey=abs(wx*math.sin(a))/2+abs(wy*math.cos(a))/2+extra
  faces=[(-2.1,-1.6),(0,.8)]if p.get('pad_type')=='thru_hole'else[(-2.1,-1.6)if p['side']=='B.Cu'else(0,.035 if p['ref'].startswith('TP')else.5)]
  for bottom,top in faces:
   pad=box(x-ex,y-ey,bottom,x+ex,y+ey,top)
   for n in printed:check(p['ref']+' pad'+p['number']+' at'+str([round(x,3),round(y,3)])+' solder/float Z'+str([bottom,top])+' clears '+n,overlap(pad,s[n])<1e-5)
if(R/'source-geometry.snapshot.json').is_file()and any(p.get('pad_type')=='thru_hole'for p in snapshot['pads']):
 check('cap clears0.8mm F solder plus board bow and print tolerance',q['cap_back']-.8-.35-.1>=.2,q['cap_back']-.8-.35-.1)
for p in c['probes']:
 x,y=p['xy'];tip=cyl(.6,8,x,y,.035)
 check(p['ref']+' service probe clears rear shell',overlap(tip,s['Printed_back_shell'])<1e-5)
# Radio reserve is conservative in XY and spans all depths, not merely the PCB copper layer.
ant=box(*c['antenna']['metal_exclusion_min'],*c['antenna']['metal_exclusion_max'])
for n in s:
 if n.startswith(('M2_','Speaker_','Battery_','NTC_'))or n in ['battery_plug_reference','usb_plug_reference']:
  check(n+' outside antenna metal reserve',s[n].common(ant).Volume<1e-5)
# Reserve a typical12x7mm USB-C overmold through the actual socket mouth.
if 'mouth_center'in c['ports']['usb']:
 mx,my,mz=c['ports']['usb']['mouth_center'];plug=box(mx-.1,my-6,mz-3.5,k['xmax']+10,my+6,mz+3.5)
 for name in printed:check('USB12x7mm overmold clears '+name,overlap(plug,s[name])<1e-5)
print('Checking fasteners, tool access and source binding...',flush=True)
for i,(x,y)in enumerate(f['centers'],1):
 check('screw '+str(i)+' beyond PCB tail',y-1>c['pcb']['length'])
 check('screw '+str(i)+' fully engages nut',f['head_base']-f['length']<f['nut_bottom']-.5)
 # A roof above the nut actually exists, rather than a through hex recess.
 roof=cyl(2.1,.5,x,y,f['nut_bottom']+f['nut_height']+.05).cut(cyl(f['clearance']/2,.51,x,y,f['nut_bottom']+f['nut_height']+.045))
 check('screw '+str(i)+' load-bearing nut roof',s['Printed_back_shell'].common(roof).Volume>roof.Volume*.95)
 check('screw '+str(i)+' body clears pack',s['M2_screw_'+str(i)].common(cellbox).Volume<1e-5)
 for delta in [-10,-8,-6,-4,-2,0]:
  nut=s['M2_nut_'+str(i)].copy();nut.translate(V(delta if i==1 else-delta,0,0))
  check('nut '+str(i)+' side insertion '+str(delta),nut.common(s['Printed_back_shell']).Volume<1e-5)
 tool=cyl(1.8,10,x,y,f['head_base']+2)
 check('screw '+str(i)+' driver access',s['Printed_front_cover'].common(tool).Volume<1e-5)
# Every rear button access hole admits a2mm pen/tool, with no pack or board-support obstruction.
for p in c['ports']['rear_tools']:
 x,y=p['xy'];tool=cyl(1.0,12,x,y,k['bottom']-.1)
 check(p['function']+' rear tool clears shell',s['Printed_back_shell'].common(tool).Volume<1e-5)
 check(p['function']+' rear tool clears pack',cellbox.common(tool).Volume<1e-5)
 for part in c['components']:
  if part['ref']!=p['ref']:check(p['function']+' rear tool clears '+part['ref'],s['Component_'+part['ref']].common(tool).Volume<1e-5)
for p in c['ports'].get('rear_views',[]):
 x,y=p['xy'];sight=cyl(.65,12,x,y,k['bottom']-.1)
 check(p['function']+' rear sight clears shell',s['Printed_back_shell'].common(sight).Volume<1e-5)
 check(p['function']+' rear sight clears pack',cellbox.common(sight).Volume<1e-5)
 for part in c['components']:
  if part['ref']!=p['ref']:check(p['function']+' rear sight clears '+part['ref'],s['Component_'+part['ref']].common(sight).Volume<1e-5)
bound=c['electronics_source'].get('bound',False)
if '--allow-provisional'not in sys.argv:check('final case bound to actual A4 PCB',bound)
live_board_checked=False
if bound:
 from sync_interface import read_board
 pcb=(R/c['electronics_source']['board_relative']).resolve();snap=json.loads((R/'source-geometry.snapshot.json').read_text())
 if pcb.is_file():
  live=read_board(pcb);live_board_checked=True
  check('live final PCB SHA256 matches binding',hashlib.sha256(pcb.read_bytes()).hexdigest()==c['electronics_source']['board_sha256_at_snapshot'])
  check('live PCB poses match snapshot',live['poses']==snap['poses'])
  check('live PCB drills match snapshot',live['holes']==snap['holes'])
  check('live PCB pads match snapshot',live['pads']==snap['pads'])
  check('live S1 Fab rectangles match snapshot',live['fab_rectangles']==snap['fab_rectangles'])
 else:
  check('packaged snapshot is nonempty',len(snap['poses'])>=87 and len(snap['pads'])>200)
  check('packaged snapshot refs match binding',set(p['ref']for p in snap['poses'])==set(c['electronics_source']['physical_refs']))
 check('all PCB physical refs modeled',set(c['electronics_source']['physical_refs'])==set(p['ref']for p in c['components'])|set(p['ref']for p in c['probes'])|set(c.get('external_refs',[])))
if '--require-live'in sys.argv:check('live final PCB available for release check',live_board_checked)
failed=[p for p in checks if not p['pass']]
report={'status':'pass'if not failed else'FAIL','provisional':not bound,'live_board_checked':live_board_checked,'intersection_statistics':stats,'checks':len(checks),'failures':len(failed),'case_dimensions_mm':[k['xmax']-k['xmin'],k['ymax']-k['ymin'],k['front']-k['bottom']],'nominal_rear_cm3':net.Volume/1000,'worst_rear_after_wire_allowance_cm3':(low.Volume-40)/1000,'solid_plastic_cm3':sum(s[n].Volume for n in printed)/1000,'interface_sha256':hashlib.sha256((R/'interface.json').read_bytes()).hexdigest(),'native_sha256':hashlib.sha256((O/'calibration-source-A4-enclosure.FCStd').read_bytes()).hexdigest(),'items':checks}
(O/'independent-checks.json').write_text(json.dumps(report,indent=2)+'\n');(O/'verification-status.json').write_text(json.dumps({'status':'current'if not failed else'FAIL','footprints':len(c['electronics_source'].get('physical_refs',[])),'provisional':not bound,'interface_sha256':report['interface_sha256'],'native_sha256':report['native_sha256']},indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k!='items'},indent=2))
for p in failed:print('FAIL',p['name'],p['detail'])
raise SystemExit(bool(failed))
