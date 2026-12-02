"""Find short polygonal free-cable paths around the v9 one-piece frame and towers; actual bends need fit testing.
Writes inputs/connector-endpoints.json (real-board cable ends, station -> port plan) and inputs/underboard-cables.json.
Uses reviewed 20mm connector departures, 3.4mm free-line clearance, and <=145mm
screened length including 20mm slack. Rebuild and verify after regenerating routes.
"""
import json,math,heapq
import numpy as np
from pathlib import Path
import FreeCAD as App,Part
import build_fixture as b
R=b.ROOT
# Cable ends from the real boards and the station -> port plan (frame_layout.connector_endpoints);
# written out so the builder and verifier can check the routes were made from the current ends.
source={'cables':b.ENDPOINTS['cables'],'source':'frame_layout.connector_endpoints(): real E7 port mouths (hardware_constraints.json), real D2 jack mouth (KiCad rj45_mouth_local_xy mirrored into the seat frame), station_controller_ports in parameters.json'}
(R/'inputs/connector-endpoints.json').write_text(json.dumps(source,indent=2)+'\n')
import frame_layout as FL
objects={}
for i in range(8):objects['Tower_'+str(i+1)]=b.cradle(i)
x,y,z=b.G['controller_bottom_face_xyz_mm'];objects['Controller_carrier']=b.copy_placed(b.carrier(),App.Placement(b.V(x,y,b.P['controller_carrier_top_z_mm']),App.Rotation(b.V(1,0,0),180)))
objects.update(b.electronics())
a=b.H['controller']['antenna_expanded_box_relative_bottom'];objects['antenna']=b.box(x+a['x'][0],y+a['y'][0],z+a['z'][0],a['x'][1]-a['x'][0],a['y'][1]-a['y'][0],a['z'][1]-a['z'][0])
# v9 one-piece frame: route against each member with the frame keep-outs cut
# away, exactly as the builder cuts them (members are unioned in the part).
keep=b.fuse(b.frame_keepouts())
for k,piece in enumerate(b.frame_pieces()):
 objects['member_'+str(k)]=piece.cut(keep) if piece.BoundBox.intersect(keep.BoundBox) else piece
for k,(rx,ry) in enumerate(b.STAND):
 objects['boss_'+str(k)]=b.cylinder(rx,ry,b.Z,b.P['rod_boss_radius_mm'],b.D)
 objects['rod_'+str(k)]=b.cylinder(rx,ry,b.P['ground_z_mm']+5,1.5,b.P['m3_rod_length_mm'])
 for zz in (b.Z+b.D,b.Z-3,b.P['controller_carrier_top_z_mm'],b.P['controller_carrier_top_z_mm']-b.P['controller_carrier_thickness_mm']-3):
  objects['rodhw_'+str((k,zz))]=b.cylinder(rx,ry,zz,3.6,3)
objects=list(objects.items())
def distance(a,c):return math.dist(a,c)
def clear(a,c):
 radius=3.4
 lo=[min(a[k],c[k])-radius for k in range(3)];hi=[max(a[k],c[k])+radius for k in range(3)]
 line=None
 for n,s in objects:
  bb=s.BoundBox
  if bb.XMax<lo[0] or bb.XMin>hi[0] or bb.YMax<lo[1] or bb.YMin>hi[1] or bb.ZMax<lo[2] or bb.ZMin>hi[2]:continue
  if line is None:line=Part.makeLine(b.V(*a),b.V(*c))
  if line.distToShape(s)[0]<radius-1e-6:return False
 return True
def roadmap(A,B,budget,seed):
    a=np.array(A);c=np.array(B);d=c-a;length=np.linalg.norm(d);u=d/length
    v=np.cross(u,[0.,0.,1.])
    if np.linalg.norm(v)<.01:v=np.cross(u,[0.,1.,0.])
    v/=np.linalg.norm(v);w=np.cross(u,v);axis=budget/2;minor=math.sqrt(axis*axis-length*length/4)
    rng=np.random.default_rng(seed);directions=rng.normal(size=(1800,3));directions/=np.linalg.norm(directions,axis=1)[:,None]
    sphere=directions*rng.random(1800)[:,None]**(1/3)
    generated=(a+c)/2+sphere[:,0,None]*axis*u+sphere[:,1,None]*minor*v+sphere[:,2,None]*minor*w
    pts=np.vstack([a,c,generated]);costs=np.linalg.norm(pts[:,None,:]-pts[None,:,:],axis=2)
    neighbors=np.argpartition(costs,35,axis=1)[:,:36]
    scores={0:0.};parent={};queue=[(length,0.,0)];cache={};expanded=0
    while queue:
        _,score,j=heapq.heappop(queue)
        if score!=scores.get(j):continue
        if j==1:
            path=[1]
            while path[-1]!=0:path.append(parent[path[-1]])
            path=path[::-1];answer=[pts[k].tolist() for k in path]
            # Remove unnecessary waypoints while preserving verified clearance.
            out=[answer[0]];k=0
            while k<len(answer)-1:
                t=len(answer)-1
                while t>k+1 and not clear(answer[k],answer[t]):t-=1
                out.append(answer[t]);k=t
            return out,expanded
        expanded+=1
        targets=set(map(int,neighbors[j]));targets.add(1)
        for k in sorted(targets,key=lambda k:costs[j,k]+costs[k,1]):
            if k==j:continue
            new=score+costs[j,k]
            if new+costs[k,1]>budget or new>=scores.get(k,float('inf')):continue
            key=tuple(sorted([j,k]))
            if key not in cache:cache[key]=clear(pts[j].tolist(),pts[k].tolist())
            if not cache[key]:continue
            scores[k]=new;parent[k]=j;heapq.heappush(queue,(new+costs[k,1],new,k))
    return None,expanded

result=[]
for i,route in enumerate(source['cables']):
 A=route['controller_departure_end_xyz_mm'];B=route['module_departure_end_xyz_mm'];p=b.G['positions_mm'][i];side=1 if p[0]>0 else -1
 candidates=[]
 if distance(A,B)+60<=b.P["cable_screen_limit_mm"] and clear(A,B):
  record=dict(route,polyline_xyz_mm=[route["controller_mouth_xyz_mm"],A,B,route["module_mouth_xyz_mm"]],route_screen_mm=60+distance(A,B),nominal_length_margin_mm=90-distance(A,B),free_line_clearance_mm=3.4)
  result.append(record);print("Station",i+1,"direct length",round(record["route_screen_mm"],3),flush=True);continue
 # Broad deterministic one-waypoint screen, then choose minimum screened length.
 for t in (.05,.1,.2,.3,.4,.5,.6,.7,.8,.9,.95):
  v=[A[k]+t*(B[k]-A[k]) for k in range(3)]
  for dx in (-14,-7,0,7,14):
   for dy in (-14,-7,0,7,14):
    for dz in (0,7,14,21,28,35):
     W=[v[0]+dx,v[1]+dy,v[2]+dz];cost=60+distance(A,W)+distance(W,B)
     if cost<=b.P['cable_screen_limit_mm']:candidates.append((cost,W))
 # Favor early rise before the saddle, or rise just outside the saddle.
 for xx in range(45,111,3):
  for yy in (p[1]-7,p[1]-3,p[1],p[1]+3,p[1]+7):
   for zz in (p[2]-15,p[2]-13.5,p[2]-11,p[2]-9,p[2]-7):
    W=[side*xx,yy,zz];cost=60+distance(A,W)+distance(W,B)
    if cost<=b.P['cable_screen_limit_mm']:candidates.append((cost,W))
 best=None
 for tries,(cost,W) in enumerate(sorted(candidates,key=lambda t:t[0])):
  if clear(A,W) and clear(W,B):best=(cost,W);break
 if best is None:
  print('Station',i+1,'needs multi-waypoint routing; searching roadmap',flush=True)
  free,expanded=roadmap(A,B,b.P['cable_screen_limit_mm']-60.,20261008+i)
  if free is None:raise RuntimeError('No roadmap route <=145mm for station '+str(i+1))
  cost=60+sum(distance(free[k],free[k+1]) for k in range(len(free)-1));waypoints=free[1:-1]
  print('Roadmap expanded',expanded,'nodes',flush=True)
 else:
  cost,W=best;waypoints=[W]
 record={k:v for k,v in route.items() if k not in ('route_screen_mm','nominal_length_margin_mm','polyline_xyz_mm')}
 record.update(route_screen_mm=cost,nominal_length_margin_mm=150-cost,polyline_xyz_mm=[route['controller_mouth_xyz_mm'],A,*waypoints,B,route['module_mouth_xyz_mm']],free_line_clearance_mm=3.4)
 result.append(record);print('Station',i+1,'length',round(cost,3),'waypoints',waypoints,'candidates tested',tries+1,flush=True)
report={'feasible':True,'route_max_mm':max(r['route_screen_mm'] for r in result),'minimum_nominal_margin_mm':min(r['nominal_length_margin_mm'] for r in result),'cables':result,'cable_model':'20mm controller departure + collision-screened free polygon +20mm module departure +20mm slack. Free path centerline clearance3.4mm; strict capsule verification uses3mm. Actual bend/boot qualification remains.'}
(R/'inputs/underboard-cables.json').write_text(json.dumps(report,indent=2)+'\n')
print('Generated underboard-cables.json; rebuild and independently verify',flush=True)
