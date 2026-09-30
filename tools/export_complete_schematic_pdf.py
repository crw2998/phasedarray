#!/usr/bin/env python3
"""Plot each native schematic sheet separately and combine verified paper sizes.

Avoids the observed mixed-paper multi-sheet export assigning A4 to an A3 MCU
sheet. Never edits schematic files or version headers. PDF bookmarks identify
the source hierarchy; source-native viewer navigation remains authoritative.
Usage: export_complete_schematic_pdf.py ROOT_SCH OUTPUT_PDF AUDIT_DIRECTORY
"""
import json
from pathlib import Path
import subprocess
import sys
from audit_board import parse, children, child, value
sys.path.insert(0, str(Path(__file__).resolve().parent/'pythonlib'))
import pymupdf

source, output, audit = map(lambda p: Path(p).resolve(), sys.argv[1:4])
audit.mkdir(parents=True, exist_ok=True)
sheets = [(1, source, 'Controller' if 'controller' in source.stem else 'Microphone module', 1)]

def visit(path, depth=1):
    tree = parse(path)
    for s in children(tree,'sheet'):
        properties={p[1]:p[2] for p in children(s,'property')}
        filename=properties['Sheetfile']
        name=properties['Sheetname']
        page=None
        for project in children(child(s,'instances'),'project'):
            for instance in children(project,'path'):
                page=int(value(instance,'page'))
        assert page is not None, (path,name)
        target=path.parent/filename
        sheets.append((page,target,name,depth+1))
        visit(target,depth+1)

visit(source)
sheets.sort()
assert [p for p,*_ in sheets] == list(range(1,len(sheets)+1)), sheets
pdf=pymupdf.open()
rows=[];toc=[]
for page,path,name,depth in sheets:
    tree=parse(path)
    paper=child(tree,'paper')[1:]
    assert paper and paper[0] in ['A3','A4'], paper
    dimensions={'A3':(420,297),'A4':(297,210)}[paper[0]]
    if 'portrait' in paper: dimensions=dimensions[::-1]
    individual=audit/(f'{page:02d}-'+path.stem+'.pdf')
    result=subprocess.run(['/root/workspace/kicad-rs/target/debug/kicad-cli-rs',
        'sch','export','pdf','--plot-dnp','--output',str(individual),str(path)],
        capture_output=True,text=True)
    (individual.with_suffix('.log')).write_text(result.stdout+result.stderr)
    result.check_returncode()
    piece=pymupdf.open(individual)
    assert len(piece)>=1, (path,len(piece))
    actual=[piece[0].rect.width*25.4/72,piece[0].rect.height*25.4/72]
    assert max(abs(a-b) for a,b in zip(actual,dimensions))<.05, (path,actual,dimensions)
    # Standalone sheets may contain GoTo links aimed at absent child pages.
    for link in piece[0].get_links():piece[0].delete_link(link)
    # The source root is the first plotted page. Nested pages in standalone
    # root/interconnect exports are plotted separately below with their own
    # paper sizes, so only this source page is included.
    pdf.insert_pdf(piece,from_page=0,to_page=0,links=False)
    toc.append([depth,name,page])
    rows.append({'page':page,'source':str(path),'hierarchy':name,'paper':paper,
                 'expected_mm':dimensions,'actual_mm':actual})
pdf.set_toc(toc)
pdf.set_metadata({'title':'NFC array controller E2' if 'controller' in source.stem
                  else 'NFC microphone module D1',
                  'subject':'Per-sheet native schematic plots with verified paper sizes'})
output.parent.mkdir(parents=True,exist_ok=True)
pdf.save(output,garbage=4,deflate=True)
report={'source':str(source),'output':str(output),'pages':rows,
         'all_source_paper_sizes_verified':True,
         'navigation':'PDF bookmarks; source hierarchy retained in native CAD',
         'workaround':'Per-sheet export avoids observed multi-sheet A3/A4 media-box mismatch.'}
(audit/'pdf-audit.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
