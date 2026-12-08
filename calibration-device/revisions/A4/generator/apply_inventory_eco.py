from pathlib import Path
import sys,copy,csv,json,uuid
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'generator'))
from sexpr import A,parse,dump,child,children
hw=r/'hardware'; docs={p.name:parse(p.read_text()) for p in hw.glob('*.kicad_sch')}
def f(v):return A(f'{v:.5f}'.rstrip('0').rstrip('.'))
def xy(n):return tuple(float(x) for x in child(n,'at')[1:3])
def ps(n):return {str(p[1]):p for p in children(n,'property')}
def rf(n):return str(ps(n).get('Reference',['','',''])[2])
def fresh():return str(uuid.uuid4())
def uids(n):
 if not isinstance(n,list):return set()
 return ({str(n[1])} if n and n[0]=='uuid' else set()).union(*(uids(x) for x in n if isinstance(x,list)))
assert not any(rf(s)=='R19' for d in docs.values() for s in children(d,'symbol')),'Inventory ECO already applied'
old={k:uids(v) for k,v in docs.items()};oldpaths={rf(s):str(child(child(child(s,'instances'),'project'),'path')[1]) for d in docs.values() for s in children(d,'symbol')}
def find(d,ref):return next(s for s in children(d,'symbol') if rf(s)==ref)
def prop(s,k,v):
 p=ps(s).get(k)
 if p is None:p=copy.deepcopy(ps(s).get('MPN',ps(s)['Footprint']));p[1]=k;s.append(p)
 p[2]=v

def move(n,dx,dy):
 for item in [n,*children(n,'property')]:
  a=child(item,'at')
  if a:a[1:3]=[f(float(a[1])+dx),f(float(a[2])+dy)]
def clone(d,template,ref,val,mpn,code,fp,pos):
 s=copy.deepcopy(find(d,template));ox,oy=xy(s);move(s,pos[0]-ox,pos[1]-oy);child(s,'uuid')[1]=fresh()
 for pin in children(s,'pin'):child(pin,'uuid')[1]=fresh()
 for project in children(child(s,'instances'),'project'):
  for p in children(project,'path'):child(p,'reference')[1]=ref
 for k,v in [('Reference',ref),('Value',val),('MPN',mpn),('LCSC',code),('Footprint',fp)]:prop(s,k,v)
 d.append(s);return s

def wire(d,p,q):
 d.append([A('wire'),[A('pts'),[A('xy'),f(p[0]),f(p[1])],[A('xy'),f(q[0]),f(q[1])]],[A('stroke'),[A('width'),A('0')],[A('type'),A('default')]],[A('uuid'),fresh()]])
def getwire(d,p,q):
 return next(w for w in children(d,'wire') if {tuple(float(x) for x in z[1:3]) for z in children(child(w,'pts'),'xy')}=={p,q})
def endpoint(w,old,new):
 pt=next(p for p in children(child(w,'pts'),'xy') if tuple(float(x) for x in p[1:3])==old);pt[1:3]=[f(new[0]),f(new[1])]

def series_lower(d,original,newref,y):
 oldpart=find(d,original);x,oldy=xy(oldpart);ob=(x,round(oldy+3.81,5));og=(x,round(oldy+11.43,5));nt=(x,round(y-3.81,5));nb=(x,round(y+3.81,5));ng=(x,round(y+11.43,5))
 clone(d,original,newref,'100k / 1%','0402WGF1003TCE','C25741','Resistor_SMD:R_0402_1005Metric',(x,y))
 endpoint(getwire(d,ob,og),og,nt)
 g=next(s for s in children(d,'symbol') if child(s,'lib_id')[1]=='power:GND' and xy(s)==og);move(g,0,ng[1]-og[1]);wire(d,nb,ng)

# Exact existing-inventory manufacturer identities. Retained precision ISET/feedback stay.
rows=list(csv.DictReader((r/'cost/inventory-reuse-proposals.csv').open())); by={x['reference']:x for x in rows}
apply={'C1','C2','C3','C4','C5','C6','C9','C10','C12','C13','C21','C22','C23','C31','C32','D1','D2','J1','R3','R4','R5','R6','R7','R9','R11','R12','R13','R14','R15','R16','R17','R21','R22','R23','R24','R31','R32','R33','R34','R37','R38'}
for d in docs.values():
 for s in children(d,'symbol'):
  ref=rf(s)
  if ref in apply:
   row=by[ref]
   for k,v in [('MPN',row['proposed_mpn']),('LCSC',row['proposed_code']),('Footprint',row['proposed_footprint'])]:prop(s,k,v)
   for k in ['Manufacturer','Datasheet']:
    if k=='Manufacturer' and k in ps(s):prop(s,k,'')
   if ref.startswith('C'):
    val={'C1':'4u7 / 16V','C13':'1u / 25V','C31':'4n7 / 100V','C32':'4n7 / 100V','C23':'100n / 16V'}.get(ref)
    if val:prop(s,'Value',val)
   if ref in {'R4','R5','R7','R21','R24','R37','R38'}:
    prop(s,'Value',{'R4':'49k9 / 1%','R5':'100k / 1%','R7':'1k / 1%','R21':'1k / 1%','R24':'2k2 / 1%','R37':'22R / 5%','R38':'22R / 5%'}[ref])
   if ref=='J1':prop(s,'Value','TYPE-C-31-M-12');prop(s,'Datasheet','https://www.lcsc.com/datasheet/C165948.pdf')
   if ref=='D1':prop(s,'Value','SRV05-4.TCT');prop(s,'Datasheet','https://www.semtech.com/uploads/documents/srv05-4.pdf')
  if ref in {'R2','R8','R18','R35','R36'}:
   vals={'R2':('2k2 / 1%','0402WGF2201TCE','C25879'),'R8':('10k / 1%','0402WGF1002TCE','C25744'),'R18':('100k / 1%','0402WGF1003TCE','C25741'),'R35':('100k / 1%','0402WGF1003TCE','C25741'),'R36':('100k / 1%','0402WGF1003TCE','C25741')}
   value,mpn,code=vals[ref]
   for k,v in [('Value',value),('MPN',mpn),('LCSC',code),('Footprint','Resistor_SMD:R_0402_1005Metric')]:prop(s,k,v)
# New series ADC lower legs.
series_lower(docs['regulator.kicad_sch'],'R18','R19',231.14)
series_lower(docs['usb.kicad_sch'],'R35','R39',241.30)
series_lower(docs['usb.kicad_sch'],'R36','R40',241.30)
# Put child-sheet regulator port labels below extended ADC chain.
d=docs['regulator.kicad_sch']
for n in children(d,'hierarchical_label')+children(d,'label'):
 if n[1] in {'VBAT_ADC','BUCK_EN'} and abs(xy(n)[1]-243.84)<.01:move(n,0,10.16)
for w in children(d,'wire'):
 pp=children(child(w,'pts'),'xy')
 if all(abs(float(p[2])-243.84)<.01 for p in pp):
  for p in pp:p[2]=f(254.)
# New VBUS cap: explicit bypass connection via same reviewed power glyph topology.
d=docs['power.kicad_sch'];clone(d,'C1','C7','1u / 25V','CL05A105KA5NQNC','C52923','Capacitor_SMD:C_0402_1005Metric',(66.04,111.76))
# New amplifier bulk cap. Move existing gate bypass to align the two capacitor rows.
a=docs['audio.kicad_sch'];c23=find(a,'C23');move(c23,50.8,0)
for p,q in [((25.4,227.33),(25.4,219.71)),((25.4,234.95),(25.4,242.57))]:
 w=getwire(a,p,q)
 for pt in children(child(w,'pts'),'xy'):pt[1]=f(float(pt[1])+50.8)
 for s in children(a,'symbol'):
  if rf(s).startswith('#PWR') and xy(s)==q:move(s,50.8,0)
clone(a,'C21','C8','22u / 25V','CL21A226MAQNNNE','C45783','Capacitor_SMD:C_0805_2012Metric',(45.72,231.14))
# Clone rail glyphs and short actual wires for new bypass capacitors.
maxp=max(int(rf(s)[4:]) for d in docs.values() for s in children(d,'symbol') if rf(s).startswith('#PWR'))
for d,template,capref,net in [(docs['power.kicad_sch'],'C1','C7','VBUS'),(a,'C21','C8','VSYS')]:
 c=find(d,capref);cx,cy=xy(c)
 for pin,dy,n in [('1',-3.81,net),('2',3.81,'GND')]:
  p=(cx,round(cy+dy,5));q=(cx,round(p[1]+(-7.62 if pin=='1' else 7.62),5));wire(d,p,q)
  if n=='VSYS':
   t=copy.deepcopy(next(k for k in children(d,'global_label') if k[1]=='VSYS' and abs(xy(k)[0]-45.72)<.01));ox,oy=xy(t);move(t,q[0]-ox,q[1]-oy);child(t,'uuid')[1]=fresh();d.append(t)
  else:
   t=next(s for dd in docs.values() for s in children(dd,'symbol') if child(s,'lib_id')[1]=='power:'+n);maxp+=1
   z=copy.deepcopy(t);ox,oy=xy(z);move(z,q[0]-ox,q[1]-oy);child(z,'uuid')[1]=fresh();prop(z,'Reference','#PWR'+str(maxp));
   for pi in children(z,'pin'):child(pi,'uuid')[1]=fresh()
   destpath=str(child(child(child(c,'instances'),'project'),'path')[1])
   for project in children(child(z,'instances'),'project'):
    for path in children(project,'path'):path[1]=destpath;child(path,'reference')[1]='#PWR'+str(maxp)
   d.append(z)
# Concise sheet notes match new values; detailed qualification belongs in docs.
for d in docs.values():
 for t in children(d,'text'):
  text=str(t[1]);text=text.replace('ISET=2.94k: about 303 mA; USB input starts at 100 mA.','ISET=2.94k: about 303 mA; USB input starts at 100 mA.')
  if text.startswith('Gain = 3 dB'):text='Gain = 3 dB (100k to VSYS); SD high selects LEFT. R21/R24 bound SD high and shutdown levels.\nEnable only after valid clocks and fresh samples; mute on underrun or disconnect.\nSpeaker outputs switch. Probe differentially; neither terminal is ground.'
  if text.startswith('S1 switches'):text='S1 switches 3.3 V; charging stays active. UVLO is a backup near 3.08 V SYS.\nFirmware stops at 3.65 V indicated battery; qualify ADC error and transient response.\nC5+C6: at least 10.4 uF effective over bias/temperature. Keep VOUT/GND connections short.'
  if text.startswith('Each CC'):text='Each CC has a 5.1k Rd; both ADC lower legs are 100k + 100k. Use calibrated 0 dB readings.\nStart at USB100; USB500 requires stable supported Rp or explicit USB permission.\nD1 protects data, CC and VBUS. Keep its ground return short.'
  t[1]=text
for name,d in docs.items():
 assert old[name]<=uids(d),(name,'old UUID deleted')
 for s in children(d,'symbol'):
  ref=rf(s)
  if ref in oldpaths:assert str(child(child(child(s,'instances'),'project'),'path')[1])==oldpaths[ref],ref
 (hw/name).write_text(dump(d)+'\n')
(r/'review/inventory-eco-uuid-preservation.json').write_text(json.dumps({name:dict(previous=len(old[name]),current=len(uids(d)),all_previous_preserved=True) for name,d in docs.items()},indent=2)+'\n')

# Keep final project-local HRO footprint name.
f=hw/'usb.kicad_sch';f.write_text(f.read_text().replace('Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12','CalSource:USB_C_Receptacle_HRO_TYPE-C-31-M-12'))

# Retained precision values also carry literal procurement codes.
for filename,ref,code in [('power.kicad_sch','R1','C22909'),('regulator.kicad_sch','R10','C23203')]:
 path=hw/filename;d=parse(path.read_text());prop(find(d,ref),'LCSC',code);path.write_text(dump(d)+'\n')
