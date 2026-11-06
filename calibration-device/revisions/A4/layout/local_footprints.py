#!/usr/bin/env python3
"""A4 footprints. Manufacturer pad dimensions are kept explicit for review."""
from pathlib import Path
import sys,shutil,os
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'generator'))
from sexpr import A,parse,dump,child,children
root=Path(__file__).resolve().parents[1];out=Path(os.environ.get('A4_FOOTPRINT_LIBRARY',str(root/'hardware/CalSource.pretty')));out.mkdir(parents=True,exist_ok=True)
def base(n,d):return parse(f'(footprint "{n}" (version 20241229)(generator "cal-source-a4")(layer "F.Cu")(descr "{d}")(attr smd)(property "Reference" "REF**"(at 0 -2.2)(layer "F.SilkS")(effects(font(size .8 .8)(thickness .15))))(property "Value" "{n}"(at 0 2.2)(layer "F.Fab")(effects(font(size .8 .8)(thickness .15)))))')
def rect(b,a,z,l,w=.05):b.append(parse(f'(fp_rect(start {a[0]} {a[1]})(end {z[0]} {z[1]})(stroke(width {w})(type default))(fill none)(layer "{l}"))'))
def pad(b,n,x,y,w,h,paste=True,rr=.0):b.append(parse(f'(pad "{n}" smd '+('roundrect'if rr else'rect')+f'(at {x} {y})(size {w} {h})(layers "F.Cu" "F.Mask"'+(' "F.Paste"'if paste else'')+')'+(f'(roundrect_rratio {rr})'if rr else'')+')'))
def npth(b,x,y,d):b.append(parse(f'(pad "" np_thru_hole circle(at {x} {y})(size {d} {d})(drill {d})(layers "*.Cu" "*.Mask"))'))
def reviewed_overrides(b,n):
 if n not in ['ESP32-C3-MINI-1','USB_C_GCT_USB4110_rounded_GND','USB_C_Receptacle_HRO_TYPE-C-31-M-12']:return
 ground=({'1','2','11','14',*[str(v)for v in range(36,49)],'50','51','52','53'}
         if n=='ESP32-C3-MINI-1'else{'A1','A12','B1','B12','S1'})
 count=0
 for p in children(b,'pad'):
  if n=='USB_C_Receptacle_HRO_TYPE-C-31-M-12'and p[1]in ['A1','A12','B1','B12']:
   # Retain the manufactured0.65mm locator fit: capsule corners give ~0.233mm
   # clearance while preserving the primary land centres and full envelopes.
   p[3]=A('roundrect');z=child(p,'roundrect_rratio')
   if z:z[1]=A('0.5')
   else:p.append([A('roundrect_rratio'),A('0.5')])
  if p[1]in ground:
   z=child(p,'zone_connect')
   if z is None:p.append([A('zone_connect'),A('2')])
   else:z[1]=A('2')
   count+=1
  if p[2]=='np_thru_hole'and n=='USB_C_GCT_USB4110_rounded_GND':
   child(p,'layers')[1:]=['*.Cu','*.Mask']
 assert count==(21 if n=='ESP32-C3-MINI-1'else 8),(n,count)
 if n=='USB_C_Receptacle_HRO_TYPE-C-31-M-12':
  for g in children(b,'fp_line'):
   if child(g,'layer')[1]=='F.CrtYd':
    for key in ['start','end']:
     a=child(g,key)
     if a and abs(float(a[2])+5.27)<1e-6:a[2]=A('-4.5')
 if n=='ESP32-C3-MINI-1':
  b[:]=[v for v in b if not(isinstance(v,list)and v and v[0]=='fp_line'and child(v,'layer')and child(v,'layer')[1]=='F.SilkS')]
  # This A4 library is for the four-layer board, matching its placed rule area.
  for z in children(b,'zone'):
   assert child(z,'keepout') is not None
   child(z,'layers')[1:]=['F.Cu','In1.Cu','In2.Cu','B.Cu']
def save(b,n):
 reviewed_overrides(b,n)
 (out/(n+'.kicad_mod')).write_text(dump(b)+'\n')
# Espressif's own53-pin footprint; retain all nine pin49 lands and exact chamfer.
n='ESP32-C3-MINI-1';b=parse((root/'layout/datasheets/espressif-c3.kicad_mod').read_text());child(b,'version')[1]=A('20241229')
for v in list(b):
 if isinstance(v,list)and v and v[0]=='fp_text'and v[1]in['reference','value']:
  b.remove(v);k='Reference'if v[1]=='reference'else'Value';b.append([A('property'),k,v[2],*v[3:]])
 elif isinstance(v,list)and v and v[0]=='fp_text'and v[1]=='user'and v[2]=='Antenna Area':child(v,'layer')[1]='F.Fab'
save(b,n)
# TI DRL0008A:0.67x0.30 lands,1.48column spacing,.5pitch,R.05.
n='SOT-583_TI_DRL';b=parse(Path('/usr/share/kicad/footprints/Package_TO_SOT_SMD.pretty/SOT-583-8.kicad_mod').read_text());b[1]=n;child(b,'descr')[1]='TI DRL0008A land pattern, TPS631000; pads 0.67x0.30, centers +/-0.74, pitch0.50, R0.05.'
for v in children(b,'pad'):child(v,'roundrect_rratio')[1]=A(str(.05/.3))
save(b,n)
# BQ24072T RGT0016C; no via-in-paste holes, thermal stitch outside EP.
n='VQFN-16_TI_RGT';b=base(n,'TI RGT0016C land/stencil:0.60x0.24 peripheral at1.4mm;1.68EP;1.55paste aperture.')
for i in range(4):
 pad(b,i+1,-1.4,-.75+i*.5,.6,.24,True,.05/.24)
 pad(b,i+5,-.75+i*.5,1.4,.24,.6,True,.05/.24)
 pad(b,i+9,1.4,.75-i*.5,.6,.24,True,.05/.24)
 pad(b,i+13,.75-i*.5,-1.4,.24,.6,True,.05/.24)
pad(b,17,0,0,1.68,1.68,False)
b.append(parse('(pad "" smd rect(at 0 0)(size 1.55 1.55)(layers "F.Paste"))'))
rect(b,(-1.5,-1.5),(1.5,1.5),'F.Fab');rect(b,(-1.95,-1.95),(1.95,1.95),'F.CrtYd');save(b,n)
# ADI 90-0031 revC, T1633+4 exact copper. PasteEP1.10square =80% area.
n='MAX98357A_T1633';b=base(n,'ADI90-0031revC:0.80x0.30lands,2.85row centers,pitch0.50,EP1.23;EPpaste1.10square80percent.')
for i in range(4):
 pad(b,i+1,-1.425,-.75+i*.5,.8,.3)
 pad(b,i+5,-.75+i*.5,1.425,.3,.8)
 pad(b,i+9,1.425,.75-i*.5,.8,.3)
 pad(b,i+13,.75-i*.5,-1.425,.3,.8)
pad(b,17,0,0,1.23,1.23,False)
b.append(parse('(pad "" smd rect(at 0 0)(size 1.10 1.10)(layers "F.Paste"))'))
rect(b,(-1.5,-1.5),(1.5,1.5),'F.Fab');rect(b,(-2.1,-2.1),(2.1,2.1),'F.CrtYd');save(b,n)
# GCT USB4110: keepcenters/envelope/NPTHunchanged; pill-endedfourGNDlands clearlocatorholes.
n='USB_C_GCT_USB4110_rounded_GND';b=parse(Path('/usr/share/kicad/footprints/Connector_USB.pretty/USB_C_Receptacle_GCT_USB4110.kicad_mod').read_text());b[1]=n;child(b,'descr')[1]='GCTUSB4110-GF-A primarylandpattern;A1/A12/B1/B12cornerGNDroundrectradius0.30instead0.15 for>=0.20NPTHclearance,centers/outlines/locatorsunchanged.'
for p in children(b,'pad'):
 if p[1]in['A1','A12','B1','B12']:child(p,'roundrect_rratio')[1]=A('0.5')
save(b,n)
# HRO TYPE-C-31-M-12: primary-drawing geometry already manufactured on controller E7.
# The system-library version has stale1.2mm front slots and a different pin-row offset.
# Keep the exact stock basename so supplier-toolkit rotation rules can match it.
n='USB_C_Receptacle_HRO_TYPE-C-31-M-12'
b=parse((root/'layout/datasheets/hro-manufactured-e7.kicad_mod').read_text())
child(b,'descr')[1]='HRO TYPE-C-31-M-12 C165948; manufactured E7 land geometry verified against primary2020-12-08 drawing: signal lands0.30x1.14 rowY-3.67, front slots0.6x1.4, rear0.6x1.7; solid GND.'
save(b,n)
# Murata terminals0.6+/-0.2 x2.0+/-0.2 on2.5+/-0.2body; standard1008 lands cover tolerance.
n='DFE252012P';b=parse(Path('/usr/share/kicad/footprints/Inductor_SMD.pretty/L_1008_2520Metric.kicad_mod').read_text());b[1]=n;child(b,'descr')[1]='Murata DFE252012P-1R0M=P2 2.5x2.0x1.2max; IPC1008 lands1.25x2.20 at+/-1.075; terminal drawing0.6+/-0.2.'
save(b,n)
# G-Switch drawing2023-02-01 revA0, component top view pins above body, actuator+Y.
n='MK-12C02-G025';b=base(n,'G-Switch MK-12C02-G025 revA0: common2; three0.7x1.5signal pads, four1.0x0.8shell pads, two0.9NPTH. Actuator+Y.')
for i,x in [(1,-2.25),(2,.75),(3,2.25)]:pad(b,i,x,-1.75,.7,1.5)
for x in [-3.65,3.65]:
 for y in [-1.1,1.1]:pad(b,'MP',x,y,1,.8)
for x in [-1.5,1.5]:npth(b,x,0,.9)
rect(b,(-3.3,-1.375),(3.3,1.375),'F.Fab');rect(b,(-1.55,1.375),(1.55,3.875),'F.Fab');rect(b,(-4.4,-2.8),(4.4,4.15),'F.CrtYd');save(b,n)
# XKB top-view circuit A/B are common, C/D common; selected heightA=1.5mm.
n='TS-1187A-B-A-B';b=base(n,'XKB TS1187A: pads1=A/B upper row; pads2=C/D lower row.1x0.75 atx+/-3,y+/-1.875. Body5.1square,heightA1.5.')
for num,y in [(1,-1.875),(2,1.875)]:
 for x in [-3,3]:pad(b,num,x,y,1,.75)
rect(b,(-2.55,-2.55),(2.55,2.55),'F.Fab');rect(b,(-3.8,-2.85),(3.8,2.85),'F.CrtYd');save(b,n)
n='NTC_2Wire_Pads';b=base(n,'Two hand-soldered cell thermistor leads;1=NTC_NODE,2=GND. No sensor body on PCB.');b[:]=[v for v in b if not(isinstance(v,list)and v and v[0]=='attr')];b.append(parse('(attr exclude_from_pos_files)'));pad(b,1,-1.25,0,1.5,1.5,False);pad(b,2,1.25,0,1.5,1.5,False);rect(b,(-2.25,-1),(2.25,1),'F.CrtYd');save(b,n)
n='AS01508MR_CaseMounted_2Wire';b=parse((root.parent/'A2/hardware/CalSource.pretty'/f'{n}.kicad_mod').read_text())
for q in children(b,'pad'):child(q,'at')[2]=A('-1'if q[1]=='1'else'1')
child(b,'descr')[1]='PUIAS01508MR-6-Rcase-mounted;twohandwirelands;A4+upperleft/−lowerleftafterB180placement. NoSMTspeakerbody.'
save(b,n)
# Resolver for pcbr init. It is disposable and stays outside the git checkout.
fp=Path('/root/workspace/.calibration-routing-a4/fp-root');fp.mkdir(parents=True,exist_ok=True)
for p in Path('/usr/share/kicad/footprints').glob('*.pretty'):
 t=fp/p.name
 if not t.exists():t.symlink_to(p)
t=fp/'CalSource.pretty'
if not t.exists():t.symlink_to(out)
print('Generated',len(list(out.glob('*.kicad_mod'))),'local footprints; resolver',fp)
