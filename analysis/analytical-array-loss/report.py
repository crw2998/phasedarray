"""Plot the analytical approximation against the same fixed simulation calls."""
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
OUT = HERE/'results'


def main():
    data = json.loads((OUT/'assessment.json').read_text())
    names = list(data['layouts'])
    labels = ['Current', 'Wide ellipse', 'X stretch 1.4', 'Random 0041', 'Random 0001', 'Corners', 'Old ring']
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.3), layout='constrained')
    x = np.arange(len(names))
    for ax, snr in zip(axes, [-10, -15]):
        rows = [data['layouts'][n]['local'][str(snr)] for n in names]
        ax.bar(x-.25, [r['rms_crb_deg'] for r in rows], .25, label='CRB local bound', color='#99badd')
        ax.bar(x, [r['rms_srp_local_deg'] for r in rows], .25, label='Analytical local SRP', color='#26736c')
        ax.bar(x+.25, [r['previous_empirical_rms_deg'] for r in rows], .25, label='Actual simulated RMS', color='#bf704a')
        ax.set_xticks(x, labels, rotation=35, ha='right')
        ax.set_ylabel('RMS bearing error (degrees)')
        ax.set_title(f'{snr} dB active-call / in-band noise RMS SNR')
        ax.grid(axis='y', alpha=.2); ax.set_axisbelow(True)
    axes[0].legend(fontsize=8)
    fig.suptitle('Same 1,280 calls: local analytical loss misses large errors', fontsize=13)
    fig.savefig(OUT/'local-loss-comparison.png', dpi=160)
    fig.savefig(OUT/'local-loss-comparison.svg')
    plt.close(fig)


if __name__ == '__main__':
    main()
