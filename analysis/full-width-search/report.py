"""Standalone figures and a local, dependency-free interactive study viewer."""
import json
import csv
import os
import sys
sys.path.insert(0, '/tmp/wide-plot-deps')
os.environ.setdefault('MPLCONFIGDIR', '/tmp/wide-mpl-config')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Rectangle
import numpy as np
import search
from search import OUT
import physical


def board_polygons(c):
    return [physical.module_bodies(p, y, i)[0]['xy'].tolist() for i, (p, y) in
            enumerate(zip(c['positions_mm'], c['module_yaw_deg']))]


def jack_polygons(c):
    return [physical.module_bodies(p, y, i)[2]['xy'].tolist() for i, (p, y) in
            enumerate(zip(c['positions_mm'], c['module_yaw_deg']))]


def draw(ax, c):
    for poly in board_polygons(c):
        ax.add_patch(Polygon(poly, facecolor='#dde4eb', edgecolor='#8794a1', lw=.5))
    for poly in jack_polygons(c):
        ax.add_patch(Polygon(poly,facecolor='#bbc7d2',edgecolor='#738191',lw=.5))
    ax.add_patch(Rectangle((-112,-78),224,156,fill=False,ls='--',lw=.6,color='#888'))
    pose=c['controller_bottom_face_xyz_mm']
    ax.add_patch(Rectangle((pose[0]-45,pose[1]-47),90,94,fill=False,lw=.8,color='#bb853b'))
    p=np.asarray(c['positions_mm'])
    ax.scatter(p[:,0],p[:,1],c=p[:,2],vmin=0,vmax=32,cmap='viridis',s=22,zorder=3)
    ax.set(xlim=(-125,125),ylim=(-87,87),aspect='equal')
    ax.set_title(c['id']+'\nX %.0f / baseline %.0f mm'%(c['xyz_span_mm'][0],c['maximum_baseline_mm']),fontsize=8)
    ax.tick_params(labelsize=6)


def main():
    catalog=search.load_catalog(); cs=catalog['candidates']; byid={c['id']:c for c in cs}
    fig,axs=plt.subplots(6,5,figsize=(15,15),layout='constrained')
    for ax,c in zip(axs.flat,cs):draw(ax,c)
    for ax in list(axs.flat)[len(cs):]:ax.axis('off')
    fig.suptitle('Full-width candidates: acoustic ports colored by height; board outlines in gray\nDashed limit is the proposed board envelope, not a qualified printed frame',fontsize=12)
    fig.savefig(OUT/'all-layouts.png',dpi=140);plt.close(fig)
    stage='independent holdout' if (OUT/'assessment.json').exists() else 'selection screen (80 calls; exploratory)'
    data=json.loads((OUT/('assessment.json' if (OUT/'assessment.json').exists() else 'screen.json')).read_text())
    if stage=='independent holdout' and data['final_sha256']!=search.digest(OUT/'final.json'):
        raise ValueError('Refusing to display stale holdout assessment')
    ids=json.loads((OUT/'selection.json').read_text())['ids']
    with (OUT/'target-positions.csv').open('w',newline='') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(['layout','microphone','target_acoustic_x_mm','target_acoustic_y_mm',
            'target_acoustic_z_mm','module_yaw_deg','proposed_controller_port',
            'paper_cable_allowance_mm','paper_packaging_feasible'])
        for name in ids:
            c=byid[name];cables=c['physical'].get('cables',[])
            for i,(p,yaw) in enumerate(zip(c['positions_mm'],c['module_yaw_deg'])):
                cable=cables[i] if i<len(cables) else {}
                writer.writerow([name,i+1,*p,yaw,cable.get('controller_port',''),
                    cable.get('route_screen_mm',''),c['physical']['feasible']])
    fig,axs=plt.subplots(2,4,figsize=(13,6),layout='constrained')
    for ax,name in zip(axs.flat,ids):draw(ax,byid[name])
    for ax in list(axs.flat)[len(ids):]:ax.axis('off')
    fig.suptitle('Finalists and references — geometry proposals, not new printing files\nPort colors: purple = 0 mm, yellow = 32 mm height. Orange = controller below microphones',fontsize=11)
    fig.savefig(OUT/'selected-layouts.svg');fig.savefig(OUT/'selected-layouts.png',dpi=160);plt.close(fig)
    if stage=='independent holdout':
        fig,axs=plt.subplots(1,2,figsize=(13,5),layout='constrained')
        snrs=sorted(data['settings']['snr_db'])
        for i,name in enumerate(ids):
            groups=[data['summaries'][name][str(s)]['mixture'] for s in snrs]
            color=plt.get_cmap('tab10')(i)
            for ax,key in zip(axs,['p95','large']):
                if key=='p95':
                    values=np.array([g['error_deg']['p95'] for g in groups]);ci=np.array([g['error_deg']['p95_bootstrap_95_interval'] for g in groups])
                else:
                    values=np.array([g['large_error']['20']['fraction']*100 for g in groups]);ci=np.array([np.array(g['large_error']['20']['wilson_95_interval'])*100 for g in groups])
                ax.plot(snrs,values,'o-',label=name,color=color,lw=1.3,ms=4)
                ax.fill_between(snrs,ci[:,0],ci[:,1],alpha=.1,color=color)
                ax.set_xlabel('Per-microphone active-call SNR (dB)');ax.grid(alpha=.2)
        axs[0].set(ylabel='95th-percentile bearing error (degrees)',yscale='log')
        axs[1].set_ylabel('Calls with ≥20° bearing error (%)')
        fig.legend(*axs[0].get_legend_handles_labels(),loc='outside lower center',ncol=3,fontsize=8)
        fig.suptitle('Independent calls: equal mixture of five specified call classes; 95% intervals')
        fig.savefig(OUT/'performance.svg');fig.savefig(OUT/'performance.png',dpi=170);plt.close(fig)
    if (OUT/'narrowband-comparison.json').exists():
        narrow=json.loads((OUT/'narrowband-comparison.json').read_text())
        if narrow['catalog_sha256']!=search.digest(OUT/'catalog.json') or set(narrow['summaries'])!=set(ids):
            raise ValueError('Refusing to display stale narrowband comparison')
        fig,axs=plt.subplots(1,2,figsize=(13,5),layout='constrained')
        for i,name in enumerate(ids):
            bins=narrow['summaries'][name]['frequency_bins'];freq=np.array([sum(map(float,k.split('-')))/2000 for k in bins])
            color=plt.get_cmap('tab10')(i);groups=list(bins.values())
            values=np.array([100*g['competing_peak_exceedance']['-1']['fraction'] for g in groups])
            ci=np.array([np.clip(g['competing_peak_exceedance']['-1']['wilson_95_interval'],0,1)*100 for g in groups])
            axs[0].plot(freq,values,'o-',label=name,color=color,lw=1.3,ms=4)
            axs[0].fill_between(freq,ci[:,0],ci[:,1],alpha=.1,color=color)
            axs[1].plot(freq,[g['main_lobe_equivalent_diameter_deg']['p95'] for g in groups],'o-',color=color,lw=1.3,ms=4)
        for ax in axs:ax.set_xlabel('Narrowband frequency-bin center (kHz)');ax.grid(alpha=.2)
        axs[0].set_ylabel('Cases with competing peak within 1 dB (%)')
        axs[1].set_ylabel('P95 connected half-power beam diameter (degrees)')
        fig.legend(*axs[0].get_legend_handles_labels(),loc='outside lower center',ncol=3,fontsize=8)
        fig.suptitle('Matched narrowband directions: competing peaks and beam extent\nThese are pattern metrics, not noisy-call error probabilities',fontsize=11)
        fig.savefig(OUT/'narrowband-performance.svg');fig.savefig(OUT/'narrowband-performance.png',dpi=170);plt.close(fig)
    compact=[]
    for c in cs:
        # The open preview needs drawing data, not the detailed cable/port map.
        # Exact design targets and assignments remain in the local CSV/catalog.
        compact.append({k:c[k] for k in ['id','family','description']} | {
            'positions_mm':np.round(c['positions_mm'],1).tolist(),
            'xyz_span_mm':np.round(c['xyz_span_mm'],1).tolist(),
            'maximum_baseline_mm':round(c['maximum_baseline_mm'],1),
            'physical':{k:c['physical'][k] for k in ['feasible','route_max_mm'] if k in c['physical']},
            'boards':np.round(board_polygons(c),1).tolist(),'jacks':np.round(jack_polygons(c),1).tolist()})
    # Only summaries and proposal geometry are exposed by the preview.
    viewer_candidates=compact if stage!='independent holdout' else [c for c in compact if c['id'] in ids]
    viewer_ids=[c['id'] for c in viewer_candidates]
    payload=json.dumps({'stage':stage,'candidates':viewer_candidates,'summaries':data['summaries'],
        'ids':viewer_ids,'convergence':data.get('convergence')}).replace('</','<\\/')
    template='''<!doctype html><meta charset="utf-8"><title>Full-width microphone geometry study</title>
<style>body{font:16px system-ui;max-width:1200px;margin:24px auto;padding:0 18px;color:#203044}select{font:inherit;margin:8px}canvas{width:100%;border:1px solid #bbc7d4}table{border-collapse:collapse;font-size:14px;width:100%}td,th{padding:8px;border-bottom:1px solid #dde4eb;text-align:left}.muted{color:#57677a}.row{display:grid;grid-template-columns:1fr 1fr;gap:16px}a{color:#175cb0}@media(max-width:700px){.row{grid-template-columns:1fr}}</style>
<h1>Full-width microphone geometry study</h1><p id="stage"></p>
<p>These are acoustic layout proposals. Gray polygons are the microphone PCBs; darker rectangles show the RJ45 bodies below them. Colored dots are their acoustic ports, with height labels in millimeters. Dashed bounds are the proposed board envelope. Printed posts, braces, bend radii and tolerances still need a new CAD check.</p>
<label>Compare <select id="a"></select> with <select id="b"></select></label>
<div class="row"><div><canvas id="ca" width="620" height="480"></canvas><p id="ma"></p></div><div><canvas id="cb" width="620" height="480"></canvas><p id="mb"></p></div></div>
<label>SNR <select id="snr"></select></label><label>Call class <select id="kind"><option value="mixture">Equal mixture</option><option>double-upsweep</option><option>single-upsweep</option><option>sibilant</option><option>thrush-upsweep</option><option>thrush-steady</option></select></label>
<table><thead><tr><th>Layout</th><th>Calls</th><th>Median error</th><th>95th percentile</th><th>≥20° errors</th><th>Sampling</th><th>Paper fit</th></tr></thead><tbody id="rows"></tbody></table>
<p class="muted">Noise is independent band-limited Gaussian noise. This estimates free-field, stationary, upper-hemisphere behavior, with exact channel calibration. It does not simulate wind, reflections, moving birds, printed supports or microphone response differences. Confidence intervals measure sampling uncertainty, not those model limitations.</p>
<p>Wider span alone does not determine the result. Height variation, irregular spacing and the full call spectrum affect ambiguity. The old ring is an acoustic reference and does not pass this frame/cable screen.</p>
<script>const D=PAYLOAD;const $=id=>document.getElementById(id);
$('stage').textContent='Results: '+D.stage+(D.convergence?' — sampling checks passed for '+D.convergence.population_groups_passed+'/'+D.convergence.population_groups_total+' groups. Intervals remain important for unsettled tails.':'');
for(const id of ['a','b'])for(const c of D.candidates){let o=document.createElement('option');o.value=c.id;o.textContent=c.id;$(id).append(o)}
$('a').value='current-split';$('b').value=D.ids.find(v=>v==='wide-irregular-ellipse')||D.ids[1];
const ss=Object.keys(D.summaries['current-split']).sort((a,b)=>Number(a)-Number(b));for(const s of ss){let o=document.createElement('option');o.value=s;o.textContent=s+' dB';$('snr').append(o)}$('snr').value=ss.find(s=>Number(s)===-15)||ss[0];
function draw(id,c){let x=$(id).getContext('2d'),sx=v=>310+v*2.3,sy=v=>235-v*2.3;x.clearRect(0,0,620,480);x.fillStyle='#fff';x.fillRect(0,0,620,480);x.strokeStyle='#a2adba';x.setLineDash([6,5]);x.strokeRect(sx(-112),sy(78),224*2.3,156*2.3);x.setLineDash([]);for(const p of c.boards){x.beginPath();p.forEach((v,i)=>i?x.lineTo(sx(v[0]),sy(v[1])):x.moveTo(sx(v[0]),sy(v[1])));x.closePath();x.fillStyle='#e1e7ed';x.fill();x.strokeStyle='#8090a0';x.stroke()}for(const p of c.jacks){x.beginPath();p.forEach((v,i)=>i?x.lineTo(sx(v[0]),sy(v[1])):x.moveTo(sx(v[0]),sy(v[1])));x.closePath();x.fillStyle='#bbc7d2';x.fill();x.stroke()}x.font='13px system-ui';c.positions_mm.forEach((p,i)=>{x.beginPath();x.arc(sx(p[0]),sy(p[1]),6,0,7);x.fillStyle=`hsl(${240-p[2]*6},65%,45%)`;x.fill();x.fillStyle='#15263a';x.fillText(`${i+1}: z=${p[2].toFixed(1)}`,sx(p[0])+8,sy(p[1])-6)});x.fillText('X →; Y ↑; all dimensions in mm',15,465)}
function interval(v){return v?' ['+v.map(x=>x.toFixed(2)).join(', ')+']':''}
function render(){let chosen=[$('a').value,$('b').value];chosen.forEach((n,i)=>{const c=D.candidates.find(c=>c.id===n);draw(i?'cb':'ca',c);$(i?'mb':'ma').textContent=c.description+' X span '+c.xyz_span_mm[0].toFixed(1)+' mm; maximum baseline '+c.maximum_baseline_mm.toFixed(1)+' mm. '+(c.physical.feasible?'Paper maximum cable allowance '+c.physical.route_max_mm.toFixed(1)+' mm (includes 20 mm slack).':'Does not pass the conservative packaging screen.')});$('rows').replaceChildren();for(const n of D.ids){const group=D.summaries[n]?.[$('snr').value];if(!group)continue;let g=$('kind').value==='mixture'?group.mixture:group.types[$('kind').value],c=D.candidates.find(c=>c.id===n),tr=document.createElement('tr');const r=g.large_error['20'];let values=[n,g.samples,g.error_deg.p50.toFixed(2)+'°',g.error_deg.p95.toFixed(2)+'°'+interval(g.error_deg.p95_bootstrap_95_interval),(100*r.fraction).toFixed(2)+'%'+interval(r.wilson_95_interval.map(v=>Math.max(0,100*v))),D.convergence?(D.convergence.groups.find(v=>v.geometry===n&&v.snr_db===Number($('snr').value)&&v.type===$('kind').value)?.passed?'Stable':'Tail unsettled'):'Screen only',c.physical.feasible?'Pass; CAD pending':'Reference only'];for(const v of values){let td=document.createElement('td');td.textContent=v;tr.append(td)}if(chosen.includes(n))tr.style.background='#edf5ff';$('rows').append(tr)}}
for(const id of ['a','b','snr','kind'])$(id).onchange=render;render();</script>'''
    links='<p><a href="selected-layouts.svg">Selected geometry figure</a> · <a href="all-layouts.png">All candidates</a>'
    if stage=='independent holdout':links+=' · <a href="performance.svg">Whole-call performance</a>'
    if (OUT/'narrowband-performance.svg').exists():links+=' · <a href="narrowband-performance.svg">Narrowband comparison</a>'
    links+='</p>'
    (OUT/'index.html').write_text(template.replace('PAYLOAD',payload).replace('<script>',links+'<script>'))
    # Matplotlib emits trailing spaces in multiline SVG path attributes.
    # Preserve newlines (valid token separators) while keeping diffs clean.
    for path in OUT.glob('*.svg'):
        path.write_text('\n'.join(line.rstrip() for line in path.read_text().splitlines())+'\n')
    print('Saved figures and standalone viewer',stage)


if __name__=='__main__':main()
