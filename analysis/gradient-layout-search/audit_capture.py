"""Independently reconstruct difficult heldout captures and exact spectral responses."""
import json
import time
import numpy as np
from core import HERE, OUT, ROOT, FixedLoss, hemisphere_grid, save, digest, TYPES
from artifacts import read
import capture
import simulate as sim
from loss import coherence


def reconstruct(call,positions,snr):
    seed,sample,ti=map(int,call['id'].split('-'))
    rng=np.random.default_rng(np.random.SeedSequence([seed,sample,ti]))
    spectrum,f,mask,meta,_=sim.make_call(call['type'],rng)
    source=sim.unit_direction(rng.uniform(0,360),np.rad2deg(np.arcsin(rng.random())))
    np.testing.assert_allclose(source,call['source'],atol=1e-12,rtol=0)
    nfft=(len(spectrum)-1)*2;record=meta['active_samples']+384
    noise=np.fft.rfft(rng.normal(size=(8,record)),nfft)*mask
    noise/=np.sqrt(np.sum(np.fft.irfft(noise,nfft)**2,axis=1)/record)[:,None]
    rms=np.sqrt(np.sum(np.fft.irfft(spectrum,nfft)**2)/meta['active_samples'])
    p=np.array(positions);p=(p-p.mean(axis=0))/1000
    channels=spectrum[None,:]*np.exp(2j*np.pi*f*(p@source/sim.SPEED)[:,None])+noise*rms*10**(-snr/20)
    return channels,source


def main():
    data=read(OUT/'final.json.gz');mapping=capture.geometries('final')
    callmap={c['id']:c for c in data['calls']};rows=data['scenarios'];checks=[]
    began=time.perf_counter();selection=[]
    for name in mapping:
        group=[r for r in rows if r['geometry']==name]
        for kind in TYPES:
            selection.append(max((r for r in group if r['snr_db']==-15 and r['type']==kind),key=lambda r:r['error_deg']))
        selection+=sorted((r for r in group if r['snr_db']==-10),key=lambda r:r['error_deg'],reverse=True)[:3]
        selection+=sorted((r for r in group if r['snr_db']==-20),key=lambda r:r['error_deg'],reverse=True)[:2]
        for kind in TYPES:
            selection.append(min((r for r in group if r['snr_db']==0 and r['type']==kind),key=lambda r:callmap[r['call_id']]['source'][2]))
    for row in selection:
        positions=mapping[row['geometry']]['positions_mm']
        channels,source=reconstruct(callmap[row['call_id']],positions,row['snr_db'])
        fine=sim.CorrelationSearch(positions,1.,32,target=8192,upsample=16)
        fine.set_channels(channels);estimate,_,_=fine.estimate()
        coarse=sim.CorrelationSearch(positions);coarse.set_channels(channels)
        old=np.array(row['estimated_direction'])
        direct=sim.direct_scores(fine,channels,[old,estimate])
        coarse_score=coarse.vector_scores([old])[0]
        # Deposited cross spectra retain the full sum; the short IFFT supplies 2/target.
        exact_coarse=direct[0]*2/coarse.target
        scale=max(float(np.max(np.abs(direct))),1.)
        record={'geometry':row['geometry'],'call_id':row['call_id'],'snr_db':row['snr_db'],
                'coarse_error_deg':row['error_deg'],'fine_error_deg':float(sim.angle_deg(estimate,source)),
                'fine_bearing_change_deg':float(sim.angle_deg(estimate,old)),
                'relative_direct_objective_deficit':max(0.,float(direct[1]-direct[0]))/scale,
                'compression_relative_error':float(abs(coarse_score-exact_coarse)/max(abs(exact_coarse),1.))}
        checks.append(record);print('capture audit',len(checks),'/',len(selection),row['geometry'],record['fine_bearing_change_deg'],flush=True)
    boundary=[]
    directions=[sim.unit_direction(az,0) for az in np.arange(0,360,45)]+[np.array([0.,0.,1.])]
    for name,candidate in mapping.items():
        search=sim.CorrelationSearch(candidate['positions_mm'])
        for ti,kind in enumerate(TYPES):
            spectrum,f,mask,_,_=sim.make_call(kind,np.random.default_rng(610217+ti))
            for source in directions:
                channels=spectrum[None,:]*np.exp(2j*np.pi*f*(search.positions_m@source/sim.SPEED)[:,None])
                search.set_channels(channels);estimate,_,_=search.estimate()
                boundary.append({'geometry':name,'type':kind,'source':source.tolist(),'error_deg':float(sim.angle_deg(estimate,source))})
        print('boundary audit',name,'max error',max(r['error_deg'] for r in boundary if r['geometry']==name),flush=True)
    # Independent full-frequency noiseless steering verifies the fast training loss on final poses.
    loss=FixedLoss();indices=[i for i,c in enumerate(loss.calls) if c['sample']==0 and c['seed'] in [100873,100913,100931]]
    grid=hemisphere_grid(15)[::3];kernel_checks=[]
    for name,candidate in mapping.items():
        cached=loss.responses(candidate['positions_mm'],grid,indices)
        for j,i in enumerate(indices):
            call=loss.calls[i];seed,sample,ti=map(int,call['id'].split('-'))
            spectrum,f,mask,_,_=sim.make_call(call['type'],np.random.default_rng(np.random.SeedSequence([seed,sample,ti])))
            exact=coherence(candidate['positions_mm'],call['source'],grid,f[mask],np.abs(spectrum[mask])**2)
            kernel_checks.append({'geometry':name,'call_id':call['id'],'maximum_response_error':float(np.max(np.abs(cached[j]-exact)))})
    passed=all(r['fine_bearing_change_deg']<.5 and r['relative_direct_objective_deficit']<.001 and
               r['compression_relative_error']<.001 for r in checks) and all(r['error_deg']<.5 for r in boundary) and all(r['maximum_response_error']<.001 for r in kernel_checks)
    result={'final_sha256':digest(OUT/'final.json.gz'),'selection_sha256':digest(OUT/'selection.json'),
            'source_sha256':digest(HERE/'audit_capture.py'),'fine_grid_deg':1.,'fine_refine_top':32,
            'fine_frequency_target':8192,'fine_lag_upsample':16,'capture_checks':checks,
            'noiseless_boundary_checks':boundary,'full_fft_kernel_checks':kernel_checks,'passed':passed,
            'elapsed_seconds':time.perf_counter()-began}
    save(OUT/'capture-audit.json',result);print('independent numerical audit passed',passed,flush=True)


if __name__=='__main__':main()
