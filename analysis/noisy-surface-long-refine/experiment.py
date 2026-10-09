"""Frozen continuation of the noisy geometry search; previous results stay intact."""
import json
from pathlib import Path
import sys
import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
PRIOR=HERE.parent/'noisy-surface-multistart'
sys.path.insert(0,str(PRIOR))
from population import prepare,grid,physical_screen,save,digest,sim,pilot_model,Corridor,TRAIN_SEEDS
OUT=HERE/'results'
WEIGHTS=np.array([.55,.25,.20])
CONFIRM_SEEDS=(1291103,1291121,1291133,1291151,1291163,1291177)
SOURCES=[('fine','mass-04'),('fine','mass-06'),('fine','mass-07'),('fine','mass-53'),
         ('hyper_fine','hyper-0-1'),('hyper_fine','hyper-0-3'),('refine','mass-56'),('refine','mass-09')]

def read(path):return json.loads(Path(path).read_text())

def seeds():
    result=[]
    for i,(phase,name) in enumerate(SOURCES):
        path=PRIOR/'results'/phase/(name+'.json');c=read(path)
        result.append({**{k:c[k] for k in ['positions_mm','module_yaw_deg','controller_bottom_face_xyz_mm']},
          'id':f'long-{i:02d}','start_id':name,'family':c['family'],
          'origin_path':str(path.relative_to(ROOT)),'origin_sha256':digest(path)})
    assert all(physical_screen(c)['feasible'] for c in result)
    return result

def references():
    current=pilot_model.starting_layouts()[0]
    winner=read(PRIOR/'results/fine/mass-04.json')
    return {current['id']:current,'previous-mass-04':{**winner,'id':'previous-mass-04'}}

def freeze():
    OUT.mkdir(exist_ok=True)
    old=read(PRIOR/'results/plan.json')
    assert not set(CONFIRM_SEEDS)&set((*TRAIN_SEEDS,*old['screen']['seeds'],*old['confirmation']['seeds']))
    files=[HERE/name for name in ['experiment.py','refine.py','evaluate.py','pipeline.py']]
    dependencies=[PRIOR/name for name in ['population.py','kernel.c','train_fast.py','capture.py']]
    hashes={**old['source_sha256'],**{str(p.relative_to(ROOT)):digest(p) for p in files+dependencies}}
    value={'study':'Long full-data refinements for multiple alternatives to the previous mass-04 winner',
      'prior_plan_sha256':digest(PRIOR/'results/plan.json'),'starts':seeds(),
      'training':{'unique_calls':3000,'noise_repetitions':2,'seeds':list(TRAIN_SEEDS),
        'snr_db':[-15.,-18.,-10.],'weights':WEIGHTS.tolist(),'temperature':.03,'tail_penalty_rad2':1.,
        'data':'Exactly the previous frozen training calls/noise; no new test outcomes in optimization.'},
      'refinement':{'directions':4096,'max_rounds':3,'iterations_per_round':100,'ftol':2e-7,
        'corridor':'Rebuilt from the retained exactly feasible pose each round; XYZ trust bounds +-10mm per coordinate; yaw fixed.',
        'early_stop':'Two consecutive rebuilt rounds with solver success, <0.1mm maximum microphone movement and <1e-4 relative retained-loss improvement.',
        'qualification':'Solver termination and retained-pose stalling reported separately; no global optimality claim.'},
      'full_training_quadrature_check':{'directions':[4096,8192],'all_retained_layouts_and_references':True},
      'evaluation':{'seeds':list(CONFIRM_SEEDS),'samples_per_type_seed':200,'unique_calls':6000,
        'snr_db':[-15.,-18.,-10.],'layouts':'All eight retained candidates plus old mass-04 and current split; no post-screen candidate selection.',
        'estimator':'Unchanged whole-event energy SRP, 48kHz, 2-10.5kHz band, 3degree grid and 12 refined peaks.',
        'primary_score':'sqrt((p95 at -10 / old mass-04 p95 at -10)*(p95 at -15 / old mass-04 p95 at -15))',
        'descriptive_precision_win':'Primary score <1, and each p95 <=1.05 times the old winner.',
        'confirmed_precision_win':'Primary-score one-sided paired bootstrap upper bound <1, Bonferroni alpha .05/8, and descriptive precision win.',
        'bootstrap':{'replicates':10000,'seed':1391107,'stratify':'Equal five call types; matched call IDs at both SNRs and all layouts.'},
        'weak_rate_guard':'Individual paired95 upper alternative-minus-old-winner >=20degree rate <=+.005 at -15; reported separately.',
        'stress':'Report -18 error frequency and severity; no automatic stress noninferiority veto on ordinary/weak precision.',
        'interpretation':'Win refers to the declared balanced precision score, not universal dominance; retain per-metric tradeoffs.'},
      'mechanical':'Existing whole-board/acoustic/controller/antenna clearances, conservative145mm cable model. No fixture CAD or real-cable/support/scattering qualification.',
      'reference_layouts':references(),'source_sha256':hashes}
    value=json.loads(json.dumps(value));path=OUT/'plan.json'
    if path.exists():assert read(path)==value,'Frozen continuation protocol differs'
    else:save(path,value)
    return value

def layouts():
    value=references()
    for c in read(OUT/'training-done.json')['finalists']:value[c['id']]=read(OUT/c['path'])
    assert len(value)==10 and all(physical_screen(c)['feasible'] for c in value.values())
    return value

if __name__=='__main__':freeze()
