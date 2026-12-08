"""Evidence figures for the D1 microphone production review (static PNG).

Colours: three categorical slots validated all-pairs with the dataviz palette validator
(blue #2a78d6, orange #eb6834, aqua #1baf7a) plus neutral inks; the release/added-removed
pair is blue/red.  Identity is never colour-only: every figure has a legend and direct labels.

All unit-board figures use the brief's top-view frame: X right, Y DOWN, millimetres.
Bottom-side layers are drawn in that same frame (seen through the board, not mirrored).
"""
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import camgeo as cg, layers as L
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.path import Path
from matplotlib.patches import PathPatch, Patch, Rectangle
from matplotlib.lines import Line2D
from shapely import affinity
from shapely.geometry import Point, box, LineString
from shapely.ops import unary_union

orig_dir, ok_dir, job, out_dir = sys.argv[1:5]
os.makedirs(out_dir, exist_ok=True)

SURFACE, INK, INK2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#8a897f", "#e9e8e3"
BLUE, ORANGE, AQUA, RED = "#2a78d6", "#eb6834", "#1baf7a", "#e34948"
NEUTRAL, NEUTRAL_D = "#d7d6cf", "#a9a89f"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.5, "axes.edgecolor": NEUTRAL_D, "axes.linewidth": 0.6,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.labelcolor": INK2, "figure.facecolor": SURFACE,
                     "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE, "axes.titlesize": 10, "axes.titleweight": "bold",
                     "axes.titlecolor": INK, "legend.frameon": False, "legend.fontsize": 8})


def top(g):
    """unit frame U (Y up) -> top view (Y down)"""
    return affinity.translate(affinity.scale(g, 1, -1, origin=(0, 0)), 0, cg.BOARD_H)


def add(ax, g, **kw):
    if g is None or g.is_empty:
        return
    geoms = [g] if g.geom_type == "Polygon" else [p for p in getattr(g, "geoms", []) if p.geom_type == "Polygon"]
    verts, codes = [], []
    for p in geoms:
        for ring in [p.exterior] + list(p.interiors):
            xy = list(ring.coords)
            verts += xy
            codes += [Path.MOVETO] + [Path.LINETO] * (len(xy) - 2) + [Path.CLOSEPOLY]
    if verts:
        kw.setdefault("linewidth", 0)
        ax.add_patch(PathPatch(Path(verts, codes), **kw))


def frame(ax, x0, x1, y0, y1, title, xlabel="X (mm)", ylabel="Y down (mm)", invert=True):
    ax.set_xlim(x0, x1)
    ax.set_ylim((y1, y0) if invert else (y0, y1))
    ax.set_aspect("equal")
    ax.set_title(title, loc="left", pad=8)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, color=GRID, linewidth=0.5)
    ax.set_axisbelow(True)
    ax.tick_params(length=2, width=0.5)


def note(ax, text, xy, xytext, ha="left", va="center", fs=8):
    ax.annotate(text, xy=xy, xytext=xytext, ha=ha, va=va, fontsize=fs, color=INK,
                arrowprops=dict(arrowstyle="-", color=INK2, linewidth=0.6, shrinkA=1, shrinkB=1),
                bbox=dict(boxstyle="round,pad=0.18", facecolor=SURFACE, edgecolor="none", alpha=0.92))


def save(fig, name):
    p = os.path.join(out_dir, name)
    fig.savefig(p, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print("wrote", p)


# ---------------------------------------------------------------- data
REL = {k: L.release(orig_dir, k) for k in L.LAYERS}
REL_G = {k: cg.paint(v) for k, v in REL.items()}
FIN_OBJ = {k: L.odb(job, "edit", k) for k in L.LAYERS}
FIN_G = {}
for k in L.LAYERS:
    cam = L.cam_gerber(ok_dir, k)
    FIN_G[k] = cg.paint(cam).intersection(L.UNIT.buffer(0.3)) if cam is not None else cg.paint(FIN_OBJ[k])
rel_np = [affinity.translate(o.geom, 0, cg.BOARD_H) for o in cg.read_excellon(os.path.join(orig_dir, "mic-module-D1-NPTH.drl"))]
rel_pt = [affinity.translate(o.geom, 0, cg.BOARD_H) for o in cg.read_excellon(os.path.join(orig_dir, "mic-module-D1-PTH.drl"))]
REL_DRILL = unary_union(rel_np + rel_pt)
cam_drl = cg.read_odb(job, "edit", "drl")
FIN_DRILL = unary_union([o.geom for o in cam_drl])
ko = cg.read_odb(job, "edit", "ko")
slot = unary_union([o.geom for o in ko if 24.0 < (o.geom.bounds[0] + o.geom.bounds[2]) / 2 < 28.0 and 8.0 < (o.geom.bounds[1] + o.geom.bounds[3]) / 2 < 10.0])
SLOT_FILL = LineString([(25.5, 9.0), (26.5, 9.0)]).buffer(1.0, quad_segs=32)

LR, GND = ("Net-(J1-LR)",), ("GND",)


def by_net(objs):
    g = {"GND": [], "LR": [], "other": []}
    for o in objs:
        if not o.dark or o.geom is None:
            continue
        n = o.attrs.get(".N")
        g["GND" if n == GND else "LR" if n == LR else "other"].append(o.geom)
    return {k: unary_union(v) if v else None for k, v in g.items()}


REL_NET = by_net(REL["F_Cu"])
# final copper objects carry no net attribute: give each the net of the release object it overlaps most
fin_groups = {"GND": [], "LR": [], "other": [], "neck": [], "clear": []}
rel_cu = [o for o in REL["F_Cu"] if o.geom is not None]
for o in FIN_OBJ["F_Cu"]:
    if o.geom is None or o.geom.is_empty:
        continue
    if not o.dark:
        fin_groups["clear"].append(o.geom)
        continue
    if ".silver_neckfill" in o.attrs:
        fin_groups["neck"].append(o.geom)
        continue
    best, area = None, 0.0
    for r in rel_cu:
        if r.geom.intersects(o.geom):
            a = r.geom.intersection(o.geom).area / max(r.geom.area, 1e-9)
            if a > area:
                best, area = r, a
    n = best.attrs.get(".N") if best else None
    fin_groups["GND" if n == GND else "LR" if n == LR else "other"].append(o.geom)
clear = unary_union(fin_groups["clear"]) if fin_groups["clear"] else None
FIN_NET = {}
for k in ("GND", "LR", "other", "neck"):
    g = unary_union(fin_groups[k]) if fin_groups[k] else None
    if g is not None and clear is not None:
        g = g.difference(clear)
    FIN_NET[k] = g

AX_X, AX_Y = 14.68, 23.0   # acoustic axis, top view


def copper_panel(ax, nets, mask, drill, x0, x1, y0, y1, title, show_neck=False):
    frame(ax, x0, x1, y0, y1, title)
    view = box(x0 - 0.5, cg.BOARD_H - y1 - 0.5, x1 + 0.5, cg.BOARD_H - y0 + 0.5)
    for key, col, alpha in (("other", NEUTRAL_D, 0.85), ("GND", BLUE, 0.55), ("LR", ORANGE, 0.95)):
        if nets.get(key) is not None:
            add(ax, top(nets[key].intersection(view)), facecolor=col, alpha=alpha)
    if show_neck and nets.get("neck") is not None:
        add(ax, top(nets["neck"].intersection(view)), facecolor=AQUA, alpha=1.0)
    if nets.get("GND") is not None and nets.get("LR") is not None:
        ov = nets["GND"].intersection(nets["LR"]).intersection(view)
        add(ax, top(ov), facecolor=INK)
    if mask is not None:
        add(ax, top(mask.intersection(view)), facecolor="none", edgecolor=INK, linewidth=0.7)
    if drill is not None:
        add(ax, top(drill.intersection(view)), facecolor=SURFACE, edgecolor=INK, linewidth=1.0)


def copper_legend(ax, neck=False, mask=True):
    h = [Patch(facecolor=BLUE, alpha=0.55, label="GND copper (ring, bridge, pour)"),
         Patch(facecolor=ORANGE, label="Net-(J1-LR) copper"),
         Patch(facecolor=NEUTRAL_D, label="other nets")]
    if neck:
        h.append(Patch(facecolor=AQUA, label="copper added by JLC ('neck fill')"))
    h.append(Patch(facecolor=INK, label="GND and LR copper overlapping"))
    if mask:
        h.append(Line2D([0], [0], color=INK, linewidth=0.7, label="solder-mask opening outline"))
    h.append(Patch(facecolor=SURFACE, edgecolor=INK, label="drilled hole"))
    ax.legend(handles=h, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=2, handlelength=1.4, columnspacing=1.6)


# ---------------------------------------------------------------- fig: MK1 release vs final
fig, axs = plt.subplots(1, 2, figsize=(13.4, 4.1))
for ax, nets, mask, drill, ttl, neck in ((axs[0], REL_NET, REL_G["F_Mask"], REL_DRILL, "Released Gerbers (what was uploaded)", False),
                                         (axs[1], FIN_NET, FIN_G["F_Mask"], FIN_DRILL, "JLC final CAM data", True)):
    copper_panel(ax, nets, mask, drill, 11.55, 17.75, 21.25, 24.75, ttl, neck)
    note(ax, "1 DATA", (12.5, 21.95), (12.0, 21.42), ha="center")
    note(ax, "2 VDD", (13.2, 21.95), (13.45, 21.42), ha="center")
    note(ax, "3 CLK", (12.5, 24.05), (12.0, 24.6), ha="center")
    note(ax, "4 LR", (13.2, 24.05), (13.15, 24.6), ha="center")
    note(ax, "acoustic hole", (AX_X, AX_Y), (14.25, 22.62), ha="center")
    note(ax, "5 GND ring", (14.35, 23.75), (13.95, 23.2), ha="center")
    note(ax, "LR track from J1.7", (15.79, 21.6), (16.95, 21.5), ha="center")
note(axs[0], "LR track overlaps the ring\nin 3 places, 30 µm deep", (15.705, 23.0), (16.95, 22.75), ha="center")
note(axs[1], "same overlaps, now bonded\nby JLC neck fills", (15.67, 23.37), (16.95, 22.75), ha="center")
h = [Patch(facecolor=BLUE, alpha=0.55, label="GND copper (ring, bridge, pour)"), Patch(facecolor=ORANGE, label="Net-(J1-LR) copper"),
     Patch(facecolor=NEUTRAL_D, label="other nets"), Patch(facecolor=AQUA, label="copper added by JLC ('neck fill')"),
     Patch(facecolor=INK, label="GND and LR copper overlapping"), Line2D([0], [0], color=INK, linewidth=0.7, label="solder-mask opening outline"),
     Patch(facecolor=SURFACE, edgecolor=INK, label="drilled hole")]
fig.legend(handles=h, loc="lower center", ncol=4, bbox_to_anchor=(0.5, -0.17), handlelength=1.4, columnspacing=1.6)
fig.suptitle("MK1 land pattern, top copper: Net-(J1-LR) is joined to the GND ring", x=0.06, y=1.04, ha="left", fontsize=12, fontweight="bold", color=INK)
save(fig, "01-mk1-release-vs-final.png")

# ---------------------------------------------------------------- fig: short zoom
fig, axs = plt.subplots(1, 2, figsize=(12.6, 6.4))
for ax, nets, ttl, neck in ((axs[0], REL_NET, "Released Gerbers", False), (axs[1], FIN_NET, "JLC final CAM data", True)):
    copper_panel(ax, nets, None, None, 14.0, 16.1, 22.35, 24.4, ttl, neck)
    ax.plot([14.1, 14.3], [24.32, 24.32], color=INK, linewidth=2, solid_capstyle="butt")
    ax.text(14.2, 24.29, "0.2 mm", ha="center", va="bottom", fontsize=8, color=INK)
note(axs[0], "overlap 0.46 mm long,\n30 µm deep", (15.705, 23.0), (15.15, 22.62), ha="center")
note(axs[0], "overlap", (15.402, 23.722), (15.9, 24.12), ha="center")
note(axs[0], "overlap", (14.68, 24.021), (14.62, 23.62), ha="center")
note(axs[0], "GND ring\n(outer R 1.04)", (15.25, 23.3), (14.75, 22.95), ha="center")
note(axs[0], "LR track, 0.20 wide,\ncentre-line R 1.11", (15.79, 22.5), (15.2, 22.42), ha="center", va="bottom")
note(axs[1], "neck fill", (15.66, 22.6), (15.15, 22.62), ha="center")
note(axs[1], "neck fill", (15.67, 23.37), (15.15, 23.25), ha="center")
note(axs[1], "neck fill", (15.1, 23.965), (15.9, 24.12), ha="center")
note(axs[1], "neck fill", (14.26, 23.965), (14.62, 23.62), ha="center")
h = [Patch(facecolor=BLUE, alpha=0.55, label="GND copper (ring, pour)"), Patch(facecolor=ORANGE, label="Net-(J1-LR) copper"),
     Patch(facecolor=AQUA, label="copper added by JLC ('neck fill')"), Patch(facecolor=INK, label="GND and LR copper overlapping")]
fig.legend(handles=h, loc="lower center", ncol=4, bbox_to_anchor=(0.5, -0.04), handlelength=1.4, columnspacing=1.6)
fig.suptitle("Where Net-(J1-LR) touches the microphone ground ring", x=0.06, y=0.98, ha="left", fontsize=12, fontweight="bold", color=INK)
save(fig, "02-lr-gnd-short-zoom.png")

# ---------------------------------------------------------------- fig: radial profile chart of the port
rows = [("Drilled hole", [(0, 0.400)], [(0, 0.425)]),
        ("Top copper ring", [(0.600, 1.040)], [(0.625, 1.0425)]),
        ("Top mask opening", [(0, 0.3975), (0.590, 1.045)], [(0, 0.527), (0.590, 1.045)]),
        ("Paste (JLC stored copy)", [(0.620, 1.000)], [(0.620, 1.000)]),
        ("Bottom copper clear", [(0, 0.601)], [(0, 0.625)]),
        ("Bottom mask opening", [(0, 0.3975)], [(0, 0.527)])]
fig, ax = plt.subplots(figsize=(9.6, 4.9))
yt, yl = [], []
for i, (name, rel, fin) in enumerate(rows):
    y = len(rows) - 1 - i
    for (a, b) in rel:
        ax.add_patch(Rectangle((a, y + 0.06), b - a, 0.30, facecolor=BLUE, linewidth=0))
        ax.text(b + 0.008, y + 0.21, f"{b:.3f}" if a == 0 else f"{a:.3f}–{b:.3f}", va="center", fontsize=7.5, color=INK)
    for (a, b) in fin:
        ax.add_patch(Rectangle((a, y - 0.36), b - a, 0.30, facecolor=ORANGE, linewidth=0))
        ax.text(b + 0.008, y - 0.21, f"{b:.3f}" if a == 0 else f"{a:.3f}–{b:.3f}", va="center", fontsize=7.5, color=INK)
    yt.append(y); yl.append(name)
ax.set_yticks(yt); ax.set_yticklabels(yl, color=INK)
ax.set_xlim(0, 1.32); ax.set_ylim(-0.7, len(rows) - 0.3)
ax.set_xlabel("radius from the acoustic axis at (14.68, 23.00), mm")
ax.grid(True, axis="x", color=GRID, linewidth=0.5); ax.set_axisbelow(True)
for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
ax.tick_params(length=0)
ax.legend(handles=[Patch(facecolor=BLUE, label="released Gerbers"), Patch(facecolor=ORANGE, label="JLC final CAM data")], loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2)
ax.set_title("Layer extents around the acoustic port, by radius", loc="left", pad=22)
ymask = len(rows) - 1 - 2
ax.annotate("mask web between port and ring:\n0.19 mm released → 0.063 mm final", xy=(0.5585, ymask - 0.21), xytext=(0.02, ymask + 1.0), fontsize=8, color=INK, ha="left", va="center",
            arrowprops=dict(arrowstyle="-", color=INK2, linewidth=0.6))
save(fig, "03-port-radial-profile.png")

# ---------------------------------------------------------------- fig: port plan view mask/copper
fig, axs = plt.subplots(1, 2, figsize=(11.6, 5.6))
for ax, cu, mask, drill, paste, ttl in ((axs[0], REL_G["F_Cu"], REL_G["F_Mask"], REL_DRILL, REL_G["F_Paste"], "Released Gerbers"),
                                        (axs[1], FIN_G["F_Cu"], FIN_G["F_Mask"], FIN_DRILL, FIN_G["F_Paste"], "JLC final CAM data")):
    x0, x1, y0, y1 = 13.45, 15.91, 21.77, 24.23
    frame(ax, x0, x1, y0, y1, ttl)
    view = box(x0 - 0.3, cg.BOARD_H - y1 - 0.3, x1 + 0.3, cg.BOARD_H - y0 + 0.3)
    add(ax, top(cu.intersection(view)), facecolor=NEUTRAL, alpha=1.0)
    add(ax, top(mask.intersection(view)), facecolor=BLUE, alpha=0.38)
    add(ax, top(paste.intersection(view)), facecolor="none", edgecolor=ORANGE, linewidth=1.3)
    add(ax, top(drill.intersection(view)), facecolor=SURFACE, edgecolor=INK, linewidth=1.1)
note(axs[0], "Ø0.80 hole,\nmask open to R 0.40", (AX_X + 0.28, AX_Y - 0.28), (15.55, 21.95), ha="center")
note(axs[0], "mask web 0.19 mm", (AX_X - 0.35, AX_Y + 0.35), (13.9, 24.1), ha="center")
note(axs[1], "Ø0.85 drill,\nmask open to R 0.527", (AX_X + 0.3, AX_Y - 0.3), (15.5, 21.95), ha="center")
note(axs[1], "mask web 0.063 mm", (AX_X - 0.395, AX_Y + 0.395), (13.9, 24.1), ha="center")
note(axs[1], "copper inner edge\ntrimmed to R 0.625", (AX_X + 0.44, AX_Y + 0.44), (15.52, 24.08), ha="center")
fig.legend(handles=[Patch(facecolor=NEUTRAL, label="top copper"), Patch(facecolor=BLUE, alpha=0.38, label="solder-mask opening (no mask)"),
                    Line2D([0], [0], color=ORANGE, linewidth=1.3, label="paste aperture (right panel: the copy stored in JLC's PCB job)"),
                    Patch(facecolor=SURFACE, edgecolor=INK, label="drilled hole")], loc="lower center", ncol=4, bbox_to_anchor=(0.5, -0.03), handlelength=1.4)
fig.suptitle("Acoustic port: copper ring, mask and paste (top side)", x=0.06, y=0.98, ha="left", fontsize=12, fontweight="bold", color=INK)
save(fig, "04-port-mask-plan.png")

# ---------------------------------------------------------------- fig: signal pad mask openings
fig, ax = plt.subplots(figsize=(7.4, 6.6))
x0, x1, y0, y1 = 11.95, 13.75, 21.45, 24.55
frame(ax, x0, x1, y0, y1, "MK1 signal lands: mask opening released vs JLC final")
view = box(x0 - 0.3, cg.BOARD_H - y1 - 0.3, x1 + 0.3, cg.BOARD_H - y0 + 0.3)
pads = unary_union([o.geom for o in REL["F_Cu"] if o.attrs.get(".P", ("",))[0] == "MK1" and o.attrs[".P"][1] in "1234"])
add(ax, top(pads), facecolor=NEUTRAL)
add(ax, top(REL_G["F_Mask"].intersection(view)), facecolor="none", edgecolor=BLUE, linewidth=2)
add(ax, top(FIN_G["F_Mask"].intersection(view)), facecolor="none", edgecolor=ORANGE, linewidth=2)
add(ax, top(REL_G["F_Paste"].intersection(view)), facecolor="none", edgecolor=INK2, linewidth=0.8)
ax.legend(handles=[Patch(facecolor=NEUTRAL, label="copper land 0.55 × 0.85 (released size)"),
                   Line2D([0], [0], color=BLUE, linewidth=2, label="mask opening, released: 0.45 × 0.75 (mask-defined)"),
                   Line2D([0], [0], color=ORANGE, linewidth=2, label="mask opening, JLC final: 0.565 × 0.865"),
                   Line2D([0], [0], color=INK2, linewidth=0.8, label="paste aperture 0.40 × 0.65 (unchanged)")],
          loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=1, handlelength=1.6)
for (px, py, t) in ((12.5, 22.15, "1 DATA"), (13.2, 22.15, "2 VDD"), (12.5, 23.85, "3 CLK"), (13.2, 23.85, "4 LR")):
    ax.text(px, py, t, ha="center", va="center", fontsize=7.5, color=INK)
note(ax, "exposed land per pad\n0.338 → 0.468 mm² (+38 %)", (12.85, 22.6), (12.85, 23.0), ha="center")
save(fig, "05-mk1-signal-pad-mask.png")

# ---------------------------------------------------------------- fig: copper change maps
for key, name, ttl in (("F_Cu", "06-copper-changes-top.png", "Top copper"), ("B_Cu", "07-copper-changes-bottom.png", "Bottom copper (drawn in the top-view frame, not mirrored)")):
    A, B = REL_G[key], FIN_G[key]
    removed, added = A.difference(B).buffer(-0.002).buffer(0.002), B.difference(A).buffer(-0.002).buffer(0.002)
    fig, ax = plt.subplots(figsize=(7.6, 8.4))
    frame(ax, -1.2, 31.2, -1.2, 35.2, f"{ttl}: what JLC CAM changed")
    add(ax, top(A.intersection(B)), facecolor=NEUTRAL)
    add(ax, top(removed.buffer(0.05)), facecolor=BLUE)
    add(ax, top(added.buffer(0.05)), facecolor=RED)
    ax.plot([0, 30, 30, 0, 0], [0, 0, 34, 34, 0], color=INK2, linewidth=0.7)
    ax.legend(handles=[Patch(facecolor=NEUTRAL, label="copper unchanged"), Patch(facecolor=BLUE, label="copper removed by JLC"), Patch(facecolor=RED, label="copper added by JLC"),
                       Line2D([0], [0], color=INK2, linewidth=0.7, label="board outline 30 × 34")], loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=2)
    note(ax, "pulled back 0.20 → 0.40 mm\nalong both V-cut edges", (0.3, 14.0), (5.2, 17.2))
    note(ax, "hole relief +25 µm", (4.0, 26.22), (8.6, 27.4))
    if key == "F_Cu":
        note(ax, "etch compensation\n+7.5 µm per edge\n(everywhere)", (15.79, 14.0), (20.5, 14.5))
        note(ax, "ring inner edge trimmed;\nneck fills at ring / LR track", (15.4, 23.6), (19.3, 25.9))
    ax.text(0.0, -0.155, "Changes are drawn 0.05 mm thicker than they are so that µm-scale edits stay visible at board scale;\ndifferences thinner than 4 µm (polygon rounding) are not drawn.", transform=ax.transAxes, fontsize=7.5, color=INK2, va="top")
    save(fig, name)

# ---------------------------------------------------------------- fig: mask change maps
for key, name, ttl in (("F_Mask", "08-mask-changes-top.png", "Top solder-mask openings"), ("B_Mask", "09-mask-changes-bottom.png", "Bottom solder-mask openings (top-view frame, not mirrored)")):
    A, B = REL_G[key], FIN_G[key]
    fig, ax = plt.subplots(figsize=(7.6, 8.4))
    frame(ax, -1.2, 31.2, -1.2, 35.2, f"{ttl}: released vs JLC final")
    add(ax, top(A.intersection(B)), facecolor=NEUTRAL_D)
    add(ax, top(B.difference(A)), facecolor=RED)
    add(ax, top(A.difference(B)), facecolor=BLUE)
    ax.legend(handles=[Patch(facecolor=NEUTRAL_D, label="opening unchanged"), Patch(facecolor=RED, label="opening added / enlarged by JLC"), Patch(facecolor=BLUE, label="opening removed by JLC")],
              loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=3)
    note(ax, "outline traced into the mask layer\n(0.15 mm line on every edge)", (30.0, 12.0), (19.0, 13.5), ha="center")
    note(ax, "hole openings enlarged\nto drill + 0.2 mm", (4.0, 31.25), (9.6, 32.6))
    if key == "F_Mask":
        note(ax, "MK1 signal lands\n0.45×0.75 → 0.565×0.865", (12.85, 23.0), (6.8, 20.9), ha="center")
        note(ax, "port opening Ø0.80 → Ø1.054", (14.68, 23.45), (20.6, 26.4), ha="center")
    else:
        note(ax, "port opening Ø0.80 → Ø1.054", (14.68, 23.45), (20.6, 26.4), ha="center")
    save(fig, name)

# ---------------------------------------------------------------- fig: drill map
fig, ax = plt.subplots(figsize=(7.6, 8.6))
frame(ax, -1.2, 31.2, -1.2, 35.2, "JLC final drill and rout data on the unit")
ax.plot([0, 30, 30, 0, 0], [0, 0, 34, 34, 0], color=INK2, linewidth=0.7)
col = {"2": BLUE, "0": ORANGE, "1": AQUA}
for o in cam_drl:
    add(ax, top(o.geom), facecolor=col[o.attrs[".drill"]])
add(ax, top(SLOT_FILL), facecolor=AQUA)
ax.legend(handles=[Patch(facecolor=BLUE, label="via, plated, Ø0.30 (6)"), Patch(facecolor=ORANGE, label="plated component hole (10)"),
                   Patch(facecolor=AQUA, label="non-plated hole (6) and routed slot (1)")], loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=3)
note(ax, "acoustic port\nfinish Ø0.80, drill Ø0.85\nnon-plated", (14.68, 23.0), (20.0, 20.4), ha="center")
note(ax, "H1 datum A\nfinish Ø2.00, drill Ø2.05", (4.0, 25.0), (3.6, 27.25), ha="left")
note(ax, "H2 datum B\n3.00 × 2.00 slot, routed", (26.0, 25.0), (26.4, 27.25), ha="right")
note(ax, "H3", (4.0, 30.0), (4.0, 32.4), ha="center")
note(ax, "H4", (26.0, 30.0), (26.0, 32.4), ha="center")
note(ax, "H3, H4 clamp: finish Ø2.40, drill Ø2.45", (15.0, 31.6), (15.0, 31.6), ha="center")
note(ax, "J1 pegs: finish Ø3.25, drill Ø3.30", (6.21, 5.96), (12.5, 3.0), ha="center")
note(ax, "J1 pins: finish Ø0.89, drill Ø1.05\nJ1 shield tabs: finish Ø1.57, drill Ø1.70", (16.112, 10.28), (22.3, 12.6), ha="center")
note(ax, "6 vias", (11.8, 23.0), (9.6, 20.2), ha="center")
save(fig, "10-drill-map.png")

# ---------------------------------------------------------------- fig: unit overview top / bottom (final data)
for side, cu, mask, silk, name, ttl in (("top", "F_Cu", "F_Mask", "F_Silk", "11-unit-top-final.png", "JLC final data, top side"),
                                        ("bottom", "B_Cu", "B_Mask", "B_Silk", "12-unit-bottom-final.png", "JLC final data, bottom side (top-view frame, not mirrored)")):
    fig, ax = plt.subplots(figsize=(7.6, 8.6))
    frame(ax, -1.2, 31.2, -1.2, 35.2, ttl)
    add(ax, top(FIN_G[cu]), facecolor=NEUTRAL)
    add(ax, top(FIN_G[mask].intersection(L.UNIT)), facecolor=BLUE, alpha=0.55)
    if not FIN_G[silk].is_empty:
        add(ax, top(FIN_G[silk]), facecolor=INK)
    add(ax, top(FIN_DRILL), facecolor=SURFACE, edgecolor=INK, linewidth=0.8)
    add(ax, top(SLOT_FILL), facecolor=SURFACE, edgecolor=INK, linewidth=0.8)
    ax.plot([0, 30, 30, 0, 0], [0, 0, 34, 34, 0], color=INK2, linewidth=0.7)
    h = [Patch(facecolor=NEUTRAL, label="copper"), Patch(facecolor=BLUE, alpha=0.55, label="solder-mask opening"), Patch(facecolor=SURFACE, edgecolor=INK, label="hole / slot")]
    if not FIN_G[silk].is_empty:
        h.insert(2, Patch(facecolor=INK, label="silkscreen"))
    ax.legend(handles=h, loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=4)
    if side == "bottom":
        for (x, y, r0, r1, t) in ((4.0, 30.0, 1.5, 2.5, "S1"), (26.0, 30.0, 1.5, 2.5, "S2"), (15.0, 17.0, 0.0, 1.5, "S3")):
            reg = Point(x, y).buffer(r1, quad_segs=48)
            if r0: reg = reg.difference(Point(x, y).buffer(r0, quad_segs=48))
            add(ax, reg, facecolor="none", edgecolor=ORANGE, linewidth=1.4)
        h.append(Line2D([0], [0], color=ORANGE, linewidth=1.4, label="bearing regions S1–S3 (masked copper, unchanged)"))
        ax.legend(handles=h, loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=2)
        note(ax, "acoustic entry, open", (14.68, 23.0), (20.6, 21.4), ha="center")
        note(ax, "S3", (15.0, 17.0), (15.0, 14.6), ha="center")
        note(ax, "S1", (4.0, 30.0), (7.9, 28.2), ha="center")
        note(ax, "S2", (26.0, 30.0), (22.1, 28.2), ha="center")
    save(fig, name)

# ---------------------------------------------------------------- fig: panel
fig, ax = plt.subplots(figsize=(8.6, 8.9))
frame(ax, -4, 74, -4, 74, "JLC panel for one unit: 70 × 70 mm, V-cut on both long edges", xlabel="panel X (mm)", ylabel="panel Y (mm), up", invert=False)
ax.add_patch(Rectangle((0, 0), 70, 70, facecolor="#f3f2ee", edgecolor=INK2, linewidth=0.8))
unit_cu = affinity.translate(FIN_G["F_Cu"], cg.PANEL_DX, cg.PANEL_DY)
ax.add_patch(Rectangle((20, 18), 30, 34, facecolor=SURFACE, edgecolor=INK, linewidth=0.9))
add(ax, unit_cu, facecolor=NEUTRAL)
for y in (16, 52):
    ax.add_patch(Rectangle((20, y), 30, 2, facecolor=BLUE, linewidth=0))
for x in (20, 50):
    ax.plot([x, x], [0, 70], color=ORANGE, linewidth=2)
setobjs = cg.read_odb(job, "set", "tl")
for o in setobjs:
    ax.add_patch(plt.Circle(o.pos, 1.0, facecolor=SURFACE, edgecolor=NEUTRAL_D, linewidth=0.6))
    ax.add_patch(plt.Circle(o.pos, 0.525, facecolor=AQUA, linewidth=0))
for o in cg.read_odb(job, "set", "drl"):
    ax.add_patch(plt.Circle(o.pos, 1.025, facecolor=SURFACE, edgecolor=INK, linewidth=1.0))
qr = cg.paint(cg.read_odb(job, "set", "qrt"))
ax.add_patch(Rectangle((qr.bounds[0], qr.bounds[1]), qr.bounds[2] - qr.bounds[0], qr.bounds[3] - qr.bounds[1], facecolor="none", edgecolor=INK2, linewidth=0.7))
ax.legend(handles=[Line2D([0], [0], color=ORANGE, linewidth=2, label="V-cut score line (X = 20.00 and 50.00), full panel height"),
                   Patch(facecolor=BLUE, label="routed slot, 2.0 mm wide"),
                   Line2D([0], [0], marker="o", color="none", markerfacecolor=AQUA, markersize=6, label="panel fiducial Ø1.05 copper, Ø2.0 mask opening (4, both sides)"),
                   Line2D([0], [0], marker="o", color="none", markerfacecolor=SURFACE, markeredgecolor=INK, markersize=8, label="tooling hole Ø2.05 non-plated (4)"),
                   Patch(facecolor=NEUTRAL, label="unit top copper (for orientation)")], loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=1)
note(ax, "rail 20 mm", (10, 35), (10, 35), ha="center")
note(ax, "rail 20 mm", (60, 35), (60, 44), ha="center")
note(ax, "rail piece 16 mm", (35, 62), (35, 62), ha="center")
note(ax, "rail piece 16 mm", (35, 8), (35, 8), ha="center")
note(ax, "unit 30 × 34, placed at (20, 18),\nno rotation, no mirror", (35, 44.5), (35, 44.5), ha="center")
note(ax, "J1 edge of the unit", (35, 52), (35, 56.5), ha="center")
note(ax, "QR / label area", (2.4, 37), (9.5, 26), ha="center")
note(ax, "MK1", (34, 29), (41.5, 26.5), ha="center")
note(ax, "unit is held only by the\ntwo V-cut webs", (50, 30), (61, 24), ha="center")
save(fig, "13-panel-vcut.png")
# ---------------------------------------------------------------- fig: DRC blind spot
fig, ax = plt.subplots(figsize=(7.9, 6.6))
x0, x1, y0, y1 = 13.3, 16.5, 21.6, 24.5
frame(ax, x0, x1, y0, y1, "What KiCad 9.0.2 DRC measures at MK1 pad 5, and what is plotted")
view = box(x0 - 0.3, cg.BOARD_H - y1 - 0.3, x1 + 0.3, cg.BOARD_H - y0 + 0.3)
ring = [o.geom for o in REL["F_Cu"] if o.attrs.get(".P") == ("MK1", "5")][0]
add(ax, top(ring), facecolor=BLUE, alpha=0.55)
add(ax, top(REL_NET["LR"].intersection(view)), facecolor=ORANGE, alpha=0.95)
add(ax, top(ring.intersection(REL_NET["LR"])), facecolor=INK)
ax.add_patch(plt.Circle((AX_X, AX_Y), 0.82, facecolor="none", edgecolor=INK, linewidth=1.6))
ax.add_patch(plt.Circle((AX_X, 22.19), 0.2, facecolor="none", edgecolor=INK, linewidth=1.6))
ax.legend(handles=[Patch(facecolor=BLUE, alpha=0.55, label="ring as plotted to Gerber: R 0.60 to 1.04"),
                   Line2D([0], [0], color=INK, linewidth=1.6, label="ring as the DRC evaluates it: zero-width circle R 0.82, plus the Ø0.4 anchor"),
                   Patch(facecolor=ORANGE, label="Net-(J1-LR) track, 0.20 wide, edge at R 1.01"),
                   Patch(facecolor=INK, label="real copper overlap")], loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=1, handlelength=1.6)
note(ax, "DRC sees 1.01 - 0.82 = 0.19 mm\n(passes the 0.15 mm rule)", (15.59, 23.0), (14.68, 23.0), ha="center")
note(ax, "copper really overlaps\nby 0.03 mm", (15.705, 23.0), (16.12, 22.2), ha="center")
note(ax, "anchor", (AX_X, 22.19), (14.0, 21.85), ha="center")
save(fig, "14-kicad-drc-blind-spot.png")
print("done")
