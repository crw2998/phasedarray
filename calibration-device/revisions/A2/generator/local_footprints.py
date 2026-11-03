#!/usr/bin/env python3
"""Project-local packages based on primary drawings; regenerate before PCB init."""
from pathlib import Path
import shutil,sys
from sexpr import A,parse,dump,child,children
root=Path(__file__).resolve().parents[1];out=root/'hardware/CalSource.pretty';out.mkdir(exist_ok=True)
def base(name,descr):
 return parse(f'(footprint "{name}" (version 20241229) (generator "cal-source-a2") (layer "F.Cu") (descr "{descr}") (attr smd) (property "Reference" "REF**" (at 0 -2.2) (layer "F.SilkS") (effects(font(size .8 .8)(thickness .15)))) (property "Value" "{name}" (at 0 2.2) (layer "F.Fab") (effects(font(size .8 .8)(thickness .15)))))')
def rect(b,a,z,layer):b.append(parse(f'(fp_rect(start {a[0]} {a[1]})(end {z[0]} {z[1]})(stroke(width .05)(type default))(fill none)(layer "{layer}"))'))
def pad(b,n,x,y,w,h,paste=True):b.append(parse(f'(pad "{n}" smd rect(at {x} {y})(size {w} {h})(layers "F.Cu" "F.Mask"'+(' "F.Paste"'if paste else'')+'))'))
def save(b,name):(out/(name+'.kicad_mod')).write_text(dump(b)+'\n')
name='FC2QFN-10_2x2mm_P0.5mm';b=base(name,'ADI 90-100123B land pattern, top view; package 21-100376B; MAX98360AEFB+T')
lands=[(1,-.975,-.5,.75,.25),(2,-.775,0,1.15,.25),(3,-.975,.5,.75,.25),(4,-.25,.925,.25,.85),(5,.25,.775,.25,1.15),(6,.975,.5,.75,.25),(7,.975,0,.75,.25),(8,.975,-.5,.75,.25),(9,.25,-.975,.25,.75),(10,-.25,-.975,.25,.75)]
for v in lands:pad(b,*v)
rect(b,(-1,-1),(1,1),'F.Fab');rect(b,(-1.6,-1.6),(1.6,1.6),'F.CrtYd');b.append(parse('(fp_circle(center -1.65 -.8)(end -1.5 -.8)(stroke(width .15)(type default))(fill none)(layer "F.SilkS"))'));save(b,name)
name='WSON-10-1EP_TI_DSK';b=parse(Path('/usr/share/kicad/footprints/Package_SON.pretty/WSON-10-1EP_2.5x2.5mm_P0.5mm_EP1.2x2mm.kicad_mod').read_text());b[1]=name;child(b,'descr')[1]='TI DSK0010A, TPS63900 primary land example: 0.6x0.25 lands at +/-1.15, EP1.2x2.0; no via-in-pad'
for land in children(b,'pad'):
 if str(land[1]).isdigit() and int(land[1])<=10:
  at=child(land,'at');at[1]=A('-1.15' if float(at[1])<0 else '1.15');size=child(land,'size');size[1:]=[A('0.6'),A('0.25')];child(land,'roundrect_rratio')[1]=A('0.2')
save(b,name)
name='AS01508MR_CaseMounted_2Wire';b=base(name,'PUI AS01508MR-6-R, case-mounted at Z=3.7mm; PCB lands connect two short flexible wires. No SMT speaker body.');b[:]=[v for v in b if not(isinstance(v,list)and v and v[0]=='attr')];b.append(parse('(attr exclude_from_pos_files)'))
pad(b,1,12.5,1,1.5,1.5,False);pad(b,2,12.5,-1,1.5,1.5,False)
b.append(parse('(fp_circle(center 0 0)(end 7.5 0)(stroke(width .1)(type default))(fill none)(layer "F.Fab"))'))
rect(b,(11.5,-2),(13.5,2),'F.CrtYd')
save(b,name)
libs=['Battery','Button_Switch_SMD','Capacitor_SMD','Capacitor_Tantalum_SMD','Crystal','Inductor_SMD','Package_TO_SOT_SMD','RF_Module','Resistor_SMD','TestPoint']
table='(fp_lib_table (version 7) (lib (name \"CalSource\") (type \"KiCad\") (uri \"${KIPRJMOD}/CalSource.pretty\") (options \"\") (descr \"A2 verified local footprints\"))'
for lib in libs: table+=f'(lib(name \"{lib}\")(type \"KiCad\")(uri \"/usr/share/kicad/footprints/{lib}.pretty\")(options \"\")(descr \"\"))'
(root/'hardware/fp-lib-table').write_text(table+')\n')
fp=root/'review/fp-root';fp.mkdir(exist_ok=True)
for p in Path('/usr/share/kicad/footprints').glob('*.pretty'):
 t=fp/p.name
 if not t.exists():t.symlink_to(p)
t=fp/'CalSource.pretty'
if not t.exists():t.symlink_to(out)
print('Local footprints and temporary stock library resolver ready')
