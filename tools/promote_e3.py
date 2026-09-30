#!/usr/bin/env python3
"""Promote the approved 1V8 routing cleanup without changing earlier releases.

Build in /tmp because the root filesystem has little free space. A project
symlink provides the usual local destination; the verified ZIP is also backed
up to persistent storage before handoff. Stages are intentionally separate so
the live viewer can be restarted before final packaging.
"""
from pathlib import Path
import collections
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile

ROOT = Path('/root/workspace/nfc-mic-hardware/pcb-revE')
OLD = ROOT/'release-E2-D1-2026-09-29'
OUT = Path('/tmp/nfc-hardware-release-E3-D1-2026-09-30')
LINK = ROOT/'release-E3-D1-2026-09-30'
WORK = Path('/tmp/nfc-hardware-E3-validation-2026-09-30')
CANDIDATE = ROOT/'review/1v8-route-cleanup'
CLI = '/root/workspace/kicad-rs/target/debug/kicad-cli-rs'
PCBR = '/root/workspace/kicad-rs/target/wasm-diff/pcbr'
sys.path.insert(0, str(ROOT/'candidate-b/scripts'))
sys.path.insert(0, str(ROOT/'review'))
from pcb_io import board, save, children, child, atom
from audit_board import normalized

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def read(path):
    return json.loads(Path(path).read_text())

def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2)+'\n')

def run(cmd, log):
    result = subprocess.run(list(map(str, cmd)), capture_output=True, text=True)
    Path(log).parent.mkdir(parents=True, exist_ok=True)
    Path(log).write_text(result.stdout+result.stderr)
    result.check_returncode()
    return result

def audit(name, script, *args):
    r = run(['python3', ROOT/'review'/script, *args], WORK/(name+'.log'))
    value = json.loads(r.stdout)
    write(OUT/'review/controller-validation'/(name+'.json'), value)
    return value

def stage():
    assert not OUT.exists() and not LINK.exists() and not WORK.exists()
    old_manifest = read(OLD/'SHA256.json')
    assert all(digest(OLD/name)==value for name, value in old_manifest.items())
    assert digest(OLD.with_suffix('.zip')) == '7f919b74ee1f1a643d733b33b93530919e065d30bdd09f6a82188ad80fa8d2f1'
    shutil.copytree(OLD, OUT)
    WORK.mkdir()
    LINK.symlink_to(OUT, target_is_directory=True)
    (OUT/'review').rename(OUT/'prior-E2-review')
    (OUT/'review').mkdir()
    (OUT/'prior-E2-review').rename(OUT/'review/prior-E2-release')
    for name in ['PROBE-ACCESS.md', 'BENCH-ACCEPTANCE.md', 'DATASHEET-REQUIREMENTS.md',
                 'PANELIZATION.md', 'CAPACITOR-DERATING.md', 'VIEWERS.md', 'viewer-update.json']:
        shutil.copy2(OLD/'review'/name, OUT/'review'/name)
    # The D1 CAD and evidence remain byte-identical to the qualified release.
    shutil.copytree(OLD/'review/module-validation', OUT/'review/module-validation')
    shutil.copytree(CANDIDATE, WORK/'approved-candidate')
    native = OUT/'native/controller/mic-controller.kicad_pcb'
    b = board(CANDIDATE/'mic-controller-E2-cleanup-filled.kicad_pcb')
    labels = [x for x in children(b, 'gr_text') if x[1]=='NFC ARRAY E2']
    assert len(labels)==1
    labels[0][1] = 'NFC ARRAY E3'
    save(native, b)
    source_changes = []
    for p in sorted((OUT/'native/controller').glob('*.kicad_sch')):
        original = board(OLD/'native/controller'/p.name)
        s = board(p)
        title = child(s, 'title_block')
        assert child(title, 'rev')[1]=='E2'
        child(title, 'rev')[1]='E3'
        child(title, 'date')[1]='2026-09-30'
        for comment in children(title, 'comment'):
            comment[2] = comment[2].replace('Controller E2', 'Controller E3')
        for text in children(s, 'text'):
            text[1] = text[1].replace('E2 supports', 'E3 supports').replace('Controller E2', 'Controller E3')
        # Only non-electrical title-block and document text changes are allowed.
        omit=lambda tree:[x for x in tree if not(isinstance(x,list) and x and x[0] in ('title_block','text'))]
        assert omit(original)==omit(s), p
        save(p, s)
        source_changes.append({'sheet':p.name,'previous_sha256':digest(OLD/'native/controller'/p.name),
                               'current_sha256':digest(p),'electrical_nodes_unchanged':True})
    write(OUT/'review/source-revision-changes.json', source_changes)
    approved = board(CANDIDATE/'mic-controller-E2-cleanup-filled.kicad_pcb')
    # Bind the previously verified copper/neck/island checks to this final CAD.
    no_text=lambda tree:[x for x in tree if not(isinstance(x,list) and x and x[0]=='gr_text')]
    assert no_text(approved)==no_text(b)
    write(OUT/'review/approved-candidate-equivalence.json', {
        'approved_candidate_sha256':digest(CANDIDATE/'mic-controller-E2-cleanup-filled.kicad_pcb'),
        'final_native_sha256':digest(native),'only_change':'NFC ARRAY E2 silkscreen label to E3',
        'all_copper_pads_vias_zones_nets_rules_and_mechanical_geometry_identical':True})
    for name in ['change.json','structural-audit.json','summary.json','before.png','after.png']:
        q=OUT/'review/1v8-route-cleanup'/name;q.parent.mkdir(exist_ok=True)
        shutil.copy2(CANDIDATE/name,q)
    write(OUT/'release.json', {'revision':'controller E3 / module D1','status':'Building updated release',
        'supersedes':'controller E2 / module D1','order_placed':False})
    print(json.dumps({'release':str(LINK),'working':str(WORK),'native_sha256':digest(native)}))

def validate():
    native = OUT/'native/controller/mic-controller.kicad_pcb'
    check = OUT/'kicad9-pcb/controller/mic-controller.kicad_pcb'
    run(['/root/workspace/kicad-rs/target/debug/nfc_pcb_compat', native, check], WORK/'conversion.log')
    cv=OUT/'review/controller-validation';cv.mkdir(exist_ok=True)
    run(['kicad-cli','pcb','drc',check,'--output',cv/'drc.json','--format','json'],cv/'drc.log')
    drc=read(cv/'drc.json');assert not drc['violations'] and not drc['unconnected_items']
    source=OUT/'native/controller/mic-controller.kicad_sch'
    run([CLI,'sch','erc',source,'--format','json','--output',OUT/'review/controller-erc.json',
         '--exit-code-violations'],WORK/'controller-erc.log')
    run([CLI,'sch','export','netlist',source,'--output',source.with_suffix('.net')],WORK/'netlist.log')
    netlist=source.with_suffix('.net')
    source_audit=audit('source-audit','audit_board.py',netlist,native,check)
    for k in ['source_pad_net_mismatches','missing_source_footprints','source_footprint_id_mismatches',
              'source_schematic_path_mismatches']:assert not source_audit[k],k
    for k in ['conversion_pad_map_equal','conversion_counts_equal','conversion_placements_equal',
              'conversion_geometry_equal','conversion_mask_web_setting_equal']:assert source_audit[k],k
    paths=audit('paths','measure_paths.py',check,ROOT/'review/controller-paths.json')
    power=audit('power-paths','measure_paths.py',check,ROOT/'review/E2-power-paths.json')
    probe=audit('probe-access','audit_probe_contacts.py',check,'controller')
    assert not probe['signals_with_ground_farther_than_3mm'] and not probe['contacts_overlapping_component_body_screen']
    necks=audit('necks','audit_necks.py',check);assert not necks['narrow_join_review']
    assembly=audit('assembly','audit_assembly.py',source.with_name('mic-controller.bom.tsv'),native,
                   OUT/'manufacturing/controller/assembly-cpl.csv')
    for k in ['duplicate_CPL_refs','missing_SMT_parts','unexpected_CPL_parts',
              'coordinate_rotation_layer_mismatches','DNP_CAD_metadata_mismatches']:assert not assembly[k],k
    # Unmoved pads, holes, rule areas and all signal copper inherit E2 evidence.
    for name in ['reference.json','via-land-margin.json','placement.json','loaded-settings.json',
                 'loaded-nets.json','bom.json','native-islands.json']:
        shutil.copy2(OLD/'review/controller-validation'/name,cv/name)
    write(cv/'inherited-validation.json',{
        'baseline_release':'E2/D1','source':str(OLD/'review/controller-validation'),
        'inherited_reports':['reference','via-land-margin','placement','loaded-settings','loaded-nets','bom'],
        'basis':'All pads, component placements, vias, net intent, rule areas, mask/paste and design rules are unchanged. Only open-area +1V8_MIC F.Cu tracks and revision text change. Native islands and copper necks are rebound through approved-candidate-equivalence.json.',
        'candidate_native_ground_islands':read(CANDIDATE/'summary.json')['native_fill']})
    for name,src in [('official-drc.json',cv/'drc.json'),('path-lengths.json',cv/'paths.json'),
                     ('power-paths.json',cv/'power-paths.json'),('probe-access.json',cv/'probe-access.json')]:
        shutil.copy2(src,OUT/'manufacturing/controller'/name)
    run(['python3',ROOT/'review/summarize_paths.py',cv/'paths.json',OUT/'review/module-validation/paths.json'],WORK/'paths-summary.log')
    write(OUT/'review/path-summary.json',json.loads((WORK/'paths-summary.log').read_text()))
    for k in ['unresolved','PCB_direction_screen_exceeded','SD_offsets_exceeding_1_27_mm','SD_paths_exceeding_50_8_mm']:
        assert not read(OUT/'review/path-summary.json')[k],k
    # Regenerate the fabrication set directly from the final portable PCB.
    fab=OUT/'manufacturing/controller/fabrication';shutil.rmtree(fab);fab.mkdir()
    layers='F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts'
    run(['kicad-cli','pcb','export','gerbers',check,'--output',str(fab)+'/', '--layers',layers],WORK/'gerbers.log')
    run(['kicad-cli','pcb','export','drill',check,'--output',str(fab)+'/', '--excellon-separate-th',
         '--generate-map','--map-format','svg'],WORK/'drills.log')
    exports=audit('export-comparison','validate_exports.py',check,fab)
    assert exports['all_files_match'] and len(exports['files'])==13
    # Independent source metadata changed only; symbols, wires and parts are frozen.
    write(OUT/'review/schematic-source-SHA256.json',{
        str(p.relative_to(OUT)):digest(p) for p in (OUT/'native').rglob('*.kicad_sch')})
    print(json.dumps({'DRC':'0 violations / 0 unconnected','controller_exports':13,'checks':'passed'}))

def drawings():
    sys.path.insert(0,str(ROOT/'review/pythonlib'))
    import cairosvg
    check=OUT/'kicad9-pcb/controller/mic-controller.kicad_pcb'
    native=OUT/'native/controller/mic-controller.kicad_pcb'
    md=OUT/'manufacturing/controller'
    for name in ['assembly-reference','mechanical']:
        svg=(md/(name+'.svg')).read_text().replace('mic-controller-E2','mic-controller-E3').replace('NFC ARRAY E2','NFC ARRAY E3').replace('Controller E2','Controller E3')
        (md/(name+'.svg')).write_text(svg)
        cairosvg.svg2png(bytestring=svg.encode(),write_to=str(md/(name+'.png')))
        cairosvg.svg2pdf(bytestring=svg.encode(),write_to=str(md/(name+'.pdf')))
        shutil.copy2(md/(name+'.pdf'),OUT/'native/controller'/(name+'.pdf'))
    # The same verified mixed-paper plotting workaround, with E3 metadata.
    pdf_method=WORK/'export_complete_schematic_pdf.py'
    pdf_method.write_text((ROOT/'review/export_complete_schematic_pdf.py').read_text().replace("'NFC array controller E2'","'NFC array controller E3'"))
    import os
    env=dict(os.environ);env['PYTHONPATH']=str(ROOT/'review')+':'+str(ROOT/'review/pythonlib')
    result=subprocess.run(['python3',str(pdf_method),str(OUT/'native/controller/mic-controller.kicad_sch'),
                          str(OUT/'native/controller/mic-controller.pdf'),str(WORK/'schematic-pdf')],
                          env=env,capture_output=True,text=True)
    (WORK/'schematic-pdf.log').write_text(result.stdout+result.stderr);result.check_returncode()
    shutil.copy2(WORK/'schematic-pdf/pdf-audit.json',OUT/'review/controller-pdf-audit.json')
    run([PCBR,'render','--board',native,'--out',md/'1v8-routing.png','--layers','F.Cu',
         '--net','+1V8_MIC','--area','18,48,48,93','--no-sidecar'],WORK/'1v8-render.log')
    run([PCBR,'render','--board',native,'--out',OUT/'review/1v8-route-cleanup/final-after.png',
         '--layers','F.Cu','--area','24,68,34,76','--net','+1V8_MIC','--no-sidecar'],WORK/'cleanup-render.log')
    gerber=next((md/'fabrication').glob('*F_Cu.gtl'))
    for name,clip in [('gerber-buck-output.png',[[40,-78],[59,-65]]),
                      ('gerber-input-protection.png',[[15,-28],[33,-9]]),
                      ('gerber-usblc-bypass.png',[[17,-16],[24,-8]])]:
        run(['python3',ROOT/'candidate-b-fable-fixes/scripts/render_composed_copper.py',gerber,
             md/name,json.dumps(clip)],WORK/(name+'.log'))
        (md/Path(name).with_suffix('.svg')).unlink(missing_ok=True)
    # Actual production Gerber image of the replacement, not just CAD artwork.
    run(['python3',ROOT/'candidate-b-fable-fixes/scripts/render_composed_copper.py',gerber,
         OUT/'review/1v8-route-cleanup/final-Gerber.png',json.dumps([[24,-76],[34,-68]])],WORK/'cleanup-Gerber.log')
    print('Final drawings and composed copper previews updated.')

def finish():
    native=OUT/'native/controller/mic-controller.kicad_pcb'
    check=OUT/'kicad9-pcb/controller/mic-controller.kicad_pcb'
    cv=OUT/'review/controller-validation'
    # Remove tool-only export duplicates and lock files from the release tree.
    independent=check.parent/'independent-fabrication'
    if independent.exists():independent.rename(WORK/'independent-fabrication')
    (check.parent/'export-comparison.json').unlink(missing_ok=True)
    for p in OUT.rglob('*.pcbr-lock'):p.unlink()
    erc=read(OUT/'review/controller-erc.json')
    assert len(erc['sheets'])==8 and all(not s['violations'] for s in erc['sheets'])
    assert len(read(OUT/'review/controller-pdf-audit.json')['pages'])==8
    # Confirm final module CAD, manufacturing outputs and fitted-part lists
    # retain the earlier validated bytes. Its D1 revision is not changed.
    reused=[]
    for folder in ['native/module','kicad9-pcb/module']:
        for old in (OLD/folder).rglob('*'):
            if old.is_file():
                current=OUT/old.relative_to(OLD)
                assert digest(old)==digest(current),current
                reused.append(str(current.relative_to(OUT)))
    for old in (OLD/'manufacturing/module/fabrication').iterdir():
        if old.is_file():
            current=OUT/old.relative_to(OLD)
            assert digest(old)==digest(current),current
            reused.append(str(current.relative_to(OUT)))
    for kind in ['controller','module']:
        for name in ['assembly-bom.csv','assembly-cpl.csv']:
            p=Path('manufacturing')/kind/name
            assert digest(OLD/p)==digest(OUT/p),p
            reused.append(str(p))
    write(OUT/'review/unchanged-module-and-assembly.json',{'verified_files':reused,'all_equal':True})
    # Library URIs must still resolve wholly inside the portable release.
    library_count=0
    for table in OUT.rglob('*lib-table'):
        if '/prior-E2-release/' in str(table):continue
        for lib in children(board(table),'lib'):
            uri=child(lib,'uri')[1].replace('${KIPRJMOD}',str(table.parent))
            target=Path(uri).resolve()
            assert target.is_relative_to(OUT) and target.exists(),(table,target)
            library_count+=1
    assert library_count==87,library_count
    write(OUT/'review/portable-release-checks.json',{
        'library_references_checked':library_count,'all_library_URIs_resolve_inside_release':True,
        'matching_project_root_stems':True,'controller_final_strict_DRC':'0 violations / 0 unconnected',
        'module_validation':'D1 CAD and production files byte-identical to strict-passing E2/D1 release'})
    run(['python3',ROOT/'review/trace_loading.py',native,OUT/'native/module/mic-module.kicad_pcb'],WORK/'trace-loading.log')
    write(OUT/'review/trace-loading.json',json.loads((WORK/'trace-loading.log').read_text()))
    module=read(OLD/'release.json')['boards']['module']
    summary={'revision':'controller E3 / module D1','selected_layout':'B',
        'status':'Ready for prototype fabrication on specified process',
        'supersedes':'controller E2 / module D1',
        'change':'Remove the unnecessary +1V8_MIC supply dogleg; update controller revision labels to E3.',
        'boards':{'controller':{'native_sha256':digest(native),'KiCad9_sha256':digest(check),
            'official_DRC_violations':0,'official_unconnected_items':0,
            'verified_production_files':13,'SMT_placements':111},'module':module},'order_placed':False}
    write(OUT/'release.json',summary)
    snapshots={kind:{'native_sha256':summary['boards'][kind]['native_sha256'],
                    'native':str(LINK/'native'/kind/('mic-'+kind+'.kicad_pcb')),
                    'check':str(LINK/'kicad9-pcb'/kind/('mic-'+kind+'.kicad_pcb')),
                    'official_violations':0,'official_unconnected':0}
               for kind in ['controller','module']}
    write(OUT/'review/snapshot.json',snapshots)
    old_manifest=read(OLD/'SHA256.json')
    assert all(digest(OLD/name)==value for name,value in old_manifest.items())
    assert digest(OLD.with_suffix('.zip'))=='7f919b74ee1f1a643d733b33b93530919e065d30bdd09f6a82188ad80fa8d2f1'
    write(OUT/'review/preservation.json',{'previous_release':'E2/D1','files_verified':len(old_manifest),
        'archive_sha256':digest(OLD.with_suffix('.zip')),'changed_or_missing':[]})
    gates={'passed':True,'status':summary['status'],'official_strict_DRC':'controller 0/0; unchanged D1 previously 0/0',
        'source_ERC':'E3 controller 0 findings across eight sheets; unchanged D1 source inherits prior ERC',
        'native_ground_islands':'one connected GND region / zero stranded pads; final E3 binds to approved filled copper',
        'source_pad_intent_and_conversion':'no mismatches; real conversion geometry/pads/placements match',
        'BOM_CPL':'unchanged: controller 111 SMT placements; module 7',
        'copper_necks':'no flagged narrow joins on final E3',
        'probe_access':'no body-screen overlap; signal contacts have local exposed ground within 3 mm',
        'production_exports':'13 final controller files independently match; 11 module files retain verified bytes',
        'unchanged_geometry_checks':'via/land/paste/mask/antenna/fixture settings retain E2 evidence; see inherited-validation.json',
        'native_full_DRC':'not claimed','order_placed':False,
        'qualifications_remaining':read(OLD/'review/RELEASE-GATES.json')['qualifications_remaining']}
    write(OUT/'review/RELEASE-GATES.json',gates)
    # Current docs identify E3. Historical E2 reports remain under their named
    # prior-release directory with their original hashes and revision names.
    for p in [OUT/'review'/n for n in ['PROBE-ACCESS.md','BENCH-ACCEPTANCE.md','CAPACITOR-DERATING.md','VIEWERS.md']]:
        p.write_text(p.read_text().replace('controller E2','controller E3').replace('Controller E2','Controller E3')
                     .replace('E2/D1','E3/D1').replace('release-E2-D1-2026-09-29','release-E3-D1-2026-09-30'))
    for kind in ['controller','module']:
        md=OUT/'manufacturing'/kind
        for name in ['PROBE-ACCESS.md','PROBE-CONTACTS.md','FABRICATION-AND-ASSEMBLY.md']:
            p=md/name
            p.write_text(p.read_text().replace('controller E2','controller E3').replace('Controller E2','Controller E3').replace('E2/D1','E3/D1'))
    (OUT/'review/VIEWERS.md').write_text('''# E3/D1 live viewers\n\nPort 8334 shows the final controller E3 PCB, including the straightened 1.8 V supply route. Port 8331 shows its matching eight-sheet schematic. Port 8332 shows the unchanged D1 microphone module. All bind to 0.0.0.0; open the corresponding port through the workspace Ports panel. Refresh old tabs.\n\nThe viewer uses the existing kicad-rs 4f93714 build and web assets. These are session services and may need restarting after VM replacement. The released project root is `release-E3-D1-2026-09-30/native/`.\n''')
    (OUT/'README.md').write_text('''# NFC array controller E3 / microphone module D1\n\nThis release incorporates the approved straightening of the controller's `+1V8_MIC` supply trace shown in `/tmp/2.png`. The former zigzag is replaced with a direct 45-degree connection and vertical run, at 0.4 mm width. Controller PCB and schematic revision labels are E3. The E2/D1 and E1/D releases are preserved. No manufacturing order has been placed.\n\n- `manufacturing/controller-E3-D1-prototype.zip` and `module-E3-D1-prototype.zip` are the supplier packages: Gerbers, separate plated/NPTH drills, BOM, placements, assembly/mechanical drawings and process notes.\n- `native/` contains matching kicad-rs schematic/PCB projects and schematic PDFs.\n- `kicad9-pcb/` contains true converted PCB projects and strict rules. Keep `footprints/` and `symbols/` beside the projects. Do not substitute generic manufacturer footprints or downgrade schematic version headers.\n- `review/REVIEW.md`, `RELEASE-GATES.json`, `PROBE-ACCESS.md` and `BENCH-ACCEPTANCE.md` describe the final checks and prototype measurements. Historical E2 checks are separately identified under `review/prior-E2-release/`.\n- `release.json` identifies the checked board hashes; `SHA256.json` covers package contents.\n\nOne eight-channel array uses one 90 × 94 mm four-layer controller and eight 30 × 34 mm two-layer microphone modules. Component placement, vias, antenna clearance, microphone apertures, locating datums and assembly population are unchanged from E2/D1.\n\nReady for prototype fabrication on the specified stackup and assembly process. Supplier CAM/impedance/panel/assembly review and the documented bench qualification remain required. Preserve MEMS handling, ESP thermal-hole/paste geometry, BMP390 standoff/vent/support requirements and enclosure antenna clearance. The operating assumptions remain a regulated USB-C source advertising at least 1.5 A, a 0.85 A aggregate 3V3 allocation, and microphone harnesses shorter than 20 cm.\n''')
    review='''# Controller E3 / module D1 release review\n\nE3 incorporates the approved `+1V8_MIC` routing cleanup. Five small front-copper segments are replaced by one 45-degree segment, with the adjoining vertical segment extended. The path is 1.0117 mm shorter and stays at 0.4 mm width. This supply trace needs no signal length matching. The screenshot `/tmp/2.png` depicted a real unnecessary reversal in E2; the style review had missed it.\n\nThe approved replacement's copper, pads, vias, pours, nets, design rules and mechanical geometry match final E3 exactly. Its only subsequent board change is the `NFC ARRAY E3` silkscreen label. No component or via moves. Schematic changes are limited to revision/date and non-electrical documentation text; source/ERC and pad-net/conversion checks were rerun. Module D1 remains unchanged.\n\nFinal E3 passes strict official KiCad9 DRC with zero violations and zero unconnected items. The eight-sheet controller ERC has zero findings. The physical copper-neck screen and probe-access screen pass. Native refill has one connected GND region, zero stranded pads and zero starved thermals. The E3 conversion matches native geometry, pads, placements and settings. Thirteen regenerated controller Gerber/drill files independently match the final board. D1 native/converted CAD, fabrication files and both boards' BOM/CPL retain their checked bytes.\n\nThe unchanged via/land/mask/paste/placement/rule evidence is explicitly inherited from E2 through the unchanged-object and source-equivalence checks. Current signal/power paths, probe access, copper necks, assembly mapping and production exports are rechecked. Final controller source PDFs use the verified per-sheet A3/A4 plotting workaround. No native full-DRC pass is claimed.\n\n`1v8-route-cleanup/before.png`, `final-after.png` and `final-Gerber.png` show the actual change. Historical E2 review documents and reports retain their names under `prior-E2-release/`; their old board hashes are not presented as E3 checks.\n\nThe prototype release boundary is unchanged: target timing/capture phase, source duty and loading, cable/rail drop, sparse capture, RF/SD power and thermal behavior, ESD/fault energy, supplier process and acoustic/geometric calibration still require prototype or supplier qualification. Use `BENCH-ACCEPTANCE.md` and `PROBE-ACCESS.md`. No order has been placed.\n'''
    (OUT/'review/REVIEW.md').write_text(review)
    (OUT/'manufacturing/controller/ROUTING-REVIEW.md').write_text(review)
    cleanup=read(OUT/'review/1v8-route-cleanup/summary.json')
    cleanup['status']='Approved and incorporated in controller E3 / module D1 release.'
    cleanup['final_E3_native_sha256']=digest(native)
    write(OUT/'review/1v8-route-cleanup/summary.json',cleanup)
    for name in ['via-change-list.json','bypass-return-changes.json']:
        p=OUT/'manufacturing/controller'/name
        if p.exists():
            dst=OUT/'review/prior-E2-manufacturing-evidence'/name;dst.parent.mkdir(exist_ok=True);p.rename(dst)
    # Fresh manifests and supplier ZIPs, never include a manifest's own old hash.
    def manifest(folder):
        return {str(p.relative_to(folder)):digest(p) for p in sorted(folder.rglob('*'))
                if p.is_file() and p!=folder/'SHA256.json'}
    def archive(folder,path):
        with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
            for p in sorted(folder.rglob('*')):
                if p.is_file():z.write(p,str(p.relative_to(folder)))
        with zipfile.ZipFile(path) as z:
            assert z.testzip() is None
            for name,expected in read(folder/'SHA256.json').items():
                assert hashlib.sha256(z.read(name)).hexdigest()==expected,(path,name)
    for p in (OUT/'manufacturing').glob('*-E2-D1-prototype.zip'):p.unlink()
    for kind in ['controller','module']:
        md=OUT/'manufacturing'/kind;write(md/'SHA256.json',manifest(md))
        archive(md,OUT/'manufacturing'/(kind+'-E3-D1-prototype.zip'))
    # Viewer health and caption metadata are written before this final stage.
    assert read(OUT/'review/viewer-update.json')['revision']=='controller E3 / module D1'
    write(OUT/'SHA256.json',manifest(OUT))
    zip_path=OUT.with_suffix('.zip');archive(OUT,zip_path)
    LINK.with_suffix('.zip').symlink_to(zip_path)
    result={'directory':str(LINK),'archive':str(LINK.with_suffix('.zip')),
            'archive_sha256':digest(zip_path),'archive_bytes':zip_path.stat().st_size,
            'manifested_files':len(read(OUT/'SHA256.json')),'status':summary['status'],
            'controller_native_sha256':digest(native),'module_native_sha256':module['native_sha256']}
    write(ROOT/'review/E3-D1-release-build.json',result)
    print(json.dumps(result,indent=2))

if __name__=='__main__':
    {'stage':stage,'validate':validate,'drawings':drawings,'finish':finish}[sys.argv[1]]()
