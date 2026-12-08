#!/usr/bin/env python3
"""Check full copper width against actual CAD and exported inner-plane copper."""
from pathlib import Path
import sys,json,hashlib
import pcbnew
from shapely.geometry import Polygon,LineString,Point,box
from shapely.affinity import scale
from shapely.ops import unary_union
from gerbonara import GerberFile
from gerbonara.graphic_primitives import ArcPoly
from gerbonara.utils import MM
from verify_controller_e5 import pour

def plotted(path,window):
 copper=Polygon()
 for obj in GerberFile.open(path).objects:
  for prim in obj.to_primitives(unit=MM):
   arc=prim if isinstance(prim,ArcPoly) else prim.to_arc_poly()
   shape=Polygon(arc.approximate_arcs(max_error=.0001).outline)
   if not shape.is_valid:shape=shape.buffer(0)
   if not shape.intersects(window):continue
   copper=copper.union(shape) if prim.polarity_dark else copper.difference(shape)
 return scale(copper,yfact=-1,origin=(0,0))

def audit(board,fabrication):
 b=pcbnew.LoadBoard(str(board));h=.0994;out=dict(board_sha256=hashlib.sha256(board.read_bytes()).hexdigest(),reference_dielectric_mm=h,guard_distance_mm=3*h,scope='Full post-resistor USB trace width; 3h guard screen for the moved signal antipads. Geometry screen, not an impedance field solver.',layers=[])
 usb=[t for t in b.GetTracks() if t.GetClass()=='PCB_TRACK' and t.GetLayer()==pcbnew.F_Cu and t.GetNetname() in {'/ESP32-S3 MCU/USB_DP','/ESP32-S3 MCU/USB_DN'}]
 strip=unary_union([LineString([pcbnew.ToMM(t.GetStart()),pcbnew.ToMM(t.GetEnd())]).buffer(pcbnew.ToMM(t.GetWidth())/2) for t in usb])
 for layer,gerber in [(pcbnew.In1_Cu,'mic-controller-In1_Cu.g1'),(pcbnew.In2_Cu,'mic-controller-In2_Cu.g2')]:
  gnd=pour(b,layer);path=fabrication/gerber;actual=plotted(path,box(24,-21,38,-8))
  report=dict(layer=b.GetLayerName(layer),gerber_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),cad_uncovered_trace_width_mm2=strip.difference(gnd).area,gerber_uncovered_trace_width_mm2=strip.difference(actual).area,moved_signal_vias=[])
  for uid in ['cec798d0-0f57-41e8-a7b6-ed7918d2e434','529c49ec-3d6b-4c22-b860-b30f022fd2fb']:
   via=next(t for t in b.GetTracks() if t.m_Uuid.AsString()==uid);pt=Point(pcbnew.ToMM(via.GetPosition()));void=pt.buffer(.8,resolution=256).difference(gnd)
   pieces=list(void.geoms) if hasattr(void,'geoms') else [void];own=unary_union([p for p in pieces if p.buffer(.001).covers(pt)])
   distance=strip.distance(own)
   report['moved_signal_vias'].append(dict(uuid=uid,net=via.GetNetname(),position_mm=pcbnew.ToMM(via.GetPosition()),trace_edge_to_antipad_mm=distance,passes_3h_guard=distance>=3*h))
  assert report['cad_uncovered_trace_width_mm2']<1e-7 and report['gerber_uncovered_trace_width_mm2']<1e-7,report
  assert all(v['passes_3h_guard'] for v in report['moved_signal_vias']),report
  out['layers'].append(report)
 # C18 retains a short ground path to its upper via in the same connected pour.
 pad=next(p for f in b.GetFootprints() if f.GetReference()=='C18' for p in f.Pads() if p.GetNumber()=='2')
 gnd=pour(b,pcbnew.F_Cu);pt=Point(pcbnew.ToMM(pad.GetPosition()));components=list(gnd.geoms) if hasattr(gnd,'geoms') else [gnd];region=next(p for p in components if p.buffer(.001).covers(pt))
 via=next(v for v in b.GetTracks() if v.GetClass()=='PCB_VIA' and v.GetNetname()=='GND' and abs(pcbnew.ToMM(v.GetStart())[0]-34.38)<1e-5 and abs(pcbnew.ToMM(v.GetStart())[1]-14.3)<1e-5)
 assert region.covers(Point(pcbnew.ToMM(via.GetPosition())))
 out['C18_ground_return']=dict(pad_mm=pcbnew.ToMM(pad.GetPosition()),via_mm=pcbnew.ToMM(via.GetPosition()),pad_to_via_mm=pt.distance(Point(pcbnew.ToMM(via.GetPosition()))),same_connected_top_ground_pour=True)
 out['passed']=True;return out
if __name__=='__main__':
 board,fab,target=map(Path,sys.argv[1:]);r=audit(board,fab);target.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
