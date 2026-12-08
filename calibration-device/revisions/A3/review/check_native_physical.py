import sys,re,json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'generator'))
from sexpr import parse as parse_sexpr,children

def parse(path):return parse_sexpr(Path(path).read_text())
DROP={'covering','plugging','capping','filling','duplicate_pad_numbers_are_jumpers','jumper_pad_groups','spec_frequency','dielectric_model','knockout','filled_areas_thickness','net_name','pngdpi','pngantialias'}
def norm(x,netmap):
 if not isinstance(x,list):
  if re.fullmatch(r'-?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?',str(x)):return round(float(x),12)
  return x
 if x and x[0] in DROP:return None
 if x and x[0]=='net':return ['net',netmap.get(x[1],x[-1])]
 if x and x[0]=='tenting':return ['tenting',*sorted(str(v[0] if isinstance(v,list) else v) for v in x[1:] if not isinstance(v,list) or v[1]=='yes')]
 out=[v for t in x if (v:=norm(t,netmap)) is not None]
 if x and x[0]=='setup':out=[out[0],*sorted(out[1:],key=lambda v:json.dumps(v))]
 return out
physical={'layers','general','setup','footprint','via','segment','arc','zone','gr_line','gr_arc','gr_rect','gr_circle','gr_poly','gr_text','gr_text_box','dimension'}
def records(b):
 nm={v[1]:v[2] for v in children(b,'net') if len(v)>2}
 return [norm(v,nm) for v in b if isinstance(v,list) and v[0] in physical]
def diff(a,b,path=''):
 if isinstance(a,list) and isinstance(b,list):
  if len(a)!=len(b):print('length',path,len(a),len(b));return True
  for i,(x,y) in enumerate(zip(a,b)):
   if diff(x,y,path+'/'+str(i)):return True
 elif a!=b:print('DIFF',path,repr(a),repr(b));return True
 return False
if __name__=='__main__':
 source=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'hardware/cal-source-a3.kicad_pcb'
 native=Path(sys.argv[2]) if len(sys.argv)>2 else ROOT/'review/native9/cal-source-a3.kicad_pcb'
 output=Path(sys.argv[3]) if len(sys.argv)>3 else ROOT/'review/parent-native-physical.json'
 sa,sb=parse(source),parse(native)
 disabled=[]
 def inspect(node):
  if not isinstance(node,list):return
  if node and node[0]in {'covering','plugging'}:
   assert all(isinstance(v,list)and v[1]=='no'for v in node[1:]),node
   disabled.append(node)
  elif node and node[0]in {'capping','filling','duplicate_pad_numbers_are_jumpers'}:
   assert node[1]=='no',node
  elif node and node[0]=='knockout':raise AssertionError('Do not drop active knockout geometry')
  elif node and node[0]=='filled_areas_thickness':raise AssertionError('Check fill-width semantics before normalization')
  for value in node:inspect(value)
 inspect(sa)
 a,b=records(sa),records(sb);passed=not diff(a,b)
 report=dict(passed=passed,source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),native_sha256=hashlib.sha256(native.read_bytes()).hexdigest(),physical_records=len(a),native_physical_records=len(b),normalizations=sorted(DROP),dropped_process_flags_verified_disabled=True,scope='All physical AST records, including complete pad primitives, tracks, vias, filled copper, text visibility and stackup. Native9 drops PNG export options and unsupported process metadata; active process/knockout differences are rejected.')
 output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2));assert passed
