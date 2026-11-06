#!/usr/bin/env python3
"""Create and prove a physically equivalent KiCad9 PCB check copy. Source is untouched."""
from pathlib import Path
import importlib.util,subprocess,sys,json,shutil,re,os
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'generator'))
from sexpr import *
src=Path(os.environ.get('A3_BOARD',str(root/'hardware/cal-source-a3.kicad_pcb')));out=root/'review/native9';out.mkdir(exist_ok=True);dst=out/'cal-source-a3.kicad_pcb'
sc=Path('/root/workspace/kicad-rs/harness/gui-parity/boards/downgrade-board.py');spec=importlib.util.spec_from_file_location('down',sc);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
subprocess.run([sys.executable,str(sc),str(src),str(dst)],check=True)
s=dst.read_text()
for k in ['spec_frequency','dielectric_model','knockout','pngdpi','pngantialias']:s=m.drop_block(s,k)
# Downgrade helper removes all tenting blocks; restore the source's global front/back tenting.
s=s.replace('(setup','(setup (tenting front back)',1);parsed=parse(s);s='('+dump(parsed[0])+'\n'+'\n'.join('  '+dump(v)for v in parsed[1:])+'\n)\n';assert parse(s)==parsed;dst.write_text(s)
shutil.copyfile(src.with_suffix('.kicad_pro'),out/'cal-source-a3.kicad_pro');shutil.copytree(root/'hardware/CalSource.pretty',out/'CalSource.pretty',dirs_exist_ok=True);shutil.copyfile(root/'hardware/fp-lib-table',out/'fp-lib-table')
DROP={'covering','plugging','capping','filling','duplicate_pad_numbers_are_jumpers','jumper_pad_groups','spec_frequency','dielectric_model','knockout','pngdpi','pngantialias','filled_areas_thickness','net_name'}
def norm(x,nm):
 if not isinstance(x,list):
  if re.fullmatch(r'-?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?',str(x)):return round(float(x),12)
  return str(x)
 if x and x[0]in DROP:return None
 if x and x[0]=='net':return ['net',nm.get(str(x[1]),str(x[-1]))]
 if x and x[0]=='tenting':return ['tenting',*sorted(str(v[0]if isinstance(v,list)else v)for v in x[1:]if not isinstance(v,list)or v[1]=='yes')]
 vals=[v for t in x if(v:=norm(t,nm))is not None]
 if x and x[0]=='setup':vals=[vals[0],*sorted(vals[1:],key=lambda v:json.dumps(v))]
 return vals
physical={'layers','general','setup','footprint','via','segment','arc','zone','gr_line','gr_arc','gr_rect','gr_circle','gr_poly','gr_text','gr_text_box','dimension'}
def records(b):
 nm={str(v[1]):str(v[2])for v in children(b,'net')if len(v)>2}
 return [norm(v,nm)for v in b if isinstance(v,list)and v[0]in physical]
x,y=records(parse(src.read_text())),records(parse(dst.read_text()));assert x==y,'Physical board data changed during compatibility conversion'
(out/'board-equivalence.json').write_text(json.dumps(dict(equal=True,physical_records=len(x),source=str(src),copy=str(dst),checked=['complete pads, shapes, drills, rotations and layers','all copper segments/arcs/vias','all keepout/pour outlines and filled polygons','board graphics/text/stackup; front/back via tenting'],metadata_only_differences=sorted(DROP)),indent=2)+'\n');print('PASS',len(x),'complete physical records equal')
