from pathlib import Path
import sys,json,math,re,hashlib,zipfile
sys.path.insert(0,str(Path('review/microphone-production-2026-10-09/tools').resolve()))
import camgeo as cg
from shapely import affinity
from shapely.geometry import box,Point,Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree
OUT=Path(__file__).parent
REL=Path('jlcpcb/E7-D1/controller/fabrication')
OK=OUT/'extracted/ok'
JOB=OUT/'odb/6756809a_y4'
BOARD=box(0,-94,90,0)
# ODB edit has bottom-left origin; release top-left -> subtract94. Gerber set adds5mmXrail.
D={}
R={};C={};O={};RO={};CO={};OO={}
KEYS={'F_Cu':('gtl','tl'),'In1_Cu':('g1','l2'),'In2_Cu':('g2','l3'),'B_Cu':('gbl','bl'),'F_Mask':('gts','ts'),'B_Mask':('gbs','bs'),'F_Silkscreen':('gto','to')}
for key,(ext,name) in KEYS.items():
 print('LAYER',key,flush=True)
 rr,ri=cg.read_gerber(str(REL/f'mic-controller-{key}.{ext}'))
 cc,ci=cg.read_gerber(str(OK/name))
 oo=cg.read_odb(str(JOB),'edit',name)
 for obj in cc:
  if obj.geom is not None:obj.geom=affinity.translate(obj.geom,-5,-94)
  if obj.pos is not None:obj.pos=(obj.pos[0]-5,obj.pos[1]-94)
  if 'pts' in obj.extra:obj.extra['pts']=tuple((x-5,y-94) for x,y in obj.extra['pts'])
 for obj in oo:
  if obj.geom is not None:obj.geom=affinity.translate(obj.geom,0,-94)
  if obj.pos is not None:obj.pos=(obj.pos[0],obj.pos[1]-94)
  if 'pts' in obj.extra:obj.extra['pts']=tuple((x,y-94) for x,y in obj.extra['pts'])
 RO[key]=rr;CO[key]=cc;OO[key]=oo
 a=cg.paint(rr).intersection(BOARD);b=cg.paint(cc).intersection(BOARD);o=cg.paint(oo).intersection(BOARD)
 R[key]=a;C[key]=b;O[key]=o
 delta=a.symmetric_difference(b)
 D[key]={'release_area':a.area,'CAM_area':b.area,'CAM_added_area':b.difference(a).area,'CAM_removed_area':a.difference(b).area,'CAM_vs_ODB_area':b.symmetric_difference(o).area,'release_bounds':a.bounds,'CAM_bounds':b.bounds,'release_objects':len(rr),'CAM_objects':len(cc),'ODB_objects':len(oo)}
 print(D[key],flush=True)
 (OUT/'layer-comparison.json').write_text(json.dumps(D,indent=2))
# Connectivity4layers all pads netassignments from X2 source,throughplatedbarrels.
class UF:
 def __init__(s):s.p={}
 def find(s,a):
  s.p.setdefault(a,a)
  while s.p[a]!=a:s.p[a]=s.p[s.p[a]];a=s.p[a]
  return a
 def union(s,a,b):s.p[s.find(a)]=s.find(b)
CU=['F_Cu','In1_Cu','In2_Cu','B_Cu']
pads=[]
for k in CU:
 for o in RO[k]:
  if o.kind=='flash' and '.P' in o.attrs and '.N'in o.attrs:
   pads.append({'key':k,'ref':o.attrs['.P'][0],'pin':o.attrs['.P'][1],'net':o.attrs['.N'][0],'pos':o.pos,'geom':o.geom})
reldrl=cg.read_excellon(str(REL/'mic-controller-PTH.drl'))
npth=cg.read_excellon(str(REL/'mic-controller-NPTH.drl'))
camdrl=cg.read_odb(str(JOB),'edit','drl')
for o in camdrl:
 o.geom=affinity.translate(o.geom,0,-94)
 if o.pos:o.pos=(o.pos[0],o.pos[1]-94)
 else:o.pos=(o.geom.centroid.x,o.geom.centroid.y)
ctools=cg.read_odb_tools(str(JOB),'edit','drl')
(OUT/'drill-tools.json').write_text(json.dumps(ctools,indent=2))
camplated=[o for o in camdrl if o.attrs.get('.drill')in ('0','2')]
def audit(tag,layergeom,holes):
 print('CONNECTIVITY',tag,flush=True)
 islands={k:[g] if g.geom_type=='Polygon' else list(g.geoms) for k,g in layergeom.items()if k in CU}
 tree={k:STRtree(v) for k,v in islands.items()};uf=UF()
 def hits(k,g):return [int(i) for i in tree[k].query(g,predicate='intersects')]
 for h in holes:
  # Bare nominalhole buffered25um overlaps physicalannularcopper without jumping clearance.
  probe=h.geom.buffer(.025)
  members=[(k,i) for k in CU for i in hits(k,probe)]
  for p in members[1:]:uf.union(members[0],p)
 groups={};nets={};lost=[];multiple=[]
 for p in pads:
  sample=p['geom'].buffer(-.03)
  if sample.is_empty:sample=p['geom']
  h=hits(p['key'],sample)
  if not h:lost.append(f"{p['ref']}.{p['pin']}@{p['key']}");continue
  if len(h)>1:multiple.append(f"{p['ref']}.{p['pin']}@{p['key']}")
  n=p['net']
  if not n:continue
  for i in h:
   root=uf.find((p['key'],i));groups.setdefault(root,{}).setdefault(n,set()).add(f"{p['ref']}.{p['pin']}");nets.setdefault(n,set()).add(root)
 out={'islands':{k:len(v)for k,v in islands.items()},'pads':len(pads),'nets':len(nets),'lost_pads':lost,'pads_crossing_islands':multiple,'open_nets':{n:len(g)for n,g in nets.items()if len(g)>1},'shorts':[{'nets':list(d),'pins':{n:sorted(p)for n,p in d.items()}}for d in groups.values()if len(d)>1]}
 print(out,flush=True);return out
conn={'release':audit('release',R,reldrl),'CAM':audit('CAM',C,camplated),'ODB':audit('ODB',O,camplated)}
(OUT/'connectivity.json').write_text(json.dumps(conn,indent=2))
# Coordinatesfinishedholesmatches versus source. CAM via drill may be larger; comparetoolsfinished.
rows=[]
for h in reldrl+npth:
 matches=sorted(camdrl,key=lambda c:math.dist(h.pos,c.pos));c=matches[0];diam=c.geom.bounds[2]-c.geom.bounds[0]
 tool=min(ctools,key=lambda t:abs(t['DRILL_SIZE_MM']-diam))
 rows.append({'source_xy':[h.pos[0],-h.pos[1]],'source_diameter':h.extra['d'],'source_kind':h.kind,'source_plated':h.attrs['plated'],'CAM_xy':[c.pos[0],-c.pos[1]],'center_shift':math.dist(h.pos,c.pos),'tool':tool,'CAM_attr':c.attrs,'.source_attrs':h.attrs})
(OUT/'holes.json').write_text(json.dumps(rows,indent=2))
# per-sourcepad actualfinalcoppercoverage andmaskopening/shape.
padrows=[]
for p in pads:
 if p['key']!='F_Cu':continue
 g=p['geom'];small=g.buffer(-.01)
 if small.is_empty:small=g
 padrows.append({k:p[k]for k in ['ref','pin','net','pos']}|{'source_copper_area':g.area,'CAM_missing_copper_area':small.difference(C['F_Cu']).area,'source_mask_overlap':g.intersection(R['F_Mask']).area,'CAM_mask_overlap':g.intersection(C['F_Mask']).area,'CAM_mask_delta_near_pad':R['F_Mask'].symmetric_difference(C['F_Mask']).intersection(g.buffer(.15)).area})
(OUT/'pad-coverage.json').write_text(json.dumps(padrows,indent=2))
# Localregionsdebug geometrydelta plus sensitivefunctionalnetswide trackwidthstatistics
sens={}
for k in CU:
 for o in RO[k]:
  n=o.attrs.get('.N',('',))[0]
  if any(s in n for s in ['USB','SD_','J12-CLK']) and 'width'in o.extra:
   sens.setdefault(n,{}).setdefault(k,[]).append(o.extra['width'])
(OUT/'sensitive-tracks.json').write_text(json.dumps({n:{k:sorted(set(v))for k,v in d.items()}for n,d in sens.items()},indent=2))
print('DONE',flush=True)
