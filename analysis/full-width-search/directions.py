"""Exploratory direction sectors: check whether a global average hides anisotropy."""
import json
import os
import sys
sys.path.insert(0,'/tmp/wide-plot-deps')
os.environ.setdefault('MPLCONFIGDIR','/tmp/wide-mpl-config')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from assess import load_final, original_analysis
from search import OUT, sim, save, digest
from pathlib import Path


def main():
    r=load_final();ids=list(r['settings']['geometry_positions_mm'])
    metadata={c['id']:c for c in r['calls']};sectors={}
    for call_id,c in metadata.items():
        p=np.array(c['source']);az=np.rad2deg(np.arctan2(p[1],p[0]))%360
        elevation=np.rad2deg(np.arcsin(p[2]))
        sectors[call_id]=(int(((az+45)%360)//90),int(np.searchsorted([15.,45.],elevation)))
    result=[]
    for snr in r['settings']['snr_db']:
        rows=[v for v in r['scenarios'] if v['snr_db']==snr]
        values={(v['call_id'],v['geometry']):v for v in rows}
        for a in range(4):
            for e in range(3):
                calls=sorted({v['call_id'] for v in rows if sectors[v['call_id']]==(a,e)})
                labels=[metadata[c]['type'] for c in calls]
                draws=original_analysis.bootstrap_draws(labels,np.random.default_rng(82443),replicates=1000)
                base=np.array([values[c,'current-split']['error_deg'] for c in calls])
                base_q=np.quantile(base[draws],.95,axis=1)
                for name in ids:
                    selected=[values[c,name] for c in calls];d=sim.summary(selected)
                    errors=np.array([v['error_deg'] for v in selected])
                    q=np.quantile(errors[draws],.95,axis=1)
                    result.append({'geometry':name,'snr_db':snr,'azimuth_sector_center_deg':a*90,
                        'elevation_interval_deg':[[0,15],[15,45],[45,90]][e],
                        'summary':d,'p95_minus_current_deg':float(np.quantile(errors,.95)-np.quantile(base,.95)),
                        'paired_bootstrap_95_interval_p95_difference_deg':np.quantile(q-base_q,[.025,.975]).tolist()})
    save(OUT/'directional-assessment.json',{'final_sha256':digest(OUT/'final.json'),
        'script_sha256':digest(Path(__file__)),'results':result,'bootstrap_replicates':1000,
        'description':'Exploratory ±45-degree azimuth sectors and elevation bands; no multiple-comparison adjustment; observed class prevalence retained in each sector.'})
    alternatives=[n for n in ids if n!='current-split'];cells=np.empty((len(alternatives),12));counts=np.zeros(12,int)
    for i,name in enumerate(alternatives):
        selected=[v for v in result if v['geometry']==name and v['snr_db']==-10.]
        for j,v in enumerate(selected):cells[i,j]=v['p95_minus_current_deg'];counts[j]=v['summary']['samples']
    limit=max(abs(cells).max(),.5)
    fig,ax=plt.subplots(figsize=(14,5),layout='constrained')
    image=ax.imshow(cells,cmap='RdBu_r',vmin=-limit,vmax=limit,aspect='auto')
    for i in range(len(alternatives)):
        for j in range(12):ax.text(j,i,f'{cells[i,j]:+.2f}',ha='center',va='center',fontsize=9)
    ax.set_yticks(range(len(alternatives)),alternatives)
    labels=[f'az {a}° / el {lo}–{hi}°\nn={counts[i]}' for i,(a,(lo,hi)) in enumerate((a,b) for a in [0,90,180,270] for b in [[0,15],[15,45],[45,90]])]
    ax.set_xticks(range(12),labels,rotation=45,ha='right',fontsize=8)
    fig.colorbar(image,ax=ax,label='P95 bearing error minus current layout (degrees)')
    ax.set_title('Direction sectors at −10 dB: blue = improved, red = worse\nExploratory sector estimates; confidence intervals are in directional-assessment.json')
    fig.savefig(OUT/'direction-sectors.svg');fig.savefig(OUT/'direction-sectors.png',dpi=150)
    plt.close(fig);print('Saved direction-sector assessment',flush=True)


if __name__=='__main__':main()
