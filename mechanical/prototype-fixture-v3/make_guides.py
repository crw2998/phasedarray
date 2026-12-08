"""Reproducible print/hardware schedules and nominal assembly map."""
from pathlib import Path
from collections import Counter
import csv,json,math
R=Path(__file__).resolve().parent;O=R/'output';P=json.loads((R/'parameters.json').read_text());G=json.loads((R/P['geometry_file']).read_text())
A=json.loads((O/'validation.json').read_text());rows=list(csv.DictReader((O/'nominal-microphone-coordinates.csv').open()))
with (O/'print-plan.csv').open('w',newline='') as f:
 w=csv.writer(f,lineterminator='\n');w.writerow(['stl','installed_quantity','test_only','bounds_x_mm','bounds_y_mm','bounds_z_mm','full_solid_volume_cm3_each','print_orientation','qualification'])
 for n,d in A['parts'].items():
  note='Inspect upper-ring bridging; do not fill small inaccessible gaps with supports' if 'tower' in n else 'Qualify small nut/pin roofs' if 'cartridge' in n or 'anchor' in n else 'Check flatness / fit'
  w.writerow([n+'.stl',0 if d['test_only'] else d['quantity'],d['test_only'],*d['bounds_mm'],d['volume_cm3_each'],'As exported, flat bottom at Z=0',note])
screws=Counter()
for r in rows:
 screws[int(float(r['station_M3_screw_length_mm']))]+=3;screws[int(float(r['anchor_M3_screw_length_mm']))]+=2
screws[20]+=11
bom=[('dowel Ø1.5 x6',16,'PCB locators; add spares'),('dowel Ø3 x6',40,'Tower/frame/cartridge and crossbar registration; add spares'),('M2 x10 screw',16,'Head OD <=4mm'),('M2 nut AF4 height1.6',16,'Captive cartridge pockets'),('M2 washer OD<=4 thickness0.5',16,'PCB clamp component face')]
bom += [('M3 x'+str(length)+' screw',q,'Station/anchor lengths per coordinate CSV; x20 includes 8 crossbar +3 controller') for length,q in sorted(screws.items())]
bom += [('M3 ordinary nut AF5.5 height2.4',40,'Captive station/anchor pockets'),('M3 locknut height<=4',11,'Crossbar/controller'),('M3 washer OD<=7 thickness0.5',62,'See README'),('M4 threaded rod length125',3,'Cut and deburr away from electronics'),('M4 ordinary nut AF7 height3.2',15,'Feet/carrier/upper frame'),('M4 washer OD<=9 thickness0.5',12,'Carrier and crossbars'),('Zip tie width<=2.5 thickness<=1.3',16,'Two per cable; add spares'),('Ethernet lead nominal150mm',8,'Straight-through; never Ethernet/PoE connection')]
with (O/'fastener-bom.csv').open('w',newline='') as f:
 w=csv.writer(f,lineterminator='\n');w.writerow(['item','quantity','notes']);w.writerows(bom)
s=['<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1100" viewBox="0 0 1600 1100">','<rect width="1600" height="1100" fill="#edf1f5"/>','<g font-family="sans-serif" fill="#17212e">','<text x="45" y="50" font-size="30">Split-bank fixture v3 — station and channel map</text>','<text x="45" y="88" font-size="19">Nominal operating coordinates; +Z toward listening hemisphere. Survey after assembly.</text>']
def text(x,y,t,size=19,color='#17212e'):s.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}">{t}</text>')
def line(a,b,color='#526273',width=3):s.append(f'<line x1="{a[0]}" y1="{a[1]}" x2="{b[0]}" y2="{b[1]}" stroke="{color}" stroke-width="{width}"/>')
def circle(x,y,r,color):s.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>')
def op(x,y):return 485+3.3*x,540-3.3*y
for x in (-97,-7.5,7.5,97):line(op(x,-84),op(x,84),'#8497a6',16)
for y in (-84,84):line(op(-108 if y<0 else -97,y),op(108 if y<0 else 97,y),'#8497a6',25)
for x,y in [(-108,-84),(108,-84),(0,84)]:circle(*op(x,y),13,'#526273')
for i,(q,beta) in enumerate(zip(G['positions_mm'],G['module_yaw_deg'])):
 co,si=math.cos(math.radians(beta)),math.sin(math.radians(beta))
 def local(x,y):return op(q[0]+co*(x-14.68)+si*(y-23),q[1]+si*(x-14.68)-co*(y-23))
 corners=[local(x,y) for x,y in [(0,0),(30,0),(30,34),(0,34)]]
 s.append('<polygon points="'+' '.join(str(x)+','+str(y) for x,y in corners)+'" fill="#80b896" fill-opacity=".6" stroke="#356b48" stroke-width="2"/>')
 x,y=op(q[0],q[1]);circle(x,y,5,'#ce8c00');text(x+9,y-7,str(i+1)+' / '+rows[i]['controller_port'],20);text(x+9,y+15,'Z '+str(q[2]),14)
text(140,915,'Left bank: 5,6,7,8',22);text(575,915,'Right bank: 1,2,3,4',22)
text(140,947,'Front crossbar: two M4 rods',19);text(140,978,'Rear crossbar: central M4 rod',19)
text(1020,145,'Module mounting interface',25)
# Drawing coordinates, +Y down, without mirroring. A module is rotated/flipped in operation.
def bp(x,y):return 1110+10*x,200+10*y
s.append('<rect x="1110" y="200" width="300" height="340" fill="#dbebe0" stroke="#356b48" stroke-width="2"/>')
for x,y in [(4,25),(26,25)]:circle(*bp(x,y),10,'#7893a7')
for x,y in [(4,30),(26,30),(15,17)]:circle(*bp(x,y),15 if x==15 else 25,'#a2b0c0')
circle(*bp(14.68,23),15,'#fff');circle(*bp(14.68,23),4,'#ce8c00')
text(1030,588,'H1/H2: metal PCB locators, not press fits',18)
text(1030,617,'H3/H4: M2 clamps, head/washer OD ≤4',18)
text(1030,646,'Three support patches on acoustic face',18)
text(1030,675,'White: required Ø3 mm entry clearance',18)
text(1030,726,'Station labels must follow the CSV.',20)
text(1030,762,'Station 2 anchor posts are on the',18)
text(1030,787,'opposite side of its RJ45 plug.',18)
text(1030,828,'Use print-view selector for bed poses.',18)
text(1030,863,'Fit coupon → one station → full frame.',18)
text(45,1055,'This assembly map is nominal, not a machining drawing. Frame scattering, printed fit and loaded stiffness need physical checks.',19)
s.append('</g></svg>');(O/'assembly-guide.svg').write_text('\n'.join(s)+'\n')
print('Created print plan, fastener BOM and assembly map')
