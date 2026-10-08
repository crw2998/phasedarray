"""Standalone scientific figures for the completed acoustic search."""
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from core import OUT


def main():
    assessment=json.loads((OUT/'assessment.json').read_text())
    optimization=json.loads((OUT/'optimization.json').read_text())
    dense={r['id']:r for r in json.loads((OUT/'dense-ambiguity.json').read_text())['geometries']}
    names=['current-split','x-stretch-140-mixed-jacks',assessment['primary'],assessment['secondary']]
    names=[n for n in names if n];labels=['Current split','Earlier X stretch','Primary gradient','Secondary gradient'][:len(names)]
    colors=['#59636e','#b9812b','#206bc4','#269566'][:len(names)]
    plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False})
    fig,axes=plt.subplots(1,2,figsize=(11,4.6),layout='constrained')
    for name,label,color in zip(names,labels,colors):
        rows=sorted((r for r in assessment['summaries'] if r['geometry']==name and r['type']=='mixture'),key=lambda r:r['snr_db'])
        for ax,key in zip(axes,['p95_deg','rate_ge20']):
            x=np.array([r['snr_db'] for r in rows]);y=np.array([r['error_deg']['p95'] if key=='p95_deg' else r['large_error']['20']['fraction']*100 for r in rows])
            ci=np.array([r['bootstrap_95_intervals'][key] for r in rows])*(1 if key=='p95_deg' else 100)
            ax.plot(x,y,'o-',label=label,color=color)
            # Bootstrap percentile endpoints need not contain the original empirical quantile.
            ax.vlines(x,ci[:,0],ci[:,1],color=color,alpha=.65)
    axes[0].set_yscale('log');axes[0].set_ylabel('95th percentile angular error (degrees)')
    axes[1].set_ylabel('Calls with error ≥20° (%)')
    for ax in axes:ax.set_xlabel('Per-microphone in-band SNR (dB)');ax.set_xticks([-20,-15,-10,0]);ax.grid(alpha=.2)
    axes[1].legend(fontsize=9)
    fig.suptitle('Fresh calls: five equally weighted single-bird call types')
    fig.savefig(OUT/'comparison.svg');fig.savefig(OUT/'comparison.png',dpi=170);plt.close(fig)
    starts={r['id']:r for r in json.loads((OUT/'starts-60.json').read_text())['candidates']}
    family_colors={'Independent random':'#206bc4','Perturbations':'#269566','Original layouts':'#b9812b'}
    def family(record):
        value=starts[record['start_id']].get('family','reference')
        return {'independent-global-random':'Independent random','randomized-reference-perturbation':'Perturbations'}.get(value,'Original layouts')
    fig,ax=plt.subplots(figsize=(8,5),layout='constrained')
    for group in family_colors:
        records=[r for r in optimization['completed_starts'] if family(r)==group]
        color=family_colors[group]
        for admissible,marker in [(True,'o'),(False,'x')]:
            rows=[r for r in records if dense[r['id']]['admissible']==admissible]
            if not rows:continue
            ax.scatter([np.sqrt(r['final_local_rad2'])*180/np.pi for r in rows],
                       [dense[r['id']]['worst10_mean_competitor_response'] for r in rows],
                       color=color,marker=marker,alpha=.7,label=group+(' (rejected)' if not admissible else ''))
    ax.axhline(dense['current-split']['worst10_mean_competitor_response']+.005,color='#59636e',linestyle='--',label='Current + allowed margin')
    ax.set_xlabel('Analytical local RMS error at −10 dB (degrees)');ax.set_ylabel('Worst 10% mean competing response')
    ax.set_title('All 60 starts: x marks fail the ambiguity/physical gates');ax.legend(fontsize=8);ax.grid(alpha=.2)
    fig.savefig(OUT/'starts.svg');fig.savefig(OUT/'starts.png',dpi=170);plt.close(fig)
    fig,axes=plt.subplots(2,2,figsize=(10,8),layout='constrained')
    for column,name in enumerate([assessment['primary'],assessment['secondary']] if assessment['secondary'] else [assessment['primary']]):
        record=json.loads((OUT/(name+'.json')).read_text());p=np.array(record['positions_mm'])
        for row,(a,b) in enumerate([(0,1),(0,2)]):
            ax=axes[row,column];ax.scatter(p[:,a],p[:,b],c=np.arange(8),cmap='tab10',s=65)
            for i,position in enumerate(p):ax.annotate(str(i+1),(position[a],position[b]),xytext=(5,5),textcoords='offset points')
            ax.set_xlabel('Acoustic X (mm)');ax.set_ylabel('Acoustic Y (mm)' if row==0 else 'Acoustic Z (mm)')
            ax.set_xlim(-120,120);ax.set_ylim((-85,85) if row==0 else (-5,37));ax.set_aspect('equal');ax.grid(alpha=.2)
            if row==0:ax.set_title('Primary' if column==0 else 'Secondary')
    fig.suptitle('Proposed acoustic port locations; mounts are not yet qualified')
    fig.savefig(OUT/'layouts.svg');fig.savefig(OUT/'layouts.png',dpi=170);plt.close(fig)


if __name__=='__main__':main()
