#!/usr/bin/env python3
"""Generate a controller impedance table in the supplier template and matching location map."""
from pathlib import Path
import zipfile,xml.etree.ElementTree as ET,csv,hashlib,html,math,json
import pcbnew,cairosvg
import os
REVISION = os.environ.get('CONTROLLER_REVISION', 'E5')
assert REVISION in ('E5','E6','E7')
ROOT=Path(__file__).resolve().parent.parent
out=ROOT/(f'jlcpcb/{REVISION}-D1/controller/impedance')
out.mkdir(parents=True,exist_ok=True)
boardfile=ROOT/(f'cad/kicad9-pcb/controller-{REVISION}/mic-controller.kicad_pcb')
EXPECTED = {'E5':'374acf1254b576f6f9d265ec79d8045c388db4554f9bb5506a8d851df27e7aad', 'E6':'5e109b439c1f0b7bce010c81432ef6c5937dec33e8c6750b4a6024ae7dece547'}
if REVISION=='E7':EXPECTED['E7']=json.loads((ROOT/'review/controller-E7/design-changes.json').read_text())['board_sha256']
assert hashlib.sha256(boardfile.read_bytes()).hexdigest()==EXPECTED[REVISION]
b=pcbnew.LoadBoard(str(boardfile))
usb={'/ESP32-S3 MCU/USB_DP','/ESP32-S3 MCU/USB_DN','/USB power/USB_CONN_DP','/USB power/USB_CONN_DN'}
sd={f'/ESP32-S3 MCU/SD_{n}' for n in ['D0','D1','D2','D3','CMD','CLK']}|{'Net-(J12-CLK)'}
counts={}
for t in b.GetTracks():
 if t.GetClass()!='PCB_TRACK' or t.GetNetname() not in usb|sd:continue
 width=pcbnew.ToMM(t.GetWidth())
 assert abs(width-((.18288 if t.GetLayer()==pcbnew.F_Cu else .17526) if t.GetNetname() in usb else .1524))<1e-8
 key=t.GetNetname()+' '+b.GetLayerName(t.GetLayer())
 counts[key]=counts.get(key,0)+1
(out/'geometry-check.json').write_text(json.dumps({'board_sha256':hashlib.sha256(boardfile.read_bytes()).hexdigest(),'track_counts':counts},indent=2)+'\n')
headers=['Signal Layer','Reference Layer','Impedance Type','Trace Width（mil)','Trace Spacing（mil)','Impedance(ohm)±10%','Position']
rows=[
 ['L1','L2','Differential Pair (Non coplanar)',7.2,42.8,90,'A on map: USB_DP / USB_DN, R64/R65 to U5. Representative DP diagonal (26.353949,11.45) to (34.153949,19.25) mm. Width 0.18288 mm; EDGE gap 1.08712 mm. Main pair pour keepout.'],
 ['L4','L3','Differential Pair (Non coplanar)',6.9,15.37108,90,'B on map: USB_CONN_DP / USB_CONN_DN, parallel bottom diagonals. DP (16.05,8.25) to (18.40,10.60); DN (15.50,6.90) to (18.40,9.80) mm. Width 0.17526 mm; EDGE gap 0.390425 mm. Short launch sections vary; see map notes.'],
 ['L1','L2','Single-ended (Non coplanar)',6.0,'N/A',50,'C on map: SD_D0..SD_D3, SD_CMD, SD_CLK and Net-(J12-CLK), U5/R58/J12 top segments. Representative SD_D0: X=41.175 mm, Y=27.510..30.275 mm. Width 0.1524 mm.'],
 ['L4','L3','Single-ended (Non coplanar)',6.0,'N/A',50,'D on map: SD_D0..SD_D3, SD_CMD and Net-(J12-CLK), bottom runs. Representative SD_D1 diagonal (55.000,10.360) to (40.075,25.285) mm. Width 0.1524 mm.'],
]
with (out/(f'Required_impedance_control_{REVISION}.csv')).open('w',newline='') as f:
 w=csv.writer(f);w.writerow(headers);w.writerows(rows)
ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main';ET.register_namespace('',ns)
q=lambda n:'{'+ns+'}'+n
with zipfile.ZipFile(ROOT/(f'review/controller-{REVISION}/impedance-template.xlsx')) as z:
 styles=ET.fromstring(z.read('xl/styles.xml'))
 for xf in styles.find(q('cellXfs')):
  align=xf.find(q('alignment'))
  if align is None:align=ET.SubElement(xf,q('alignment'))
  align.set('wrapText','1')
  xf.set('applyAlignment','1')
 root=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
 for n in list(root):
  if n.tag in [q('sheetData'),q('mergeCells'),q('drawing'),q('legacyDrawing'),q('cols')]:root.remove(n)
 root.find(q('dimension')).set('ref','A1:H5')
 cols=ET.Element(q('cols'))
 for col,wid in [(1,18),(2,26),(3,40),(4,18),(5,4),(6,29),(7,23),(8,100)]:ET.SubElement(cols,q('col'),{'min':str(col),'max':str(col),'width':str(wid),'customWidth':'1'})
 root.insert(4,cols)
 data=ET.Element(q('sheetData'))
 for ri,values in enumerate([headers]+rows,1):
  row=ET.SubElement(data,q('row'),{'r':str(ri),'ht':str(35 if ri==1 else 120),'customHeight':'1'})
  for col,val,style in zip('ABCDFGH',values,[8,9,9,8,8,8,11]):
   c=ET.SubElement(row,q('c'),{'r':f'{col}{ri}','s':str(style if ri>1 else {'A':2,'B':2,'C':3,'D':4,'F':4,'G':6,'H':7}[col])})
   if isinstance(val,(float,int)):ET.SubElement(c,q('v')).text=str(val)
   else:c.set('t','inlineStr');ET.SubElement(ET.SubElement(c,q('is')),q('t')).text=str(val)
 root.insert(5,data)
 merges=ET.Element(q('mergeCells'),{'count':'5'})
 for ri in range(1,6):ET.SubElement(merges,q('mergeCell'),{'ref':f'D{ri}:E{ri}'})
 root.insert(6,merges)
 with zipfile.ZipFile(out/(f'Required_impedance_control_{REVISION}.xlsx'),'w',zipfile.ZIP_DEFLATED) as dst:
  for info in z.infolist():
   payload=ET.tostring(root,encoding='utf-8',xml_declaration=True) if info.filename=='xl/worksheets/sheet1.xml' else ET.tostring(styles,encoding='utf-8',xml_declaration=True) if info.filename=='xl/styles.xml' else z.read(info.filename)
   dst.writestr(info,payload)
# Two top-view diagrams from the exact release geometry, showing only the north circuit region.
svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1400" height="950" viewBox="0 0 1400 950">','<rect width="1400" height="950" fill="white"/>']
def text(x,y,s,size=19,color='#111'):
 svg.append(f'<text x="{x}" y="{y}" font-family="sans-serif" font-size="{size}" fill="{color}">{html.escape(s)}</text>')
text(30,38,(f'Controller {REVISION} - revised impedance locations - new controller order'),26)
text(30,68,'Prior controller order cancelled | dimensions in mm; origin at unit top-left; X right, Y down',18)
for layer,xoff,title in [(pcbnew.F_Cu,30,'L1 / F.Cu (top): reference L2 GND'),(pcbnew.B_Cu,730,'L4 / B.Cu (bottom, viewed from TOP): reference L3 GND')]:
 text(xoff,110,title,20)
 svg.append(f'<g transform="translate({xoff},135) scale(9)">')
 svg.append('<rect x="0" y="0" width="68" height="35" fill="#f8f8f8" stroke="#999" stroke-width="0.12"/>')
 for fp in b.GetFootprints():
  for pad in fp.Pads():
   pos=pcbnew.ToMM(pad.GetPosition())
   if 0<=pos[0]<=68 and 0<=pos[1]<=35:
    svg.append(f'<circle cx="{pos[0]}" cy="{pos[1]}" r="0.22" fill="#ddd"/>')
 if layer==pcbnew.F_Cu:
  pts=json.loads((ROOT/(f'review/controller-{REVISION}/design-changes.json')).read_text())['top_copper_pour_keepout_polygon_mm']
  if REVISION in ('E6','E7'):
   launch=json.loads((ROOT/f'review/controller-{REVISION}/design-changes.json').read_text())['launch_pour_keepout_polygon_mm']
   launch_coords=' '.join(f'{x},{y}' for x,y in launch)
   svg.append(f'<polygon points="{launch_coords}" fill="#e5eefd" stroke="#7897c0" stroke-width="0.06"/>')
  coords=' '.join(f'{x},{y}' for x,y in pts)
  svg.append(f'<polygon points="{coords}" fill="#e5eefd" stroke="#7897c0" stroke-width="0.06"/>')
 for t in b.GetTracks():
  if t.GetClass()!='PCB_TRACK' or t.GetLayer()!=layer:continue
  a=pcbnew.ToMM(t.GetStart());c=pcbnew.ToMM(t.GetEnd());net=t.GetNetname()
  if max(a[1],c[1])>35 or min(a[0],c[0])<0 or max(a[0],c[0])>68:continue
  color=('#d05000' if layer==pcbnew.F_Cu else '#126bcd') if net in usb else ('#a02393' if layer==pcbnew.F_Cu else '#00836d') if net in sd else '#d5d5d5'
  width=pcbnew.ToMM(t.GetWidth()) if net in usb|sd else .06
  svg.append(f'<path d="M{a[0]},{a[1]} L{c[0]},{c[1]}" stroke="{color}" stroke-width="{width}" fill="none"/>')
 for ref in ['J1','U1','R64','R65','U5','R58','J12']:
  fp=next(f for f in b.GetFootprints() if f.GetReference()==ref)
  x,y=pcbnew.ToMM(fp.GetPosition())
  if ref=='J12': x,y=43,32
  svg.append(f'<text x="{x}" y="{y+1.4}" font-size="1.1" font-family="sans-serif" fill="#111">{ref}</text>')
 # Label coupon-representative sections directly on the geometry.
 marks=[('A',30.3,15.4,25,21),('C',41.175,28.8,34,32)] if layer==pcbnew.F_Cu else [('B',17.2,9.4,23,5),('D',47.5,17.86,44,11)]
 for label,tx,ty,lx,ly in marks:
  svg.append(f'<path d="M{lx},{ly} L{tx},{ty}" stroke="#111" stroke-width="0.12" fill="none"/>')
  svg.append(f'<circle cx="{lx}" cy="{ly}" r="1.25" fill="white" stroke="#111" stroke-width="0.12"/>')
  svg.append(f'<text x="{lx}" y="{ly+0.5}" text-anchor="middle" font-size="1.6" font-weight="bold" font-family="sans-serif">{label}</text>')
 for x in [0,10,20,30,40,50,60]:
  svg.append(f'<text x="{x}" y="-0.6" font-size="1" font-family="sans-serif">{x}</text>')
 for y in [10,20,30]:
  svg.append(f'<text x="0.6" y="{y}" font-size="1" font-family="sans-serif">{y}</text>')
 svg.append('</g>')
text(30,485,'A: orange main USB run: R64/R65 -> U5 (90 ohm differential)',19,'#d05000')
text(30,514,'Other orange sections: USB connector/protection launches',19,'#d05000')
text(30,543,'C: purple SD top segments (50 ohm single-ended)',19,'#a02393')
text(730,485,'B: blue USB parallel diagonals (90 ohm differential)',19,'#126bcd')
text(730,514,'D: green SD bottom runs (50 ohm single-ended)',19,'#00836d')
notes=[
 'Stackup: JLC04161H-3313, 1.6 mm; L2 and L3 are GND reference planes.',
 'Outer copper nominal 35 um; inner 15.2 um; outer prepreg 99.4 um; core 1.265 mm.',
 'A: USB width 0.18288 mm (7.2 mil), normal center pitch 1.27 mm; EDGE GAP 1.08712 mm (42.8 mil).',
 'B: USB width 0.17526 mm (6.9 mil), normal center pitch 0.565685 mm; EDGE GAP 0.390425 mm (15.37108 mil).',
 'C/D: SD width 0.1524 mm (6 mil). SD card-detect SD_CD is excluded from controlled-impedance scope.',
 'Table rows A-D describe uniform sections for calculation/coupons. All spacing values are edge-to-edge.',
 'Short J1/U1/pad/via launches vary in spacing. Do not apply A/B spacing globally; flag any CAM concerns.',
 ('A pale blue area: main USB pour keepout; E6 also trims U1-to-resistor pour, retaining a short explicit GND bond.' if REVISION in ('E6','E7') else 'A pale blue area: top pour keepout spans pair + 0.50 mm outside; other outer pour clearance >=0.30 mm.'),
 'Please provide proposed coupon geometry / calculation and report any nonconformance before fabrication.',
 'Do not substitute stackup or alter routing, spacing, or trace widths without customer approval.',
 'Uploaded Gerbers govern exact geometry; table dimensions rounded to 0.001 mil. No blanket CAM changes authorized.',
]
for i,n in enumerate(notes):text(30,600+i*29,n,18)
svg.append('</svg>')
(out/(f'impedance-map-{REVISION}.svg')).write_text('\n'.join(svg))
cairosvg.svg2pdf(bytestring='\n'.join(svg).encode(),write_to=str(out/(f'impedance-map-{REVISION}.pdf')))
cairosvg.svg2png(bytestring='\n'.join(svg).encode(),write_to=str(out/(f'impedance-map-{REVISION}.png')))
(out/'review-request.txt').write_text((f"""Controller {REVISION} replaces the cancelled E4 controller; the microphone order is unchanged.

Please recalculate controlled impedance on the supplied {REVISION} Gerbers using JLC04161H-3313, nominal 1.6 mm, L2/L3 GND references, and your actual finished copper/etch and solder-mask parameters. Targets: USB 90 ohm differential +/-10%; SD 50 ohm single-ended +/-10%. The CSV and original-format XLSX contain the same four rows; the map marks A-D.

We applied the previous recommendation: top USB 7.2 mil, bottom USB 6.9 mil and SD 6 mil. Centerlines remain unchanged; actual representative edge gaps are 42.8 mil top and 15.37108 mil bottom (within 0.03 and 0.00108 mil of your earlier proposed 42.77 and 15.37 mil). The source PCB contains a persistent top-layer pour keepout across the main post-resistor USB pair and 0.50 mm outside its edges; the internal GND reference planes remain intact. Short connector/protection, series-resistor and pad/via transitions vary in spacing. Do not impose the representative pair spacing on all launches. Existing outer pour elsewhere has minimum 0.30 mm clearance and is not uniformly coplanar.

Please confirm the finished {REVISION} geometry meets the targets and provide proposed coupon dimensions/results. Flag any launch, reference-plane or nearby-copper concerns separately. Any further trace/spacing/stackup/CAM edits require our review before production; retain manual production-file and placement confirmation. This package is a request for engineering review, not production approval.
"""))
if REVISION=='E7':
 with (out/'review-request.txt').open('a') as request:request.write('\nE7 moves nearby EN and IO18 signal vias away from the USB diagonal. Full trace-width coverage on both internal GND planes has been checked in source and Gerbers; the moved antipads are more than 3h (0.2982 mm) outside the USB copper edges. F1/D1 moved left 1 mm and down 1.5 mm; other pad-approach cleanup is included. USB/SD signal centerlines and widths are preserved.\n')
if REVISION in ('E6','E7'):
 with (out/'review-request.txt').open('a') as request:
  request.write('\nE6 additionally removes excess F.Cu pour between U1 and R64/R65. A 0.50 mm wide, 1.104 mm long explicit GND bond connects U1.2 to the existing GND via at (23.237,10.400) mm. Keep this ESD return, its via, component pads and inner GND planes; these are short launch discontinuities.\n')
with zipfile.ZipFile(out/(f'impedance-review-{REVISION}.zip'),'w',zipfile.ZIP_DEFLATED) as z:
 for name in [(f'Required_impedance_control_{REVISION}.xlsx'),(f'Required_impedance_control_{REVISION}.csv'),(f'impedance-map-{REVISION}.pdf'),'review-request.txt']:z.write(out/name,name)
print((f'Created {REVISION} XLSX, CSV, PDF/PNG map and unsent review request.'))
