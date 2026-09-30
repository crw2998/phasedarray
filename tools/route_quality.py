#!/usr/bin/env python3
"""Routing-efficiency screens for a completed KiCad9 board.

The unobstructed pad-tree lengths ignore packages, keepouts and preferred signal
topologies. High excess is a review prompt, not a DRC failure. Ground pours and
thermal/return stitching are excluded from signal-via cleanup candidates.
"""
import collections
import itertools
import json
import math
import sys
import pcbnew

def xy(p):return (round(p.x/1e6,6),round(p.y/1e6,6))
def octile(a,b):
    dx,dy=abs(a[0]-b[0]),abs(a[1]-b[1])
    return max(dx,dy)+(math.sqrt(2)-1)*min(dx,dy)
def mst(points):
    if len(points)<2:return 0.
    points=list(points);dist=[float('inf')]*len(points);dist[0]=0.;used=set();total=0.
    while len(used)<len(points):
        i=min((i for i in range(len(points))if i not in used),key=lambda i:dist[i])
        used.add(i);total+=dist[i]
        for j,p in enumerate(points):
            if j not in used:dist[j]=min(dist[j],octile(points[i],p))
    return total

b=pcbnew.LoadBoard(sys.argv[1]);pads=collections.defaultdict(set);segments=collections.defaultdict(list);vias=collections.defaultdict(list)
for f in b.GetFootprints():
    for p in f.Pads():
        if p.GetNetname():pads[p.GetNetname()].add(xy(p.GetPosition()))
for t in b.GetTracks():
    name=t.GetNetname()
    if isinstance(t,pcbnew.PCB_VIA):vias[name].append(t)
    else:segments[name].append(t)
rows=[];near_pairs=[];tiny=[];irregular=[]
for name,tracks in segments.items():
    if name in ['','GND']or name.startswith('unconnected-'):continue
    length=sum(t.GetLength()/1e6 for t in tracks);tree=mst(pads[name])
    rows.append({'net':name,'track_mm':round(length,3),'unobstructed_pad_tree_45deg_mm':round(tree,3),
        'excess_track_mm':round(length-tree,3),'track_to_tree_ratio':round(length/tree,3)if tree else None,
        'segments':len(tracks),'vias':len(vias[name]),'pad_locations':len(pads[name])})
    for a,c in itertools.combinations(vias[name],2):
        distance=math.dist(xy(a.GetPosition()),xy(c.GetPosition()))
        if distance<5:
            near_pairs.append({'net':name,'a_mm':xy(a.GetPosition()),'b_mm':xy(c.GetPosition()),'distance_mm':round(distance,3)})
    for t in tracks:
        length=t.GetLength()/1e6
        if length<.15:tiny.append({'net':name,'at_mm':xy(t.GetStart()),'length_mm':round(length,6)})
        if isinstance(t,pcbnew.PCB_ARC):continue
        a,c=xy(t.GetStart()),xy(t.GetEnd());angle=abs(math.degrees(math.atan2(c[1]-a[1],c[0]-a[0])))
        off45=abs((angle+22.5)%45-22.5)
        if length>2 and off45>5:
            irregular.append({'net':name,'a_mm':a,'b_mm':c,'length_mm':round(length,3),'angle_deg':round(angle,2)})
rows.sort(key=lambda x:x['excess_track_mm'],reverse=True)
print(json.dumps({'board':sys.argv[1],'method':__doc__,'net_efficiency':rows,
    'close_same_net_signal_vias_review':near_pairs,'segments_under_0_15mm_review':tiny,
    'long_non_45degree_segments_review':irregular},indent=2))
