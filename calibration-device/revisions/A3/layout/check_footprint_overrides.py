#!/usr/bin/env python3
"""Disposition of the two native library-mismatch warnings; compare manufacturing overrides."""
from pathlib import Path
import os,sys,json,math,hashlib
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'generator'))
from sexpr import *
p=Path(os.environ.get('A3_BOARD',str(root/'hardware/cal-source-a3.kicad_pcb')));b=parse(p.read_text());reports=[]
def numberfield(q,k,default=0):
 x=child(q,k);return float(x[1])if x else default
for ref,libname in [('J1','USB_C_GCT_USB4110_rounded_GND'),('U1','ESP32-C3-MINI-1')]:
 f=next(f for f in children(b,'footprint')if next(x[2]for x in children(f,'property')if x[1]=='Reference')==ref);o=parse((root/'hardware/CalSource.pretty'/(libname+'.kicad_mod')).read_text());back=child(f,'layer')[1]=='B.Cu';at=child(f,'at');fx,fy=map(float,at[1:3]);angle=math.radians(float(at[3])if len(at)>3 else 0)
 changes=[];aliases=[]
 def key(q,flip=False):
  a=child(q,'at');return(str(q[1]),round(float(a[1]),6),round(-float(a[2])if flip else float(a[2]),6))
 originals={key(q,back):q for q in children(o,'pad')}
 for q in children(f,'pad'):
  qq=originals[key(q)]
  for k in ['solder_mask_margin','solder_paste_margin','solder_paste_margin_ratio','clearance','thermal_gap','thermal_bridge_width']:
   assert numberfield(q,k)==numberfield(qq,k),(ref,q[1],k)
  actual=numberfield(q,'zone_connect',0);expected=numberfield(qq,'zone_connect',0)
  if actual!=expected:
   assert actual==2 and child(q,'net')[-1]=='GND',(ref,q[1],'unexpected zone override')
   changes.append(dict(pin=str(q[1]),local_xy=list(key(q)[1:]),change='inherited -> solid GND zone connection'))
  aa=sorted(str(v)for v in child(q,'layers')[1:]);ee=sorted(('B.'+str(v)[2:]if str(v).startswith('F.')else'F.'+str(v)[2:]if str(v).startswith('B.')else str(v))for v in child(qq,'layers')[1:])if back else sorted(map(str,child(qq,'layers')[1:]))
  if aa!=ee:
   assert q[2]=='np_thru_hole'and 'F&B.Cu'in ee and '*.Cu'in aa,(ref,q[1],aa,ee)
   assert float(child(q,'size')[1])==float(child(q,'drill')[1])==.65
   aliases.append(dict(local_xy=list(key(q)[1:]),source=ee,board=aa,note='Full-depth unplated0.65mm drill with zero copper annulus; Rust expanded outer-layer alias.'))
 for k in ['solder_mask_margin','solder_paste_margin','solder_paste_margin_ratio','clearance']:assert numberfield(f,k)==numberfield(o,k),(ref,k)
 oz=children(o,'zone');fz=children(f,'zone');assert len(oz)==len(fz)
 for a,z in zip(oz,fz):
  expected=[]
  for v in children(child(child(a,'polygon'),'pts'),'xy'):
   x,y=map(float,v[1:3]);y=-y if back else y;expected.append((round(fx+x*math.cos(angle)+y*math.sin(angle),6),round(fy-x*math.sin(angle)+y*math.cos(angle),6)))
  actual=[tuple(round(float(vv),6)for vv in v[1:3])for v in children(child(child(z,'polygon'),'pts'),'xy')]
  assert sorted(actual)==sorted(expected),(ref,'keepout polygon changed')
  assert child(a,'keepout')==child(z,'keepout'),(ref,'keepout restrictions changed')
  assert set(child(z,'layers')[1:])=={'F.Cu','In1.Cu','In2.Cu','B.Cu'}
 source_silk=[q for q in o if isinstance(q,list)and q and str(q[0]).startswith('fp_')and child(q,'layer')and child(q,'layer')[1]=='F.SilkS']
 board_silk=[q for q in f if isinstance(q,list)and q and str(q[0]).startswith('fp_')and child(q,'layer')and child(q,'layer')[1]=='B.SilkS']
 if ref=='U1':assert len(source_silk)==12 and len(board_silk)==0
 reports.append(dict(ref=ref,library=libname,solid_ground_overrides=changes,npth_layer_aliases=aliases,mask_paste_clearance_and_thermal_margins_unchanged=True,keepout_geometry_and_restrictions_unchanged=True,silkscreen_change='Removed all12 module-outline silk lines, including off-board antenna graphics; board-level U1 reference/pin1 marker replace them.'if ref=='U1'else'Library silkscreen retained.',warning_disposition='Intentional instance-only fabrication/print overrides. Complete pad and custom-polygon geometry separately passes library proof.'))
print(json.dumps(dict(passed=True,board_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),warnings=reports),indent=2))
