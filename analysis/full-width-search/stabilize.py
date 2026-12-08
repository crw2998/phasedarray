"""Extend only unsettled SNR populations, with explicit ceilings and audit history."""
import argparse
import json
from pathlib import Path
import assess
from search import OUT, save, digest, run_study, FINAL_SEEDS, FINAL_SNRS


def main(ceiling):
    history=[]
    while True:
        assess.stats(light=True)
        audit=json.loads((OUT/'convergence.json').read_text())
        report=assess.load_final()
        targets=report['settings']['samples_per_type_per_seed_by_snr']
        history.append({'final_sha256':digest(OUT/'final.json'),'targets':targets,
                        'audit':audit})
        save(OUT/'sampling-history.json',{'script_sha256':digest(Path(__file__)),
            'ceiling_per_type_per_seed':ceiling,'stages':history})
        if not audit['numerical_checks_passed']:
            raise ValueError('Numerical search audit failed; increasing sample count cannot fix it')
        failed=[g for g in audit['groups'] if not g['passed']]
        if not failed:
            print('All population stability checks passed',flush=True);return
        levels=sorted({g['snr_db'] for g in failed if targets[str(g['snr_db'])]<ceiling})
        if not levels:
            print('Sampling ceiling reached; retain intervals and report unsettled groups explicitly',flush=True);return
        target=min(ceiling,max(targets[str(s)] for s in levels)*2)
        print('Extending SNRs',levels,'to',target,'per type per seed',flush=True)
        ids=json.loads((OUT/'selection.json').read_text())['ids']
        # The core runner loads its own checkpoint; release the audit's full
        # scenario population before allocating the next resumed population.
        del report
        run_study(ids,OUT/'final.json',target,FINAL_SEEDS,FINAL_SNRS,resume=True,only_snrs=levels)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--ceiling',type=int,default=512)
    main(parser.parse_args().ceiling)
