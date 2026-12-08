"""Produce print quantities, hardware schedule and nominal operating plan (v9)."""
from pathlib import Path
import csv,json,math
from fixture_config import ROOT as R,OUT as O,P,G,LAYOUT
import frame_layout as FL
A=json.loads((O/'validation.json').read_text());rows=list(csv.DictReader((O/'nominal-microphone-coordinates.csv').open()))
ORIENT={'array-frame-one-piece':('Flat frame bottom on the bed, towers upright, as exported','One piece, no supports. Towers need >=5 walls (M2 pilots qualified at 5 walls); frame 3 walls. Check the four ring corners stay down.'),
 'controller-carrier':('As exported: carrier top face on the bed, the four seats up','NEW 2026-12-01 for the real (unmirrored) E7 board: four seats on H1-H4, plate 1.82 mm off the back face; the v8 carrier does not fit the real board'),
 'bench-foot-print-three':('As exported, wide end down','Unchanged from v8: the printed v8 feet can be reused'),
 'station-1-trial-tower-test-only':('As exported, frame bottom on the bed','Optional trial of a tall tower on its frame base: seats, stops, M2 pilots, X-braces'),
 'station-3-trial-tower-test-only':('As exported, frame bottom on the bed','Optional trial of a low tower on its frame base: rear bridge, seats, M2 pilots')}
with (O/'print-plan.csv').open('w',newline='') as f:
 w=csv.writer(f,lineterminator='\n');w.writerow(['stl','installed_quantity','test_only','bounds_x_mm','bounds_y_mm','bounds_z_mm','full_solid_volume_cm3_each','print_orientation','qualification'])
 for n,d in A['parts'].items():
  w.writerow([n+'.stl',0 if d['test_only'] else d['quantity'],d['test_only'],*d['bounds_mm'],d['volume_cm3_each'],*ORIENT[n]])
bom=[('M2 x10 socket screw DIN 912, 18-8 stainless',16,'McMaster 91292A833; threads straight into a Ø'+str(P['m2_pilot_diameter_mm'])+' mm vertical pilot in each seat (no nut, no washer); head OD<=4 mm'),
 ('M2 nut DIN 934 AF4 height 1.6, 18-8 stainless',0,'McMaster 91828A111; ordered for v8, not used in v9 (no nut passages)'),
 ('M3 x20 socket screw DIN 912, 18-8 stainless',4,'McMaster 91292A123; controller to carrier only, H1-H4 (no tower or crossbar screws in v9)'),
 ('M3 locknut DIN 985 AF5.5 height<=4, 18-8 stainless',4,'McMaster 93625A100; controller screws'),
 ('M3 washer DIN 125 OD 7 thickness 0.5, 18-8 stainless',16,'McMaster 93475A210; one on the carrier side of each controller screw; four per stand rod'),
 ('M3 threaded rod M3×0.5 length 90, 316 stainless',3,'McMaster 94185A578 (300 mm); cut three 90 mm pieces'),
 ('M3 ordinary nut DIN 934 AF5.5 height 2.4, 18-8 stainless',15,'McMaster 91828A211; per rod: one in the foot, two clamping the carrier, two clamping the frame boss'),
 ('Zip tie width<=2.5 thickness<=1.3',16,'Gentle retention only; existing ties'),('Ethernet lead nominal 150 mm',8,'Existing leads; straight through; never Ethernet/PoE')]
with (O/'fastener-bom.csv').open('w',newline='') as f:
 w=csv.writer(f,lineterminator='\n');w.writerow(['item','quantity','notes']);w.writerows(bom)
# ---- plan-view assembly guide ----
s=['<svg xmlns="http://www.w3.org/2000/svg" width="1500" height="1000" viewBox="0 0 1500 1000">','<rect width="1500" height="1000" fill="#edf1f5"/>','<g font-family="sans-serif" fill="#17212e">']
def text(x,y,t,size=19):s.append(f'<text x="{x}" y="{y}" font-size="{size}">{t}</text>')
def line(a,b,color='#8497a6',width=8):s.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{color}" stroke-width="{width}" stroke-linecap="round"/>')
def circle(p,r,c):s.append(f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="{r}" fill="{c}"/>')
def op(x,y):return 460+3*x,510-3*y
def local(q,beta,x,y):
 # Seat frame of the real board (frame_layout): the real port, seat (15.32, 23), sits on q.
 co,si=math.cos(math.radians(beta)),math.sin(math.radians(beta));ox,oy=FL.SEAT_ORIGIN
 return q[0]+co*(x-ox)+si*(y-oy),q[1]+si*(x-ox)-co*(y-oy)
POST={'H1':(4,25),'H3':(4,30),'H4':(26,30)}
def tok(t):
 if isinstance(t,str):i=int(t[1])-1;return local(G['positions_mm'][i],G['module_yaw_deg'][i],*POST[t[2:]])
 if isinstance(t,dict):return (t['x'],tok(t['y_of'])[1])
 return tuple(t)
text(40,48,'Optimized fixture v9 '+LAYOUT+' — one-piece frame with integral towers',30);text(40,83,'Top view from sky: acoustic holes UP, MEMS and RJ45 bodies DOWN. Frame members 8 mm wide, 16 mm deep.',20)
for name,toks in P['frame_paths'].items():
 pts=[op(*tok(t)) for t in toks]
 for a,b in zip(pts,pts[1:]):line(a,b,'#7d93a6',3*P['frame_member_width_mm'])
for st in A['frame_stubs']:line(op(*st['from_xy']),op(*st['to_xy']),'#9fb0bf',3*P['frame_member_width_mm'])
for x,y in [(-P['brace_outer_x_mm'],-P['crossbar_y_mm']),(P['brace_outer_x_mm'],-P['crossbar_y_mm']),(0,P['crossbar_y_mm'])]:circle(op(x,y),3*P['rod_boss_radius_mm'],'#5d7387');circle(op(x,y),5,'#edf1f5')
for i,(q,beta) in enumerate(zip(G['positions_mm'],G['module_yaw_deg'])):
 pts=[op(*local(q,beta,x,y)) for x,y in [(0,0),(30,0),(30,34),(0,34)]]
 s.append('<polygon points="'+' '.join(f'{x:.1f},{y:.1f}' for x,y in pts)+'" fill="#80b896" fill-opacity="0.85" stroke="#356b48" stroke-width="2"/>')
 for x in (4,26):circle(op(*local(q,beta,x,30)),5,'#9aa4af')
 for x in (4,26):line(op(*local(q,beta,x-1.8,34)),op(*local(q,beta,x+1.8,34)),'#a96528',5)
 line(op(*local(q,beta,0,23.2)),op(*local(q,beta,0,26.8)),'#a96528',5)
 p=op(q[0],q[1]);circle(p,5,'#d09b19');text(p[0]+8,p[1]-8,str(i+1)+' / '+rows[i]['controller_port'],20);text(p[0]+8,p[1]+14,'Z '+format(q[2],'.3f'),14)
text(1010,145,'Vertical order',25)
for k,t in enumerate(['Sky / incoming calls','↑ acoustic openings','Eight microphone boards','MEMS + RJ45 bodies underneath','One-piece frame + towers','Controller and carrier','Feet / table']):text(1010,192+k*38,t,21)
text(1010,500,'No tower or crossbar screws.',22)
text(1010,540,'Each board: two M2x10 into the',19);text(1010,567,'Ø'+str(P['m2_pilot_diameter_mm'])+' mm pilots, no nuts. Bias the',19);text(1010,594,'board rearward and left, then',19);text(1010,621,'tighten alternately and gently.',19)
text(1010,665,'Orange: three PCB edge stops.',18)
text(1010,701,'Grey dots: H3/H4 clamp screws.',18)
text(1010,737,'Seats under H2 (slot), H3, H4; H1 unused.',18)
text(1010,773,'Plug: 1-2B 2-2A 3-1B 4-1A',18);text(1010,800,'5-4B 6-4A 7-3B 8-3A (station-port).',18)
text(90,880,'Members: ring, spine, two zig-zag diagonals through the tower feet, and a cross-tie; stubs (light) reach the remaining posts.',19)
text(90,915,'Three M3 rods clamp the frame bosses (circles). Exact optimized microphone coordinates; controller underneath.',18)
s.append('</g></svg>');(O/'assembly-guide.svg').write_text('\n'.join(s)+'\n')
print('Created print plan, hardware BOM and orientation map')
with (O/'optional-check-datums.csv').open('w',newline='') as f:
 w=csv.writer(f,lineterminator='\n');w.writerow(['datum','station','controller_port','nominal_x_mm','nominal_y_mm','nominal_z_mm','surface'])
 for i,(q,beta) in enumerate(zip(G['positions_mm'],G['module_yaw_deg'])):
  for name,kxy in FL.H['module']['holes_kicad'].items():
   x,y=FL.seat(*kxy['xy'])
   px,py=local(q,beta,x,y);w.writerow([name,i+1,rows[i]['controller_port'],px,py,q[2],'PCB acoustic-face hole center; measure board plane too'])
 for x,y in [(-P['brace_outer_x_mm'],-P['crossbar_y_mm']),(P['brace_outer_x_mm'],-P['crossbar_y_mm']),(0,P['crossbar_y_mm'])]:
  w.writerow(['stand-rod-axis',0,'',x,y,P['frame_bottom_z_mm']+P['frame_member_depth_mm'],'Rod boss top face; optional inspection datum'])
