"""Full-width layout exploration using the existing finite-call estimator.

Selection calls and final calls are independent. Packaging is a conservative
board/departure/straight-cable screen; it does not qualify new printed mounts.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import time
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / 'call-localization'))
sys.path.insert(0, str(HERE.parent / 'geometry-search'))
import simulate as sim
from physical import check_geometry, module_bodies

OUT = HERE / 'results'
BASE = json.loads((ROOT / 'mechanical/prototype-fixture-v5/inputs/operating-pose.json').read_text())
SCREEN_SEEDS = (63217, 80429)
FINAL_SEEDS = (27143, 96557)
SCREEN_SNRS = [-15., -10., 0.]
FINAL_SNRS = [-20., -15., -10., 0.]
SEARCH_SEED = 8102026
SOURCE_PATHS = [Path(__file__), HERE.parent/'call-localization/simulate.py',
                HERE.parent/'call-localization/analyze.py', HERE.parent/'narrowband-array/narrowband.py',
                HERE.parent/'geometry-search/physical.py', HERE.parent/'geometry-search/hardware_constraints.json',
                ROOT/'mechanical/prototype-fixture-v5/inputs/operating-pose.json']


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bindings():
    return {str(p.relative_to(ROOT)): digest(p) for p in SOURCE_PATHS}


class AtomicOutput:
    def __init__(self, path):
        self.path = Path(path)
    def exists(self):
        return self.path.exists()
    def read_text(self):
        return self.path.read_text()
    def write_text(self, text):
        tmp = self.path.with_suffix('.pending')
        tmp.write_text(text)
        tmp.replace(self.path)
    def __str__(self):
        return str(self.path)


def save(path, value):
    AtomicOutput(path).write_text(json.dumps(value, indent=2, allow_nan=False)+'\n')


def metrics(p):
    p = np.asarray(p)
    distances = np.linalg.norm(p[:, None]-p[None, :], axis=-1)
    return {'xyz_span_mm': np.ptp(p, axis=0).tolist(), 'maximum_baseline_mm': float(distances.max()),
            'minimum_pair_mm': float(distances[np.triu_indices(8, 1)].min())}


def candidate(name, family, positions, yaws, description):
    return {'id': name, 'family': family, 'positions_mm': np.round(positions, 4).tolist(),
            'module_yaw_deg': np.round(yaws, 4).tolist(),
            'controller_bottom_face_xyz_mm': BASE['controller_bottom_face_xyz_mm'],
            'description': description, **metrics(positions)}


def physical_screen(c):
    bodies = [b for i,(p,y) in enumerate(zip(c['positions_mm'], c['module_yaw_deg']))
              for b in module_bodies(p,y,i)]
    xy = np.concatenate([b['xy'] for b in bodies])
    bounds = {'x': [float(xy[:,0].min()), float(xy[:,0].max())],
              'y': [float(xy[:,1].min()), float(xy[:,1].max())]}
    within = bool(np.max(np.abs(xy[:,0])) <= 112 and np.max(np.abs(xy[:,1])) <= 78)
    if not within:
        return {'feasible': False, 'reasons': ['outside_frame_board_envelope'], 'board_envelope_mm': bounds,
                'mount_qualification': False}
    result = check_geometry(c, max_route_mm=145.)
    result.update(board_envelope_mm=bounds, mount_qualification=False,
                  note='New fixtures and actual curved cable paths are not included; straight-path rejection is not proof of impossibility.')
    return result


def hand_picked():
    p = np.array(BASE['positions_mm']); yaw=np.array(BASE['module_yaw_deg']); signs=np.sign(p[:,0])
    rows=[candidate('current-split', 'reference', p, yaw, 'Current v5 mic coordinates and lowered controller.')]
    for shift in (10,15,20):
        q=p.copy(); q[:,0]+=signs*shift
        rows.append(candidate('outward-shift-'+str(shift), 'hand-shift', q,yaw, f'Banks translated outward {shift}mm; existing yaws and heights.'))
    q=p.copy(); q[:,0]*=1.3
    rows.append(candidate('x-stretch-130', 'hand-stretch',q,yaw,'X coordinates stretched30%; unchanged Y/Z and connector orientation.'))
    q=p.copy(); q[:,0]*=1.4; y=np.where(np.abs(q[:,0])>65, signs*90,yaw)
    rows.append(candidate('x-stretch-140-mixed-jacks','hand-stretch',q,y,'X stretched40%; outer jacks inward, inner jacks outward.'))
    specifications=[
      ('wide-inward-banks',[90,83,94,85,-86,-94,-81,-91],[-50,-17,17,51,-53,-20,19,49],p[:,2]),
      ('wide-irregular-corners',[96,48,82,91,-58,-93,-45,-95],[-51,-18,19,52,-53,-16,17,50],[18,4,29,10,27,8,2,23]),
      ('wide-chevron',[94,73,76,95,-90,-69,-82,-94],[-54,-18,16,51,-50,-15,21,53],[2,29,8,20,26,5,22,12]),
    ]
    for name,x,yy,z in specifications:
        q=np.column_stack([x,yy,z]); y=np.where(np.abs(q[:,0])>65,np.sign(q[:,0])*90,-np.sign(q[:,0])*90)
        rows.append(candidate(name,'hand-wide',q,y,'Irregular wide banks; outer connectors inward; preserve useful height variation.'))
    angles=np.deg2rad([-160,-118,-70,-15,22,63,109,154]);q=np.column_stack([96*np.cos(angles),55*np.sin(angles),[6,25,12,29,2,20,9,30]])
    phi=np.rad2deg(np.arctan2(q[:,1],q[:,0]))
    rows.append(candidate('wide-irregular-ellipse','hand-ellipse',q,phi+90,'Wide irregular ellipse; connectors toward controller.'))
    ring=json.loads((HERE.parent/'geometry-search/results/fixture-v2-baseline.json').read_text())
    rows.append(candidate('old-ring-reference','reference',ring['positions_mm'],ring['module_yaw_deg'], 'Previously compared180mm ring; acoustic comparator, not a proposed new fixture.'))
    return rows


def random_candidate(rng, family, index):
    signs=np.array([1]*4+[-1]*4)
    yy=np.tile([-51.,-17.,17.,51.],2)+rng.uniform(-7,7,8)
    z=rng.uniform(0,31,8)
    if family=='random-wide-banks':
        x=signs*rng.uniform(67,97,8); y=signs*90+rng.uniform(-10,10,8)
    elif family=='random-mixed-banks':
        x=signs*rng.uniform(28,96,8)
        for offset in (0,4):
            outer=rng.choice(4,2,replace=False)+offset;x[outer]=signs[outer]*rng.uniform(82,96,2)
        y=np.where(np.abs(x)>65,signs*90,-signs*90)+rng.uniform(-10,10,8)
    else:
        a=np.deg2rad(np.arange(8)*45+rng.uniform(0,45)+rng.uniform(-12,12,8))
        x=rng.uniform(91,98)*np.cos(a);yy=rng.uniform(46,59)*np.sin(a)
        y=np.rad2deg(np.arctan2(yy,x))+90+rng.uniform(-8,8,8)
    q=np.column_stack([x,yy,z])
    return candidate(f'{family}-{index:04d}',family,q,y,'Seeded random full-width arrangement; no selection-call optimization yet.')


def generate(attempts=300, random_per_family=6):
    OUT.mkdir(exist_ok=True)
    rows=hand_picked()
    for c in rows:c['physical']=physical_screen(c)
    rng=np.random.default_rng(SEARCH_SEED);all_random=[];counts={}
    for family in ['random-wide-banks','random-mixed-banks','random-ellipse']:
        accepted=[];reasons=Counter()
        for i in range(attempts):
            c=random_candidate(rng,family,i);c['physical']=physical_screen(c);all_random.append(c)
            if c['physical']['feasible'] and c['xyz_span_mm'][0]>=150:
                accepted.append(c)
            else:reasons.update(c['physical']['reasons'] or ['X_span_below150mm'])
        # Random thinning, before any acoustic scores, rather than maximizing
        # aperture and accidentally favoring a regular/aliased arrangement.
        chosen=rng.choice(len(accepted),min(random_per_family,len(accepted)),replace=False)
        rows.extend(accepted[int(i)] for i in chosen)
        counts[family]={'attempted':attempts,'strict_body_and_straight_cable_pass_with_X_span150':len(accepted),
                        'waveform_screened':len(chosen),'rejection_reasons':dict(reasons)}
        print(family, counts[family],flush=True)
    report={'source_sha256':bindings(),'search_seed':SEARCH_SEED,'screen_seeds':list(SCREEN_SEEDS),
            'final_seeds':list(FINAL_SEEDS),'frame_board_envelope_mm':{'x':[-112,112],'y':[-78,78]},
            'cable_screen_limit_mm':145.,'hand_picked_count':len(hand_picked()),'families':counts,'candidates':rows,
            'status':'Point-layout and conservative packaging exploration; no new fixture qualified.'}
    save(OUT/'catalog.json',report);save(OUT/'random-attempts.json',all_random)
    print('Catalog',len(rows),'candidates',flush=True)


def load_catalog():
    d=json.loads((OUT/'catalog.json').read_text())
    if d['source_sha256']!=bindings():raise ValueError('Catalog sources changed; regenerate before mixing results')
    return d


def run_study(ids, path, count, seeds, snrs, resume=False, only_snrs=None):
    catalog=load_catalog();mapping={c['id']:c for c in catalog['candidates']}
    if len(set(ids))!=len(ids) or any(i not in mapping for i in ids):raise ValueError('Invalid geometry selection')
    bound={'sources':bindings(),'catalog_sha256':digest(OUT/'catalog.json'),'geometry_ids':ids}
    if resume and path.exists() and json.loads(path.read_text()).get('experiment_binding')!=bound:
        raise ValueError('Study binding changed; refusing stale resume')
    original_loader=sim.load_geometries;original_report=sim.make_report
    def loader():return {i:sim.CorrelationSearch(mapping[i]['positions_mm']) for i in ids}
    def report(*args,**kw):
        r=original_report(*args,**kw);r['experiment_binding']=bound
        r['stage']='selection' if tuple(seeds)==SCREEN_SEEDS else 'independent-final'
        return r
    sim.load_geometries=loader;sim.make_report=report
    try:return sim.run(count,AtomicOutput(path),seeds=seeds,snrs=snrs,resume=resume,only_snrs=only_snrs)
    finally:sim.load_geometries=original_loader;sim.make_report=original_report


def select(max_wide=4):
    d=load_catalog();s=json.loads((OUT/'screen.json').read_text());mapping={c['id']:c for c in d['candidates']}
    viable=[c for c in d['candidates'] if c['id'] not in ['current-split','old-ring-reference'] and c['physical']['feasible']]
    rows=[]
    for c in viable:
        m=s['summaries'][c['id']];rate=m['-15.0']['mixture']['large_error']['20']['fraction'];error=m['-10.0']['mixture']['error_deg']['p95']
        rows.append({'id':c['id'],'family':c['family'],'weak_large_error_rate':rate,'moderate_p95_deg':error,
                     'clean_p95_deg':m['0.0']['mixture']['error_deg']['p95'], 'baseline_mm':c['maximum_baseline_mm']})
    # Retain distinct choices on the robustness/resolution frontier, plus family
    # diversity. Final independent calls, not these noisy scores, decide ranking.
    frontier=[r for r in rows if not any(o['weak_large_error_rate']<=r['weak_large_error_rate'] and o['moderate_p95_deg']<=r['moderate_p95_deg'] and (o['weak_large_error_rate']<r['weak_large_error_rate'] or o['moderate_p95_deg']<r['moderate_p95_deg']) for o in rows if o is not r)]
    chosen=[]
    def add(r):
        if r['id'] not in chosen and len(chosen)<max_wide:chosen.append(r['id'])
    add(min(rows,key=lambda r:(r['weak_large_error_rate'],r['moderate_p95_deg'])))
    add(min(rows,key=lambda r:r['moderate_p95_deg']))
    random=[r for r in rows if r['family'].startswith('random')]
    if random:add(min(random,key=lambda r:(r['weak_large_error_rate'],r['moderate_p95_deg'])))
    hands=[r for r in rows if not r['family'].startswith('random')]
    if hands:add(min(hands,key=lambda r:(r['weak_large_error_rate'],r['moderate_p95_deg'])))
    for r in sorted(frontier,key=lambda r:(r['weak_large_error_rate'],r['moderate_p95_deg'])):add(r)
    for r in sorted(rows,key=lambda r:(r['weak_large_error_rate'],r['moderate_p95_deg'])):add(r)
    ids=['current-split',*chosen,'old-ring-reference']
    result={'ids':ids,'selection_screen_sha256':digest(OUT/'screen.json'),'catalog_sha256':digest(OUT/'catalog.json'),
            'criteria':'Low weak-SNR large-error rate and moderate-SNR p95; include random and deliberate designs; fresh calls for final.',
            'frontier':frontier,'screen_ranking':sorted(rows,key=lambda r:(r['weak_large_error_rate'],r['moderate_p95_deg']))}
    save(OUT/'selection.json',result);print('Final layouts',ids,flush=True)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['generate','screen','select','final'])
    ap.add_argument('--samples',type=int);ap.add_argument('--resume',action='store_true');ap.add_argument('--only-snrs',nargs='+',type=float)
    ap.add_argument('--attempts',type=int,default=300);ap.add_argument('--random-per-family',type=int,default=6)
    args=ap.parse_args()
    if args.stage=='generate':generate(args.attempts,args.random_per_family)
    elif args.stage=='select':select()
    else:
        ids=[c['id'] for c in load_catalog()['candidates']] if args.stage=='screen' else json.loads((OUT/'selection.json').read_text())['ids']
        r=run_study(ids,OUT/(args.stage+'.json'),args.samples or (8 if args.stage=='screen' else 128),
                    SCREEN_SEEDS if args.stage=='screen' else FINAL_SEEDS,
                    SCREEN_SNRS if args.stage=='screen' else FINAL_SNRS,args.resume,args.only_snrs)
        print('Completed',args.stage,'estimates',len(r['scenarios']),'seconds',round(r['elapsed_seconds'],1),flush=True)


if __name__=='__main__':main()
