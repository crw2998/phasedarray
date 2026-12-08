#!/usr/bin/env python3
"""Read native filled copper: full USB path estimates, uninterrupted reference, tenting."""
from pathlib import Path
import sys,json,math,heapq,hashlib,os
import pcbnew
root=Path(__file__).resolve().parents[1]
p=Path(os.environ.get('A4_NATIVE_BOARD',str(root/'review/native9/cal-source-a4.kicad_pcb')))
b=pcbnew.LoadBoard(str(p));assert b
fps={f.GetReference():f for f in b.GetFootprints()};nm=pcbnew.ToMM;iu=pcbnew.FromMM
tracks=list(b.GetTracks());graph={};points={};vias={};padkeys={}
def node(k,xy=None):
 graph.setdefault(k,[])
 if xy is not None:points[k]=xy
 return k
def edge(a,z,w,kind='copper'):
 graph[a].append((z,w,kind));graph[z].append((a,w,kind))
def pos(v):return(nm(v.x),nm(v.y))
def addpoint(net,layer,xy):return node((net,layer,round(xy[0],6),round(xy[1],6)),xy)
usb=lambda n: '/USB_'in n and '500'not in n
# Track endpoint graphs, retaining copper length including the centre of solder lands.
segs=[]
for t in tracks:
 n=t.GetNetname()
 if not usb(n):continue
 if isinstance(t,pcbnew.PCB_VIA):
  xy=pos(t.GetPosition());ks=[addpoint(n,l,xy)for l in [pcbnew.F_Cu,pcbnew.In1_Cu,pcbnew.In2_Cu,pcbnew.B_Cu]];vias[(n,xy)]=t
  for a,z in zip(ks,ks[1:]):edge(a,z,0,'via')
 else:
  assert not isinstance(t,pcbnew.PCB_ARC),'Arc length graph needs explicit arc endpoint handling'
  l=t.GetLayer();a,z=pos(t.GetStart()),pos(t.GetEnd());ka,kz=addpoint(n,l,a),addpoint(n,l,z);edge(ka,kz,nm(t.GetLength()));segs.append((n,l,a,z))
# Join coincident endpoints, pads and vias on every flashed layer.  The graph uses pad
# centres; distances inside copper lands are included in the estimate.
for f in fps.values():
 for pad in f.Pads():
  n=pad.GetNetname()
  if not usb(n):continue
  k=node(('pad',f.GetReference(),pad.GetNumber()),pos(pad.GetPosition()));padkeys[(f.GetReference(),pad.GetNumber())]=k
  for q,xy in list(points.items()):
   if len(q)==4 and q[0]==n and pad.IsOnLayer(q[1])and pad.HitTest(pcbnew.VECTOR2I(iu(xy[0]),iu(xy[1]))):edge(k,q,math.dist(pos(pad.GetPosition()),xy),'pad')
# Endpoints within the same via land can be off-centre by a few micrometres.
for(n,xy),v in vias.items():
 for q,pt in list(points.items()):
  if len(q)==4 and q[0]==n and math.dist(pt,xy)<=nm(v.GetWidth(pcbnew.F_Cu))/2+1e-6:
   edge(q,addpoint(n,q[1],xy),math.dist(pt,xy),'via_land')
for ref in ['R37','R38']:edge(padkeys[(ref,'1')],padkeys[(ref,'2')],0,'series_resistor')
def shortest(start,goal):
 todo=[(0,0,start)];dist={start:0};prev={};serial=0
 while todo:
  d,_,k=heapq.heappop(todo)
  if d!=dist[k]:continue
  if k==goal:break
  for q,w,kind in graph[k]:
   nd=d+w
   if nd<dist.get(q,1e99)-1e-9:serial+=1;dist[q]=nd;prev[q]=(k,kind);heapq.heappush(todo,(nd,serial,q))
 assert goal in dist,(start,goal,'no path')
 path=[];k=goal
 while k!=start:
  a,kind=prev[k];path.append((a,k,kind));k=a
 path.reverse();vertical={tuple(points[z])for a,z,kind in path if kind=='via'}
 return dict(planar_centreline_mm=round(dist[goal],6),through_via_sites=len(vertical),via_xy=[list(z)for z in sorted(vertical)],resistor_body_length_included=False)
paths={}
for name,upins,jpins in [('DP',['27'],['A6','B6']),('DN',['26'],['A7','B7'])]:
 paths[name]={pin:shortest(padkeys[('U1',upins[0])],padkeys[('J1',pin)])for pin in jpins}
skew=max(abs(paths['DP'][a]['planar_centreline_mm']-paths['DN'][z]['planar_centreline_mm'])for a,z in [('A6','A7'),('B6','B7')])
# Sample the exact authored coupled section (the launch vertices are excluded).
authored=json.loads((root/'review/usb-main-paths.json').read_text());gnd=[z.GetFilledPolysList(pcbnew.In1_Cu)for z in b.Zones()if z.GetNetname()=='GND'and z.IsOnLayer(pcbnew.In1_Cu)]
assert gnd
samples=0;bad=[];wide_bad=[]
def grounded(x,y):return any(z.Contains(pcbnew.VECTOR2I(iu(x),iu(y)))for z in gnd)
for n,pts in authored['paths'].items():
 main=pts[2:7]
 for a,z in zip(main,main[1:]):
  length=math.dist(a,z);normal=(-(z[1]-a[1])/length,(z[0]-a[0])/length)
  for i in range(math.ceil(length/.05)+1):
   t=i/math.ceil(length/.05);x=a[0]+t*(z[0]-a[0]);y=a[1]+t*(z[1]-a[1])
   for off in [-.135,-.0675,0,.0675,.135]:
    xx,yy=x+off*normal[0],y+off*normal[1];samples+=1
    if not grounded(xx,yy):bad.append([n,round(xx,6),round(yy,6)])
   for off in [-.7662,-.5,-.25,.25,.5,.7662]:
    if not grounded(x+off*normal[0],y+off*normal[1]):wide_bad.append([n,round(x+off*normal[0],6),round(y+off*normal[1],6)])
allvias=[v for v in tracks if isinstance(v,pcbnew.PCB_VIA)];untented=[pos(v.GetPosition())for v in allvias if not(v.IsTented(pcbnew.F_Cu)and v.IsTented(pcbnew.B_Cu))]
r=dict(passed=not bad and not untented,native_board_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),usb_connector_to_mcu_paths=paths,max_same_side_planar_skew_mm=round(skew,6),path_method='Dijkstra on native track endpoints and solder-pad centres. Resistor body excluded. Copper inside pad lands counted. Via barrel lengths excluded; series via sites separately counted. These are geometric planning estimates, not propagation-delay measurements.',reference=dict(layer='In1.Cu',actual_filled_ground_samples=samples,step_mm=.05,trace_width_sampled_mm=.27,missing_under_trace_samples=len(bad),failures=bad[:20],extra_normal_band_mm=.7662,extra_band_missing_samples=len(wide_bad),extra_band_missing_locations=wide_bad[:20],scope='Coupled F.Cu main section only; connector/resistor/ESD launches are explicitly nonuniform. Wider band is diagnostic, while ground directly beneath both traces is mandatory.'),via_tenting=dict(total=len(allvias),front_and_back_tented=len(allvias)-len(untented),untented=untented))
print(json.dumps(r,indent=2));assert r['passed'],'Missing actual reference copper or untented via'
