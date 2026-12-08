"""Standalone scientific figures for the pilot's independent simulations."""
import csv
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from model import OUT,read,starting_layouts
from pilot import variants

def save_figure(fig,name):
    for suffix in ['png','svg']:
        path=OUT/(name+'.'+suffix)
        fig.savefig(path,dpi=170)
        if suffix=='svg':
            # Matplotlib emits trailing spaces in multiline SVG path attributes.
            # Retain the separating newlines while making tracked exports tidy.
            path.write_text('\n'.join(line.rstrip() for line in path.read_text().splitlines())+'\n')

def main():
    screen=read(OUT/'screen.json.gz');confirm=read(OUT/'combined-confirm.json.gz')
    selection=json.loads((OUT/'selection.json').read_text())
    rows={(s['geometry'],s['snr_db']):s for s in screen['summaries'] if s['type']=='mixture'}
    refs=[s['id'] for s in starting_layouts()];temps=[.01,.03,.10]
    fig,axes=plt.subplots(2,3,figsize=(12.3,6.6),layout='constrained')
    for si in range(2):
        for col,(snr,key,label) in enumerate([(-10,'p95','-10 dB: 95th percentile error (deg)'),
                    (-15,'rate','-15 dB: errors >=20 deg (%)'),(-18,'rms','-18 dB: RMS error (deg)')]):
            ax=axes[si,col]
            for tail,color in [(0,'#2668a8'),(1,'#c25f27')]:
                values=[];lo=[];hi=[]
                for t in temps:
                    s=rows[f'surface-{si}-t{t:g}-tail{tail}',snr]
                    value=s['error_deg']['p95'] if key=='p95' else s['rms_deg'] if key=='rms' else 100*s['large_error']['20']['fraction']
                    values.append(value)
                    if key=='rate':
                        bounds=np.array(s['large_error']['20']['wilson_95_interval'])*100
                        lo.append(value-bounds[0]);hi.append(bounds[1]-value)
                ax.errorbar(temps,values,yerr=[lo,hi] if key=='rate' else None,marker='o',color=color,
                            label=f'Tail penalty {tail} rad²',capsize=3)
            baseline=rows[refs[si],snr]
            value=baseline['error_deg']['p95'] if key=='p95' else baseline['rms_deg'] if key=='rms' else 100*baseline['large_error']['20']['fraction']
            ax.axhline(value,color='#454545',ls='--',label='Starting geometry')
            ax.set_xscale('log');ax.set_xticks(temps,[str(t) for t in temps]);ax.set_xlabel('Temperature (normalized score units)')
            ax.set_ylabel(label);ax.grid(alpha=.2)
            ax.set_title('Current-split start' if si==0 else 'Previous random-07 start')
            if si==0 and col==0:ax.legend(fontsize=8)
    fig.suptitle('Independent hard-peak simulation: 600 matched calls per point\nRate bars: individual Wilson 95%; short optimizer budget\nRandom-start T=0.10, tail=1 retained its seed after feasibility rejection',fontsize=10)
    save_figure(fig,'temperature-sweep')
    plt.close(fig)

    finalists=selection['finalists']+[confirm['supplement_geometry']]
    names=refs+finalists;lookup={(s['geometry'],s['snr_db']):s for s in confirm['summaries'] if s['type']=='mixture'}
    colors=['#454545','#9b9b9b','#2668a8','#c25f27','#35865b']
    fig,axes=plt.subplots(1,3,figsize=(12.3,4.4),layout='constrained')
    labels=['Current split','Previous random-07']
    for name in finalists:
        c=json.loads((OUT/(name+'.json')).read_text())
        labels.append(f"{'Split' if c['start_index']==0 else 'Random'} start\nT={c['temperature']:g}, tail={c['tail_penalty_rad2']:g}")
    for i,name in enumerate(names):
        a=lookup[name,-10];b=lookup[name,-15]
        axes[0].bar(i,a['error_deg']['p95'],color=colors[i])
        axes[1].bar(i,b['rms_deg'],color=colors[i])
        rate=b['large_error']['20'];bounds=np.array(rate['wilson_95_interval'])*100;point=rate['fraction']*100
        axes[2].bar(i,point,color=colors[i]);axes[2].errorbar(i,point,yerr=[[point-bounds[0]],[bounds[1]-point]],color='black',capsize=4,fmt='none')
        axes[2].annotate(f"{rate['count']}/3000",(i,bounds[1]),xytext=(0,6),textcoords='offset points',ha='center',fontsize=8)
    for ax,title in zip(axes,['-10 dB: 95th percentile error (deg)','-15 dB: RMS error (deg)','-15 dB: errors >=20 deg (%)']):
        ax.set_title(title,fontsize=10);ax.set_xticks(range(len(names)),labels,rotation=22,ha='right',fontsize=8)
        ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    axes[2].set_ylim(0,max(lookup[name,-15]['large_error']['20']['wilson_95_interval'][1]*100 for name in names)*1.15)
    fig.suptitle('Fresh confirmation: 3,000 matched calls per layout and SNR\nTwo finalists plus a predeclared middle-temperature check; individual Wilson 95% rate intervals',fontsize=11)
    save_figure(fig,'fresh-confirmation')
    plt.close(fig)

    fig,axes=plt.subplots(3,2,figsize=(9,10.5),layout='constrained')
    for row,name in enumerate(finalists):
        c=json.loads((OUT/(name+'.json')).read_text());base=starting_layouts()[c['start_index']]
        p=np.array(c['positions_mm']);old=np.array(base['positions_mm'])
        for col,dimensions in enumerate([(0,1),(0,2)]):
            ax=axes[row,col];a,b=dimensions
            ax.scatter(old[:,a],old[:,b],facecolors='none',edgecolors='#454545',label='Start')
            ax.scatter(p[:,a],p[:,b],color=colors[row+2],label='Optimized')
            for k in range(8):
                ax.plot([old[k,a],p[k,a]],[old[k,b],p[k,b]],color='#bcbcbc',lw=.8)
                ax.annotate(str(k+1),(p[k,a],p[k,b]),xytext=(3,3),textcoords='offset points',fontsize=8)
            ax.set_aspect('equal');ax.set_xlabel('X (mm)');ax.set_ylabel('Y (mm)' if b==1 else 'Z (mm)')
            ax.grid(alpha=.2);ax.set_title(name,fontsize=10)
            if row==0 and col==0:ax.legend(fontsize=8)
        with (OUT/(name+'-coordinates.csv')).open('w',newline='') as f:
            w=csv.writer(f,lineterminator='\n');w.writerow(['mic','x_mm','y_mm','z_mm','board_yaw_deg','controller_port'])
            for i,xyz in enumerate(p):w.writerow([i+1,*xyz,c['module_yaw_deg'][i],c['physical']['cables'][i]['controller_port']])
    fig.suptitle('Experimental finalists: microphone acoustic positions; fixture CAD unchanged',fontsize=11)
    save_figure(fig,'finalist-layouts')
    plt.close(fig)
    print('saved figures and full-precision finalist coordinates',flush=True)

if __name__=='__main__':main()
