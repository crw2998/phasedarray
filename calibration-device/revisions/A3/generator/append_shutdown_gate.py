#!/usr/bin/env python3
"""One-time A3 gate addition. Preserve every prior UUID and component path."""
from pathlib import Path
import copy,json,sys,uuid
from sexpr import A,parse,dump,child,children
ROOT=Path(__file__).resolve().parents[1];HW=ROOT/'hardware'
def fresh():return str(uuid.uuid4())
def uuids(n):
 if not isinstance(n,list):return set()
 return ({str(n[1])} if n and n[0]=='uuid' else set()).union(*(uuids(x) for x in n if isinstance(x,list)))
def fnum(v):return A(f'{v:.5f}'.rstrip('0').rstrip('.'))
def at(n):return [float(x) for x in child(n,'at')[1:3]]
def props(n):return {str(c[1]):c for c in children(n,'property')}
def ref(n):return str(props(n).get('Reference',['','',''])[2])
def find(d,r):return next(s for s in children(d,'symbol') if ref(s)==r)
def prop(n,k,v):
 ps=props(n)
 if k not in ps:
  p=copy.deepcopy(ps.get('MPN',ps['Footprint']));p[1]=k;n.append(p)
 else:p=ps[k]
 p[2]=v

def shifted(template,rf,value,mpn,fp,x,y,pins=None,libid=None):
 n=copy.deepcopy(template);ox,oy=at(n);dx=x-ox;dy=y-oy
 # Instance property positions are absolute; pin UUIDs contain no geometry.
 for item in [n,*children(n,'property')]:
  a=child(item,'at')
  if a:a[1:3]=[fnum(float(a[1])+dx),fnum(float(a[2])+dy)]
 child(n,'uuid')[1]=fresh();prop(n,'Reference',rf);prop(n,'Value',value);prop(n,'MPN',mpn);prop(n,'Footprint',fp)
 if libid:child(n,'lib_id')[1]=libid
 if pins is not None:
  n[:]=[v for v in n if not(isinstance(v,list) and v and v[0]=='pin')]
  n.extend([[A('pin'),str(p),[A('uuid'),fresh()]] for p in pins])
 else:
  for p in children(n,'pin'):child(p,'uuid')[1]=fresh()
 for inst in children(child(n,'instances'),'project'):
  for path in children(inst,'path'):child(path,'reference')[1]=rf
 return n

def wire(d,p,q):
 d.append([A('wire'),[A('pts'),[A('xy'),fnum(p[0]),fnum(p[1])],[A('xy'),fnum(q[0]),fnum(q[1])]],[A('stroke'),[A('width'),A('0')],[A('type'),A('default')]],[A('uuid'),fresh()]])
def label(d,name,p):
 d.append([A('label'),name,[A('at'),fnum(p[0]),fnum(p[1]),A('0')],[A('effects'),[A('font'),[A('size'),A('1.27'),A('1.27')]],[A('justify'),A('left'),A('bottom')]],[A('uuid'),fresh()]])
def hp(d,name,p,shape):
 t=copy.deepcopy(next(k for k in children(d,'hierarchical_label')));t[1]=name;child(t,'at')[1:4]=[fnum(p[0]),fnum(p[1]),A('0')];child(t,'shape')[1]=A(shape);child(t,'uuid')[1]=fresh();d.append(t);wire(d,p,(p[0]+12.7,p[1]));label(d,name,(p[0]+12.7,p[1]))

files={f.name:parse(f.read_text()) for f in HW.glob('*.kicad_sch')};prior={k:uuids(v) for k,v in files.items()};paths={ref(s):str(child(child(child(s,'instances'),'project'),'path')[1]) for d in files.values() for s in children(d,'symbol')}
audio=files['audio.kicad_sch'];reg=files['regulator.kicad_sch'];root=files['cal-source-a3.kicad_sch'];radio=files['radio.kicad_sch']
assert not any(ref(s)=='U7' for s in children(audio,'symbol')),'Already applied'
# Configured Schmitt AND symbol: IN1 pin1 held low, Y=IN2 AND IN0 per TI Table1.
gate=parse('''(symbol "CalSource:AMP_GATE" (exclude_from_sim no) (in_bom yes) (on_board yes)
 (property "Reference" "U" (at 0 0 0) (effects (font (size 1.27 1.27))))
 (property "Value" "SN74LVC1G97DBVR" (at 0 0 0) (effects (font (size 1.27 1.27))))
 (property "Footprint" "Package_TO_SOT_SMD:SOT-23-6" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
 (property "Datasheet" "https://www.ti.com/lit/ds/symlink/sn74lvc1g97.pdf" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
 (symbol "AMP_GATE_0_0" (rectangle (start -10.16 10.16) (end 10.16 -10.16) (stroke (width 0.1524) (type default)) (fill (type background)))))''')
pins=[('3','IN0',-15.24,2.54,0,'input'),('6','IN2',-15.24,-2.54,0,'input'),('1','IN1=0',-5.08,-15.24,90,'input'),('2','GND',5.08,-15.24,90,'power_in'),('5','VCC',0,15.24,270,'power_in'),('4','Y',15.24,0,180,'output')]
body=child(gate,'symbol')
for num,name,x,y,angle,typ in pins:
 body.append([A('pin'),A(typ),A('line'),[A('at'),fnum(x),fnum(y),A(str(angle))],[A('length'),A('5.08')],[A('name'),name,[A('effects'),[A('font'),[A('size'),A('1.27'),A('1.27')]]]],[A('number'),num,[A('effects'),[A('font'),[A('size'),A('1.27'),A('1.27')]]]]])
child(audio,'lib_symbols').append(copy.deepcopy(gate))
libpath=HW/'CalSource.kicad_sym';lib=parse(libpath.read_text());g=copy.deepcopy(gate);g[1]='AMP_GATE';lib[:]=[x for x in lib if not(isinstance(x,list) and len(x)>1 and x[0]=='symbol' and x[1]=='AMP_GATE')];lib.append(g);libpath.write_text(dump(lib)+'\n')
# Bring the existing cached3V3 glyph into the audio sheet.
pl=child(radio,'lib_symbols');cache=child(audio,'lib_symbols');powerlib=next(s for s in children(pl,'symbol') if s[1]=='power:+3V3');cache.append(copy.deepcopy(powerlib))
u7=shifted(find(audio,'R22'),'U7','SN74LVC1G97DBVR','SN74LVC1G97DBVR','Package_TO_SOT_SMD:SOT-23-6',284.48,177.8,pins=[1,2,3,4,5,6],libid='CalSource:AMP_GATE')
for name,x,y in [('Reference',248.92,157.48),('Value',248.92,162.56)]:child(props(u7)[name],'at')[1:3]=[fnum(x),fnum(y)]
prop(u7,'LCSC','C128411');prop(u7,'Datasheet','https://www.ti.com/lit/ds/symlink/sn74lvc1g97.pdf');audio.append(u7)
c23=shifted(find(audio,'C22'),'C23','100n / 50V','CC0603KRX7R9BB104','Capacitor_SMD:C_0603_1608Metric',25.4,231.14);prop(c23,'LCSC','C14663');audio.append(c23)
r24=shifted(find(audio,'R22'),'R24','4k7 / 1%','0603WAF4701T5E','Resistor_SMD:R_0603_1608Metric',111.76,142.24);prop(r24,'LCSC','C23162');audio.append(r24)
r21=find(audio,'R21');prop(r21,'Value','2k / 1%');prop(r21,'MPN','0603WAF2001T5E');prop(r21,'LCSC','C22975')
# Rename only the old request label at R21's input; preserve its UUID.
old=next(l for l in children(audio,'label') if l[1]=='AMP_EN' and abs(at(l)[1]-116.84)<.01);old[1]='GATE_OUT'
# Local connections and branch to the existing SD_MODE run.
for p,n in [((269.24,175.26),'AMP_EN'),((269.24,180.34),'BUCK_EN')]:wire(audio,p,(p[0]-12.7,p[1]));label(audio,n,(p[0]-12.7,p[1]))
wire(audio,(299.72,177.8),(325.12,177.8));label(audio,'GATE_OUT',(325.12,177.8))
for w in children(audio,'wire'):
 pts=children(child(w,'pts'),'xy');pa,pb=[tuple(float(v) for v in t[1:3]) for t in pts]
 if pa[1]==pb[1]==116.84 and min(pa[0],pb[0])<111.76<max(pa[0],pb[0]):
  n=copy.deepcopy(w);np=children(child(n,'pts'),'xy');pts[1][1:3]=[A('111.76'),A('116.84')];np[0][1:3]=[A('111.76'),A('116.84')];child(n,'uuid')[1]=fresh();audio.append(n);break
wire(audio,(111.76,116.84),(111.76,138.43));audio.append([A('junction'),[A('at'),A('111.76'),A('116.84')],[A('diameter'),A('0')],[A('color'),A('0'),A('0'),A('0'),A('0')],[A('uuid'),fresh()]])
# Reuse existing native glyphs with new references/identities and the audio instance path.
maxp=max(int(ref(s)[4:]) for d in files.values() for s in children(d,'symbol') if ref(s).startswith('#PWR'))
pwr_templates={n:next(s for d in files.values() for s in children(d,'symbol') if child(s,'lib_id')[1]=='power:'+n) for n in ['GND','+3V3']}
audio_path=str(child(child(child(find(audio,'R22'),'instances'),'project'),'path')[1])
for net,p,q in [('+3V3',(284.48,162.56),(284.48,154.94)),('GND',(279.4,193.04),(279.4,200.66)),('GND',(289.56,193.04),(289.56,200.66)),('+3V3',(25.4,227.33),(25.4,219.71)),('GND',(25.4,234.95),(25.4,242.57)),('GND',(111.76,146.05),(111.76,153.67))]:
 wire(audio,p,q);maxp+=1;t=pwr_templates[net];ps=shifted(t,'#PWR'+str(maxp),net,'','',*q,pins=[1],libid='power:'+net)
 for project in children(child(ps,'instances'),'project'):
  for path in children(project,'path'):path[1]=audio_path
 audio.append(ps)
hp(audio,'BUCK_EN',(25.4,83.82),'input');hp(reg,'BUCK_EN',(137.16,243.84),'output')
# Add one top-level signal from the existing regulator sheet to audio.
sheets={next(p[2] for p in children(sh,'property') if p[1]=='Sheetfile'):sh for sh in children(root,'sheet')}
for filename,x,y,angle,typ in [('audio.kicad_sch',218.44,109.22,180,'input'),('regulator.kicad_sch',177.8,195.58,0,'output')]:
 sh=sheets[filename];pn=copy.deepcopy(children(sh,'pin')[0]);pn[1]='BUCK_EN';pn[2]=A(typ);child(pn,'at')[1:4]=[fnum(x),fnum(y),A(str(angle))];child(pn,'uuid')[1]=fresh();sh.append(pn)
for p,q in [((177.8,195.58),(195.58,195.58)),((195.58,195.58),(195.58,109.22)),((195.58,109.22),(218.44,109.22))]:wire(root,p,q)
for name,d in files.items():
 assert prior[name]<=uuids(d),(name,'UUID removed')
 for sym in children(d,'symbol'):
  rf=ref(sym)
  if rf in paths:assert str(child(child(child(sym,'instances'),'project'),'path')[1])==paths[rf],rf
 (HW/name).write_text(dump(d)+'\n')
report={k:dict(previous=len(prior[k]),current=len(uuids(v)),all_previous_preserved=True) for k,v in files.items()}
(ROOT/'review/uuid-gate-preservation.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
