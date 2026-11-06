#!/usr/bin/env python3
"""Dimensioned, printable orientation/service guide from the case interface."""
from pathlib import Path
import json,html,base64
R=Path(__file__).resolve().parent;O=R/'output';c=json.loads((R/'interface.json').read_text());k=c['case'];b=c['battery'];s=c['speaker'];q=c['cup']
lines=['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="760" viewBox="0 0 1000 760"><rect width="1000" height="760" fill="white"/><style>text{font:15px sans-serif;fill:#182734}.small{font-size:12px}.label{font-size:18px;font-weight:bold}.case{fill:#e4eaf0;stroke:#263d50;stroke-width:1.3}.board{fill:#329367;stroke:#176146}.cell{fill:#d7d9dc;stroke:#68707a}.driver{fill:#444b52;stroke:#212a42}.seal{fill:#e9a53c;stroke:#996914}</style>']
def txt(x,y,t,cls=''):lines.append(f'<text x="{x}" y="{y}" class="{cls}">{html.escape(t)}</text>')
def rect(x,y,w,h,cls):lines.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="2" class="{cls}"/>')
def line(x,y,xx,yy):lines.append(f'<path d="M{x},{y} L{xx},{yy}" stroke="#455768" fill="none"/>')
txt(28,35,'A4 calibration speaker — orientation and service','label');txt(28,60,'Front is +Z: grille and speaker. Rear is −Z: pouch cell and all assembled PCB components.')
txt(28,83,'Assembly: solder LS1/J3 off-case. Crimp battery leads after reflow; fit cell afterward and mate PH last with S1 OFF.','small')
# Top view, looking at front; transparent cover shows PCB and rear battery footprint.
sc=5;ox=60;oy=130
X=lambda x:ox+(x-k['xmin'])*sc;Y=lambda y:oy+(y-k['ymin'])*sc
rect(X(k['xmin']),Y(k['ymin']),(k['xmax']-k['xmin'])*sc,(k['ymax']-k['ymin'])*sc,'case');rect(X(0),Y(0),33*sc,48*sc,'board')
rect(X(b['body_min'][0]),Y(b['body_min'][1]),(b['body_max'][0]-b['body_min'][0])*sc,(b['body_max'][1]-b['body_min'][1])*sc,'cell')
rect(X(b['body_min'][0]),Y(b['body_min'][1]),2*sc,(b['body_max'][1]-b['body_min'][1])*sc,'seal')
lines.append(f'<circle cx="{X(b["body_min"][0])}" cy="{Y(b["body_min"][1])}" r="5" fill="#b63030"/>')
photo=base64.b64encode((R/'reference/flyoung-pack-drawing.jpg').read_bytes()).decode()
lines.append(f'<image x="650" y="105" width="260" height="260" href="data:image/jpeg;base64,{photo}"/>')
txt(600,390,'Supplier drawing p12: tinned leads exit one corner.','small');txt(600,411,'Case pose: PCM left; corner leads point forward.','small')
lines.append(f'<circle cx="{X(s["center"][0])}" cy="{Y(s["center"][1])}" r="{7.5*sc}" class="driver"/>')
lines.append(f'<circle cx="{X(s["center"][0])}" cy="{Y(s["center"][1])}" r="{q["cap_radius"]*sc}" fill="none" stroke="#e9a53c" stroke-width="3"/>')
txt(45,110,'Plan projection: layers overlaid','label');txt(45,470,'Antenna end has plastic hooks; no metal fasteners.','small')
line(X(16.5),Y(-5.4),330,150);txt(338,153,'Antenna overhang / plastic-only end')
usb_y=(c['ports']['usb']['opening_min'][1]+c['ports']['usb']['opening_max'][1])/2
line(X(33),Y(usb_y),330,250);txt(338,254,'USB-C from right side')
line(X(30.9),Y(40),330,300);txt(338,304,'Power slider')
line(X(4),Y(36.25),330,354);txt(338,358,'PCM left; corner leads enter front/left channel')
for x,y in c['screws']['centers']:lines.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="6" fill="none" stroke="#68707a"/>')
line(X(c['screws']['centers'][-1][0]),Y(c['screws']['centers'][-1][1]),330,410);txt(338,408,'Two M2×10 screws;');txt(338,430,'two ordinary M2 nuts')
# Side section: dimensions scaled independently, looking along X.
sox=590;soy=570;ss=4.5
YY=lambda y:sox+(y-k['ymin'])*ss;ZZ=lambda z:soy-z*ss
rect(YY(k['ymin']),ZZ(k['front']), (k['ymax']-k['ymin'])*ss,(k['front']-k['bottom'])*ss,'case')
rect(YY(0),ZZ(0),48*ss,1.6*ss,'board')
rect(YY(b['body_min'][1]),ZZ(b['body_max'][2]),(b['body_max'][1]-b['body_min'][1])*ss,(b['body_max'][2]-b['body_min'][2])*ss,'cell')
rect(YY(s['center'][1]-7.5),ZZ(s['front_z']),15*ss,4.4*ss,'driver')
rect(YY(s['center'][1]-q['cap_radius']),ZZ(q['cap_front']),q['cap_radius']*2*ss,q['cap_thickness']*ss,'seal')
txt(590,450,'Side section (simplified)','label');txt(590,644,'Grey: cell. Green: PCB. Orange: separate sealed rear cap.','small');txt(590,665,'The cap stays with the cover during normal battery service.','small')
txt(30,525,'Battery service','label');txt(30,552,'1  Disconnect USB and switch OFF. Remove both screws.');txt(30,578,'2  Lift cover 1.8 mm, slide 2 mm toward screw end, lift clear.');txt(30,604,'3  Unplug PH through the left channel before lifting PCB.');txt(30,630,'4  Support PCB; lift it with pack. Release NTC tape outside.')
txt(30,673,'Rear holes: RESET nearer centre; BOOT nearer USB edge. The offset hole is the LED window.','small')
txt(30,695,'Provisional placement'if not c['electronics_source'].get('bound')else'Bound to final PCB placement','label');txt(30,720,'Pack/crimp/PH fit, USB cable fit, printed seal/bayonet fit, charging, RF and acoustic tests remain.','small')
lines.append('</svg>');(O/'orientation-guide.svg').write_text('\n'.join(lines)+'\n')
print('Wrote orientation-guide.svg')
