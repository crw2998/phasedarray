"""Conservative convex placement/cable corridor around a feasible starting pose.

Fixed separating planes guarantee each prism/segment clearance. Rebuilding
the corridor between optimization stages permits different separating planes
and controller-port assignments; exact packaging checks remain mandatory.
"""
import sys
from pathlib import Path
import numpy as np
from core import ROOT, HERE
sys.path.insert(0,str(HERE.parent/'geometry-search'))
from physical import (module_bodies, controller_bodies, antenna_body, mouth,
                      axis_box, HARDWARE, CLEARANCE, check_geometry)


def physical_screen(candidate):
    p=np.asarray(candidate['positions_mm']);yaws=candidate['module_yaw_deg']
    xy=np.concatenate([module_bodies(q,y,i)[0]['xy'] for i,(q,y) in enumerate(zip(p,yaws))])
    if np.max(np.abs(xy[:,0]))>112+1e-7 or np.max(np.abs(xy[:,1]))>78+1e-7:
        return {'feasible':False,'reasons':['outside_board_envelope']}
    if p[:,2].min()<-1e-7 or p[:,2].max()>32+1e-7:
        return {'feasible':False,'reasons':['outside_height_envelope']}
    return check_geometry(candidate,max_route_mm=145.)


def axes(body):
    xy=body['xy'];e1=xy[1]-xy[0];e2=xy[3]-xy[0]
    return [np.array([*(e1/np.linalg.norm(e1)),0]),
            np.array([*(e2/np.linalg.norm(e2)),0]),np.array([0.,0.,1.])]


def prism_support(body, axis, radius=0):
    xy=body['xy'];center=np.r_[xy.mean(axis=0),body['z'].mean()]
    face=axes(body)
    half=[np.linalg.norm(xy[1]-xy[0])/2+radius,np.linalg.norm(xy[3]-xy[0])/2+radius,
          np.ptp(body['z'])/2+radius]
    support=sum(h*abs(axis@e) for h,e in zip(half,face))
    return center@axis-support,center@axis+support


class Corridor:
    def __init__(self, candidate):
        self.candidate=candidate;self.x0=np.array(candidate['positions_mm']).ravel()
        self.rows=[];self.offsets=[];self.labels=[]
        result=physical_screen(candidate)
        if not result['feasible']:raise ValueError('Infeasible seed: '+str(result['reasons']))
        self.physical=result
        p=self.x0.reshape(8,3);yaws=candidate['module_yaw_deg'];pose=np.array(candidate['controller_bottom_face_xyz_mm'])
        modules=[module_bodies(q,y,i) for i,(q,y) in enumerate(zip(p,yaws))]
        controller=controller_bodies(pose);antenna=antenna_body(pose)
        for i in range(8):
            # Bounds for the complete PCB rectangle, not just the acoustic point.
            pcb=modules[i][0]
            for dim,limit in [(0,112.),(1,78.)]:
                for sign in [-1.,1.]:
                    axis=np.eye(3)[dim]*sign
                    margin=limit-np.max(pcb['xy'][:,dim]*sign)
                    self.add(-self.owner_row(i,axis),margin,'frame')
            for a in modules[i]:
                for j in range(i+1,8):
                    for b in modules[j]:self.separate(a,i,b,j,CLEARANCE)
                for b in controller+[antenna]:self.separate(a,i,b,-1,CLEARANCE)
            port_start=p[i]+[0,0,.01];port_end=p[i]+[0,0,500]
            for j,bs in enumerate(modules):
                if i==j:continue
                for b in bs:
                    if b['z'][1]<=p[i,2]+.01:
                        axis=np.array([0.,0.,1.])
                        self.add(self.owner_row(i,axis)-self.owner_row(j,axis),p[i,2]+.01-b['z'][1],'acoustic-below')
                    else:self.segment(port_start,i,port_end,i,b,j,1.5,'acoustic')
            for b in controller:self.segment(port_start,i,port_end,i,b,-1,1.5,'acoustic')
        columns=[axis_box(f'port{i}',[q[0]-1.5,q[0]+1.5],[q[1]-1.5,q[1]+1.5],[q[2]+.01,q[2]+500]) for i,q in enumerate(p)]
        self.ball_centers=[]
        for i,route in enumerate(result['cables']):
            cm,ce,me,mm=np.array(route['polyline_xyz_mm'])
            self.ball_centers.append(ce-(me-p[i]))
            for j,bs in enumerate(modules):
                if j!=i:
                    for b in bs:self.segment(mm,i,me,i,b,j,6,'module-departure')
                for b in bs:
                    self.segment(cm,-1,ce,-1,b,j,6,'controller-departure')
                    self.segment(ce,-1,me,i,b,j,3,'joining-cable')
            for b in controller+[antenna]:self.segment(mm,i,me,i,b,-1,6,'module-departure')
            for b in controller+[antenna]:self.segment(ce,-1,me,i,b,-1,3,'joining-cable')
            self.segment(cm,-1,ce,-1,antenna,-1,6,'controller-departure')
            for j,column in enumerate(columns):
                self.segment(cm,-1,ce,-1,column,j,6,'cable-acoustic')
                self.segment(ce,-1,me,i,column,j,3,'cable-acoustic')
                self.segment(mm,i,me,i,column,j,6,'cable-acoustic')
        self.ball_centers=np.array(self.ball_centers)
        self.a=np.array(self.rows);self.b=np.array(self.offsets)
        # Remove repeated halfspaces. Keep the tightest bound with this normal.
        best={}
        for index,row in enumerate(self.a):
            key=tuple(np.round(row,10));offset=self.b[index]-row@self.x0
            if key not in best or offset<best[key][0]:best[key]=(offset,index)
        keep=[v[1] for v in best.values()]
        self.a=self.a[keep];self.b=self.b[keep];self.labels=[self.labels[i] for i in keep]
        if self.margins(self.x0).min()<-1e-7:raise ValueError('Corridor excludes its seed')

    @staticmethod
    def owner_row(owner,axis):
        row=np.zeros(24)
        if owner>=0:row[3*owner:3*owner+3]=axis
        return row

    def add(self,row,margin,label):
        if np.linalg.norm(row)<1e-12:
            if margin<-1e-7:raise ValueError('Infeasible constant clearance: '+label)
            return
        norm=np.linalg.norm(row)
        self.rows.append(row/norm);self.offsets.append(float(margin/norm));self.labels.append(label)

    def separate(self,a,oa,b,ob,clearance):
        candidates=[]
        for axis in axes(a)+axes(b):
            alo,ahi=prism_support(a,axis);blo,bhi=prism_support(b,axis)
            candidates.extend([(blo-ahi-clearance,axis,oa,ob),(alo-bhi-clearance,axis,ob,oa)])
        margin,axis,first,last=max(candidates,key=lambda x:x[0])
        if margin<-1e-7:raise ValueError('Bodies overlap in feasible seed')
        self.add(self.owner_row(last,axis)-self.owner_row(first,axis),margin,'body')

    def segment(self,start,owner_start,end,owner_end,obstacle,owner_obstacle,radius,label):
        face=axes(obstacle);edge=end-start;directions=face.copy()
        for axis in face:
            cross=np.cross(edge,axis)
            if np.linalg.norm(cross)>1e-10:directions.append(cross/np.linalg.norm(cross))
        choices=[]
        for axis in directions:
            lo,hi=prism_support(obstacle,axis,radius)
            sv,ev=start@axis,end@axis
            choices.extend([(min(sv,ev)-hi,axis,1.,hi),(lo-max(sv,ev),axis,-1.,lo)])
        gap,axis,sign,bound=max(choices,key=lambda c:c[0])
        if gap<-1e-7:raise ValueError('No separating plane: '+label)
        for ep,owner in [(start,owner_start),(end,owner_end)]:
            row=sign*(self.owner_row(owner,axis)-self.owner_row(owner_obstacle,axis))
            self.add(row,sign*(ep@axis-bound),label)

    def margins(self,vector):return self.b+self.a@(np.asarray(vector)-self.x0)

    def balls(self,vector):
        d=np.asarray(vector).reshape(8,3)-self.ball_centers
        return 85.-np.linalg.norm(d,axis=1)

    def ball_jacobian(self,vector):
        d=np.asarray(vector).reshape(8,3)-self.ball_centers
        jac=np.zeros((8,24))
        for i in range(8):jac[i,3*i:3*i+3]=-d[i]/max(np.linalg.norm(d[i]),1e-12)
        return jac
