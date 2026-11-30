"""Create portable previews from FreeCAD-exported meshes; no CAD edits."""
from pathlib import Path
import csv
import json
import math
import sys
from PIL import Image, ImageDraw, ImageFont
import numpy as np

from fixture_config import ROOT,OUT,P,G,LAYOUT

HTML='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Optimized __LAYOUT__ fixture v9 — one-piece frame</title><style>
body{margin:0;background:#edf1f5;color:#17212e;font:15px system-ui}header{padding:18px 24px;background:white;border-bottom:1px solid #cbd4df;display:flex;gap:24px;align-items:center;flex-wrap:wrap}h1{font-size:19px;margin:0}small{color:#536173}label{white-space:nowrap}button{border:1px solid #a4b1bf;background:white;border-radius:5px;padding:7px 12px;color:#17212e}canvas{display:block;width:100vw;height:calc(100vh - 135px);touch-action:none}footer{padding:10px 24px}#labels{position:absolute;pointer-events:none;inset:0}.label{position:absolute;background:#fffdf1;color:#513800;font-weight:700;padding:3px 7px;border-radius:4px;transform:translate(-50%,-50%)}
</style><header><div><h1>Optimized __LAYOUT__ fixture v9 — one-piece frame</h1><small>acoustic openings face up · towers printed integral with the frame · assembly or individual print orientations</small></div><label>View <select id="view"><option value="assembly">Assembled / operating orientation</option>__PRINT_OPTIONS__</select></label><label><input id="boards" type="checkbox" checked> Microphone boards</label><label><input id="controller" type="checkbox" checked> Controller carrier</label><label><input id="cables" type="checkbox" checked> Cable paths</label><label><input id="hardware" type="checkbox" checked> Hardware</label><label><input id="ports" type="checkbox" checked> Acoustic openings</label><button id="reset">Reset view</button><button id="top">Top view</button><button id="bottom">Underside</button><button id="side">Side view</button></header><div style="position:relative"><canvas id="c"></canvas><div id="labels"></div></div><footer id="footer">Drag to orbit · scroll to zoom. Acoustic holes face UP; MEMS and RJ45 bodies face DOWN. Dark frame underneath; orange: ideal cable paths, not boot shapes. Electronics and hardware simplified. Broad printed stops locate boards; two M2 screws thread into pilots in each tower. Acoustic calibration uses nominal coordinates as a starting estimate.</footer>
<script id="meshdata" type="application/json">__DATA__</script><script id="printdata" type="application/json">__PRINT_DATA__</script><script id="coorddata" type="application/json">__COORDS__</script><script>
const printdata=JSON.parse(document.querySelector('#printdata').textContent),data=JSON.parse(document.querySelector('#meshdata').textContent),coords=JSON.parse(document.querySelector('#coorddata').textContent),canvas=document.querySelector('#c'),gl=canvas.getContext('webgl');
if(!gl)throw Error('WebGL is required for the preview');
function shader(type,s){const a=gl.createShader(type);gl.shaderSource(a,s);gl.compileShader(a);if(!gl.getShaderParameter(a,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(a));return a}
const vs=shader(gl.VERTEX_SHADER,`attribute vec3 position;attribute vec3 normal;uniform vec3 color;uniform float yaw;uniform float pitch;uniform float scale;uniform float aspect;uniform vec3 target;varying vec3 lit;void main(){vec3 p=position-target;float x=cos(yaw)*p.x+sin(yaw)*p.y;float y=-sin(yaw)*p.x+cos(yaw)*p.y;float up=sin(pitch)*y+cos(pitch)*p.z;float depth=-cos(pitch)*y+sin(pitch)*p.z;gl_Position=vec4(x/(scale*aspect),up/scale,-depth/500.,1.);float shade=.40+.60*max(0.,dot(normalize(normal),normalize(vec3(.35,-.45,1.))));lit=color*shade;}`);
const fs=shader(gl.FRAGMENT_SHADER,`precision mediump float;varying vec3 lit;void main(){gl_FragColor=vec4(lit,1.);}`),prog=gl.createProgram();gl.attachShader(prog,vs);gl.attachShader(prog,fs);gl.linkProgram(prog);gl.useProgram(prog);
const loc={};for(const n of ['yaw','pitch','scale','aspect','color','target'])loc[n]=gl.getUniformLocation(prog,n);const pos=gl.getAttribLocation(prog,'position'),nor=gl.getAttribLocation(prog,'normal');gl.enableVertexAttribArray(pos);gl.enableVertexAttribArray(nor);gl.enable(gl.DEPTH_TEST);
function uploadMeshes(source){return Object.entries(source).map(([name,m])=>{const a=[];for(const f of m.faces){const p=f.map(i=>m.vertices[i]),u=p[1].map((v,i)=>v-p[0][i]),v=p[2].map((v,i)=>v-p[0][i]),n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]],l=Math.hypot(...n)||1;for(const q of p)a.push(...q,...n.map(v=>v/l))}const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(a),gl.STATIC_DRAW);return{name,b,count:a.length/6,color:m.color}})}
const assemblyModels=uploadMeshes(data),printModels=Object.fromEntries(Object.entries(printdata).map(([n,m])=>[n,uploadMeshes({[n]:m})]));let models=assemblyModels,printView=false,target=[0,0,-20];
const labs=coords.map(r=>{const e=document.createElement('div');e.className='label';e.textContent=r.station+' · '+r.controller_port;document.querySelector('#labels').append(e);return{r,e}});
let yaw=.65,pitch=.90,scale=165,drag=null;
function draw(){const w=canvas.clientWidth,h=canvas.clientHeight,d=window.devicePixelRatio||1;canvas.width=w*d;canvas.height=h*d;gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(.929,.945,.965,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.uniform1f(loc.yaw,yaw);gl.uniform1f(loc.pitch,pitch);gl.uniform1f(loc.scale,scale);gl.uniform1f(loc.aspect,w/h);gl.uniform3fv(loc.target,target);
for(const m of models){if(!document.querySelector('#hardware').checked&&(/^(Fastener_|Metal_)/.test(m.name)))continue;if(!document.querySelector('#cables').checked&&m.name.startsWith('Cable_route_'))continue;if(!document.querySelector('#controller').checked&&m.name.startsWith('Controller_'))continue;if(!document.querySelector('#boards').checked&&(/Microphone_board|Module_RJ45|MEMS_body/.test(m.name)))continue;gl.bindBuffer(gl.ARRAY_BUFFER,m.b);gl.vertexAttribPointer(pos,3,gl.FLOAT,false,24,0);gl.vertexAttribPointer(nor,3,gl.FLOAT,false,24,12);gl.uniform3fv(loc.color,m.color);gl.drawArrays(gl.TRIANGLES,0,m.count)}
for(const {r,e} of labs){e.style.display=!printView&&document.querySelector('#ports').checked?'block':'none';let x=Math.cos(yaw)*r.port_x_mm+Math.sin(yaw)*r.port_y_mm,y=-Math.sin(yaw)*r.port_x_mm+Math.cos(yaw)*r.port_y_mm,z=r.port_z_mm+20,up=Math.sin(pitch)*y+Math.cos(pitch)*z;e.style.left=(w/2+x*h/(2*scale))+'px';e.style.top=(h/2-up*h/(2*scale))+'px'}}
canvas.addEventListener('pointerdown',e=>{drag=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId)});canvas.addEventListener('pointerup',()=>drag=null);canvas.addEventListener('pointermove',e=>{if(!drag)return;yaw-=(e.clientX-drag[0])*.008;pitch=Math.max(-1.55,Math.min(1.57,pitch+(e.clientY-drag[1])*.008));drag=[e.clientX,e.clientY];draw()});canvas.addEventListener('wheel',e=>{e.preventDefault();scale=Math.max(8,Math.min(350,scale*Math.exp(e.deltaY*.001)));draw()},{passive:false});
document.querySelector('#reset').onclick=()=>setView();document.querySelector('#top').onclick=()=>{yaw=0;pitch=Math.PI/2;draw()};document.querySelector('#side').onclick=()=>{yaw=0;pitch=0;draw()};document.querySelector('#bottom').onclick=()=>{yaw=.65;pitch=-.9;scale=165;draw()};function setView(){const name=document.querySelector('#view').value;printView=name!=='assembly';models=printView?printModels[name]:assemblyModels;yaw=.65;pitch=.90;
if(printView){const v=printdata[name].vertices,lo=[0,1,2].map(i=>Math.min(...v.map(p=>p[i]))),hi=[0,1,2].map(i=>Math.max(...v.map(p=>p[i])));target=lo.map((x,i)=>(x+hi[i])/2);scale=Math.max(8,...hi.map((x,i)=>(x-lo[i])*.72+3));document.querySelector('#footer').textContent='Individual STL in its exported print orientation. Flat bottom at Z=0 goes on the bed. Drag to orbit; use Top view to inspect footprint.'}
else{target=[0,0,-20];scale=165;document.querySelector('#footer').textContent='Assembled operating pose: microphone acoustic openings point up. Microphone openings face up; component bodies face down. Supports and frame are underneath. Recalibrate after reassembly.'}draw()}
document.querySelector('#view').onchange=setView;for(const e of document.querySelectorAll('input'))e.onchange=draw;window.onresize=draw;setView();
</script></html>'''

def font(size):
    for name in ('DejaVuSans.ttf','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
                 'C:/Windows/Fonts/segoeui.ttf','/System/Library/Fonts/Supplemental/Arial.ttf'):
        try:return ImageFont.truetype(name,size)
        except OSError:pass
    try:return ImageFont.load_default(size=size)
    except TypeError:return ImageFont.load_default()

def render(meshes,coords,filename,boards=True,controller=True,yaw=.65,pitch=.90,title='Optimized '+LAYOUT+' fixture v9 / operating orientation'):
    W,H=1600,1250
    image=Image.new('RGB',(W,H),(237,241,246));draw=ImageDraw.Draw(image)
    def camera(p):
        x,y,z=p
        a=math.cos(yaw)*x+math.sin(yaw)*y
        b=-math.sin(yaw)*x+math.cos(yaw)*y
        return a,math.sin(pitch)*b+math.cos(pitch)*z,-math.cos(pitch)*b+math.sin(pitch)*z
    viewpoints=[camera(p) for name,m in meshes.items() for p in m['vertices']
        if (controller or not name.startswith('Controller_'))
        and (boards or not name.startswith(('Microphone_board','Module_RJ45','MEMS_body')))]
    lo=[min(p[i] for p in viewpoints) for i in (0,1)];hi=[max(p[i] for p in viewpoints) for i in (0,1)]
    scale=min((W-140)/max(hi[0]-lo[0],1),(H-300)/max(hi[1]-lo[1],1))
    center=[(a+b)/2 for a,b in zip(lo,hi)]
    def project(p):
        a,up,depth=camera(p)
        return W/2+(a-center[0])*scale,H/2+35-(up-center[1])*scale,depth
    tris=[]
    light=(.35,-.45,1)
    lightnorm=math.sqrt(sum(v*v for v in light))
    for name,m in meshes.items():
        if not controller and name.startswith('Controller_'):continue
        if not boards and name.startswith(('Microphone_board','Module_RJ45','MEMS_body')):continue
        projected=[project(p) for p in m['vertices']]
        for f in m['faces']:
            p=[m['vertices'][i] for i in f]
            u=[p[1][i]-p[0][i] for i in range(3)];v=[p[2][i]-p[0][i] for i in range(3)]
            normal=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
            norm=math.sqrt(sum(a*a for a in normal)) or 1
            shade=.4+.6*max(0,sum(a*b for a,b in zip(normal,light))/(norm*lightnorm))
            color=tuple(int(255*c*shade) for c in m['color'])
            q=[projected[i] for i in f]
            tris.append(([p[2] for p in q],[(p[0],p[1]) for p in q],color))
    # Resolve visibility per pixel. Sorting triangles by average depth can
    # incorrectly show the underside jack through the top PCB surface.
    pixels=np.full((H,W,3),(237,241,246),dtype=np.uint8)
    depth_buffer=np.full((H,W),-np.inf)
    for depths,p,c in tris:
        x0,y0=p[0];x1,y1=p[1];x2,y2=p[2]
        xmin=max(0,int(math.floor(min(x0,x1,x2))));xmax=min(W-1,int(math.ceil(max(x0,x1,x2))))
        ymin=max(0,int(math.floor(min(y0,y1,y2))));ymax=min(H-1,int(math.ceil(max(y0,y1,y2))))
        if xmin>xmax or ymin>ymax:continue
        denom=(y1-y2)*(x0-x2)+(x2-x1)*(y0-y2)
        if abs(denom)<1e-9:continue
        yy,xx=np.mgrid[ymin:ymax+1,xmin:xmax+1];xx=xx+.5;yy=yy+.5
        a=((y1-y2)*(xx-x2)+(x2-x1)*(yy-y2))/denom
        b=((y2-y0)*(xx-x2)+(x0-x2)*(yy-y2))/denom;cc=1-a-b
        depth=a*depths[0]+b*depths[1]+cc*depths[2]
        region=depth_buffer[ymin:ymax+1,xmin:xmax+1]
        mask=(a>=-1e-7)&(b>=-1e-7)&(cc>=-1e-7)&(depth>region)
        region[mask]=depth[mask];pixels[ymin:ymax+1,xmin:xmax+1][mask]=c
    image=Image.fromarray(pixels);draw=ImageDraw.Draw(image)
    draw.text((50,35),title,font=font(30),fill=(22,35,50))
    draw.text((50,83),'Acoustic openings face up | MEMS and RJ45 bodies underneath | save an acoustic calibration profile',font=font(19),fill=(75,90,107))
    if boards:
        for r in coords:
            x,y,_=project((float(r['port_x_mm']),float(r['port_y_mm']),float(r['port_z_mm'])))
            draw.ellipse((x-4,y-4,x+4,y+4),fill=(255,189,30))
            label=f"{r['station']} / {r['controller_port']}"
            draw.rectangle((x+8,y-12,x+95,y+17),fill=(255,249,220))
            draw.text((x+12,y-9),label,font=font(17),fill=(65,47,0))
    draw.text((50,H-70),'Assembly images show operating pose; print-view images show individual STL orientation.',font=font(19),fill=(75,90,107))
    image.save(OUT/filename)

def cable_paths():
    params=json.loads((ROOT/'parameters.json').read_text())
    report=json.loads((ROOT/params['cables_file']).read_text());result={}
    for i,route in enumerate(report['cables']):
        vertices=[];faces=[];points=route['polyline_xyz_mm']
        for start,end in zip(points,points[1:]):
            delta=[b-a for a,b in zip(start,end)];length=math.sqrt(sum(x*x for x in delta));w=[x/length for x in delta]
            base=[0,0,1] if abs(w[2])<.9 else [0,1,0]
            u=[w[1]*base[2]-w[2]*base[1],w[2]*base[0]-w[0]*base[2],w[0]*base[1]-w[1]*base[0]]
            ul=math.sqrt(sum(x*x for x in u));u=[x/ul for x in u]
            v=[w[1]*u[2]-w[2]*u[1],w[2]*u[0]-w[0]*u[2],w[0]*u[1]-w[1]*u[0]]
            offset=len(vertices)
            for p in (start,end):
                for k in range(12):vertices.append([p[j]+1.0*(u[j]*math.cos(k*math.pi/6)+v[j]*math.sin(k*math.pi/6)) for j in range(3)])
            vertices.extend([start,end])
            for k in range(12):
                nxt=(k+1)%12;faces.extend([[offset+k,offset+nxt,offset+12+k],[offset+nxt,offset+12+nxt,offset+12+k],[offset+24,offset+nxt,offset+k],[offset+25,offset+12+k,offset+12+nxt]])
        result['Cable_route_'+str(i+1)]={'vertices':vertices,'faces':faces,'color':[.82,.43,.12]}
    return result

def main():
    meshes=json.loads((OUT/'preview-meshes.json').read_text());meshes.update(cable_paths())
    with (OUT/'nominal-microphone-coordinates.csv').open() as f:coords=list(csv.DictReader(f))
    for r in coords:
        for k in list(r):
            if k.endswith('_mm'):r[k]=float(r[k])
    prints=json.loads((OUT/'print-meshes.json').read_text())
    options=''.join('<option value="'+n+'">Print: '+n.replace('-',' ')+'</option>' for n in prints)
    (OUT/'preview.html').write_text(HTML.replace('__LAYOUT__',LAYOUT).replace('__DATA__',json.dumps(meshes,separators=(',',':'))).replace('__COORDS__',json.dumps(coords)).replace('__PRINT_DATA__',json.dumps(prints,separators=(',',':'))).replace('__PRINT_OPTIONS__',options))
    if '--html-only' in sys.argv:
        print('Created standalone interactive HTML',flush=True);return
    render(meshes,coords,'assembly-preview.png')
    render(meshes,coords,'printed-frame-preview.png',boards=False,controller=False,
           pitch=-.9,title='Printed microphone frame / component-side view')
    render(meshes,coords,'top-view.png',controller=False,yaw=0,pitch=math.pi/2,
           title='Microphone openings / listening-side top view')
    render(meshes,coords,'frame-only-preview.png',boards=False,controller=False,
           title='One-piece frame and towers (boards, carrier hidden)')
    for name in ('array-frame-one-piece','station-1-trial-tower-test-only','station-3-trial-tower-test-only','controller-carrier'):
        m=prints[name];v=m['vertices'];center=[(min(p[i] for p in v)+max(p[i] for p in v))/2 for i in range(3)]
        normalized={'print_part':dict(m,vertices=[[p[0]-center[0],p[1]-center[1],p[2]-center[2]-6] for p in v])}
        render(normalized,[],name+'-print-view.png',boards=False,controller=False,pitch=.90,
            title=name.replace('-',' ')+' / print orientation')
    print('Created eight PNG previews and standalone interactive HTML')

if __name__=='__main__':main()
