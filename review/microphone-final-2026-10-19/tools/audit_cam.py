"""Independent D2 release / final Gerber / ODB comparison, no source changes."""
from pathlib import Path
import sys,json,math,zipfile,hashlib,re
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'review/microphone-production-2026-10-09/tools'))
import camgeo as cg
from shapely import affinity
from shapely.geometry import Point,box
from shapely.strtree import STRtree
from shapely.ops import unary_union
B=Path(__file__).resolve().parent.parent;OUT=B/'cam';REL=ROOT/'jlcpcb/module-D2/fabrication';OK=OUT/'extracted/ok';JOB=OUT/'odb/6756809a_y5';UNIT=box(0,0,30,34)
# Read exact step-repeat translation from this supplier job, not a historical panel.
s=(JOB/'steps/set/stephdr').read_text();dx=float(re.search(r'^\s*X=([\d.-]+)',s,re.M)[1])*25.4;dy=float(re.search(r'^\s*Y=([\d.-]+)',s,re.M)[1])*25.4
print('panel offset',dx,dy,flush=True)
def xf(objs,x,y):
 for o in objs:
  if o.geom is not None:o.geom=affinity.translate(o.geom,x,y)
  if o.pos is not None:o.pos=(o.pos[0]+x,o.pos[1]+y)
 return objs
RO={};CO={};OO={};R={};C={};O={};layer={}
for k,ext,name in [('F_Cu','gtl','tl'),('B_Cu','gbl','bl'),('F_Mask','gts','ts'),('B_Mask','gbs','bs'),('F_Paste','gtp','gtp'),('B_Paste','gbp','gbp')]:
 rr,_=cg.read_gerber(str(REL/f'mic-module-{k}.{ext}'));rr=xf(rr,0,34)
 oo=cg.read_odb(str(JOB),'edit',name)
 cc=xf(cg.read_gerber(str(OK/name))[0],-dx,-dy) if (OK/name).exists() else None
 RO[k]=rr;OO[k]=oo;CO[k]=cc
 R[k]=cg.paint(rr).intersection(UNIT);O[k]=cg.paint(oo).intersection(UNIT)
 if cc is not None:C[k]=cg.paint(cc).intersection(UNIT)
 layer[k]={'source_area_mm2':R[k].area,'ODB_area_mm2':O[k].area,'source_ODB_added_mm2':O[k].difference(R[k]).area,'source_ODB_removed_mm2':R[k].difference(O[k]).area}
 if cc is not None:layer[k].update({'CAM_area_mm2':C[k].area,'source_CAM_added_mm2':C[k].difference(R[k]).area,'source_CAM_removed_mm2':R[k].difference(C[k]).area,'CAM_ODB_difference_mm2':C[k].symmetric_difference(O[k]).area})
 print(k,layer[k],flush=True)
(OUT/'layer-comparison.json').write_text(json.dumps(layer,indent=2)+'\n')
pads=[{'layer':k,'ref':o.attrs['.P'][0],'pin':o.attrs['.P'][1],'net':o.attrs['.N'][0],'pos':o.pos,'geom':o.geom}for k in ['F_Cu','B_Cu']for o in RO[k]if o.kind=='flash'and'.P'in o.attrs and'.N'in o.attrs]
reldrl=xf(cg.read_excellon(str(REL/'mic-module-PTH.drl')),0,34);npth=xf(cg.read_excellon(str(REL/'mic-module-NPTH.drl')),0,34)
camdrl=cg.read_odb(str(JOB),'edit','drl');plated=[o for o in camdrl if o.attrs.get('.drill')in('0','2')]
class UF:
 def __init__(s):s.p={}
 def find(s,a):
  s.p.setdefault(a,a)
  while s.p[a]!=a:s.p[a]=s.p[s.p[a]];a=s.p[a]
  return a
 def union(s,a,b):s.p[s.find(a)]=s.find(b)
def audit(g,holes):
 isl={k:[g[k]]if g[k].geom_type=='Polygon'else list(g[k].geoms) for k in ['F_Cu','B_Cu']};tree={k:STRtree(v)for k,v in isl.items()};uf=UF()
 def hits(k,a):return [int(i)for i in tree[k].query(a,predicate='intersects')]
 for h in holes:
  m=[(k,i)for k in isl for i in hits(k,h.geom.buffer(.025))]
  for p in m[1:]:uf.union(m[0],p)
 groups={};nets={};lost=[];mult=[];mapping={}
 for p in pads:
  probe=p['geom'].buffer(-.03)
  if probe.is_empty:probe=p['geom']
  h=hits(p['layer'],probe);label=p['ref']+'.'+p['pin']+'@'+p['layer']
  if not h:lost.append(label);continue
  if len(h)>1:mult.append(label)
  n=p['net']
  if not n:continue
  for i in h:
   root=uf.find((p['layer'],i));groups.setdefault(root,{}).setdefault(n,set()).add(label);nets.setdefault(n,set()).add(root)
   mapping.setdefault(n,[]).append(isl[p['layer']][i])
 res={'islands':{k:len(v)for k,v in isl.items()},'pad_layer_observations':len(pads),'net_count':len(nets),'lost_pads':lost,'pads_across_islands':mult,'open_nets':{n:len(v)for n,v in nets.items()if len(v)>1},'shorts':[{'nets':list(v),'pins':{k:sorted(z)for k,z in v.items()}}for v in groups.values()if len(v)>1]}
 return res,mapping
conn={};maps={}
for n,g,h in [('release',R,reldrl),('CAM',C,plated),('ODB',O,plated)]:
 conn[n],maps[n]=audit(g,h);print(n,conn[n],flush=True)
(OUT/'connectivity.json').write_text(json.dumps(conn,indent=2)+'\n')
# Each microphone land has an independent mask opening; do not infer preservation from copper DRC.
mk=[]
for p in pads:
 if p['ref']!='MK1' or p['layer']!='F_Cu':continue
 crop=p['geom'].buffer(.15)
 row={'pin':p['pin'],'net':p['net'],'source_pad_bounds':p['geom'].bounds,'source_pad_area_mm2':p['geom'].area}
 for n,g in [('release',R),('CAM',C),('ODB',O)]:
  mask=g['F_Mask'].intersection(crop)
  row[n]={'mask_bounds':mask.bounds,'mask_opening_area_in_crop_mm2':mask.area,'pad_exposed_area_mm2':g['F_Mask'].intersection(p['geom']).area,'pad_copper_covered_area_mm2':g['F_Cu'].intersection(p['geom']).area}
 mk.append(row)
(OUT/'microphone-pad-mask.json').write_text(json.dumps(mk,indent=2)+'\n')
port=(14.68,11.0);portres={}
for n,g in [('release',R),('CAM',C),('ODB',O)]:
 mask=g['B_Mask'];parts=[mask]if mask.geom_type=='Polygon'else list(mask.geoms);near=[p for p in parts if p.covers(Point(*port))];opening=near[0]if near else None
 portres[n]={'port_mask_bounds':opening.bounds if opening is not None else None,'port_mask_area_mm2':opening.area if opening is not None else None}
 if opening is not None:
  others=[p for p in parts if p is not opening]
  portres[n]['nearest_other_mask_opening_mm']=min(opening.distance(p)for p in others)if others else None
  # The membrane is below this hole; both copper layers must stay clear at least to the drawn source NPTH.
  portres[n]['source_acoustic_hole_copper_intersection_mm2']={k:g[k].intersection(Point(*port).buffer(.4)).area for k in ['F_Cu','B_Cu']}
(OUT/'acoustic-port.json').write_text(json.dumps(portres,indent=2)+'\n');print('port',portres,flush=True)
# Direct tool-number mapping is necessary; equal drill diameters may have distinct finishes.
tools=cg.read_odb_tools(str(JOB),'edit','drl');(OUT/'drill-tools.json').write_text(json.dumps(tools,indent=2)+'\n')
rows=[]
for h in reldrl+npth:
 if h.kind=='slot':
  # This routed locating slot is in KO, not the circular-drill layer.
  roi=h.geom.buffer(.3)
  curves=[c for c in cg.read_odb(str(JOB),'edit','ko') if '.vcut'not in c.attrs and roi.covers(c.geom)]
  if not curves:raise RuntimeError('Missing routed slot outline')
  geom=unary_union([c.geom for c in curves]);sourcepos=(h.geom.centroid.x,h.geom.centroid.y);pos=(geom.centroid.x,geom.centroid.y)
  rows.append({'source_pos_mm':sourcepos,'source_diameter_mm':h.extra['d'],'source_plated':False,'source_kind':'slot','CAM_representation':'KO routed slot outline','CAM_pos_mm':pos,'center_shift_mm':math.dist(sourcepos,pos),'source_bounds':h.geom.bounds,'CAM_stroked_outline_bounds':geom.bounds});continue
 c=min(camdrl,key=lambda c:math.dist(h.pos,c.pos or(c.geom.centroid.x,c.geom.centroid.y)))
 pos=c.pos or(c.geom.centroid.x,c.geom.centroid.y)
 rows.append({'source_pos_mm':h.pos,'source_diameter_mm':h.extra['d'],'source_plated':h.attrs['plated'],'source_kind':h.kind,'CAM_pos_mm':pos,'center_shift_mm':math.dist(h.pos,pos),'CAM_bounds':c.geom.bounds,'CAM_attrs':c.attrs,'CAM_extra':c.extra})
(OUT/'hole-comparison.json').write_text(json.dumps(rows,indent=2)+'\n')
inputs=[]
for p in (OUT/'extracted/YG').glob('*.zip'):
 with zipfile.ZipFile(p)as z:
  for n in z.namelist():
   match=REL/Path(n).name.replace('mic-module-D2-','mic-module-')
   if match.is_file():inputs.append({'archive':p.name,'file':n,'equal':z.read(n)==match.read_bytes(),'equivalent_after_D2_filename_normalization':z.read(n).replace(b'mic-module-D2-',b'mic-module-')==match.read_bytes(),'sha256':hashlib.sha256(z.read(n)).hexdigest()})
(OUT/'supplier-input-comparison.json').write_text(json.dumps(inputs,indent=2)+'\n')
res={'panel_unit_translation_mm':[dx,dy],'source_files_matched_per_archive':len(inputs)//2,'source_file_mismatches':[x for x in inputs if not x['equivalent_after_D2_filename_normalization']],'source_hole_count':len(rows),'max_hole_center_shift_mm':max(x['center_shift_mm']for x in rows),'microphone_mask':mk,'acoustic_port':portres,'connectivity':conn}
(OUT/'audit-summary.json').write_text(json.dumps(res,indent=2)+'\n')
print('Completed',flush=True)
