"""Export frequency trajectories and spectra of reproducible representative calls."""
import json
import numpy as np
from simulate import HERE, TYPES, make_call


def main():
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1050" height="1080" viewBox="0 0 1050 1080">',
        '<rect width="100%" height="100%" fill="white"/><g font-family="sans-serif" fill="#243444">',
        '<text x="40" y="30" font-size="21">Synthetic call definitions</text>',
        '<text x="40" y="52" font-size="13">Instantaneous frequency (left); complete-event spectrum, normalized per call (right)</text>']
    examples = []
    for i, kind in enumerate(TYPES):
        rng = np.random.default_rng(np.random.SeedSequence([41573, 0, i]))
        spec, f, mask, meta, tracks = make_call(kind, rng)
        examples.append(meta)
        y0 = 104+i*188
        parts.append(f'<text x="40" y="{y0-15}" font-size="17">{kind}, {meta["duration_s"]*1000:.0f} ms</text>')
        for panel in [0, 1]:
            x0, pw, ph = 80+panel*510, 410, 125
            if panel == 0:
                for khz in [3, 5, 7, 9]:
                    y = y0+ph*(1-(khz-2)/8.5)
                    parts.append(f'<path d="M{x0},{y:.1f} h{pw}" stroke="#ddd"/><text x="{x0-8}" y="{y+4:.1f}" text-anchor="end" font-size="11">{khz}k</text>')
                for j, track in enumerate(tracks):
                    indices = np.linspace(0, len(track)-1, 500).astype(int)
                    xy = [(x0+pw*k/max(len(track)-1, 1), y0+ph*(1-(track[k]/1000-2)/8.5)) for k in indices]
                    points = ' '.join(f'{x:.1f},{y:.1f}' for x, y in xy)
                    color = ['#206bc4', '#da562d'][j]
                    parts.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="1.5"/>')
                parts.append(f'<text x="{x0+pw/2}" y="{y0+ph+20}" text-anchor="middle" font-size="11">0–{meta["duration_s"]*1000:.0f} ms; smooth amplitude envelope</text>')
            else:
                power = np.abs(spec)**2
                db = 10*np.log10(np.maximum(power/max(power.max(), 1e-20), 1e-8))
                for level in [0, -20, -40, -60]:
                    y = y0-level/60*ph
                    parts.append(f'<path d="M{x0},{y:.1f} h{pw}" stroke="#ddd"/><text x="{x0-8}" y="{y+4:.1f}" text-anchor="end" font-size="11">{level}</text>')
                # Per-column maxima avoid losing narrow tones when reducing SVG size.
                edges = np.linspace(2000, 10500, 600)
                values = []
                for low, high in zip(edges[:-1], edges[1:]):
                    within = (f >= low) & (f < high)
                    values.append(float(db[within].max()) if within.any() else -60.)
                points = ' '.join(f'{x0+pw*k/(len(values)-1):.1f},{y0-min(0,max(-60,v))/60*ph:.1f}' for k, v in enumerate(values))
                parts.append(f'<polyline points="{points}" fill="none" stroke="#279465" stroke-width="1.2"/>')
                parts.append(f'<text x="{x0+pw/2}" y="{y0+ph+20}" text-anchor="middle" font-size="11">2–10.5 kHz; relative spectral power (dB)</text>')
    parts.append('<text x="40" y="1062" font-size="12">The smooth envelope reduces usable sweep bandwidth compared with a flat-energy frequency sweep.</text></g></svg>')
    (HERE/'call-examples.svg').write_text(''.join(parts))
    (HERE/'call-examples.json').write_text(json.dumps(examples, indent=2, allow_nan=False)+'\n')


if __name__ == '__main__': main()
