"""As built: Cole's printed frame (da116f5) carrying the REAL (unmirrored) boards.

usage: ./run-freecad.sh check_as_built.py
Reads the da116f5 frame from git (mechanical/.../output/array-frame-one-piece.step at
as_built_frame_commit), places the real D2 boards on its towers (seat-frame origin 14.68, 23, as
printed) and reports, per station: the acoustic-port offset from the assessed position, what on the
real board meets the printed frame (jack, MEMS, components), the three seat contacts against the
real component face (KiCad pads and courtyards), the real jack's cable departure against the frame,
and where the printed probe bores sit relative to the real test pads. Writes
output/as-built-check.json. Nothing here changes the build.
"""
import json,math,re,subprocess,tempfile
from pathlib import Path
import FreeCAD as App
import Part
import build_fixture as B
import frame_layout as FL
from fixture_config import ROOT,OUT,P,G,SOURCE
V=App.Vector
commit=P['as_built_frame_commit'];rel='mechanical/optimized-fixtures-v9/variants/long-05/output/'
repo=SOURCE.parents[1]
def git_show(path):
    return subprocess.run(['git','-C',str(repo),'show',commit+':'+rel+path],check=True,capture_output=True).stdout
tmp=Path(tempfile.mkdtemp());(tmp/'frame.step').write_bytes(git_show('array-frame-one-piece.step'))
off=json.loads(git_show('validation.json'))['parts']['array-frame-one-piece']['print_offset_mm']
frame=Part.read(str(tmp/'frame.step'));frame.translate(V(-off[0],-off[1],-off[2]))
old_cables=json.loads(subprocess.run(['git','-C',str(repo),'show',commit+':mechanical/optimized-fixtures-v9/variants/long-05/inputs/underboard-cables.json'],check=True,capture_output=True).stdout)
AB=FL.AS_BUILT_ORIGIN;R={'frame_commit':commit,'frame_step_sha256':__import__('hashlib').sha256((tmp/'frame.step').read_bytes()).hexdigest(),'stations':[]}
em=B.electronics(AB)

# Real D2 component face from the KiCad file: every F.Cu pad and F.CrtYd outline, mirrored into the seat frame.
pcb=(repo/P['source_board_paths']['module']).read_text()
def block(s,i):
    d=0;j=i
    while True:
        c=s[j]
        if c=='(':d+=1
        elif c==')':
            d-=1
            if d==0:return s[i:j+1]
        j+=1
items=[]
for m in re.finditer(r'\(footprint "',pcb):
    b=block(pcb,m.start());ref=re.search(r'\(property "Reference" "([^"]+)"',b).group(1)
    at=[float(v) for v in re.search(r'\n\t\t\(at ([-\d. ]+)\)',b).group(1).split()];fx,fy=at[0],at[1];a=math.radians(at[2] if len(at)>2 else 0)
    def g(px,py):return fx+px*math.cos(a)+py*math.sin(a),fy-px*math.sin(a)+py*math.cos(a)
    for pm in re.finditer(r'\(pad "([^"]*)" (\w+) (\w+)',b):
        pb=block(b,pm.start());pa=[float(v) for v in re.search(r'\(at ([-\d. ]+)\)',pb).group(1).split()]
        sz=[float(v) for v in re.search(r'\(size ([-\d. ]+)\)',pb).group(1).split()]
        if pm.group(2)=='np_thru_hole':continue
        x,y=g(pa[0],pa[1]);items.append((ref+' pad '+pm.group(1),x,y,max(sz)/2))
    pts=[]
    for cm in re.finditer(r'\(fp_(line|rect)',b):
        cb=block(b,cm.start())
        if '"F.CrtYd"' not in cb:continue
        for k in ('start','end'):
            v=re.search(r'\('+k+r' ([-\d. ]+)\)',cb)
            if v:pts.append(g(*[float(t) for t in v.group(1).split()]))
    if pts:
        xs=[p[0] for p in pts];ys=[p[1] for p in pts];items.append((ref+' courtyard',(min(xs),max(xs)),(min(ys),max(ys)),None))
def dist_to(item,kx,ky):
    if item[3] is None:
        (x0,x1),(y0,y1)=item[1],item[2];return math.hypot(max(x0-kx,0,kx-x1),max(y0-ky,0,ky-y1))
    return max(0,math.hypot(item[1]-kx,item[2]-ky)-item[3])
seats={'(4,25)':('H2 slot',(26,25),1.9),'(4,30)':('H4',(26,30),2.0),'(26,30)':('H3',(4,30),2.0)}
seat_report={}
for sname,(hole,(kx,ky),r) in seats.items():
    near=sorted(((round(dist_to(it,kx,ky)-r,3),it[0]) for it in items if not it[0].startswith(('H1','H2','H3','H4'))))
    seat_report[sname]={'real_hole':hole,'kicad_xy':[kx,ky],'patch_radius_mm':r,'nearest_item_outside_patch_mm':near[:3],
        'items_inside_patch':[n for d,n in near if d<0]}
R['seat_contacts_vs_real_component_face']=seat_report

for i,q in enumerate(G['positions_mm']):
    st={'station':i+1,'controller_port':FL.station_ports()[i]}
    port=B.module_placement(i,q[2],AB).multVec(V(*FL.REAL_PORT,0));d=port-V(*q)
    st['as_built_port_xyz_mm']=[port.x,port.y,port.z];st['offset_from_assessed_mm']=[d.x,d.y,d.z];st['offset_mm']=d.Length
    clashes={}
    for name in ('Module_RJ45_','MEMS_body_','Microphone_board_','Module_other_components_'):
        s=em[name+str(i+1)]
        if not s.BoundBox.intersect(frame.BoundBox):continue
        c=s.common(frame)
        if c.Volume>1e-4:
            bb=c.BoundBox;loc=[B.module_placement(i,q[2],AB).inverse().multVec(V(x,y,z)) for x,y,z in ((bb.XMin,bb.YMin,bb.ZMin),(bb.XMax,bb.YMax,bb.ZMax))]
            clashes[name.rstrip('_')]={'volume_mm3':round(c.Volume,2),'global_bounds_mm':[[round(bb.XMin,2),round(bb.XMax,2)],[round(bb.YMin,2),round(bb.YMax,2)],[round(bb.ZMin,2),round(bb.ZMax,2)]],
                'depth_below_component_face_mm':[round(min(l.z for l in loc)-1.6,2),round(max(l.z for l in loc)-1.6,2)]}
    st['real_board_parts_meeting_printed_frame']=clashes
    # Seat contact areas on the real component face (the H2 slot takes part of the (4,25) seat).
    face=B.copy_placed(B.box(0,0,1.599,30,34,.002).cut(B.fuse(B.module_holes_local())),B.module_placement(i,q[2],AB))
    contact=frame.common(face);st['seat_contact_area_mm2']=round(contact.Volume/.001,2)   # the slab straddles the seat top: 0.001 of it is in the seat
    st['seat_contact_area_by_seat_mm2']={k:round(frame.common(face.common(B.copy_placed(B.cylinder(x,y,1.5,2.2,.2),B.module_placement(i,q[2],AB)))).Volume/.001,2) for k,(x,y) in (('(4,25) on H2 slot',(4,25)),('(4,30) on H4',(4,30)),('(26,30) on H3',(26,30)))}
    st['seat_contacts']=len(contact.Solids)
    # The real jack's 20 mm cable departure (6 mm strict capsule) against the printed frame.
    e=FL.connector_endpoints(AB)[i];cap=B.capsule(e['module_mouth_xyz_mm'],e['module_departure_end_xyz_mm'],6)
    st['real_jack_departure_capsule_overlap_mm3']=round(cap.common(frame).Volume,3)
    st['real_jack_departure_capsule_clearance_mm']=round(cap.distToShape(frame)[0],3)
    a_,b_=V(*e['module_mouth_xyz_mm']),V(*e['module_departure_end_xyz_mm']);u=(b_-a_);u.normalize();n=V(-u.y,u.x,0)
    plug=B.prism([(a_.x+n.x*6,a_.y+n.y*6),(a_.x-n.x*6,a_.y-n.y*6),(a_.x-n.x*6+u.x*25,a_.y-n.y*6+u.y*25),(a_.x+n.x*6+u.x*25,a_.y+n.y*6+u.y*25)],a_.z-4,8)
    pc=plug.common(frame);st['real_plug_body_12x8x25_overlap_mm3']=round(pc.Volume,3);st['real_plug_body_clearance_mm']=round(plug.distToShape(frame)[0],3)
    if pc.Volume>1e-3:st['real_plug_body_overlap_global_bounds_mm']=[[round(pc.BoundBox.XMin,2),round(pc.BoundBox.XMax,2)],[round(pc.BoundBox.YMin,2),round(pc.BoundBox.YMax,2)],[round(pc.BoundBox.ZMin,2),round(pc.BoundBox.ZMax,2)]]
    old=old_cables['cables'][i]['polyline_xyz_mm'];m_old=V(*old[-1]);m_new=V(*e['module_mouth_xyz_mm'])
    st['module_mouth_moved_mm']=round((m_new-m_old).Length,3)
    # Old route re-ended at the real jack (same waypoints): screened length.
    pts=[V(*p) for p in old[:-2]]+[V(*e['module_departure_end_xyz_mm']),m_new];L=sum((a-b).Length for a,b in zip(pts,pts[1:]))+20
    st['da116f5_route_re_ended_at_real_jack_mm']=round(L,2);st['da116f5_route_mm']=round(old_cables['cables'][i]['route_screen_mm'],2)
    if q[2]<=P['probe_access_max_mic_z_mm']:
        # Printed probe bores sit under the mirrored pads; the real pads are at seat (30 - kx, ky).
        st['probe_bores_vs_real_test_pads_mm']={k:round(abs((30-kx)-kx),3) for k,(kx,ky) in FL.H['module']['test_pads_kicad'].items()}
    R['stations'].append(st);print(json.dumps({k:st[k] for k in ('station','offset_mm','real_board_parts_meeting_printed_frame','seat_contact_area_by_seat_mm2','real_jack_departure_capsule_overlap_mm3','real_plug_body_12x8x25_overlap_mm3','real_plug_body_clearance_mm')}),flush=True)
(OUT/'as-built-check.json').write_text(json.dumps(R,indent=2)+'\n')
print('wrote',OUT/'as-built-check.json')
