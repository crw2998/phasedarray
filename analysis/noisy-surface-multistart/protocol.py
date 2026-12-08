"""Freeze the staged search before optimizing or viewing new call outcomes."""
import json
import numpy as np
from population import HERE,ROOT,OUT,save,digest,TRAIN_SEEDS,COUNT,REPS,SNRS,physical_screen

WEIGHTS=np.array([.55,.25,.20]) # -15 primary, -18 stress, -10 precision
SCREEN_SEEDS=(971101,971119,971137)
CONFIRM_SEEDS=(1081103,1081121,1081133,1081151,1081163,1081177)

def starts():
    previous=json.loads((ROOT/'analysis/gradient-layout-search/results/starts-60.json').read_text())['candidates']
    assert len(previous)==60
    fields=['positions_mm','module_yaw_deg','controller_bottom_face_xyz_mm']
    result=[]
    for i,c in enumerate(previous):
        # These are the original physical-only random draws, not the previous
        # acoustically optimized results. All 30 global draws are retained.
        result.append({**{k:c[k] for k in fields},'id':f'mass-{i:02d}',
                       'start_id':c['id'],'family':c.get('family','hand-selected'),
                       'sampling':c.get('sampling','Reference or physical-only perturbation')})
    # Use two promising existing poses as references among the six hand starts.
    for i,path in [(4,ROOT/'analysis/noisy-surface-search/results/surface-0-t0.03-tail1.json'),
                   (5,ROOT/'analysis/gradient-layout-search/results/gradient-global-random-07.json')]:
        c=json.loads(path.read_text());result[i].update({k:c[k] for k in fields})
        result[i].update(start_id=c['id'],family='hand-selected-existing-candidate',sampling='Previously studied reference pose')
    assert sum(c['family']=='independent-global-random' for c in result)==30
    assert all(physical_screen(c)['feasible'] for c in result)
    return result

def freeze():
    OUT.mkdir(exist_ok=True)
    value={'study':'60-start noisy surface-mass optimization; -15 primary, -18 explicit stress',
      'training':{'seeds':TRAIN_SEEDS,'samples_per_type_seed':COUNT,'unique_calls':3000,
                  'independent_noise_repetitions':REPS,'snr_db':SNRS,'snr_weights':WEIGHTS.tolist(),
                  'call_mix':'Equal five call types; one bird; same duration and sweep distributions as pilot'},
      'starts':starts(),'temperature':.03,'tail_penalty_rad2':1.,
      'objective':'Weighted mean of per-SNR surface angular-square plus >=20degree mass charge, normalized by current-split baseline per SNR; entire upper-hemisphere solid-angle surface.',
      'stages':{
        'broad':{'layouts':60,'training_unique_calls':150,'sample_cutoff':5,'noise_repetitions':2,
                  'directions':[1024,2048],'maxiter':[25,25]},
        'promote':{'layouts':8,'score_directions':2048,'full_training_calls':3000,
          'rule':'Lowest common normalized full-training mass loss, with -10 loss <=1.20x current split; minimum matched-position RMS separation 2mm; retain at least two global-random seeds if eligible.'},
        'refine':{'layouts':8,'training_unique_calls':3000,'directions':[2048],'maxiter':[25]},
        'fine':{'layouts':4,'training_unique_calls':3000,'directions':[4096],'maxiter':[30],
                'rule':'Four lowest common full-training mass losses at4096, -10 guard and 2mm diversity where possible.'},
        'hyper':{'starting_layouts':2,'variants':[{'temperature':.02,'tail_penalty_rad2':1.},
          {'temperature':.05,'tail_penalty_rad2':1.},{'temperature':.03,'tail_penalty_rad2':.5},
          {'temperature':.03,'tail_penalty_rad2':2.}],
          'training_unique_calls':600,'sample_cutoff':20,'directions':[2048],'maxiter':[20]},
        'hyper_fine':{'layouts':2,'training_unique_calls':3000,'directions':[4096],'maxiter':[20],
                      'rule':'Two best hyperparameter candidates under the common T=.03,tail=1 full-training comparison.'}},
      'optimization':{'method':'SLSQP, all24 XYZ free; board yaw fixed; corridor rebuilt each stage',
        'trust_mm':10,'ftol':2e-6,'retain':'Best exactly physically feasible point; project slight infeasibility using geometry-only convex corridor.',
        'no_convergence_claim':'Budgeted multi-start training, solver success and quadrature sensitivity reported explicitly'},
      'screen':{'seeds':SCREEN_SEEDS,'samples_per_type_seed':100,'unique_calls':1500,'snr_db':SNRS,
        'layouts':'Four fine + two hyper_fine + current split + pilot middle-temperature reference',
        'select':{'finalists':3,'precision_guard':'-10 p95 <=1.10x current split',
          'primary_guard':'-15 count>=20 no more than current+ceil(0.005*N)',
          'rule':'Select one minimum -15 count>=20 (ties RMS), one minimum -18 count>=20 (ties RMS), and one remaining minimum -15 RMS; prefer guarded candidates, otherwise flag failure of guards.',
          'note':'Screen is ranking only, not evidence of rare-failure improvement.'}},
      'confirmation':{'seeds':CONFIRM_SEEDS,'samples_per_type_seed':200,'unique_calls':6000,'snr_db':SNRS,
        'layouts':'Three screen-selected candidates plus the two references',
        'rate_guard':'Paired individual95 upper bound on alternative-minus-current >=20deg rate <=+0.005 at both -15 and -18dB',
        'precision_guard':'-10 p95 point estimate <=1.10x current split; report paired95 interval separately',
        'interpretation':'Fresh checks; nominal individual intervals, not simultaneous coverage; no automatic CAD replacement.'},
      'storage':'One float32 SS/SN/NN cache per(call,noise), streamed; SNR factoring and double arithmetic qualified against the original double-cache kernel.',
      'mechanical':'Same whole PCB envelope, acoustic clearance, controller/antenna clearance and conservative145mm cable model as prior studies; no actual bends or printed-support/scattering qualification.',
      'source_sha256':{str(p.relative_to(ROOT)):digest(p) for p in [
          HERE/'protocol.py',HERE/'population.py',HERE/'kernel.c',HERE/'train.py',HERE/'pipeline.py',
          ROOT/'analysis/noisy-surface-search/model.py',ROOT/'analysis/noisy-surface-search/surface_kernel.c',
          ROOT/'analysis/call-localization/simulate.py',ROOT/'analysis/gradient-layout-search/corridor.py',
          ROOT/'analysis/geometry-search/physical.py',ROOT/'analysis/geometry-search/hardware_constraints.json',
          ROOT/'analysis/gradient-layout-search/results/starts-60.json']}}
    value=json.loads(json.dumps(value));path=OUT/'plan.json'
    if path.exists():
        if json.loads(path.read_text())!=value:raise ValueError('Frozen search protocol differs')
    else:save(path,value)
    return value
