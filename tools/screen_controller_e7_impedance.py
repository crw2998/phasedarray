#!/usr/bin/env python3
"""Nominal analytical impedance screen; not a coated-geometry fabrication signoff.

Hammerstad/Jensen finite-thickness single microstrip, Qucs equations 11.4-24.
Kirschning/Jansen zero-thickness odd mode, equations 11.95-129, with an
effective-width substitution at fixed center pitch for the bottom USB pair.
That substitution is an approximation, not a validated finite-thickness solver.
Top USB gap/h exceeds the coupled formula's validity range; use 2*Zsingle.
Only standard-library mathematics and the supplier-table geometry are needed.
"""
import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZVAC = 376.730313668
H, T, ER = 0.0994, 0.035, 4.1
SOURCES = [
    "https://jlcpcb.com/impedance",
    "https://qucs.sourceforge.net/tech/node75.html",
    "https://qucs.sourceforge.net/tech/node77.html",
]


def effective_er(u, er):
    a = 1 + math.log((u**4 + (u / 52)**2) / (u**4 + .432)) / 49
    a += math.log(1 + (u / 18.1)**3) / 18.7
    b = .564 * ((er - .9) / (er + 3))**.053
    return (er + 1) / 2 + (er - 1) / 2 * (1 + 10 / u)**(-a * b)


def homogeneous_z(u):
    f = 6 + (2 * math.pi - 6) * math.exp(-(30.666 / u)**.7528)
    return ZVAC / (2 * math.pi) * math.log(f / u + math.sqrt(1 + (2 / u)**2))


def effective_width(w, h, t, er):
    if not t:
        return w
    u, tn = w / h, t / h
    du1 = tn / math.pi * math.log(1 + 4 * math.e / tn * math.tanh(math.sqrt(6.517 * u))**2)
    return w + h * du1 * (1 + 1 / math.cosh(math.sqrt(er - 1))) / 2


def single(w, h, t, er):
    u = effective_width(w, h, t, er) / h
    return homogeneous_z(u) / math.sqrt(effective_er(u, er))


def odd_zero_thickness(w, gap, h, er):
    u, g = w / h, gap / h
    if not (.1 <= u <= 10 and .1 <= g <= 10 and 1 <= er <= 18):
        raise ValueError("Outside Kirschning/Jansen published geometry range")
    eff = effective_er(u, er)
    d = .593 + .694 * math.exp(-.562 * u)
    b = .747 * er / (.15 + er)
    c = b - (b - .207) * math.exp(-.414 * u)
    a = .7287 * (eff - (er + 1) / 2) * (1 - math.exp(-.179 * u))
    eo = ((er + 1) / 2 + a - eff) * math.exp(-c * g**d) + eff
    q1 = .8695 * u**.194
    q2 = 1 + .7519 * g + .189 * g**2.31
    q3 = .1975 + (16.6 + (8.4 / g)**6)**(-.387)
    q3 += math.log(g**10 / (1 + (g / 3.4)**10)) / 241
    q4 = q1 / q2 * 2 / (math.exp(-g) * u**q3 + (2 - math.exp(-g)) * u**(-q3))
    q5 = 1.794 + 1.14 * math.log(1 + .638 / (g + .517 * g**2.43))
    q6 = .2305 + math.log(g**10 / (1 + (g / 5.8)**10)) / 281.3
    q6 += math.log(1 + .598 * g**1.154) / 5.1
    q7 = (10 + 190 * g * g) / (1 + 82.3 * g**3)
    q8 = math.exp(-6.5 - .95 * math.log(g) - (g / .15)**5)
    q9 = math.log(q7) * (q8 + 1 / 16.5)
    q10 = q4 - q5 / q2 * u**(q6 * u**(-q9))
    z = homogeneous_z(u) / math.sqrt(eff)
    return math.sqrt(eff / eo) * z / (1 - z * math.sqrt(eff) * q10 / ZVAC)


def main():
    folder = ROOT / "jlcpcb/E7-D1/controller/impedance"
    table = folder / "Required_impedance_control_E7.csv"
    board = ROOT / "cad/kicad9-pcb/controller-E7/mic-controller.kicad_pcb"
    digest = hashlib.sha256(board.read_bytes()).hexdigest()
    assert digest == json.loads((folder / "geometry-check.json").read_text())["board_sha256"]
    # Reproduce the archived independent calculation before applying new widths.
    assert abs(2 * single(.20, H, T, ER) - 92.90982941966499) < 1e-10
    assert abs(single(.18, H, T, ER) - 49.21771234772122) < 1e-10
    rows = []
    for label, cells in zip("ABCD", list(csv.reader(table.open()))[1:]):
        w = float(cells[3]) * .0254
        target = float(cells[5])
        gap = None if cells[4] == "N/A" else float(cells[4]) * .0254
        z = single(w, H, T, ER)
        row = dict(map_label=label, signal_layer=cells[0], reference_layer=cells[1],
                   width_mm=w, edge_gap_mm=gap, target_ohm=target,
                   acceptance_band_ohm=[.9 * target, 1.1 * target], single_line_ohm=z)
        if gap is None:
            row.update(estimate_ohm=z, method="Finite-thickness isolated microstrip")
        elif gap / H > 10:
            row.update(estimate_ohm=2 * z, edge_gap_over_h=gap / H,
                       method="Weak-coupling approximation: 2 * isolated-line impedance",
                       caveat="Coupled formula range exceeded; residual coupling omitted.")
        else:
            we = effective_width(w, H, T, ER)
            # Preserve center pitch when increasing effective conductor width.
            corrected_gap = w + gap - we
            estimate = 2 * odd_zero_thickness(we, corrected_gap, H, ER)
            ratio = odd_zero_thickness(w, gap, H, ER) / single(w, H, 0, ER)
            row.update(estimate_ohm=estimate, edge_gap_over_h=gap / H,
                       isolated_line_differential_limit_ohm=2 * z,
                       alternative_coupling_ratio_estimate_ohm=ratio * 2 * z,
                       method="Odd-mode screen with effective width at fixed center pitch",
                       caveat="Finite-thickness approximation; alternate result is a model cross-check, not an uncertainty bound.")
        row["nominal_within_target_band"] = .9 * target <= row["estimate_ohm"] <= 1.1 * target
        rows.append(row)
    assert len(rows) == 4
    report = dict(board_sha256=digest, supplier_table_sha256=hashlib.sha256(table.read_bytes()).hexdigest(),
                  stackup="JLC04161H-3313", dielectric_height_mm=H, copper_thickness_mm=T,
                  dielectric_constant=ER, sources=SOURCES, rows=rows,
                  omitted_effects=["Solder mask", "Etched conductor shape / finished copper variation",
                                   "Same-layer nearby copper", "Pads / vias / component launches",
                                   "Frequency dispersion", "Manufacturing tolerance corners"],
                  supplier_published_mask_parameters_not_modeled=dict(
                      coating_above_substrate_mm=1.2 * .0254, coating_above_trace_mm=.6 * .0254,
                      coating_between_traces_mm=1.2 * .0254, dielectric_constant=3.8),
                  conclusion="All nominal estimates are inside target bands but near their upper ends. This is not finished-board impedance approval; request JLCPCB coated-geometry recalculation and coupons.")
    out = ROOT / "review/controller-E7/impedance-calculations.json"
    out.write_text(json.dumps(report, indent=2) + "\n")
    for row in rows:
        print(f"{row['map_label']}: {row['estimate_ohm']:.3f} ohm; target {row['target_ohm']:.0f} +/-10%")


if __name__ == "__main__":
    main()
