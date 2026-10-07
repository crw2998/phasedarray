#!/usr/bin/env python3
"""Build compact review artifacts from completed common-scenario assessments."""
import hashlib,html,json,math,sys
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'narrowband-array'))
from narrowband import sample_scenarios
from physical import rectangle,HARDWARE
from inputs_fingerprint import solid_input_fingerprint
IDS=['fixture-v2-baseline','split-irregular-banks-0047','side-wired-nested-0028','staggered-interleaved-0257']
LABELS=['Existing 180 mm ring','Split irregular banks','Side-wired nested layout','Compact staggered banks']
COLORS=['#777777','#007c91','#be6b00','#824ec3']


def fmt(v,d=2): return f'{v:.{d}f}'


def svg_plot(candidates):
    w,h=950,330;svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">','<rect width="100%" height="100%" fill="white"/>','<style>text{font:12px sans-serif}</style>']
    for panel,key,title,limits in [(0,'competing_peak_db','Competing peak p95 (dB; lower is better)',(-5,0)),(1,'main_lobe_equivalent_diameter_deg','Half-power area-equivalent diameter p95 (degrees)',(0,90))]:
        ox=65+panel*455;oy=42;pw=365;ph=205;lo,hi=limits
        tx=lambda f:ox+(f-3500)/6000*pw
        ty=lambda v:oy+ph-(v-lo)/(hi-lo)*ph
        svg.append(f'<text x="{ox}" y="23">{title}</text>')
        for val in np.linspace(lo,hi,6):
            y=ty(val);svg.append(f'<path d="M{ox},{y}h{pw}" stroke="#ddd"/><text x="{ox-8}" y="{y+4}" text-anchor="end">{val:g}</text>')
        for f in range(3500,10000,1000):svg.append(f'<text x="{tx(f)}" y="{oy+ph+19}" text-anchor="middle">{f/1000:.1f}</text>')
        svg.append(f'<text x="{ox+pw/2}" y="{oy+ph+40}" text-anchor="middle">Frequency-bin center (kHz)</text>')
        for c,label,color in zip(candidates,LABELS,COLORS):
            values=[c['final_assessment']['frequency_bins'][f'{f}-{f+1000}'][key]['p95'] for f in range(3000,10000,1000)]
            coords=[(tx(f+500),ty(v)) for f,v in zip(range(3000,10000,1000),values)]
            svg.append('<polyline points="'+' '.join(f'{x},{y}' for x,y in coords)+f'" fill="none" stroke="{color}" stroke-width="2"/>')
            for x,y in coords:svg.append(f'<circle cx="{x}" cy="{y}" r="3" fill="{color}"/>')
    for i,(label,col) in enumerate(zip(LABELS,COLORS)):
        x=30+(i%2)*465;y=302+(i//2)*19
        svg.append(f'<path d="M{x},{y-4}h20" stroke="{col}" stroke-width="3"/><text x="{x+28}" y="{y}">{label}</text>')
    svg.append('</svg>');return ''.join(svg)


def svg_layouts(candidates):
    w=1030;rh=310;svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{rh*3+45}" viewBox="0 0 {w} {rh*3+45}">','<rect width="100%" height="100%" fill="white"/>','<style>text{font:12px sans-serif}</style>']
    for row,(c,label,color) in enumerate(zip(candidates[1:],LABELS[1:],COLORS[1:])):
        top=row*rh;scale=1.6
        svg.append(f'<text x="20" y="{top+22}" font-weight="bold">{label}: acoustic ports and actual board poses</text>')
        for view,ox,oy in [(0,245,top+150),(1,755,top+190)]:
            project=lambda p:(ox+p[0]*scale,oy-p[1 if view==0 else 2]*scale)
            def polyline(points,stroke,fill='none',dash='',opacity=1):
                coords=[project(p) for p in points]; return '<polyline points="'+' '.join(f'{x},{y}' for x,y in coords)+f'" stroke="{stroke}" fill="{fill}" stroke-dasharray="{dash}" opacity="{opacity}"/>'
            ctrl=np.array(c['controller_bottom_face_xyz_mm']);xmin,xmax=ctrl[0]+np.array([-45,45]);ymin,ymax=ctrl[1]+np.array([-47,47]);z=ctrl[2]
            cp=[[xmin,ymin,z],[xmax,ymin,z],[xmax,ymax,z],[xmin,ymax,z],[xmin,ymin,z]] if view==0 else [[xmin,ctrl[1],z],[xmax,ctrl[1],z],[xmax,ctrl[1],z-15.6],[xmin,ctrl[1],z-15.6],[xmin,ctrl[1],z]]
            svg.append(polyline(cp,'#444','#eee'))
            if view==0:
                ax=np.array([-24,24])+ctrl[0];ay=np.array([30.75,66.75])+ctrl[1];ap=[[ax[0],ay[0],0],[ax[1],ay[0],0],[ax[1],ay[1],0],[ax[0],ay[1],0],[ax[0],ay[0],0]]
                svg.append(polyline(ap,'#228833','none','4 3',.7))
            for p,yaw in zip(c['positions_mm'],c['module_yaw_deg']):
                for bounds,zlow,zhigh in [(HARDWARE['module']['pcb_local_xy_bounds'],p[2]-1.6,p[2]),(HARDWARE['module']['rj45_body_local_xy_bounds'],p[2]-15.6,p[2]-1.6)]:
                    xy=rectangle(bounds,p,yaw)
                    if view==0:points=[[a,b,zlow] for a,b in list(xy)+[xy[0]]]
                    else:points=[[xy[:,0].min(),p[1],zlow],[xy[:,0].max(),p[1],zlow],[xy[:,0].max(),p[1],zhigh],[xy[:,0].min(),p[1],zhigh],[xy[:,0].min(),p[1],zlow]]
                    svg.append(polyline(points,'#bbb','#eee','',.65))
            for route in c['physical_final']['cables']:svg.append(polyline(route['polyline_xyz_mm'],color,'none','4 2',.7))
            for i,p in enumerate(c['positions_mm']):
                x,y=project(p);svg.append(f'<circle cx="{x}" cy="{y}" r="4" fill="{color}"/><text x="{x+6}" y="{y-5}">{i+1}</text>')
            svg.append(f'<text x="{ox-80}" y="{top+rh-23}">{"Top view: X/Y" if view==0 else "Side view: X/Z (Y projected)"}; mm</text>')
        svg.append(f'<text x="20" y="{top+rh-5}">Dashed lines: conservative cable centerlines; green box: projected antenna exclusion. Printed mounts are not modeled.</text>')
    svg.append('</svg>');return ''.join(svg)


def validate_acoustic_assessment(candidate):
    r=candidate['final_assessment'];p=np.asarray(candidate['positions_mm'],dtype=float)
    if not np.array_equal(np.asarray(r['geometry']['positions_mm'],dtype=float),p):
        raise ValueError(f"{candidate['id']}: acoustic assessment coordinates are stale; reassess this geometry")
    digest=hashlib.sha256(np.asarray(p,dtype='<f8').tobytes()).hexdigest()
    if digest != r['geometry']['sha256_float64_le']:
        raise ValueError(f"{candidate['id']}: acoustic assessment coordinate digest is invalid")


def validate_solid_assessment(candidate,physical,oracle):
    if oracle is None or not oracle.get('passed'):
        raise ValueError(f"{candidate['id']}: missing or failed independent solid verification")
    expected=solid_input_fingerprint(candidate,physical)
    if oracle.get('input_fingerprint_sha256') != expected:
        raise ValueError(f"{candidate['id']}: missing/stale independent solid input fingerprint; rerun verification for current poses/routes/constraints")


def main():
    results=HERE/'results';candidates=[json.loads((results/(name+'.json')).read_text()) for name in IDS]
    ns={c['final_assessment']['settings']['samples_per_seed'] for c in candidates}
    settings={(tuple(c['final_assessment']['settings']['seeds']),c['final_assessment']['settings']['speed_m_s']) for c in candidates}
    if len(ns)!=1 or len(settings)!=1:raise ValueError('Final comparison requires identical sample counts/seeds/speed for common scenarios')
    n=ns.pop();seeds=candidates[0]['final_assessment']['settings']['seeds']
    scenarios=[s for seed in seeds for s in sample_scenarios(n,seed)]
    digest=hashlib.sha256(json.dumps(scenarios,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    records=[]
    for c,label in zip(candidates,LABELS):
        r=c['final_assessment'];s=r['summary'];p=np.array(c['positions_mm']);physical=c['physical_final'];oracle_path=results/(c['id']+'-solids.json')
        validate_acoustic_assessment(c)
        oracle=json.loads(oracle_path.read_text()) if oracle_path.exists() else None
        if c['id'] != 'fixture-v2-baseline': validate_solid_assessment(c,physical,oracle)
        bodygaps=[v['distance_mm'] for v in oracle['checks'] if v['check'].startswith('module_') and '_module_' in v['check']] if oracle else []
        records.append({'id':c['id'],'label':label,'positions_mm':c['positions_mm'],'module_yaw_deg':c['module_yaw_deg'],'controller_bottom_face_xyz_mm':c['controller_bottom_face_xyz_mm'],
                        'aperture_mm':r['geometry']['aperture_mm'],'minimum_spacing_mm':r['geometry']['minimum_spacing_mm'],'xyz_span_mm':np.ptp(p,axis=0).tolist(),
                        'summary':s,'frequency_bins':r['frequency_bins'],'endpoint_summary':r['endpoint_summary'],'settings':r['settings'],
                        'pooled_stable':r['monte_carlo_stability']['monte_carlo_stable'],'frequency_bins_stable':r['frequency_band_stability']['stable'],
                        'search_stable':r['search_convergence']['stable'],'sequential_stopping':r['sequential_stopping'],
                        'physical_screen':physical,'independent_solid_checks':{'passed':oracle['passed'],'checks':len(oracle['checks']),'minimum_body_gap_mm':min(bodygaps),'cable_crossings':len(oracle['cable_crossings_requiring_routing_review']),'input_fingerprint_sha256':oracle['input_fingerprint_sha256']} if oracle else None})
    if not all(rec['pooled_stable'] and rec['frequency_bins_stable'] and rec['search_stable'] for rec in records):
        raise ValueError('A final geometry has unresolved convergence flags; inspect before generating approval prose')
    baseline_150=json.loads((results/'fixture-v2-baseline-cables150.json').read_text())
    comparison={'baseline_nominal150_cable_screen':baseline_150,'common_random_scenarios':{'samples_per_seed':n,'seeds':seeds,'random_samples':n*len(seeds),'fixed_endpoint_probes_counted_separately':10*len(seeds),'scenario_list_sha256':digest},'geometries':records}
    (results/'comparison.json').write_text(json.dumps(comparison,indent=2)+'\n')
    (HERE/'frequency-comparison.svg').write_text(svg_plot(candidates))
    (HERE/'candidate-layouts.svg').write_text(svg_layouts(candidates))
    lines=['# Narrowband geometry comparison','',f'The three revised arrangements improve competing-lobe statistics over the existing ring, but sacrifice angular resolution. **None eliminates strong alternative directions across the entire 3–10 kHz band.** All final comparisons use the same {n*len(seeds):,} area-uniform random upper-hemisphere direction/frequency scenarios ({n} per independent seed {seeds}), plus {10*len(seeds)} separately counted fixed endpoint probes. All population, seven individual frequency-bin, and checked steering-search stability requirements passed.','',
           'The split irregular banks are the most useful next prototype of this shortlist: they materially reduce nearly equal competing peaks while preserving more resolution than the compact banks. The nested arrangement is a nearby alternative. The compact staggered layout has weaker separated lobes but a substantially broader main response at low frequency. These are alternatives for a new multipart fixture; **the existing v2 cartridges and printed mounts are not qualified for these coordinates.**','',
           '| Geometry | Competitor median / p95 / observed worst, dB | Cases ≥−1 dB / ≥−3 dB | Half-power equivalent diameter p95 | Main-region max radius p95 | Max cable screen |','|---|---|---|---|---|---|']
    for rec in records:
        s=rec['summary'];pk=s['competing_peak_db'];ex=s['competing_peak_exceedance'];cable=rec['physical_screen'].get('route_max_mm')
        lines.append(f"| {rec['label']} | {pk['p50']:.2f} / {pk['p95']:.2f} / {pk['worst']:.2f} | {100*ex['-1']['fraction']:.2f}% / {100*ex['-3']['fraction']:.2f}% | {s['main_lobe_equivalent_diameter_deg']['p95']:.1f}° | {s['main_lobe_max_radius_deg']['p95']:.1f}° | {cable:.1f} mm |" if cable is not None else f"| {rec['label']} | {pk['p50']:.2f} / {pk['p95']:.2f} / {pk['worst']:.2f} | {100*ex['-1']['fraction']:.2f}% / {100*ex['-3']['fraction']:.2f}% | {s['main_lobe_equivalent_diameter_deg']['p95']:.1f}° | {s['main_lobe_max_radius_deg']['p95']:.1f}° | Fails strict 130 mm target |")
    lines+=['','Equivalent diameter is the diameter of a spherical cap with the connected half-power region\'s area. It is **not an azimuth/elevation beamwidth**; the region can be elongated or truncated at the horizon. The maximum radius and distant-response metrics expose that distinction. These widths are beam-shape/angular-separation measures, **not predicted bearing error**; a calibrated high-SNR single-source fit could locate more precisely than the beam width, but that requires a noise/error model. Similarly, the fraction with strong competing peaks is **not a measured probability of localization failure**. Competing peaks are measured outside the connected half-power region. Broad beams can merge responses and appear to have fewer competitors; they cannot be judged by that statistic alone.','',
            '![Band comparison](frequency-comparison.svg)','',
            '| Geometry | 3–4 kHz diameter p95 | 9–10 kHz competitor p95 | Distant-response p95 beyond 10° / 20° / 30° | Merged half-power peak scenarios |','|---|---|---|---|---|']
    for rec in records:
        s=rec['summary'];f=rec['frequency_bins'];d=s['distant_max_db'];lines.append(f"| {rec['label']} | {f['3000-4000']['main_lobe_equivalent_diameter_deg']['p95']:.1f}° | {f['9000-10000']['competing_peak_db']['p95']:.2f} dB | {d['10']['p95']:.2f} / {d['20']['p95']:.2f} / {d['30']['p95']:.2f} dB | {s['merged_half_power_peak_samples']} / {s['samples']} |")
    lines+=['','Distant-response values include the main-lobe skirt. They are discrimination measures, not sidelobe levels. Frequency bins have roughly equal populations; their individual results are in [comparison.json](results/comparison.json). Fixed horizon/zenith/end-band probes are reported separately from population probabilities.','',
            '| Geometry | Aperture / closest pair | Acoustic XYZ span | Endpoint observed worst competitor | ≥−1 dB descriptive 95% interval |','|---|---|---|---|---|']
    for rec in records:
        interval=rec['summary']['competing_peak_exceedance']['-1']['wilson_95_interval'];span=rec['xyz_span_mm'];pk=rec['endpoint_summary']['competing_peak_db']['worst'];lines.append(f"| {rec['label']} | {rec['aperture_mm']:.1f} / {rec['minimum_spacing_mm']:.1f} mm | {span[0]:.1f} × {span[1]:.1f} × {span[2]:.1f} mm | {pk:.2f} dB | {100*interval[0]:.2f}–{100*interval[1]:.2f}% |")
    lines+=['','## Packaging and positioning','',
            'Every proposed arrangement uses eight of the already ordered D1 module PCBs and the E4 controller. Acoustic opening coordinates use the actual bottom-port opening at local (14.68, 23) mm, not the MEMS package center. Each saved pose includes the board yaw and controller position, with an optimized one-to-one controller-port assignment. Coordinates and plots use body-relative X/Y/Z; harness azimuth is mathematical `atan2(y,x)` from +X toward +Y. Register the fixture axes to ENU before using compass bearings: for X=east/Y=north, compass azimuth is `(90 - mathematical_azimuth) % 360`. [candidate-layouts.svg](candidate-layouts.svg) shows board and cable projections.','',
            'The screening target is a maximum **130 mm** route estimate against nominal 150 mm cables. The estimate includes 20 mm straight departure at each connector plus 20 mm extra bend/slack allowance, then the distance between departure endpoints. Final screens use 3 mm cable radii, 6 mm connector-departure envelopes, conservative board/component bodies, the expanded controller antenna exclusion, 1 mm body clearance and 1.5 mm upward acoustic-port clearance. Bodies, cables and boots must not block those port columns. This is more informative than acoustic-point distance or cable length alone.','']
    for rec in records[1:]:
        oracle=rec['independent_solid_checks'];physical=rec['physical_screen'];lines.append(f"- **{rec['label']}:** {physical['route_max_mm']:.2f} mm maximum route estimate, leaving {physical['minimum_nominal_margin_mm']:.2f} mm against nominal cable length. Independent OpenCASCADE verification passed {oracle['checks']} checks; minimum module body gap {oracle['minimum_body_gap_mm']:.2f} mm; {oracle['cable_crossings']} assigned cable crossings found. [Coordinates and mapping](results/{rec['id']}-coordinates.csv), [full pose/results](results/{rec['id']}.json), [solid checks](results/{rec['id']}-solids.json).")
    lines += ['',f"The existing ring passes a relaxed 150 mm route ceiling at {baseline_150['route_max_mm']:.2f} mm maximum estimated route, leaving only {baseline_150['minimum_nominal_margin_mm']:.2f} mm nominal margin. It fails the preferred 130 mm screen. This is the same geometric/slack model with only the ceiling changed; [baseline cable report](results/fixture-v2-baseline-cables150.json)."]
    lines+=['','The small body gaps leave little room for generic clamps or locator features. A new fixture must deliberately place those features where the boards and connectors permit them; precisely locating the **acoustic openings** remains essential. Coordinates are nominal targets, not measured microphone positions. Actual cable length convention, plug boots, bend radii, strain relief, printed mount clearances, assembly tolerances and post-assembly coordinate measurement remain to be verified. No fixture is ready to print from these point-only pose proposals.','',
            '![Candidate board and cable projections](candidate-layouts.svg)','',
            '## Search coverage and reproducibility','',
            'The initial six families used 400 seeded attempts each, with up to 20 common-scenario acoustic screens per family. Those initial mechanical screens used **2.5 mm cable and departure envelopes**, and deferred cable-to-port-column checks; their pass counts are exploration counts, not final qualification. Initial acoustic screens used 32 random scenarios plus endpoints, a 6° steering grid and four refined competing peaks. Independent validation screens used 96 scenarios, a 4° grid and eight refinements. The shortlist retained competing-peak/area-resolution Pareto choices plus a weighted family representative, rather than a single winner by lobe level.','',
            'Additional side-wired nested and taller families used the strict final 3/6 mm and acoustic-clearance screens from the outset. They explored 350 and 180 attempts, respectively. In total there were **2,930 random pose attempts, 152 candidate acoustic screens and 18 independent shortlist validation screens**, plus baseline screens. This is a useful constrained search, not an exhaustive geometric optimum. The radial inward-connector reduced-ring family had no initial cable/obstacle-feasible cases; this does not exclude every possible reduced ring or connector orientation. Taller mutations explored 0–47 mm microphone height and controller face Z −22 to −18 mm, but did not improve the selected resolution/lobe tradeoffs enough to justify another final candidate.','',
            'The final assessment seeds are independent of both selection phases. Population sample counts were doubled until pooled and every 1 kHz bin stabilized; final common-scenario comparisons use the largest accepted count across finalists. Steering checks repeat selected severe lobe, width, radius, merged-region and horizon/zenith cases with half the grid spacing and twice the refinement count. The full stop flags, individual frequency bins, descriptive Wilson intervals and measured refinement differences remain in each result. Random sampling and finite meshes do **not** certify a mathematical worst case or arbitrarily rare ambiguity. Report generation rejects acoustic results with stale coordinates and independent solid reports whose input fingerprints no longer match poses, cable routes, radius/clearance settings or hardware constraints.','',
            '```sh','python3 -m unittest discover -s analysis/narrowband-array -v','python3 -m unittest discover -s analysis/geometry-search -v','python3 analysis/geometry-search/extract_hardware.py','python3 analysis/geometry-search/search_geometries.py --attempts-per-family 400 --screen-per-family 20','python3 analysis/geometry-search/extend_search.py','python3 analysis/geometry-search/height_search.py',f"python3 analysis/geometry-search/finalize.py {' '.join(IDS)} --min-samples {n} --max-samples {n}",'# Run the next checks using Python with FreeCAD and Part available:',
            'for name in split-irregular-banks-0047 side-wired-nested-0028 staggered-interleaved-0257; do',
            '  python3 analysis/geometry-search/verify_solids.py \\',
            '    "analysis/geometry-search/results/$name.json" \\',
            '    "analysis/geometry-search/results/$name-cables.json" \\',
            '    --output "analysis/geometry-search/results/$name-solids.json"',
            'done','python3 analysis/geometry-search/make_report.py','```','',
            'To assess a new point geometry quickly, use `screen_geometry` from [the harness](../narrowband-array/README.md); repeat final checks with independent seeds. To assess an existing-board pose, use `check_geometry` from `physical.py` with the default strict radii. `hardware_constraints.json` records the reviewed PCB hashes and assumptions; `extract_hardware.py` verifies those snapshots. The independent FreeCAD/OpenCASCADE verification is optional for using the acoustic harness and requires the existing local FreeCAD Python libraries.','',
            'The ideal model assumes equal gains, perfect channel calibration/synchronization, omnidirectional microphones, sound speed 343 m/s and far-field single-source plane waves. It excludes PCB/fixture scattering, reflections, noise, near-field sources and simultaneous callers. The tested field of view is the upper hemisphere; all shortlisted point sets have rank three, but this does not qualify full-sphere up/down separation. Narrowband frequencies are assessed individually, with no broadband averaging used to rescue a geometry.']
    (HERE/'README.md').write_text('\n'.join(lines)+'\n')
    # Standalone preview: no external assets and no new listening service.
    table='<table><tr><th>Geometry</th><th>Competing peak p95</th><th>≥−1 dB</th><th>Diameter p95</th><th>Cable screen</th></tr>'
    for rec in records:
        s=rec['summary'];p=rec['physical_screen'];table+=f'<tr><td>{html.escape(rec["label"])}</td><td>{s["competing_peak_db"]["p95"]:.2f} dB</td><td>{100*s["competing_peak_exceedance"]["-1"]["fraction"]:.2f}%</td><td>{s["main_lobe_equivalent_diameter_deg"]["p95"]:.1f}°</td><td>{str(round(p["route_max_mm"],1))+" mm" if p.get("feasible") else "Outside130 mm target"}</td></tr>'
    table+='</table>'
    page='<!doctype html><html><head><meta charset="utf-8"><title>Narrowband microphone geometry comparison</title><style>body{font:16px system-ui;max-width:1100px;margin:30px auto;padding:0 20px;color:#223}table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:8px;text-align:left}svg{max-width:100%;height:auto}</style></head><body><h1>Narrowband geometry comparison,3–10 kHz</h1><p>Improved competing-lobe levels come with broader main responses. None of these layouts eliminates strong alternative directions across the entire band. These are mechanically screened poses for a new fixture, not printable fixture CAD.</p><p>Half-power widths describe angular beam shape and source separation, not predicted bearing error. A calibrated high-SNR single-source fit may be more precise than that width. The fraction with strong competing peaks is not a measured probability of localization failure.</p>'+table+f'<p>{n*len(seeds):,} common random upper-hemisphere scenarios; {10*len(seeds)} fixed boundary/end-band probes counted separately. Pooled, all frequency-bin and checked steering-search stability criteria passed. Finite random samples are not global worst-case bounds.</p>'+svg_plot(candidates)+svg_layouts(candidates)+'<p>Current-board bodies and3mm/6mm cable/connector envelopes independently verified. Actual mounts, precision locators, boots/bends, scattering and measurement remain to be completed.</p></body></html>'
    (HERE/'preview.html').write_text(page)
    print('Report written',n*len(seeds),'random scenarios',digest)

if __name__=='__main__':main()
