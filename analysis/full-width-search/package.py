"""Create a self-contained source/input/result archive with a hash manifest."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile
from assess import load_final
from search import ROOT, HERE, OUT, SOURCE_PATHS, digest, sim


def main(destination):
    load_final()
    validation=json.loads((OUT/'validation.json').read_text())
    if validation['final_sha256']!=digest(OUT/'final.json'):
        raise ValueError('Cannot package stale validation')
    files={p for p in HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts
           and p.suffix not in {'.pending','.zip'}}
    files.update(SOURCE_PATHS)
    files.add(HERE.parent/'geometry-search/results/fixture-v2-baseline.json')
    files.update(HERE.parent/'geometry-search/results'/f'{name}.json' for name in sim.IDS)
    # Numerical regression checks for the reused waveform estimator are useful
    # when unpacking this archive outside the original repository.
    files.update((HERE.parent/'call-localization').glob('test*.py'))
    payloads={str(p.relative_to(ROOT)):p.read_bytes() for p in sorted(files)}
    manifest={'schema':1,'description':'Full-width geometry study; simulation proposals, not a printing release.',
        'files_sha256':{name:hashlib.sha256(data).hexdigest() for name,data in payloads.items()}}
    destination=Path(destination)
    with zipfile.ZipFile(destination,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for name,data in payloads.items():archive.writestr(name,data)
        archive.writestr('MANIFEST.json',json.dumps(manifest,indent=2)+'\n')
    with zipfile.ZipFile(destination) as archive:
        if archive.testzip() is not None:raise ValueError('ZIP CRC verification failed')
        for name,expected in manifest['files_sha256'].items():
            if hashlib.sha256(archive.read(name)).hexdigest()!=expected:raise ValueError('ZIP hash verification failed')
    print('Archive',destination,'bytes',destination.stat().st_size,'sha256',digest(destination),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('destination');main(parser.parse_args().destination)
