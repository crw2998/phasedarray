# Reuse top-level audit to keep a single reader/frame implementation.
src=open('review/controller-final-2026-10-16/cam/audit.py').read();src=src[:src.index('# Connectivity4layers')];src=src.replace(",'F_Silkscreen':('gto','to')",'');exec(compile(src,'audit-load.py','exec'));pads=[]
for k in CU if 'CU' in globals() else ['F_Cu','In1_Cu','In2_Cu','B_Cu']:
 for o in RO[k]:
  if o.kind=='flash' and '.P' in o.attrs and '.N' in o.attrs:pads.append({'key':k,'ref':o.attrs['.P'][0],'pin':o.attrs['.P'][1],'net':o.attrs['.N'][0],'pos':o.pos,'geom':o.geom})
reldrl=cg.read_excellon(str(REL/'mic-controller-PTH.drl'));camdrl=cg.read_odb(str(JOB),'edit','drl')
for o in camdrl:
 o.geom=affinity.translate(o.geom,0,-94)
 if o.pos:o.pos=(o.pos[0],o.pos[1]-94)
ctools=cg.read_odb_tools(str(JOB),'edit','drl')
from shapely.geometry import LineString
from PIL import Image,ImageDraw

def lines(g):
 if g.geom_type=='LineString':return [g]
 if hasattr(g,'geoms'):return [p for x in g.geoms for p in lines(x)]
 return []
def localwidth(image,pts):
 a,b=pts;dx=b[0]-a[0];dy=b[1]-a[1];l=math.hypot(dx,dy)
 if l<.5:return None
 x=(a[0]+b[0])/2;y=(a[1]+b[1])/2
 nx=-dy/l;ny=dx/l
 ray=LineString([(x-nx*.35,y-ny*.35),(x+nx*.35,y+ny*.35)])
 parts=[q for q in lines(image.intersection(ray))if q.distance(Point(x,y))<1e-4]
 return sum(q.length for q in parts)
widths=[]
for k in ['F_Cu','B_Cu']:
 for o in RO[k]:
  n=o.attrs.get('.N',('',))[0]
  if not any(s in n for s in ['USB','SD_','J12-CLK'])or 'pts'not in o.extra:continue
  w=localwidth(C[k],o.extra['pts'])
  if w is not None:
   a,b=o.extra['pts'];ref='In1_Cu'if k=='F_Cu'else'In2_Cu'
   line=LineString([a,b]);strip=line.buffer(.05,cap_style=2)
   widths.append({'net':n,'layer':k,'from':list(a),'to':list(b),'source_nominal_width':o.extra.get('width'),'CAM_midpoint_width':w,'reference_layer':ref,'centerline_outside_reference_mm':line.difference(C[ref]).length,'100um_reference_strip_missing_area_mm2':strip.difference(C[ref]).area})
(OUT/'impedance-track-measurements.json').write_text(json.dumps(widths,indent=2))
# Exact source-to-supplier uploaded archive comparison.
with zipfile.ZipFile(OUT/'extracted/YG/6756809a_y4.zip')as z:
 match=[]
 for i in z.infolist():
  name=Path(i.filename).name
  candidates=list(REL.glob(name))
  if candidates:
   a=candidates[0].read_bytes();b=z.read(i)
   match.append({'name':name,'equal':a==b,'source_sha256':hashlib.sha256(a).hexdigest(),'supplier_sha256':hashlib.sha256(b).hexdigest()})
(OUT/'supplier-input-comparison.json').write_text(json.dumps(match,indent=2))
# Profile; use surface parser on profile despite feature file convention.
def profile(step):
 p=JOB/'steps'/step/'profile';fake=OUT/'profile-job/steps'/step/'layers/profile';fake.mkdir(parents=True,exist_ok=True);(fake/'features').write_text('UNITS=INCH\n'+p.read_text());return cg.paint(cg.read_odb(str(OUT/'profile-job'),step,'profile'))
editprof=affinity.translate(profile('edit'),0,-94);setprof=affinity.translate(profile('set'),-5,-94)
(OUT/'profiles.json').write_text(json.dumps({'unit_bounds':editprof.bounds,'unit_area':editprof.area,'panel_bounds':setprof.bounds,'panel_area':setprof.area,'unit_within_panel':setprof.covers(editprof)},indent=2))
# drill-summary mismatch classify slotsseparately
hrows=json.loads((OUT/'holes.json').read_text());bad=[r for r in hrows if r['source_kind']=='drill' and r['source_diameter']!=.5 and(r['center_shift']>.002 or abs(r['source_diameter']-r['tool']['FINISH_SIZE_MM'])>.002 or (r['tool']['TYPE']=='NON_PLATED')==r['source_plated'])]
(OUT/'drill-mismatches.json').write_text(json.dumps(bad,indent=2))
print('drill mismatches',bad,flush=True)
# U5EP / BMP388 localgeometry
special={}
for ref in ['U5','U24','J1']:
 ps=[p for p in pads if p['ref']==ref and p['key']=='F_Cu']
 special[ref]=[]
 for p in ps:
  if ref=='U5'and p['pin']!='41':continue
  g=p['geom'];x,y=p['pos']
  opens=[]
  for variant,gg in [('source',R['F_Mask']),('CAM',C['F_Mask'])]:
   comps=[gg]if gg.geom_type=='Polygon'else list(gg.geoms)
   hits=[c for c in comps if c.covers(Point(x,y))]
   opens.append({'variant':variant,'opening_bounds':[h.bounds for h in hits],'opening_area':[h.area for h in hits]})
  special[ref].append({'pin':p['pin'],'pos':p['pos'],'copper_bounds':g.bounds,'mask_openings':opens,'bottom_mask_open':C['B_Mask'].covers(Point(x,y))})
(OUT/'special-pads.json').write_text(json.dumps(special,indent=2))
# Renderareas0.02mmresolutionforground reference/USB andESP,read-only geometry.
def drawgeom(draw,g,fill,coords):
 parts=[g]if g.geom_type=='Polygon'else list(g.geoms)
 for p in parts:
  if p.geom_type!='Polygon' or p.is_empty:continue
  draw.polygon([coords(x,y)for x,y in p.exterior.coords],fill=fill)
  for ring in p.interiors:draw.polygon([coords(x,y)for x,y in ring.coords],fill=(245,245,245))
for label,bounds in [('usb',(8,-24,46,-2)),('esp',(39,-14,48,-6)),('sensor',(53,-62,59,-56))]:
 x0,y0,x1,y1=bounds;sc=40;region=box(*bounds)
 ims=[]
 for variant,layers in [('source',R),('CAM',C)]:
  im=Image.new('RGB',(int((x1-x0)*sc),int((y1-y0)*sc)),(245,245,245));dr=ImageDraw.Draw(im)
  xy=lambda x,y:((x-x0)*sc,(y1-y)*sc)
  drawgeom(dr,layers['F_Cu'].intersection(region),(190,125,80),xy)
  if label=='usb':
   missing=region.difference(layers['In1_Cu']);drawgeom(dr,missing,(180,200,255),xy)
   for o in RO['F_Cu']:
    n=o.attrs.get('.N',('',))[0]
    if 'USB'in n:drawgeom(dr,layers['F_Cu'].intersection(o.geom.buffer(.02)).intersection(region),(210,35,35),xy)
  else:
   drawgeom(dr,layers['F_Mask'].intersection(region),(60,140,90),xy)
   for o in camdrl if variant=='CAM'else reldrl:
    drawgeom(dr,o.geom.intersection(region),(20,20,20),xy)
  dr.text((8,8),variant,fill=(0,0,0));ims.append(im)
 out=Image.new('RGB',(ims[0].width*2,ims[0].height));out.paste(ims[0],(0,0));out.paste(ims[1],(ims[0].width,0));out.save(OUT/f'{label}-comparison.png')
print('DETAIL DONE',flush=True)
