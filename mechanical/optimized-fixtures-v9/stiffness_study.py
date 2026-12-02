"""v8 versus v9 frame stiffness and mass: 3D beam-frame FE (numpy/scipy, no FreeCAD).

Every printed member is a straight prismatic beam (12-DOF frame element) with
a rectangular section whose bottom sits on the bed; properties are about each
member's own centroid (members joined at one node per intersection; the
offset/composite effect of different depths is ignored, which is conservative
for v9). Two section bases are reported:
  solid   - full CAD rectangle
  printed - perimeter walls + top/bottom skins + sparse infill (stiffness of
            the infill taken as 25% of its volume fraction), i.e. a closed
            thin-walled box, as the slicer prints a solid-modelled bar.
v8 joints: the crossbars sit on the bank end bars and are tied to them only at
the eight M3 clamp screws (rigid links, generous to v8); elsewhere the stacked
parts are free to separate, which is the "rail pulls away from the crossbar"
mechanism. The front rods clamp both layers; the rear rod clamps the crossbar.
v9: one solid; members and depths from parameters.json frame_paths, stubs and
keep-out caps (low-board RJ45 bodies, RJ45 departure corridors, and the feet of
the towers not in tower_feet_full_depth_stations). A tower foot bar that lies
along a path member is the same material and is counted once; elements inside
a tower footprint use the tower print settings (5 walls, 40 %), as the slicer
modifiers do.
Joints: points within TOL (0.25 mm) of each other, or of another member, are
one node, so no near-zero-length element can make the stiffness matrix
singular; every solve checks its residual.
Supports: the three stand rods, pinned (z and in-plane), rotations free.
Load cases (10 N):
  press   - 10 N down shared by H1/H3/H4 of one station (a board pressed down at
            its tower top: clamp screws, handling); stiffness = F / mean seat deflection
  twist   - +5 N / -5 N at tower 4 (H3) and tower 8 (H4), the rear-most towers; the couple is reacted by
            the front rods: torque / relative rotation of the rear edge
  centre  - 10 N down at the centre seam (v8: shared by both inner rails at y=0;
            v9: on the spine); plus, for v8, the opening between each inner rail
            end and the crossbar above it
  seam    - +5 N / -5 N on the two v8 inner rails at y=0 (v9: same points on the
            one-piece frame): shear across the centre line
"""
import json, math, sys
from pathlib import Path
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from fixture_config import ROOT, OUT, P, G, SOURCE, LAYOUT
import frame_layout as FL

MATERIALS = {  # bending modulus X-Y (MPa), density g/cm3, Poisson; Bambu datasheets
    'PETG': {'E': 2050.0, 'rho': 1.27, 'nu': 0.38, 'source': 'Bambu PETG HF TDS: bending modulus 2050 +-120 MPa (X-Y), 1.28 g/cm3; slicer Generic PETG 1.27'},
    'ABS': {'E': 1880.0, 'rho': 1.05, 'nu': 0.35, 'source': 'Bambu ABS TDS V2.0: bending modulus 1880 +-110 MPa, 1.05 g/cm3; slicer Generic ABS 1.04'}}
V8DIR = SOURCE.parent/'optimized-fixtures-v8'
P8 = json.loads((V8DIR/'variants'/LAYOUT/'parameters.json').read_text())
F = 10.0
TOL = 0.25   # mm: joint tolerance (node merge, intersections, extra points)


def rect_torsion(a, b):
    a, b = max(a, b), min(a, b)
    return a*b**3*(1/3-0.21*(b/a)*(1-b**4/(12*a**4)))


def section(w, h, basis, walls=3, infill=.15, top=1.0, bottom=.6, core=.25):
    if basis == 'solid':
        return {'A': w*h, 'Aax': w*h, 'Iv': w*h**3/12, 'Ih': h*w**3/12, 'J': rect_torsion(w, h)}
    tw = .42+.45*(walls-1); cw, ch = w-2*tw, h-top-bottom
    if cw <= .25 or ch <= .25: return section(w, h, 'solid')
    ef = infill*core
    parts = [(w*h, h/2, w*h**3/12, h*w**3/12), (-(1-ef)*cw*ch, bottom+ch/2, -(1-ef)*cw*ch**3/12, -(1-ef)*ch*cw**3/12)]
    Aax = sum(p[0] for p in parts); zc = sum(p[0]*p[1] for p in parts)/Aax
    Am = (w-tw)*(h-(top+bottom)/2)
    return {'A': w*h-cw*ch*(1-infill), 'Aax': Aax, 'Iv': sum(p[2]+p[0]*(p[1]-zc)**2 for p in parts), 'Ih': sum(p[3] for p in parts),
            'J': 4*Am**2/((w-tw)/top+(w-tw)/bottom+2*(h-(top+bottom)/2)/tw)}


class Model:
    def __init__(self, E, nu):
        self.E = E; self.G = E/(2*(1+nu)); self.nodes = []; self.elems = []; self.fixed = {}; self.volume = 0.0

    def node(self, p, create=True):
        p = np.asarray(p, float)
        if self.nodes:
            d = np.linalg.norm(np.asarray(self.nodes)-p, axis=1); k = int(np.argmin(d))
            if d[k] < TOL: return k
        if not create: raise KeyError(p)
        self.nodes.append(p); return len(self.nodes)-1

    def beam(self, a, b, s, counted=True):
        i, j = self.node(a), self.node(b)
        if i != j:
            self.elems.append((i, j, s))
            if counted: self.volume += s['A']*np.linalg.norm(self.nodes[j]-self.nodes[i])

    def rigid(self, a, b): self.beam(a, b, {'A': 0, 'Aax': 1e4, 'Iv': 1e7, 'Ih': 1e7, 'J': 1e7}, False)

    def fix(self, p, dofs=(0, 1, 2)): self.fixed.setdefault(self.node(p, False), set()).update(dofs)

    def ke(self, i, j, s):
        d = self.nodes[j]-self.nodes[i]; L = np.linalg.norm(d); ex = d/L
        up = [0, 0, 1.] if abs(ex[2]) < .99 else [1., 0, 0]
        ey = np.cross(up, ex); ey /= np.linalg.norm(ey); ez = np.cross(ex, ey)
        E, Gm = self.E, self.G; k = np.zeros((12, 12))
        k[0, 0] = k[6, 6] = E*s['Aax']/L; k[0, 6] = k[6, 0] = -E*s['Aax']/L
        k[3, 3] = k[9, 9] = Gm*s['J']/L; k[3, 9] = k[9, 3] = -Gm*s['J']/L
        for I, sg, (v1, r1, v2, r2) in ((s['Ih'], 1, (1, 5, 7, 11)), (s['Iv'], -1, (2, 4, 8, 10))):
            a, b, c = 12*E*I/L**3, 6*E*I/L**2, E*I/L
            for p, q, v in [(v1, v1, a), (v2, v2, a), (v1, v2, -a), (v1, r1, sg*b), (v1, r2, sg*b), (v2, r1, -sg*b), (v2, r2, -sg*b), (r1, r1, 4*c), (r2, r2, 4*c), (r1, r2, 2*c)]:
                k[p, q] = k[q, p] = v
        R = np.vstack([ex, ey, ez]); T = np.kron(np.eye(4), R)
        return T.T@k@T

    def solve(self, loads):
        n = len(self.nodes); N = 6*n; rows, cols, vals = [], [], []
        for i, j, s in self.elems:
            idx = np.r_[6*i:6*i+6, 6*j:6*j+6]; rr, cc = np.meshgrid(idx, idx, indexing='ij')
            rows += list(rr.ravel()); cols += list(cc.ravel()); vals += list(self.ke(i, j, s).ravel())
        K = sp.csr_matrix((vals, (rows, cols)), shape=(N, N))+sp.identity(N)*1e-6
        Fv = np.zeros(N)
        for p, f in loads: k = self.node(p, False); Fv[6*k:6*k+len(f)] += f
        fixed = sorted(6*k+d for k, ds in self.fixed.items() for d in ds); free = np.setdiff1d(np.arange(N), fixed)
        Kf = K[free][:, free].tocsc(); u = np.zeros(N); u[free] = spla.spsolve(Kf, Fv[free])
        res = np.linalg.norm(Kf@u[free]-Fv[free])/np.linalg.norm(Fv)
        if not res < 1e-6: raise ArithmeticError('ill-conditioned beam model: relative residual %.2e' % res)
        return u.reshape(n, 6)

    def w(self, u, p): return u[self.node(p, False), 2]


def split(members, extra):
    """members: [(a, b, (w, h), opts)] in plan; split at intersections and at extra points."""
    segs = [[np.array(a, float), np.array(b, float), wh, o, [0., 1.]] for a, b, wh, o in members]
    for m in range(len(segs)):
        for k in range(m):
            a, b = segs[m][0], segs[m][1]; c, d = segs[k][0], segs[k][1]; r, s = b-a, d-c
            den = r[0]*s[1]-r[1]*s[0]
            if abs(den) < 1e-12: continue
            t = ((c-a)[0]*s[1]-(c-a)[1]*s[0])/den; u = ((c-a)[0]*r[1]-(c-a)[1]*r[0])/den
            tr, ts = TOL/np.linalg.norm(r), TOL/np.linalg.norm(s)
            if -tr <= t <= 1+tr and -ts <= u <= 1+ts: segs[m][4].append(min(1, max(0, t))); segs[k][4].append(min(1, max(0, u)))
    out = []
    for a, b, wh, o, ts in segs:
        d = b-a
        for p in extra:
            t = np.dot(p-a, d)/np.dot(d, d)
            if 0 < t < 1 and np.linalg.norm(a+t*d-p) < TOL: ts.append(t)
        pts = [a+t*d for t in sorted(set(ts))]
        out += [(p, q, wh, o) for p, q in zip(pts, pts[1:]) if np.linalg.norm(q-p) > TOL]
    return out


def add_members(m, members, extra, z, basis, cap=None, zone=None):
    """zone(mid) -> print settings for an element (e.g. tower modifier regions), or None."""
    for p, q, (w, h), o in split(members, [np.asarray(e, float) for e in extra]):
        n = max(1, int(np.linalg.norm(q-p)//6))
        for k in range(n):
            a, b = p+(q-p)*k/n, p+(q-p)*(k+1)/n
            hh = cap((a+b)/2, h) if cap and not o.get('nocap') else h
            pr = o.get('print') or (zone((a+b)/2) if zone else None) or {}
            m.beam(np.r_[a, z], np.r_[b, z], section(w, hh, basis, **pr))


def posts():
    return {i: {k: np.array(FL.post(i, k)) for k in ('H1', 'H3', 'H4')} for i in range(8)}


# ---------------- v8 ----------------
def v8_model(basis, mat):
    m = Model(mat['E'], mat['nu']); OX = P8['brace_outer_x_mm']; END = P8['crossbar_y_mm']; T8 = P8['frame_thickness_mm']
    PO = posts(); loads = {}; zb = -24+T8/2
    for side in (-1, 1):
        inner = P8['brace_inner_x_by_side_mm'][str(side)]; outer = side*OX
        mem = [((inner, -END), (inner, END), (8, T8), {}), ((outer, -END), (outer, END), (8, T8), {})]
        mem += [((inner, y), (outer, y), (12, T8), {}) for y in (-END, END)]
        spans = [(-END-6, -END+6), (END-6, END+6)]
        extra = [(x, y) for y in (-END, END) for x in (side*(OX-25), side*(OX-11), inner)]+[(inner, 0.), (outer, 0.)]
        mine = [i for i in range(8) if (1 if (PO[i]['H3'][0]+PO[i]['H4'][0])/2 > P8['frame_split_x_mm'] else -1) == side]
        for i in mine:
            for k in ('H3', 'H4'):
                py = PO[i][k][1]; mem.append(((inner, py), (outer, py), (P8['brace_width_mm'], T8), {})); spans.append((py-5, py+5))
            for k in ('H1', 'H3', 'H4'):
                py = PO[i]['H4' if k == 'H4' else 'H3'][1]; px = float(np.clip(PO[i][k][0], min(inner, outer), max(inner, outer)))
                extra.append((px, py)); loads[(i, k)] = np.array([px, py, zb])
        merged = []
        for a0, a1 in sorted(spans):
            if merged and a0 <= merged[-1][1]: merged[-1] = (merged[-1][0], max(merged[-1][1], a1))
            else: merged.append((a0, a1))
        for (a0, a1), (b0, b1) in zip(merged, merged[1:]):
            if b0-a1 < P8['min_frame_opening_mm']: mem.append(((inner, (a1+b0)/2), (outer, (a1+b0)/2), (b0-a1+.4, T8), {}))
        add_members(m, mem, extra, zb, basis)
    zc = -24+T8+P8['crossbar_thickness_mm']/2; CB = P8['crossbar_thickness_mm']
    xs = [-(OX-11), -(OX-25), OX-25, OX-11]; inners = [P8['brace_inner_x_by_side_mm'][k] for k in ('-1', '1')]
    add_members(m, [((-OX-8, -END), (OX+8, -END), (12, CB), {})], [(x, -END) for x in xs+[-OX, OX]+inners], zc, basis)
    add_members(m, [((-(OX-11), END), (OX-11, END), (12, CB), {})], [(x, END) for x in xs+[0.]+inners], zc, basis)
    for y in (-END, END):
        for x in xs: m.rigid([x, y, zb], [x, y, zc])
    for x in (-OX, OX): m.fix([x, -END, zb]); m.fix([x, -END, zc])
    m.fix([0., END, zc])
    meta = {'loads': loads, 'corners': ([-OX, END, zb], [OX, END, zb]), 'centre': [[x, 0., zb] for x in inners],
            'gaps': [([x, y, zb], [x, y, zc]) for x in inners for y in (-END, END)]}
    return m, meta


# ---------------- v9 ----------------
def inside(p, poly):
    c = False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:]+poly[:1]):
        if (y0 > p[1]) != (y1 > p[1]) and p[0] < x0+(p[1]-y0)*(x1-x0)/(y1-y0): c = not c
    return c


def v9_caps():
    Z = P['frame_bottom_z_mm']; T = P['frame_thickness_mm']; caps = []; mg = P['jack_keepout_margin_mm']
    def rect(i, x0, x1, y0, y1): return [FL.board_xy(i, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    for i, q in enumerate(G['positions_mm']):
        (jx0, jx1), (jy0, jy1) = FL.jack_bounds_local()   # the real D2 jack, mirrored into the seat frame
        if q[2] <= P['probe_access_max_mic_z_mm']: caps.append((rect(i, jx0-mg, jx1+mg, jy0-mg, jy1+mg), Z+T))
    for i in range(8):
        if FL.foot_top(i) < Z+P['frame_member_depth_mm']: caps.append((FL.footprint(i), FL.foot_top(i)))
    r = P['cable_departure_keepout_radius_mm']
    for c in FL.connector_endpoints():
        a, b = c['module_departure_end_xyz_mm'], c['module_mouth_xyz_mm']
        if b[2]-r > Z+P['frame_member_depth_mm']: continue
        L = math.hypot(b[0]-a[0], b[1]-a[1]); ux, uy = (b[0]-a[0])/L, (b[1]-a[1])/L
        caps.append(([(a[0]-ux*r-uy*r, a[1]-uy*r+ux*r), (b[0]+ux*r-uy*r, b[1]+uy*r+ux*r), (b[0]+ux*r+uy*r, b[1]+uy*r-ux*r), (a[0]-ux*r+uy*r, a[1]-uy*r-ux*r)], b[2]-r))
    return caps


def v9_model(basis, mat):
    m = Model(mat['E'], mat['nu']); Z = P['frame_bottom_z_mm']; W = P['frame_member_width_mm']; D = P['frame_member_depth_mm']
    caps = v9_caps(); zb = Z+D/2; feet = [FL.footprint(i) for i in range(8)]
    def cap(p, h):
        top = Z+h
        for poly, zmax in caps:
            if inside(p, poly): top = min(top, zmax)
        return top-Z
    TOWER_PRINT = {'walls': 5, 'infill': .4}
    tower = {'print': TOWER_PRINT, 'nocap': True}
    def zone(p): return TOWER_PRINT if any(inside(p, f) for f in feet) else None
    segs = FL.segments()
    mem = [(a, b, (W, D), {}) for _, a, b in segs]
    mem += [(p, q, (W, FL.foot_top(i)-Z), {}) for i, _, p, q in FL.stubs()]
    PO = posts()
    def on_path(a, b):   # a tower foot bar that a path member already covers
        return any(min(np.linalg.norm(a-np.asarray(c))+np.linalg.norm(b-np.asarray(d)), np.linalg.norm(a-np.asarray(d))+np.linalg.norm(b-np.asarray(c))) < TOL for _, c, d in segs)
    for i in range(8):
        for a, b in ((PO[i]['H3'], PO[i]['H4']), (PO[i]['H1'], PO[i]['H3'])):
            if not on_path(a, b): mem.append((a, b, (8, FL.foot_top(i)-Z), tower))
    OX = P['brace_outer_x_mm']; END = P['crossbar_y_mm']
    inners = [P8['brace_inner_x_by_side_mm'][k] for k in ('-1', '1')]
    spine = [s for s in FL.segments() if s[0] == 'spine'][0]; sx = spine[1][0]
    extra = [tuple(v) for i in range(8) for v in PO[i].values()]+FL.rods()+[(-OX, END), (OX, END), (sx, 0.)]
    # v8's seam points, carried onto the nearest v9 member points at y=0
    add_members(m, mem, extra+[(sx, 0.)], zb, basis, cap, zone)
    for p in FL.rods(): m.fix([p[0], p[1], zb])
    meta = {'loads': {(i, k): np.r_[PO[i][k], zb] for i in range(8) for k in ('H1', 'H3', 'H4')},
            'corners': ([-OX, END, zb], [OX, END, zb]), 'centre': [[sx, 0., zb]], 'gaps': []}
    return m, meta


def cases(m, meta):
    r = {'press_N_per_mm': {}}
    for i in range(8):
        pts = [meta['loads'][(i, k)] for k in ('H1', 'H3', 'H4')]
        u = m.solve([(p, [0, 0, -F/3]) for p in pts]); r['press_N_per_mm'][i+1] = F/abs(np.mean([m.w(u, p) for p in pts]))
    v = list(r['press_N_per_mm'].values()); r['press_min_N_per_mm'] = min(v); r['press_mean_N_per_mm'] = float(np.mean(v))
    L, Rr = meta['loads'][(7, 'H4')], meta['loads'][(3, 'H3')]; u = m.solve([(Rr, [0, 0, F/2]), (L, [0, 0, -F/2])])   # twist through towers 8 and 4
    phi = (m.w(u, Rr)-m.w(u, L))/(Rr[0]-L[0]); r['twist_Nm_per_deg'] = F/2*(Rr[0]-L[0])/phi/1000*math.pi/180
    c = meta['centre']; u = m.solve([(p, [0, 0, -F/len(c)]) for p in c])
    r['centre_N_per_mm'] = F/abs(np.mean([m.w(u, p) for p in c]))
    r['centre_inner_rail_to_crossbar_opening_mm_per_10N'] = max([abs(m.w(u, a)-m.w(u, b)) for a, b in meta['gaps']], default=0.0)
    if len(c) == 2:
        u = m.solve([(c[0], [0, 0, -F/2]), (c[1], [0, 0, F/2])]); r['seam_shear_N_per_mm'] = F/2/abs(m.w(u, c[0])-m.w(u, c[1]))
    else:
        r['seam_shear_N_per_mm'] = None
    return r


def main():
    A9 = json.loads((OUT/'validation.json').read_text()); A8 = json.loads((V8DIR/'variants'/LAYOUT/'output'/'validation.json').read_text())
    v8parts = A8['parts']
    cad = {'v8_frame_rails_crossbars_cm3': sum(v8parts[k]['volume_cm3_each'] for k in ('side-rail-left', 'side-rail-right', 'crossbar-front', 'crossbar-rear')),
           'v8_towers_cm3': sum(v['volume_cm3_each'] for k, v in v8parts.items() if 'vertical-tower' in k),
           'v9_one_piece_cm3': A9['parts']['array-frame-one-piece']['volume_cm3_each']}
    cad['v8_frame_plus_towers_cm3'] = cad['v8_frame_rails_crossbars_cm3']+cad['v8_towers_cm3']
    out = {'method': __doc__, 'load_N': F, 'cad_full_solid_volumes': cad, 'materials': MATERIALS, 'results': {}}
    sliced = OUT/'slice-report.json'
    if sliced.exists(): out['sliced_grams'] = json.loads(sliced.read_text()).get('mass_basis')
    for mat_name, mat in MATERIALS.items():
        for basis in ('solid', 'printed'):
            for rev, fn in (('v8', v8_model), ('v9', v9_model)):
                if rev == 'v8' and mat_name != 'PETG': continue
                m, meta = fn(basis, mat); r = cases(m, meta)
                r['beam_model_mass_g'] = m.volume/1000*mat['rho']
                out['results']['%s %s %s' % (rev, mat_name, basis)] = r
                print(rev, mat_name, basis, 'mass %.1f g' % r['beam_model_mass_g'], 'press min/mean %.1f/%.1f N/mm' % (r['press_min_N_per_mm'], r['press_mean_N_per_mm']),
                      'twist %.3f Nm/deg' % r['twist_Nm_per_deg'], 'centre %.1f N/mm' % r['centre_N_per_mm'], flush=True)
    # stiffness per gram ratios v9/v8 (PETG), on each basis, using the beam-model masses of the frame members
    ratios = {}
    for basis in ('solid', 'printed'):
        a, b = out['results']['v8 PETG '+basis], out['results']['v9 PETG '+basis]
        ratios[basis] = {k: (b[k]/b['beam_model_mass_g'])/(a[k]/a['beam_model_mass_g']) for k in ('press_min_N_per_mm', 'press_mean_N_per_mm', 'twist_Nm_per_deg', 'centre_N_per_mm')}
        ratios[basis]['absolute'] = {k: b[k]/a[k] for k in ('press_min_N_per_mm', 'press_mean_N_per_mm', 'twist_Nm_per_deg', 'centre_N_per_mm')}
    out['v9_over_v8_stiffness_per_gram'] = ratios
    # Per gram of the real prints: the whole mic-holding structure, v8 rails + crossbars + 8 towers
    # (sliced v8 plates) versus the v9 one-piece frame (sliced), both PETG, stiffness on the printed basis.
    if out.get('sliced_grams'):
        g8, g9 = out['sliced_grams']['v8_rails_crossbars_towers_g'], out['sliced_grams']['v9_one_piece_g']
        a, b = out['results']['v8 PETG printed'], out['results']['v9 PETG printed']
        out['v9_over_v8_per_sliced_gram'] = {'v8_g': g8, 'v9_g': g9, **{k: (b[k]/g9)/(a[k]/g8) for k in ('press_min_N_per_mm', 'press_mean_N_per_mm', 'twist_Nm_per_deg', 'centre_N_per_mm')}}
    (OUT/'stiffness-study.json').write_text(json.dumps(out, indent=2, default=float)+'\n')
    print(json.dumps(ratios, indent=1))


if __name__ == '__main__':
    main()
