"""Produce print quantities, hardware schedule and nominal operating plan."""
from pathlib import Path
from collections import Counter
import csv,json,math
from fixture_config import ROOT as R,OUT as O,P,G,LAYOUT
A=json.loads((O/'validation.json').read_text());rows=list(csv.DictReader((O/'nominal-microphone-coordinates.csv').open()))
with (O/'print-plan.csv').open('w',newline='') as f:
 w=csv.writer(f,lineterminator='\n');w.writerow(['stl','installed_quantity','test_only','bounds_x_mm','bounds_y_mm','bounds_z_mm','full_solid_volume_cm3_each','print_orientation','qualification'])
 for n,d in A['parts'].items():
  orientation='Upright on broad tower foot, as exported' if 'vertical-tower' in n else 'As exported, bottom at Z=0'
  note='Qualify rear 16mm bridge and nut-slot roofs; localized supports if needed' if 'vertical-tower' in n else 'Check flatness / fit'
  w.writerow([n+'.stl',0 if d['test_only'] else d['quantity'],d['test_only'],*d['bounds_mm'],d['volume_cm3_each'],orientation,note])
screws=Counter()
for r in rows:screws[int(float(r['tower_M3_screw_length_mm']))]+=2
screws[20]+=8;screws[16]+=3
bom=[('dowel Ø1.5 x6',16,'PCB locators; add spares'),('dowel Ø3 x6',24,'2 per tower +8 crossbar; add spares'),('M2 x10 screw',16,'Head OD<=4mm, height<=2mm; acoustic face'),('M2 nut AF4 height1.6',16,'Side-entry cradle pockets'),('M2 washer OD<=4 thickness0.5',16,'Acoustic-face PCB clamps')]
bom += [('M3 x'+str(length)+' screw',q,'x20 tower and crossbar; x16 controller') for length,q in sorted(screws.items())]
bom += [('M3 locknut AF5.5 height<=4',27,'16 tower +8 crossbar +3 controller'),('M3 washer OD<=7 thickness0.5',54,'Two per M3 joint'),('M4 threaded rod length85',3,'Cut and deburr away from electronics'),('M4 ordinary nut AF7 height3.2',15,'Feet, bank/crossbars, controller carrier'),('M4 washer OD<=9 thickness0.5',12,'Stand clamps'),('Zip tie width<=2.5 thickness<=1.3',16,'Two gentle cable retainers per tower foot; neutral lead position'),('Ethernet lead nominal150mm',8,'Straight through; never Ethernet/PoE')]
with (O/'fastener-bom.csv').open('w',newline='') as f:
 w=csv.writer(f,lineterminator='\n');w.writerow(['item','quantity','notes']);w.writerows(bom)
s=['<svg xmlns="http://www.w3.org/2000/svg" width="1500" height="1000" viewBox="0 0 1500 1000">','<rect width="1500" height="1000" fill="#edf1f5"/>','<g font-family="sans-serif" fill="#17212e">']
def text(x,y,t,size=19):s.append(f'<text x="{x}" y="{y}" font-size="{size}">{t}</text>')
def line(a,b,color='#8497a6',width=8):s.append(f'<line x1="{a[0]}" y1="{a[1]}" x2="{b[0]}" y2="{b[1]}" stroke="{color}" stroke-width="{width}"/>')
def circle(p,r,c):s.append(f'<circle cx="{p[0]}" cy="{p[1]}" r="{r}" fill="{c}"/>')
def op(x,y):return 460+3*x,510-3*y
text(40,48,'Optimized fixture v6 '+LAYOUT+' — vertical towers and supported braces',30);text(40,83,'Top view from sky: acoustic holes UP, MEMS and RJ45 bodies DOWN.',20)
for side in [-1,1]:
 for x in [P['brace_inner_x_by_side_mm'][str(side)],side*108]:line(op(x,-84),op(x,84))
for y in [-84,84]:line(op(-108 if y<0 else -97,y),op(108 if y<0 else 97,y),width=18)
# Draw the frame first, then the boards above it.
for q,beta in zip(G['positions_mm'],G['module_yaw_deg']):
 co,si=math.cos(math.radians(beta)),math.sin(math.radians(beta));support_x=[q[0]+co*(xx-14.68)+si*7 for xx in (4,26)];side=1 if sum(support_x)/2>P['frame_split_x_mm'] else -1
 for xx in (4,26):
  yy=q[1]+si*(xx-14.68)-co*7
  px=q[0]+co*(xx-14.68)+si*7;slope=P['beam_slope_by_station'][G['positions_mm'].index(q)];ix=P['brace_inner_x_by_side_mm'][str(side)];ox=side*108
  line(op(ix,yy+slope*(ix-px)),op(ox,yy+slope*(ox-px)),'#8497a6',12)
for i,(q,beta) in enumerate(zip(G['positions_mm'],G['module_yaw_deg'])):
 co,si=math.cos(math.radians(beta)),math.sin(math.radians(beta))
 def local(x,y):return op(q[0]+co*(x-14.68)+si*(y-23),q[1]+si*(x-14.68)-co*(y-23))
 pts=[local(x,y) for x,y in [(0,0),(30,0),(30,34),(0,34)]]
 s.append('<polygon points="'+' '.join(f'{x},{y}' for x,y in pts)+'" fill="#80b896" stroke="#356b48" stroke-width="2"/>')
 for x in [4,26]:
  circle(local(x,30),5,'#9aa4af')
 p=op(q[0],q[1]);circle(p,5,'#d09b19');text(p[0]+8,p[1]-8,str(i+1)+' / '+rows[i]['controller_port'],20);text(p[0]+8,p[1]+14,'Z '+format(q[2],'.3f'),14)
text(1000,145,'Vertical order',25)
for k,t in enumerate(['Sky / incoming calls','↑ acoustic openings','Eight microphone boards','MEMS + RJ45 bodies underneath','Braced bank frame','Controller and carrier','Feet / table']):text(1000,192+k*38,t,21)
text(1000,545,'Every mic has vertical supports.',23)
text(1000,588,'Nominal coordinates: measure',19);text(1000,615,'the assembled apertures and',19);text(1000,642,'calibrate their phase response.',19)
text(1000,713,'Component-face support lands:',20)
text(1000,743,'H1, H3, H4 — three contacts.',19)
text(1000,781,'PCB thickness affects acoustic Z.',19)
text(90,860,'Crossbeams span inner and outer rails. Exact optimized microphone coordinates; controller underneath.',20)
text(90,900,'Follow the coordinate CSV and cable-routing guide; maps show nominal geometry, not measured accuracy.',18)
s.append('</g></svg>');(O/'assembly-guide.svg').write_text('\n'.join(s)+'\n')
print('Created print plan, hardware BOM and orientation map')

# Accessible board datums and structural pin centers for a recorded survey.
with (O/'survey-datums.csv').open('w',newline='') as f:
 w=csv.writer(f,lineterminator='\n');w.writerow(['datum','station','controller_port','nominal_x_mm','nominal_y_mm','nominal_z_mm','surface'])
 for i,(q,beta) in enumerate(zip(G['positions_mm'],G['module_yaw_deg'])):
  co,si=math.cos(math.radians(beta)),math.sin(math.radians(beta))
  for name,x,y in [('H1',4,25),('H2',26,25),('H3',4,30),('H4',26,30)]:
   w.writerow([name,i+1,rows[i]['controller_port'],q[0]+co*(x-14.68)+si*(y-23),q[1]+si*(x-14.68)-co*(y-23),q[2],'PCB acoustic-face hole center; measure board plane too'])
 for yy in (-P['crossbar_y_mm'],P['crossbar_y_mm']):
  for xx in (-91,-76,76,91):w.writerow(['frame-pin',0,'',xx,yy,P['frame_bottom_z_mm']+P['frame_thickness_mm'],'Structural registration pin at bank/crossbar interface; distinguish actual measured datum from nominal'])
