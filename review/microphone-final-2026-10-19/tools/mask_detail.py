from pathlib import Path
import sys,json,math
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'review/microphone-production-2026-10-09/tools'))
import camgeo as cg
from shapely import affinity
from shapely.geometry import Point,box
from PIL import Image,ImageDraw
B=Path(__file__).resolve().parent.parent;REL=ROOT/'jlcpcb/module-D2/fabrication';OK=B/'cam/extracted/ok';JOB=B/'cam/odb/6756809a_y5';PORT=Point(14.68,11)
res={};gs={}
for tag,typ in [('release','rel'),('CAM','cam'),('ODB','odb')]:
 layers={}
 for k,ext,n in [('F_Mask','gts','ts'),('F_Cu','gtl','tl')]:
  if typ=='rel':o=cg.read_gerber(str(REL/f'mic-module-{k}.{ext}'))[0];g=affinity.translate(cg.paint(o),0,34)
  elif typ=='cam':o=cg.read_gerber(str(OK/n))[0];g=affinity.translate(cg.paint(o),-21.99999918,-17.99999956)
  else:g=cg.paint(cg.read_odb(str(JOB),'edit',n))
  layers[k]=g
 m=layers['F_Mask'];parts=[m]if m.geom_type=='Polygon'else list(m.geoms);opening=next(p for p in parts if p.covers(PORT))
 ring=min((p for p in parts if not p.covers(PORT)and p.intersects(PORT.buffer(1.1))),key=lambda p:p.distance(PORT))
 pads=[]
 for x,y in [(12.5,11.85),(13.2,11.85),(12.5,10.15),(13.2,10.15)]:
  p=next(p for p in parts if p.covers(Point(x,y)));pads.append({'bounds':p.bounds,'width':p.bounds[2]-p.bounds[0],'height':p.bounds[3]-p.bounds[1]})
 res[tag]={'central_F_mask_opening_diameter_mm':opening.bounds[2]-opening.bounds[0],'minimum_mask_web_to_ground_ring_mm':opening.distance(ring),'signal_mask_openings':pads,'ground_ring_mask_bounds':ring.bounds};gs[tag]=layers
(B/'cam/critical-mask-differences.json').write_text(json.dumps(res,indent=2)+'\n');print(json.dumps(res,indent=2))
im=Image.new('RGB',(1240,560),'white');d=ImageDraw.Draw(im);bounds=(11.8,9.4,16,12.6);scale=125
for i,tag in enumerate(['release','CAM']):
 xoff=20+620*i;yoff=55
 def xy(q):return (xoff+(q[0]-bounds[0])*scale,yoff+(bounds[3]-q[1])*scale)
 d.rectangle((xoff,yoff,xoff+525,yoff+400),fill='#28643d')
 g=gs[tag]['F_Mask'].intersection(box(*bounds));polys=[g]if g.geom_type=='Polygon'else list(g.geoms)
 for p in polys:
  if p.geom_type!='Polygon':continue
  d.polygon([xy(q)for q in p.exterior.coords],fill='#c9ecff')
  for r in p.interiors:d.polygon([xy(q)for q in r.coords],fill='#28643d')
 g=gs[tag]['F_Cu'].intersection(box(*bounds));polys=[g]if g.geom_type=='Polygon'else list(g.geoms)
 for p in polys:
  if p.geom_type!='Polygon':continue
  d.line([xy(q)for q in p.exterior.coords],fill='#e8b64d',width=1)
  for r in p.interiors:d.line([xy(q)for q in r.coords],fill='#e8b64d',width=1)
 r=res[tag];d.text((xoff,15),tag+(' - submitted D2'if tag=='release'else' - JLC final'),fill='black');d.text((xoff,470),f"Signal mask: {r['signal_mask_openings'][0]['width']:.3f} x {r['signal_mask_openings'][0]['height']:.3f} mm",fill='black');d.text((xoff,490),f"Port mask diameter: {r['central_F_mask_opening_diameter_mm']:.3f} mm",fill='black');d.text((xoff,510),f"Mask web to ring: {r['minimum_mask_web_to_ground_ring_mm']:.3f} mm",fill='black')
d.text((20,542),'Blue: solder-mask openings; gold outlines: copper. Top view. Geometry from actual Gerbers.',fill='black');im.save(B/'cam/mask-comparison.png')
