import sys,json,math,hashlib
from pathlib import Path
import pcbnew
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'generator'))
from sexpr import parse,children,child
source=Path(sys.argv[1]);native=Path(sys.argv[2]);doc=parse(source.read_text());board=pcbnew.LoadBoard(str(native))
assert board is not None
fps={f.GetReference():f for f in board.GetFootprints()};bad=[];pads=0;fields=0
layer_names={str(v[1]) for v in child(doc,'layers')[1:] if isinstance(v,list)}
for sf in children(doc,'footprint'):
 ref=str(next(v[2]for v in children(sf,'property')if v[1]=='Reference'));f=fps[ref]
 assert len(list(f.Pads()))==len(children(sf,'pad')),ref
 at=child(sf,'at');fx,fy=map(float,at[1:3]);ang=math.radians(float(at[3])if len(at)>3 else 0)
 native_pads=list(f.Pads());used=set()
 for sp in children(sf,'pad'):
  pa=child(sp,'at');px,py=map(float,pa[1:3]);x=fx+px*math.cos(ang)+py*math.sin(ang);y=fy-px*math.sin(ang)+py*math.cos(ang)
  candidates=[(math.hypot(pcbnew.ToMM(p.GetPosition().x)-x,pcbnew.ToMM(p.GetPosition().y)-y),i,p)for i,p in enumerate(native_pads)if i not in used and p.GetNumber()==str(sp[1])]
  if not candidates:bad.append(dict(ref=ref,pad=str(sp[1]),reason='missing'));continue
  dist,i,np=min(candidates,key=lambda q:q[0]);used.add(i);sz=list(map(float,child(sp,'size')[1:3]));ns=[pcbnew.ToMM(np.GetSize().x),pcbnew.ToMM(np.GetSize().y)];sn=child(sp,'net');net=str(sn[-1])if sn else''
  if dist>2e-6 or max(abs(a-b)for a,b in zip(sz,ns))>2e-6 or net!=np.GetNetname():bad.append(dict(ref=ref,pad=str(sp[1]),position_error_mm=dist,source_size=sz,native_size=ns,source_net=net,native_net=np.GetNetname()))
  pads+=1
 for name,item in [('Reference',f.Reference()),('Value',f.Value())]:
  prop=next(v for v in children(sf,'property')if v[1]==name);hide=child(prop,'hide');effects=child(prop,'effects');oldhide=(child(effects,'hide')if effects else None)
  hidden=(hide is not None and(len(hide)==1 or hide[1]=='yes'))or(oldhide is not None and(len(oldhide)==1 or oldhide[1]=='yes'))or(bool(effects)and'hide'in effects)
  if item.IsVisible()==hidden:bad.append(dict(ref=ref,field=name,source_hidden=hidden,native_visible=item.IsVisible()))
  fields+=1
track_count=len(list(board.GetTracks()));expected_tracks=sum(len(children(doc,k))for k in ['segment','via','arc'])
assert len(fps)==len(children(doc,'footprint'))==95
assert track_count==expected_tracks,(track_count,expected_tracks)
r={'passed':not bad,'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'native_sha256':hashlib.sha256(native.read_bytes()).hexdigest(),'native_kicad':pcbnew.GetBuildVersion(),'footprints':len(fps),'physical_pads':pads,'copper_items':track_count,'reference_value_visibility_checks':fields,'problems':bad,'scope':'Independent native in-memory parse: all physical pad positions/sizes/nets; footprint/pad/track counts; visible Reference/Value fields. Full primitive geometry is additionally checked in the physical AST comparison.'}
Path(sys.argv[3]).write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2)[:6000]);assert not bad
