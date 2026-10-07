"""Conservative mm-space packaging checks; not CAD or cable bend qualification."""
import itertools, json, math
from pathlib import Path
import numpy as np
HARDWARE=json.loads((Path(__file__).with_name('hardware_constraints.json')).read_text())
PORTS=list(HARDWARE['controller']['port_mouths_xy'])
CLEARANCE=1.0
CABLE_RADIUS=float(HARDWARE['cables']['strict_screen_cable_radius_mm'])
CONNECTOR_RADIUS=float(HARDWARE['cables']['strict_screen_connector_departure_radius_mm'])


def transform_xy(local, position, yaw_deg):
    a=math.radians(yaw_deg); matrix=np.array([[math.cos(a),math.sin(a)],[math.sin(a),-math.cos(a)]])
    return (np.asarray(local)-HARDWARE['module']['acoustic_port_local_xy'])@matrix.T+np.asarray(position)[:2]


def rectangle(bounds, position, yaw):
    (x0,x1),(y0,y1)=bounds
    return transform_xy([[x0,y0],[x1,y0],[x1,y1],[x0,y1]],position,yaw)


def body(name, xy, z0,z1): return {'name':name,'xy':np.array(xy,dtype=float), 'z':np.array([z0,z1],dtype=float)}


def axis_box(name,x,y,z): return body(name, [[x[0],y[0]],[x[1],y[0]],[x[1],y[1]],[x[0],y[1]]],*z)


def separated(a,b,clearance=CLEARANCE):
    if a['z'][1]+clearance<=b['z'][0] or b['z'][1]+clearance<=a['z'][0]: return True
    for p in (a['xy'],b['xy']):
        for d in np.roll(p,-1,axis=0)-p:
            axis=np.array([-d[1],d[0]]); axis/=np.linalg.norm(axis)
            aa=a['xy']@axis; bb=b['xy']@axis
            if aa.max()+clearance<=bb.min() or bb.max()+clearance<=aa.min(): return True
    return False


def module_bodies(position,yaw,index):
    m=HARDWARE['module']; z=position[2]
    pcb=rectangle(m['pcb_local_xy_bounds'],position,yaw); t=m['pcb_thickness']
    return [body(f'm{index}.pcb',pcb,z-t,z),
            body(f'm{index}.components_envelope',pcb,z-t-m['maximum_other_component_height_below_component_face'],z-t),
            body(f'm{index}.rj45',rectangle(m['rj45_body_local_xy_bounds'],position,yaw),z-t-m['rj45_height_below_component_face'],z-t)]


def mouth(position,yaw):
    m=HARDWARE['module']; xy=transform_xy(m['rj45_mouth_local_xy'],position,yaw)
    a=math.radians(yaw)
    return np.array([*xy,position[2]-m['mouth_z_below_bottom_face']]),np.array([-math.sin(a),math.cos(a),0])


def controller_bodies(pose):
    x,y,z=pose; c=HARDWARE['controller']; half=np.array(c['size_xy'])/2; t=c['pcb_thickness']; h=c['conservative_component_height_below_component_face']
    return [axis_box('controller.pcb',[-half[0]+x,half[0]+x],[-half[1]+y,half[1]+y],[z-t,z]),
            axis_box('controller.components_conservative',[-half[0]+x,half[0]+x],[-half[1]+y,half[1]+y],[z-t-h,z-t])]


def antenna_body(pose):
    a=HARDWARE['controller']['antenna_expanded_box_relative_bottom']; p=np.array(pose)
    return axis_box('antenna_exclusion',np.array(a['x'])+p[0],np.array(a['y'])+p[1],np.array(a['z'])+p[2])


def segment_hits(a,b,obstacle,radius=CABLE_RADIUS):
    # Intersect segment with rectangular prism expanded along every face by radius.
    # SAT face expansion overestimates rounded corner volume (conservative).
    a=np.array(a); d=np.array(b)-a; lower=0.; upper=1.
    constraints=[(np.array([0.,0.,1.]), obstacle['z'][0]-radius,obstacle['z'][1]+radius)]
    p=obstacle['xy']
    for edge in (p[1]-p[0],p[2]-p[1]):
        axis=np.array([-edge[1],edge[0]]); axis/=np.linalg.norm(axis)
        proj=p@axis
        constraints.append((np.array([*axis,0]),proj.min()-radius,proj.max()+radius))
    for axis,lo,hi in constraints:
        v=float(a@axis); delta=float(d@axis)
        if abs(delta)<1e-10:
            if v<lo or v>hi: return False
        else:
            t0=(lo-v)/delta; t1=(hi-v)/delta
            lower=max(lower,min(t0,t1)); upper=min(upper,max(t0,t1))
            if lower>upper: return False
    return True


def acoustic_blocked(position,obstacle,radius=1.5):
    if obstacle['z'][1]<=position[2]+.01: return False
    return segment_hits(np.array(position)+[0,0,.01],np.array(position)+[0,0,500],obstacle,radius)


def check_geometry(candidate, cable_radius=CABLE_RADIUS, connector_radius=CONNECTOR_RADIUS, check_cable_acoustic=True, max_route_mm=None):
    route_limit=HARDWARE['cables']['target_max_route_screen'] if max_route_mm is None else float(max_route_mm)
    positions=np.asarray(candidate['positions_mm']); yaws=candidate['module_yaw_deg']; pose=np.array(candidate.get('controller_bottom_face_xyz_mm',[0,0,-26]))
    if positions.shape != (8,3) or np.asarray(yaws).shape != (8,) or pose.shape != (3,):
        raise ValueError('Require exactly eight XYZ acoustic ports, eight module yaw angles and a three-component controller pose')
    if not np.all(np.isfinite(positions)) or not np.all(np.isfinite(yaws)) or not np.all(np.isfinite(pose)):
        raise ValueError('Positions, yaws and controller pose must be finite')
    modules=[module_bodies(p,y,i) for i,(p,y) in enumerate(zip(positions,yaws))]
    acoustic_columns=[axis_box(f'port_clearance_{i}',[p[0]-1.5,p[0]+1.5],[p[1]-1.5,p[1]+1.5],[p[2]+.01,p[2]+500]) for i,p in enumerate(positions)]
    cb=controller_bodies(pose); antenna=antenna_body(pose); reasons=[]
    for i in range(len(modules)):
        for j in range(i+1,len(modules)):
            for a in modules[i]:
                for b in modules[j]:
                    if not separated(a,b): reasons.append(f'body_overlap:{a["name"]}:{b["name"]}')
        for a in modules[i]:
            for b in cb+[antenna]:
                if not separated(a,b): reasons.append(f'body_overlap:{a["name"]}:{b["name"]}')
        for j in range(len(modules)):
            if i==j: continue
            for b in modules[j]:
                if acoustic_blocked(positions[i],b): reasons.append(f'acoustic_block:m{i}:{b["name"]}')
        for b in cb:
            if acoustic_blocked(positions[i],b): reasons.append(f'acoustic_block:m{i}:{b["name"]}')
    if reasons: return {'feasible':False,'reasons':sorted(set(reasons)),'body_and_acoustic_clear':False}
    options=[]
    for i,(p,yaw) in enumerate(zip(positions,yaws)):
        cable_parameters=HARDWARE['cables']; controller_depart=cable_parameters['controller_straight_departure']; module_depart=cable_parameters['module_straight_departure']; slack=cable_parameters['extra_slack_and_bend_allowance']
        mm,md=mouth(p,yaw); me=mm+module_depart*md; opts=[]
        for port in PORTS:
            cm=np.array([*HARDWARE['controller']['port_mouths_xy'][port],-HARDWARE['controller']['mouth_z_below_bottom_face']])+pose
            cd=np.array([*HARDWARE['controller']['port_departure_directions_xy'][port],0]); ce=cm+controller_depart*cd
            length=controller_depart+module_depart+slack+float(np.linalg.norm(me-ce))
            if length>route_limit: continue
            # Own board/body exclusions only for the local connector departure;
            # center segment must avoid own bodies too. Controller departure starts
            # at the board edge and points out, so ignore own controller body there.
            segment_obstacles=[b for j,bs in enumerate(modules) if j!=i for b in bs]+cb+[antenna]
            if any(segment_hits(mm,me,b,connector_radius) for b in segment_obstacles): continue
            controller_segment_obstacles=[b for bs in modules for b in bs]+[antenna]
            if any(segment_hits(cm,ce,b,connector_radius) for b in controller_segment_obstacles): continue
            central_obstacles=[b for bs in modules for b in bs]+cb+[antenna]
            if any(segment_hits(ce,me,b,cable_radius) for b in central_obstacles): continue
            if check_cable_acoustic and any(segment_hits(a,b,column,radius) for a,b,radius in ((cm,ce,connector_radius),(ce,me,cable_radius),(mm,me,connector_radius)) for column in acoustic_columns): continue
            opts.append({'controller_port':port,'route_screen_mm':length,'nominal_length_margin_mm':150-length,
                         'controller_mouth_xyz_mm':cm.tolist(),'controller_departure_end_xyz_mm':ce.tolist(),
                         'module_mouth_xyz_mm':mm.tolist(),'module_departure_end_xyz_mm':me.tolist(),
                         'polyline_xyz_mm':[cm.tolist(),ce.tolist(),me.tolist(),mm.tolist()]})
        options.append(opts)
    if any(not opts for opts in options): return {'feasible':False,'reasons':[f'no_clear_short_cable_option:m{i}' for i,opts in enumerate(options) if not opts], 'body_and_acoustic_clear':True,'cable_options':options}
    # Minimum maximum route first. Local total route breaks ties, without a
    # claim of globally minimum total length. Dynamic programming
    # over 8-bit occupied-port mask, rather than treating nearest ports independently.
    states={0:(0.,0.,[])}
    for opts in options:
        nextstates={}
        for mask,(maxlen,total,chosen) in states.items():
            for opt in opts:
                bit=1<<PORTS.index(opt['controller_port'])
                if mask&bit: continue
                value=(max(maxlen,opt['route_screen_mm']),total+opt['route_screen_mm'],chosen+[opt])
                newmask=mask|bit
                if newmask not in nextstates or value[:2]<nextstates[newmask][:2]: nextstates[newmask]=value
        states=nextstates
    if not states: return {'feasible':False,'reasons':['no_one_to_one_clear_short_cable_assignment'],'body_and_acoustic_clear':True,'cable_options':options}
    maxlen,total,chosen=states[(1<<len(PORTS))-1]
    return {'feasible':True,'reasons':[],'body_and_acoustic_clear':True,'target_max_route_mm':route_limit,'route_max_mm':maxlen,'route_total_mm':total,
            'cables':chosen,'cable_model':f'{cable_radius}mm cable radius, {connector_radius}mm connector-departure radius, expanded-prism obstacles; 20mm connector departures at both ends; 20mm slack/bend allowance plus straight joining segment; mounts and actual bend arcs not modeled',
            'minimum_nominal_margin_mm':150-maxlen}
